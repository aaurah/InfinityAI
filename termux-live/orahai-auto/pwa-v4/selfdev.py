"""Bounded local self-development: audited source, validated UI changes, approval and rollback."""
import pathlib, json, re, secrets, time, threading, subprocess, tempfile, os, ast, html
ROOT=pathlib.Path(__file__).resolve().parent
WORK=ROOT/('selfdev-stage-workspace' if os.environ.get('ORAH_PORT')=='11443' else 'selfdev-workspace')
WORK.mkdir(mode=0o700,exist_ok=True)
LOCK=threading.RLock()
DEFAULT={'accent':'#b5f4c9','font_size':16,'radius':24,'compact':False}
def validate(d):
 if not isinstance(d,dict) or set(d)!=set(DEFAULT):raise ValueError('Expected only supported UI settings')
 if not isinstance(d['accent'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',d['accent']):raise ValueError('Invalid accent')
 if type(d['font_size']) is not int or not 14<=d['font_size']<=22:raise ValueError('Font size must be 14–22')
 if type(d['radius']) is not int or not 8<=d['radius']<=32:raise ValueError('Radius must be 8–32')
 if type(d['compact']) is not bool:raise ValueError('Invalid compact setting')
 return d
def atomic(p,obj):
 fd,tmp=tempfile.mkstemp(dir=WORK)
 try:
  with os.fdopen(fd,'w') as f:json.dump(obj,f);f.flush();os.fsync(f.fileno())
  os.replace(tmp,p)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
def load(p,default):
 if not p.exists():return default
 return json.loads(p.read_text())
def current():return validate(load(WORK/'active.json',DEFAULT.copy()))
def css(c):
 c=validate(c)
 if c==DEFAULT:return '/* Default OrahAI appearance */'
 return ':root{--orah-dev-accent:'+c['accent']+'} .compose-row .primary,.fullpage .primary{background:var(--orah-dev-accent);color:#101010}.message{font-size:'+str(c['font_size'])+'px}.composer,.plugin-card{border-radius:'+str(c['radius'])+'px}.plugin-card{padding:'+('10px 12px' if c['compact'] else '15px 12px')+'}.plugin-icon{color:var(--orah-dev-accent)}'
def audit():
 results=[]
 for n in ('server.py','selfdev.py','selfdev_code.py','web_intel.py','connector_directory.py','studio_tools.py','github_web_auth.py'):
  try:ast.parse((ROOT/n).read_text());results.append({'file':n,'passed':True})
  except Exception:results.append({'file':n,'passed':False})
 for n in ('app.js','studio.js','sw.js'):
  try:
   p=subprocess.run(['node','--check',str(ROOT/n)],capture_output=True,timeout=10)
   results.append({'file':n,'passed':p.returncode==0})
  except Exception:results.append({'file':n,'passed':False})
 return {'checks':results,'passed':all(x['passed'] for x in results)}
def intent(q):
 q=q.strip().lower()
 if len(q)>20000:return None
 if re.search(r'(?:build|enable|install|develop)\s+orahai\s+6(?:\.0)?\s+self[- ]developer',q) or re.search(r'(?m)^build orahai 6\.0 self-developer\s*$',q):return 'start'
 if re.fullmatch(r'(?:please\s+)?(?:audit|check|test)\s+(?:your|orahai(?:.s)?)\s+(?:own\s+)?(?:source(?: code)?|code|javascript|system)[.!]?',q):return 'audit'
 if q.startswith(('self-develop:','selfdev:')):return 'proposal'
 if re.fullmatch(r'(?:improve|change|update|redesign|customize)\s+(?:your|orahai(?:.s)?)\s+(?:own\s+)?(?:interface|theme|appearance|ui)[.!]?',q):return 'proposal'
 return None
def propose(q,planner):
 if not isinstance(q,str) or not q.strip() or len(q)>1500:raise ValueError('Use a short interface change request')
 with LOCK:
  base=current()
  if len(list(WORK.glob('proposal-*.json')))>=100:raise ValueError('Proposal storage limit reached')
 checks=audit()
 if not checks['passed']:raise ValueError('Source audit failed; no proposal generated')
 c,model=planner(q,base)
 c=validate(c)
 if c==base:raise ValueError('No supported change proposed; specify accent colour, text size, corner radius or compact cards')
 ident=secrets.token_hex(12)
 obj={'id':ident,'state':'awaiting approval','created':int(time.time()),'before':base,'after':c,'model':model,'tests':checks,'changed_fields':[k for k in base if base[k]!=c[k]]}
 with LOCK:atomic(WORK/('proposal-'+ident+'.json'),obj)
 return obj
def proposal(ident):
 if not isinstance(ident,str) or not re.fullmatch(r'[0-9a-f]{24}',ident):raise ValueError('Invalid proposal ID')
 obj=load(WORK/('proposal-'+ident+'.json'),None)
 if not obj:raise ValueError('Proposal not found')
 validate(obj['before']);validate(obj['after'])
 return obj
def apply(ident,confirm):
 with LOCK:
  p=proposal(ident)
  if confirm is not True or p['state']!='awaiting approval':raise ValueError('Pending proposal and explicit approval required')
  if current()!=p['before']:raise ValueError('Active settings changed; create a new proposal')
  if not audit()['passed']:raise ValueError('Source checks failed')
  atomic(WORK/'previous.json',current())
  atomic(WORK/'active.json',p['after'])
  p['state']='applied';atomic(WORK/('proposal-'+ident+'.json'),p)
  return p
def rollback(confirm):
 with LOCK:
  if confirm is not True:raise ValueError('Explicit rollback approval required')
  previous=load(WORK/'previous.json',None)
  if previous is None:raise ValueError('No checkpoint available')
  atomic(WORK/'active.json',validate(previous));(WORK/'previous.json').unlink()
  return {'state':'rolled back','active':current()}
def listing():
 with LOCK:
  rows=[]
  for f in sorted(WORK.glob('proposal-*.json'),key=lambda f:f.stat().st_mtime,reverse=True)[:20]:
   rows.append(proposal(f.stem.removeprefix('proposal-')))
  return {'active':current(),'proposals':rows,'rollback_available':(WORK/'previous.json').exists()}
def preview(ident):
 p=proposal(ident)
 return ('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>OrahAI isolated design preview</title><link rel="stylesheet" href="/style.css"><link rel="stylesheet" href="/dev-preview.css?id='+ident+'"></head><body><main><h2>Isolated design preview</h2><p>This sample does not modify the active app.</p><div class="message assistant">OrahAI preview: text size and appearance.</div><div class="plugin-card"><span class="plugin-icon">✳</span><strong>Example plugin</strong></div><div class="composer"><div class="compose-row"><button class="primary">Send</button></div></div><p><a href="/">Return to OrahAI</a></p></main></body></html>').encode()
