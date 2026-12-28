"""Shared abuse/auth guards for the pwa-v4 engine (audit Tranches 2-4).

Operator contract (all optional; unset keeps the pre-existing loopback
behaviour with a loud startup warning so auto-deploy cannot lock the owner
out, but owner endpoints are then only as strong as loopback):

  ORAHAI_INTERNAL_TOKEN        internal bearer secret, >=16 chars
                               (use >=32 random chars). Sent by internal
                               callers as header X-Orah-Internal-Token.
  ORAHAI_INTERNAL_TOKEN_FILE   path to a 0600 file (owned by the service
                               user) containing the same secret. Used when
                               the env var itself is unset.
  ORAHAI_ALLOWED_MODELS        comma-separated model allowlist. Unset =
                               only models the provider actually reports
                               (plus the auto router) may be selected.
  ORAHAI_MAX_INFERENCE         concurrent inference slots, 1..8 (default 3:
                               two non-owner users stream in parallel and
                               one slot is reserved for the owner).
  ORAHAI_STREAM_DEADLINE_S     max seconds for one streamed answer (300).

If a token is configured but invalid (too short, token file missing or
group/world-readable) owner endpoints fail closed; plain inference keeps
working so the misconfiguration is visible without a total outage.
"""
import collections, hashlib, os, secrets, sys, threading, time

MIN_TOKEN_LEN = 16


def warn(msg):
    print('orahai-guard: WARNING ' + msg, file=sys.stderr, flush=True)


def log(msg):
    print('orahai-guard: ' + msg, file=sys.stderr, flush=True)


def _read_token_file(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    try:
        st = os.fstat(fd)
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError('token file must be owned by the service user with mode 0600')
        raw = os.read(fd, 4097)
    finally:
        os.close(fd)
    if len(raw) > 4096:
        raise ValueError('token file too large')
    return raw.decode('utf-8').strip()


_state_cache = (0.0, None, None)
_state_lock = threading.Lock()


def internal_token_state():
    """Return (state, token): state is 'unset', 'ok' or 'invalid'.
    Cached for 5s so per-request checks do not re-read the token file or
    repeat warnings; rotation takes effect within 5s (or on restart)."""
    global _state_cache
    path = os.environ.get('ORAHAI_INTERNAL_TOKEN_FILE', '').strip()
    try:
        st = os.stat(path) if path else None
        file_key = (st.st_mtime_ns, st.st_size, st.st_mode) if st else None
    except OSError:
        file_key = 'missing'
    key = (os.environ.get('ORAHAI_INTERNAL_TOKEN', ''), path, file_key)
    now = time.monotonic()
    with _state_lock:
        if _state_cache[1] is not None and _state_cache[2] == key and now - _state_cache[0] < 5:
            return _state_cache[1]
    result = _internal_token_state_uncached()
    with _state_lock:
        _state_cache = (now, result, key)
    return result


def _internal_token_state_uncached():
    token = os.environ.get('ORAHAI_INTERNAL_TOKEN', '').strip()
    if not token:
        path = os.environ.get('ORAHAI_INTERNAL_TOKEN_FILE', '').strip()
        if not path:
            return 'unset', ''
        try:
            token = _read_token_file(path)
        except Exception as e:
            warn('ORAHAI_INTERNAL_TOKEN_FILE unusable (%s); owner endpoints fail closed' % type(e).__name__)
            return 'invalid', ''
    if len(token) < MIN_TOKEN_LEN or any(c.isspace() for c in token):
        warn('internal token configured but too short/whitespace; owner endpoints fail closed')
        return 'invalid', ''
    return 'ok', token


def internal_token_valid(provided):
    state, token = internal_token_state()
    if state != 'ok' or not isinstance(provided, str) or not provided:
        return False
    return secrets.compare_digest(provided.encode(), token.encode())


def token_fingerprint():
    state, token = internal_token_state()
    if state != 'ok':
        return 'internal:unconfigured'
    return 'internal:' + hashlib.sha256(token.encode()).hexdigest()[:16]


def allowed_models():
    raw = os.environ.get('ORAHAI_ALLOWED_MODELS', '')
    models = [m.strip() for m in raw.split(',') if m.strip()]
    return set(models) if models else None


def model_allowed(model, auto_name):
    allow = allowed_models()
    if allow is None:
        return True
    return model == auto_name or model in allow


def env_int(name, default, lo, hi):
    try:
        return max(lo, min(hi, int(os.environ.get(name, default))))
    except (TypeError, ValueError):
        warn('%s is not an integer; using %s' % (name, default))
        return default


class RateLimiter:
    """Sliding-window per-key limiter with bounded memory."""

    def __init__(self, limit, window_s, max_keys=4096):
        self.limit = limit
        self.window = window_s
        self.max_keys = max_keys
        self._hits = collections.OrderedDict()
        self._lock = threading.Lock()

    def allow(self, key, now=None):
        now = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._hits.get(key)
            if bucket is None:
                if len(self._hits) >= self.max_keys:
                    self._hits.popitem(last=False)
                bucket = collections.deque()
                self._hits[key] = bucket
            else:
                self._hits.move_to_end(key)
            cutoff = now - self.window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return False
            bucket.append(now)
            return True


class AuthGuard:
    """Per-IP failed-auth lockout. No global lockout (that would let anyone
    lock the owner out); failures are logged without credential material."""

    def __init__(self, max_failures=10, window_s=300, lockout_s=300, max_keys=4096):
        self.max_failures = max_failures
        self.window = window_s
        self.lockout = lockout_s
        self.max_keys = max_keys
        self._failures = collections.OrderedDict()
        self._locked_until = {}
        self._lock = threading.Lock()

    def locked(self, key, now=None):
        now = time.monotonic() if now is None else now
        with self._lock:
            until = self._locked_until.get(key, 0)
            if until <= now:
                self._locked_until.pop(key, None)
                return False
            return True

    def record_failure(self, key, now=None):
        now = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._failures.get(key)
            if bucket is None:
                if len(self._failures) >= self.max_keys:
                    self._failures.popitem(last=False)
                bucket = collections.deque()
                self._failures[key] = bucket
            else:
                self._failures.move_to_end(key)
            cutoff = now - self.window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            bucket.append(now)
            log('auth failure from %s (%d in window)' % (key, len(bucket)))
            if len(bucket) >= self.max_failures:
                self._locked_until[key] = now + self.lockout
                bucket.clear()
                log('auth lockout for %s for %ds' % (key, self.lockout))
                return True
            return False

    def record_success(self, key):
        with self._lock:
            self._failures.pop(key, None)


class InferenceGate:
    """Bounded inference concurrency with an owner reserve.

    Non-owner callers may use at most total-1 slots (when total>=2), so a
    guest flood can never occupy every slot. With total==1 there is no
    reserve; that is the operator's explicit choice.
    """

    def __init__(self, total=None):
        self.total = total if total is not None else env_int('ORAHAI_MAX_INFERENCE', 3, 1, 8)
        self._active = 0
        self._cond = threading.Condition()

    def acquire(self, owner, timeout_s):
        deadline = time.monotonic() + max(0, timeout_s)
        with self._cond:
            while True:
                limit = self.total if (owner or self.total == 1) else self.total - 1
                if self._active < limit:
                    self._active += 1
                    return True
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._cond.wait(min(remaining, 1.0))

    def release(self):
        with self._cond:
            if self._active > 0:
                self._active -= 1
            self._cond.notify_all()

    @property
    def active(self):
        with self._cond:
            return self._active


class TTLCache:
    def __init__(self, ttl_s, max_entries=64):
        self.ttl = ttl_s
        self.max_entries = max_entries
        self._data = collections.OrderedDict()
        self._lock = threading.Lock()

    def get(self, key, now=None):
        now = time.monotonic() if now is None else now
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            if now - entry[0] > self.ttl:
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return entry[1]

    def put(self, key, value, now=None):
        now = time.monotonic() if now is None else now
        with self._lock:
            self._data[key] = (now, value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)


def startup_warnings(cf_configured, cf_problems):
    state, _ = internal_token_state()
    if state == 'unset':
        warn('ORAHAI_INTERNAL_TOKEN[_FILE] not set: owner endpoints rely on '
             'loopback only (any local app can reach them). Set a >=32-char '
             'random token in the service env or a 0600 token file.')
    if cf_problems:
        for problem in cf_problems:
            warn('Cloudflare Access env problem: ' + problem +
                 ' (public host fails closed until fixed)')
    elif not cf_configured:
        warn('CF_ACCESS_ISSUER/CF_ACCESS_AUD/ORAHAI_OWNER_EMAIL not set: '
             'public host relies on the owner password only, Cloudflare '
             'Access JWTs are not verified.')
    if allowed_models() is None:
        log('ORAHAI_ALLOWED_MODELS not set: any provider-reported model may be selected')
