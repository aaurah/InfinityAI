import io, json, sys, tempfile, threading, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'termux-live/orahai-auto/pwa-v4'))
import hybrid_router as hr
REMOTE='http://primary.test'; MIB=1024*1024
def mem(avail_mib, swap_free_mib=512):
    return {'MemAvailable':avail_mib*1024,'SwapTotal':2048*1024,'SwapFree':swap_free_mib*1024}
class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self,*a): self.close()
class Fake:
    def __init__(self, models, delay=0):
        self.models=models; self.delay=delay; self.local_prompts=[]
    def __call__(self,url,data=None,headers=None,timeout=10):
        if url.startswith(REMOTE): raise ConnectionError('off')
        if url.endswith('/api/tags'):
            return Resp(json.dumps({'models':[{'name':n,'size':sz} for n,sz in self.models]}).encode())
        if url.endswith('/api/ps'):
            return Resp(json.dumps({'models':[]}).encode())
        if url.endswith('/api/chat'):
            self.local_prompts.append(data); time.sleep(self.delay)
            return Resp(json.dumps({'message':{'content':'inbuilt answer'},'done':True}).encode()+b'\n')
        raise AssertionError(url)
class MemoryGuardTest(unittest.TestCase):
    def setUp(self):
        hr._cache=None; hr._primary_down_until=0; self._snap=hr.memory_snapshot
        self.tmp=tempfile.TemporaryDirectory(); self.lock=str(Path(self.tmp.name)/'inference.lock')
    def tearDown(self):
        hr.memory_snapshot=self._snap; hr._cache=None; hr._primary_down_until=0; self.tmp.cleanup()
    def chat(self,fake):
        with hr.open_chat(fake,REMOTE,'auto',[{'role':'user','content':'hi'}],128,True,self.lock) as (up,model,local):
            return up.read().decode(),model,local
    def test_live_case_05b_runs_single_slot_at_16gib_heavy_swap(self):
        plan=hr.model_plan('qwen2.5:0.5b',398*MIB,mem(1638,16))
        self.assertEqual(plan['slots'],1); self.assertLessEqual(plan['required_mib'],1638)
    def test_ample_memory_two_slots(self):
        self.assertEqual(hr.model_plan('qwen2.5:0.5b',398*MIB,mem(4096))['slots'],2)
    def test_big_model_blocked_and_downgrades_to_small_installed(self):
        self.assertEqual(hr.model_plan('qwen2.5:3b',1900*MIB,mem(1638))['slots'],0)
        hr.memory_snapshot=lambda: mem(1638,16)
        fake=Fake([('qwen2.5:3b',1900*MIB),('qwen2.5:0.5b',398*MIB)])
        state=hr.discover(fake,REMOTE,force=True)
        self.assertTrue(state['android_ready']); self.assertEqual(state['android_model'],'qwen2.5:0.5b')
        self.assertEqual(state['android_slots'],1)
        self.assertEqual(state['android_memory_available_mib'],1638)
        out,model,local=self.chat(fake)
        self.assertIn('inbuilt answer',out); self.assertEqual(model,'android:qwen2.5:0.5b')
    def test_critically_low_memory_still_paused(self):
        hr.memory_snapshot=lambda: mem(400)
        fake=Fake([('qwen2.5:0.5b',398*MIB)])
        state=hr.discover(fake,REMOTE,force=True)
        self.assertFalse(state['android_ready']); self.assertEqual(state['android_slots'],0)
        with self.assertRaises(hr.RouteError): self.chat(fake)
    def test_resident_model_not_double_counted(self):
        self.assertEqual(hr.model_plan('qwen2.5:0.5b',398*MIB,mem(900),loaded=False)['slots'],0)
        self.assertGreaterEqual(hr.model_plan('qwen2.5:0.5b',398*MIB,mem(900),loaded=True)['slots'],1)
    def test_low_memory_second_user_busy_not_unavailable(self):
        hr.memory_snapshot=lambda: mem(1638,16)
        fake=Fake([('qwen2.5:0.5b',398*MIB)],delay=0.4); results=[]
        def run():
            try: results.append(('ok',self.chat(fake)[0]))
            except hr.RouteError as e: results.append((e.status,str(e)))
        ts=[threading.Thread(target=run) for _ in range(2)]
        [t.start() for t in ts]; [t.join(5) for t in ts]
        self.assertEqual(sorted(str(r[0]) for r in results),['429','ok'])
if __name__=='__main__': unittest.main()
