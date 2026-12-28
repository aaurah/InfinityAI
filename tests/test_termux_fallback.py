import io, json, sys, tempfile, threading, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'termux-live/orahai-auto/pwa-v4'))
import hybrid_router as hr

REMOTE='http://primary.test'
class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self,*a): self.close()

def sse(text):
    return Resp(b'data: '+json.dumps({'choices':[{'delta':{'content':text},'finish_reason':None}]}).encode()+b'\n\ndata: [DONE]\n\n')
def local_sse(text):
    return Resp(json.dumps({'message':{'content':text},'done':True}).encode()+b'\n')

class Fake:
    def __init__(self, primary='off', local_models=('qwen2.5:0.5b',)):
        self.primary=primary; self.local_models=local_models
        self.primary_calls=0; self.local_calls=0; self.local_prompts=[]
    def __call__(self,url,data=None,headers=None,timeout=10):
        if url.startswith(REMOTE):
            self.primary_calls+=1
            if url.endswith('/v1/models'):
                if self.primary=='off': raise ConnectionError('off')
                return Resp(json.dumps({'data':[{'id':'big-model'}]}).encode())
            if self.primary=='off': raise ConnectionError('off')
            if self.primary=='500': raise RuntimeError('HTTP 500')
            if self.primary=='empty-stream': return Resp(b'data: [DONE]\n\n')
            if self.primary=='error-stream':
                return Resp(b'data: '+json.dumps({'error':'boom'}).encode()+b'\n\n')
            return sse('primary answer')
        if url.endswith('/api/tags'):
            return Resp(json.dumps({'models':[{'name':m} for m in self.local_models]}).encode())
        if url.endswith('/api/ps'):
            return Resp(json.dumps({'models':[]}).encode())
        if url.endswith('/api/chat'):
            self.local_calls+=1; self.local_prompts.append(data)
            time.sleep(0.05)
            return local_sse('inbuilt answer')
        raise AssertionError(url)

class FallbackTest(unittest.TestCase):
    def setUp(self):
        hr._cache=None; hr._primary_down_until=0
        self._mem=hr.memory_snapshot; hr.memory_snapshot=lambda: {'MemAvailable':8*1024*1024,'SwapTotal':1024*1024,'SwapFree':1024*1024}
        self.tmp=tempfile.TemporaryDirectory(); self.lock=str(Path(self.tmp.name)/'inference.lock')
    def tearDown(self):
        hr.memory_snapshot=self._mem; hr._cache=None; hr._primary_down_until=0; self.tmp.cleanup()
    def chat(self,fake,selected='auto',prompt=None):
        prompt=prompt or [{'role':'user','content':'hi'}]
        with hr.open_chat(fake,REMOTE,selected,prompt,128,True,self.lock) as (up,model,local):
            return up.read().decode(),model,local
    def test_primary_off_uses_inbuilt(self):
        out,model,local=self.chat(Fake('off'))
        self.assertIn('inbuilt answer',out); self.assertTrue(local)
    def test_primary_500_and_empty_stream_fall_back_no_duplicate(self):
        for mode in ('500','empty-stream','error-stream'):
            hr._cache=None; hr._primary_down_until=0
            out,model,local=self.chat(Fake(mode))
            self.assertIn('inbuilt answer',out); self.assertNotIn('primary answer',out)
    def test_circuit_breaker_skips_dead_primary_then_recovers(self):
        fake=Fake('off'); self.chat(fake); calls=fake.primary_calls
        self.chat(fake)
        self.assertEqual(fake.primary_calls,calls)  # breaker: no new probe
        hr._primary_down_until=0; hr._cache=None; fake.primary='on'
        out,model,local=self.chat(fake)
        self.assertIn('primary answer',out); self.assertFalse(local)
    def test_long_attachment_prompt_truncated_not_rejected(self):
        prompt=[{'role':'system','content':'sys '*500},
                {'role':'system','content':'ATTACHMENT '+'x'*20000},
                {'role':'user','content':'audit this'}]
        fake=Fake('off'); out,model,local=self.chat(fake,prompt=prompt)
        sent=fake.local_prompts[0]['messages']
        self.assertLessEqual(sum(len(m['content']) for m in sent),3600)
        self.assertIn('audit this',sent[-1]['content'])
    def test_best_installed_local_model_preferred(self):
        fake=Fake('off',('qwen2.5:0.5b','qwen2.5:1.5b'))
        out,model,local=self.chat(fake)
        self.assertEqual(model,'android:qwen2.5:1.5b')
        self.assertEqual(fake.local_prompts[0]['model'],'qwen2.5:1.5b')
    def test_parallel_fallback_two_users(self):
        fake=Fake('off'); results=[]
        def run(): results.append(self.chat(fake)[0])
        ts=[threading.Thread(target=run) for _ in range(2)]
        [t.start() for t in ts]; [t.join(5) for t in ts]
        self.assertEqual(len(results),2)
        self.assertTrue(all('inbuilt answer' in r for r in results))
    def test_legacy_selected_model_dead_end_avoided(self):
        out,model,local=self.chat(Fake('off'),selected='big-model')
        self.assertIn('inbuilt answer',out)

if __name__=='__main__': unittest.main()
