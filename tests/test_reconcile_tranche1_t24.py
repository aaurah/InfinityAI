"""Reconciliation regression tests: Tranche 1 signed principal must compose
with Tranches 2-4 internal-token transport auth (audit 2026-12-28).

The internal token authenticates the accounts *service*; the HMAC-signed
principal authenticates the end *user*. Neither may substitute for the
other: forwarded guest chat carrying the internal token must not gain
owner intents, owner rate-limit bypass, or the owner inference reserve.

Run: python3 -m unittest tests.test_reconcile_tranche1_t24 -v
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = (ROOT / 'termux-live/orahai-auto/pwa-v4/server.py').read_text()
ACCOUNTS = (ROOT / 'termux-live/orahai-accounts/server.py').read_text()
APP_TS = (ROOT / 'artifacts/api-server/src/app.ts').read_text()


class CompositionTest(unittest.TestCase):
    def test_intent_gate_uses_signed_chat_principal(self):
        self.assertIn(
            'principal.intent_allowed(intent,self.chat_principal())', ENGINE)
        self.assertNotIn(
            'principal.intent_allowed(intent,self.principal())', ENGINE)

    def test_single_transport_principal_definition(self):
        # The merge must not leave two principal() definitions where the
        # second silently overrides require_owner/is_owner semantics.
        self.assertEqual(ENGINE.count(' def principal(self):'), 1)
        self.assertEqual(ENGINE.count(' def chat_principal(self):'), 1)

    def test_internal_token_alone_is_not_owner(self):
        is_owner = ENGINE.split(' def is_owner(self):')[1].split(' def ')[0]
        self.assertIn("self.chat_principal()=='owner'", is_owner)
        return_line = [l for l in is_owner.splitlines()
                       if l.strip().startswith('return')][0]
        self.assertNotIn("'internal'", return_line)

    def test_accounts_forwarding_sends_both_credentials(self):
        self.assertIn('**security.internal_headers()', ACCOUNTS)
        self.assertIn('principal.sign_headers(chat_principal(self))', ACCOUNTS)
        # Web-search consent (M10) survives the merge.
        self.assertIn("'web_enabled':d.get('web_search') is True", ACCOUNTS)

    def test_app_ts_cors_allowlist_and_body_limit(self):
        self.assertIn('CORS_ALLOWED_ORIGINS', APP_TS)
        self.assertIn('CORS_ORIGIN', APP_TS)
        self.assertIn('express.json({ limit: "2mb" })', APP_TS)
        self.assertNotIn('cors()', APP_TS)


if __name__ == '__main__':
    unittest.main()
