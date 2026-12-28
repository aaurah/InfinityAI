import base64, tempfile, subprocess, sys, os, sqlite3, hashlib, secrets, hmac, time, json, re, http.server, urllib.request, urllib.error, http.client, fcntl, threading
from pathlib import Path
from http.cookies import SimpleCookie
ROOT=Path(__file__).resolve().parent
maintenance_guard=threading.Lock()
maintenance_job=None
HOST='ai.orahdex.site'
ORIGIN='https://'+HOST
DB=ROOT/'accounts.db'
LOCK=Path.home()/'orahai-auto/pwa-v4/inference.lock'
sys.path.insert(0,str(LOCK.parent))
import multi_thinking, load_manager, web_intel
try:
 import principal
except Exception:
 principal=None  # fail closed: engine treats unsigned calls as guest
VISION={'bakllava:latest','llava-phi3:latest','llava:7b','granite3.2-vision:2b','moondream:latest','gemma3:4b'}
EMBED={'qwen3-embedding:0.6b','nomic-embed-text:latest'}
def device_db():
 path=ROOT/'trusted-devices.sqlite'
 fd=os.open(path,os.O_CREAT|os.O_RDWR,0o600);os.close(fd);os.chmod(path,0o600)
 d=sqlite3.connect(path)
 d.execute('CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, bearer TEXT NOT NULL, expires INTEGER NOT NULL)')
 d.execute('DELETE FROM devices WHERE expires<=?',(int(time.time()),))
 d.commit()
 return d
def chat_principal(h):
 # Principal from the real session only; client-supplied principal headers
 # are honoured solely when HMAC-signed by our own background worker.
 if principal and h.headers.get('X-Orah-Principal-Sig'):return principal.verify(h.headers)
 if h.device_bearer():return 'owner'
 if h.session()[0]:return 'account'
 return 'guest'
def local_get(path,data=None,timeout=10):
 with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:11438'+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'}),timeout=timeout) as r:return json.load(r)
def jpeg_ok(raw):
 if not raw.startswith(b'\xff\xd8'):return False
 i=2
 while i+4<=len(raw):
  if raw[i]!=255:return False
  while i<len(raw) and raw[i]==255:i+=1
  if i>=len(raw):return False
  marker=raw[i];i+=1
  if marker in (0xd9,0xda):return False
  if i+2>len(raw):return False
  n=int.from_bytes(raw[i:i+2],'big')
  if n<2 or i+n>len(raw):return False
  if marker in (0xc0,0xc1,0xc2):
   if n<8:return False
   h=int.from_bytes(raw[i+3:i+5],'big');w=int.from_bytes(raw[i+5:i+7],'big')
   return 0<w<=1024 and 0<h<=1024
  i+=n
 return False
def registry():return {x['name']:x for x in local_get('/api/tags')['models']}
def active():return {x['name'] for x in local_get('/api/ps')['models']}
def available():return int(next(x.split()[1] for x in open('/proc/meminfo') if x.startswith('MemAvailable:')))*1024
def text_models():return [n for n in registry() if n!='orahai-auto:latest' and n not in VISION and n not in EMBED and 'embed' not in n.lower()]
def db():
 c=sqlite3.connect(DB,timeout=10);c.execute('PRAGMA foreign_keys=ON');return c
with db() as c:
 c.executescript('CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,salt BLOB NOT NULL,digest BLOB NOT NULL,created INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid INTEGER REFERENCES users(id),expires INTEGER); CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,uid INTEGER REFERENCES users(id),role TEXT,body TEXT,created INTEGER); CREATE TABLE IF NOT EXISTS limits(k TEXT PRIMARY KEY,n INTEGER,until INTEGER);')
with db() as c:c.execute('CREATE TABLE IF NOT EXISTS wallet_challenges(nonce TEXT PRIMARY KEY,address TEXT,message TEXT,expires INTEGER)')
def digest(p,s):return hashlib.scrypt(p.encode(),salt=s,n=32768,r=8,p=1,maxmem=67108864)
def tokenhash(t):return hashlib.sha256(t.encode()).hexdigest()
def limit(k,maxn,seconds):
 now=int(time.time())
 with db() as c:
  c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT n,until FROM limits WHERE k=?',(k,)).fetchone()
  if r and r[1]>now:
   if r[0]>=maxn:return False
   c.execute('UPDATE limits SET n=n+1 WHERE k=?',(k,))
  else:c.execute('INSERT OR REPLACE INTO limits VALUES(?,?,?)',(k,1,now+seconds))
 return True
AUTH=threading.BoundedSemaphore(2)
class H(http.server.BaseHTTPRequestHandler):
 protocol_version='HTTP/1.0'
 def log_message(self,*a):pass
 def response(self,status,body,typ='application/json',cookie=None):
  if isinstance(body,dict):body=json.dumps(body).encode()
  self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','private, no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self' https:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
  if cookie:self.send_header('Set-Cookie',cookie)
  self.end_headers();self.wfile.write(body)
 def err(self,n,msg):self.response(n,{'error':msg})
 def session(self):
  try:
   c=SimpleCookie(self.headers.get('Cookie',''));t=c['__Host-orah_session'].value
   if not re.fullmatch('[A-Za-z0-9_-]{43}',t):return None,None
   with db() as d:r=d.execute('SELECT uid FROM sessions WHERE token=? AND expires>?',(tokenhash(t),int(time.time()))).fetchone()
   return (r[0],t) if r else (None,None)
  except (KeyError,ValueError):return None,None
 def owner(self):
  # Forward only owner-authenticated traffic; original gateway validates credentials.
  return self.headers.get('Authorization','').lower().startswith('basic ')
 def proxy(self):
  p=self.path
  if p=='/owner':p='/'
  conn=http.client.HTTPConnection('127.0.0.1',11438,timeout=180)
  try:
   headers={k:v for k,v in self.headers.items() if k.lower() not in ('host','connection','cookie','transfer-encoding','accept-encoding')}
   headers['Host']=HOST
   n=int(self.headers.get('Content-Length','0'))
   if n<0 or n>12000000:return self.err(413,'Too large')
   conn.request(self.command,p,body=self.rfile.read(n) if n else None,headers=headers)
   r=conn.getresponse();self.send_response(r.status)
   for k,v in r.getheaders():
    if k.lower() not in ('connection','transfer-encoding','server','date','set-cookie'):self.send_header(k,v)
   self.end_headers()
   while True:
    x=r.read1(16384)
    if not x:break
    self.wfile.write(x);self.wfile.flush()
  finally:conn.close()
 def do_GET(self):
  if self.path=='/account/mcp-health':
   try:
    payload=json.dumps({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'OrahAI health','version':'1'}}}).encode()
    req=urllib.request.Request('https://mcp.orahdex.site/mcp',data=payload,headers={'Content-Type':'application/json','Accept':'application/json, text/event-stream','User-Agent':'curl/8.0 OrahAI-health'})
    with urllib.request.urlopen(req,timeout=5) as r:
     d=json.loads(r.read(16384));info=d.get('result',{}).get('serverInfo',{})
     return self.response(200,{'ok':r.status==200 and bool(info),'http':r.status,'server':info.get('name','')})
   except urllib.error.HTTPError as e:return self.response(200,{'ok':False,'http':e.code})
   except Exception:return self.response(200,{'ok':False,'http':0})
  p=self.path.split('?')[0]
  if p in ('/settings.css','/settings.js'):
   return self.response(200,(ROOT/p[1:]).read_bytes(),'text/css' if p.endswith('.css') else 'text/javascript')
  if p in ('/developer','/developer.js','/developer.css'):
   name,typ={'/developer':('developer.html','text/html; charset=utf-8'),'/developer.js':('developer.js','text/javascript'),'/developer.css':('developer.css','text/css')}[p]
   return self.response(200,(ROOT/name).read_bytes(),typ)
  if p in ('/account/api-keys','/v1/models'):
   import customer_api
   return customer_api.handle(self,p,globals())
  if p=='/owner':return self.err(404,'Not found')
  if p in ('/admin','/admin.js'):
   name,typ=('admin.html','text/html; charset=utf-8') if p=='/admin' else ('admin.js','text/javascript')
   return self.response(200,(ROOT/name).read_bytes(),typ)
  if p in ('/growth','/growth.js','/account/growth'):
   with device_db() as d:
    authorized=d.execute('SELECT 1 FROM devices WHERE id=? AND expires>?',(self.device_id(),int(time.time()))).fetchone()
   if not authorized:return self.err(401,'Administrator login required')
  if p=='/account/me':
   uid,t=self.session()
   with db() as d:r=d.execute('SELECT email FROM users WHERE id=?',(uid,)).fetchone()
   return self.response(200,{'signedIn':bool(r),'account':r[0] if r else None})
  if p=='/connect.js':return self.response(200,(ROOT/'connect.js').read_bytes(),'text/javascript')
  if p=='/auth.js':return self.response(200,(ROOT/'auth.js').read_bytes(),'text/javascript')
  if p=='/growth':
   return self.response(200,(ROOT/'growth.html').read_bytes(),'text/html; charset=utf-8')
  if p=='/growth.js':
   return self.response(200,(ROOT/'growth.js').read_bytes(),'text/javascript')
  if p=='/account/growth':
   try:
    with urllib.request.urlopen('http://127.0.0.1:11442/status',timeout=3) as r:g=json.load(r)
    learning_status=None
    try:
     import sys
     path=str(Path.home()/'orahai-growth')
     if path not in sys.path:sys.path.insert(0,path)
     import learning
     learning_status=learning.stats()
    except Exception:pass
    return self.response(200,{'archived':len(list((Path.home()/'orahai-growth'/'archived-proposals').glob('*/manifest.json'))),'learning':learning_status,'policy':g.get('policy'),'version':g['version'],'phase':g['phase'].split(':')[0],'updated':g['updated'],'cycles':g['cycles'],'proposals':g['proposals'],'releases':g['releases'],'storage_free_mib':g['storage_free_mib'],'storage_total_mib':g['storage_total_mib'],'storage_reserve_mib':g['storage_reserve_mib'],'recent':[{'id':x['id'],'state':x['state'],'models':x['models'],'tests':x['tests']} for x in g['recent']]})
   except Exception:return self.err(503,'Growth dashboard temporarily unavailable')

  assets={'/manifest.webmanifest':('manifest.webmanifest','application/manifest+json'),'/sw.js':('sw.js','text/javascript'),'/icon-192.png':('icon-192.png','image/png'),'/icon-512.png':('icon-512.png','image/png')}
  if p in assets:
   name,mime=assets[p];return self.response(200,(ROOT/name).read_bytes(),mime)
  if p in ('/','/account.js','/account.css'):
   name,typ={'/':('index.html','text/html; charset=utf-8'),'/account.js':('account.js','text/javascript'),'/account.css':('account.css','text/css')}[p]
   return self.response(200,(ROOT/name).read_bytes(),typ)
  if p=='/account/models':
   try:
    st=local_get('/api/provider-status'); names=st['iphone_models']+(['android:qwen2.5:0.5b'] if st['android_ready'] else [])
    return self.response(200,{'models':['auto']+names,'installed':names,'providers':st,'local':True})
   except Exception:return self.err(503,'Models unavailable')
  return self.err(403,'Owner access required')
 def device_id(self):
  try:
   t=SimpleCookie(self.headers.get('Cookie',''))['__Host-orah_device'].value
   return hashlib.sha256(t.encode()).hexdigest() if re.fullmatch('[A-Za-z0-9_-]{43}',t) else ''
  except Exception:return ''
 def device_bearer(self):
  if self.headers.get('Origin')!=ORIGIN:return ''
  with device_db() as d:
   r=d.execute('SELECT bearer FROM devices WHERE id=? AND expires>?',(self.device_id(),int(time.time()))).fetchone()
  return r[0] if r else ''
 def do_POST(self):
  if self.path=='/v1/chat/completions':
   import customer_api
   return customer_api.handle(self,self.path,globals(),True)
  if self.headers.get('Origin') not in (ORIGIN,'http://100.73.109.18:11452','http://127.0.0.1:11452'):return self.err(403,'Origin rejected')
  p=self.path
  if p=='/account/api-keys':
   import customer_api
   return customer_api.handle(self,p,globals(),True)
  if p in ('/account/background-start','/account/background-poll','/account/background-stop'):
   import background_chat
   return background_chat.handle(self,p)
  if p in ('/account/handoff-start','/account/handoff-challenge','/account/handoff-approve','/account/handoff-claim'):
   import handoff
   return handoff.handle(self,p,globals())
  if p in ('/account/signup','/account/login','/account/logout','/account/wallet-challenge','/account/wallet-login'):
   import auth_routes
   return auth_routes.handle(self,p,globals())
  if p=='/account/admin':
   if self.headers.get('Origin')!=ORIGIN:return self.err(403,'Origin rejected')
   token=self.device_bearer()
   if not token:return self.err(401,'Trusted device required')
   if not limit('admin:'+self.device_id(),30,60):return self.err(429,'Too many requests')
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=512:return self.err(400,'Invalid request')
    action=json.loads(self.rfile.read(n)).get('action')
    if action not in ('status','pause','resume'):return self.err(400,'Invalid action')
    conn=http.client.HTTPConnection('127.0.0.1',3000,timeout=5)
    try:
     conn.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'OrahAI admin','version':'1'}}}),{'Authorization':token,'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
     r=conn.getresponse()
     if r.status!=200 or b'"result"' not in r.read(16000):return self.err(401,'Trusted device rejected')
    finally:conn.close()
    flag=Path.home()/'orahai-growth'/'paused'
    if action=='pause':flag.touch()
    elif action=='resume':flag.unlink(missing_ok=True)
    with urllib.request.urlopen('http://127.0.0.1:11442/status',timeout=3) as r:g=json.load(r)
    import shutil
    return self.response(200,{'growth':g,'paused':flag.exists(),'ram':available()//1048576,'disk':shutil.disk_usage(ROOT).free//1048576,'models':list(registry())})
   except Exception:return self.err(503,'Admin service unavailable')
  if p in ('/account/device-login','/account/device-status','/account/device-logout'):
   if self.headers.get('Origin')!=ORIGIN:return self.err(403,'Origin rejected')
   if not limit('device:'+self.headers.get('CF-Connecting-IP','local')[:64],30,60):return self.err(429,'Too many requests')
   if p=='/account/device-logout':
    with device_db() as d:d.execute('DELETE FROM devices WHERE id=?',(self.device_id(),))
    return self.response(200,{'connected':False},cookie='__Host-orah_device=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0')
   if p=='/account/device-status':return self.response(200,{'connected':bool(self.device_bearer())})
   token=self.headers.get('Authorization','')
   if not token.startswith('Bearer ') or not 20<=len(token)<=512:return self.err(401,'Bearer required')
   conn=http.client.HTTPConnection('127.0.0.1',3000,timeout=10)
   try:
    conn.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'OrahAI device','version':'1'}}}),{'Authorization':token,'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
    r=conn.getresponse()
    if r.status!=200 or b'"result"' not in r.read(16000):return self.err(401,'Termux token rejected')
   except Exception:return self.err(502,'Termux unavailable')
   finally:conn.close()
   t=secrets.token_urlsafe(32)
   with device_db() as d:
    d.execute('DELETE FROM devices WHERE id=?',(self.device_id(),))
    d.execute('INSERT INTO devices VALUES (?,?,?)',(hashlib.sha256(t.encode()).hexdigest(),token,int(time.time())+2592000))
   return self.response(200,{'connected':True},cookie='__Host-orah_device='+t+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=2592000')
  if p=='/account/termux-install':
   token=self.headers.get('Authorization','')
   if token=='Bearer trusted-device' or not token:token=self.device_bearer()
   if not token.startswith('Bearer ') or not 20<=len(token)<=512:return self.err(401,'Bearer token required')
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=2000:return self.err(413,'Invalid request length')
    d=json.loads(self.rfile.read(n))
    package=d.get('package')
    if package not in ('system-upgrade','development-tools','jq','tree','ripgrep','nano','file','nodejs-lts','git','python','curl','openssh','wget','termux-services','zip','unzip','nginx'):return self.err(400,'Allowed packages: jq, tree, ripgrep, nano, file')
    if not limit('install:'+self.headers.get('CF-Connecting-IP','local')[:64],30,60):return self.err(429,'Too many requests')
    conn=http.client.HTTPConnection('127.0.0.1',3000,timeout=10)
    try:
     conn.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'OrahAI install','version':'1'}}}),{'Authorization':token,'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
     r=conn.getresponse();raw=r.read(16000)
     if r.status!=200 or b'"result"' not in raw:return self.err(401,'Termux token rejected')
    finally:conn.close()
    if package=='system-upgrade':
     global maintenance_job
     with maintenance_guard:
      if d.get('task_id'):
       if not maintenance_job or d['task_id']!=maintenance_job['task_id']:return self.err(404,'Maintenance task not found')
       return self.response(200,dict(maintenance_job))
      if maintenance_job and maintenance_job['running']:return self.err(409,'Maintenance already running')
      with open(ROOT/'package-install.lock','a') as lock:
       try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
       except BlockingIOError:return self.err(429,'Another maintenance operation is running')
       sim=subprocess.run(['apt-get','-s','upgrade'],capture_output=True,text=True,timeout=30)
       plan=sim.stdout
       if sim.returncode or re.search(r'^Remv ',plan,re.M):return self.err(409,'Unsafe or failed upgrade simulation')
       names=re.findall(r'^Inst (\S+)',plan,re.M)
       if re.search(r'^Inst \S+ \(',plan,re.M):return self.err(409,'New packages require separate maintenance review')
       digest=hashlib.sha256(plan.encode()).hexdigest()
       if d.get('approve') is not True:return self.response(200,{'plan':plan,'digest':digest,'requires_confirmation':True})
       if d.get('digest')!=digest:return self.err(409,'Upgrade plan changed; preview again')
       if not names:return self.response(200,{'status':'Already up to date','output':plan})
       maintenance_job={'task_id':secrets.token_hex(16),'running':True,'status':'Running','output':''}
       fd=os.dup(lock.fileno())
       def worker():
        try:
         with os.fdopen(fd,'a') as held:
          env={**os.environ,'DEBIAN_FRONTEND':'noninteractive'}
          download=subprocess.run(['apt-get','-y','--no-remove','--download-only','upgrade'],stdin=subprocess.DEVNULL,capture_output=True,text=True,env=env)
          if download.returncode:
           run=download
           run.stderr+='\nDownload failed. Refresh package indexes in Termux and request a new approval plan. No installation attempted.'
          else:
           check=subprocess.run(['apt-get','-s','upgrade'],capture_output=True,text=True)
           if check.returncode or hashlib.sha256(check.stdout.encode()).hexdigest()!=digest:
            run=check
            run.returncode=1
            run.stderr+='\nPlan changed. Request a new approval.'
           else:
            run=subprocess.run(['apt-get','-y','--no-remove','--no-download','upgrade'],stdin=subprocess.DEVNULL,capture_output=True,text=True,env=env)
          result={'status':'Upgrade completed' if run.returncode==0 else 'Upgrade failed','output':(run.stdout+run.stderr)[-6000:],'running':False}
        except Exception:
         result={'status':'Upgrade execution error; inspect package state','running':False}
        with maintenance_guard:maintenance_job.update(result)
       threading.Thread(target=worker,daemon=True).start()
       return self.response(202,dict(maintenance_job))
    if package=='development-tools':
     packages=['nodejs-lts','git','python','curl','openssh','nano','wget','termux-services','jq','zip','unzip']
     rows=[]
     for name in packages:
      q=subprocess.run(['dpkg-query','-W','-f=${Status}\t${Version}',name],capture_output=True,text=True,timeout=5)
      ready=q.stdout.startswith('install ok installed\t')
      rows.append({'package':name,'version':q.stdout.split('\t',1)[1] if ready else '—','status':'Ready' if ready else 'Missing'})
     return self.response(200,{'packages':rows,'requires_confirmation':True})
    command=['apt-get','install','--no-upgrade','--no-remove','-y',package]
    if d.get('approve') is not True:return self.response(200,{'command':' '.join(command),'requires_confirmation':True})
    with open(ROOT/'package-install.lock','a') as lock:
     try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
     except BlockingIOError:return self.err(429,'Another install is running')
     check=subprocess.run(['dpkg-query','-W','-f=${Status}',package],capture_output=True,text=True,timeout=10)
     if 'install ok installed' in check.stdout:return self.response(200,{'status':'already installed','package':package})
     sim=subprocess.run(['apt-get','-s','install','--no-upgrade','--no-remove',package],capture_output=True,text=True,timeout=20)
     if sim.returncode or re.search(r'^Remv |^Inst \S+ \[',sim.stdout,re.M):return self.err(409,'Installation would modify existing packages or cannot be resolved')
     run=subprocess.run(command,capture_output=True,text=True,timeout=90,env={**os.environ,'DEBIAN_FRONTEND':'noninteractive'})
     return self.response(200 if run.returncode==0 else 502,{'status':'installed' if run.returncode==0 else 'failed','package':package,'output':(run.stdout+run.stderr)[-4000:]})
   except Exception:return self.err(503,'Installation unavailable or timed out')
  if p=='/account/termux-mcp':
   # Fixed loopback destination; no arbitrary proxy, no stored owner credentials.
   token=self.headers.get('Authorization','')
   if token=='Bearer trusted-device' or not token:token=self.device_bearer()
   if not token.startswith('Bearer ') or not 20<=len(token)<=512:return self.err(401,'Bearer token required')
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=16000:return self.err(413,'Invalid request length')
    d=json.loads(self.rfile.read(n))
    if d.get('method')=='tools/call':
     params=d.get('params',{})
     if not isinstance(params,dict) or params.get('name') not in ('ping','server_status','get_battery_status','get_storage_info') or params.get('arguments',{})!={}:return self.err(403,'Only approved read-only audit tools allowed')
    elif d.get('method') not in ('initialize','notifications/initialized','tools/list','ping'):return self.err(403,'Method not allowed')

    if not limit('mcp-discovery:'+self.headers.get('CF-Connecting-IP','local')[:64],30,60):return self.err(429,'Too many connection attempts')
    headers={'Authorization':token,'Content-Type':'application/json','Accept':'application/json, text/event-stream'}
    for k in ('Mcp-Session-Id','MCP-Protocol-Version'):
     if self.headers.get(k):headers[k]=self.headers[k][:200]
    conn=http.client.HTTPConnection('127.0.0.1',3000,timeout=10)
    try:
     conn.request('POST','/mcp',body=json.dumps(d).encode(),headers=headers)
     upstream=conn.getresponse();body=upstream.read(262145)
     if len(body)>262144:return self.err(502,'Discovery response too large')
     self.send_response(upstream.status);self.send_header('Content-Type',upstream.getheader('Content-Type','application/json'));self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store')
     if upstream.getheader('Mcp-Session-Id'):self.send_header('Mcp-Session-Id',upstream.getheader('Mcp-Session-Id'))
     self.end_headers();self.wfile.write(body);return
    finally:conn.close()
   except Exception:return self.err(502,'Termux discovery unavailable')
  if p=='/mcp':
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=16000:return self.err(413,'Invalid request length')
    d=json.loads(self.rfile.read(n));method=d.get('method');ident=d.get('id')
    if method=='notifications/initialized':return self.response(202,b'')
    if method=='initialize':result={'protocolVersion':'2025-03-26','capabilities':{'tools':{}},'serverInfo':{'name':'OrahAI Public','version':'1.0'}}
    elif method=='tools/list':result={'tools':[{'name':'list_models','description':'List public text model names','inputSchema':{'type':'object','properties':{}}}]}
    elif method=='tools/call' and d.get('params',{}).get('name')=='list_models':result={'content':[{'type':'text','text':json.dumps(text_models())}]}
    elif method=='ping':result={}
    else:return self.response(200,{'jsonrpc':'2.0','id':ident,'error':{'code':-32601,'message':'Method not allowed'}})
    return self.response(200,{'jsonrpc':'2.0','id':ident,'result':result})
   except Exception:return self.err(400,'Invalid MCP request')
  if p not in ('/account/chat','/account/chat-stream'):return self.err(403,'Owner access required')
  try:
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=4500000:return self.err(413,'Invalid request length')
   if self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.err(415,'JSON required')
   d=json.loads(self.rfile.read(n))
   if not isinstance(d,dict):return self.err(400,'Invalid request')
  except (ValueError,TypeError):return self.err(400,'Invalid JSON')
  images=d.get('images',[])
  if not isinstance(images,list) or len(images)>4 or any(not isinstance(x,str) or len(x)>1000000 for x in images):return self.err(400,'Maximum four compressed images')
  try:
   raw_images=[base64.b64decode(x,validate=True) for x in images]
   if any(not jpeg_ok(x) for x in raw_images):return self.err(400,'JPEG images required')
  except Exception:return self.err(400,'Invalid image data')
  prompt=d.get('message','')
  if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=12000:return self.err(400,'Enter 1–12000 characters')
  if not limit('burst:'+self.headers.get('CF-Connecting-IP','local')[:64],12,60):return self.err(429,'Too many rapid requests; wait briefly and retry')
  if not images and re.fullmatch(r'(?i)(?:(?:beautiful|great|nice|excellent|good job|please)[,!. ]+)*(?:(?:keep )?(?:develop|improve|upgrade)(?:ing)? yourself|continue (?:your )?self[- ]development|keep learning)[.! ]*',prompt.strip()):
   try:
    with urllib.request.urlopen('http://127.0.0.1:11442/status',timeout=3) as r:g=json.load(r)
    result='Thank you. I can improve through verified chat and coding lessons, evaluations and staged development. Growth engine reports: '+str(g.get('phase','unknown')).split(':')[0]+'. Monitoring cycles: '+str(g.get('cycles','unknown'))+'. Released improvements: '+str(g.get('releases','unknown'))+'. I have not started a new development job from this message. Administrators can manage development in the admin panel. Model weights are unchanged by this request.'
   except Exception:result='Thank you. I can help plan and test improvements, but the growth service is currently unavailable. No development job was started.'
   if p.endswith('chat-stream'):
    self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.end_headers()
    for obj in ({'model':'OrahAI','delta':result},{'done':True}):self.wfile.write((json.dumps(obj)+'\n').encode())
    return
   return self.response(200,{'answer':result,'model':'OrahAI'})
  if not images and re.fullmatch(r'(?i)(?:please )?(?:test yourself|self[- ](?:test|diagnostic|audit)|audit yourself|check yourself|diagnose yourself|(?:test|audit|diagnose) orahai)[.!? ]*',prompt.strip()):
   from concurrent.futures import ThreadPoolExecutor
   def probe(item):
    name,url=item
    try:
     with urllib.request.urlopen(url,timeout=3) as r:
      data=json.load(r)
      if name=='Growth engine':
       return name, 'Reachable; '+str(data.get('proposals','?'))+' proposals, '+str(data.get('releases','?'))+' releases; '+str(data.get('phase','unknown')).split(':')[0]
      if name=='Local model registry':return name,'Reachable; '+str(len(data.get('models',[])))+' models'
      return name,'Reachable; HTTP '+str(r.status)
    except Exception:return name,'FAIL — endpoint unavailable or invalid response'
   with ThreadPoolExecutor(max_workers=3) as pool:
    checks=list(pool.map(probe,[('Local model registry','http://127.0.0.1:11434/api/tags'),('Growth engine','http://127.0.0.1:11442/status'),('OrahDEX API','http://127.0.0.1:8080/api/health')]))
   result='Actual self-diagnostic results (read-only):\n'+ '\n'.join(name+': '+value for name,value in checks)+'\nChat request routing: PASS.\nNext: review failed checks and growth backlog at https://ai.orahdex.site/admin. No repairs executed; owner-approved repair tools are not yet implemented. This test does not verify model inference or every feature.'
   if p.endswith('chat-stream'):
    self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.end_headers()
    for obj in ({'model':'OrahAI Self Diagnostics','delta':result},{'done':True}):self.wfile.write((json.dumps(obj)+'\n').encode())
    return
   return self.response(200,{'answer':result,'model':'OrahAI Self Diagnostics'})
  try:
   with open(LOCK,'a') as f:
    try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return self.err(429,'AI busy; try later')
    old=d.get('history',[])
    if not isinstance(old,list) or len(old)>8 or any(not isinstance(x,dict) or x.get('role') not in ('user','assistant') or not isinstance(x.get('content'),str) or len(x['content'])>12000 for x in old):return self.err(400,'Invalid conversation')
    # Deterministic action routing: never simulate shell execution in public chat.
    action_pattern=r'(?i)\b(?:update|upgrade)\b.*\b(?:termux|packages|system)\b|\btermux\b.*\b(?:update|upgrade)\b'
    followup=bool(re.fullmatch(r'(?i)(?:please )?(?:do (?:it |that )?for me|do it|yes|go ahead|you have access to termux|do for me you have access to termux)[.! ]*',prompt.strip()))
    previous=next((x['content'] for x in reversed(old) if x['role']=='user' and re.search(action_pattern,x['content'])), '') if followup else ''
    if not images and (re.search(action_pattern,prompt) or previous):
     result='I understand: you want Termux updated, not an unrelated package installed. No update has been executed. This public chat cannot authorize system changes. An authenticated owner must review available upgrades and approve the maintenance operation. Existing OrahDEX, PostgreSQL and SSH services must be protected.'
     if p.endswith('chat-stream'):
      self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.end_headers()
      for obj in ({'model':'Orah Action Router','delta':result},{'done':True}):self.wfile.write((json.dumps(obj)+'\n').encode())
      return
     return self.response(200,{'answer':result,'model':'Orah Action Router'})
    # Resolve short geographic clarifications against the preceding user question.
    if re.fullmatch(r'(?i)(?:in\s+)?(?:india|pakistan)[.! ]*',prompt.strip()):
     previous=next((x['content'] for x in reversed(old) if x['role']=='user' and re.search(r'(?i)\bgujrat\b',x['content'])),None)
     if previous:
      country='India' if 'india' in prompt.lower() else 'Pakistan'
      prompt=re.sub(r'(?i)\bgujrat\b','Gujarat state' if country=='India' else 'Gujrat city',previous)+' in '+country
    factual=bool(re.search(r'(?i)\b(how many|how much|population|statistics|headcount|number of|latest|current|today|who is the|price of|exchange rate|weather|when did)\b',prompt))
    if factual and re.search(r'(?i)\b(write|generate|fiction|story|code|my|private|password|token|secret|calculate)\b',prompt):factual=False
    if not images and (factual or re.search(r'\b(search on (?:the )?web|search (?:the )?web|browse (?:the )?web|look up|search online)\b',prompt,re.I)):
     query=re.sub(r'(?i)^(?:please )?(?:search on (?:the )?web|search (?:the )?web|browse (?:the )?web|look up|search online)[: ]*','',prompt).strip()
     if not query:query=next((x['content'] for x in reversed(old) if x['role']=='user'), '')
     if re.search(r'(?i)\bgujrat\b',query) and not re.search(r'(?i)\b(india|pakistan)\b',query):result='Do you mean Gujarat state in India or Gujrat city in Pakistan?'
     elif not query:result='What would you like me to search for?'
     else:
      try:
       from concurrent.futures import ThreadPoolExecutor
       parts=re.split(r'(?i)\s+and\s+(?=how|what|who|when|where)',query,maxsplit=2)
       subject=parts[0]
       queries=[subject]
       for part in parts[1:]:
        queries.append(part+' '+re.sub(r'(?i)^how many\s+','',subject))
       if factual:queries.append(subject+' official statistics annual report')
       def lookup(q):
        try:return web_intel.research(q[:300])['results']
        except Exception:return []
       with ThreadPoolExecutor(max_workers=2) as pool:groups=list(pool.map(lookup,queries[:4]))
       results=[];seen=set()
       for q,group in zip(queries,groups):
        terms=set(re.findall(r'[a-z0-9]{2,}',q.lower()))-{'how','many','much','the','in','of','are','is','what','number','current','latest','today','and','they','have','official','statistics','annual','report'}
        def score(x):
         hay=(x['title']+' '+x['content']).lower()
         return sum(t in hay for t in terms)+ (2 if re.search(r'\.gov(?:\.[a-z]{2})?/',x['url']) else 0)
        for x in sorted(group,key=score,reverse=True)[:3]:
         if re.search(r'(?i)Gujarat state.*India',query) and not re.search(r'(?i)\bGujarat\b',x['title']):continue
         if x['url'] not in seen and score(x)>=max(2,len(terms)//2):
          seen.add(x['url']);results.append(x)
       data={'results':results}
       evidence=[]
       for x in data['results'][:5]:
        content=x['content']
        matches=list(re.finditer(r'(?i)\b(?:population|sworn|officers|employees|total|estimated|census|helicopters)\b',content))
        for m in matches:
         start=max(0,m.start()-65);end=min(len(content),m.end()+100)
         snippet=content[start:end]
         if re.search(r'\d',snippet):
          evidence.append((x,snippet));break
       result='Public source evidence: I could not establish a reliable direct answer from the retrieved material.'
       if evidence:
        # Extract only explicit population totals with a reporting year; never infer chart categories.
        facts=[]
        for x,_ in evidence:
         for m in re.finditer(r'(?i)population\s*\(\s*(\d{4})(?:\s+census)?\s*\)\s*(?:\[\s*\d+\s*\]\s*)?[•· ]*(?:total\s*)?([0-9][0-9,]+)',x['content']):
          value=m.group(2).replace(',','')
          if value.isdigit() and int(value)>0:facts.append((x['title'],m.group(1),int(value)))
        facts=list(dict.fromkeys(facts))
        if facts and re.search(r'(?i)population',query):
         result='Public source evidence: Retrieved population figures (source-reported, not independently verified).\n'
         for title,year,value in facts[:5]:result+=f'\n**{title} ({year}): {value:,}**\n'
         result+='\nDifferent geographic boundaries must not be combined.'
        else:result+=' No comparable verified figures were found for a chart.'
       if data['results']:result+='\n\nSources:\n'+'\n'.join(x['url'] for x in data['results'][:5])

      except Exception:result='Web search is temporarily unavailable. Please retry.'
     if p.endswith('chat-stream'):
      self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.end_headers()
      for obj in ({'model':'Orah Web','delta':result},{'done':True}):self.wfile.write((json.dumps(obj)+'\n').encode())
      return
     return self.response(200,{'answer':result,'model':'Orah Web'})
    if images:return self.err(400,'iPhone vision is not configured')
    if d.get('agent'):return self.err(400,'Agent mode is not configured for iPhone')
    selected=d.get('model','auto')
    model=selected
    # Gateway owns the shared inference lock; release this routing lock before calling it.
    fcntl.flock(f,fcntl.LOCK_UN)
    streaming=p.endswith('chat-stream')
    req={'model':model,'messages':[{'role':x['role'],'content':x['content']} for x in old[-8:]]+[{'role':'user','content':prompt}],'stream':streaming,'max_tokens':1024}
    with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:11438/api/chat',data=json.dumps(req).encode(),headers={'Content-Type':'application/json',**(principal.sign_headers(chat_principal(self)) if principal else {})}),timeout=120) as res:
     if not streaming:
      z=json.load(res);return self.response(200,{'answer':z['message']['content'],'model':z.get('model',model)})
     self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.send_header('Cache-Control','no-store, no-transform');self.end_headers()
     def emit(obj):
      self.wfile.write((json.dumps(obj)+'\n').encode());self.wfile.flush()
     reported=None
     try:
      for line in res:
       z=json.loads(line)
       if z.get('error'):emit({'error':z['error']});return
       actual=z.get('model')
       if actual and actual!=reported:
        reported=actual;emit({'model':actual,'phase':'Android fallback generating' if actual.startswith('android:') else 'iPhone generating'})
       part=z.get('message',{}).get('content','')
       if part:emit({'delta':part})
       if z.get('done'):emit({'done':True});return
      emit({'error':'Incomplete iPhone response'})
     except (BrokenPipeError,ConnectionResetError):return
     except Exception:emit({'error':'Inference stream interrupted'})
     return
  except urllib.error.HTTPError as e:
   try:
    detail=json.loads(e.read(4096)).get('error','AI unavailable')
    return self.err(e.code if e.code in (400,429,503) else 503,detail)
   except Exception:return self.err(503,'AI unavailable; retry later')
  except Exception:return self.err(503,'AI unavailable; retry later')
http.server.ThreadingHTTPServer(('127.0.0.1',11441),H).serve_forever()
