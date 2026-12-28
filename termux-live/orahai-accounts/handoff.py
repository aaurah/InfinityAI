"""Wallet handoff (audit M2): bind the two browsers with a short code.

Contract for the frontend:
- POST /account/handoff-start {} ->
  {id, claim, binding_code, expires_in}. Show binding_code on the
  REQUESTING browser; the user types it on the approving device.
- POST /account/handoff-challenge {id, address, binding_code} ->
  {message}. Single-shot: a second challenge for the same id is 409.
- POST /account/handoff-approve {id, signature, binding_code} -> {ok}.
- POST /account/handoff-claim {id, claim} ->
  {pending:true} while unapproved; once approved
  {pending:false, approving_address, requires_confirmation:true} and NO
  session yet. The requesting browser must show approving_address and
  only then POST {id, claim, confirm_address: approving_address} to
  receive the session cookie. A mismatched confirm_address is 403 and
  does not consume the handoff.
Expiry 180s; max 5 failed binding/signature attempts, then the handoff
is destroyed. The binding code is stored hashed (salted with the id).
"""
import hashlib, json, re, secrets, subprocess, time

import security

EXPIRY = 180
MAX_ATTEMPTS = 5

def _binding_hash(handoff_id, code):
    return hashlib.sha256((handoff_id + ':' + str(code)).encode()).hexdigest()

def handle(h, p, g):
    db, limit, ROOT, ORIGIN, tokenhash = \
        [g[k] for k in ('db', 'limit', 'ROOT', 'ORIGIN', 'tokenhash')]
    if h.headers.get('Origin') != ORIGIN:
        return h.err(403, 'Origin rejected')
    ip = h.headers.get('CF-Connecting-IP', 'local')[:64]
    if not limit('handoff:' + p + ':' + ip, 180 if p.endswith('claim') else 20, 300):
        return h.err(429, 'Try later')
    try:
        d = json.loads(security.read_body(h, 8192))
        if not isinstance(d, dict):
            return h.err(400, 'Invalid request')
        now = int(time.time())
        if p.endswith('start') and not limit('handoff-start:' + ip, 10, 300):
            return h.err(429, 'Try later')
        if p.endswith('approve') and not limit('wallet-verify:' + ip, 10, 300):
            return h.err(429, 'Try later')
        with db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS handoffs(id TEXT PRIMARY KEY,'
                      'claim TEXT,expires INTEGER,address TEXT,message TEXT,'
                      'uid INTEGER,binding TEXT,attempts INTEGER DEFAULT 0)')
            for col, decl in (('binding', 'TEXT'),
                              ('attempts', 'INTEGER DEFAULT 0')):
                try:
                    c.execute(f'ALTER TABLE handoffs ADD COLUMN {col} {decl}')
                except Exception:
                    pass
            c.execute('DELETE FROM handoffs WHERE expires<=?', (now,))
            if p.endswith('start'):
                i = secrets.token_urlsafe(24)
                k = secrets.token_urlsafe(32)
                code = '%06d' % secrets.randbelow(1000000)
                c.execute('INSERT INTO handoffs(id,claim,expires,binding,attempts)'
                          ' VALUES(?,?,?,?,0)',
                          (i, tokenhash(k), now + EXPIRY, _binding_hash(i, code)))
                return h.response(200, {'id': i, 'claim': k,
                                        'binding_code': code,
                                        'expires_in': EXPIRY})
            i = str(d.get('id', ''))
            if not c.in_transaction:
                c.execute('BEGIN IMMEDIATE')
            r = c.execute('SELECT claim,address,message,uid,binding,attempts'
                          ' FROM handoffs WHERE id=?', (i,)).fetchone()
            if not r:
                return h.err(410, 'Connection expired')
            claim_hash, address, message, uid, binding, attempts = r
            attempts = attempts or 0

            def fail(status, msg):
                # Count failed binding/signature attempts; destroy at cap.
                if attempts + 1 >= MAX_ATTEMPTS:
                    c.execute('DELETE FROM handoffs WHERE id=?', (i,))
                else:
                    c.execute('UPDATE handoffs SET attempts=? WHERE id=?',
                              (attempts + 1, i))
                security.log_event('handoff_failed', ip=ip, path=p)
                return h.err(status, msg)

            if p.endswith('claim'):
                if not secrets.compare_digest(claim_hash,
                                              tokenhash(str(d.get('claim', '')))):
                    return h.err(403, 'Invalid session')
                if uid is None:
                    return h.response(200, {'pending': True})
                confirm = str(d.get('confirm_address', '')).lower()
                if not confirm:
                    return h.response(200, {
                        'pending': False, 'approving_address': address,
                        'requires_confirmation': True})
                if confirm != (address or '').lower():
                    security.log_event('handoff_confirm_mismatch', ip=ip)
                    return h.err(403, 'Approving address does not match')
                t = secrets.token_urlsafe(32)
                c.execute('INSERT INTO sessions(token,uid,expires,created,last_seen)'
                          ' VALUES(?,?,?,?,?)',
                          (tokenhash(t), uid, now + 604800, now, now))
                c.execute('DELETE FROM handoffs WHERE id=?', (i,))
                return h.response(
                    200, {'ok': True, 'approving_address': address},
                    cookie='__Host-orah_session=' + t +
                           '; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=604800')

            if uid is not None:
                return h.err(409, 'Already approved')
            # Approving-device calls must prove the binding code.
            code = str(d.get('binding_code', ''))
            if not binding or not secrets.compare_digest(
                    binding, _binding_hash(i, code)):
                return fail(403, 'Binding code does not match')

            if p.endswith('challenge'):
                if address or message:
                    return h.err(409, 'Challenge already issued')
                a = str(d.get('address', '')).lower()
                if not re.fullmatch('0x[0-9a-f]{40}', a):
                    return h.err(400, 'Invalid address')
                msg = (f'OrahAI login to requesting browser\n'
                       f'Domain: ai.orahdex.site\nAddress: {a}\n'
                       f'Binding code: {code}\nSession: {i}\n'
                       f'Nonce: {secrets.token_hex(24)}\n'
                       'Only approve a connection you initiated and check '
                       'the binding code matches your other browser. '
                       'No transaction.')
                c.execute('UPDATE handoffs SET address=?,message=? WHERE id=?',
                          (a, msg, i))
                return h.response(200, {'message': msg})

            # approve
            sig = str(d.get('signature', ''))
            if not address or not message:
                return h.err(409, 'No challenge issued')
            if not re.fullmatch('0x[0-9a-fA-F]{130}', sig):
                return fail(400, 'Invalid signature')
            sem = g.get('WALLET_SEM')
            if sem is not None and not sem.acquire(timeout=2):
                return h.err(429, 'Try later')
            try:
                v = subprocess.run(
                    ['node', str(ROOT / 'wallet_verify.mjs')],
                    input=json.dumps({'address': address, 'message': message,
                                      'signature': sig}),
                    text=True, capture_output=True, timeout=10)
            finally:
                if sem is not None:
                    sem.release()
            if v.returncode or v.stdout.strip() != 'OK':
                return fail(401, 'Signature rejected')
            email = address + '@wallet.invalid'
            c.execute('INSERT OR IGNORE INTO users(email,salt,digest,created,verified)'
                      ' VALUES(?,?,?,?,1)',
                      (email, secrets.token_bytes(16), secrets.token_bytes(32), now))
            new_uid = c.execute('SELECT id FROM users WHERE email=?',
                                (email,)).fetchone()[0]
            c.execute('UPDATE handoffs SET uid=?,message=NULL WHERE id=?',
                      (new_uid, i))
            security.log_event('handoff_approved', ip=ip)
            return h.response(200, {'ok': True})
    except security.BodyError:
        return h.err(400, 'Invalid request')
    except Exception:
        return h.err(400, 'Connection failed')
