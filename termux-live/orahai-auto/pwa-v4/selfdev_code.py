"""Local code drafting: source-only changes, never executed or deployed automatically."""
import ast,difflib,json,os,pathlib,re,secrets,subprocess,tempfile,time
import selfdev
ROOT=selfdev.ROOT
WORK=selfdev.WORK/'code-drafts'
WORK.mkdir(mode=0o700,exist_ok=True)
# Existing functions offered for review; no credentials, authorization or service configuration.
TARGETS={'web_intel.py:wants_web','web_intel.py:clean'}
def generate(target,request,planner):
 if not isinstance(request,str) or not 1<=len(request.strip())<=1200:raise ValueError('Describe one code change, maximum 1200 characters')
 if target not in TARGETS and target not in ('new-python','new-javascript'):raise ValueError('Select a supported code target')
 if len(list(WORK.glob('*.json')))>=100:raise ValueError('Draft storage limit reached')
 original='';whole='';node=None
 if target in TARGETS:
  name,fn=target.split(':');whole=(ROOT/name).read_text()
  node=next(n for n in ast.parse(whole).body if isinstance(n,ast.FunctionDef) and n.name==fn)
  original=ast.get_source_segment(whole,node)
 else:name='draft.py' if target=='new-python' else 'draft.js'
 code,model=planner(request,target,original)
 if not isinstance(code,str) or not code.strip() or len(code)>9000:raise ValueError('Invalid model code output')
 code=code.strip()+'\n'
 if node:
  tree=ast.parse(code)
  if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef) or tree.body[0].name!=node.name:raise ValueError('Model must return only the selected function')
  lines=whole.splitlines(keepends=True)
  candidate=''.join(lines[:node.lineno-1])+code+''.join(lines[node.end_lineno:])
  ast.parse(candidate)
  before=whole
 else:
  candidate=code;before=''
  if name.endswith('.py'):ast.parse(candidate)
  else:
   with tempfile.TemporaryDirectory(dir=WORK) as td:
    f=pathlib.Path(td)/'draft.js';f.write_text(candidate)
    r=subprocess.run(['node','--check',str(f)],capture_output=True,timeout=10)
    if r.returncode:raise ValueError('JavaScript syntax check failed')
 diff=''.join(difflib.unified_diff(before.splitlines(True),candidate.splitlines(True),fromfile='a/'+name,tofile='b/'+name))
 if not diff:raise ValueError('No change generated')
 ident=secrets.token_hex(12)
 result={'id':ident,'target':target,'filename':name,'model':model,'state':'review only','created':int(time.time()),'syntax_passed':True,'diff':diff,'code':candidate,'executed':False,'deployed':False}
 fd,tmp=tempfile.mkstemp(dir=WORK)
 try:
  with os.fdopen(fd,'w') as f:json.dump(result,f)
  os.replace(tmp,WORK/(ident+'.json'))
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
 return result
def listing():
 result=[]
 for f in sorted(WORK.glob('*.json'),key=lambda x:x.stat().st_mtime,reverse=True)[:20]:
  d=json.loads(f.read_text());result.append({k:d[k] for k in ('id','target','filename','model','state','created','syntax_passed')})
 return result
def read(ident):
 if not isinstance(ident,str) or not re.fullmatch(r'[0-9a-f]{24}',ident):raise ValueError('Invalid draft ID')
 f=WORK/(ident+'.json')
 if not f.exists():raise ValueError('Draft not found')
 return json.loads(f.read_text())
