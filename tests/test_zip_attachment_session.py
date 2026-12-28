"""Zip attachment session regression (2026-12-28).

Bug: 31.2MB OrahDEX.zip indexed OK, then background chat "Audit it" ->
"Invalid or expired attachment". The background worker forwarded only the
signed principal, no session cookies, so the internal chat call recomputed
a brand-new guest owner (or account:None) and ownership check failed.

Fix: worker signs the stable owner key with the principal, fresh at run
time; accounts server honours only HMAC-valid signed owner keys.

Run: python3 -m unittest tests.test_zip_attachment_session -v
"""
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'termux-live/orahai-auto/pwa-v4'))
sys.path.insert(0, str(ROOT / 'termux-live/orahai-accounts'))
os.environ['ORAHAI_PRINCIPAL_KEY_FILE'] = str(
    Path(tempfile.mkdtemp()) / 'principal.key')

import principal  # noqa: E402
import background_chat  # noqa: E402
import attachments as A  # noqa: E402

tmp = tempfile.mkdtemp(prefix='att-session-')
A.STORE = Path(tmp) / 'store'
A.DB = Path(tmp) / 'attachments.db'

GUEST = 'guest:' + hashlib.sha256(b'A' * 43).hexdigest()
OTHER = 'guest:' + hashlib.sha256(b'B' * 43).hexdigest()


def make_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('app.py', 'def audit_me():\n    return 42\n')
        z.writestr('README.md', '# OrahDEX\n')
    return buf.getvalue()


class SignedOwnerKeyTest(unittest.TestCase):
    def test_roundtrip_all_principals(self):
        for who, key in [('guest', GUEST), ('account', 'account:7'),
                         ('owner', 'owner:' + 'a' * 64)]:
            h = principal.sign_headers(who, key)
            self.assertEqual(principal.verify_owner(h), (who, key))
            self.assertEqual(principal.verify(h), who)

    def test_tampered_owner_key_rejected(self):
        h = principal.sign_headers('guest', GUEST)
        h['X-Orah-Owner-Key'] = OTHER  # steal another guest's attachment
        self.assertEqual(principal.verify_owner(h), ('guest', None))

    def test_forged_owner_principal_rejected(self):
        h = principal.sign_headers('guest', GUEST)
        h['X-Orah-Principal'] = 'owner'
        h['X-Orah-Owner-Key'] = 'owner:' + 'a' * 64
        self.assertEqual(principal.verify_owner(h), ('guest', None))

    def test_prefix_mismatch_not_signed(self):
        h = principal.sign_headers('guest', 'owner:' + 'a' * 64)
        self.assertNotIn('X-Orah-Owner-Key', h)
        self.assertEqual(principal.verify_owner(h), ('guest', None))

    def test_legacy_headers_still_verify(self):
        h = principal.sign_headers('account')
        self.assertEqual(principal.verify_owner(h), ('account', None))


class BackgroundAttachmentTest(unittest.TestCase):
    def setUp(self):
        background_chat.jobs.clear()
        code, p = A.store_upload(make_zip(), 'OrahDEX.zip', 'guest', GUEST)
        self.assertEqual(code, 201, p)
        self.aid = p['id']

    def _run_and_capture(self, who, owner):
        captured = {}

        class Resp:
            def __enter__(self):
                return iter([json.dumps({'done': True}).encode() + b'\n'])

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=None):
            captured['headers'] = dict(req.header_items())
            captured['payload'] = json.loads(req.data)
            return Resp()

        job = {'events': [], 'done': False, 'time': time.time() - 3600,
               'state_time': time.time() - 3600, 'state': 'running',
               'stop': False, 'owner': owner, 'who': who, 'seq': 1,
               'payload': {'message': 'Audit it',
                           'attachment_ids': [self.aid]}}
        background_chat.jobs['k' * 64] = job
        with mock.patch.object(background_chat.urllib.request, 'urlopen',
                               fake_urlopen):
            background_chat._run(job)
        return captured

    def test_background_forwards_signed_owner_and_resolves(self):
        cap = self._run_and_capture('guest', GUEST)
        headers = {k.lower(): v for k, v in cap['headers'].items()}
        signed = {'X-Orah-Principal': headers['x-orah-principal'],
                  'X-Orah-Principal-Ts': headers['x-orah-principal-ts'],
                  'X-Orah-Principal-Sig': headers['x-orah-principal-sig'],
                  'X-Orah-Owner-Key': headers['x-orah-owner-key']}
        who, key = principal.verify_owner(signed)
        self.assertEqual((who, key), ('guest', GUEST))
        # Signature is fresh at run time even though job queued an hour.
        self.assertLess(abs(time.time() - int(signed['X-Orah-Principal-Ts'])),
                        principal.MAX_AGE)
        ctx = A.context_for([self.aid], key, who, 'Audit it')
        self.assertIsNotNone(ctx)
        self.assertIn('app.py', ctx)

    def test_other_principal_still_rejected(self):
        self.assertIsNone(A.context_for([self.aid], OTHER, 'guest', 'Audit'))
        cap = self._run_and_capture('guest', OTHER)
        headers = {k.lower(): v for k, v in cap['headers'].items()}
        self.assertEqual(headers['x-orah-owner-key'], OTHER)
        self.assertIsNone(
            A.context_for([self.aid], headers['x-orah-owner-key'],
                          'guest', 'Audit'))

    def test_server_honours_signed_owner_key(self):
        server = (ROOT / 'termux-live/orahai-accounts/server.py').read_text()
        self.assertIn('principal.verify_owner(h.headers)', server)
        self.assertIn("'account:unsigned'", server)
        self.assertIn("'owner:unsigned'", server)


if __name__ == '__main__':
    unittest.main()
