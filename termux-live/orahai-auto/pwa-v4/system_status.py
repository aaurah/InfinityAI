import os,pathlib,subprocess,re,json,urllib.request,urllib.error,concurrent.futures,time
PREFIX=pathlib.Path(os.environ.get('PREFIX','/data/data/com.termux/files/usr'))
def probe(url):
 try:
  with urllib.request.urlopen(url,timeout=3) as r:return {'http':r.status,'ok':r.status==200}
 except urllib.error.HTTPError as e:return {'http':e.code,'ok':False}
 except Exception:return {'http':None,'ok':False}
def collect():
 services=[]
 for p in sorted((PREFIX/'var/service').iterdir()):
  if not p.is_dir():continue
  try:
   r=subprocess.run([str(PREFIX/'bin/sv'),'status',str(p)],capture_output=True,text=True,timeout=2)
   m=re.search(r'^(run|down):.*?\(pid (\d+)\) (\d+)s',r.stdout)
   services.append({'name':p.name,'state':'running' if m and m[1]=='run' else 'down' if r.stdout.startswith('down:') else 'unknown','uptime':int(m[3]) if m else None})
  except Exception:services.append({'name':p.name,'state':'unknown','uptime':None})
 probes={'OrahAI owner':11438,'OrahAI accounts':11441,'Growth dashboard':11442,'OrahDEX preview':4175,'Original preview':4174,'Preview API':8180,'Ollama':11434,'ChatGPT tunnel':13001,'Production local API':8080,'OrahVault':11440,'eSIM':8090,'WebDAV':8095}
 paths={11434:'/api/tags',13001:'/readyz',8180:'/api/health',8080:'/api/health',4175:'/api/health'}
 def check(pair):
  name,port=pair;return {'name':name,**probe('http://127.0.0.1:'+str(port)+paths.get(port,'/'))}
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex: endpoints=list(ex.map(check,probes.items()))
 try:
  with urllib.request.urlopen('http://127.0.0.1:11442/status',timeout=3) as r:g=json.loads(r.read(262145))
  growth={k:g.get(k) for k in ('ticks','last_minute','last_hour','checks')}
  growth['fruits']=len(g.get('fruits') or []) if isinstance(g.get('fruits'),list) else 0
 except Exception:growth=None
 return {'services':services,'endpoints':endpoints,'growth':growth,'checked_at':time.time()}
