import threading,time,json,urllib.request,urllib.error,re,hashlib,secrets
from http.cookies import SimpleCookie
try:
 import principal
except Exception:
 principal=None  # fail closed: unsigned internal calls are guest principal
jobs={};lock=threading.Lock();_seq=[0]
JOB_TTL=900  # a running job older than this is wedged; expire it (audit H5)
QUEUE_TTL=1800  # a queued job waiting longer than this expires
MAX_RUNNING=3  # concurrent generations: 2 users stream together + owner slot
MAX_QUEUED=20  # fair FIFO queue beyond that: multi-user waits, never 404/429
MAX_PER_OWNER=4  # queued+running per owner: one user cannot flood the queue
MAX_JOBS=100
def _cleanup(now):
 for k,j in list(jobs.items()):
  if j['done'] and now-j['time']>3600:del jobs[k]
  elif not j['done']:
   ttl=QUEUE_TTL if j.get('state')=='queued' else JOB_TTL
   if now-j.get('state_time',j['time'])>ttl:
    j['stop']=True;del jobs[k]
def _owner(h):
 # Stable ownership key per principal, mirroring attachment_owner in
 # server.py: owner device, account session, or guest HttpOnly cookie.
 # Two phones are two guests (distinct cookies) even on one Wi-Fi/IP.
 try:
  if h.device_bearer():return 'owner:'+str(h.device_id()),'owner'
 except Exception:pass
 try:
  uid=h.session()[0]
  if uid:return 'account:'+str(uid),'account'
 except Exception:pass
 try:
  t=SimpleCookie(h.headers.get('Cookie',''))['__Host-orah_att'].value
  if re.fullmatch('[A-Za-z0-9_-]{43}',t):
   return 'guest:'+hashlib.sha256(t.encode()).hexdigest(),'guest'
 except Exception:pass
 t=secrets.token_urlsafe(32)
 secure='; Secure' if h.headers.get('Origin')=='https://ai.orahdex.site' else ''
 try:h._pending_cookie=('__Host-orah_att='+t+'; Path=/; HttpOnly; '
                        'SameSite=Strict; Max-Age=604800'+secure)
 except Exception:pass
 return 'guest:'+hashlib.sha256(t.encode()).hexdigest(),'guest'
def _queue_position(j):
 queued=sorted((x for x in jobs.values()
                if x.get('state')=='queued' and not x['done']),
               key=lambda x:x['seq'])
 for i,x in enumerate(queued):
  if x is j:return i+1
 return 0
def _dispatch():
 # Caller holds lock. Promote queued jobs while a running slot is free,
 # fair across owners: fewest running first, then earliest queued.
 while sum(x.get('state')=='running' and not x['done']
           for x in jobs.values())<MAX_RUNNING:
  queued=[x for x in jobs.values()
          if x.get('state')=='queued' and not x['done'] and not x['stop']]
  if not queued:return
  running_by={}
  for x in jobs.values():
   if x.get('state')=='running' and not x['done']:
    running_by[x.get('owner')]=running_by.get(x.get('owner'),0)+1
  j=min(queued,key=lambda x:(running_by.get(x.get('owner'),0),x['seq']))
  j['state']='running';j['state_time']=time.time()
  j['events'].append({'phase':'Generating…'})
  threading.Thread(target=_run,args=(j,),daemon=True).start()
def _run(j):
 payload=j.pop('payload',None)
 # Sign fresh at run time: a job queued >MAX_AGE must not arrive stale
 # (principal would degrade to guest and attachments would not resolve).
 signed=principal.sign_headers(j.get('who','guest'),j.get('owner')) if principal else {}
 try:
  req=urllib.request.Request(
   'http://127.0.0.1:11441/account/chat-stream',
   data=json.dumps(payload).encode(),
   headers={'Content-Type':'application/json',
            'Origin':'https://ai.orahdex.site',**signed})
  # Upstream 429 (shared local rate limits / chat semaphore) is a queue
  # wait, not a failure: retry for up to 3 minutes before giving up.
  deadline=time.monotonic()+180
  while not j['stop']:
   try:
    with urllib.request.urlopen(req,timeout=240) as r:
     j['response']=r
     for line in r:
      if j['stop']:break
      z=json.loads(line)
      with lock:
       if not j['stop'] and len(j['events'])<20000:j['events'].append(z)
    break
   except urllib.error.HTTPError as e:
    if e.code!=429 or time.monotonic()>=deadline:raise
    with lock:
     if not any(x.get('phase','').startswith('AI busy')
                for x in j['events'][-3:]):
      j['events'].append({'phase':'AI busy — queued, retrying'})
    for _ in range(5):
     if j['stop']:break
     time.sleep(1)
 except urllib.error.HTTPError as e:
  if not j['stop']:
   try:detail=json.loads(e.read(4096)).get('error','AI request failed')
   except Exception:detail='AI request failed'
   with lock:j['events'].append(
    {'error':detail if isinstance(detail,str) and len(detail)<300
     else 'AI request failed'})
 except Exception:
  if not j['stop']:
   with lock:j['events'].append(
    {'error':'Local inference unavailable or busy. Please retry shortly.'})
 finally:
  with lock:
   j['done']=True;j['time']=time.time();j['state']='done'
   j.pop('response',None)
   _dispatch()  # hand the freed slot to the next queued user
def handle(h,p):
 if h.headers.get('Origin')!='https://ai.orahdex.site':return h.err(403,'Origin rejected')
 try:
  n=int(h.headers.get('Content-Length','0'))
  if not 0<n<=12000000:return h.err(400,'Invalid request')
  d=json.loads(h.rfile.read(n))
  if not isinstance(d,dict):return h.err(400,'Invalid request')
  key=d.get('key','')
  if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{64}',key):return h.err(400,'Invalid job key')
  offset=d.get('offset',0)
  if not isinstance(offset,int) or offset<0:return h.err(400,'Invalid offset')
  payload=None
  if p.endswith('start'):
   # Validate BEFORE inserting the job: a malformed start must never
   # occupy a capacity slot (audit H5 wedge).
   payload=d.get('payload')
   if not isinstance(payload,dict):return h.err(400,'Invalid payload')
  owner,who=_owner(h)
  with lock:
   _cleanup(time.time())
   j=jobs.get(key)
   if j is not None and j.get('owner') not in (None,owner):
    return h.err(404,'Job expired')  # another user's job: do not leak it
   if p.endswith('start') and not j:
    mine=sum(1 for x in jobs.values()
             if x.get('owner')==owner and not x['done'])
    queued=sum(1 for x in jobs.values()
               if x.get('state')=='queued' and not x['done'])
    if mine>=MAX_PER_OWNER or queued>=MAX_QUEUED or len(jobs)>=MAX_JOBS:
     return h.err(429,'AI busy — queue full, please retry shortly')
    _seq[0]+=1
    j={'events':[],'done':False,'time':time.time(),'state_time':time.time(),
       'stop':False,'state':'queued','owner':owner,'seq':_seq[0],
       'payload':payload,'who':who}
    jobs[key]=j
    _dispatch()
    if j['state']=='queued':
     j['events'].append({'phase':'Queued — position %d, your turn soon'
                         %_queue_position(j)})
   if not j:return h.err(404,'Job expired')
   if p.endswith('stop'):
    j['stop']=True
    if j.get('state')=='queued':
     j['done']=True;j['state']='done';j['time']=time.time()
     j.pop('payload',None)
    # Close the upstream stream so generation actually stops server-side
    # (e.g. chat deleted while processing) instead of running to completion.
    resp=j.get('response')
    if resp is not None:
     try:resp.close()
     except Exception:pass
    _dispatch()
   result={'events':j['events'][offset:],'finished':j['done'],
           'state':j.get('state','running'),
           'queue_position':_queue_position(j)}
  return h.response(200,result)
 except Exception:return h.err(400,'Background request failed')
