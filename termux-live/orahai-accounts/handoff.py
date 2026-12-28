import json,time,secrets,re,subprocess
def handle(h,p,g):
 db,limit,ROOT,ORIGIN,tokenhash=[g[k] for k in ('db','limit','ROOT','ORIGIN','tokenhash')]
 if h.headers.get('Origin')!=ORIGIN:return h.err(403,'Origin rejected')
 if not limit('handoff:'+p+':'+h.headers.get('CF-Connecting-IP','local')[:64],180 if p.endswith('claim') else 20,300):return h.err(429,'Try later')
 try:
  n=int(h.headers.get('Content-Length','0'))
  if not 0<n<=8192:return h.err(400,'Invalid request')
  d=json.loads(h.rfile.read(n));now=int(time.time())
  with db() as c:
   c.execute('CREATE TABLE IF NOT EXISTS handoffs(id TEXT PRIMARY KEY,claim TEXT,expires INTEGER,address TEXT,message TEXT,uid INTEGER)')
   c.execute('DELETE FROM handoffs WHERE expires<=?',(now,))
   if p.endswith('start'):
    i=secrets.token_urlsafe(24);k=secrets.token_urlsafe(32)
    c.execute('INSERT INTO handoffs VALUES(?,?,?,NULL,NULL,NULL)',(i,tokenhash(k),now+300))
    return h.response(200,{'id':i,'claim':k})
   i=str(d.get('id',''))
   c.execute('BEGIN IMMEDIATE') if not c.in_transaction else None
   r=c.execute('SELECT claim,address,message,uid FROM handoffs WHERE id=?',(i,)).fetchone()
   if not r:return h.err(410,'Connection expired')
   if p.endswith('claim'):
    if not secrets.compare_digest(r[0],tokenhash(str(d.get('claim','')))):return h.err(403,'Invalid session')
    if r[3] is None:return h.response(200,{'pending':True})
    t=secrets.token_urlsafe(32)
    c.execute('INSERT INTO sessions VALUES(?,?,?)',(tokenhash(t),r[3],now+604800));c.execute('DELETE FROM handoffs WHERE id=?',(i,))
    return h.response(200,{'ok':True},cookie='__Host-orah_session='+t+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=604800')
   if r[3] is not None:return h.err(409,'Already approved')
   if p.endswith('challenge'):
    a=str(d.get('address','')).lower()
    if not re.fullmatch('0x[0-9a-f]{40}',a):return h.err(400,'Invalid address')
    msg=f'OrahAI login to requesting browser\nDomain: ai.orahdex.site\nAddress: {a}\nSession: {i}\nNonce: {secrets.token_hex(24)}\nOnly approve a connection you initiated. No transaction.'
    c.execute('UPDATE handoffs SET address=?,message=? WHERE id=?',(a,msg,i))
    return h.response(200,{'message':msg})
   sig=str(d.get('signature',''))
   if not r[1] or not re.fullmatch('0x[0-9a-fA-F]{130}',sig):return h.err(400,'Invalid signature')
   v=subprocess.run(['node',str(ROOT/'wallet_verify.mjs')],input=json.dumps(dict(address=r[1],message=r[2],signature=sig)),text=True,capture_output=True,timeout=10)
   if v.returncode or v.stdout.strip()!='OK':return h.err(401,'Signature rejected')
   email=r[1]+'@wallet.invalid'
   c.execute('INSERT OR IGNORE INTO users(email,salt,digest,created) VALUES(?,?,?,?)',(email,secrets.token_bytes(16),secrets.token_bytes(32),now))
   uid=c.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()[0]
   c.execute('UPDATE handoffs SET uid=?,message=NULL WHERE id=?',(uid,i))
   return h.response(200,{'ok':True})
 except Exception:return h.err(400,'Connection failed')
