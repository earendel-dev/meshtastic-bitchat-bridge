"""Smoke check of the frozen build: ``meshtastic-bitchat-bridge.exe --self-check``.

The windowed build has no console, so a failure to import leaves nothing
but a stack trace in a dialog.  This mode imports the real bridge, builds
the window offscreen and reports what it found on stdout and in the exit
code; the self-test runs it with a log file to read.
"""

from __future__ import annotations

import os
import sys
from startup_indicator import finish_startup
import diagnostics
diagnostics.install()


def self_check() -> int:
    """Verify frozen dependencies and local protocol/lifecycle fixtures without device traffic."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    lines = []
    try:
        import bridge
        lines.append("bridge ok")
        import build_info
        lines.append('Source fingerprint: ' + build_info.SOURCE_DIGEST)
        import tempfile
        from pathlib import Path
        import secure_config
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.json'
            secure_config.write(config, {'check': 'protected-settings'})
            if secure_config.read(config)[0]['check'] != 'protected-settings':
                raise RuntimeError('protected configuration round trip failed')
            secure_config.change_password(config, 'frozen-check-password')
            secure_config.forget(config)
            secure_config.unlock(config, 'frozen-check-password')
            if secure_config.read(config)[0]['check'] != 'protected-settings':
                raise RuntimeError('password configuration round trip failed')
            secure_config.forget(config)
        lines.append('Windows protected configuration ok')
        from radio_shared import self_check as shared_radio_check
        shared_radio_check()
        lines.append('Shared radio IPC, DPAPI, guarded handoff, ACK and independent leases ok (no RF)')
        import i18n
        import safe_text
        for language in ("ru", "zh", "fa"):
            if not i18n.TABLE[language]:
                raise RuntimeError(f"missing translation catalogue: {language}")
        if i18n.tr("{text}", text="check") != "check":
            raise RuntimeError("translation interpolation failed")
        if safe_text.plain("<b>name</b>") != "<b>name</b>":
            raise RuntimeError("plain-text sanitiser failed")
        import asyncio
        loop = asyncio.new_event_loop()
        try:
            handler = bridge.BitchatBLEHandler(loop, "self-check")
            packet = handler.build_announce()
            if not bridge.verify_packet_signature(packet, handler.signing_pub):
                raise RuntimeError("signed packet round trip failed")
            stream = bridge._new_notification_stream()
            if stream.feed(packet[:25]) or stream.feed(packet[25:]) != [packet]:
                raise RuntimeError('BLE stream reassembly failed')
        finally:
            loop.close()
        lines.append("translations, text and signed packet ok")
        from bitchat_noise import NoiseSessions, private_text, read_private_text
        first, second = NoiseSessions(os.urandom(32)), NoiseSessions(os.urandom(32))
        one = first.start(second.local_peer)
        two = second.handshake(first.local_peer, one)
        three = first.handshake(second.local_peer, two)
        second.handshake(first.local_peer, three)
        _, plain = private_text('self-check')
        if read_private_text(second.decrypt(first.local_peer, first.encrypt(second.local_peer, plain)))[1] != 'self-check':
            raise RuntimeError('Noise private session failed')
        first.clear()
        second.clear()
        lines.append('Noise XX private session ok')
        from client_identity import ClientIdentity
        from identity_verification import make_url, parse_url
        from gui.widgets.verification import qr_image, decode_qr
        from location_channels import keys_for, nearest_relays, build_message
        from nostr_envelope import wrap, unwrap
        identity = ClientIdentity.generate()
        url = make_url(identity, 'self-check')
        if parse_url(decode_qr(qr_image(url)))['peer'] != identity.peer:
            raise RuntimeError('signed QR image round trip failed')
        first, second = keys_for(identity), keys_for(ClientIdentity.generate())
        if unwrap(wrap('self-check', first, second.public_key()), second)[1] != 'self-check':
            raise RuntimeError('Nostr private envelope round trip failed')
        if not nearest_relays('9q8yy') or not build_message(identity, '9q8yy', 'self-check', 'test').verify():
            raise RuntimeError('location relay directory or signed event failed')
        lines.append('signed QR, Nostr library, private envelope and location directory ok')
        import tor_signature
        import pgpy
        from tor_client import TorClient, resource_root
        from tor_updates import bundled_manifest
        root = Path(sys._MEIPASS) if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
        primary, _ = pgpy.PGPKey.from_blob((root / 'data/tor_signing_key.asc').read_bytes())
        if str(primary.fingerprint) != tor_signature.FINGERPRINT or not any(
                tor_signature._crypto_verify(primary, uid, uid.selfsig) for uid in primary.userids):
            raise RuntimeError('Tor signing authority validation failed')
        if not (root / 'README.md').is_file() or not bundled_manifest()['version']:
            raise RuntimeError('Offline documentation or Tor provenance missing')
        async def check_owned_tor():
            """Verify the frozen native component without enabling network access."""
            with tempfile.TemporaryDirectory() as directory:
                manager = TorClient(Path(directory) / 'profile.config', lambda *_args: None)
                try:
                    state = await manager.start({'transport': 'direct'}, network=False)
                    if state['status'] != 'paused' or manager.proxy is not None:
                        raise RuntimeError('Tor became available before bootstrap')
                finally:
                    await manager.stop()
                if any(Path(directory).iterdir()):
                    raise RuntimeError('Tor runtime cleanup failed')
                import json
                import psutil
                defaults = json.loads((resource_root() / 'tor/pluggable_transports/pt_config.json').read_text())
                parts = defaults['bridges']['obfs4'][0].split()
                parts[1] = '127.0.0.1:1'
                manager = TorClient(Path(directory) / 'profile.config', lambda *_args: None)
                try:
                    await manager.start(dict(transport='obfs4', bridges=[' '.join(parts)]), network=False)
                    await manager.control('SETCONF DisableNetwork=0')
                    deadline = asyncio.get_running_loop().time() + 8
                    while asyncio.get_running_loop().time() < deadline:
                        children = psutil.Process(manager.process.pid).children(recursive=True)
                        if any(child.name().casefold() == 'lyrebird.exe' for child in children):
                            break
                        await asyncio.sleep(.1)
                    else:
                        raise RuntimeError('Frozen Tor transport did not launch')
                finally:
                    await manager.stop()
                if any(Path(directory).iterdir()):
                    raise RuntimeError('Tor transport cleanup failed')
        asyncio.run(check_owned_tor())
        import httpx
        from network_probe import _tls_context
        _tls_context()
        with httpx.Client(proxy='socks5h://127.0.0.1:1', trust_env=False):
            pass
        lines.append('Tor signing authority, native control, process ownership, cleanup, SOCKS and offline README ok')
        from windows_peripheral import WindowsPeripheral
        from winrt.windows.devices.bluetooth.genericattributeprofile import GattServiceProvider
        if not callable(GattServiceProvider.create_async):
            raise RuntimeError('Windows incoming Bluetooth API is missing')
        lines.append('Windows incoming Bluetooth API ok')
        from radio_ble import RadioBLEInterface, windows_pairing_state
        from winrt.windows.devices.enumeration import DevicePairingResultStatus
        if not callable(windows_pairing_state) or not callable(RadioBLEInterface) or not hasattr(DevicePairingResultStatus, 'PAIRED'):
            raise RuntimeError('Radio Bluetooth adapter unavailable')
        lines.append('Radio Bluetooth adapter and Windows pairing API import ok')
        from gui.core.session import EngineConfig
        from gui.main import window_for_ui_test
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv[:1])
        cfg = EngineConfig(transport={"kind": "tcp", "target": "127.0.0.1:1"})
        window = window_for_ui_test(cfg)
        window.show()
        app.processEvents()
        lines.append(f"window ok: {window.tabs.count()} tabs")
        # The windowed build leaves a child of the bootloader waiting; killing
        # only the copy we own leaves that one, and an open exe blocks the
        # next build.  Let Qt put the window down politely first.
        window.close()
        window.deleteLater()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        lines.append("window closed")
        lines.append("SELF-CHECK PASSED")
        code = 0
    except BaseException as exc:  # noqa: BLE001
        import traceback
        lines.append(traceback.format_exc())
        lines.append(f"SELF-CHECK FAILED: {type(exc).__name__}: {exc}")
        code = 1
    print("\n".join(lines), flush=True)
    return code


def smoke_check() -> int:
    """Run the actual Qt event loop and close normally without device access."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from gui.core.session import EngineConfig
    from gui.main import window_for_ui_test

    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = window_for_ui_test(EngineConfig())
    window.show()
    finish_startup()
    QTimer.singleShot(12000, window.close)
    QTimer.singleShot(15000, app.quit)
    result = app.exec()
    window.deleteLater()
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return result


def privacy_smoke_check() -> int:
    """Exercise terminal cleanup in the packaged Qt loop using only fixtures."""
    import tempfile
    from pathlib import Path
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from gui.core.session import EngineConfig
    from gui.main import window_for_ui_test
    from gui import privacy_lifecycle
    import secure_config

    app = QApplication.instance() or QApplication(sys.argv[:1])
    with tempfile.TemporaryDirectory() as directory:
        profile = Path(directory) / 'MeshBridge.config'
        secure_config.write(profile, {'fixture': True})
        secure_config.change_password(profile, 'frozen-wipe-password')
        window = window_for_ui_test(EngineConfig(config_path=str(profile), profile_path=str(profile)))
        window._privacy_runtime = directory
        window.show()
        finish_startup()
        original_login_start = privacy_lifecycle.set_login_start
        privacy_lifecycle.set_login_start = lambda _enabled: None
        try:
            QTimer.singleShot(100, lambda: window.wipe_application(confirmed=True))
            QTimer.singleShot(10000, app.quit)
            app.exec()
        finally:
            privacy_lifecycle.set_login_start = original_login_start
        if profile.exists() or not getattr(window, '_wipe_complete', False):
            return 1
        if window._bridge.cfg.client_identity is not None:
            return 1
        try:
            secure_config.write(profile, {'late': True})
        except secure_config.ConfigError:
            return 0
        return 1


if __name__ == "__main__":
    if "--self-check" in sys.argv[1:]:
        finish_startup()
        raise SystemExit(self_check())
    if "--smoke-test" in sys.argv[1:]:
        raise SystemExit(smoke_check())
    if "--privacy-smoke-test" in sys.argv[1:]:
        try:
            result = privacy_smoke_check()
        except Exception:
            import traceback
            traceback.print_exc()
            result = 1
        raise SystemExit(result)
    if getattr(sys, "frozen", False):
        os.chdir(os.path.dirname(sys.executable))
    from gui.main import main

    raise SystemExit(main(sys.argv[1:]))
