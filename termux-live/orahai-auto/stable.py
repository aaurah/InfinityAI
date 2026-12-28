import server_v2 as core
import json,time,uuid,urllib.request,urllib.error,os
class Handler(core.H):
 def do_GET(self):
  if not core.legacy_authorized(self):return self.sendj({'error':'internal token required'},401)
  if self.path.rstrip('/')=='/health':
   try:
    tags=core.api('/api/tags');return self.sendj({'ok':True,'ollama':True,'models':len(tags['models']),'available_kib':core.available()})
   except Exception as e:return self.sendj({'ok':False,'error':str(e)},503)
  if self.path.rstrip('/')=='/v1/models':
   names=['orahai-auto:latest']+[x['name'] for x in core.api('/api/tags')['models']]
   return self.sendj({'object':'list','data':[{'id':n,'object':'model','created':0,'owned_by':'local'} for n in names]})
  return super().do_GET()
 def do_POST(self):
  if not core.legacy_authorized(self):return self.sendj({'error':'internal token required'},401)
  if self.path.rstrip('/')!='/v1/chat/completions':return super().do_POST()
  started=False
  try:
   n=int(self.headers.get('Content-Length',0))
   if n>12000000:return self.sendj({'error':{'message':'Request too large','type':'invalid_request_error'}},413)
   d=json.loads(self.rfile.read(n));msgs=[]
   for m in d.get('messages',[]):
    c=m.get('content','');out={'role':m.get('role','user'),'content':c}
    if isinstance(c,list):
     out['content']=' '.join(x.get('text','') for x in c if x.get('type')=='text')
     out['images']=[x['image_url']['url'].split(',',1)[1] for x in c if x.get('type')=='image_url' and x.get('image_url',{}).get('url','').startswith('data:image/')]
    msgs.append(out)
   model=d.get('model','orahai-auto:latest');stream=d.get('stream',False)
   req={'model':model,'messages':msgs,'stream':stream,'session':d.get('session')}
   upstream=urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:'+str(self.server.server_port)+'/api/chat',data=json.dumps(req).encode(),headers={'Content-Type':'application/json'}),timeout=240)
   ident='chatcmpl-'+uuid.uuid4().hex
   def obj(r,stream):
    msg=r.get('message',{});done=r.get('done',False)
    return {'id':ident,'object':'chat.completion.chunk' if stream else 'chat.completion','created':int(time.time()),'model':model,'choices':[{'index':0,('delta' if stream else 'message'):({'content':msg.get('content','')} if stream else {'role':'assistant','content':msg.get('content','')}),'finish_reason':('length' if r.get('done_reason')=='length' else 'stop') if done else None}],'selected_model':r.get('selected_model'),'agents':r.get('agents',[])}
   with upstream:
    if not stream:
     raw=upstream.read(4194305)
     if len(raw)>4194304:raise RuntimeError('Upstream response too large')
     return self.sendj(obj(json.loads(raw),False))
    self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Connection','close');self.send_header('Cache-Control','no-cache');self.end_headers();started=True
    self.wfile.write(('data: '+json.dumps({'id':ident,'object':'chat.completion.chunk','created':int(time.time()),'model':model,'choices':[{'index':0,'delta':{'role':'assistant'},'finish_reason':None}]})+'\n\n').encode());self.wfile.flush()
    for line in upstream:
     r=json.loads(line);self.wfile.write(('data: '+json.dumps(obj(r,True))+'\n\n').encode());self.wfile.flush()
    self.wfile.write(b'data: [DONE]\n\n');self.wfile.flush()
  except (BrokenPipeError,ConnectionResetError):pass
  except Exception as e:
   if not started:self.sendj({'error':{'message':str(e),'type':'server_error'}},503)
if __name__=='__main__':core.legacy_main(int(os.environ.get('ORAH_PORT','11438')),Handler)
