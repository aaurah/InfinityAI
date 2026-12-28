"""Fail-closed Cloudflare Access validation for the dedicated public host."""
import base64, hashlib, json, os, re, subprocess, threading, time, urllib.request, math
from pathlib import Path
HOST='ai.orahdex.site'
ISSUER=os.environ.get('CF_ACCESS_ISSUER','')
AUD=os.environ.get('CF_ACCESS_AUD','')
OWNER=os.environ.get('ORAHAI_OWNER_EMAIL','')
ROOT=Path(__file__).resolve().parent
LOCK=threading.RLock()
KEYS={}
KEY_TIME=0
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
def decode(s):
 if not re.fullmatch(r'[A-Za-z0-9_-]+',s):raise ValueError('Invalid encoding')
 return base64.urlsafe_b64decode(s+'='*(-len(s)%4))
def keys(kid):
 global KEYS,KEY_TIME
 with LOCK:
  now=time.monotonic()
  if now-KEY_TIME>300 or not KEYS or (kid not in KEYS and now-KEY_TIME>30):
   opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
   with opener.open(ISSUER+'/cdn-cgi/access/certs',timeout=8) as r:
    raw=r.read(131073)
    if len(raw)>131072:raise ValueError('JWKS oversized')
   obj=json.loads(raw)
   KEYS={k['kid']:k for k in obj['keys'] if k.get('kty')=='RSA' and k.get('alg')=='RS256' and isinstance(k.get('kid'),str)}
   KEY_TIME=now
  return KEYS.get(kid)
def validate(token):
 try:
  if not isinstance(token,str) or len(token)>16384:return False
  h,p,s=token.split('.')
  header=json.loads(decode(h));claims=json.loads(decode(p));decode(s)
  kid=header.get('kid','')
  if header.get('alg')!='RS256' or not re.fullmatch(r'[A-Za-z0-9_-]{1,160}',kid):return False
  if header.get('crit'):return False
  now=time.time()
  exp=claims.get('exp');nbf=claims.get('nbf',0);iat=claims.get('iat',0)
  if any(type(x) not in (int,float) or not math.isfinite(x) for x in (exp,nbf,iat)):return False
  if exp<=now or nbf>now+30 or iat>now+30:return False
  if claims.get('iss')!=ISSUER or claims.get('type')!='app':return False
  aud=claims.get('aud')
  if not isinstance(aud,list) or AUD not in aud:return False
  if claims.get('email','').casefold()!=OWNER or not claims.get('sub'):return False
  jwk=keys(kid)
  if not jwk:return False
  r=subprocess.run(['node',str(ROOT/'access_verify.cjs')],input=json.dumps({'jwk':jwk,'signed':h+'.'+p,'signature':s}).encode(),capture_output=True,timeout=5)
  return r.returncode==0
 except Exception:return False
