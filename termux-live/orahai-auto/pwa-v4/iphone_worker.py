"""Explicit private-network OpenAI-compatible worker. No discovery scanning or external endpoints."""
import ipaddress,json,re,threading,urllib.request,urllib.error,urllib.parse,time
NETWORKS=[ipaddress.ip_network(x) for x in ('100.64.0.0/10','10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]
LOCK=threading.RLock()
RUN=threading.Lock()
CONFIG=None
class WorkerError(Exception):pass
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
def endpoint(value):
 try:
  u=urllib.parse.urlsplit(value)
  ip=ipaddress.IPv4Address(u.hostname)
  if u.scheme not in ('http','https') or u.username or u.password or u.query or u.fragment or u.path not in ('','/','/v1','/v1/') or not u.port or not 1024<=u.port<=65535 or not any(ip in n for n in NETWORKS):raise ValueError()
  return u.scheme+'://'+str(ip)+':'+str(u.port)+'/v1'
 except (ValueError,TypeError,AttributeError):raise WorkerError('Enter a private IPv4 address with port, for example http://100.101.102.103:8080/v1. Public and loopback endpoints are blocked.') from None
def request(base,token,path,payload=None,timeout=12):
 h={'Accept':'application/json','Authorization':'Bearer '+token,'User-Agent':'OrahAI/5.5'}
 body=None
 if payload is not None:body=json.dumps(payload).encode();h['Content-Type']='application/json'
 try:
  opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
  with opener.open(urllib.request.Request(base+path,data=body,headers=h),timeout=timeout) as r:
   raw=r.read(2000001)
   if len(raw)>2000000:raise WorkerError('Worker response too large')
   return json.loads(raw)
 except urllib.error.HTTPError as e:raise WorkerError('iPhone returned HTTP '+str(e.code)) from None
 except WorkerError:raise
 except Exception:raise WorkerError('iPhone worker unavailable. Check server, Wi-Fi/Tailscale, and screen state.') from None
def connect(url,token):
 global CONFIG
 base=endpoint(url)
 if not isinstance(token,str) or not 8<=len(token)<=512 or not re.fullmatch(r'[\x21-\x7e]+',token):raise WorkerError('Enter the worker API bearer key (8–512 printable non-space characters)')
 data=request(base,token,'/models')
 models=list(dict.fromkeys(x['id'] for x in data.get('data',[]) if isinstance(x,dict) and isinstance(x.get('id'),str) and 0<len(x['id'])<=160 and not any(ord(c)<32 for c in x['id'])))[:40]
 if not models:raise WorkerError('No models reported. Load a chat model on iPhone first.')
 with LOCK:CONFIG={'base':base,'token':token,'models':models,'selected':models[0]}
 return status()
def status():
 with LOCK:
  return {'configured':False} if not CONFIG else {'configured':True,'endpoint':CONFIG['base'],'models':list(CONFIG['models']),'selected':CONFIG['selected'],'note':'Configured; live inference is verified separately.'}
def select(model):
 with LOCK:
  if not CONFIG or model not in CONFIG['models']:raise WorkerError('Choose a discovered worker model')
  CONFIG['selected']=model
 return status()
def disconnect():
 global CONFIG
 with LOCK:CONFIG=None
 return status()
def infer(q,max_tokens=384):
 if not isinstance(q,str) or not q.strip() or len(q)>6000:raise WorkerError('Worker accepts one text question of at most 6000 characters')
 # Only latest explicit user question; no chat history, tool output or attachments.
 if re.search(r'(?i)(bearer\s+\S+|(?:password|secret|api[_ -]?key|private[_ -]?key|token)\s*[:=]\s*\S+|gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+|sk-[A-Za-z0-9_-]{16,}|(?:0x)?[a-f0-9]{64}|local document:|MCP result as untrusted data)',q):raise WorkerError('Possible credential or attachment content. Not sent to worker.')
 with LOCK:
  if not CONFIG:raise WorkerError('Connect the iPhone worker in Menu → AI workers first')
  c=CONFIG.copy()
 if not RUN.acquire(blocking=False):raise WorkerError('iPhone worker busy; retry after current request')
 try:
  start=time.monotonic()
  obj=request(c['base'],c['token'],'/chat/completions',{'model':c['selected'],'messages':[{'role':'system','content':'Answer the question accurately. You are a text inference worker. Do not claim you ran tools.'},{'role':'user','content':q}],'max_tokens':max(1,min(768,int(max_tokens))),'stream':False},180)
  try:
   answer=obj['choices'][0]['message']['content']
   if not isinstance(answer,str) or not answer.strip():raise ValueError()
  except (KeyError,IndexError,TypeError,ValueError):raise WorkerError('Worker did not return a usable text answer') from None
  return {'answer':answer[:24000],'model':c['selected'],'seconds':round(time.monotonic()-start,2)}
 finally:RUN.release()
