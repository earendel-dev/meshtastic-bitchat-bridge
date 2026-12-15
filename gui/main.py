"""GUI entry point; Bluetooth starts independently of the optional bridge."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from typing import List, Optional

import diagnostics
diagnostics.install()
from PySide6.QtCore import Qt, qInstallMessageHandler
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from PySide6.QtGui import QFont

import bridge
import i18n
import quiet_spawn
from startup_indicator import finish_startup
from client_identity import load_or_create
from app_preferences import AppPreferences
from internet_settings import InternetSettings
from i18n import tr
from .core.session import EngineConfig
from .window import MainWindow
from .instance import ProfileInstance
from .widgets.passwords import SessionChoiceDialog, UnlockDialog


def launch_options(argv=None):
    """Parse GUI startup options without providing an interactive CLI."""
    parser = argparse.ArgumentParser(description='meshtastic-bitchat-bridge desktop application')
    parser.add_argument('-c', '--config')
    parser.add_argument('--lang', choices=tuple(i18n.LANGUAGES))
    parser.add_argument('--minimized', action='store_true')
    parser.add_argument('--no-storage', action='store_true')
    return parser.parse_args(sys.argv[1:] if argv is None else argv)


def profile_path(args):
    """Resolve the selected or per-user protected profile path."""
    if args.config:
        return str(Path(args.config).resolve())
    base = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local')))
    return str(base / 'MeshBridge' / 'MeshBridge.config')


def build_config(argv: Optional[List[str]] = None, *, privacy_mode=None) -> EngineConfig:
    """Load validated session preferences after the profile unlock gate."""
    args = launch_options(argv)
    path = profile_path(args)
    memory = args.no_storage if privacy_mode is None else privacy_mode
    cfg = dict(bridge.DEFAULT_CONFIG) if memory else bridge.load_config(path)
    if memory:
        from client_nickname import random_nickname
        from client_identity import ClientIdentity
        name, identity = random_nickname(), ClientIdentity.generate()
        bridge.secure_config.block_writes(path)
    else:
        name = bridge.client_name(cfg, path)
    try:
        if not memory:
            identity = load_or_create(cfg, path)
        internet = InternetSettings.from_config(cfg.get('internet_settings'))
    except (ValueError, TypeError) as exc:
        raise bridge.secure_config.ConfigError('Invalid protected identity or network settings. Existing profile was preserved.') from exc
    from bridge_preferences import private_chat
    chat = private_chat(cfg.get('chat'))
    return EngineConfig(
        client_identity=identity,
        ui_theme=cfg.get('ui_theme', 'bitchat'),
        autonomy=cfg.get('autonomy', {}),
        app_preferences=AppPreferences.from_config(cfg.get('app_preferences')).values(),
        internet_settings=internet.values(),
        internet_contacts=cfg.get('internet_contacts') or {},
        contact_book=cfg.get('contact_book'),
        transport=bridge.transport_from_config(cfg), name=name,
        scan_seconds=float(cfg.get('ble_scan_seconds', 3)),
        channel=0,
        chat_target=chat, history_limit=int(cfg.get('history_limit', 1000)),
        lora_send_interval=float(cfg.get('lora_send_interval', 10)),
        lora_stale_seconds=float(cfg.get('lora_stale_seconds', 1800)),
        bitchat_target=cfg.get('bitchat_target') or None,
        sync_direction=cfg.get('sync_direction', 'both'),
        sync_mode=cfg.get('sync_mode', 'automatic'), sync_interval=int(cfg.get('sync_interval', 60)),
        forward_mode='custom', config_path=None if memory else path,
        profile_path=path, privacy_mode=memory,
        saved_choices=cfg.get('gui_session') or {},
        relay_blocklist=bridge.RelayBlocklist(cfg.get('relay_blocklist', ())).entries(),
        relay_radio_blocks=list(cfg.get('relay_radio_blocks', ())),
        desktop_client=True, enable_peripheral=True,
    )


def window_for_ui_test(cfg: EngineConfig, finder=None) -> MainWindow:
    """Construct an offline window with device startup disabled."""
    cfg.desktop_client = False
    return MainWindow(cfg, autostart=False, finder=finder)


def main(argv: Optional[List[str]] = None) -> int:
    """Run the main entry point and return its exit status."""
    args = launch_options(argv)
    qInstallMessageHandler(diagnostics.qt_message)
    app = QApplication(sys.argv[:1])
    app.setFont(QFont('Segoe UI', 10))
    quiet_spawn.set_hidden(True)
    bridge.CONFIG_PATH = profile_path(args)
    memory = args.no_storage
    if not memory and not Path(bridge.CONFIG_PATH).exists() and not Path('MeshBridge.config').exists():
        choice = SessionChoiceDialog()
        finish_startup()
        if not choice.exec():
            return 0
        memory = choice.choice == 'memory'
    instance = ProfileInstance(bridge.CONFIG_PATH, app, memory_only=memory)
    try:
        if not instance.acquire():
            finish_startup()
            return 0
        # Migrate the nearby old profile only once. Every later executable
        # location uses the same per-user protected identity.
        if not memory and not args.config and not Path(bridge.CONFIG_PATH).exists():
            old = Path('MeshBridge.config')
            if old.exists():
                with old.open('rb') as stream:
                    protected = stream.read(len(bridge.secure_config.MAGIC)).startswith(
                        (bridge.secure_config.MAGIC, bridge.secure_config.PASSWORD_MAGIC))
                if protected:
                    bridge.secure_config.copy_protected_profile(old, bridge.CONFIG_PATH)
                else:
                    bridge.save_config(bridge.CONFIG_PATH, bridge.load_config(str(old)))
    except (OSError, bridge.secure_config.ConfigError) as exc:
        finish_startup()
        from .widgets.dialogs import inform
        inform(None, tr('Configuration'), str(exc))
        instance.close()
        bridge.secure_config.forget(bridge.CONFIG_PATH)
        return 2
    if not memory and bridge.secure_config.password_protected(bridge.CONFIG_PATH):
        gate = UnlockDialog(bridge.CONFIG_PATH)
        gate.releaseProfileLock.connect(instance.release_storage_lock)
        finish_startup()
        if not gate.exec():
            if not gate.temporary:
                instance.close()
                return 0
            memory = True
            instance.release_storage_lock()
    code = bridge.apply_language(args.lang or (None if memory else bridge.language_from_config(bridge.CONFIG_PATH)))
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if i18n.is_rtl(code) else Qt.LayoutDirection.LeftToRight)
    app.setApplicationName(bridge.APP_NAME)
    try:
        cfg = build_config(argv, privacy_mode=memory)
    except (bridge.secure_config.ConfigError, OSError, ValueError) as exc:
        finish_startup()
        from .widgets.dialogs import inform
        inform(None, tr('Configuration'), str(exc))
        instance.close()
        bridge.secure_config.forget(bridge.CONFIG_PATH)
        return 2
    window = MainWindow(cfg, autostart=False)
    diagnostics.set_disk_enabled(not memory)
    window.releaseProfileLock.connect(instance.release_storage_lock)
    instance.activated.connect(window._show_from_tray)
    if args.minimized and QSystemTrayIcon.isSystemTrayAvailable():
        window._tray.show()
    else:
        window.show()
    finish_startup()
    diagnostics.enable_gui_watchdog()
    result = app.exec()
    if getattr(window, '_wipe_failures', 0):
        result = 3
    diagnostics.stop()
    instance.close()
    bridge.secure_config.forget(bridge.CONFIG_PATH)
    bridge.wipe_sensitive_memory()
    window.deleteLater()
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return result


if __name__ == '__main__':
    raise SystemExit(main())
