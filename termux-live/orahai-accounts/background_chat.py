import threading,time,json,urllib.request,urllib.error,re
try:
 import principal
except Exception:
 principal=None  # fail closed: unsigned internal calls are guest principal
jobs={};lock=threading.Lock()
JOB_TTL=900  # a not-done job older than this is wedged; expire it (audit H5)
def _cleanup(now):
 for k,j in list(jobs.items()):
  if j['done'] and now-j['time']>3600:del jobs[k]
  elif not j['done'] and now-j['time']>JOB_TTL:
   j['stop']=True;del jobs[k]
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
  who='guest'
  if principal and p.endswith('start'):
   who='owner' if h.device_bearer() else 'account' if h.session()[0] else 'guest'
  with lock:
   _cleanup(time.time())
   j=jobs.get(key)
   if p.endswith('start') and not j:
    if sum(not x['done'] for x in jobs.values())>=2 or len(jobs)>=100:return h.err(429,'AI busy')
    j={'events':[],'done':False,'time':time.time(),'stop':False};jobs[key]=j
    try:
     # Sign the caller's real principal (from its session cookies) so the
     # internal chat call cannot be forged into owner by a guest payload.
     signed=principal.sign_headers(who) if principal else {}
     def run():
      try:
       req=urllib.request.Request('http://127.0.0.1:11441/account/chat-stream',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Origin':'https://ai.orahdex.site',**signed})
       deadline=time.monotonic()+15
       while not j['stop']:
        try:
         with urllib.request.urlopen(req,timeout=240) as r:
          j['response']=r
          for line in r:
           if j['stop']:break
           z=json.loads(line)
           with lock:
            if not j['stop']:j['events'].append(z)
         break
        except urllib.error.HTTPError as e:
         if e.code!=429 or time.monotonic()>=deadline:raise
         with lock:
          if not j['events']:j['events'].append({'phase':'AI busy — retrying briefly'})
         for _ in range(10):
          if j['stop']:break
          time.sleep(1)
      except urllib.error.HTTPError as e:
       if not j['stop']:
        try:detail=json.loads(e.read(4096)).get('error','AI request failed')
        except Exception:detail='AI request failed'
        with lock:j['events'].append({'error':detail if isinstance(detail,str) and len(detail)<300 else 'AI request failed'})
      except Exception:
       if not j['stop']:
        with lock:j['events'].append({'error':'Local inference unavailable or busy. Please retry shortly.'})
      finally:
       with lock:j['done']=True;j['time']=time.time()
     threading.Thread(target=run,daemon=True).start()
    except Exception:
     # Any failure creating the job removes it; slots never leak.
     jobs.pop(key,None)
     return h.err(400,'Background request failed')
   if not j:return h.err(404,'Job expired')
   if p.endswith('stop'):
    j['stop']=True
    # Close the upstream stream so generation actually stops server-side
    # (e.g. chat deleted while processing) instead of running to completion.
    resp=j.get('response')
    if resp is not None:
     try:resp.close()
     except Exception:pass
   result={'events':j['events'][offset:],'finished':j['done']}
  return h.response(200,result)
 except Exception:return h.err(400,'Background request failed')
