"""Preapproved MCP endpoints; connection discovery only for external providers."""
import json, time, urllib.request, urllib.error, threading, subprocess, re
PROVIDERS={
 'termux':{'name':'Termux','url':'http://127.0.0.1:3000/mcp','auth':'automatic','description':'Built-in local device tools'},
 'termux-remote':{'name':'Termux Remote','url':'https://mcp.orahdex.site/mcp','auth':'bearer','description':'Cloudflare tunnel to your Termux device'},
 'github-cli':{'name':'GitHub CLI','url':'https://github.com','auth':'automatic','description':'Built-in read-only repository operations; uses existing GitHub CLI sign-in'},
 'github':{'name':'GitHub MCP','url':'https://api.githubcopilot.com/mcp/readonly','auth':'bearer','description':'Official read-only GitHub MCP'},
 'cloudflare':{'name':'Cloudflare API','url':'https://mcp.cloudflare.com/mcp','auth':'bearer','description':'Official Cloudflare account MCP; discovery only'},
 'cloudflare-docs':{'name':'Cloudflare Docs','url':'https://docs.mcp.cloudflare.com/mcp','auth':'optional','description':'Cloudflare documentation MCP'}
}
class RedirectDenied(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
class ConnectorError(Exception):pass
def directory():
 return [{'id':k,**v} for k,v in PROVIDERS.items()]
def discover(provider,token=''):
 if provider not in PROVIDERS or provider in ('termux','github-cli'):raise ConnectorError('Unknown remote provider')
 p=PROVIDERS[provider]
 if not isinstance(token,str) or len(token)>2048 or any(c.isspace() for c in token):raise ConnectorError('Invalid bearer token format')
 if p['auth']=='bearer' and not token:raise ConnectorError('Enter a provider-specific bearer token to connect')
 headers={'Accept':'application/json, text/event-stream','Content-Type':'application/json','User-Agent':'OrahAI/4.6'}
 if token:headers['Authorization']='Bearer '+token
 if provider=='github':headers['X-MCP-Readonly']='true'
 opener=urllib.request.build_opener(RedirectDenied())
 def rpc(body,notify=False):
  req=urllib.request.Request(p['url'],data=json.dumps(body).encode(),headers=headers)
  with opener.open(req,timeout=15) as r:
   if r.headers.get('Mcp-Session-Id'):headers['Mcp-Session-Id']=r.headers['Mcp-Session-Id']
   if notify:return {}
   if 'text/event-stream' in r.headers.get('Content-Type',''):
    total=0;deadline=time.monotonic()+25
    while True:
     if time.monotonic()>deadline:raise ConnectorError('MCP response timed out')
     line=r.readline(1048577)
     if not line:break
     total+=len(line)
     if total>2097152 or len(line)>1048576:raise ConnectorError('MCP response exceeded size limit')
     if line.startswith(b'data:'):
      obj=json.loads(line[5:])
      if 'result' in obj or 'error' in obj:return obj
   else:
    raw=r.read(2097153)
    if len(raw)>2097152:raise ConnectorError('MCP response exceeded size limit')
    return json.loads(raw)
  raise ConnectorError('No MCP response received')
 try:
  init=rpc({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'OrahAI','version':'4.6'}}})
  if 'error' in init or not isinstance(init.get('result'),dict):raise ConnectorError('Server rejected MCP initialization')
  headers['MCP-Protocol-Version']=init['result'].get('protocolVersion','2025-03-26')
  rpc({'jsonrpc':'2.0','method':'notifications/initialized'},True)
  tools=[];cursor=None
  for i in range(4):
   out=rpc({'jsonrpc':'2.0','id':i+2,'method':'tools/list','params':{'cursor':cursor} if cursor else {}})
   if 'error' in out or not isinstance(out.get('result'),dict):raise ConnectorError('Tool discovery rejected')
   data=out['result'];tools.extend(str(x.get('name',''))[:160] for x in data.get('tools',[]) if isinstance(x,dict) and x.get('name'))
   cursor=data.get('nextCursor')
   if not cursor:break
  return {'connected':True,'provider':provider,'name':p['name'],'url':p['url'],'server':str(init['result'].get('serverInfo',{}).get('name','MCP server'))[:120],'tools':tools[:300],'truncated':bool(cursor) or len(tools)>300,'execution':'discovery only'}
 except urllib.error.HTTPError as e:
  raise ConnectorError('Authentication rejected (HTTP '+str(e.code)+')' if e.code in (401,403) else 'Provider returned HTTP '+str(e.code)) from None
 except ConnectorError:raise
 except Exception:raise ConnectorError('Provider connection unavailable or incompatible') from None
 finally:
  if headers.get('Mcp-Session-Id'):
   try:
    with opener.open(urllib.request.Request(p['url'],headers=headers,method='DELETE'),timeout=3):pass
   except Exception:pass


# A user-supplied, successfully authenticated GitHub MCP token is retained
# only in this gateway process. It is never returned or written to disk.
_github_token=None
_github_lock=threading.RLock()
def github_mcp_has_session():
 with _github_lock:return bool(_github_token)
def github_mcp_disconnect():
 global _github_token
 with _github_lock:_github_token=None
def github_mcp_connect(token=''):
 global _github_token
 if token and (not isinstance(token,str) or len(token)>2048 or any(c.isspace() for c in token)):
  raise ConnectorError('Invalid bearer token format')
 with _github_lock:
  use=token or _github_token
  if not use:raise ConnectorError('Authorize GitHub MCP once using its own bearer token')
  try:
   result=discover('github',use)
  except ConnectorError as e:
   # Only confirmed auth rejection invalidates an existing session.
   if 'Authentication rejected' in str(e) and use==_github_token:_github_token=None
   raise
  if result.get('connected') is not True:raise ConnectorError('GitHub MCP connection not verified')
  _github_token=use
  result['session_retained']=True
  return result
def github_cli_connect():
 try:
  account=subprocess.run(['gh','api','user','--jq','.login'],capture_output=True,text=True,check=True,timeout=15).stdout.strip()
  if not re.fullmatch(r'[A-Za-z0-9-]{1,39}',account):raise ValueError('Invalid account')
  return {'connected':True,'provider':'github-cli','name':'GitHub CLI','url':'https://github.com/'+account,'server':'GitHub CLI','account':account,'tools':['repository_list','repository_view'],'execution':'read-only GitHub CLI (not MCP)'}
 except Exception:raise ConnectorError('GitHub CLI sign-in or network unavailable') from None
