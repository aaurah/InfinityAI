"""Quality-first scheduling with bounded waits and conservative memory admission."""
import time, threading
MIB=1024**2
RESERVE=1536*MIB
QUEUE=threading.BoundedSemaphore(4)
def snapshot():
 values={}
 for line in open('/proc/meminfo'):
  k,_,v=line.partition(':')
  if k in ('MemTotal','MemAvailable','SwapTotal','SwapFree'):values[k]=int(v.split()[0])*1024
 return values
def required(size,loaded=False):
 # Smaller context reduces KV allocation. Estimates are not a guarantee.
 return RESERVE if loaded else RESERVE+int(size*1.20)+512*MIB
def fits(size,loaded,active,mem):
 return mem>=required(size,loaded) and (loaded or not active)
def select(names,registry,active,mem):
 for n in names:
  if n in registry and fits(registry[n]['size'],n in active,active,mem):return n,n in active
 return None
def wait_select(names,registry_fn,active_fn,mem_fn,notify,wait=20,prefer_first=False):
 deadline=time.monotonic()+wait
 while True:
  tags=registry_fn();active=active_fn();mem=mem_fn()
  eligible=[n for n in names if n in tags]
  if not eligible:return None
  result=select(eligible,tags,active,mem)
  remaining=max(0,deadline-time.monotonic())
  if result and (not prefer_first or result[0]==eligible[0] or remaining<=0):return result
  if remaining<=0:return result
  notify('Waiting for memory / model availability · '+str(int(mem/MIB))+' MiB available · '+str(int(remaining+0.99))+'s remaining',eligible[0])
  time.sleep(min(5,remaining))
