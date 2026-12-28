import base64,csv,io,json,pathlib,re,subprocess,sys,zipfile,xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'studio-deps/python'))
from pypdf import PdfReader
from openpyxl import Workbook,load_workbook
MAX_UPLOAD=4*1024*1024
def guard_zip(raw):
 with zipfile.ZipFile(io.BytesIO(raw)) as z:
  if len(z.infolist())>500 or sum(x.file_size for x in z.infolist())>20*1024*1024:raise ValueError('Archive exceeds safe extraction limits')
def extract_file(name,encoded):
 raw=base64.b64decode(encoded,validate=True)
 if not raw or len(raw)>MAX_UPLOAD:raise ValueError('Maximum file size is 4 MB')
 ext=pathlib.Path(name).suffix.lower()
 if ext=='.pdf':
  r=PdfReader(io.BytesIO(raw),strict=False)
  if r.is_encrypted:raise ValueError('Encrypted PDFs are not supported')
  if len(r.pages)>50:raise ValueError('Maximum 50 PDF pages')
  text='\n'.join((p.extract_text() or '')[:3000] for p in r.pages)
 elif ext=='.docx':
  guard_zip(raw)
  with zipfile.ZipFile(io.BytesIO(raw)) as z:
   root=ET.fromstring(z.read('word/document.xml'))
   ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
   text='\n'.join(''.join(t.text or '' for t in p.findall('.//w:t',ns)) for p in root.findall('.//w:p',ns))
 elif ext=='.xlsx':
  guard_zip(raw);wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
  chunks=[]
  try:
   for ws in wb.worksheets[:5]:
    chunks.append('Sheet: '+ws.title)
    for row in ws.iter_rows(max_row=100,max_col=30,values_only=True):
     chunks.append('\t'.join(str(x or '')[:200] for x in row))
  finally:wb.close()
  text='\n'.join(chunks)
 else:
  if ext not in ('.txt','.md','.csv','.json','.log','.py','.js','.html','.css','.yaml','.yml'):raise ValueError('Unsupported file type')
  text=raw.decode('utf-8','replace')
 if not text.strip():raise ValueError('No text extracted; scanned PDF OCR is not available')
 return text[:18000]
def export_file(fmt,title,text):
 if fmt not in ('docx','pdf','pptx','xlsx','csv','md','html','obj'):raise ValueError('Unsupported output')
 if not isinstance(text,str) or len(text)>50000:raise ValueError('Export text exceeds 50,000 characters')
 title=str(title or 'OrahAI document')[:100]
 if fmt in ('docx','pdf','pptx'):
  r=subprocess.run(['node',str(ROOT/'studio_export.cjs')],input=json.dumps({'format':fmt,'title':title,'text':text}).encode(),capture_output=True,timeout=30,check=True)
  raw=r.stdout
  if not raw or len(raw)>12*1024*1024:raise ValueError('Invalid export')
  mime={'docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','pptx':'application/vnd.openxmlformats-officedocument.presentationml.presentation','pdf':'application/pdf'}[fmt]
 elif fmt in ('xlsx','csv'):
  try:rows=list(csv.reader(io.StringIO(text)))[:500]
  except csv.Error:raise ValueError('Invalid CSV')
  rows=[[("'"+c if c.startswith(('=','+','-','@','\t','\r')) else c)[:10000] for c in row[:50]] for row in rows]
  if fmt=='xlsx':
   w=Workbook();ws=w.active;ws.title='OrahAI'
   for row in rows:ws.append(row)
   ws.freeze_panes='A2'
   o=io.BytesIO();w.save(o);raw=o.getvalue();mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
  else:
   o=io.StringIO();csv.writer(o).writerows(rows);raw=o.getvalue().encode();mime='text/csv'
 elif fmt=='obj':
  # Simple deterministic cube mesh, not a neural text-to-3D model.
  try:size=float(text.strip() or '1')
  except ValueError:raise ValueError('Enter a cube size between 0.1 and 100')
  if not .1<=size<=100:raise ValueError('Enter a cube size between 0.1 and 100')
  h=size/2
  vs=[(-h,-h,-h),(h,-h,-h),(h,h,-h),(-h,h,-h),(-h,-h,h),(h,-h,h),(h,h,h),(-h,h,h)]
  raw=('# OrahAI parametric cube\n'+'\n'.join('v %s %s %s'%v for v in vs)+'\nf 1 4 3 2\nf 5 6 7 8\nf 1 2 6 5\nf 2 3 7 6\nf 3 4 8 7\nf 4 1 5 8\n').encode();mime='text/plain'
 else:
  raw=text.encode();mime='text/plain' if fmt=='md' else 'text/html'
 return {'name':'orahai-export.'+fmt,'mime':mime,'data':base64.b64encode(raw).decode()}
