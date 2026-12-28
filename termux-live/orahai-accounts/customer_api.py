"""Developer API keys + /v1 chat (audit H3/M3/L3).

- Per-IP, per-account and per-key rate limits; request validation happens
  before quota is consumed (invalid requests only count against the
  per-IP limit).
- API-key creation can require a verified email when the operator sets
  ORAHAI_REQUIRE_VERIFIED_FOR_API_KEYS=1.
- Optional key expiry via ORAHAI_API_KEY_TTL_DAYS (default: no expiry,
  previous behaviour); last_used is recorded.
- Upstream reads are byte-capped; accounts->engine calls carry
  X-Orah-Internal-Token when ORAHAI_INTERNAL_TOKEN is set.
"""
import hashlib, json, os, re, secrets, threading, time
import urllib.error, urllib.request

import security

gate = threading.BoundedSemaphore(1)

def _ensure_schema(db):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS customer_keys(id TEXT PRIMARY KEY,'
                  'uid INTEGER NOT NULL,hash TEXT UNIQUE NOT NULL,label TEXT,'
                  'created INTEGER,calls INTEGER DEFAULT 0,revoked INTEGER DEFAULT 0)')
        try:
            c.execute('ALTER TABLE customer_keys ADD COLUMN last_used INTEGER')
        except Exception:
            pass

def handle(h, p, g, post=False):
    db, limit = g['db'], g['limit']
    _ensure_schema(db)
    ip = h.headers.get('CF-Connecting-IP', 'local')[:64]
    if p.startswith('/account/'):
        uid, _ = h.session()
        if not uid:
            return h.err(401, 'Sign in required')
        if not post:
            with db() as c:
                r = c.execute('SELECT id,label,created,calls,revoked,last_used'
                              ' FROM customer_keys WHERE uid=? ORDER BY created DESC',
                              (uid,)).fetchall()
            return h.response(200, {'keys': [
                dict(zip(('id', 'label', 'created', 'calls', 'revoked',
                          'last_used'), x)) for x in r]})
        if h.headers.get('Origin') != g['ORIGIN']:
            return h.err(403, 'Origin rejected')
        if not limit('keymanage:' + str(uid), 20, 3600) or \
                not limit('keymanage-ip:' + ip, 30, 3600):
            return h.err(429, 'Management limit')
        try:
            d = json.loads(security.read_body(h, 2048))
            if not isinstance(d, dict):
                return h.err(400, 'Invalid request')
            with db() as c:
                c.execute('BEGIN IMMEDIATE')
                if d.get('action') == 'revoke':
                    c.execute('UPDATE customer_keys SET revoked=1 WHERE uid=? AND id=?',
                              (uid, str(d.get('id', ''))))
                    return h.response(200, {'ok': True})
                if d.get('action') != 'create':
                    return h.err(400, 'Invalid action')
                if security.env_flag('ORAHAI_REQUIRE_VERIFIED_FOR_API_KEYS'):
                    row = c.execute('SELECT verified FROM users WHERE id=?',
                                    (uid,)).fetchone()
                    if not row or not row[0]:
                        return h.err(403, 'Verify your email before creating API keys')
                if c.execute('SELECT count(*) FROM customer_keys WHERE uid=?'
                             ' AND revoked=0', (uid,)).fetchone()[0] >= 5:
                    return h.err(429, 'Maximum five active keys')
                k = 'orah_' + secrets.token_urlsafe(32)
                i = secrets.token_hex(8)
                c.execute('INSERT INTO customer_keys(id,uid,hash,label,created)'
                          ' VALUES(?,?,?,?,?)',
                          (i, uid, hashlib.sha256(k.encode()).hexdigest(),
                           str(d.get('label', 'Default'))[:60], int(time.time())))
            return h.response(200, {'key': k, 'id': i})
        except security.BodyError:
            return h.err(400, 'Invalid request')
        except Exception:
            return h.err(400, 'Invalid request')

    # ---- public developer API (Bearer key, no cookies) ----
    if not limit('customer-ip:' + ip, 60, 60):
        return h.err(429, 'Rate limit reached')
    auth = h.headers.get('Authorization', '')
    if not re.fullmatch(r'Bearer orah_[A-Za-z0-9_-]{43}', auth):
        return h.err(401, 'API key required')
    with db() as c:
        r = c.execute('SELECT id,uid,created FROM customer_keys WHERE hash=?'
                      ' AND revoked=0',
                      (hashlib.sha256(auth[7:].encode()).hexdigest(),)).fetchone()
    if not r:
        return h.err(401, 'Invalid API key')
    ttl_days = os.environ.get('ORAHAI_API_KEY_TTL_DAYS', '')
    if ttl_days.isdigit() and int(ttl_days) > 0 and \
            r[2] and r[2] < int(time.time()) - int(ttl_days) * 86400:
        return h.err(401, 'API key expired')
    if not post:
        return h.response(200, {'object': 'list', 'data': [
            {'id': 'orah-pulse', 'object': 'model', 'owned_by': 'orahai'}]})
    try:
        d = json.loads(security.read_body(h, 24000))
        if not isinstance(d, dict):
            return h.err(400, 'Invalid request')
        m = d.get('messages')
        if d.get('model') != 'orah-pulse' or d.get('stream') \
                or not isinstance(m, list) or not 1 <= len(m) <= 12:
            return h.err(400, 'Use orah-pulse and non-streaming messages')
        if any(not isinstance(x, dict)
               or x.get('role') not in ('system', 'user', 'assistant')
               or not isinstance(x.get('content'), str) for x in m):
            return h.err(400, 'Invalid messages')
        if sum(len(x['content']) for x in m) > 12000:
            return h.err(400, 'Context too large')
        max_tokens = d.get('max_tokens', 256)
        if not isinstance(max_tokens, int) or isinstance(max_tokens, bool):
            return h.err(400, 'max_tokens must be an integer')
        # Quota is consumed only by valid requests (L3).
        if not limit('customer-minute:' + str(r[1]), 6, 60) or \
                not limit('customer-key-minute:' + r[0], 6, 60) or \
                not limit('customer-day:' + str(r[1]), 100, 86400):
            return h.err(429, 'Rate limit reached')
        if not gate.acquire(False):
            return h.err(429, 'API busy')
        try:
            req = {'messages': [{'role': x['role'], 'content': x['content']}
                                for x in m],
                   'max_tokens': min(512, max(1, max_tokens))}
            headers = {'Content-Type': 'application/json',
                       **security.internal_headers()}
            try:
                with urllib.request.urlopen(
                        urllib.request.Request(
                            'http://127.0.0.1:11438/api/private-voice-chat',
                            data=json.dumps(req).encode(), headers=headers),
                        timeout=100) as z:
                    a = security.load_json_capped(z, 262144)
            except urllib.error.HTTPError as e:
                try:
                    detail = json.loads(security.read_capped(e, 4096)).get(
                        'error', 'Inference unavailable')
                except Exception:
                    detail = 'Inference unavailable'
                return h.err(e.code if e.code in (400, 429, 503) else 503, detail)
            with db() as c:
                c.execute('UPDATE customer_keys SET calls=calls+1,last_used=?'
                          ' WHERE id=?', (int(time.time()), r[0]))
            return h.response(200, {
                'id': 'chatcmpl-' + secrets.token_hex(12),
                'object': 'chat.completion', 'created': int(time.time()),
                'model': 'orah-pulse',
                'choices': [{'index': 0,
                             'message': {'role': 'assistant',
                                         'content': a['message']['content']},
                             'finish_reason': a.get('done_reason', 'stop')}],
                'usage': {'prompt_tokens': a.get('prompt_eval_count', 0),
                          'completion_tokens': a.get('eval_count', 0),
                          'total_tokens': a.get('prompt_eval_count', 0)
                                          + a.get('eval_count', 0)}})
        finally:
            gate.release()
    except security.BodyError:
        return h.err(400, 'Invalid request size')
    except Exception:
        return h.err(503, 'Inference unavailable')
