"""Authenticated principal propagation between the accounts server and engine.

Audit C1 (2026-12-28): guest chat forwarded by the accounts server reached
owner-only tool intents in the engine because loopback was trusted with no
credential. The accounts server now determines the principal from the real
session (guest / account / owner) and signs it with a shared secret that
only processes running as the Termux user can read. The engine verifies the
signature; absent, stale or forged principal headers mean "guest"
(default-deny for owner intents). A client cannot forge this: it never sees
the secret, and any principal headers it sends are overwritten by the
accounts server before forwarding.
"""
import hashlib
import hmac
import os
import re
import secrets
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRINCIPALS = ('guest', 'account', 'owner')
# Chat intents that disclose or act on owner-only state. Everything else
# (normal inference, web research, website/entity lookup, image reading)
# stays available to guests and account users.
OWNER_INTENTS = frozenset({
    'github_repo_list', 'github_repo_view', 'github_action_unsupported',
    'github_unconfigured', 'provider_unconfigured', 'directory_connect',
    'discover', 'status', 'unsupported', 'selfdev',
})
MAX_AGE = 120  # seconds; both services share the phone clock
_cache = None


def _key_path():
    return Path(os.environ.get('ORAHAI_PRINCIPAL_KEY_FILE') or ROOT / 'principal.key')


def _secret():
    """Read the shared secret, creating it 0600 on first use (race-safe)."""
    global _cache
    if _cache:
        return _cache
    path = _key_path()
    try:
        raw = path.read_bytes().strip()
        if len(raw) >= 32:
            _cache = raw
            return raw
    except OSError:
        pass
    raw = secrets.token_hex(32).encode()
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        # Another service created it first; use theirs.
        for _ in range(50):
            try:
                existing = path.read_bytes().strip()
                if len(existing) >= 32:
                    _cache = existing
                    return existing
            except OSError:
                pass
            time.sleep(0.02)
        raise
    with os.fdopen(fd, 'wb') as f:
        f.write(raw)
    os.chmod(path, 0o600)
    _cache = raw
    return raw


_OWNER_RE = re.compile(r'(guest|account|owner):[A-Za-z0-9_:\-]{1,128}')


def _signature(principal, ts, owner_key=''):
    msg = f'{principal}.{ts}.{owner_key}' if owner_key else f'{principal}.{ts}'
    return hmac.new(_secret(), msg.encode(), hashlib.sha256).hexdigest()


def sign_headers(principal, owner_key=None):
    """Headers the accounts server attaches when forwarding to the engine.

    owner_key is the stable attachment/job ownership key (guest:<hash>,
    account:<uid>, owner:<device>) derived server-side from the real
    session. Signing it lets the internal chat call resolve the caller's
    own attachments without forwarding session cookies; a client cannot
    forge another principal's key (it never sees the secret).
    """
    if principal not in PRINCIPALS:
        principal = 'guest'
    if not owner_key or not _OWNER_RE.fullmatch(owner_key) \
            or not owner_key.startswith(principal + ':'):
        owner_key = ''
    ts = str(int(time.time()))
    headers = {
        'X-Orah-Principal': principal,
        'X-Orah-Principal-Ts': ts,
        'X-Orah-Principal-Sig': _signature(principal, ts, owner_key),
    }
    if owner_key:
        headers['X-Orah-Owner-Key'] = owner_key
    return headers


def verify_owner(headers):
    """Return (principal, owner_key|None); invalid anything = guest/None."""
    try:
        principal = headers.get('X-Orah-Principal', '')
        ts = headers.get('X-Orah-Principal-Ts', '')
        sig = headers.get('X-Orah-Principal-Sig', '')
        owner_key = headers.get('X-Orah-Owner-Key', '') or ''
        if principal not in PRINCIPALS or not ts.isdigit() or not sig:
            return 'guest', None
        if owner_key and (not _OWNER_RE.fullmatch(owner_key)
                           or not owner_key.startswith(principal + ':')):
            return 'guest', None
        if abs(int(time.time()) - int(ts)) > MAX_AGE:
            return 'guest', None
        if not hmac.compare_digest(sig, _signature(principal, ts, owner_key)):
            return 'guest', None
        return principal, owner_key or None
    except Exception:
        return 'guest', None


def verify(headers):
    """Return the authenticated principal, or 'guest' for anything invalid."""
    return verify_owner(headers)[0]


def intent_allowed(intent, principal):
    """Owner intents require the owner principal; the rest are public."""
    if intent in OWNER_INTENTS:
        return principal == 'owner'
    return True
