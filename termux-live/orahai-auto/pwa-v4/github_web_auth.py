"""GitHub App device authorization, with explicit user consent and bounded operations."""
import json, re, secrets, threading, time, urllib.parse, urllib.request, urllib.error
class AuthError(Exception):pass
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
LOCK=threading.RLock()
pending=None
session=None
approval=None
def request(url,form=None,token=None,payload=None):
 headers={'Accept':'application/json' if not token else 'application/vnd.github+json','User-Agent':'OrahAI-Studio'}
 if token:headers['Authorization']='Bearer '+token;headers['X-GitHub-Api-Version']='2022-11-28'
 data=None
 if form is not None:data=urllib.parse.urlencode(form).encode();headers['Content-Type']='application/x-www-form-urlencoded'
 if payload is not None:data=json.dumps(payload).encode();headers['Content-Type']='application/json'
 try:
  with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(urllib.request.Request(url,data=data,headers=headers),timeout=20) as r:
   raw=r.read(4000001)
   if len(raw)>4000000:raise AuthError('GitHub response too large')
   return json.loads(raw)
 except urllib.error.HTTPError as e:raise AuthError('GitHub returned HTTP '+str(e.code)) from None
 except Exception:raise AuthError('GitHub network or response unavailable') from None
def status():
 global session
 with LOCK:
  if session and session['expires']<=time.monotonic():session=None
  if not session:return {'connected':False}
  return {'connected':True,'account':session['account'],'mode':session['mode'],'expires_in':int(session['expires']-time.monotonic()),'source':session.get('source','GitHub App user authorization')}
def start(client,mode):
 global pending
 if not isinstance(client,str) or not re.fullmatch(r'[A-Za-z0-9.]{8,100}',client):raise AuthError('Enter the Client ID from your GitHub App settings')
 if mode not in ('read','write'):raise AuthError('Select read-only or read and write')
 with LOCK:
  if pending and pending['expires']>time.monotonic():raise AuthError('An authorization request is already pending; cancel it first')
  r=request('https://github.com/login/device/code',form={'client_id':client})
  if r.get('error') or not r.get('device_code'):raise AuthError('Device authorization unavailable. Check the Client ID and enable Device Flow.')
  if r.get('verification_uri')!='https://github.com/login/device':raise AuthError('Unexpected verification URL')
  interval=max(5,int(r.get('interval',5)))
  pending={'id':secrets.token_urlsafe(24),'client':client,'mode':mode,'code':r['device_code'],'expires':time.monotonic()+min(900,int(r['expires_in'])),'interval':interval,'next':time.monotonic()+interval}
  return {'id':pending['id'],'user_code':r['user_code'],'verification_uri':'https://github.com/login/device','interval':interval,'expires_in':int(r['expires_in'])}
def poll(ident):
 global pending,session,approval
 with LOCK:
  if not pending or not isinstance(ident,str) or not secrets.compare_digest(ident,pending['id']):raise AuthError('No matching authorization request')
  now=time.monotonic()
  if now>=pending['expires']:pending=None;raise AuthError('Authorization expired; start again')
  if now<pending['next']:return {'state':'pending','interval':max(1,int(pending['next']-now)+1)}
  pending['next']=now+pending['interval']
  r=request('https://github.com/login/oauth/access_token',form={'client_id':pending['client'],'device_code':pending['code'],'grant_type':'urn:ietf:params:oauth:grant-type:device_code'})
  if r.get('error') in ('authorization_pending','slow_down'):
   if r['error']=='slow_down':pending['interval']+=5;pending['next']=now+pending['interval']
   return {'state':'pending','interval':pending['interval']}
  token=r.get('access_token','')
  if not isinstance(token,str) or not token.startswith('ghu_'):
   pending=None;raise AuthError('GitHub App authorization denied or invalid; use a GitHub App, not an OAuth App')
  account=request('https://api.github.com/user',token=token).get('login','')
  if not re.fullmatch(r'[A-Za-z0-9-]{1,39}',account):pending=None;raise AuthError('Unable to verify account')
  session={'token':token,'account':account,'mode':pending['mode'],'expires':time.monotonic()+min(28800,int(r.get('expires_in',28800)))}
  pending=None;approval=None
  return {'state':'connected',**status()}
def connect_pat(token,mode):
 global session,pending,approval
 if not isinstance(token,str) or not re.fullmatch(r'(?:github_pat_[A-Za-z0-9_]{20,240}|ghp_[A-Za-z0-9]{20,100})',token):
  raise AuthError('Enter a GitHub personal access token')
 if mode not in ('read','write'):raise AuthError('Invalid access mode')
 if mode=='write' and not token.startswith('github_pat_'):raise AuthError('Use a fine-grained personal access token for write mode')
 with LOCK:
  account=request('https://api.github.com/user',token=token).get('login','')
  if not re.fullmatch(r'[A-Za-z0-9-]{1,39}',account):raise AuthError('Unable to verify GitHub account')
  session={'token':token,'account':account,'mode':mode,'source':'GitHub REST API token','expires':time.monotonic()+28800}
  pending=None;approval=None
  return status()

def pat_repos():
 rows=[]
 # GitHub enforces actual token scopes; the repository role is only a preliminary check.
 data=request('https://api.github.com/user/repos?per_page=100&sort=updated&affiliation=owner%2Ccollaborator%2Corganization_member',token=session['token'])
 if not isinstance(data,list):raise AuthError('Invalid repository response')
 for r in data[:100]:
  name=r.get('full_name','')
  if not re.fullmatch(r'[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}',name) or name.split('/')[1] in ('.','..'):continue
  perms=r.get('permissions') or {}
  candidate=(session['mode']=='write' and session['token'].startswith('github_pat_') and perms.get('push') is True and r.get('has_issues') is True and not r.get('archived') and not r.get('disabled') and not name.split('/')[1].lower().startswith('orahdex'))
  rows.append({'name':name,'url':'https://github.com/'+name,'private':bool(r.get('private')),'issue_write':candidate,'issue_write_status':'candidate; GitHub checks token permission on execution' if candidate else 'not enabled','permissions':{'repository_role_push':bool(perms.get('push'))}})
 return {'repositories':rows,'account':session['account'],'bounded_listing':True,'source':'GitHub REST API token'}
def disconnect():
 global session,pending,approval
 with LOCK:session=None;pending=None;approval=None
 return {'connected':False}
def cancel():
 global pending
 with LOCK:pending=None
 return {'cancelled':True}
def repos():
 with LOCK:
  if not status()['connected']:raise AuthError('Authorize GitHub first')
  if session.get('source')=='GitHub REST API token':return pat_repos()
  token=session['token'];rows=[]
  data=request('https://api.github.com/user/installations?per_page=100',token=token)
  for inst in data.get('installations',[])[:10]:
   if inst.get('suspended_at'):continue
   i=int(inst['id'])
   rr=request('https://api.github.com/user/installations/'+str(i)+'/repositories?per_page=100',token=token)
   for r in rr.get('repositories',[])[:100]:
    name=r.get('full_name','')
    if re.fullmatch(r'[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}',name):
     perms=inst.get('permissions',{})
     # Only issue creation is implemented; production exchange repositories are excluded.
     writable=(session['mode']=='write' and perms.get('issues')=='write' and r.get('has_issues') is True and not r.get('archived') and not name.split('/')[1].lower().startswith('orahdex'))
     rows.append({'name':name,'url':'https://github.com/'+name,'private':bool(r.get('private')),'issue_write':writable,'permissions':{k:v for k,v in perms.items() if k in ('metadata','contents','issues','pull_requests')}})
  return {'repositories':rows,'account':session['account'],'bounded_listing':True}
def prepare(repo,title,body,principal='unknown'):
 global approval
 with LOCK:
  if not status()['connected'] or session['mode']!='write':raise AuthError('Write mode not authorized')
  if not isinstance(title,str) or not title.strip() or len(title)>200 or not isinstance(body,str) or len(body)>10000:raise AuthError('Invalid issue title or body')
  if not any(x['name']==repo and x['issue_write'] for x in repos()['repositories']):raise AuthError('Repository not approved for issue writes, or protected')
  approval={'id':secrets.token_urlsafe(24),'repo':repo,'title':title,'body':body,'expires':time.monotonic()+120,'principal':str(principal)}
  return {k:approval[k] for k in ('id','repo','title','body')}
def commit(ident,confirm,principal='unknown'):
 global approval
 with LOCK:
  if not status()['connected'] or session['mode']!='write':raise AuthError('Write mode not authorized')
  if confirm is not True or not approval or not isinstance(ident,str) or not secrets.compare_digest(approval['id'],ident) or approval['expires']<time.monotonic():raise AuthError('Valid explicit approval required')
  # M11: the approval is bound to the principal that prepared it.
  if not secrets.compare_digest(str(approval.get('principal','unknown')),str(principal)):raise AuthError('Approval was prepared by a different principal')
  a=approval;approval=None
  if not any(x['name']==a['repo'] and x['issue_write'] for x in repos()['repositories']):raise AuthError('Write permission no longer available')
  r=request('https://api.github.com/repos/'+a['repo']+'/issues',token=session['token'],payload={'title':a['title'],'body':a['body']})
  return {'created':True,'number':r['number'],'url':r['html_url']}
