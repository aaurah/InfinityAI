"""Primary-engine router with automatic inbuilt Termux-model fallback.

If the primary (remote) engine is off/unreachable/errors before the first
token, chat seamlessly retries on the local Termux Ollama model. A circuit
breaker stops every request paying a dead-primary probe timeout, and
recovery is automatic once the breaker window passes and a probe succeeds.
"""
import contextlib, fcntl, json, os, pathlib, re, threading, time, urllib.error
LOCAL = 'http://127.0.0.1:11434'
FALLBACK = 'qwen2.5:0.5b'
ANDROID_ID = 'android:' + FALLBACK
# Best inbuilt model first; only used when actually installed locally.
PREFERRED_LOCAL = ('qwen2.5:3b','llama3.2:3b','qwen2.5:1.5b','llama3.2:1b',
                   'gemma3:1b','qwen2.5:0.5b','llama3.2:latest')
# Memory admission scales with the actual inbuilt model instead of a flat
# 2.5 GiB gate: a ~0.4 GiB 0.5b model must run on a phone with ~1.6 GiB
# available, while a 3b model still needs far more headroom.
MIB = 1024 * 1024
SYSTEM_RESERVE_MIB = 640
RUNTIME_OVERHEAD_MIB = 192
ABSOLUTE_FLOOR_MIB = 512
TTL = 8
PROBE_TIMEOUT = 1.5
PRIMARY_TIMEOUT = 12
BREAKER_S = 30
FALLBACK_PROMPT_BUDGET = 3500
_cache = None
_primary_down_until = 0.0
_lock = threading.Lock()

def _env_int(name, default, lo, hi):
    try: return max(lo, min(hi, int(os.environ.get(name, default))))
    except Exception: return default

def memory_snapshot():
    """Meminfo in KiB; {} when unreadable (fail closed)."""
    try:
        mem = {}
        for line in pathlib.Path('/proc/meminfo').read_text().splitlines():
            parts=line.split()
            if len(parts)>1: mem[parts[0].rstrip(':')]=int(parts[1])
        return mem
    except Exception:
        return {}

def _params_b(model):
    m=re.search(r'[:\-]([0-9]+(?:\.[0-9]+)?)(b|m)\b', str(model).lower())
    if not m: return None
    value=float(m.group(1))
    return value/1000 if m.group(2)=='m' else value

def model_plan(model, size_bytes=0, mem=None, loaded=False):
    """Scaled admission plan: slots 0/1/2, context and token cap.

    Required = weights (skipped when already resident in Ollama, since
    MemAvailable already excludes them) + KV cache per slot + runtime
    overhead + system reserve. A second parallel slot needs its own KV
    plus extra headroom, so low memory degrades to one slot instead of
    blocking chat entirely. Heavy swap use adds a bounded reserve rather
    than hard-blocking a small model that otherwise fits.
    """
    if mem is None: mem=memory_snapshot()
    avail_mib=mem.get('MemAvailable',0)//1024
    params=_params_b(model)
    if size_bytes and size_bytes>0:
        weights_mib=int(size_bytes/MIB*1.2)
    elif params:
        weights_mib=int(params*650*1.2)
    else:
        weights_mib=1100
    if params is not None and params<=0.7: ctx=1024
    elif params is not None and params<=1.7: ctx=1536
    else: ctx=2048
    kv_mib=int(min(384, max(48, (params or 1.5)*96))*(ctx/1024))
    reserve=384 if loaded else SYSTEM_RESERVE_MIB
    if mem.get('SwapTotal',0) and mem.get('SwapFree',0)<128*1024:
        reserve+=128
    base=(0 if loaded else weights_mib)+kv_mib+RUNTIME_OVERHEAD_MIB+reserve
    slots=0
    if avail_mib>=ABSOLUTE_FLOOR_MIB and avail_mib>=base:
        slots=2 if avail_mib>=base+kv_mib+320 else 1
    tight=slots and avail_mib<base*1.15
    return {'slots':slots,'num_ctx':ctx,
            'num_predict':192 if tight else (256 if ctx<=1024 else 384),
            'available_mib':int(avail_mib),'required_mib':int(base),
            'weights_mib':int(weights_mib),'loaded':bool(loaded)}

def memory_ok(model=None, size_bytes=0, loaded=False):
    return model_plan(model or FALLBACK, size_bytes, loaded=loaded)['slots']>=1

def read_json(request,url,timeout):
    with request(url,timeout=timeout) as response:
        raw=response.read(2097153)
        if len(raw)>2097152:raise ValueError('Upstream response too large')
        return json.loads(raw)

def _mark_primary_down():
    global _primary_down_until, _cache
    with _lock:
        _primary_down_until = time.monotonic() + _env_int('ORAHAI_PRIMARY_BREAKER_S', BREAKER_S, 5, 600)
        _cache = None

def _mark_primary_up():
    global _primary_down_until
    with _lock: _primary_down_until = 0.0

def primary_circuit_open():
    with _lock: return time.monotonic() < _primary_down_until

def discover(request,remote,force=False):
    global _cache
    with _lock:
        if not force and _cache and time.monotonic()-_cache[0]<TTL:
            return _cache[1]
        breaker_open = time.monotonic() < _primary_down_until
    phone=[]
    phone_online=False
    if not breaker_open:
        try:
            try:
                data=read_json(request,remote+'/v1/models',PROBE_TIMEOUT)
                identifiers=[m.get('id') for m in data.get('data',[]) if isinstance(m,dict)]
            except urllib.error.HTTPError as e:
                if e.code not in (404,405,501): raise
                data=read_json(request,remote+'/api/tags',PROBE_TIMEOUT)
                identifiers=[m.get('name') for m in data.get('models',[]) if isinstance(m,dict)]
            phone_online=True
            for model in identifiers[:128]:
                if isinstance(model,str) and 0<len(model)<=256 and not model.startswith('android:') and model not in ('auto','orahai-auto:latest') and 'embed' not in model.lower() and model not in phone:
                    phone.append(model)
            _mark_primary_up()
        except Exception:
            _mark_primary_down()
    local_online=False
    local_models=[]
    local_sizes={}
    try:
        data=read_json(request,LOCAL+'/api/tags',2)
        local_online=True
        for m in data.get('models',[]):
            if isinstance(m,dict) and isinstance(m.get('name'),str):
                local_models.append(m['name'])
                if isinstance(m.get('size'),(int,float)) and m['size']>0:
                    local_sizes[m['name']]=int(m['size'])
    except Exception:
        pass
    loaded=set()
    try:
        data=read_json(request,LOCAL+'/api/ps',2)
        loaded={m.get('name') for m in data.get('models',[]) if isinstance(m,dict)}
    except Exception:
        pass
    mem=memory_snapshot()
    candidates=[m for m in PREFERRED_LOCAL if m in local_models]
    # Best model that actually fits current memory; a big installed model
    # must not block a smaller installed one that can answer.
    chosen=None; plan=None
    for m in candidates:
        candidate_plan=model_plan(m,local_sizes.get(m,0),mem,m in loaded)
        if candidate_plan['slots']>=1:
            chosen,plan=m,candidate_plan;break
    if chosen is None and candidates:
        chosen=min(candidates,key=lambda m:model_plan(m,local_sizes.get(m,0),mem,m in loaded)['required_mib'])
        plan=model_plan(chosen,local_sizes.get(chosen,0),mem,chosen in loaded)
    installed=chosen is not None
    safe=bool(plan and plan['slots']>=1)
    state={'iphone_online':phone_online,'iphone_models':phone,'android_online':local_online,
           'android_installed':installed,'android_ready':installed and safe,
           'android_memory_ok':safe,'android_model':chosen or FALLBACK,
           'android_model_size':local_sizes.get(chosen,0) if chosen else 0,
           'android_loaded':bool(chosen and chosen in loaded),
           'android_slots':plan['slots'] if plan else 0,
           'android_memory_available_mib':plan['available_mib'] if plan else mem.get('MemAvailable',0)//1024,
           'android_memory_required_mib':plan['required_mib'] if plan else 0,
           'primary_circuit_open':primary_circuit_open()}
    with _lock: _cache=(time.monotonic(),state)
    return state

def invalidate():
    global _cache
    with _lock: _cache=None

def models(state):
    result=[{'name':n,'model':n,'size':0,'provider':'iphone','details':{}} for n in state['iphone_models']]
    if state['android_ready']:
        result.append({'name':'android:'+state.get('android_model',FALLBACK),'model':'android:'+state.get('android_model',FALLBACK),'size':0,'provider':'android','details':{'family':'local'}})
    return result

class RouteError(Exception):
    def __init__(self,message,status=503):
        super().__init__(message)
        self.status=status

class _Buffered:
    """Upstream wrapper replaying bytes peeked before first-token check."""
    def __init__(self, upstream, prefix=b''):
        self._up=upstream; self._buf=prefix
    def read(self, size=-1):
        if self._buf:
            if size is None or size<0:
                out,self._buf=self._buf,b''
                return out+(self._up.read() or b'')
            out,self._buf=self._buf[:size],self._buf[size:]
            if len(out)<size:
                out+=self._up.read(size-len(out)) or b''
            return out
        return self._up.read(size)
    def readline(self, size=-1):
        if self._buf:
            if b'\n' in self._buf:
                line,self._buf=self._buf.split(b'\n',1)
                return line+b'\n'
            out,self._buf=self._buf,b''
            return out+(self._up.readline(size) or b'')
        return self._up.readline(size)
    def close(self):
        try: self._up.close()
        except Exception: pass
    def __enter__(self): return self
    def __exit__(self,*a): self.close()

def _peek_primary(upstream, stream):
    """Return _Buffered if primary produced a valid first token/body.

    Raises on error/EOF before any content so caller can fall back with
    no duplicate reply. Mid-stream failure after content is NOT retried.
    """
    if not stream:
        raw=upstream.read(2097153)
        if not raw or len(raw)>2097152: raise ValueError('empty primary response')
        data=json.loads(raw)
        if isinstance(data,dict) and data.get('error'): raise ValueError('primary error')
        content=''
        try: content=data['choices'][0]['message']['content']
        except Exception: pass
        if not content: raise ValueError('primary returned no content')
        return _Buffered(upstream, raw)
    prefix=b''
    deadline=time.monotonic()+PRIMARY_TIMEOUT
    while time.monotonic()<deadline:
        line=upstream.readline(1048577)
        if not line: raise ValueError('primary stream ended before first token')
        prefix+=line
        if len(prefix)>1048576: raise ValueError('primary stream too large')
        text=line.strip()
        if text.startswith(b'data:'): text=text[5:].strip()
        if not text: continue
        if text==b'[DONE]': raise ValueError('primary stream ended before first token')
        try: chunk=json.loads(text)
        except Exception: continue
        if isinstance(chunk,dict) and chunk.get('error'):
            raise ValueError('primary error before first token')
        part=''
        try: part=chunk['choices'][0]['delta'].get('content') or ''
        except Exception: pass
        if part: return _Buffered(upstream, prefix)
    raise ValueError('primary first-token timeout')

def fit_fallback_prompt(prompt, budget=FALLBACK_PROMPT_BUDGET):
    """Shrink long/attachment prompts to inbuilt-model context instead of
    rejecting: keep instructions + latest turns, truncate middles."""
    msgs=[]
    for m in prompt:
        if not isinstance(m,dict): continue
        content=m.get('content')
        if not isinstance(content,str): content='' if content is None else str(content)
        msgs.append({'role':m.get('role','user'),'content':content})
    if sum(len(m['content']) for m in msgs)<=budget:
        return msgs
    system=[m for m in msgs if m['role']=='system'][:2]
    rest=[m for m in msgs if m['role']!='system']
    out=[]
    used=0
    for m in system:
        text=m['content'][:600]
        out.append({'role':'system','content':text}); used+=len(text)
    tail=[]
    for m in reversed(rest):
        room=budget-used-sum(len(x['content']) for x in tail)
        if room<=0: break
        text=m['content']
        if len(text)>room:
            keep=max(200,room-40)
            text=text[:keep//2]+'\n…[trimmed for inbuilt model]…\n'+text[-keep//2:]
        tail.append({'role':m['role'],'content':text})
        if len(tail)>=4: break
    return out+list(reversed(tail))

@contextlib.contextmanager
def _fallback_chat(request,state,prompt,limit,stream,lock_path):
    if not state['android_installed']:
        raise RouteError('OrahAI unavailable and no inbuilt model installed')
    model=state.get('android_model') or FALLBACK
    plan=model_plan(model,state.get('android_model_size',0),loaded=state.get('android_loaded',False))
    if plan['slots']<1:
        raise RouteError('OrahAI unavailable; inbuilt model paused to protect memory')
    fitted=fit_fallback_prompt(prompt)
    # Adaptive slots: two users stream together when memory allows; low
    # memory runs one slot and the next user queues/retries, not errors
    # as unavailable. Extra users wait via the caller's fair queue/429.
    guard=None
    for suffix in ('','.2')[:plan['slots']]:
        candidate=open(str(lock_path)+suffix,'a')
        try:
            fcntl.flock(candidate,fcntl.LOCK_EX|fcntl.LOCK_NB);guard=candidate;break
        except BlockingIOError:
            candidate.close()
    if guard is None: raise RouteError('Inbuilt model busy; retry shortly',429)
    with guard:
        try:
            # Only an absolute floor re-check here: once the model starts
            # loading MemAvailable drops by its weights, and re-applying
            # the full admission formula would block its own request.
            if memory_snapshot().get('MemAvailable',0)//1024<256:
                raise RouteError('Inbuilt model paused to protect memory')
            params={'model':model,'messages':fitted,'stream':stream,'keep_alive':0,
                    'options':{'num_ctx':plan['num_ctx'],
                               'num_predict':min(limit,plan['num_predict']),
                               'num_thread':2,'temperature':0.3}}
            try:
                upstream=request(LOCAL+'/api/chat',params,timeout=75)
            except Exception:
                raise RouteError('Inbuilt model unavailable; retry shortly')
            with upstream:
                yield upstream,'android:'+model,True
        finally:
            fcntl.flock(guard,fcntl.LOCK_UN)

@contextlib.contextmanager
def open_chat(request,remote,selected,prompt,limit,stream,lock_path):
    state=discover(request,remote)
    auto=selected in ('auto','orahai-auto:latest',None)
    candidates=state['iphone_models']
    fallback_id='android:'+(state.get('android_model') or FALLBACK)
    if not auto and not str(selected).startswith('android:') and selected not in candidates:
        # A stored/legacy primary selection must not dead-end when that
        # device is off: treat it as Automatic so fallback can answer.
        auto=True
    if candidates and (auto or selected in candidates):
        m=candidates[0] if auto else selected
        upstream=None
        try:
            upstream=request(remote+'/v1/chat/completions',{'model':m,'messages':prompt,'max_tokens':limit,'stream':stream},timeout=PRIMARY_TIMEOUT)
            buffered=_peek_primary(upstream,stream)
        except Exception:
            _mark_primary_down()
            try:
                if upstream is not None: upstream.close()
            except Exception: pass
            if not auto:
                raise RouteError('Selected OrahAI model unavailable; choose Automatic to enable fallback')
            # fall through to inbuilt Termux model, refreshing local state
            state=discover(request,remote,force=True)
        else:
            _mark_primary_up()
            with buffered:
                yield buffered,m,False
            return
    with _fallback_chat(request,state,prompt,limit,stream,lock_path) as result:
        yield result
