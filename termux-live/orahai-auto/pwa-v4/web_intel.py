"""Bounded, credential-free search and public HTTPS page retrieval."""
import collections, concurrent.futures, copy, http.client, html, html.parser, ipaddress, json, re, socket, ssl, threading, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET
UA='Mozilla/5.0 (compatible; OrahAI personal research)'
LOCAL='http://127.0.0.1:8888'
MAX_BODY=900000
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
def safe_query(q):
 q=str(q).strip()
 if not q or len(q)>500 or '\n' in q:raise ValueError('Search requires a single public query of at most 500 characters.')
 if re.search(r'(?i)\b(bearer\s+\S+|(?:password|secret|api[_ -]?key|private[_ -]?key|token)\s*[:=]\s*\S+|gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+|sk-[A-Za-z0-9_-]{16,})',q) or re.search(r'\b(?:0x)?[A-Fa-f0-9]{64}\b',q):
  raise ValueError('Possible credential detected. Search refused; remove secrets.')
 return q
def get_fixed(url,limit=MAX_BODY,timeout=10):
 # ProxyHandler({}): never honour proxy env vars for fixed providers.
 with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(urllib.request.Request(url,headers={'User-Agent':UA,'Accept':'*/*'}),timeout=timeout) as r:
  b=r.read(limit+1)
  if len(b)>limit:raise ValueError('Response too large')
  return b
def clean(text,n=1000):
 return re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]*>',' ',str(text or '')))).strip()[:n]
def public_link(url):
 try:
  u=urllib.parse.urlsplit(url)
  return u.scheme=='https' and bool(u.hostname) and not u.username and not u.password and u.port in (None,443) and not u.hostname.endswith(('.local','.internal','.localhost')) and u.hostname!='localhost'
 except ValueError:return False
def item(title,url,content,provider):
 return {'title':clean(title,220),'url':str(url)[:1800],'content':clean(content,1000),'provider':provider,'read':False}
def rss(url,provider):
 root=ET.fromstring(get_fixed(url))
 return [item(x.findtext('title'),x.findtext('link'),x.findtext('description'),provider) for x in root.findall('.//item')[:8]]
def sources_for(q,mode):
 enc=urllib.parse.quote_plus(q)
 def bing():return rss('https://www.bing.com/search?format=rss&q='+enc,'Bing RSS')
 def news():return rss('https://news.google.com/rss/search?q='+enc+'&hl=en&gl=AU&ceid=AU:en','Google News RSS')
 def wiki():
  o=json.loads(get_fixed('https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch='+enc+'&format=json&srlimit=5'))
  return [item(x['title'],'https://en.wikipedia.org/?curid='+str(x['pageid']),x.get('snippet'),'Wikipedia') for x in o.get('query',{}).get('search',[])]
 def github():
  o=json.loads(get_fixed('https://api.github.com/search/repositories?q='+enc+'&per_page=5'))
  return [item(x['full_name'],x['html_url'],x.get('description'),'GitHub public API') for x in o.get('items',[])]
 def crossref():
  o=json.loads(get_fixed('https://api.crossref.org/works?query='+enc+'&rows=5'))
  return [item((x.get('title') or ['Untitled'])[0],'https://doi.org/'+x['DOI'],str(x.get('published',{}).get('date-parts',''))+' '+str(x.get('abstract','')),'Crossref') for x in o.get('message',{}).get('items',[]) if x.get('DOI')]
 def searx():
  o=json.loads(get_fixed(LOCAL+'/search?format=json&q='+enc,timeout=5))
  return [item(x.get('title'),x.get('url'),x.get('content'),'SearXNG') for x in o.get('results',[])[:8]]
 jobs=[('SearXNG',searx),('Bing RSS',bing)]
 if mode=='developer' or re.search(r'\b(code|github|python|javascript|api|sdk|software|ollama|documentation)\b',q,re.I):jobs.append(('GitHub public API',github))
 elif mode=='research' or re.search(r'\b(study|research|paper|science|evidence)\b',q,re.I):jobs.append(('Crossref',crossref))
 else:jobs.append(('Wikipedia',wiki))
 if mode=='research' or re.search(r'\b(latest|news|today|current|recent)\b',q,re.I):jobs.append(('Google News RSS',news))
 if mode=='research' and not any(n=='Crossref' for n,_ in jobs):jobs.append(('Crossref',crossref))
 result=[];errors=[];groups={}
 deadline=time.monotonic()+20
 with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
  fs={pool.submit(f):n for n,f in jobs}
  for f,n in fs.items():
   try:groups[n]=[x for x in f.result(timeout=max(0.1,deadline-time.monotonic())) if public_link(x['url']) and x['title']]
   except Exception as e:errors.append({'provider':n,'status':str(getattr(e,'code','unavailable'))})
 # Filter irrelevant responses before fetching pages. This is lexical relevance,
 # not a guarantee that a source is true or authoritative.
 stop={'the','a','an','in','on','to','for','of','and','is','are','what','how','who','when','where','please','find','search','latest','current','today','recent','news','web','research','verify','documentation','explain','about','with','from','best','online','read','page','information','local','ai'}
 terms=[t for t in re.findall(r'[a-z0-9]{2,}',q.lower()) if t not in stop]
 if terms:
  def relevant(x):
   hay=(x['title']+' '+x['content']+' '+x['url']).lower()
   matched=sum(1 for t in set(terms) if t in hay)
   return matched>=max(1,(len(set(terms))+1)//2)
  groups={n:[x for x in g if relevant(x)] for n,g in groups.items()}
 # Interleave sources, so one engine cannot monopolize the evidence list.
 seen=set()
 for i in range(8):
  for n,_ in jobs:
   g=groups.get(n,[])
   if i<len(g):
    x=g[i];k=x['url'].split('#')[0]
    if k not in seen:seen.add(k);result.append(x)
 return result,errors

class Extract(html.parser.HTMLParser):
 def __init__(self):super().__init__(convert_charrefs=True);self.skip=0;self.parts=[];self.total=0
 def handle_starttag(self,tag,attrs):
  if tag in ('script','style','noscript','svg','nav','footer','header'):self.skip+=1
 def handle_endtag(self,tag):
  if tag in ('script','style','noscript','svg','nav','footer','header'):self.skip=max(0,self.skip-1)
 def handle_data(self,data):
  if not self.skip and self.total<18000:
   s=data.strip()
   if s:self.parts.append(s);self.total+=len(s)
class SiteMetadata(html.parser.HTMLParser):
 def __init__(self):
  super().__init__(convert_charrefs=True);self.title=[];self.in_title=False;self.description=''
 def handle_starttag(self,tag,attrs):
  if tag=='title':self.in_title=True
  if tag=='meta':
   d=dict(attrs)
   if (d.get('name') or '').lower()=='description' and not self.description:self.description=clean(d.get('content'),700)
 def handle_endtag(self,tag):
  if tag=='title':self.in_title=False
 def handle_data(self,data):
  if self.in_title and len(self.title)<20:self.title.append(data[:500])
def domain_target(q):
 # Explicit website lookups only; do not send arbitrary chat, query strings or secrets.
 if not isinstance(q,str) or len(q)>500 or '\n' in q:return None
 q=q.strip()
 q=re.sub(r'^(?:please\s+)?(?:open|visit|read|check|look up|tell me about|what is|what does|describe)\s+(?:the\s+website\s+)?','',q,flags=re.I)
 q=re.sub(r'\s+(?:website|site|do|about)\??$','',q,flags=re.I).rstrip('?.!')
 if not re.fullmatch(r'(?:https://)?(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}(?:/[a-zA-Z0-9._~/-]*)?',q):return None
 u=q if q.startswith('https://') else 'https://'+q
 if not public_link(u):return None
 return u
# Explicit local project identity, sourced from its official public homepage.
PROJECT_ALIASES={'orahdex':'https://orahdex.com','orah dex':'https://orahdex.com'}
def entity_target(q):
 if not isinstance(q,str) or len(q)>120 or '\n' in q:return None
 q=q.strip().rstrip('?! .')
 prefix=re.match(r'^(?:what is|who is|tell me about|describe|information about|explain)\s+(.+)$',q,re.I)
 term=prefix.group(1) if prefix else q
 term=re.sub(r'\s+website$','',term,flags=re.I).strip()
 if term.casefold() in PROJECT_ALIASES:return term
 if not re.fullmatch(r'[A-Za-z][A-Za-z0-9-]{1,39}(?: [A-Za-z][A-Za-z0-9-]{1,39}){0,3}',term):return None
 if not prefix:return None
 if term.casefold() in {'hi','hey','hello','thanks','thank you','okay','ok','yes','no','continue','stop','help','test','good','bye','nice','great','cool','again','retry','done','ready','morning','evening','ping','orahai'}:return None
 if re.search(r'\b(password|secret|token|credential|private key|api key|wallet|seed|mnemonic)\b',term,re.I):return None
 try:return safe_query(term)
 except ValueError:return None
def entity_answer(term,allowed=True):
 if term.casefold() in PROJECT_ALIASES:return website_answer(PROJECT_ALIASES[term.casefold()],allowed)
 if not allowed:return 'I cannot verify this name without web access. Enable Allow web search or provide context. No description was guessed.',False,None
 try:
  data=research(term,'web')
  hits=[]
  for x in data.get('results',[]):
   # Require the named subject in the source title; loose snippet matches are not enough.
   pattern=r'(?<![a-z0-9])'+re.escape(term.lower())+r'(?![a-z0-9])'
   if re.search(pattern,x['title'].lower()) and x['content']:hits.append(x)
  if not hits:return 'I could not find sufficiently relevant evidence for "'+term+'". Please provide an official website or more context. I will not invent a description.',False,None
  lines=['Retrieved information for '+term+' (source excerpts, not independently verified):']
  for x in hits[:3]:
   lines.append(x['title']+'\n'+x['content'][:500]+'\nSource: '+x['url']+'\n'+('Page retrieved' if x['read'] else 'Search snippet only'))
  lines.append('These results may refer to different subjects with similar names.')
  return '\n\n'.join(lines),True,None
 except Exception:return 'Lookup unavailable. I cannot verify this subject and will not guess.',False,None
def website_answer(url,allowed=True):
 if not allowed:return 'Website lookup requires web access. Enable Allow web search to verify '+url+'. No website description was guessed.',False,None
 try:
  page=read_page(url)
  title=page.get('title','');description=page.get('description','')
  if not title and not description:
   return 'The website responded, but no usable title or description was available. I cannot reliably identify its purpose.\nSource: '+page['url'],True,page['url']
  lines=['Website information (retrieved directly)']
  if title:lines.append('Title: '+title)
  if description:lines.append('Website description: '+description)
  lines.extend(['Source: '+page['url'],'This is the website’s own published information, not independent verification.'])
  return '\n\n'.join(lines),True,page['url']
 except Exception:
  return 'Could not retrieve the website over public HTTPS: '+url+'. I cannot verify what it offers and will not guess.',False,None

class PinnedHTTPS(http.client.HTTPSConnection):
 def __init__(self,host,ip):super().__init__(host,443,timeout=7,context=ssl.create_default_context());self.ip=ip
 def connect(self):
  raw=socket.create_connection((self.ip,443),self.timeout)
  self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
def read_page(url):
 # Public HTTPS only; resolve once, pin the connection to a public IP, validate TLS,
 # reject private/local targets, credentials and non-HTTPS redirects at every hop.
 deadline=time.monotonic()+25
 for _ in range(3):
  if time.monotonic()>deadline:raise ValueError('Page retrieval timed out')
  if not public_link(url):raise ValueError('Only public HTTPS pages are permitted')
  u=urllib.parse.urlsplit(url);host=u.hostname.encode('idna').decode()
  if host.endswith(('.local','.internal','.localhost')):raise ValueError('Private destination')
  ips=sorted({a[4][0] for a in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)})
  if not ips or any(not ipaddress.ip_address(i).is_global for i in ips):raise ValueError('Non-public address blocked')
  ip=next((i for i in ips if ':' not in i),ips[0]);conn=PinnedHTTPS(host,ip)
  try:
   path=urllib.parse.urlunsplit(('','',u.path or '/',u.query,''))
   conn.request('GET',path,headers={'User-Agent':UA,'Accept':'text/html,text/plain','Accept-Encoding':'identity','Connection':'close'})
   r=conn.getresponse()
   if r.status in (301,302,303,307,308):
    location=r.getheader('Location')
    if not location:raise ValueError('Invalid redirect')
    url=urllib.parse.urljoin(url,location);continue
   if r.status!=200:raise ValueError('Page HTTP '+str(r.status))
   mime=r.getheader('Content-Type','').lower()
   if not ('text/html' in mime or 'text/plain' in mime):raise ValueError('Unsupported document type')
   if r.getheader('Content-Encoding','identity').lower()!='identity':raise ValueError('Unsupported encoding')
   b=r.read(MAX_BODY+1)
   if len(b)>MAX_BODY:raise ValueError('Page too large')
   raw=b.decode('utf-8','replace')
   title='';description=''
   if 'text/html' in mime:
    metadata=SiteMetadata();metadata.feed(raw);title=clean(' '.join(metadata.title),300);description=metadata.description
    parser=Extract();parser.feed(raw);raw=' '.join(parser.parts)
   text=clean(raw,5500)
   if len(text)<80 and not description and not title:raise ValueError('No readable page text')
   return {'url':url,'text':text or description or title,'title':title,'description':description}
  finally:conn.close()
 raise ValueError('Too many redirects')

_RESEARCH_CACHE=collections.OrderedDict()
_RESEARCH_LOCK=threading.Lock()
_RESEARCH_TTL=120
def research(q,mode='web'):
 q=safe_query(q)
 cache_key=(q,mode)
 with _RESEARCH_LOCK:
  hit=_RESEARCH_CACHE.get(cache_key)
  if hit and time.monotonic()-hit[0]<_RESEARCH_TTL:
   _RESEARCH_CACHE.move_to_end(cache_key)
   return copy.deepcopy(hit[1])
 started=time.monotonic()
 explicit=[domain_target(q)] if domain_target(q) else re.findall(r'https://[^\s<>"\']+',q)
 errors=[]
 if explicit:
  results=[item(u,u,'','Direct URL') for u in explicit[:3] if public_link(u)]
 else:
  results,errors=sources_for(q,mode)
 results=results[:(9 if mode=='research' else 6)]
 # Read a bounded number of distinct publisher pages. Search snippets are retained
 # when a page cannot be retrieved, and labeled as such.
 count=4 if mode=='research' else 2
 chosen=[];hosts=set()
 for x in results:
  host=urllib.parse.urlsplit(x['url']).hostname
  if host not in hosts:hosts.add(host);chosen.append(x)
  if len(chosen)>=count:break
 page_deadline=time.monotonic()+25
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
  fs=[(x,pool.submit(read_page,x['url'])) for x in chosen]
  for x,f in fs:
   try:
    page=f.result(timeout=max(0.1,page_deadline-time.monotonic()));x['content']=page['text'];x['url']=page['url'];x['read']=True
   except Exception:pass
 results=[x for x in results if x['content']]
 for i,x in enumerate(results,1):x['id']=i
 result={'query':q,'results':results,'providers':sorted({x['provider'] for x in results}),'errors':errors,'pages_read':sum(x['read'] for x in results),'publisher_count':len({urllib.parse.urlsplit(x['url']).hostname for x in results}),'elapsed_ms':int((time.monotonic()-started)*1000)}
 with _RESEARCH_LOCK:
  _RESEARCH_CACHE[cache_key]=(time.monotonic(),copy.deepcopy(result))
  while len(_RESEARCH_CACHE)>64:_RESEARCH_CACHE.popitem(last=False)
 return result
def wants_web(q,mode):
 if mode in ('offline','fast','deep'):return False
 if mode in ('web','research','developer'):return True
 if domain_target(q):return True
 if mode in ('auto','agent','quality','power'):return bool(re.search(r'https://|\b(latest|current|today|news|search|browse|look up|find online|research|verify|weather|price|documentation|recent|202[6-9])\b',q,re.I))
 return False
