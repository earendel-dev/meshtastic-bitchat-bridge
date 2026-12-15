"""Authenticate real OpenPGP fixtures and fault-inject component installation."""
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
import warnings
from unittest.mock import Mock, patch

import pgpy
from pgpy.constants import HashAlgorithm, KeyFlags, PubKeyAlgorithm, SymmetricKeyAlgorithm, CompressionAlgorithm
import tor_signature
from tor_updates import TorUpdater, archive_files, bundle_root, bundled_manifest, REQUIRED, version_key


def component_archive(extra=None):
    """Build a harmless component archive with every required resource present."""
    output = io.BytesIO()
    files = {name: ('fixture:' + name).encode() for name in REQUIRED}
    files.update(extra or {})
    with tarfile.open(fileobj=output, mode='w:gz') as archive:
        for name, content in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
    return output.getvalue()


class SignedUpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Create an independent authority and an authorized signing subkey."""
        cls.primary = pgpy.PGPKey.new(PubKeyAlgorithm.RSAEncryptOrSign, 3072)
        cls.primary.add_uid(pgpy.PGPUID.new('Component Test Authority'), usage={KeyFlags.Certify, KeyFlags.Sign},
                            hashes=[HashAlgorithm.SHA256], ciphers=[SymmetricKeyAlgorithm.AES256],
                            compression=[CompressionAlgorithm.Uncompressed])
        cls.subkey = pgpy.PGPKey.new(PubKeyAlgorithm.RSAEncryptOrSign, 3072)
        cls.primary.add_subkey(cls.subkey, usage={KeyFlags.Sign})
        cls.payload = component_archive()
        cls.signature = str(cls.subkey.sign(cls.payload, detached=True, hash=HashAlgorithm.SHA256)).encode()
        cls.public = str(cls.primary.pubkey).encode()

    def setUp(self):
        """Pin only this fixture's authority; production pin remains unchanged."""
        self.pin = patch.object(tor_signature, 'FINGERPRINT', str(self.primary.fingerprint))
        self.pin.start()
        self.addCleanup(self.pin.stop)

    def test_authorized_subkey_signature_and_historical_validation(self):
        """Both current and historical checks authenticate the fixture package."""
        created = tor_signature.verify_archive(self.payload, self.signature, self.public)
        self.assertLess(abs((datetime.now(timezone.utc) - created).total_seconds()), 120)
        self.assertEqual(tor_signature.verify_archive(self.payload, self.signature, self.public, historical=True), created)

    def test_wrong_authority_tampering_weak_hash_and_unsigned_data_are_rejected(self):
        """Each authenticity check must fail independently of archive parsing."""
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            weak = str(self.subkey.sign(self.payload, detached=True, hash=HashAlgorithm.SHA1)).encode()
        for payload, signature in ((self.payload + b'x', self.signature), (self.payload, weak), (self.payload, b'')):
            with self.subTest(signature=signature[:25]), self.assertRaises((ValueError, pgpy.errors.PGPError)):
                tor_signature.verify_archive(payload, signature, self.public)
        with patch.object(tor_signature, 'FINGERPRINT', '0' * 40), self.assertRaises(ValueError):
            tor_signature.verify_archive(self.payload, self.signature, self.public)

    def test_expired_signature_is_only_accepted_as_authenticated_history(self):
        """Installed history remains verifiable while expired new downloads fail."""
        past = datetime.now(timezone.utc) - timedelta(hours=1)
        # A historical package cannot predate its signer, so create a separate
        # primary in the past with a self-certification also dated in the past.
        primary = pgpy.PGPKey.new(PubKeyAlgorithm.RSAEncryptOrSign, 3072, created=past - timedelta(hours=1))
        primary.add_uid(pgpy.PGPUID.new('Historical Test Authority'), usage={KeyFlags.Sign},
                        hashes=[HashAlgorithm.SHA256], created=past - timedelta(minutes=1))
        signature = str(primary.sign(self.payload, detached=True, hash=HashAlgorithm.SHA256,
                                     created=past, expires=timedelta(minutes=5))).encode()
        public = str(primary.pubkey).encode()
        with patch.object(tor_signature, 'FINGERPRINT', str(primary.fingerprint)):
            with self.assertRaises(ValueError):
                tor_signature.verify_archive(self.payload, signature, public)
            self.assertEqual(tor_signature.verify_archive(self.payload, signature, public, historical=True), past.replace(microsecond=0))

    def test_signed_install_tamper_detection_and_bundle_fallback(self):
        """Execution selection rechecks installed bytes against signed contents."""
        with tempfile.TemporaryDirectory() as directory:
            updater = TorUpdater(Mock(), root=Path(directory) / 'components')
            self.addCleanup(updater._executor.shutdown)
            current = (bundle_root(), bundled_manifest()['version'])
            updater._install('99.0.1', self.payload, self.signature, self.public, current)
            path, version = updater.installed_assets()
            self.assertEqual(version, '99.0.1')
            self.assertEqual((path / 'tor/tor.exe').read_bytes(), b'fixture:tor/tor.exe')
            (path / 'tor/tor.exe').write_bytes(b'tampered')
            with self.assertRaises(ValueError):
                updater.installed_assets()
            self.assertEqual(updater.selected_assets(), current)
            self.assertEqual(updater.snapshot()['status'], 'invalid')

    def test_pointer_failure_can_resume_complete_install_without_replacing_files(self):
        """An atomic-selector failure leaves a verifiable version for retry."""
        with tempfile.TemporaryDirectory() as directory:
            updater = TorUpdater(Mock(), root=directory)
            self.addCleanup(updater._executor.shutdown)
            current = (bundle_root(), bundled_manifest()['version'])
            with patch('tor_updates.secure_config._atomic_write', side_effect=OSError('fixture disk fault')):
                with self.assertRaises(OSError):
                    updater._install('99.0.1', self.payload, self.signature, self.public, current)
            binary = Path(directory) / '99.0.1/tor/tor.exe'
            previous = binary.stat().st_mtime_ns
            updater._install('99.0.1', self.payload, self.signature, self.public, current)
            self.assertEqual(binary.stat().st_mtime_ns, previous)
            self.assertEqual(updater.installed_assets()[1], '99.0.1')
            self.assertEqual(list(Path(directory).glob('.update-*')), [])

    def test_acl_failure_does_not_leave_unowned_stage(self):
        """Failure before resource extraction must still remove the staging tree."""
        with tempfile.TemporaryDirectory() as directory:
            updater = TorUpdater(Mock(), root=directory)
            self.addCleanup(updater._executor.shutdown)
            with patch('tor_updates.secure_config._private_acl', side_effect=OSError('fixture ACL fault')):
                with self.assertRaises(OSError):
                    updater._install('99.0.1', self.payload, self.signature, self.public, (bundle_root(), bundled_manifest()['version']))
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_invalid_signature_creates_no_component_directory(self):
        """Authenticate before extraction or installing any downloaded bytes."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'not-created'
            updater = TorUpdater(Mock(), root=root)
            self.addCleanup(updater._executor.shutdown)
            with self.assertRaises(ValueError):
                updater._install('99.0.1', self.payload + b'x', self.signature, self.public, (bundle_root(), bundled_manifest()['version']))
            self.assertFalse(root.exists())


class ComponentInputTests(unittest.TestCase):
    def test_archive_allowlist_excludes_path_traversal_and_arbitrary_executables(self):
        """Only required resources and notices can enter the extraction map."""
        result = archive_files(component_archive({'../../escape': b'bad', 'tor/unapproved.exe': b'bad', 'docs/license.txt': b'notice'}))
        self.assertEqual(set(result), REQUIRED | {'docs/license.txt'})

    def test_version_parser_rejects_prerelease_paths_and_commands(self):
        """Remote release metadata must be a stable numeric version only."""
        for version in ('../16.0', '16.0;cmd', '16.0a1', None, '9' * 100):
            with self.subTest(version=version), self.assertRaises(ValueError):
                version_key(version)
        self.assertGreater(version_key('16.0.10'), version_key('16.0.2'))


class ComponentMetadataTests(unittest.TestCase):
    def test_incomplete_selector_falls_back_to_the_bundled_component(self):
        """A selector whose JSON has the wrong structure cannot block startup."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pointer = root / 'current.json'
            updater = TorUpdater(Mock(), root=root)
            self.addCleanup(updater._executor.shutdown)
            expected = (bundle_root(), bundled_manifest()['version'])
            for value in (b'null', b'[]', b'{"version": null}', b' ' * 4097):
                with self.subTest(value=value[:30]):
                    pointer.write_bytes(value)
                    self.assertEqual(updater.selected_assets(), expected)
                    self.assertEqual(updater.snapshot()['status'], 'invalid')

    def test_corrupt_markers_keep_unverified_directories(self):
        """Cleanup ignores incomplete markers and continues without removing their trees."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            updater = TorUpdater(Mock(), root=root)
            self.addCleanup(updater._executor.shutdown)
            component = root / '99.0.1'
            component.mkdir()
            (component / '.component.json').write_text('[]', encoding='ascii')
            self.assertFalse(updater._owned_component(component))
            stage = root / ('.update-' + 'b' * 32)
            stage.mkdir()
            (stage / '.stage.json').write_text('null', encoding='ascii')
            updater._clean_stages()
            self.assertTrue(component.is_dir())
            self.assertTrue(stage.is_dir())
