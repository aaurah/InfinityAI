"""Fail-closed Cloudflare Access validation for the dedicated public host.

Wired into server.permitted(): when CF_ACCESS_ISSUER, CF_ACCESS_AUD and
ORAHAI_OWNER_EMAIL are all set, a valid Cf-Access-Jwt-Assertion for the
owner is required in addition to the owner password. When none are set the
JWT check is skipped (password only) with a startup warning, so deploying
before the operator sets the env cannot lock the owner out. A partial or
malformed configuration fails closed on the public host.
"""
import base64, hashlib, json, os, re, subprocess, threading, time, urllib.request, math
from pathlib import Path
HOST = 'ai.orahdex.site'
ROOT = Path(__file__).resolve().parent
LOCK = threading.RLock()
KEYS = {}
KEY_TIME = 0
_RESULT_CACHE = {}
_RESULT_TTL = 60
MAX_TOKEN_LIFETIME = 30 * 86400


def _env():
    return (os.environ.get('CF_ACCESS_ISSUER', '').strip(),
            os.environ.get('CF_ACCESS_AUD', '').strip(),
            os.environ.get('ORAHAI_OWNER_EMAIL', '').strip())


ISSUER, AUD, OWNER = _env()


def problems():
    issuer, aud, owner = _env()
    found = []
    if not (issuer or aud or owner):
        return found
    if not issuer:
        found.append('CF_ACCESS_ISSUER is unset')
    elif not re.fullmatch(r'https://[A-Za-z0-9.-]+(?::443)?', issuer):
        found.append('CF_ACCESS_ISSUER must be https://<team>.cloudflareaccess.com with no path/trailing slash')
    if not aud:
        found.append('CF_ACCESS_AUD is unset')
    elif len(aud) < 16:
        found.append('CF_ACCESS_AUD looks too short')
    if not owner:
        found.append('ORAHAI_OWNER_EMAIL is unset')
    elif '@' not in owner:
        found.append('ORAHAI_OWNER_EMAIL is not an email address')
    return found


def configured():
    issuer, aud, owner = _env()
    return bool(issuer and aud and owner) and not problems()


def partially_configured():
    issuer, aud, owner = _env()
    return bool(issuer or aud or owner)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def decode(s):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', s):
        raise ValueError('Invalid encoding')
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def keys(kid):
    global KEYS, KEY_TIME
    issuer, _, _ = _env()
    with LOCK:
        now = time.monotonic()
        if now - KEY_TIME > 300 or not KEYS or (kid not in KEYS and now - KEY_TIME > 30):
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
            with opener.open(issuer + '/cdn-cgi/access/certs', timeout=8) as r:
                raw = r.read(131073)
                if len(raw) > 131072:
                    raise ValueError('JWKS oversized')
            obj = json.loads(raw)
            fresh = {k['kid']: k for k in obj.get('keys', [])
                     if isinstance(k, dict) and k.get('kty') == 'RSA'
                     and k.get('alg') == 'RS256' and isinstance(k.get('kid'), str)}
            if fresh:
                KEYS = fresh
                KEY_TIME = now
            elif not KEYS:
                KEY_TIME = now
        return KEYS.get(kid)


def _validate_uncached(token):
    issuer, aud, owner = _env()
    if not configured():
        return False
    h, p, s = token.split('.')
    header = json.loads(decode(h))
    claims = json.loads(decode(p))
    decode(s)
    if not isinstance(header, dict) or not isinstance(claims, dict):
        return False
    kid = header.get('kid', '')
    if header.get('alg') != 'RS256' or not isinstance(kid, str) \
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,160}', kid):
        return False
    if header.get('crit'):
        return False
    if header.get('typ') not in (None, 'JWT'):
        return False
    now = time.time()
    exp = claims.get('exp')
    nbf = claims.get('nbf', 0)
    iat = claims.get('iat', 0)
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in (exp, nbf, iat)):
        return False
    if exp <= now or nbf > now + 30 or iat > now + 30:
        return False
    if iat and exp - iat > MAX_TOKEN_LIFETIME:
        return False
    if claims.get('iss') != issuer or claims.get('type') != 'app':
        return False
    aud_claim = claims.get('aud')
    if not isinstance(aud_claim, list) or aud not in aud_claim:
        return False
    email = claims.get('email')
    if not isinstance(email, str) or email.casefold() != owner.casefold():
        return False
    if not claims.get('sub'):
        return False
    jwk = keys(kid)
    if not jwk:
        return False
    r = subprocess.run(['node', str(ROOT / 'access_verify.cjs')],
                       input=json.dumps({'jwk': jwk, 'signed': h + '.' + p, 'signature': s}).encode(),
                       capture_output=True, timeout=5)
    return r.returncode == 0


def validate(token):
    try:
        if not isinstance(token, str) or not token or len(token) > 16384:
            return False
        digest = hashlib.sha256(token.encode()).hexdigest()
        now = time.monotonic()
        with LOCK:
            hit = _RESULT_CACHE.get(digest)
            if hit and now - hit[0] < _RESULT_TTL:
                return hit[1]
        result = _validate_uncached(token)
        with LOCK:
            if len(_RESULT_CACHE) >= 128:
                _RESULT_CACHE.clear()
            _RESULT_CACHE[digest] = (now, result)
        return result
    except Exception:
        return False
