"""Local OCR for text images; bounded input and no external services."""
import base64, binascii, csv, io, json, pathlib, re, shutil, subprocess, tempfile, threading
LOCK=threading.BoundedSemaphore(1)
def text_request(q):
 return bool(re.search(r'\b(?:read|transcribe|extract|ocr|text|screenshot|error message|what does it say|what does this say)\b',q,re.I))
def validate(encoded,root):
 try:raw=base64.b64decode(encoded,validate=True)
 except (ValueError,binascii.Error):raise ValueError('Invalid image encoding') from None
 if not raw or len(raw)>4000000:raise ValueError('Image must be under 4 MB')
 if raw.startswith(b'\x89PNG\r\n\x1a\n'):ext='png'
 elif raw.startswith(b'\xff\xd8\xff'):ext='jpg'
 elif raw[:4]==b'RIFF' and raw[8:12]==b'WEBP':ext='webp'
 else:raise ValueError('Use a PNG, JPEG or WebP image')
 f=pathlib.Path(root)/('image.'+ext);f.write_bytes(raw)
 if not shutil.which('ffprobe'):raise ValueError('Image validator unavailable')
 r=subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file','-select_streams','v:0','-show_entries','stream=width,height','-of','json',str(f)],capture_output=True,timeout=8)
 try:
  d=json.loads(r.stdout)['streams'][0];w,h=int(d['width']),int(d['height'])
  if r.returncode or not 0<w<=12000 or not 0<h<=12000 or w*h>24000000:raise ValueError()
 except Exception:raise ValueError('Invalid image or image dimensions exceed the safe limit') from None
 return f
def reliable_text(tsv):
 # Preserve layout by line; discard low confidence detections and isolated UI glyphs.
 rows=csv.DictReader(io.StringIO(tsv),delimiter='\t')
 lines={}
 for row in rows:
  try:
   if row['level']!='5':continue
   word=row['text'].strip();conf=float(row['conf'])
   if not word or conf<45:continue
   key=tuple(row[k] for k in ('page_num','block_num','par_num','line_num'))
   lines.setdefault(key,[]).append((word,conf))
  except (KeyError,TypeError,ValueError):continue
 accepted=[]
 for words in lines.values():
  meaningful=[(w,c) for w,c in words if len(re.sub(r'\W','',w))>=2 and c>=60]
  if not meaningful:continue
  if len(meaningful)==1:
   w,c=meaningful[0]
   if len(re.sub(r'\W','',w))<3 or c<75:continue
  if sum(c for _,c in meaningful)/len(meaningful)<70:continue
  accepted.append(' '.join(w for w,c in words if len(re.sub(r'\W','',w))>=2 or (len(words)>1 and c>=80)))
 return '\n'.join(accepted)[:12000]
def inspect(images,run_ocr=True):
 if not LOCK.acquire(blocking=False):raise ValueError('Image reader busy. Retry after the current image finishes.')
 try:
  texts=[]
  for encoded in images:
   with tempfile.TemporaryDirectory(prefix='orah-image-') as td:
    f=validate(encoded,td)
    if not run_ocr:continue
    if not shutil.which('tesseract'):raise ValueError('Local OCR engine unavailable')
    # Limit decoding work and normalize grayscale/contrast for both light and dark screenshots.
    normalized=pathlib.Path(td)/'normalized.png'
    r=subprocess.run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file','-threads','1','-i',str(f),'-vf',"scale='min(2000,iw)':-2,format=gray",'-frames:v','1','-threads','1',str(normalized)],capture_output=True,timeout=12)
    source=normalized if r.returncode==0 and normalized.exists() else f
    r=subprocess.run(['tesseract',str(source),'stdout','-l','eng','--psm','11','tsv'],capture_output=True,timeout=30,env={**__import__('os').environ,'OMP_THREAD_LIMIT':'1'})
    if r.returncode:raise ValueError('Local OCR could not read this image')
    texts.append(reliable_text(r.stdout.decode(errors='replace')))
  return texts
 except subprocess.TimeoutExpired:raise ValueError('Image processing exceeded the safe time limit') from None
 finally:LOCK.release()
def vision_inputs(images):
 result=[]
 for encoded in images:
  with tempfile.TemporaryDirectory(prefix='orah-vision-') as td:
   f=validate(encoded,td)
   dest=pathlib.Path(td)/'vision.png'
   r=subprocess.run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file','-threads','1','-i',str(f),'-vf',"scale=768:768:force_original_aspect_ratio=decrease",'-frames:v','1','-threads','1',str(dest)],capture_output=True,timeout=12)
   if r.returncode or not dest.exists():raise ValueError('Could not prepare image for local vision')
   result.append(base64.b64encode(dest.read_bytes()).decode())
 return result
def format_text(texts,fallback=False):
 blocks=[('Image '+str(i+1)+':\n'+t) for i,t in enumerate(texts) if t.strip()]
 if not blocks:return 'No sufficiently reliable English text was detected. Low-confidence fragments were discarded. A photo may require a vision model. Try a sharper screenshot or retry when more RAM is available.'
 prefix='Vision model unavailable; local OCR fallback extracted the following text.' if fallback else 'Local OCR — extracted text:'
 return prefix+'\n\n'+'\n\n'.join(blocks)+'\n\nLow-confidence fragments were discarded. OCR may still misread small or blurred text. This is transcription, not visual interpretation.'
