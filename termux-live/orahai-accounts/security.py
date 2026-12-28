"""Shared security helpers for the OrahAI accounts server (stdlib only).

Operator environment (all optional; unset = previous behaviour unless noted):
  ORAHAI_INTERNAL_TOKEN      Shared secret sent as X-Orah-Internal-Token on
                             accounts->engine forwarding. Set the same value
                             on the engine and require it there (Tranche 1).
  ORAHAI_DEVICE_KEY          Key material for encrypting trusted-device
                             bearers at rest: 64 hex chars, base64 of 32
                             bytes, or a passphrase >=32 chars (SHA-256
                             derived). Takes precedence over the key file.
  ORAHAI_DEVICE_KEY_FILE     Path to a 0600 key file OUTSIDE the accounts DB
                             directory. Default ~/.config/orahai/device-key;
                             auto-generated 0600 on first use if missing.
                             Losing/rotating it invalidates stored devices
                             (graceful re-login), it never exposes bearers.
  ORAHAI_CSRF_RELAXED=1      Escape hatch: Origin-only CSRF (pre-fix mode).
  ORAHAI_CF_ACCESS_ISSUER    e.g. https://<team>.cloudflareaccess.com
  ORAHAI_CF_ACCESS_AUD       Access application audience tag. When BOTH are
                             set, admin/device/growth endpoints additionally
                             require a valid Cf-Access-Jwt-Assertion
                             (fail-closed). Unset = no CF Access check here.
  ORAHAI_CF_ACCESS_EMAIL     Optional: required email claim (case-insensitive).
  ORAHAI_MCP_REQUIRED_SCOPE  If set, MCP initialize result must advertise this
                             scope or admin/install/device auth fails closed.
  ORAHAI_MCP_EXPECTED_SERVER If set, initialize serverInfo.name must match.
  ORAHAI_REQUIRE_VERIFIED_FOR_API_KEYS=1
                             Block API-key creation until email verified.
  ORAHAI_PASSWORD_RESET_ENABLED=1 + ORAHAI_MAIL_WEBHOOK_URL
                             Enable reset/verification token delivery: the
                             server POSTs {to,purpose,token} JSON to the
                             webhook (operator-run mailer). Without a
                             webhook no token leaves the server.
Never log bearer tokens, passwords, or session/API tokens.
"""
import base64, hashlib, hmac, json, os, re, secrets, sys, threading, time
import urllib.request
from pathlib import Path

def env_flag(name):
    return os.environ.get(name, '').strip().lower() in ('1', 'true', 'yes', 'on')

def log_event(event, **fields):
    """Structured auth/security log to stderr; values must never be secrets."""
    safe = {k: str(v)[:80] for k, v in fields.items()}
    print(json.dumps({'ts': int(time.time()), 'event': event, **safe}),
          file=sys.stderr, flush=True)

def internal_headers():
    token = os.environ.get('ORAHAI_INTERNAL_TOKEN', '')
    return {'X-Orah-Internal-Token': token} if token else {}

# ---------------------------------------------------------------- body reads
class BodyError(ValueError):
    pass

def read_body(h, max_bytes, deadline_s=30):
    """Read exactly Content-Length bytes with a total deadline (slowloris)."""
    raw = h.headers.get('Content-Length')
    if raw is None:
        raise BodyError('length required')
    try:
        n = int(raw)
    except ValueError:
        raise BodyError('bad length')
    if n < 0 or n > max_bytes:
        raise BodyError('too large')
    deadline = time.monotonic() + deadline_s
    chunks, got = [], 0
    while got < n:
        if time.monotonic() > deadline:
            raise BodyError('deadline')
        chunk = h.rfile.read(min(65536, n - got))
        if not chunk:
            raise BodyError('truncated')
        chunks.append(chunk); got += len(chunk)
    return b''.join(chunks)

def read_capped(stream, cap):
    """Read an upstream body, refusing anything over cap bytes."""
    data = stream.read(cap + 1)
    if len(data) > cap:
        raise BodyError('upstream too large')
    return data

def load_json_capped(stream, cap):
    return json.loads(read_capped(stream, cap))

# ---------------------------------------------------------------- CSRF (M13)
def csrf_ok(headers, allowed_origins, client_ip=''):
    """State-changing POST gate: exact Origin AND (custom header OR
    Sec-Fetch-Site: same-origin OR internal service call).

    The current frontend sends neither X-Orah-Request nor (on old webviews)
    Sec-Fetch-Site; modern browsers send Sec-Fetch-Site on same-origin
    fetch, so the UI keeps working, and the frontend should add
    'X-Orah-Request: 1' to every POST. Internal loopback calls (background
    chat -> chat-stream) carry no Cloudflare headers; browser traffic via
    the tunnel always has CF-Connecting-IP added by Cloudflare, so its
    absence + loopback peer identifies a local service, not a browser.
    """
    origin = headers.get('Origin')
    if origin not in allowed_origins:
        return False
    if env_flag('ORAHAI_CSRF_RELAXED'):
        return True
    if headers.get('X-Orah-Request'):
        return True
    if headers.get('Sec-Fetch-Site') == 'same-origin':
        return True
    internal = os.environ.get('ORAHAI_INTERNAL_TOKEN', '')
    given = headers.get('X-Orah-Internal-Token', '')
    if internal and given and hmac.compare_digest(given, internal):
        return True
    if client_ip in ('127.0.0.1', '::1') and not headers.get('CF-Connecting-IP') \
            and not headers.get('X-Forwarded-For'):
        return True
    return False

# ------------------------------------------------- trusted-device encryption
_key_cache = {'key': None, 'tried': False}
_key_lock = threading.Lock()

def _derive_key(material):
    material = material.strip()
    if re.fullmatch(r'[0-9a-fA-F]{64}', material):
        return bytes.fromhex(material)
    try:
        raw = base64.b64decode(material, validate=True)
        if len(raw) == 32:
            return raw
    except Exception:
        pass
    if len(material) >= 32:
        return hashlib.sha256(material.encode()).digest()
    return None

def device_key():
    """32-byte key from env or key file outside the DB dir; auto-generate
    the file (0600) on first use. Returns None only if neither works, in
    which case callers fall back to plaintext with a loud log line."""
    with _key_lock:
        if _key_cache['tried']:
            return _key_cache['key']
        _key_cache['tried'] = True
        key = None
        env = os.environ.get('ORAHAI_DEVICE_KEY', '')
        if env:
            key = _derive_key(env)
            if key is None:
                log_event('device_key_env_invalid')
        if key is None:
            path = Path(os.environ.get(
                'ORAHAI_DEVICE_KEY_FILE',
                str(Path.home() / '.config' / 'orahai' / 'device-key')))
            try:
                if path.exists():
                    key = _derive_key(path.read_text())
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    raw = secrets.token_bytes(32)
                    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    with os.fdopen(fd, 'w') as f:
                        f.write(raw.hex() + '\n')
                    os.chmod(path, 0o600)
                    key = raw
                    log_event('device_key_generated', path=str(path))
            except Exception as e:
                log_event('device_key_file_failed', error=type(e).__name__)
        _key_cache['key'] = key
        return key

def _keystream(key, nonce, length):
    out, counter = b'', 0
    while len(out) < length:
        out += hmac.new(key, nonce + counter.to_bytes(4, 'big'),
                        hashlib.sha256).digest()
        counter += 1
    return out[:length]

def encrypt_bearer(plaintext):
    """Encrypt-then-MAC (HMAC-SHA256 stream + tag). Returns 'enc1:...' or
    the plaintext unchanged if no key is available (logged)."""
    key = device_key()
    if key is None:
        log_event('device_bearer_plaintext_no_key')
        return plaintext
    enc_key = hmac.new(key, b'orahai-device-enc', hashlib.sha256).digest()
    mac_key = hmac.new(key, b'orahai-device-mac', hashlib.sha256).digest()
    nonce = secrets.token_bytes(16)
    data = plaintext.encode()
    ct = bytes(a ^ b for a, b in zip(data, _keystream(enc_key, nonce, len(data))))
    tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    return 'enc1:' + base64.urlsafe_b64encode(nonce + tag + ct).decode()

def is_encrypted(value):
    return isinstance(value, str) and value.startswith('enc1:')

def decrypt_bearer(value):
    """Plaintext legacy values pass through (caller re-encrypts). Encrypted
    values that fail verification return '' (graceful re-login)."""
    if not is_encrypted(value):
        return value
    key = device_key()
    if key is None:
        return ''
    try:
        raw = base64.urlsafe_b64decode(value[5:].encode())
        nonce, tag, ct = raw[:16], raw[16:48], raw[48:]
        mac_key = hmac.new(key, b'orahai-device-mac', hashlib.sha256).digest()
        expect = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expect):
            log_event('device_bearer_decrypt_failed')
            return ''
        enc_key = hmac.new(key, b'orahai-device-enc', hashlib.sha256).digest()
        return bytes(a ^ b for a, b in zip(ct, _keystream(enc_key, nonce, len(ct)))).decode()
    except Exception:
        return ''

# ---------------------------------------------------------------- passwords
COMMON_PASSWORDS = frozenset('''
password password1 password123 passw0rd qwerty qwerty123 qwertyuiop
123456789 1234567890 12345678 1234567 111111111 000000000 abc123456
iloveyou princess dragon monkey football baseball superman batman
trustno1 sunshine master shadow ashley michael ninja mustang password1234
letmein123 welcome1 welcome123 admin123 administrator changeme secret123
login123 starwars computer michelle jessica pepper1111 zxcvbnm123
pokemon naruto lol12345 qazwsx123 1q2w3e4r 1qaz2wsx q1w2e3r4 a123456789
football1 baseball1 basketball liverpool chelsea arsenal manchester
orahai123 orahdex123 orahai2024 orahai2025 orahai2026 aaurah123
india1234 punjabi123 sydney123 australia123 cricket123 sachin123
correcthorsebatterystaple sunshine123 charlie123 thomas123 jordan123
hunter123 ranger123 buster123 soccer123 hockey123 killer123 george123
charlie1 andrew123 joshua123 daniel123 matthew1 robert123 kevin1234
summer123 winter123 spring123 autumn123 freedom1 whatever1 nicole123
jessica1 anthony1 justin123 andrew12 joshua12 daniel12 michael1
password12345 p@ssw0rd p@ssw0rd123 pass1234 pass12345 test1234 test12345
demo1234 guest123 user1234 root1234 toor1234 default1 qwerty12345
asdfghjkl zxcvbnm1234 123qweasd qwe123456 qweasdzxc aaaaaaaa aaaaaaaaaaaa
123123123 1122334455 1212121212 12344321 987654321 87654321
'''.split())

def password_ok(pw, email=''):
    """Length is checked by caller; here: common-password + trivial patterns."""
    if not isinstance(pw, str):
        return False
    low = pw.lower()
    if low in COMMON_PASSWORDS:
        return False
    local = email.split('@')[0].lower() if email else ''
    if local and len(local) >= 4 and local in low:
        return False
    if len(set(low)) <= 3:            # aaaaaaaaaaaa, abababababab
        return False
    if re.fullmatch(r'(0123456789|1234567890|abcdefghij|qwertyuiop)+', low):
        return False
    if any(x in low for x in ('orahai','orahdex','password','qwerty',
                              'asdfgh','zxcvbn','123456','abcdef')):
        return False
    return True

# ------------------------------------------------------- progressive lockout
def lock_seconds(failures):
    """0 for the first 4 failures, then 30s doubling to a 15-minute cap."""
    if failures < 5:
        return 0
    return min(30 * (2 ** (failures - 5)), 900)

# ------------------------------------------------------------- CF Access JWT
_jwks_cache = {'keys': None, 'at': 0}
_SHA256_DER_PREFIX = bytes.fromhex('3031300d060960864801650304020105000420')

def cf_access_configured():
    return bool(os.environ.get('ORAHAI_CF_ACCESS_ISSUER')
                and os.environ.get('ORAHAI_CF_ACCESS_AUD'))

def _b64url(data):
    return base64.urlsafe_b64decode(data + '=' * (-len(data) % 4))

def verify_cf_jwt(token, jwks, issuer, aud, email='', now=None, min_bits=2048):
    """RS256 verification with stdlib only. Returns claims or None."""
    try:
        head_b, payload_b, sig_b = token.split('.')
        head = json.loads(_b64url(head_b))
        claims = json.loads(_b64url(payload_b))
        sig = _b64url(sig_b)
        if head.get('alg') != 'RS256':
            return None
        key = next((k for k in jwks.get('keys', [])
                    if k.get('kid') == head.get('kid')), None)
        if not key:
            return None
        n = int.from_bytes(_b64url(key['n']), 'big')
        e = int.from_bytes(_b64url(key['e']), 'big')
        if n.bit_length() < min_bits or e < 3 or e % 2 == 0:
            return None
        k = (n.bit_length() + 7) // 8
        if len(sig) != k:
            return None
        em = pow(int.from_bytes(sig, 'big'), e, n).to_bytes(k, 'big')
        digest = hashlib.sha256((head_b + '.' + payload_b).encode()).digest()
        expect = b'\x00\x01' + b'\xff' * (k - len(_SHA256_DER_PREFIX) - 32 - 3) \
            + b'\x00' + _SHA256_DER_PREFIX + digest
        if not hmac.compare_digest(em, expect):
            return None
        now = int(time.time()) if now is None else now
        if claims.get('iss') != issuer:
            return None
        auds = claims.get('aud')
        if aud not in (auds if isinstance(auds, list) else [auds]):
            return None
        if not (claims.get('exp', 0) > now and claims.get('nbf', 0) <= now + 60):
            return None
        if email and str(claims.get('email', '')).lower() != email.lower():
            return None
        return claims
    except Exception:
        return None

def cf_access_ok(headers):
    """True if CF Access is not configured, else only with a valid JWT."""
    if not cf_access_configured():
        return True
    issuer = os.environ['ORAHAI_CF_ACCESS_ISSUER'].rstrip('/')
    aud = os.environ['ORAHAI_CF_ACCESS_AUD']
    token = headers.get('Cf-Access-Jwt-Assertion', '')
    if not token:
        log_event('cf_access_missing_token')
        return False
    now = time.time()
    if not _jwks_cache['keys'] or now - _jwks_cache['at'] > 3600:
        try:
            req = urllib.request.Request(issuer + '/cdn-cgi/access/certs')
            with urllib.request.urlopen(req, timeout=5) as r:
                _jwks_cache['keys'] = load_json_capped(r, 262144)
            _jwks_cache['at'] = now
        except Exception:
            log_event('cf_access_jwks_failed')
            if not _jwks_cache['keys']:
                return False
    ok = verify_cf_jwt(token, _jwks_cache['keys'], issuer, aud,
                       os.environ.get('ORAHAI_CF_ACCESS_EMAIL', '')) is not None
    if not ok:
        log_event('cf_access_rejected')
    return ok

# ------------------------------------------------------------ MCP scope (M1)
def mcp_initialize_ok(result):
    """Scope/identity check on an MCP initialize result, if the gateway
    exposes it. Residual: if the gateway returns no scope claim and
    ORAHAI_MCP_REQUIRED_SCOPE is set, this fails closed; if the env is
    unset, any token that can initialize is accepted (previous behaviour)
    because the gateway's token model is not visible from this repo."""
    if not isinstance(result, dict):
        return False
    expected = os.environ.get('ORAHAI_MCP_EXPECTED_SERVER', '')
    if expected and result.get('serverInfo', {}).get('name') != expected:
        return False
    required = os.environ.get('ORAHAI_MCP_REQUIRED_SCOPE', '')
    if required:
        scopes = result.get('scopes') or result.get('scope') or \
            result.get('capabilities', {}).get('scopes') or []
        if isinstance(scopes, str):
            scopes = scopes.split()
        if required not in scopes:
            return False
    return True

# ------------------------------------------------------------------- purge
def purge(db_factory, now=None):
    """TTL purge (M18). Tolerates tables that do not exist yet."""
    now = int(time.time()) if now is None else now
    statements = [
        ('DELETE FROM limits WHERE until<=?', (now,)),
        ('DELETE FROM sessions WHERE expires<=?', (now,)),
        ('DELETE FROM wallet_challenges WHERE expires<=?', (now,)),
        ('DELETE FROM handoffs WHERE expires<=?', (now,)),
        ('DELETE FROM email_tokens WHERE expires<=? OR used=1', (now,)),
        ('DELETE FROM auth_failures WHERE last<?', (now - 86400,)),
        ('DELETE FROM customer_keys WHERE revoked=1 AND created<?',
         (now - 30 * 86400,)),
    ]
    try:
        with db_factory() as c:
            for sql, args in statements:
                try:
                    c.execute(sql, args)
                except Exception:
                    pass
    except Exception:
        pass
