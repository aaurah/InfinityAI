"""Tranche 1 regression tests (audit 2026-12-28: C1, H5).

Run: python3 -m unittest tests.test_tranche1 -v   (from repo root)
"""
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'termux-live/orahai-auto/pwa-v4'))
sys.path.insert(0, str(ROOT / 'termux-live/orahai-accounts'))
os.environ['ORAHAI_PRINCIPAL_KEY_FILE'] = str(
    Path(tempfile.mkdtemp()) / 'principal.key')

import principal  # noqa: E402
import background_chat  # noqa: E402


class PrincipalTest(unittest.TestCase):
    def test_signed_owner_verifies(self):
        self.assertEqual(principal.verify(principal.sign_headers('owner')), 'owner')
        self.assertEqual(principal.verify(principal.sign_headers('account')), 'account')
        self.assertEqual(principal.verify(principal.sign_headers('guest')), 'guest')

    def test_absent_headers_are_guest(self):
        self.assertEqual(principal.verify({}), 'guest')
        self.assertEqual(principal.verify({'X-Orah-Principal': 'owner'}), 'guest')

    def test_forged_signature_is_guest(self):
        h = principal.sign_headers('guest')
        h['X-Orah-Principal'] = 'owner'  # tamper after signing
        self.assertEqual(principal.verify(h), 'guest')
        h = principal.sign_headers('owner')
        h['X-Orah-Principal-Sig'] = '0' * 64
        self.assertEqual(principal.verify(h), 'guest')

    def test_stale_signature_is_guest(self):
        h = principal.sign_headers('owner')
        old = str(int(time.time()) - principal.MAX_AGE - 60)
        h['X-Orah-Principal-Ts'] = old
        h['X-Orah-Principal-Sig'] = principal._signature('owner', old)
        self.assertEqual(principal.verify(h), 'guest')

    def test_owner_intents_default_deny(self):
        for intent in principal.OWNER_INTENTS:
            self.assertFalse(principal.intent_allowed(intent, 'guest'), intent)
            self.assertFalse(principal.intent_allowed(intent, 'account'), intent)
            self.assertTrue(principal.intent_allowed(intent, 'owner'), intent)
        for intent in ('website_lookup', 'entity_lookup', 'image_read', None):
            self.assertTrue(principal.intent_allowed(intent, 'guest'), intent)


class FakeHandler:
    def __init__(self, body):
        raw = json.dumps(body).encode()
        self.headers = {'Origin': 'https://ai.orahdex.site',
                        'Content-Length': str(len(raw))}
        self.rfile = io.BytesIO(raw)
        self.result = None

    def err(self, status, msg):
        self.result = (status, {'error': msg})
        return self.result

    def response(self, status, body):
        self.result = (status, body)
        return self.result

    def device_bearer(self):
        return ''

    def session(self):
        return None, None


class BackgroundWedgeTest(unittest.TestCase):
    def setUp(self):
        background_chat.jobs.clear()

    def test_malformed_starts_do_not_wedge(self):
        # Audit H5: two starts with no payload used to occupy both slots.
        for i in range(2):
            h = FakeHandler({'key': f'{i:064x}'})
            background_chat.handle(h, '/account/background-start')
            self.assertEqual(h.result[0], 400)
        self.assertEqual(background_chat.jobs, {})
        # A valid start is still accepted afterwards.
        lines = [json.dumps({'delta': 'hi'}).encode() + b'\n',
                 json.dumps({'done': True}).encode() + b'\n']
        fake = mock.MagicMock()
        fake.__enter__.return_value = iter(lines)
        fake.__exit__.return_value = False
        with mock.patch.object(background_chat.urllib.request, 'urlopen',
                               return_value=fake):
            h = FakeHandler({'key': 'a' * 64,
                             'payload': {'message': 'hello'}})
            background_chat.handle(h, '/account/background-start')
            self.assertEqual(h.result[0], 200)
            for _ in range(50):
                if background_chat.jobs['a' * 64]['done']:
                    break
                time.sleep(0.02)
        self.assertTrue(background_chat.jobs['a' * 64]['done'])

    def test_wedged_job_expires(self):
        background_chat.jobs['b' * 64] = {
            'events': [], 'done': False,
            'time': time.time() - background_chat.JOB_TTL - 1, 'stop': False}
        background_chat._cleanup(time.time())
        self.assertNotIn('b' * 64, background_chat.jobs)


if __name__ == '__main__':
    unittest.main()
