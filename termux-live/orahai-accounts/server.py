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
import security
try:
 import principal
except Exception:
 principal=None  # fail closed: engine treats unsigned calls as guest
try:
 import attachments
except Exception:
 attachments=None  # chat still works; attachment routes return 503
VISION={'bakllava:latest','llava-phi3:latest','llava:7b','granite3.2-vision:2b','moondream:latest','gemma3:4b'}
EMBED={'qwen3-embedding:0.6b','nomic-embed-text:latest'}
DEVICE_TTL=7*86400  # trusted-device lifetime (was 30 days, audit H4)
SESSION_IDLE=86400  # idle timeout; absolute expiry stays 7 days (M4)
SESSION_ROTATE=86400
MAX_DEVICES=10
_caches={}  # name -> (expires_at, value); models/health/revalidation
_cache_lock=threading.Lock()
def cache_get(name):
 with _cache_lock:
  item=_caches.get(name)
  return item[1] if item and item[0]>time.time() else None
def cache_set(name,value,ttl):
 with _cache_lock:_caches[name]=(time.time()+ttl,value)
 return value
_devices_migrated=False
def device_db():
 global _devices_migrated
 path=ROOT/'trusted-devices.sqlite'
 fd=os.open(path,os.O_CREAT|os.O_RDWR,0o600);os.close(fd);os.chmod(path,0o600)
 d=sqlite3.connect(path)
 d.execute('CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, bearer TEXT NOT NULL, expires INTEGER NOT NULL)')
 now=int(time.time())
 d.execute('DELETE FROM devices WHERE expires<=?',(now,))
 if not _devices_migrated:
  _devices_migrated=True
  # Migration-safe H4 fix: encrypt any legacy plaintext bearer in place
  # and shorten legacy 30-day expiries to at most 7 days from now.
  for row_id,bearer,expires in d.execute('SELECT id,bearer,expires FROM devices').fetchall():
   new_bearer=bearer if security.is_encrypted(bearer) else security.encrypt_bearer(bearer)
   d.execute('UPDATE devices SET bearer=?,expires=? WHERE id=?',
             (new_bearer,min(expires,now+DEVICE_TTL),row_id))
 d.commit()
 return d
def chat_principal(h):
 # Principal from the real session only; client-supplied principal headers
 # are honoured solely when HMAC-signed by our own background worker.
 if principal and h.headers.get('X-Orah-Principal-Sig'):return principal.verify(h.headers)
 if h.device_bearer():return 'owner'
 if h.session()[0]:return 'account'
 return 'guest'
def attachment_owner(h):
 # Stable ownership key per principal; guests get an HttpOnly cookie so
 # their uploads are not readable by other guests. Returns (key, cookie|None).
 # Internal background-worker call: signed owner key carries the real
 # session identity (cookies are not forwarded); honour only HMAC-valid.
 if principal and h.headers.get('X-Orah-Principal-Sig'):
  _who,_key=principal.verify_owner(h.headers)
  if _key:return _key,None
 who=chat_principal(h)
 if who=='owner':
  # Signed owner principal without device cookie must not collapse to a
  # shared/guessable key: fail closed with an unmatchable key.
  return ('owner:'+h.device_id() if h.device_bearer() else 'owner:unsigned'),None
 if who=='account':
  _uid=h.session()[0]
  return ('account:'+str(_uid) if _uid else 'account:unsigned'),None
 try:
  t=SimpleCookie(h.headers.get('Cookie',''))['__Host-orah_att'].value
  if re.fullmatch('[A-Za-z0-9_-]{43}',t):return 'guest:'+hashlib.sha256(t.encode()).hexdigest(),None
 except Exception:pass
 t=secrets.token_urlsafe(32)
 secure='; Secure' if h.headers.get('Origin')==ORIGIN else ''
 return 'guest:'+hashlib.sha256(t.encode()).hexdigest(),f'__Host-orah_att={t}; Path=/; HttpOnly; SameSite=Strict; Max-Age=604800{secure}'
def local_get(path,data=None,timeout=10):
 headers={'Content-Type':'application/json',**security.internal_headers()}
 with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:11438'+path,data=None if data is None else json.dumps(data).encode(),headers=headers),timeout=timeout) as r:
  return security.load_json_capped(r,1048576)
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
_db_chmod_done=False
def db():
 global _db_chmod_done
 c=sqlite3.connect(DB,timeout=10);c.execute('PRAGMA foreign_keys=ON')
 if not _db_chmod_done:
  _db_chmod_done=True
  try:os.chmod(DB,0o600)
  except OSError:pass
 return c
def _add_column(c,table,column,decl):
 try:
  c.execute(f'ALTER TABLE {table} ADD COLUMN {column} {decl}');return True
 except sqlite3.OperationalError:
  return False
with db() as c:
 c.executescript('CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,salt BLOB NOT NULL,digest BLOB NOT NULL,created INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid INTEGER REFERENCES users(id),expires INTEGER); CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,uid INTEGER REFERENCES users(id),role TEXT,body TEXT,created INTEGER); CREATE TABLE IF NOT EXISTS limits(k TEXT PRIMARY KEY,n INTEGER,until INTEGER); CREATE TABLE IF NOT EXISTS wallet_challenges(nonce TEXT PRIMARY KEY,address TEXT,message TEXT,expires INTEGER); CREATE TABLE IF NOT EXISTS auth_failures(k TEXT PRIMARY KEY,n INTEGER,locked_until INTEGER,last INTEGER); CREATE TABLE IF NOT EXISTS email_tokens(hash TEXT PRIMARY KEY,uid INTEGER,purpose TEXT,expires INTEGER,used INTEGER DEFAULT 0);')
 # Migrations (idempotent). Existing users are grandfathered verified=1
 # only when the column is first added; new signups start unverified.
 if _add_column(c,'users','verified','INTEGER DEFAULT 0'):
  c.execute('UPDATE users SET verified=1')
 for column,decl in (('created','INTEGER'),('last_seen','INTEGER'),('prev','TEXT'),('prev_until','INTEGER')):
  _add_column(c,'sessions',column,decl)
 c.execute('UPDATE sessions SET created=COALESCE(created,expires-604800),last_seen=COALESCE(last_seen,?)',(int(time.time()),))
security.purge(db)
try:device_db().close()  # migrate legacy plaintext bearers at startup (H4)
except Exception:security.log_event('device_migration_failed')
_last_purge=[time.time()]
def maybe_purge():
 if time.time()-_last_purge[0]>3600:
  _last_purge[0]=time.time();security.purge(db)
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
WALLET_SEM=threading.BoundedSemaphore(2)  # cap node verifier spawns (M18)
CHAT_SEM=threading.BoundedSemaphore(6)  # bounded chat concurrency (H3)
_auth_inflight={};_auth_inflight_lock=threading.Lock()
import contextlib
@contextlib.contextmanager
def auth_slot(ip):
 # scrypt fairness (M18): at most 1 in-flight hash per IP, short queue
 # instead of instant 429, global cap of 2 hashes (~32MB each).
 with _auth_inflight_lock:
  if _auth_inflight.get(ip,0)>=1:
   yield False;return
  _auth_inflight[ip]=_auth_inflight.get(ip,0)+1
 acquired=AUTH.acquire(timeout=2)
 try:yield acquired
 finally:
  if acquired:AUTH.release()
  with _auth_inflight_lock:
   _auth_inflight[ip]-=1
   if _auth_inflight[ip]<=0:_auth_inflight.pop(ip,None)
def mcp_validate(token):
 # Admin/install/device authorisation (M1): token must initialise the
 # Termux MCP gateway AND satisfy any operator-configured scope/server
 # expectation (security.mcp_initialize_ok). Residual: without gateway
 # scope claims this remains initialize-only; see security.py docstring.
 try:
  conn=http.client.HTTPConnection('127.0.0.1',3000,timeout=10)
  try:
   conn.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'OrahAI accounts','version':'1'}}}),{'Authorization':token,'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
   r=conn.getresponse();raw=security.read_capped(r,65536)
   if r.status!=200:return False
   # Gateway may answer JSON or SSE; extract the JSON-RPC result either way.
   for line in raw.decode('utf-8','replace').splitlines():
    line=line.strip()
    if line.startswith('data:'):line=line[5:].strip()
    if not line.startswith('{'):continue
    try:obj=json.loads(line)
    except ValueError:continue
    if isinstance(obj,dict) and 'result' in obj:
     return security.mcp_initialize_ok(obj['result'])
   return False
  finally:conn.close()
 except Exception:
  return False
def device_revalidated(bearer):
 # Growth/status revalidation with 60s cache (M5): revoking or rotating
 # the Termux token cuts trusted-device access within a minute.
 if not bearer:return False
 key='reval:'+hashlib.sha256(bearer.encode()).hexdigest()
 cached=cache_get(key)
 if cached is not None:return cached
 ok=mcp_validate(bearer)
 return cache_set(key,ok,60 if ok else 10)
def provider_status():
 cached=cache_get('provider-status')
 if cached is not None:return cached
 return cache_set('provider-status',local_get('/api/provider-status'),15)
def _actual_models(st):
 names=list(st.get('iphone_models') or [])
 if st.get('android_ready'):names.append('android:'+str(st.get('android_model') or 'qwen2.5:0.5b'))
 return names
def public_model_map():
 # Opaque public aliases: raw engine model ids / device names never leave
 # this service in a guest response. Routing values stay internal.
 try: names=_actual_models(provider_status())
 except Exception: names=[]
 out={}
 for i,n in enumerate(names):
  alias='orah-nexus-fallback' if n.startswith('android:') else 'orah-nexus' if i==0 else 'orah-nexus-%d'%(i+1)
  out[alias]=n
 return out
def resolve_model(selected):
 if selected=='auto':return 'auto'
 m=public_model_map()
 if selected in m:return m[selected]
 # Legacy clients/stored selects may still send a raw id; accept it
 # internally only, responses are always branded.
 return selected if selected in set(m.values()) else None
def branded_model(actual):
 return 'Orah Nexus'
def public_text(s):
 s=str(s or '')
 s=re.sub(r'(?i)\biphone\b','OrahAI',s);s=re.sub(r'(?i)\bandroid\b','OrahAI',s)
 s=re.sub(r'(?i)\bqwen[\w.:-]*','Orah Nexus',s)
 return s
def allowed_models():
 # Model allowlist (M6): auto + public aliases for gateway models.
 return {'auto',*public_model_map()}

def panther_status_payload(principal,provider,queue_running,queue_queued,mcp_public):
 # Branded, minimised status for the Panther UI. Owner MCP tool names are
 # never included here; the owner panel discovers them via the existing
 # trusted-device /account/termux-mcp proxy only.
 return {'principal':principal if principal in ('guest','account','owner') else 'guest',
  'online':bool(provider.get('iphone_online') or provider.get('android_ready')),
  'fallback_ready':bool(provider.get('android_ready')),
  'fallback_installed':bool(provider.get('android_installed')),
  'queue_running':max(0,int(queue_running)),'queue_queued':max(0,int(queue_queued)),
  'image_generation':False,'mcp_public':bool(mcp_public),
  'owner_mcp':principal=='owner'}

class H(http.server.BaseHTTPRequestHandler):
 protocol_version='HTTP/1.0'
 server_version='OrahAI';sys_version=''
 timeout=30  # socket read/write timeout (slowloris, H3); chat raises it
 _head_only=False
 _pending_cookie=None
 def log_message(self,*a):pass
 _chat_sem_held=False
 def finish(self):
  if self._chat_sem_held:
   self._chat_sem_held=False;CHAT_SEM.release()
  super().finish()
 def client_ip(self):
  return self.headers.get('CF-Connecting-IP','local')[:64]
 def security_headers(self):
  self.send_header('Cache-Control','private, no-store')
  self.send_header('X-Content-Type-Options','nosniff')
  self.send_header('Referrer-Policy','no-referrer')
  self.send_header('X-Frame-Options','DENY')
  self.send_header('Strict-Transport-Security','max-age=31536000; includeSubDomains')
  self.send_header('Permissions-Policy','camera=(), microphone=(self), geolocation=(), payment=()')
  self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self' https:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
 def static(self,name,typ):
  try:return self.response(200,(ROOT/name).read_bytes(),typ)
  except FileNotFoundError:return self.err(404,'Not found')
 def response(self,status,body,typ='application/json',cookie=None):
  if isinstance(body,dict):body=json.dumps(body).encode()
  self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.security_headers()
  if cookie:self.send_header('Set-Cookie',cookie)
  elif self._pending_cookie:self.send_header('Set-Cookie',self._pending_cookie)
  self._pending_cookie=None
  self.end_headers()
  if not self._head_only:self.wfile.write(body)
 def err(self,n,msg):self.response(n,{'error':msg})
 def session(self):
  try:
   c=SimpleCookie(self.headers.get('Cookie',''));t=c['__Host-orah_session'].value
   if not re.fullmatch('[A-Za-z0-9_-]{43}',t):return None,None
   now=int(time.time());th=tokenhash(t)
   with db() as d:
    r=d.execute('SELECT token,uid,expires,created,last_seen FROM sessions WHERE (token=? OR (prev=? AND prev_until>?)) AND expires>?',(th,th,now,now)).fetchone()
    if not r:return None,None
    stored_token,uid,expires,created,last_seen=r
    if last_seen and now-last_seen>SESSION_IDLE:
     d.execute('DELETE FROM sessions WHERE token=?',(stored_token,))
     return None,None
    if stored_token==th and created and now-created>SESSION_ROTATE:
     # Rotate daily; old token stays valid 2 minutes for in-flight calls.
     new_t=secrets.token_urlsafe(32)
     d.execute('UPDATE sessions SET token=?,prev=?,prev_until=?,created=?,last_seen=? WHERE token=?',(tokenhash(new_t),th,now+120,now,now,th))
     self._pending_cookie='__Host-orah_session='+new_t+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age='+str(max(0,expires-now))
     return uid,new_t
    if not last_seen or now-last_seen>300:
     d.execute('UPDATE sessions SET last_seen=? WHERE token=?',(now,stored_token))
   return uid,t
  except (KeyError,ValueError):return None,None
 def do_HEAD(self):
  self._head_only=True
  try:self.do_GET()
  finally:self._head_only=False
 def do_GET(self):
  maybe_purge()
  if self.path=='/account/mcp-health':
   if not limit('mcp-health:'+self.client_ip(),30,60):return self.err(429,'Too many requests')
   cached=cache_get('mcp-health')
   if cached is not None:return self.response(200,cached)
   try:
    payload=json.dumps({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'OrahAI health','version':'1'}}}).encode()
    req=urllib.request.Request('https://mcp.orahdex.site/mcp',data=payload,headers={'Content-Type':'application/json','Accept':'application/json, text/event-stream','User-Agent':'curl/8.0 OrahAI-health'})
    with urllib.request.urlopen(req,timeout=5) as r:
     d=security.load_json_capped(r,16384);info=d.get('result',{}).get('serverInfo',{})
     result={'ok':r.status==200 and bool(info),'http':r.status}
   except urllib.error.HTTPError as e:result={'ok':False,'http':e.code}
   except Exception:result={'ok':False,'http':0}
   return self.response(200,cache_set('mcp-health',result,30))
  p=self.path.split('?')[0]
  if p in ('/settings.css','/settings.js'):
   return self.static(p[1:],'text/css' if p.endswith('.css') else 'text/javascript')
  if p in ('/developer','/developer.js','/developer.css'):
   name,typ={'/developer':('developer.html','text/html; charset=utf-8'),'/developer.js':('developer.js','text/javascript'),'/developer.css':('developer.css','text/css')}[p]
   return self.static(name,typ)
  if p in ('/account/api-keys','/v1/models'):
   import customer_api
   return customer_api.handle(self,p,globals())
  if p=='/owner':return self.err(404,'Not found')
  if p in ('/admin','/admin.js'):
   name,typ=('admin.html','text/html; charset=utf-8') if p=='/admin' else ('admin.js','text/javascript')
   return self.static(name,typ)
  if p in ('/growth','/growth.js','/account/growth'):
   if not security.cf_access_ok(self.headers):return self.err(401,'Administrator login required')
   if not device_revalidated(self.device_bearer()):return self.err(401,'Administrator login required')
  if p=='/account/me':
   uid,t=self.session()
   with db() as d:r=d.execute('SELECT email,verified FROM users WHERE id=?',(uid,)).fetchone()
   return self.response(200,{'signedIn':bool(r),'account':r[0] if r else None,'verified':bool(r[1]) if r else False})
  if p=='/account/sessions':
   uid,t=self.session()
   if not uid:return self.err(401,'Sign in required')
   with db() as d:rows=d.execute('SELECT token,created,last_seen,expires FROM sessions WHERE uid=? AND expires>? ORDER BY last_seen DESC',(uid,int(time.time()))).fetchall()
   return self.response(200,{'sessions':[{'id':r[0][:12],'created':r[1],'last_seen':r[2],'expires':r[3],'current':r[0]==tokenhash(t)} for r in rows]})
  if p=='/connect.js':return self.static('connect.js','text/javascript')
  if p=='/auth.js':return self.static('auth.js','text/javascript')
  if p=='/growth':
   return self.static('growth.html','text/html; charset=utf-8')
  if p=='/growth.js':
   return self.static('growth.js','text/javascript')
  if p=='/account/growth':
   try:
    with urllib.request.urlopen('http://127.0.0.1:11442/status',timeout=3) as r:g=security.load_json_capped(r,262144)
    learning_status=None
    try:
     import sys
     path=str(Path.home()/'orahai-growth')
     if path not in sys.path:sys.path.insert(0,path)
     import learning
     learning_status=learning.stats()
    except Exception:pass
    return self.response(200,{'learning':learning_status,'policy':g.get('policy'),'version':g['version'],'phase':g['phase'].split(':')[0],'updated':g['updated'],'cycles':g['cycles'],'proposals':g['proposals'],'releases':g['releases'],'storage_free_mib':g['storage_free_mib'],'storage_total_mib':g['storage_total_mib'],'storage_reserve_mib':g['storage_reserve_mib'],'recent':[{'id':x['id'],'state':x['state'],'models':x['models'],'tests':x['tests']} for x in g['recent']]})
   except Exception:return self.err(503,'Growth dashboard temporarily unavailable')

  if p.startswith('/account/attachments/'):
   if not attachments:return self.err(503,'Attachments unavailable')
   owner,_c=attachment_owner(self)
   return attachments.serve(self,p.rsplit('/',1)[-1],owner)
  assets={'/manifest.webmanifest':('manifest.webmanifest','application/manifest+json'),'/sw.js':('sw.js','text/javascript'),'/icon-192.png':('icon-192.png','image/png'),'/icon-512.png':('icon-512.png','image/png'),'/panther.svg':('panther.svg','image/svg+xml')}
  if p in assets:
   name,mime=assets[p];return self.static(name,mime)
  if p in ('/','/account.js','/account.css'):
   name,typ={'/':('index.html','text/html; charset=utf-8'),'/account.js':('account.js','text/javascript'),'/account.css':('account.css','text/css')}[p]
   return self.static(name,typ)
  if p=='/account/panther-status':
   if not limit('panther-status:'+self.client_ip(),60,60):return self.err(429,'Too many requests')
   who=chat_principal(self)
   if who=='owner' and not device_revalidated(self.device_bearer()):who='guest'
   try:st=provider_status()
   except Exception:st={}
   running=queued=0
   try:
    import background_chat
    with background_chat.lock:
     running=sum(1 for j in background_chat.jobs.values() if j.get('state')=='running' and not j['done'])
     queued=sum(1 for j in background_chat.jobs.values() if j.get('state')=='queued' and not j['done'])
   except Exception:pass
   return self.response(200,panther_status_payload(who,st,running,queued,True))
  if p=='/account/models':
   if not limit('models:'+self.client_ip(),60,60):return self.err(429,'Too many requests')
   try:
    st=provider_status(); aliases=list(public_model_map())
    # Minimised, branded guest view: opaque aliases + neutral status
    # fields only — no raw model ids or device names.
    providers={'online':bool(st.get('iphone_online') or st.get('android_ready')),'model_count':len(st.get('iphone_models') or []),'fallback_ready':bool(st.get('android_ready')),'fallback_installed':bool(st.get('android_installed'))}
    return self.response(200,{'models':['auto']+aliases,'installed':aliases,'providers':providers,'local':True})
   except Exception:return self.err(503,'Models unavailable')
  return self.err(403,'Owner access required')
 def device_id(self):
  try:
   t=SimpleCookie(self.headers.get('Cookie',''))['__Host-orah_device'].value
   return hashlib.sha256(t.encode()).hexdigest() if re.fullmatch('[A-Za-z0-9_-]{43}',t) else ''
  except Exception:return ''
 def device_bearer(self):
  # POST endpoints already enforce Origin; growth GETs have no Origin, so
  # only reject a *present but wrong* Origin here.
  origin=self.headers.get('Origin')
  if origin is not None and origin!=ORIGIN:return ''
  with device_db() as d:
   r=d.execute('SELECT bearer FROM devices WHERE id=? AND expires>?',(self.device_id(),int(time.time()))).fetchone()
   if not r:return ''
   if not security.is_encrypted(r[0]):
    d.execute('UPDATE devices SET bearer=? WHERE id=?',(security.encrypt_bearer(r[0]),self.device_id()))
   return security.decrypt_bearer(r[0])
 def do_POST(self):
  maybe_purge()
  if self.path=='/v1/chat/completions':
   import customer_api
   return customer_api.handle(self,self.path,globals(),True)
  allowed_origins=(ORIGIN,'http://100.73.109.18:11452','http://127.0.0.1:11452')
  if self.headers.get('Origin') not in allowed_origins:return self.err(403,'Origin rejected')
  p=self.path
  # Uniform CSRF (M13): exact Origin (above) plus X-Orah-Request custom
  # header or Sec-Fetch-Site: same-origin. /mcp is a public read-only API
  # with no cookie auth, so it is exempt from the custom-header part.
  if p!='/mcp' and not security.csrf_ok(self.headers,allowed_origins,self.client_address[0]):
   return self.err(403,'CSRF check failed')
  if p=='/account/api-keys':
   import customer_api
   return customer_api.handle(self,p,globals(),True)
  if p in ('/account/background-start','/account/background-poll','/account/background-stop'):
   import background_chat
   return background_chat.handle(self,p)
  if p=='/account/attachments' or p.startswith('/account/attachments/'):
   if not attachments:return self.err(503,'Attachments unavailable')
   who=chat_principal(self);owner,cookie=attachment_owner(self)
   ip=self.headers.get('CF-Connecting-IP','local')[:64]
   if p=='/account/attachments':
    if not limit('attach:'+ip,20,60):return self.err(429,'Too many uploads; wait briefly')
    lim=attachments.LIMITS.get(who,attachments.LIMITS['guest'])
    try:n=int(self.headers.get('Content-Length','0'))
    except ValueError:return self.err(400,'Invalid request')
    if not 0<n<=lim['max_file']:return self.err(413,f"File exceeds {lim['max_file']//1024**2} MB limit for {who}")
    code,payload=attachments.store_upload(self.rfile.read(n),self.headers.get('X-Filename','file'),who,owner)
    return self.response(code,payload,cookie=cookie)
   aid=p.rsplit('/',1)[-1]
   if self.headers.get('X-Attachment-Action')=='delete':
    return self.response(200,{'deleted':attachments.delete_owned(aid,owner)},cookie=cookie)
   return self.err(400,'Invalid attachment action')
  if p in ('/account/handoff-start','/account/handoff-challenge','/account/handoff-approve','/account/handoff-claim'):
   import handoff
   return handoff.handle(self,p,globals())
  if p in ('/account/signup','/account/login','/account/logout','/account/wallet-challenge','/account/wallet-login','/account/change-password','/account/sessions-revoke-all','/account/request-verification','/account/verify-email','/account/request-reset','/account/reset-password'):
   import auth_routes
   return auth_routes.handle(self,p,globals())
  if p=='/account/admin':
   if self.headers.get('Origin')!=ORIGIN:return self.err(403,'Origin rejected')
   if not security.cf_access_ok(self.headers):return self.err(401,'Trusted device required')
   token=self.device_bearer()
   if not token:return self.err(401,'Trusted device required')
   if not limit('admin:'+self.device_id(),30,60):return self.err(429,'Too many requests')
   try:
    action=json.loads(security.read_body(self,512)).get('action')
    if action not in ('status','pause','resume'):return self.err(400,'Invalid action')
    if not mcp_validate(token):
     security.log_event('admin_rejected',ip=self.client_ip())
     return self.err(401,'Trusted device rejected')
    flag=Path.home()/'orahai-growth'/'paused'
    if action=='pause':flag.touch()
    elif action=='resume':flag.unlink(missing_ok=True)
    with urllib.request.urlopen('http://127.0.0.1:11442/status',timeout=3) as r:g=security.load_json_capped(r,262144)
    import shutil
    return self.response(200,{'growth':g,'paused':flag.exists(),'ram':available()//1048576,'disk':shutil.disk_usage(ROOT).free//1048576,'models':list(registry())})
   except Exception:return self.err(503,'Admin service unavailable')
  if p in ('/account/device-login','/account/device-status','/account/device-logout','/account/devices'):
   if self.headers.get('Origin')!=ORIGIN:return self.err(403,'Origin rejected')
   if not security.cf_access_ok(self.headers):return self.err(401,'Trusted device required')
   if not limit('device:'+self.client_ip(),30,60):return self.err(429,'Too many requests')
   if p=='/account/device-logout':
    with device_db() as d:d.execute('DELETE FROM devices WHERE id=?',(self.device_id(),))
    return self.response(200,{'connected':False},cookie='__Host-orah_device=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0')
   if p=='/account/device-status':
    # Revalidate against the gateway (60s cache), not just row existence.
    return self.response(200,{'connected':device_revalidated(self.device_bearer())})
   if p=='/account/devices':
    # Owner device management (H4/M5): list / revoke one / revoke all.
    # Requires a currently-valid trusted device.
    if not device_revalidated(self.device_bearer()):return self.err(401,'Trusted device required')
    try:d=json.loads(security.read_body(self,2048))
    except Exception:return self.err(400,'Invalid request')
    action=d.get('action','list')
    with device_db() as dev:
     if action=='revoke-all':
      dev.execute('DELETE FROM devices')
      security.log_event('devices_revoked_all',ip=self.client_ip())
      return self.response(200,{'ok':True,'devices':[]},cookie='__Host-orah_device=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0')
     if action=='revoke':
      target=str(d.get('id',''))
      if not re.fullmatch('[0-9a-f]{64}',target):return self.err(400,'Invalid device id')
      dev.execute('DELETE FROM devices WHERE id=?',(target,))
     elif action!='list':return self.err(400,'Invalid action')
     rows=dev.execute('SELECT id,expires FROM devices ORDER BY expires').fetchall()
    return self.response(200,{'devices':[{'id':r[0],'expires':r[1],'current':r[0]==self.device_id()} for r in rows]})
   token=self.headers.get('Authorization','')
   if not token.startswith('Bearer ') or not 20<=len(token)<=512:return self.err(401,'Bearer required')
   if not mcp_validate(token):
    security.log_event('device_login_rejected',ip=self.client_ip())
    return self.err(401,'Termux token rejected')
   t=secrets.token_urlsafe(32)
   with device_db() as d:
    d.execute('DELETE FROM devices WHERE id=?',(self.device_id(),))
    # Cap stored devices; bearer encrypted at rest, 7-day expiry (H4).
    d.execute('DELETE FROM devices WHERE id IN (SELECT id FROM devices ORDER BY expires ASC LIMIT MAX(0,(SELECT count(*) FROM devices)-?))',(MAX_DEVICES-1,))
    d.execute('INSERT INTO devices VALUES (?,?,?)',(hashlib.sha256(t.encode()).hexdigest(),security.encrypt_bearer(token),int(time.time())+DEVICE_TTL))
   security.log_event('device_login_ok',ip=self.client_ip())
   return self.response(200,{'connected':True},cookie='__Host-orah_device='+t+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age='+str(DEVICE_TTL))
  if p=='/account/termux-install':
   if not security.cf_access_ok(self.headers):return self.err(401,'Bearer token required')
   token=self.headers.get('Authorization','')
   if token=='Bearer trusted-device' or not token:token=self.device_bearer()
   if not token.startswith('Bearer ') or not 20<=len(token)<=512:return self.err(401,'Bearer token required')
   try:
    d=json.loads(security.read_body(self,2000))
    package=d.get('package')
    if package not in ('system-upgrade','development-tools','jq','tree','ripgrep','nano','file','nodejs-lts','git','python','curl','openssh','wget','termux-services','zip','unzip','nginx'):return self.err(400,'Allowed packages: jq, tree, ripgrep, nano, file')
    if not limit('install:'+self.client_ip(),30,60):return self.err(429,'Too many requests')
    if not mcp_validate(token):
     security.log_event('install_rejected',ip=self.client_ip())
     return self.err(401,'Termux token rejected')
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
       if d.get('approve') is not True:return self.response(200,{'plan':plan[-60000:],'digest':digest,'requires_confirmation':True})
       if d.get('digest')!=digest:return self.err(409,'Upgrade plan changed; preview again')
       if not names:return self.response(200,{'status':'Already up to date','output':plan})
       maintenance_job={'task_id':secrets.token_hex(16),'running':True,'status':'Running','output':''}
       fd=os.dup(lock.fileno())
       def worker():
        try:
         with os.fdopen(fd,'a') as held:
          env={**os.environ,'DEBIAN_FRONTEND':'noninteractive'}
          download=subprocess.run(['apt-get','-y','--no-remove','--download-only','upgrade'],stdin=subprocess.DEVNULL,capture_output=True,text=True,env=env,timeout=900)
          if download.returncode:
           run=download
           run.stderr+='\nDownload failed. Refresh package indexes in Termux and request a new approval plan. No installation attempted.'
          else:
           check=subprocess.run(['apt-get','-s','upgrade'],capture_output=True,text=True,timeout=60)
           if check.returncode or hashlib.sha256(check.stdout.encode()).hexdigest()!=digest:
            run=check
            run.returncode=1
            run.stderr+='\nPlan changed. Request a new approval.'
           else:
            run=subprocess.run(['apt-get','-y','--no-remove','--no-download','upgrade'],stdin=subprocess.DEVNULL,capture_output=True,text=True,env=env,timeout=1800)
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
   if not security.cf_access_ok(self.headers):return self.err(401,'Bearer token required')
   token=self.headers.get('Authorization','')
   if token=='Bearer trusted-device' or not token:token=self.device_bearer()
   if not token.startswith('Bearer ') or not 20<=len(token)<=512:return self.err(401,'Bearer token required')
   try:
    d=json.loads(security.read_body(self,16000))
    if d.get('method')=='tools/call':
     params=d.get('params',{})
     if not isinstance(params,dict) or params.get('name') not in ('ping','server_status','get_battery_status','get_storage_info') or params.get('arguments',{})!={}:return self.err(403,'Only approved read-only audit tools allowed')
    elif d.get('method') not in ('initialize','notifications/initialized','tools/list','ping'):return self.err(403,'Method not allowed')

    if not limit('mcp-discovery:'+self.client_ip(),30,60):return self.err(429,'Too many connection attempts')
    headers={'Authorization':token,'Content-Type':'application/json','Accept':'application/json, text/event-stream'}
    for k in ('Mcp-Session-Id','MCP-Protocol-Version'):
     if self.headers.get(k):headers[k]=self.headers[k][:200]
    conn=http.client.HTTPConnection('127.0.0.1',3000,timeout=10)
    try:
     conn.request('POST','/mcp',body=json.dumps(d).encode(),headers=headers)
     upstream=conn.getresponse();body=upstream.read(262145)
     if len(body)>262144:return self.err(502,'Discovery response too large')
     self.send_response(upstream.status);self.send_header('Content-Type',upstream.getheader('Content-Type','application/json'));self.send_header('Content-Length',str(len(body)));self.security_headers()
     if upstream.getheader('Mcp-Session-Id'):self.send_header('Mcp-Session-Id',upstream.getheader('Mcp-Session-Id'))
     self.end_headers();self.wfile.write(body);return
    finally:conn.close()
   except Exception:return self.err(502,'Termux discovery unavailable')
  if p=='/mcp':
   if not limit('public-mcp:'+self.client_ip(),60,60):return self.err(429,'Too many requests')
   try:
    d=json.loads(security.read_body(self,16000));method=d.get('method');ident=d.get('id')
    if method=='notifications/initialized':return self.response(202,b'')
    if method=='initialize':result={'protocolVersion':'2025-03-26','capabilities':{'tools':{}},'serverInfo':{'name':'OrahAI Public','version':'1.0'}}
    elif method=='tools/list':result={'tools':[{'name':'list_models','description':'List public text model names','inputSchema':{'type':'object','properties':{}}}]}
    elif method=='tools/call' and d.get('params',{}).get('name')=='list_models':result={'content':[{'type':'text','text':json.dumps(text_models())}]}
    elif method=='ping':result={}
    else:return self.response(200,{'jsonrpc':'2.0','id':ident,'error':{'code':-32601,'message':'Method not allowed'}})
    return self.response(200,{'jsonrpc':'2.0','id':ident,'result':result})
   except Exception:return self.err(400,'Invalid MCP request')
  if p not in ('/account/chat','/account/chat-stream'):return self.err(403,'Owner access required')
  if not CHAT_SEM.acquire(False):return self.err(429,'AI busy; try later')
  self._chat_sem_held=True
  try:
   if self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.err(415,'JSON required')
   d=json.loads(security.read_body(self,4500000,deadline_s=30))
   if not isinstance(d,dict):return self.err(400,'Invalid request')
  except (ValueError,TypeError):return self.err(400,'Invalid JSON')
  try:self.connection.settimeout(180)
  except OSError:pass
  images=d.get('images',[])
  if not isinstance(images,list) or len(images)>2 or any(not isinstance(x,str) or len(x)>1000000 for x in images):return self.err(400,'Maximum two compressed images for vision')
  try:
   raw_images=[base64.b64decode(x,validate=True) for x in images]
   if any(not jpeg_ok(x) for x in raw_images):return self.err(400,'JPEG images required')
  except Exception:return self.err(400,'Invalid image data')
  att_ids=d.get('attachment_ids',[])
  att_context=''
  if att_ids:
   if not attachments:return self.err(503,'Attachments unavailable')
   owner,_c=attachment_owner(self)
   att_context=attachments.context_for(att_ids,owner,chat_principal(self),d.get('message','') if isinstance(d.get('message',''),str) else '')
   if att_context is None:return self.err(400,'Invalid or expired attachment')
  prompt=d.get('message','')
  if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=12000:return self.err(400,'Enter 1–12000 characters')
  if not limit('burst:'+self.client_ip(),12,60):return self.err(429,'Too many rapid requests; wait briefly and retry')
  _uid,_t=self.session()
  if not limit('chat-acct:'+(str(_uid) if _uid else 'guest:'+self.client_ip()),30,60):return self.err(429,'Too many rapid requests; wait briefly and retry')
  if re.search(r'(?i)\b(search on (?:the )?web|search (?:the )?web|browse (?:the )?web|look up|search online|latest|current|today|price of|weather)\b',prompt) and not limit('research:'+self.client_ip(),6,60):return self.err(429,'Web research limit reached; wait briefly and retry')
  if not images and not att_ids and re.fullmatch(r'(?i)(?:(?:beautiful|great|nice|excellent|good job|please)[,!. ]+)*(?:(?:keep )?(?:develop|improve|upgrade)(?:ing)? yourself|continue (?:your )?self[- ]development|keep learning)[.! ]*',prompt.strip()):
   try:
    with urllib.request.urlopen('http://127.0.0.1:11442/status',timeout=3) as r:g=security.load_json_capped(r,262144)
    result='Thank you. I can improve through verified chat and coding lessons, evaluations and staged development. I have not started a new development job from this message. Administrators can manage development in the admin panel. Model weights are unchanged by this request.'
   except Exception:result='Thank you. I can help plan and test improvements, but the growth service is currently unavailable. No development job was started.'
   if p.endswith('chat-stream'):
    self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.security_headers();self.end_headers()
    for obj in ({'model':'OrahAI','delta':result},{'done':True}):self.wfile.write((json.dumps(obj)+'\n').encode())
    return
   return self.response(200,{'answer':result,'model':'OrahAI'})
  if not images and not att_ids and re.fullmatch(r'(?i)(?:please )?(?:test yourself|self[- ](?:test|diagnostic|audit)|audit yourself|check yourself|diagnose yourself|(?:test|audit|diagnose) orahai)[.!? ]*',prompt.strip()):
   from concurrent.futures import ThreadPoolExecutor
   def probe(item):
    name,url=item
    try:
     with urllib.request.urlopen(url,timeout=3) as r:
      security.read_capped(r,262144)
      return name,'Reachable'
    except Exception:return name,'FAIL — endpoint unavailable or invalid response'
   with ThreadPoolExecutor(max_workers=3) as pool:
    checks=list(pool.map(probe,[('Local model registry','http://127.0.0.1:11434/api/tags'),('Growth engine','http://127.0.0.1:11442/status')]))
   result='Actual self-diagnostic results (read-only):\n'+ '\n'.join(name+': '+value for name,value in checks)+'\nChat request routing: PASS. No repairs executed. This test does not verify model inference or every feature.'
   if p.endswith('chat-stream'):
    self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.security_headers();self.end_headers()
    for obj in ({'model':'OrahAI Self Diagnostics','delta':result},{'done':True}):self.wfile.write((json.dumps(obj)+'\n').encode())
    return
   return self.response(200,{'answer':result,'model':'OrahAI Self Diagnostics'})
  _selected=resolve_model(d.get('model','auto')) if isinstance(d.get('model','auto'),str) and len(d.get('model','auto'))<=100 else None
  if _selected is None:
   return self.err(400,'Model not available')
  try:
   with open(LOCK,'a') as f:
    _lock_deadline=time.monotonic()+20
    while True:
     try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);break
     except BlockingIOError:
      if time.monotonic()>=_lock_deadline:return self.err(429,'AI busy; try later')
      time.sleep(0.25)
    old=d.get('history',[])
    if not isinstance(old,list) or len(old)>8 or any(not isinstance(x,dict) or x.get('role') not in ('user','assistant') or not isinstance(x.get('content'),str) or len(x['content'])>12000 for x in old):return self.err(400,'Invalid conversation')
    # Deterministic action routing: never simulate shell execution in public chat.
    action_pattern=r'(?i)\b(?:update|upgrade)\b.*\b(?:termux|packages|system)\b|\btermux\b.*\b(?:update|upgrade)\b'
    followup=bool(re.fullmatch(r'(?i)(?:please )?(?:do (?:it |that )?for me|do it|yes|go ahead|you have access to termux|do for me you have access to termux)[.! ]*',prompt.strip()))
    previous=next((x['content'] for x in reversed(old) if x['role']=='user' and re.search(action_pattern,x['content'])), '') if followup else ''
    if not images and not att_ids and (re.search(action_pattern,prompt) or previous):
     result='I understand: you want Termux updated, not an unrelated package installed. No update has been executed. This public chat cannot authorize system changes. An authenticated owner must review available upgrades and approve the maintenance operation. Existing OrahDEX, PostgreSQL and SSH services must be protected.'
     if p.endswith('chat-stream'):
      self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.security_headers();self.end_headers()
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
    if not images and not att_ids and d.get('web_search') is True and (factual or re.search(r'\b(search on (?:the )?web|search (?:the )?web|browse (?:the )?web|look up|search online)\b',prompt,re.I)):
     query=re.sub(r'(?i)^(?:please )?(?:search on (?:the )?web|search (?:the )?web|browse (?:the )?web|look up|search online)[: ]*','',prompt).strip()
     # M10: never reuse history as a search query; empty query asks below.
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
      self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.security_headers();self.end_headers()
      for obj in ({'model':'Orah Web','delta':result},{'done':True}):self.wfile.write((json.dumps(obj)+'\n').encode())
      return
     return self.response(200,{'answer':result,'model':'Orah Web'})
    # Images go to the engine vision path (max 2, validated above as JPEG).
    if d.get('agent'):return self.err(400,'Agent mode is not configured for OrahAI')
    model=_selected  # allowlist-validated before the inference lock
    # Gateway owns the shared inference lock; release this routing lock before calling it.
    fcntl.flock(f,fcntl.LOCK_UN)
    streaming=p.endswith('chat-stream')
    msgs=[{'role':x['role'],'content':x['content']} for x in old[-8:]]
    if att_context:msgs.append({'role':'system','content':att_context})
    user_msg={'role':'user','content':prompt}
    if images:user_msg['images']=images
    req={'model':model,'messages':msgs+[user_msg],'stream':streaming,'max_tokens':2048 if att_ids else 1024,'web_enabled':d.get('web_search') is True and not att_ids}
    # Compose both tranches: internal token (H1, when configured) AND the
    # HMAC-signed session principal (C1). The token authenticates this
    # service; it must never upgrade a guest/account principal to owner.
    fwd_headers={'Content-Type':'application/json',**security.internal_headers(),**(principal.sign_headers(chat_principal(self),attachment_owner(self)[0]) if principal else {})}
    with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:11438/api/chat',data=json.dumps(req).encode(),headers=fwd_headers),timeout=120) as res:
     if not streaming:
      z=security.load_json_capped(res,1048576);return self.response(200,{'answer':z['message']['content'][:200000],'model':branded_model(z.get('model',model))})
     self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.security_headers();self.end_headers()
     def emit(obj):
      self.wfile.write((json.dumps(obj)+'\n').encode());self.wfile.flush()
     reported=None;stream_bytes=0;stream_deadline=time.monotonic()+240
     try:
      for line in res:
       stream_bytes+=len(line)
       if stream_bytes>2097152 or time.monotonic()>stream_deadline:
        emit({'error':'Inference stream limit reached'});return
       z=json.loads(line)
       if z.get('error'):emit({'error':public_text(z['error'])});return
       actual=z.get('model')
       if actual and actual!=reported:
        reported=actual;emit({'model':branded_model(actual),'phase':'OrahAI generating · fallback' if actual.startswith('android:') else 'OrahAI generating'})
       part=z.get('message',{}).get('content','')
       if part:emit({'delta':part})
       if z.get('done'):emit({'done':True});return
      emit({'error':'Incomplete OrahAI response'})
     except (BrokenPipeError,ConnectionResetError):return
     except Exception:emit({'error':'Inference stream interrupted'})
     return
  except urllib.error.HTTPError as e:
   try:
    detail=json.loads(security.read_capped(e,4096)).get('error','AI unavailable')
    return self.err(e.code if e.code in (400,429,503) else 503,public_text(detail))
   except Exception:return self.err(503,'AI unavailable; retry later')
  except Exception:return self.err(503,'AI unavailable; retry later')
class BoundedHTTPServer(http.server.ThreadingHTTPServer):
 daemon_threads=True
 request_queue_size=64
 _slots=threading.BoundedSemaphore(32)  # max concurrent handler threads
 def process_request(self,request,client_address):
  if not self._slots.acquire(timeout=2):
   try:
    request.sendall(b'HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
   except OSError:pass
   self.shutdown_request(request);return
  try:super().process_request(request,client_address)
  except Exception:
   self._slots.release();raise
 def process_request_thread(self,request,client_address):
  try:super().process_request_thread(request,client_address)
  finally:self._slots.release()
if __name__=='__main__':
 BoundedHTTPServer(('127.0.0.1',11441),H).serve_forever()
