import threading,time,json,urllib.request,urllib.error,re
jobs={};lock=threading.Lock()
def handle(h,p):
 if h.headers.get('Origin')!='https://ai.orahdex.site':return h.err(403,'Origin rejected')
 try:
  n=int(h.headers.get('Content-Length','0'))
  if not 0<n<=12000000:return h.err(400,'Invalid request')
  d=json.loads(h.rfile.read(n));key=d.get('key','')
  if not re.fullmatch('[a-f0-9]{64}',key):return h.err(400,'Invalid job key')
  with lock:
   for k,j in list(jobs.items()):
    if j['done'] and time.time()-j['time']>3600:del jobs[k]
   j=jobs.get(key)
   if p.endswith('start') and not j:
    if sum(not x['done'] for x in jobs.values())>=2 or len(jobs)>=100:return h.err(429,'AI busy')
    j={'events':[],'done':False,'time':time.time(),'stop':False};jobs[key]=j
    payload=d['payload']
    def run():
     try:
      req=urllib.request.Request('http://127.0.0.1:11441/account/chat-stream',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Origin':'https://ai.orahdex.site'})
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
   if not j:return h.err(404,'Job expired')
   if p.endswith('stop'):
    j['stop']=True
    # Close the upstream stream so generation actually stops server-side
    # (e.g. chat deleted while processing) instead of running to completion.
    resp=j.get('response')
    if resp is not None:
     try:resp.close()
     except Exception:pass
   offset=max(0,int(d.get('offset',0)))
   result={'events':j['events'][offset:],'finished':j['done']}
  return h.response(200,result)
 except Exception:return h.err(400,'Background request failed')
