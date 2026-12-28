"""Account auth routes: signup/login/logout/wallet + password lifecycle.

Security notes (audit M3/M4/M18):
- Per-account AND per-IP progressive lockout on password login.
- Signup responses are generic (no account enumeration, no auto-login;
  the frontend should prompt the user to sign in after signup).
- Common-password blocklist; authenticated change-password revokes all
  sessions and issues a fresh one; reset/verification tokens are hashed,
  single-use, expiring, and only delivered via an operator mail webhook
  (ORAHAI_MAIL_WEBHOOK_URL); reset additionally needs
  ORAHAI_PASSWORD_RESET_ENABLED=1. Without those env vars the endpoints
  respond generically and no token leaves the server.
"""
import hashlib, hmac, json, os, re, secrets, subprocess, time
import urllib.request
from contextlib import contextmanager

import security

SESSION_TTL = 7 * 86400
COOKIE = '__Host-orah_session=%s; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=%d'
CLEAR_COOKIE = '__Host-orah_session=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0'
GENERIC_SIGNUP = {'ok': True,
                  'message': 'If this email can be registered, you can now sign in.'}

@contextmanager
def _slot(g, ip):
    factory = g.get('auth_slot')
    if factory is None:
        yield True
        return
    with factory(ip) as acquired:
        yield acquired

def _fail_key(email, ip=None):
    material = email if ip is None else email + '|' + ip
    return ('acct:' if ip is None else 'acctip:') + \
        hashlib.sha256(material.encode()).hexdigest()[:32]

def _locked_until(db, email, ip, now):
    with db() as c:
        rows = c.execute(
            'SELECT locked_until FROM auth_failures WHERE k IN (?,?)',
            (_fail_key(email), _fail_key(email, ip))).fetchall()
    return max([r[0] for r in rows], default=0)

def _record_failure(db, email, ip, now):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        for k in (_fail_key(email), _fail_key(email, ip)):
            r = c.execute('SELECT n FROM auth_failures WHERE k=?', (k,)).fetchone()
            n = (r[0] + 1) if r else 1
            c.execute('INSERT OR REPLACE INTO auth_failures VALUES(?,?,?,?)',
                      (k, n, now + security.lock_seconds(n), now))

def _clear_failures(db, email, ip):
    with db() as c:
        c.execute('DELETE FROM auth_failures WHERE k IN (?,?)',
                  (_fail_key(email), _fail_key(email, ip)))

def _issue_session(db, tokenhash, uid, now):
    t = secrets.token_urlsafe(32)
    with db() as c:
        c.execute('INSERT INTO sessions(token,uid,expires,created,last_seen)'
                  ' VALUES(?,?,?,?,?)',
                  (tokenhash(t), uid, now + SESSION_TTL, now, now))
    return COOKIE % (t, SESSION_TTL)

def _deliver_token(email, purpose, token):
    """Send a token to the operator mail webhook; no-op if unconfigured."""
    url = os.environ.get('ORAHAI_MAIL_WEBHOOK_URL', '')
    if not url:
        return False
    if not (url.startswith('https://') or
            re.match(r'http://(127\.0\.0\.1|localhost)(:\d+)?/', url)):
        security.log_event('mail_webhook_url_rejected')
        return False
    try:
        req = urllib.request.Request(
            url, data=json.dumps({'to': email, 'purpose': purpose,
                                  'token': token}).encode(),
            headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=5) as r:
            security.read_capped(r, 65536)
        return True
    except Exception:
        security.log_event('mail_webhook_failed', purpose=purpose)
        return False

def _make_email_token(db, tokenhash, uid, purpose, ttl, now):
    token = secrets.token_urlsafe(32)
    with db() as c:
        c.execute('DELETE FROM email_tokens WHERE uid=? AND purpose=?', (uid, purpose))
        c.execute('INSERT INTO email_tokens(hash,uid,purpose,expires,used)'
                  ' VALUES(?,?,?,?,0)', (tokenhash(token), uid, purpose, now + ttl))
    return token

def _consume_email_token(db, tokenhash, token, purpose, now):
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        return None
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        r = c.execute('SELECT uid FROM email_tokens WHERE hash=? AND purpose=?'
                      ' AND expires>? AND used=0',
                      (tokenhash(token), purpose, now)).fetchone()
        if r:
            c.execute('UPDATE email_tokens SET used=1 WHERE hash=?',
                      (tokenhash(token),))
    return r[0] if r else None

def handle(h, p, g):
    db, digest, tokenhash, limit, ROOT, ORIGIN = \
        [g[k] for k in ('db', 'digest', 'tokenhash', 'limit', 'ROOT', 'ORIGIN')]
    if h.headers.get('Origin') != ORIGIN:
        return h.err(403, 'Origin rejected')
    ip = h.headers.get('CF-Connecting-IP', 'local')[:64]
    if not limit('auth:' + ip, 30, 300):
        security.log_event('auth_rate_limited', ip=ip, path=p)
        return h.err(429, 'Try later')
    try:
        raw = security.read_body(h, 8192)
        d = json.loads(raw)
        if not isinstance(d, dict):
            return h.err(400, 'Invalid request')
        now = int(time.time())

        if p == '/account/logout':
            uid, t = h.session()
            if t:
                with db() as c:
                    c.execute('DELETE FROM sessions WHERE token=?', (tokenhash(t),))
            return h.response(200, {'ok': True}, cookie=CLEAR_COOKIE)

        if p == '/account/sessions-revoke-all':
            uid, t = h.session()
            if not uid:
                return h.err(401, 'Sign in required')
            with db() as c:
                if d.get('all'):
                    c.execute('DELETE FROM sessions WHERE uid=?', (uid,))
                    return h.response(200, {'ok': True}, cookie=CLEAR_COOKIE)
                c.execute('DELETE FROM sessions WHERE uid=? AND token!=?',
                          (uid, tokenhash(t)))
            return h.response(200, {'ok': True})

        if p == '/account/wallet-challenge':
            address = str(d.get('address', '')).lower()
            if not re.fullmatch('0x[0-9a-f]{40}', address):
                return h.err(400, 'Invalid wallet')
            if not limit('wallet-challenge:' + ip, 20, 300):
                return h.err(429, 'Try later')
            nonce = secrets.token_hex(24)
            msg = (f'OrahAI authentication\nDomain: ai.orahdex.site\nURI: {ORIGIN}\n'
                   f'Address: {address}\nNonce: {nonce}\nExpires: {now + 300}\n'
                   'Sign in only. No transaction or token approval.')
            with db() as c:
                c.execute('DELETE FROM wallet_challenges WHERE expires<=?', (now,))
                c.execute('INSERT INTO wallet_challenges VALUES(?,?,?,?)',
                          (nonce, address, msg, now + 300))
            return h.response(200, {'nonce': nonce, 'message': msg})

        if p == '/account/wallet-login':
            nonce = str(d.get('nonce', ''))
            sig = str(d.get('signature', ''))
            if not re.fullmatch('0x[0-9a-fA-F]{130}', sig):
                return h.err(400, 'Invalid signature')
            # Node-spawn cost control (M18): per-IP cap + global semaphore.
            if not limit('wallet-verify:' + ip, 10, 300):
                return h.err(429, 'Try later')
            with db() as c:
                c.execute('BEGIN IMMEDIATE')
                r = c.execute('SELECT address,message FROM wallet_challenges'
                              ' WHERE nonce=? AND expires>?', (nonce, now)).fetchone()
                c.execute('DELETE FROM wallet_challenges WHERE nonce=?', (nonce,))
            if not r:
                return h.err(401, 'Challenge expired or used')
            sem = g.get('WALLET_SEM')
            if sem is not None and not sem.acquire(timeout=2):
                return h.err(429, 'Try later')
            try:
                v = subprocess.run(['node', str(ROOT / 'wallet_verify.mjs')],
                                   input=json.dumps({'address': r[0], 'message': r[1],
                                                     'signature': sig}),
                                   text=True, capture_output=True, timeout=10)
            finally:
                if sem is not None:
                    sem.release()
            if v.returncode or v.stdout.strip() != 'OK':
                security.log_event('wallet_login_rejected', ip=ip)
                return h.err(401, 'Signature rejected')
            email = r[0] + '@wallet.invalid'
            with db() as c:
                c.execute('INSERT OR IGNORE INTO users(email,salt,digest,created,verified)'
                          ' VALUES(?,?,?,?,1)',
                          (email, secrets.token_bytes(16), secrets.token_bytes(32), now))
                uid = c.execute('SELECT id FROM users WHERE email=?',
                                (email,)).fetchone()[0]
            security.log_event('wallet_login_ok', ip=ip)
            return h.response(200, {'ok': True},
                              cookie=_issue_session(db, tokenhash, uid, now))

        if p == '/account/change-password':
            uid, t = h.session()
            if not uid:
                return h.err(401, 'Sign in required')
            current, new = d.get('current_password', ''), d.get('new_password', '')
            if not isinstance(current, str) or not isinstance(new, str) \
                    or not 12 <= len(new) <= 128:
                return h.err(400, 'New password of 12-128 characters required')
            with db() as c:
                r = c.execute('SELECT email,salt,digest FROM users WHERE id=?',
                              (uid,)).fetchone()
            if not r or not security.password_ok(new, r[0]):
                return h.err(400, 'Choose a less common password')
            with _slot(g, ip) as acquired:
                if not acquired:
                    return h.err(429, 'Try later')
                if not hmac.compare_digest(digest(current, r[1]), r[2]):
                    security.log_event('change_password_rejected', ip=ip)
                    return h.err(401, 'Invalid credentials')
                salt = secrets.token_bytes(16)
                new_digest = digest(new, salt)
            with db() as c:
                c.execute('UPDATE users SET salt=?,digest=? WHERE id=?',
                          (salt, new_digest, uid))
                c.execute('DELETE FROM sessions WHERE uid=?', (uid,))
            security.log_event('password_changed', ip=ip)
            return h.response(200, {'ok': True},
                              cookie=_issue_session(db, tokenhash, uid, now))

        if p == '/account/request-verification':
            uid, t = h.session()
            if not uid:
                return h.err(401, 'Sign in required')
            if not limit('verify-req:' + str(uid), 3, 3600):
                return h.err(429, 'Try later')
            with db() as c:
                r = c.execute('SELECT email,verified FROM users WHERE id=?',
                              (uid,)).fetchone()
            if r and not r[1]:
                token = _make_email_token(db, tokenhash, uid, 'verify', 86400, now)
                _deliver_token(r[0], 'verify', token)
            return h.response(200, {'ok': True})

        if p == '/account/verify-email':
            uid = _consume_email_token(db, tokenhash, d.get('token', ''), 'verify', now)
            if not uid:
                return h.err(400, 'Invalid or expired token')
            with db() as c:
                c.execute('UPDATE users SET verified=1 WHERE id=?', (uid,))
            return h.response(200, {'ok': True, 'verified': True})

        if p == '/account/request-reset':
            # Always generic; token only if reset is operator-enabled.
            email = str(d.get('email', '')).strip().lower()
            if security.env_flag('ORAHAI_PASSWORD_RESET_ENABLED') \
                    and os.environ.get('ORAHAI_MAIL_WEBHOOK_URL') \
                    and limit('reset-req:' + ip, 5, 3600):
                with db() as c:
                    r = c.execute('SELECT id FROM users WHERE email=?',
                                  (email,)).fetchone()
                if r:
                    token = _make_email_token(db, tokenhash, r[0], 'reset', 3600, now)
                    _deliver_token(email, 'reset', token)
            return h.response(200, {'ok': True,
                                    'message': 'If that account exists, reset '
                                               'instructions have been sent.'})

        if p == '/account/reset-password':
            if not security.env_flag('ORAHAI_PASSWORD_RESET_ENABLED'):
                return h.err(400, 'Invalid or expired token')
            new = d.get('new_password', '')
            if not isinstance(new, str) or not 12 <= len(new) <= 128 \
                    or not security.password_ok(new):
                return h.err(400, 'Choose a less common password of 12-128 characters')
            uid = _consume_email_token(db, tokenhash, d.get('token', ''), 'reset', now)
            if not uid:
                return h.err(400, 'Invalid or expired token')
            with _slot(g, ip) as acquired:
                if not acquired:
                    return h.err(429, 'Try later')
                salt = secrets.token_bytes(16)
                new_digest = digest(new, salt)
            with db() as c:
                c.execute('UPDATE users SET salt=?,digest=? WHERE id=?',
                          (salt, new_digest, uid))
                c.execute('DELETE FROM sessions WHERE uid=?', (uid,))
            security.log_event('password_reset', ip=ip)
            return h.response(200, {'ok': True})

        # ---- signup / login ----
        email = str(d.get('email', '')).strip().lower()
        pw = d.get('password', '')
        if not re.fullmatch(r'[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]+', email) \
                or email.endswith('@wallet.invalid') \
                or not isinstance(pw, str) or not 12 <= len(pw) <= 128:
            return h.err(400, 'Valid email and password of 12-128 characters required')
        if p == '/account/signup' and not security.password_ok(pw, email):
            return h.err(400, 'Choose a less common password')
        if p == '/account/login':
            locked = _locked_until(db, email, ip, now)
            if locked > now:
                security.log_event('login_locked', ip=ip)
                return h.err(429, 'Try later')
        with _slot(g, ip) as acquired:
            if not acquired:
                return h.err(429, 'Try later')
            with db() as c:
                r = c.execute('SELECT id,salt,digest,verified FROM users WHERE email=?',
                              (email,)).fetchone()
                if p == '/account/signup':
                    if r:
                        digest(pw, bytes(16))  # timing parity, generic response
                        return h.response(200, GENERIC_SIGNUP)
                    if not limit('signup:' + ip, 5, 3600):
                        return h.err(429, 'Try later')
                    salt = secrets.token_bytes(16)
                    uid = c.execute(
                        'INSERT INTO users(email,salt,digest,created,verified)'
                        ' VALUES(?,?,?,?,0)',
                        (email, salt, digest(pw, salt), now)).lastrowid
                    c.commit()  # release write lock before token insert
                    token = _make_email_token(db, tokenhash, uid, 'verify', 86400, now)
                    _deliver_token(email, 'verify', token)
                    security.log_event('signup', ip=ip)
                    return h.response(200, GENERIC_SIGNUP)
                check = digest(pw, r[1] if r else bytes(16))
                if not r or not hmac.compare_digest(check, r[2]):
                    _record_failure(db, email, ip, now)
                    security.log_event('login_rejected', ip=ip)
                    return h.err(401, 'Invalid credentials')
                uid, verified = r[0], bool(r[3])
        _clear_failures(db, email, ip)
        security.log_event('login_ok', ip=ip)
        return h.response(200, {'ok': True, 'verified': verified},
                          cookie=_issue_session(db, tokenhash, uid, now))
    except security.BodyError:
        return h.err(400, 'Invalid request')
    except Exception:
        return h.err(400, 'Authentication request failed')
