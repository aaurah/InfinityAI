"""Private primary-engine router; one bounded local fallback."""
import contextlib, fcntl, json, pathlib, threading, time, urllib.error
LOCAL = 'http://127.0.0.1:11434'
FALLBACK = 'qwen2.5:0.5b'
ANDROID_ID = 'android:' + FALLBACK
MIN_AVAILABLE_KIB = 2560 * 1024
MIN_SWAP_FREE_KIB = 128 * 1024
TTL = 8
_cache = None
_lock = threading.Lock()

def memory_ok():
    try:
        mem = {}
        for line in pathlib.Path('/proc/meminfo').read_text().splitlines():
            parts=line.split()
            if len(parts)>1: mem[parts[0].rstrip(':')]=int(parts[1])
        return mem.get('MemAvailable',0)>=MIN_AVAILABLE_KIB and (not mem.get('SwapTotal',0) or mem.get('SwapFree',0)>=MIN_SWAP_FREE_KIB)
    except Exception:
        return False

def read_json(request,url,timeout):
    with request(url,timeout=timeout) as response:
        raw=response.read(2097153)
        if len(raw)>2097152:raise ValueError('Upstream response too large')
        return json.loads(raw)

def discover(request,remote,force=False):
    global _cache
    with _lock:
        if not force and _cache and time.monotonic()-_cache[0]<TTL:
            return _cache[1]
        phone=[]
        phone_online=False
        try:
            try:
                data=read_json(request,remote+'/v1/models',3)
                identifiers=[m.get('id') for m in data.get('data',[]) if isinstance(m,dict)]
            except urllib.error.HTTPError as e:
                if e.code not in (404,405,501): raise
                data=read_json(request,remote+'/api/tags',3)
                identifiers=[m.get('name') for m in data.get('models',[]) if isinstance(m,dict)]
            phone_online=True
            for model in identifiers[:128]:
                if isinstance(model,str) and 0<len(model)<=256 and not model.startswith('android:') and model not in ('auto','orahai-auto:latest') and 'embed' not in model.lower() and model not in phone:
                    phone.append(model)
        except Exception:
            pass
        local_online=False
        installed=False
        try:
            data=read_json(request,LOCAL+'/api/tags',2)
            local_online=True
            installed=any(m.get('name')==FALLBACK for m in data.get('models',[]) if isinstance(m,dict))
        except Exception:
            pass
        safe=memory_ok()
        state={'iphone_online':phone_online,'iphone_models':phone,'android_online':local_online,'android_installed':installed,'android_ready':installed and safe,'android_memory_ok':safe}
        _cache=(time.monotonic(),state)
        return state

def invalidate():
    global _cache
    with _lock: _cache=None

def models(state):
    result=[{'name':n,'model':n,'size':0,'provider':'iphone','details':{}} for n in state['iphone_models']]
    if state['android_ready']:
        result.append({'name':ANDROID_ID,'model':ANDROID_ID,'size':0,'provider':'android','details':{'family':'qwen'}})
    return result

class RouteError(Exception):
    def __init__(self,message,status=503):
        super().__init__(message)
        self.status=status

@contextlib.contextmanager
def open_chat(request,remote,selected,prompt,limit,stream,lock_path):
    state=discover(request,remote)
    auto=selected in ('auto','orahai-auto:latest',None)
    candidates=state['iphone_models']
    if not auto and selected!=ANDROID_ID and selected not in candidates:
        raise RouteError('Selected model unavailable; choose Automatic to enable fallback',400)
    if auto and candidates or not auto and selected in candidates:
        m=candidates[0] if auto else selected
        try:
            upstream=request(remote+'/v1/chat/completions',{'model':m,'messages':prompt,'max_tokens':limit,'stream':stream},timeout=30)
        except Exception:
            invalidate()
            if not auto: raise RouteError('Selected OrahAI model unavailable; choose Automatic to enable fallback')
        else:
            with upstream:
                yield upstream,m,False
            return
    if not auto and selected!=ANDROID_ID:
        raise RouteError('Selected OrahAI model unavailable; choose Automatic to enable fallback')
    if not state['android_installed']:
        raise RouteError('OrahAI unavailable and no fallback installed')
    if not memory_ok():
        raise RouteError('OrahAI unavailable; fallback paused to protect OrahDEX memory')
    if sum(len(m.get('content','')) for m in prompt)>5000:
        raise RouteError('Fallback supports short text chats only; reconnect OrahAI for longer requests',400)
    # Two fallback slots so two users can stream together even when the
    # primary engine is down; a third waits via the caller's 429 retry.
    guard=None
    for suffix in ('','.2'):
        candidate=open(str(lock_path)+suffix,'a')
        try:
            fcntl.flock(candidate,fcntl.LOCK_EX|fcntl.LOCK_NB);guard=candidate;break
        except BlockingIOError:
            candidate.close()
    if guard is None: raise RouteError('Fallback busy; retry shortly',429)
    with guard:
        try:
            if not memory_ok(): raise RouteError('Fallback paused to protect OrahDEX memory')
            params={'model':FALLBACK,'messages':prompt,'stream':stream,'keep_alive':0,'options':{'num_ctx':1024,'num_predict':min(limit,160),'num_thread':2,'temperature':0.3}}
            with request(LOCAL+'/api/chat',params,timeout=75) as upstream:
                yield upstream,ANDROID_ID,True
        finally:
            fcntl.flock(guard,fcntl.LOCK_UN)

