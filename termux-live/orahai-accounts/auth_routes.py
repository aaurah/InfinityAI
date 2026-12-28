import json,re,time,secrets,subprocess,hmac
def handle(h,p,g):
 db,digest,tokenhash,limit,ROOT,ORIGIN,AUTH=[g[k] for k in ('db','digest','tokenhash','limit','ROOT','ORIGIN','AUTH')]
 if h.headers.get('Origin')!=ORIGIN:return h.err(403,'Origin rejected')
 if not limit('auth:'+h.headers.get('CF-Connecting-IP','local')[:64],30,300):return h.err(429,'Try later')
 try:
  n=int(h.headers.get('Content-Length','0'))
  if not 0<n<=8192:return h.err(400,'Invalid request')
  d=json.loads(h.rfile.read(n));now=int(time.time())
  if p=='/account/logout':
   uid,t=h.session()
   if t:
    with db() as c:c.execute('DELETE FROM sessions WHERE token=?',(tokenhash(t),))
   return h.response(200,{'ok':True},cookie='__Host-orah_session=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0')
  if p=='/account/wallet-challenge':
   address=str(d.get('address','')).lower()
   if not re.fullmatch('0x[0-9a-f]{40}',address):return h.err(400,'Invalid wallet')
   nonce=secrets.token_hex(24)
   msg=f'OrahAI authentication\nDomain: ai.orahdex.site\nURI: {ORIGIN}\nAddress: {address}\nNonce: {nonce}\nExpires: {now+300}\nSign in only. No transaction or token approval.'
   with db() as c:
    c.execute('DELETE FROM wallet_challenges WHERE expires<=?',(now,))
    c.execute('INSERT INTO wallet_challenges VALUES(?,?,?,?)',(nonce,address,msg,now+300))
   return h.response(200,{'nonce':nonce,'message':msg})
  if p=='/account/wallet-login':
   nonce=str(d.get('nonce',''));sig=str(d.get('signature',''))
   if not re.fullmatch('0x[0-9a-fA-F]{130}',sig):return h.err(400,'Invalid signature')
   with db() as c:
    c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT address,message FROM wallet_challenges WHERE nonce=? AND expires>?',(nonce,now)).fetchone()
    c.execute('DELETE FROM wallet_challenges WHERE nonce=?',(nonce,))
   if not r:return h.err(401,'Challenge expired or used')
   v=subprocess.run(['node',str(ROOT/'wallet_verify.mjs')],input=json.dumps(dict(address=r[0],message=r[1],signature=sig)),text=True,capture_output=True,timeout=10)
   if v.returncode or v.stdout.strip()!='OK':return h.err(401,'Signature rejected')
   email=r[0]+'@wallet.invalid'
   with db() as c:
    c.execute('INSERT OR IGNORE INTO users(email,salt,digest,created) VALUES(?,?,?,?)',(email,secrets.token_bytes(16),secrets.token_bytes(32),now))
    uid=c.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()[0]
  else:
   email=str(d.get('email','')).strip().lower();pw=d.get('password','')
   if not re.fullmatch(r'[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]+',email) or email.endswith('@wallet.invalid') or not isinstance(pw,str) or not 12<=len(pw)<=128:return h.err(400,'Valid email and password of 12–128 characters required')
   if not AUTH.acquire(False):return h.err(429,'Try later')
   try:
    with db() as c:
     r=c.execute('SELECT id,salt,digest FROM users WHERE email=?',(email,)).fetchone()
     if p=='/account/signup':
      if r:return h.err(409,'Account already exists')
      salt=secrets.token_bytes(16);uid=c.execute('INSERT INTO users(email,salt,digest,created) VALUES(?,?,?,?)',(email,salt,digest(pw,salt),now)).lastrowid
     else:
      check=digest(pw,r[1] if r else bytes(16))
      if not r or not hmac.compare_digest(check,r[2]):return h.err(401,'Invalid credentials')
      uid=r[0]
   finally:AUTH.release()
  t=secrets.token_urlsafe(32)
  with db() as c:c.execute('INSERT INTO sessions VALUES(?,?,?)',(tokenhash(t),uid,now+604800))
  return h.response(200,{'ok':True},cookie='__Host-orah_session='+t+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=604800')
 except Exception:return h.err(400,'Authentication request failed')
