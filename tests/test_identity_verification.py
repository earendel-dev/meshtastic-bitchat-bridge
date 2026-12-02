"""Regression checks for identity verification."""
import base64
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qsl, urlencode, urlsplit

from client_identity import ClientIdentity
from identity_verification import make_url, parse_url, VerificationSessions
from gui.widgets.verification import qr_image, decode_qr
from qt_test_app import APP


class VerificationTests(unittest.TestCase):
    def test_qr_roundtrip_decodes_real_image_and_checks_signature_and_age(self):
        """Regression coverage: qr roundtrip decodes real image and checks signature and age."""
        identity = ClientIdentity.generate()
        url = make_url(identity, 'test <name> 中文')
        self.assertEqual(decode_qr(qr_image(url)), url)
        self.assertEqual(parse_url(url)['peer'], identity.peer)
        pairs = dict(parse_qsl(urlsplit(url).query))
        pairs['nick'] = 'forged nickname'
        with self.assertRaises(Exception):
            parse_url('bitchat://verify?' + urlencode(pairs))
        with self.assertRaises(ValueError):
            parse_url(make_url(identity, 'test', now=time.time() - 301))
        with self.assertRaises(ValueError):
            parse_url(url + '&noise=' + identity.noise_public.hex())

    def test_live_response_requires_matching_peer_nonce_and_key_and_is_single_use(self):
        """Regression coverage: live response requires matching peer nonce and key and is single use."""
        identity = ClientIdentity.generate()
        scanner, owner = VerificationSessions(), VerificationSessions()
        peer = scanner.begin(make_url(identity, 'owner'))
        challenge = scanner.challenge(peer)
        answer = owner.answer('scanner-peer', challenge[1:], identity)
        self.assertIsNone(owner.answer('scanner-peer', challenge[1:], identity))
        self.assertFalse(scanner.complete('wrong-peer', answer[1:]))
        self.assertTrue(scanner.complete(peer, answer[1:]))
        self.assertFalse(scanner.complete(peer, answer[1:]))

    def test_own_qr_does_not_rotate_identity_and_wrong_private_owner_cannot_answer(self):
        """Regression coverage: own qr does not rotate identity and wrong private owner cannot answer."""
        identity, other = ClientIdentity.generate(), ClientIdentity.generate()
        one, two = make_url(identity, 'test'), make_url(identity, 'test')
        self.assertNotEqual(one, two)
        self.assertEqual(parse_url(one)['peer'], parse_url(two)['peer'])
        sessions = VerificationSessions()
        peer = sessions.begin(one)
        challenge = sessions.challenge(peer)
        self.assertIsNone(VerificationSessions().answer('scanner', challenge[1:], other))
