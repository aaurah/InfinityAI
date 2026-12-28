import base64, concurrent.futures, json, re, urllib.request, xml.etree.ElementTree as ET
from pathlib import Path
# Brand marks from Simple Icons, pinned release; no external calls from the PWA.
brands={'github':('github','#f5f5f5'),'termux':('termux','#e5e7eb'),'cloudflare':('cloudflare','#f48120'),'gmail':('gmail','#ea4335'),'calendar':('googlecalendar','#4285f4'),'drive':('googledrive','#34a853'),'slack':('slack','#e01e5a'),'notion':('notion','#f5f5f5'),'figma':('figma','#a259ff'),'supabase':('supabase','#3ecf8e'),'maps':('googlemaps','#34a853'),'outlook':('microsoftoutlook','#0078d4'),'onedrive':('microsoftonedrive','#38a7f5'),'teams':('microsoftteams','#9693ed')}
def brand(pair):
 key,(slug,color)=pair
 try:
  url='https://raw.githubusercontent.com/simple-icons/simple-icons/16.40.0/icons/'+slug+'.svg'
  with urllib.request.urlopen(url,timeout=7) as r:raw=r.read(50000)
  root=ET.fromstring(raw)
  assert root.attrib.get('viewBox')=='0 0 24 24'
  paths=[x.attrib['d'] for x in root if x.tag.endswith('}path')]
  assert paths and all(re.fullmatch(r'[MmZzLlHhVvCcSsQqTtAaEe0-9.,+\-\s]+',d) for d in paths)
  return key,''.join('<path fill="'+color+'" d="'+d+'"/>' for d in paths)
 except Exception:return key,None
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as p: found=dict(p.map(brand,brands.items()))
def line(d):return '<path d="'+d+'" fill="none" stroke="white" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
def doc(color,letter):
 return '<path fill="'+color+'" d="M4 2h10l6 6v14H4z"/><path fill="#ffffff66" d="M14 2v6h6z"/><text x="12" y="17" text-anchor="middle" font-family="sans-serif" font-size="9" font-weight="bold" fill="white">'+letter+'</text>'
def tile(c,d):return '<rect x="1" y="1" width="22" height="22" rx="5" fill="'+c+'"/>'+line(d)
terminal=tile('#24272c','M5 7l5 5-5 5m7 0h7')
github=found['github'] or tile('#323944','M8 7l-5 5 5 5m8-10 5 5-5 5')
cloud=found['cloudflare'] or tile('#e67e22','M5 17h14a4 4 0 0 0 0-8 7 7 0 0 0-13-1 4.5 4.5 0 0 0-1 9')
icons={'termux':found['termux'] or terminal,'remote':tile('#385774','M6 18L18 6M9 6h9v9'),'cloudflare':cloud,'cfdocs':cloud,'pdf':doc('#e34d4d','PDF'),'word':doc('#2866c7','W'),'excel':doc('#16854e','X'),'slides':doc('#df7134','P'),'web':tile('#2679c7','M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M3 12h18M12 3c-5 5-5 13 0 18m0-18c5 5 5 13 0 18'),'research':tile('#645bd4','M3 9l9-5 9 5-9 5-9-5m4 3v5l5 3 5-3v-5'),'developer':github,'agent':tile('#247f6c','M5 10h14v9H5zM12 5v5m-3 4h.1m6 0h.1M3 14H1m20 0h2'),'voice':tile('#a048a8','M4 10v4m4-7v10m4-14v18m4-14v10m4-7v4'),'vision':tile('#5367b8','M3 12s4-6 9-6 9 6 9 6-4 6-9 6-9-6-9-6m9-3a3 3 0 1 0 0 6 3 3 0 0 0 0-6'),'build':tile('#4970a4','M8 6l-5 6 5 6m8-12 5 6-5 6m-3-14l-2 16'),'3d':tile('#8256b9','M12 3l8 5v8l-8 5-8-5V8zM4 8l8 5 8-5m-8 5v8'),'worldbank':tile('#167fba','M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M3 12h18M12 3c-5 5-5 13 0 18m0-18c5 5 5 13 0 18'),'market':tile('#16865c','M4 19V5m0 14h16M7 15l5-5 3 2 5-6'),'legal':tile('#a76b39','M12 4v16m-5 0h10M4 8h16M6 8l-3 7h6L6 8m12 0l-3 7h6l-3-7'),'notes':doc('#8a65c8','M'),'csv':doc('#16854e','CSV'),'imagegen':tile('#aa58ce','M4 20l12-12m-3-3l3 3 3-3m-1 9v5m-2.5-2.5h5M5 4v5M2.5 6.5h5'),'tripo':tile('#8058bd','M12 3l8 5v8l-8 5-8-5V8zM4 8l8 5 8-5m-8 5v8'),'swarm':tile('#387eaa','M12 5v7M5 19v-4l7-3 7 3v4M4 19h2m12 0h2M10 5h4'),'pluginbuilder':tile('#397bc5','M9 3v5m6-5v5M6 8h12v4a6 6 0 0 1-12 0zm6 10v4')}
for k in ('github','github-cli','github-list','github-website'):icons[k]=github
for k,(slug,c) in brands.items():
 if k not in icons:icons[k]=found[k] or tile(c,'M5 6h14v12H5zM5 7l7 6 7-6' if k in ('gmail','outlook') else 'M7 7h10v10H7zM4 12h16M12 4v16')
def uri(body):return 'data:image/svg+xml;base64,'+base64.b64encode(('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'+body+'</svg>').encode()).decode()
p=Path('studio.js');s=p.read_text()
ids=re.findall(r"^\s*\['([^']+)',",s[s.index('const plugins=['):s.index('const defaultInstalled')],re.M)
missing=set(ids)-icons.keys()
assert not missing,missing
marker='// Local raster logos:'
assert marker in s
s=s.replace(marker,'// Bundled safe SVG paths; custom uploads remain raster-only.\nconst DEFAULT_PLUGIN_LOGOS='+json.dumps({k:uri(icons[k]) for k in ids},separators=(',',':'))+';\n'+marker)
s=s.replace("function displayLogo(el,logo,fallback='✳'){","function displayLogo(el,logo,fallback='✳',pluginId=''){")
s=s.replace(" if(validLogo(logo)){let img=document.createElement('img');img.src=logo;"," const src=validLogo(logo)?logo:DEFAULT_PLUGIN_LOGOS[pluginId];\n if(src){let img=document.createElement('img');img.src=src;")
s=s.replace("displayLogo(glyph,pluginLogos[p[0]],p[1]);","displayLogo(glyph,pluginLogos[p[0]],p[1],p[0]);")
s=s.replace("displayLogo(by('pluginLogoPreview'),editLogo,p[1]);","displayLogo(by('pluginLogoPreview'),editLogo,p[1],p[0]);")
s=s.replace("plugins.find(p=>p[0]===editLogoId)?.[1]||'✳');","plugins.find(p=>p[0]===editLogoId)?.[1]||'✳',editLogoId);")
p.write_text(s)
Path('plugin-icon-sources.json').write_text(json.dumps({'source':'https://github.com/simple-icons/simple-icons/tree/16.40.0/icons','brand_icons_retrieved':[k for k,v in found.items() if v],'fallback_icons':[k for k,v in found.items() if not v],'catalogue_count':len(ids),'notes':'Other icons are local illustrative designs; trademarks belong to their owners.'},indent=2))
print('Catalogue logos:',len(ids),'Brand marks:',[k for k,v in found.items() if v],'Fallbacks:',[k for k,v in found.items() if not v],flush=True)
