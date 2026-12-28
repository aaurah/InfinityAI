"""Mocked unit tests for audit Tranches 2-4 engine guards.

Run: python3 -m unittest discover -s tests -v   (from pwa-v4/)
No network, no owner_password/studio deps: those modules are stubbed.
"""
import base64, email.message, http.client, importlib.util, io, json, os, pathlib
import subprocess, sys, tempfile, threading, time, types, unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# --- stubs for modules absent from the repo copy / heavy deps ---
def _stub(name, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    return mod

_stub('owner_password', valid=lambda h: h == 'Basic good')
_stub('studio_tools', export_file=lambda *a: {}, extract_file_isolated=lambda *a: 'text')
_stub('selfdev', intent=lambda q: None, css=lambda c: '', current=lambda: {},
      preview=lambda i: b'', proposal=lambda i: {'after': {}}, listing=lambda: {},
      audit=lambda: {'passed': True, 'checks': []}, propose=lambda *a: {},
      apply=lambda *a: {}, rollback=lambda *a: {}, validate=lambda x: x)
_stub('selfdev_code', generate=lambda *a: {}, listing=lambda: [], read=lambda i: {})

import guard, access_guard, github_web_auth as webauth  # noqa: E402
import server  # noqa: E402

TOKEN = 't' * 40


def handler(headers=None, command='POST', peer='127.0.0.1'):
    h = server.Handler.__new__(server.Handler)
    msg = email.message.Message()
    for k, v in (headers or {}).items():
        msg[k] = v
    h.headers = msg
    h.command = command
    h.client_address = (peer, 12345)
    h._auth_failed = False
    return h


def loopback(**extra):
    base = {'Host': '127.0.0.1:%d' % server.PORT}
    base.update(extra)
    return base


class TokenState(unittest.TestCase):
    def test_unset_ok_invalid(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(guard.internal_token_state()[0], 'unset')
        with mock.patch.dict(os.environ, {'ORAHAI_INTERNAL_TOKEN': TOKEN}, clear=True):
            self.assertEqual(guard.internal_token_state()[0], 'ok')
            self.assertTrue(guard.internal_token_valid(TOKEN))
            self.assertFalse(guard.internal_token_valid(TOKEN + 'x'))
            self.assertFalse(guard.internal_token_valid(''))
        with mock.patch.dict(os.environ, {'ORAHAI_INTERNAL_TOKEN': 'short'}, clear=True):
            self.assertEqual(guard.internal_token_state()[0], 'invalid')

    def test_token_file_permissions(self):
        with tempfile.TemporaryDirectory() as td:
            f = pathlib.Path(td) / 'token'
            f.write_text(TOKEN)
            os.chmod(f, 0o644)
            with mock.patch.dict(os.environ, {'ORAHAI_INTERNAL_TOKEN_FILE': str(f)}, clear=True):
                self.assertEqual(guard.internal_token_state()[0], 'invalid')
            os.chmod(f, 0o600)
            with mock.patch.dict(os.environ, {'ORAHAI_INTERNAL_TOKEN_FILE': str(f)}, clear=True):
                self.assertEqual(guard.internal_token_state(), ('ok', TOKEN))


class OwnerGate(unittest.TestCase):
    def test_loopback_legacy_only_when_unconfigured(self):
        h = handler(loopback(Origin='http://127.0.0.1:%d' % server.PORT))
        with mock.patch.dict(os.environ, {}, clear=True):
            h.require_owner()  # no lockout on auto-deploy
        with mock.patch.dict(os.environ, {'ORAHAI_INTERNAL_TOKEN': TOKEN}, clear=True):
            with self.assertRaises(server.APIError) as ctx:
                h.require_owner()
            self.assertEqual(ctx.exception.status, 401)

    def test_internal_token_and_guest_principal(self):
        with mock.patch.dict(os.environ, {'ORAHAI_INTERNAL_TOKEN': TOKEN}, clear=True):
            owner = handler(loopback(**{'X-Orah-Internal-Token': TOKEN}))
            self.assertEqual(owner.principal(), 'internal')
            owner.require_owner()
            guest = handler(loopback())  # accounts-forwarded, no Origin
            self.assertEqual(guest.principal(), 'loopback-service')
            self.assertFalse(guest.is_owner())
            with self.assertRaises(server.APIError):
                guest.require_owner()

    def test_invalid_configured_token_fails_closed(self):
        h = handler(loopback(Origin='http://127.0.0.1:%d' % server.PORT))
        with mock.patch.dict(os.environ, {'ORAHAI_INTERNAL_TOKEN': 'short'}, clear=True):
            with self.assertRaises(server.APIError):
                h.require_owner()


class PublicHostAuth(unittest.TestCase):
    def public(self, **extra):
        base = {'Host': access_guard.HOST, 'Origin': 'https://' + access_guard.HOST,
                'Authorization': 'Basic good'}
        base.update(extra)
        return handler(base, peer='203.0.113.9')

    def setUp(self):
        server.AUTH_GUARD = guard.AuthGuard(max_failures=3, window_s=300, lockout_s=300)

    def test_password_only_when_cf_unset(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertTrue(self.public().permitted())
            self.assertFalse(self.public(Authorization='Basic bad').permitted())

    def test_partial_cf_config_fails_closed(self):
        with mock.patch.dict(os.environ, {'CF_ACCESS_ISSUER': 'https://team.cloudflareaccess.com'}, clear=True):
            self.assertTrue(access_guard.partially_configured())
            self.assertFalse(access_guard.configured())
            self.assertFalse(self.public().permitted())

    def test_cf_configured_requires_jwt(self):
        env = {'CF_ACCESS_ISSUER': 'https://team.cloudflareaccess.com',
               'CF_ACCESS_AUD': 'a' * 32, 'ORAHAI_OWNER_EMAIL': 'Owner@Example.com'}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertTrue(access_guard.configured())
            self.assertFalse(self.public().permitted())  # no JWT header
            with mock.patch.object(access_guard, 'validate', return_value=True):
                self.assertTrue(self.public(**{'Cf-Access-Jwt-Assertion': 'x.y.z'}).permitted())

    def test_lockout_after_failures(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            for _ in range(3):
                self.assertFalse(self.public(Authorization='Basic bad').permitted())
            with self.assertRaises(server.APIError) as ctx:
                self.public().permitted()
            self.assertEqual(ctx.exception.status, 429)

    def test_access_guard_claims(self):
        env = {'CF_ACCESS_ISSUER': 'https://team.cloudflareaccess.com',
               'CF_ACCESS_AUD': 'a' * 32, 'ORAHAI_OWNER_EMAIL': 'owner@example.com'}
        def b64(obj):
            return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip('=')
        now = int(time.time())
        header = {'alg': 'RS256', 'kid': 'kid1', 'typ': 'JWT'}
        claims = {'iss': env['CF_ACCESS_ISSUER'], 'aud': ['a' * 32], 'type': 'app',
                  'email': 'OWNER@example.com', 'sub': '1', 'exp': now + 3600, 'iat': now}
        token = b64(header) + '.' + b64(claims) + '.' + b64({'s': 1})
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(access_guard, 'keys', return_value={'kid': 'kid1'}), \
                mock.patch.object(access_guard.subprocess, 'run',
                                  return_value=types.SimpleNamespace(returncode=0)):
            access_guard._RESULT_CACHE.clear()
            self.assertTrue(access_guard.validate(token))  # email casefolded
            bad = dict(claims, iss='https://evil.example.com')
            access_guard._RESULT_CACHE.clear()
            self.assertFalse(access_guard.validate(b64(header) + '.' + b64(bad) + '.' + b64({'s': 1})))


class Limits(unittest.TestCase):
    def test_rate_limiter(self):
        rl = guard.RateLimiter(2, 60)
        self.assertTrue(rl.allow('k', now=100))
        self.assertTrue(rl.allow('k', now=101))
        self.assertFalse(rl.allow('k', now=102))
        self.assertTrue(rl.allow('k', now=161))

    def test_inference_gate_owner_reserve(self):
        gate = guard.InferenceGate(total=2)
        self.assertTrue(gate.acquire(owner=False, timeout_s=0))
        self.assertFalse(gate.acquire(owner=False, timeout_s=0))  # reserve held
        self.assertTrue(gate.acquire(owner=True, timeout_s=0))
        gate.release(); gate.release()
        self.assertEqual(gate.active, 0)

    def test_body_caps_and_audio_magic(self):
        self.assertLess(server.body_cap('/api/mcp'), server.body_cap('/api/chat'))
        self.assertTrue(server.audio_magic_ok(b'RIFF....WAVE'))
        self.assertTrue(server.audio_magic_ok(bytes.fromhex('1a45dfa3') + b'x'))
        self.assertFalse(server.audio_magic_ok(b'<html>nope</html>'))

    def test_read_json_capped(self):
        self.assertEqual(server.read_json_capped(io.BytesIO(b'{"a":1}')), {'a': 1})
        with self.assertRaises(server.APIError):
            server.read_json_capped(io.BytesIO(b'x' * 100), limit=10)

    def test_model_allowlist(self):
        with mock.patch.dict(os.environ, {'ORAHAI_ALLOWED_MODELS': 'm1,m2'}, clear=True):
            self.assertTrue(guard.model_allowed('m1', server.AUTO))
            self.assertTrue(guard.model_allowed(server.AUTO, server.AUTO))
            self.assertFalse(guard.model_allowed('huge-model', server.AUTO))
            with self.assertRaises(server.APIError):
                server.choose('huge-model', [{'role': 'user', 'content': 'hi'}], 'auto')


class Conversations(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.old_root = server.ROOT
        server.ROOT = pathlib.Path(self.td.name)

    def tearDown(self):
        server.ROOT = self.old_root
        self.td.cleanup()

    def test_store_drops_system_and_delete_tombstone(self):
        sid = 'session-123456'
        server.store(sid, [{'role': 'system', 'content': 'secret sys'},
                           {'role': 'user', 'content': 'hi'}], 'hello')
        hist = server.history(sid)
        self.assertEqual([m['role'] for m in hist], ['user', 'assistant'])
        self.assertTrue(server.delete_conversation(sid)['deleted'])
        server.store(sid, [{'role': 'user', 'content': 'again'}], 'no')
        self.assertEqual(server.history(sid), [])  # tombstone blocks resurrection
        mode = os.stat(server.ROOT / 'conversations.db').st_mode & 0o777
        self.assertEqual(mode, 0o600)


class IssuePrincipal(unittest.TestCase):
    def test_prepare_commit_bound_to_principal(self):
        webauth.session = {'token': 'x', 'account': 'a', 'mode': 'write',
                           'expires': time.monotonic() + 600}
        webauth.approval = None
        with mock.patch.object(webauth, 'repos',
                               return_value={'repositories': [{'name': 'o/r', 'issue_write': True}]}), \
                mock.patch.object(webauth, 'request',
                                  return_value={'number': 1, 'html_url': 'https://github.com/o/r/issues/1'}):
            prep = webauth.prepare('o/r', 't', 'b', principal='internal:abc')
            with self.assertRaises(webauth.AuthError):
                webauth.commit(prep['id'], True, principal='loopback-service')
            out = webauth.commit(prep['id'], True, principal='internal:abc')
            self.assertTrue(out['created'])


class LegacyGateway(unittest.TestCase):
    def load(self):
        spec = importlib.util.spec_from_file_location(
            'legacy_server_v2', ROOT.parent / 'server_v2.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_disabled_by_default_enabled_with_token(self):
        mod = self.load()
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(mod.legacy_enabled())
        with mock.patch.dict(os.environ, {'ORAHAI_LEGACY_GATEWAY': '1',
                                          'ORAHAI_INTERNAL_TOKEN': TOKEN}, clear=True):
            self.assertTrue(mod.legacy_enabled())
            h = types.SimpleNamespace(headers={'X-Orah-Internal-Token': TOKEN})
            self.assertTrue(mod.legacy_authorized(h))
            h.headers = {'X-Orah-Internal-Token': 'wrong'}
            self.assertFalse(mod.legacy_authorized(h))


class StudioIsolation(unittest.TestCase):
    def load_studio(self):
        _stub('pypdf', PdfReader=object)
        _stub('openpyxl', Workbook=object, load_workbook=lambda *a, **k: None)
        spec = importlib.util.spec_from_file_location('studio_tools_real', ROOT / 'studio_tools.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_docx_dtd_rejected(self):
        import zipfile
        mod = self.load_studio()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('word/document.xml',
                       '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "boom">]><w:document/>')
        encoded = base64.b64encode(buf.getvalue()).decode()
        with self.assertRaises(ValueError):
            mod.extract_file('a.docx', encoded)

    def test_isolated_timeout_and_success(self):
        mod = self.load_studio()
        with mock.patch.object(mod.subprocess, 'run',
                               side_effect=subprocess.TimeoutExpired('x', 20)):
            with self.assertRaises(ValueError):
                mod.extract_file_isolated('a.txt', 'aGk=')
        ok = types.SimpleNamespace(returncode=0, stdout=json.dumps({'text': 'hi'}).encode())
        with mock.patch.object(mod.subprocess, 'run', return_value=ok):
            self.assertEqual(mod.extract_file_isolated('a.txt', 'aGk='), 'hi')


class HttpSurface(unittest.TestCase):
    """Real socket round-trip with provider calls mocked out."""

    @classmethod
    def setUpClass(cls):
        cls.srv = server.BoundedServer(('127.0.0.1', 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        cls.old_port = server.PORT
        server.PORT = cls.port
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        server.PORT = cls.old_port

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        hdrs = {'Host': '127.0.0.1:%d' % self.port}
        hdrs.update(headers or {})
        conn.request(method, path, body=body, headers=hdrs)
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, dict(r.getheaders()), data

    def test_owner_endpoint_requires_token_when_configured(self):
        with mock.patch.dict(os.environ, {'ORAHAI_INTERNAL_TOKEN': TOKEN}, clear=True):
            status, headers, _ = self.req('GET', '/api/conversations')
            self.assertEqual(status, 401)
            self.assertIn('Content-Security-Policy', headers)
            self.assertNotIn('Python', headers.get('Server', ''))
            with tempfile.TemporaryDirectory() as td, \
                    mock.patch.object(server, 'ROOT', pathlib.Path(td)):
                status, _, data = self.req(
                    'GET', '/api/conversations',
                    headers={'X-Orah-Internal-Token': TOKEN})
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(data), {'conversations': []})

    def test_health_minimised_and_head(self):
        with mock.patch.dict(os.environ, {'ORAHAI_INTERNAL_TOKEN': TOKEN}, clear=True), \
                mock.patch.object(server, 'registry', return_value={'m': {}}), \
                mock.patch.object(server, 'search_ready', return_value=True), \
                mock.patch.object(server.hybrid_router, 'discover',
                                  return_value={'android_online': False}):
            status, headers, data = self.req('GET', '/health')
            self.assertEqual(status, 200)
            body = json.loads(data)
            self.assertNotIn('version', body)
            self.assertNotIn('mcp_urls', body)
            self.assertNotIn('available_mib', body)  # non-owner minimised
            status, headers, data = self.req('HEAD', '/health')
            self.assertEqual(status, 200)
            self.assertEqual(data, b'')
            self.assertIn('X-Content-Type-Options', headers)

    def test_body_cap_enforced(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            status, _, _ = self.req('POST', '/api/search',
                                    body=json.dumps({'query': 'x' * 70000}),
                                    headers={'Content-Type': 'application/json'})
            self.assertEqual(status, 413)


if __name__ == '__main__':
    unittest.main()
