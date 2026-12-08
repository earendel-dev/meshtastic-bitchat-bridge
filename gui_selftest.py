"""Run real interaction checks, then verify the current frozen application.

No discovery, pairing, device configuration or over-the-air traffic occurs.
The unit suite separately covers protocol/data flow through simulated transports.
"""
from pathlib import Path
import os
import subprocess
import sys
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parent


def main():
    """Run the gui selftest entry point and return its exit status."""
    suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_sync_ui.py')
    suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_startup_ui.py'))
    suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_desktop_client.py'))
    suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_client_links.py'))
    suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_peer_roster.py'))
    suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_client_nickname.py'))
    suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_relay_blocklist.py'))
    suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_diagnostics.py'))
    suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_advertising_recovery.py'))
    for pattern in ('test_phone_discovery.py', 'test_private_ingress.py', 'test_private_delivery.py',
                    'test_packet_freshness.py', 'test_settings.py', 'test_identity_verification.py',
                    'test_internet_client.py', 'test_gui_chaos.py',
                    'test_profile_privacy.py', 'test_privacy_lifecycle.py', 'test_radio_runtime.py',
                    'test_radio_discovery.py', 'test_tor_runtime.py', 'test_tor_updates.py',
                    'test_network_probe.py', 'test_settings_runtime.py'):
        suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern=pattern))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        return 1
    import bridge
    executable = ROOT / 'var/selfcheck' / (bridge.APP_NAME + '-selfcheck.exe')
    if not executable.exists():
        print('Frozen check skipped: build the current version first.')
        return 0
    windowed = ROOT / 'var/dist' / (bridge.APP_NAME + '.exe')
    for binary, argument in ((executable, '--self-check'),
                             (executable, '--smoke-test'), (windowed, '--smoke-test'),
                             (executable, '--privacy-smoke-test'), (windowed, '--privacy-smoke-test')):
        print(f'Frozen application: {binary.name} {argument}', flush=True)
        completed = subprocess.run([str(binary), argument], cwd=ROOT,
                                   timeout=45, check=False, capture_output=True, text=True,
                                   encoding='utf-8', errors='replace')
        print(completed.stdout)
        if completed.returncode:
            print('Application exit code:', completed.returncode)
            print(completed.stderr)
            return 1
    print('UI interactions and frozen startup/normal shutdown passed.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
