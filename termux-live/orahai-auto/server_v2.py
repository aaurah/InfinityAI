import os,json,urllib.request,threading,sqlite3,time,re
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
ROOT=Path(__file__).parent
BASE='http://127.0.0.1:11434'
LOCK=threading.Lock()

# --- Audit M7: legacy gateway, disabled by default ---
# These pre-pwa-v4 gateways have no owner auth of their own and a
# caller-chosen-session memory store. They refuse to start unless the
# operator explicitly sets ORAHAI_LEGACY_GATEWAY=1 AND configures an
# internal token (ORAHAI_INTERNAL_TOKEN or ORAHAI_INTERNAL_TOKEN_FILE,
# 0600); every request must then carry X-Orah-Internal-Token.
import secrets as _secrets
def _legacy_token():
 token=os.environ.get('ORAHAI_INTERNAL_TOKEN','').strip()
 if not token and os.environ.get('ORAHAI_INTERNAL_TOKEN_FILE','').strip():
  try:
   fd=os.open(os.environ['ORAHAI_INTERNAL_TOKEN_FILE'].strip(),os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
   try:
    st=os.fstat(fd)
    if st.st_uid!=os.getuid() or st.st_mode&0o077:return ''
    token=os.read(fd,4097).decode().strip()
   finally:os.close(fd)
  except Exception:return ''
 return token if len(token)>=16 and not any(c.isspace() for c in token) else ''
def legacy_enabled():
 return os.environ.get('ORAHAI_LEGACY_GATEWAY')=='1' and bool(_legacy_token())
def legacy_authorized(handler):
 token=_legacy_token()
 provided=handler.headers.get('X-Orah-Internal-Token','')
 return bool(token) and _secrets.compare_digest(provided.encode(),token.encode())
def legacy_main(port,handler):
 if not legacy_enabled():
  raise SystemExit('Legacy OrahAI gateway disabled: set ORAHAI_LEGACY_GATEWAY=1 and '
                   'ORAHAI_INTERNAL_TOKEN[_FILE] to run it (audit M7); pwa-v4 is the supported engine.')
 ThreadingHTTPServer(('127.0.0.1',port),handler).serve_forever()
def api(path,d=None):
 with urllib.request.urlopen(urllib.request.Request(BASE+path,data=None if d is None else json.dumps(d).encode(),headers={'Content-Type':'application/json'}),timeout=180) as r:
  raw=r.read(4194305)
  if len(raw)>4194304:raise RuntimeError('Upstream response too large')
  return json.loads(raw)
def memory(session, messages=None):
 with sqlite3.connect(ROOT/'memory.db') as db:
  db.execute('create table if not exists history(session text, content text)')
  if messages is not None: db.execute('insert into history values(?,?)',(session,json.dumps(messages)))
  return [json.loads(x[0]) for x in db.execute('select content from history where session=? order by rowid desc limit 3',(session,))]
def route(msg):
 s=next((str(m.get('content','')) for m in reversed(msg) if m.get('role')=='user'),'').lower()
 if any(m.get('images') for m in msg): return ['granite3.2-vision:2b','moondream:latest','gemma3:4b']
 if re.search(r'code|python|javascript|debug|program|github|function',s): return ['qwen2.5-coder:3b','qwen2.5-coder:1.5b','qwen2.5-coder:0.5b']
 if re.search(r'math|reason|prove|calculate|logic',s): return ['deepseek-r1:1.5b','qwen3:4b','phi3:mini']
 if len(s)>500: return ['qwen3:4b','qwen2.5:3b','llama3.2:3b']
 return ['qwen3:1.7b','gemma3:1b','qwen3:0.6b','llama3.2:1b','gemma3:270m']
def available():
 return int(next(x.split()[1] for x in open('/proc/meminfo') if x.startswith('MemAvailable:')))
def choose(candidates):
 tags={x['name']:x['size'] for x in api('/api/tags')['models']}
 active={x['name'] for x in api('/api/ps')['models']}
 for m in candidates:
  if m in tags and (m in active or (not active and available()>max(2200000,int(tags[m]/1024*1.5)+900000))): return m
 raise RuntimeError('AI busy or insufficient available RAM; retry when idle')
def infer(m,msg,stream=False):
 d={'model':m,'messages':msg,'stream':stream,'keep_alive':0,'options':{'num_ctx':1024,'num_thread':2,'num_predict':256}}
 if m.startswith('qwen3:'): d['think']=False
 if not stream:return api('/api/chat',d)
 return urllib.request.urlopen(urllib.request.Request(BASE+'/api/chat',data=json.dumps(d).encode(),headers={'Content-Type':'application/json'}),timeout=180)
HTML='''<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>OrahAI Auto</title><style>body{background:#101217;color:#eee;font:16px system-ui;max-width:800px;margin:auto;padding:24px}textarea,button{background:#20242e;color:white;border:1px solid #444;border-radius:12px;padding:14px}textarea{width:90%}button{cursor:pointer}pre{white-space:pre-wrap;line-height:1.6}</style><h1>OrahAI Auto</h1><p>Private multi-model assistant</p><pre id="out"></pre><textarea id="q" placeholder="Ask anything"></textarea><input id="img" type="file" accept="image/*"><button id="send">Send</button><script>let history=[];const session=localStorage.getItem('orahai-session')||crypto.randomUUID();localStorage.setItem('orahai-session',session);send.onclick=async()=>{send.disabled=true;try{let m={role:"user",content:q.value};if(img.files[0])m.images=[await new Promise((ok,no)=>{let r=new FileReader();r.onload=()=>ok(r.result.split(",")[1]);r.onerror=no;r.readAsDataURL(img.files[0])})];history.push(m);out.textContent+="\\nYou: "+q.value+"\\nOrahAI: ";q.value="";let r=await fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({model:"orahai-auto:latest",messages:history,session:session,stream:true})});let rd=r.body.getReader(),dec=new TextDecoder(),buf="",answer="";while(true){let v=await rd.read();if(v.done)break;buf+=dec.decode(v.value,{stream:true});let lines=buf.split("\\n");buf=lines.pop();for(let l of lines){if(!l)continue;let x=JSON.parse(l);let t=x.error||x.message?.content||"";answer+=t;out.textContent+=t}}history.push({role:"assistant",content:answer})}catch(e){out.textContent+=String(e)}finally{send.disabled=false}}</script>'''
class H(BaseHTTPRequestHandler):
 def sendj(self,d,status=200):
  b=json.dumps(d).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 timeout=30
 server_version='OrahAI'
 sys_version=''
 def do_HEAD(self):
  if not legacy_authorized(self):return self.sendj({'error':'internal token required'},401)
  self.send_response(200);self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
 def do_GET(self):
  if not legacy_authorized(self):return self.sendj({'error':'internal token required'},401)
  if self.path=='/':
   b=HTML.encode();self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(b)
  elif self.path=='/api/tags':
   d=api('/api/tags');d['models'].insert(0,{'name':'orahai-auto:latest','model':'orahai-auto:latest','size':0,'digest':'orahai-auto','modified_at':'2026-12-07T00:00:00Z','details':{'family':'orahai','format':'router'}});self.sendj(d)
  elif self.path in ['/api/version','/api/ps']:self.sendj(api(self.path))
  else:self.sendj({'error':'not found'},404)
 def do_POST(self):
  if not legacy_authorized(self):return self.sendj({'error':'internal token required'},401)
  try:
   n=int(self.headers.get('Content-Length','0'))
   if n>12000000: self.sendj({'error':'request too large'},413);return
   d=json.loads(self.rfile.read(n))
   if self.path=='/api/show':
    if d.get('model',d.get('name','')).startswith('orahai-auto'):self.sendj({'details':{'family':'orahai'},'capabilities':['completion','vision'],'model_info':{}});return
    self.sendj(api(self.path,d));return
   if self.path not in ['/api/chat','/api/generate','/api/embed','/api/embeddings']:self.sendj({'error':'not found'},404);return
   if not LOCK.acquire(False):self.sendj({'error':'OrahAI busy; retry'},503);return
   try:
    if self.path in ['/api/embed','/api/embeddings']:
     d['model']=choose([d.get('model',''),'qwen3-embedding:0.6b','nomic-embed-text:latest']);d['keep_alive']=0;self.sendj(api(self.path,d));return
    gen=self.path=='/api/generate';msg=d.get('messages') or [{'role':'user','content':d.get('prompt',''),'images':d.get('images',[])}]
    msg=msg[-8:];model=d.get('model','orahai-auto:latest');auto=model.startswith('orahai-auto');c=route(msg) if auto else [model];m=choose(c)
    session=d.get('session')
    original_user=next((x for x in reversed(msg) if x.get('role')=='user'),{})
    msg=[{'role':'system','content':'You are OrahAI, a helpful local assistant. Answer the latest user request directly and concisely. For a request to remember a fact, acknowledge it briefly; do not invent games or unrelated tasks.'}]+msg
    agents=[m]
    if session and isinstance(session,str) and len(session)<100:
     old=memory(session)
     if old:msg=[{'role':'system','content':'Prior conversation excerpts: '+json.dumps(old)[:1500]}]+msg
    if auto and d.get('collaborate',True) and len(c)>1 and (len(str(original_user.get('content','')))>500 or c[0] in ['qwen2.5-coder:3b','deepseek-r1:1.5b','granite3.2-vision:2b']):
     draft=infer(m,msg)['message']['content']
     try:
      reviewer=choose([x for x in c if x!=m]+['qwen3:1.7b'])
      msg=msg+[{'role':'assistant','content':draft},{'role':'user','content':'Review the previous specialist draft and provide the final answer to my original request.'}];m=reviewer;agents.append(m)
     except RuntimeError:
      msg=msg+[{'role':'assistant','content':draft},{'role':'user','content':'Provide the final answer.'}]
    if not d.get('stream',True):
     r=infer(m,msg);r['selected_model']=m;r['agents']=agents
     if session:memory(session,[original_user,r['message']])
     if gen:r['response']=r.pop('message')['content']
     self.sendj(r);return
    upstream=infer(m,msg,True)
    self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.end_headers();answer=''
    with upstream:
     for line in upstream:
      r=json.loads(line);r['selected_model']=m;r['agents']=agents;answer+=r.get('message',{}).get('content','')
      if len(answer)>200000:raise RuntimeError('Answer too large')
      if gen:r['response']=r.pop('message',{}).get('content','')
      self.wfile.write(json.dumps(r).encode()+b'\n');self.wfile.flush()
    if session:memory(session,[original_user,{'role':'assistant','content':answer}])
   finally:LOCK.release()
  except (BrokenPipeError,ConnectionResetError):pass
  except Exception as e:self.sendj({'error':str(e)},503)
if __name__=='__main__':legacy_main(int(os.environ.get('ORAH_PORT','11436')),H)

