"""Unit/regression tests for accounts-server audit fixes (Tranches 2-3).

Run: python3 -m pytest termux-live/orahai-accounts/tests -q
  or: python3 termux-live/orahai-accounts/tests/test_accounts_security.py
All DBs/keys are temp files; network/subprocess are mocked.
"""
import base64, hashlib, io, json, os, secrets, shutil, sqlite3, sys, tempfile
import time, types, unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix='orahai-acct-test-'))
WORK = TMP / 'accounts'
WORK.mkdir()
for f in SRC.glob('*.py'):
    if f.name != 'background_chat.py':
        shutil.copy(f, WORK / f.name)
for name in ('index.html', 'account.js', 'account.css', 'growth.html',
             'growth.js', 'admin.html', 'admin.js', 'auth.js', 'connect.js',
             'developer.html', 'developer.js', 'developer.css',
             'settings.js', 'settings.css', 'manifest.webmanifest', 'sw.js'):
    (WORK / name).write_text('x')
os.environ['ORAHAI_DEVICE_KEY_FILE'] = str(TMP / 'device-key')
for mod in ('multi_thinking', 'load_manager', 'web_intel'):
    sys.modules.setdefault(mod, types.ModuleType(mod))
sys.modules['web_intel'].research = lambda q: {'results': []}
sys.path.insert(0, str(WORK))

import security  # noqa: E402
import server  # noqa: E402
import auth_routes, customer_api, handoff  # noqa: E402

ORIGIN = 'https://ai.orahdex.site'
server.LOCK = TMP / 'inference.lock'

def fast_digest(pw, salt):
    return hashlib.sha256(salt + pw.encode()).digest()

def make_g(**extra):
    g = {'db': server.db, 'digest': fast_digest, 'tokenhash': server.tokenhash,
         'limit': server.limit, 'ROOT': WORK, 'ORIGIN': ORIGIN,
         'auth_slot': server.auth_slot, 'WALLET_SEM': server.WALLET_SEM}
    g.update(extra)
    return g

class FakeHandler:
    """Minimal handler double for auth_routes/handoff/customer_api."""
    def __init__(self, body=None, headers=None, uid=None, token=None):
        raw = json.dumps(body).encode() if body is not None else b'{}'
        self.headers = {'Origin': ORIGIN, 'Content-Length': str(len(raw)),
                        'CF-Connecting-IP': '203.0.113.9'}
        self.headers.update(headers or {})
        self.rfile = io.BytesIO(raw)
        self._uid, self._token = uid, token
        self.status, self.payload, self.cookie = None, None, None
    def err(self, n, msg):
        self.status, self.payload = n, {'error': msg}
    def response(self, status, body, typ='application/json', cookie=None):
        self.status, self.payload, self.cookie = status, body, cookie
    def session(self):
        return self._uid, self._token

def call(module, path, body=None, **kw):
    h = FakeHandler(body, **kw)
    module.handle(h, path, make_g(), True) if module is customer_api \
        else module.handle(h, path, make_g())
    return h

def reset_db():
    with server.db() as c:
        for t in ('sessions', 'users', 'limits', 'auth_failures',
                  'email_tokens', 'wallet_challenges'):
            c.execute(f'DELETE FROM {t}')
        try:
            c.execute('DELETE FROM handoffs')
        except sqlite3.OperationalError:
            pass
        try:
            c.execute('DELETE FROM customer_keys')
        except sqlite3.OperationalError:
            pass
    with server.device_db() as d:
        d.execute('DELETE FROM devices')
    server._caches.clear()

class SecurityHelpers(unittest.TestCase):
    def test_bearer_encryption_roundtrip_and_tamper(self):
        enc = security.encrypt_bearer('Bearer secret-token-value')
        self.assertTrue(enc.startswith('enc1:'))
        self.assertNotIn('secret-token', enc)
        self.assertEqual(security.decrypt_bearer(enc), 'Bearer secret-token-value')
        raw = bytearray(base64.urlsafe_b64decode(enc[5:]))
        raw[-1] ^= 1
        tampered = 'enc1:' + base64.urlsafe_b64encode(bytes(raw)).decode()
        self.assertEqual(security.decrypt_bearer(tampered), '')
        self.assertEqual(security.decrypt_bearer('Bearer legacy'), 'Bearer legacy')

    def test_password_blocklist(self):
        for bad in ('password12345', 'qwertyuiop123', 'orahai2026!!',
                    'aaaaaaaaaaaa', 'aliceWonderland1'):
            self.assertFalse(security.password_ok(bad, 'alice@example.com'), bad)
        self.assertTrue(security.password_ok('Tr7!wqz9#Lm2xP', 'alice@example.com'))

    def test_csrf_matrix(self):
        allowed = (ORIGIN,)
        base = {'Origin': ORIGIN, 'CF-Connecting-IP': '203.0.113.1'}
        self.assertFalse(security.csrf_ok(base, allowed, '127.0.0.1'))
        self.assertTrue(security.csrf_ok({**base, 'X-Orah-Request': '1'},
                                         allowed, '127.0.0.1'))
        self.assertTrue(security.csrf_ok({**base, 'Sec-Fetch-Site': 'same-origin'},
                                         allowed, '127.0.0.1'))
        self.assertFalse(security.csrf_ok(
            {**base, 'Sec-Fetch-Site': 'cross-site'}, allowed, '127.0.0.1'))
        self.assertFalse(security.csrf_ok(
            {'Origin': 'https://evil.example', 'X-Orah-Request': '1'},
            allowed, '127.0.0.1'))
        # Internal loopback service call (background chat): no CF headers.
        self.assertTrue(security.csrf_ok({'Origin': ORIGIN}, allowed, '127.0.0.1'))

    def test_lock_seconds_progressive(self):
        self.assertEqual(security.lock_seconds(4), 0)
        self.assertEqual(security.lock_seconds(5), 30)
        self.assertEqual(security.lock_seconds(6), 60)
        self.assertEqual(security.lock_seconds(50), 900)

    def test_mcp_scope_check(self):
        with mock.patch.dict(os.environ, {'ORAHAI_MCP_REQUIRED_SCOPE': 'orahai:admin'}):
            self.assertFalse(security.mcp_initialize_ok({'serverInfo': {'name': 'x'}}))
            self.assertTrue(security.mcp_initialize_ok(
                {'scopes': ['orahai:admin'], 'serverInfo': {'name': 'x'}}))
            self.assertTrue(security.mcp_initialize_ok(
                {'scope': 'read orahai:admin'}))

    def test_cf_jwt_rs256(self):
        # Pure-python 1024-bit RSA keygen for a real signature check.
        def prime(bits):
            while True:
                n = secrets.randbits(bits) | (1 << (bits - 1)) | 1
                if all(pow(a, n - 1, n) == 1 for a in (2, 3, 5, 7, 11)):
                    return n
        p, q, e = prime(512), prime(512), 65537
        n, phi = p * q, (p - 1) * (q - 1)
        d = pow(e, -1, phi)
        b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip('=')
        jwks = {'keys': [{'kid': 'k1', 'n': b64(n.to_bytes(128, 'big')),
                          'e': b64(e.to_bytes(3, 'big'))}]}
        def token(claims):
            head = b64(json.dumps({'alg': 'RS256', 'kid': 'k1'}).encode())
            payload = b64(json.dumps(claims).encode())
            digest = hashlib.sha256(f'{head}.{payload}'.encode()).digest()
            prefix = bytes.fromhex('3031300d060960864801650304020105000420')
            em = b'\x00\x01' + b'\xff' * (128 - len(prefix) - 35) + b'\x00' + prefix + digest
            sig = pow(int.from_bytes(em, 'big'), d, n).to_bytes(128, 'big')
            return f'{head}.{payload}.{b64(sig)}'
        now = int(time.time())
        good = {'iss': 'https://team.cloudflareaccess.com', 'aud': 'aud1',
                'exp': now + 600, 'email': 'Owner@Example.com'}
        self.assertIsNotNone(security.verify_cf_jwt(
            token(good), jwks, good['iss'], 'aud1', 'owner@example.com',
            min_bits=512))
        self.assertIsNone(security.verify_cf_jwt(
            token({**good, 'exp': now - 1}), jwks, good['iss'], 'aud1',
            min_bits=512))
        self.assertIsNone(security.verify_cf_jwt(
            token(good), jwks, good['iss'], 'other-aud', min_bits=512))
        forged = token(good)[:-4] + 'AAAA'
        self.assertIsNone(security.verify_cf_jwt(
            forged, jwks, good['iss'], 'aud1', min_bits=512))

    def test_read_body_caps(self):
        h = FakeHandler({'x': 'y' * 100})
        with self.assertRaises(security.BodyError):
            security.read_body(h, 10)
        h = FakeHandler({'x': 1})
        self.assertIn(b'"x"', security.read_body(h, 100))

class AuthRoutes(unittest.TestCase):
    def setUp(self):
        reset_db()

    def signup(self, email='alice@example.com', pw='Tr7!wqz9#Lm2xP'):
        return call(auth_routes, '/account/signup', {'email': email, 'password': pw})

    def login(self, email='alice@example.com', pw='Tr7!wqz9#Lm2xP'):
        return call(auth_routes, '/account/login', {'email': email, 'password': pw})

    def test_signup_generic_no_enumeration_no_autologin(self):
        first, second = self.signup(), self.signup()
        self.assertEqual(first.status, 200)
        self.assertEqual(first.payload, second.payload)
        self.assertIsNone(first.cookie)
        self.assertIsNone(second.cookie)
        with server.db() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM users').fetchone()[0], 1)

    def test_signup_common_password_rejected(self):
        h = self.signup(pw='password12345')
        self.assertEqual(h.status, 400)

    def test_login_and_progressive_lockout(self):
        self.signup()
        self.assertEqual(self.login(pw='WrongPass123!').status, 401)
        ok = self.login()
        self.assertEqual(ok.status, 200)
        self.assertIn('__Host-orah_session=', ok.cookie)
        for _ in range(5):
            self.assertEqual(self.login(pw='WrongPass123!').status, 401)
        # Locked: even the correct password is refused for now.
        self.assertEqual(self.login().status, 429)

    def test_change_password_revokes_sessions(self):
        self.signup()
        cookie = self.login().cookie
        token = cookie.split('=', 1)[1].split(';')[0]
        with server.db() as c:
            uid = c.execute('SELECT id FROM users').fetchone()[0]
        h = call(auth_routes, '/account/change-password',
                 {'current_password': 'Tr7!wqz9#Lm2xP',
                  'new_password': 'NewPass!23456'}, uid=uid, token=token)
        self.assertEqual(h.status, 200)
        with server.db() as c:
            rows = c.execute('SELECT token FROM sessions WHERE uid=?',
                             (uid,)).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertNotEqual(rows[0][0], server.tokenhash(token))
        self.assertEqual(self.login(pw='Tr7!wqz9#Lm2xP').status, 401)
        self.assertEqual(self.login(pw='NewPass!23456').status, 200)

    def test_verification_token_flow(self):
        self.signup()
        with server.db() as c:
            uid = c.execute('SELECT id FROM users').fetchone()[0]
        captured = {}
        with mock.patch.object(auth_routes, '_deliver_token',
                               lambda e, p, t: captured.update(token=t)):
            h = call(auth_routes, '/account/request-verification', {}, uid=uid)
        self.assertEqual(h.status, 200)
        h = call(auth_routes, '/account/verify-email',
                 {'token': captured['token']})
        self.assertEqual(h.status, 200)
        # Single-use:
        h = call(auth_routes, '/account/verify-email',
                 {'token': captured['token']})
        self.assertEqual(h.status, 400)
        with server.db() as c:
            self.assertEqual(c.execute(
                'SELECT verified FROM users WHERE id=?', (uid,)).fetchone()[0], 1)

    def test_reset_disabled_is_generic(self):
        self.signup()
        h = call(auth_routes, '/account/request-reset',
                 {'email': 'alice@example.com'})
        self.assertEqual(h.status, 200)
        h = call(auth_routes, '/account/reset-password',
                 {'token': 'A' * 43, 'new_password': 'NewPass!23456'})
        self.assertEqual(h.status, 400)

class Handoff(unittest.TestCase):
    def setUp(self):
        reset_db()

    def test_binding_code_single_shot_and_confirm_address(self):
        start = call(handoff, '/account/handoff-start', {})
        self.assertEqual(start.status, 200)
        hid, claim, code = (start.payload['id'], start.payload['claim'],
                            start.payload['binding_code'])
        self.assertRegex(code, r'^\d{6}$')
        addr = '0x' + 'ab' * 20
        bad = call(handoff, '/account/handoff-challenge',
                   {'id': hid, 'address': addr, 'binding_code': '000000'
                    if code != '000000' else '111111'})
        self.assertEqual(bad.status, 403)
        ok = call(handoff, '/account/handoff-challenge',
                  {'id': hid, 'address': addr, 'binding_code': code})
        self.assertEqual(ok.status, 200)
        self.assertIn(code, ok.payload['message'])
        again = call(handoff, '/account/handoff-challenge',
                     {'id': hid, 'address': addr, 'binding_code': code})
        self.assertEqual(again.status, 409)  # single-shot, no overwrite
        sig = '0x' + 'cd' * 65
        with mock.patch.object(handoff.subprocess, 'run',
                               return_value=types.SimpleNamespace(
                                   returncode=0, stdout='OK')):
            approved = call(handoff, '/account/handoff-approve',
                            {'id': hid, 'signature': sig, 'binding_code': code})
        self.assertEqual(approved.status, 200)
        pending = call(handoff, '/account/handoff-claim',
                       {'id': hid, 'claim': claim})
        self.assertEqual(pending.payload['approving_address'], addr)
        self.assertTrue(pending.payload['requires_confirmation'])
        self.assertIsNone(pending.cookie)
        wrong = call(handoff, '/account/handoff-claim',
                     {'id': hid, 'claim': claim,
                      'confirm_address': '0x' + 'ef' * 20})
        self.assertEqual(wrong.status, 403)
        done = call(handoff, '/account/handoff-claim',
                    {'id': hid, 'claim': claim, 'confirm_address': addr})
        self.assertEqual(done.status, 200)
        self.assertIn('__Host-orah_session=', done.cookie)

    def test_attempt_cap_destroys_handoff(self):
        start = call(handoff, '/account/handoff-start', {})
        hid, code = start.payload['id'], start.payload['binding_code']
        wrong = '000000' if code != '000000' else '111111'
        for _ in range(5):
            call(handoff, '/account/handoff-challenge',
                 {'id': hid, 'address': '0x' + 'ab' * 20,
                  'binding_code': wrong})
        h = call(handoff, '/account/handoff-challenge',
                 {'id': hid, 'address': '0x' + 'ab' * 20,
                  'binding_code': code})
        self.assertEqual(h.status, 410)

class CustomerApi(unittest.TestCase):
    def setUp(self):
        reset_db()
        with server.db() as c:
            c.execute("INSERT INTO users(email,salt,digest,created,verified)"
                      " VALUES('dev@example.com',x'00',x'00',0,0)")
            self.uid = c.execute('SELECT id FROM users').fetchone()[0]

    def test_verified_gate_env(self):
        with mock.patch.dict(os.environ,
                             {'ORAHAI_REQUIRE_VERIFIED_FOR_API_KEYS': '1'}):
            h = call(customer_api, '/account/api-keys',
                     {'action': 'create'}, uid=self.uid)
            self.assertEqual(h.status, 403)
        h = call(customer_api, '/account/api-keys',
                 {'action': 'create'}, uid=self.uid)
        self.assertEqual(h.status, 200)
        self.assertTrue(h.payload['key'].startswith('orah_'))

    def test_invalid_request_does_not_consume_quota(self):
        h = call(customer_api, '/account/api-keys',
                 {'action': 'create'}, uid=self.uid)
        key = h.payload['key']
        bad = FakeHandler({'model': 'orah-pulse', 'max_tokens': 'lots',
                           'messages': [{'role': 'user', 'content': 'hi'}]},
                          headers={'Authorization': 'Bearer ' + key})
        customer_api.handle(bad, '/v1/chat/completions', make_g(), True)
        self.assertEqual(bad.status, 400)
        with server.db() as c:
            self.assertEqual(c.execute(
                "SELECT count(*) FROM limits WHERE k LIKE 'customer-day%'"
            ).fetchone()[0], 0)

class ServerHandler(unittest.TestCase):
    def setUp(self):
        reset_db()

    def make_h(self, path, body=None, headers=None, method='POST'):
        h = object.__new__(server.H)
        raw = json.dumps(body).encode() if body is not None else b''
        h.headers = {'Origin': ORIGIN, 'Content-Type': 'application/json',
                     'Content-Length': str(len(raw)),
                     'CF-Connecting-IP': '203.0.113.9',
                     'Sec-Fetch-Site': 'same-origin'}
        h.headers.update(headers or {})
        h.rfile, h.wfile = io.BytesIO(raw), io.BytesIO()
        h.path, h.command = path, method
        h.client_address = ('127.0.0.1', 12345)
        h._head_only, h._pending_cookie, h._chat_sem_held = False, None, False
        h.sent = []
        h.send_response = lambda s: h.sent.append(('status', s))
        h.send_header = lambda k, v: h.sent.append((k, v))
        h.end_headers = lambda: None
        h.connection = mock.Mock()
        return h

    def status_of(self, h):
        return next(v for k, v in h.sent if k == 'status')

    def test_sentinel_trusted_device_without_cookie_is_401(self):
        for path, body in (('/account/termux-install', {'package': 'jq'}),
                           ('/account/termux-mcp', {'method': 'ping'})):
            h = self.make_h(path, body,
                            {'Authorization': 'Bearer trusted-device'})
            server.H.do_POST(h)
            self.assertEqual(self.status_of(h), 401, path)

    def test_device_login_encrypts_and_shortens_expiry(self):
        token = 'Bearer ' + 'x' * 40
        h = self.make_h('/account/device-login', None,
                        {'Authorization': token, 'Content-Length': '0'})
        with mock.patch.object(server, 'mcp_validate', return_value=True):
            server.H.do_POST(h)
        self.assertEqual(self.status_of(h), 200)
        with server.device_db() as d:
            bearer, expires = d.execute(
                'SELECT bearer,expires FROM devices').fetchone()
        self.assertTrue(bearer.startswith('enc1:'))
        self.assertNotIn('x' * 40, bearer)
        self.assertLessEqual(expires - int(time.time()), 7 * 86400)
        self.assertGreater(expires - int(time.time()), 6 * 86400)

    def test_devices_revoke_all(self):
        token = 'Bearer ' + 'y' * 40
        h = self.make_h('/account/device-login', None,
                        {'Authorization': token, 'Content-Length': '0'})
        with mock.patch.object(server, 'mcp_validate', return_value=True):
            server.H.do_POST(h)
            cookie = next(v for k, v in h.sent if k == 'Set-Cookie')
            h2 = self.make_h('/account/devices', {'action': 'revoke-all'},
                             {'Cookie': cookie.split(';')[0]})
            server.H.do_POST(h2)
        self.assertEqual(self.status_of(h2), 200)
        with server.device_db() as d:
            self.assertEqual(d.execute(
                'SELECT count(*) FROM devices').fetchone()[0], 0)

    def test_growth_requires_revalidation(self):
        with server.device_db() as d:
            d.execute('INSERT INTO devices VALUES(?,?,?)',
                      (hashlib.sha256(b'devtoken').hexdigest(),
                       security.encrypt_bearer('Bearer ' + 'z' * 40),
                       int(time.time()) + 86400))
        # device cookie value is the pre-hash token; emulate by direct id:
        h = self.make_h('/account/growth', None,
                        {'Cookie': '__Host-orah_device=' + 'A' * 43},
                        method='GET')
        with mock.patch.object(server, 'mcp_validate', return_value=False):
            server.H.do_GET(h)
        self.assertEqual(self.status_of(h), 401)

    def test_models_minimised(self):
        h = self.make_h('/account/models', None, {}, method='GET')
        status = {'iphone_models': ['m1'], 'iphone_online': True,
                  'android_ready': False, 'android_installed': True,
                  'secret_topology': 'should-not-leak'}
        with mock.patch.object(server, 'provider_status', return_value=status):
            server.H.do_GET(h)
        body = json.loads(h.wfile.getvalue())
        self.assertEqual(body['installed'], ['orah-nexus'])
        self.assertNotIn('m1', json.dumps(body))
        self.assertEqual(body['providers'], {'online': True, 'model_count': 1,
                         'fallback_ready': False, 'fallback_installed': True})
        self.assertNotIn('secret_topology', json.dumps(body))

    def test_head_has_headers_no_body(self):
        h = self.make_h('/', None, {}, method='HEAD')
        server.H.do_HEAD(h)
        self.assertEqual(self.status_of(h), 200)
        self.assertEqual(h.wfile.getvalue(), b'')
        names = [k for k, v in h.sent]
        self.assertIn('Strict-Transport-Security', names)
        self.assertIn('Permissions-Policy', names)

    def test_csrf_blocks_browser_without_custom_header(self):
        h = self.make_h('/account/chat', {'message': 'hello'},
                        {'Sec-Fetch-Site': 'cross-site'})
        server.H.do_POST(h)
        self.assertEqual(self.status_of(h), 403)
        h = self.make_h('/account/chat', {'message': 'hello'},
                        {'Sec-Fetch-Site': 'cross-site',
                         'X-Orah-Request': '1'})
        with mock.patch.object(server, 'allowed_models', return_value={'auto'}):
            with mock.patch('urllib.request.urlopen') as up:
                up.return_value.__enter__.return_value = io.BytesIO(
                    json.dumps({'message': {'content': 'hi'},
                                'model': 'auto'}).encode())
                server.H.do_POST(h)
        self.assertEqual(self.status_of(h), 200)

    def test_model_allowlist(self):
        h = self.make_h('/account/chat',
                        {'message': 'hello', 'model': 'huge-vision-model'})
        with mock.patch.object(server, 'provider_status',
                               return_value={'iphone_models': ['m1'],
                                             'android_ready': False}):
            server.H.do_POST(h)
        self.assertEqual(self.status_of(h), 400)

    def test_session_idle_and_rotation(self):
        with server.db() as c:
            c.execute("INSERT INTO users(email,salt,digest,created,verified)"
                      " VALUES('s@example.com',x'00',x'00',0,1)")
            uid = c.execute('SELECT id FROM users').fetchone()[0]
            now = int(time.time())
            old = secrets.token_urlsafe(32)
            c.execute('INSERT INTO sessions(token,uid,expires,created,last_seen)'
                      ' VALUES(?,?,?,?,?)',
                      (server.tokenhash(old), uid, now + 86400,
                       now - 90000, now - 10))
            idle = secrets.token_urlsafe(32)
            c.execute('INSERT INTO sessions(token,uid,expires,created,last_seen)'
                      ' VALUES(?,?,?,?,?)',
                      (server.tokenhash(idle), uid, now + 86400,
                       now - 100, now - 90000))
        h = self.make_h('/account/me', None,
                        {'Cookie': '__Host-orah_session=' + old}, method='GET')
        server.H.do_GET(h)
        self.assertEqual(self.status_of(h), 200)
        self.assertTrue(any(k == 'Set-Cookie' for k, v in h.sent))  # rotated
        h = self.make_h('/account/me', None,
                        {'Cookie': '__Host-orah_session=' + idle}, method='GET')
        server.H.do_GET(h)
        self.assertFalse(json.loads(h.wfile.getvalue())['signedIn'])

    def test_internal_token_header_forwarded(self):
        with mock.patch.dict(os.environ, {'ORAHAI_INTERNAL_TOKEN': 'sekret'}):
            self.assertEqual(security.internal_headers(),
                             {'X-Orah-Internal-Token': 'sekret'})
        self.assertEqual(security.internal_headers(), {})

if __name__ == '__main__':
    unittest.main(verbosity=2)
