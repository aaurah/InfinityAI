"""Codebase zip audit tests: indexing, redaction, guards, retrieval.
Run: python3 tests/test_zip_codebase_audit.py"""
import io, sys, tarfile, tempfile, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'termux-live/orahai-accounts'))
import attachments as A

tmp = tempfile.mkdtemp(prefix='zip-audit-test-')
A.STORE = Path(tmp) / 'store'; A.DB = Path(tmp) / 'attachments.db'

passed = failed = 0
def check(name, cond, extra=''):
    global passed, failed
    if cond: passed += 1; print('ok  ', name)
    else: failed += 1; print('FAIL', name, extra)

def make_zip(members, symlink=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items(): z.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.create_system = 3
            info.external_attr = 0o120777 << 16
            z.writestr(info, '/etc/passwd')
    return buf.getvalue()

# Repo-like zip: >200 entries (old cap rejected OrahDEX.zip outright)
members = {f'src/mod{i}.ts': f'export const x{i} = {i};\n' for i in range(400)}
members.update({
    'package.json': '{"name":"orahdex","dependencies":{"express":"^4"}}',
    'src/auth/session.ts': 'const api_key = "supersecretvalue123";\nexport function login(){ return eval(userInput); }\n',
    'contracts/Escrow.sol': 'contract E { function f() public { require(tx.origin == owner); } }\n',
    'src/wallet/approve.ts': 'await token.approve(spender, MaxUint256);\n',
    '.env': 'ETH_RPC_URL=https://x.example/secretkey\nRELAYER_KEY=0xdeadbeefcafe\n',
    'node_modules/evil/index.js': 'eval(pwned)\n',
    'pnpm-lock.yaml': 'lockfileVersion: 9\n',
    '../evil.ts': 'pwned traversal\n',
    'inner.zip': 'PK\x03\x04 nested',
    'README.md': '# OrahDEX\nDecentralised exchange.\n',
})
raw = make_zip(members, symlink='src/link.ts')
st, text, note = A.extract(raw, 'OrahDEX.zip', 'zip', 20000, 'owner')
check('repo zip indexed not rejected', st == 'extracted' and text.startswith('CODEBASE INDEX'), note)
check('note says codebase + audit prompt', 'codebase indexed' in note and 'audit this codebase' in note, note)
check('400+ entries counted', 'entries' in text and 'code files read' in text)
check('auth file indexed with line numbers', '@@FILE src/auth/session.ts@@' in text and '2: export function login' in text)
check('secret value redacted', 'supersecretvalue123' not in text and '[REDACTED]' in text)
check('.env keys only, values gone', 'ETH_RPC_URL=[REDACTED]' in text and 'secretkey' not in text
      and 'deadbeefcafe' not in text)
check('node_modules skipped', 'evil/index.js' not in text.split('@@FILE')[1] if '@@FILE' in text else True)
check('traversal skipped', 'pwned traversal' not in text)
check('symlink skipped', 'symlink=1' in text)
check('scan finds eval with file:line', 'dynamic code execution' in text and 'src/auth/session.ts:2' in text)
check('scan finds tx.origin', 'tx.origin' in text and 'contracts/Escrow.sol:1' in text)
check('scan finds unlimited approval', 'unlimited token approval' in text)
check('manifest listed', 'package.json' in text)
check('not executed disclaimer', 'NOT executed' in text)

# store + context retrieval
code, p = A.store_upload(raw, 'OrahDEX.zip', 'owner', 'owner:1')
check('upload stored', code == 201 and p['status'] == 'extracted', str(p))
ctx = A.context_for([p['id']], 'owner:1', 'owner', 'audit this codebase for security')
check('audit context structure', 'CODEBASE AUDIT MODE' in ctx and 'Verdict' in ctx
      and 'file:line evidence' in ctx and 'not proof' in ctx)
check('context within cap', len(ctx) <= A.CONTEXT_CAP + 500, str(len(ctx)))
check('context has scan + chunks', 'STATIC RISK SCAN' in ctx and '@@FILE' in ctx)
check('context no secrets', 'supersecretvalue123' not in ctx and 'deadbeefcafe' not in ctx)
ctx2 = A.context_for([p['id']], 'owner:1', 'owner', 'how does escrow contract work')
check('keyword retrieval pulls escrow chunk', 'Escrow.sol' in ctx2)
check('ownership enforced', A.context_for([p['id']], 'owner:2', 'owner', 'audit') is None)

# zip bomb entry skipped, rest still indexed; huge entry count rejected
bomb = make_zip({'big.txt': b'A' * (5 * 1024**2), 'a.py': 'x=1\n', 'b.py': 'y=2\n', 'c.py': 'z=3\n'})
st, text, note = A.extract(bomb, 'b.zip', 'zip', 20000, 'guest')
check('bomb entry skipped not extracted', 'AAAA' not in text and 'zip-bomb-ratio=1' in text, note)
many = make_zip({f'f{i}.txt': 'x' for i in range(A.ARCHIVE_MAX_ENTRIES + 1)})
st, text, note = A.extract(many, 'many.zip', 'zip', 20000, 'guest')
check('entry flood rejected', st == 'failed' and 'Too many entries' in note, note)

# generic (non-code) zip still works
plain = make_zip({'notes.txt': 'inside zip text', 'list.csv': 'a,b\n1,2\n'})
st, text, note = A.extract(plain, 'a.zip', 'zip', 20000, 'guest')
check('plain zip listing+text', st == 'extracted' and 'inside zip text' in text)

# tar codebase
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode='w') as t:
    for name, data in {'app/main.py': 'import os\nos.system(cmd)\n',
                       'app/auth.py': 'def check(): pass\n',
                       'app/db.py': 'q = "SELECT * FROM u WHERE id=" + uid\n'}.items():
        info = tarfile.TarInfo(name); info.size = len(data)
        t.addfile(info, io.BytesIO(data.encode()))
st, text, note = A.extract(buf.getvalue(), 'repo.tar', 'tar', 20000, 'account')
check('tar codebase indexed', text.startswith('CODEBASE INDEX'), note)
check('tar scan shell + sql leads', 'shell command execution' in text and 'SQL built' in text)

# redact_secrets units
check('bearer redacted', 'abc123' not in A.redact_secrets('Authorization: Bearer abc123def456ghi789'))
check('pem redacted', 'MIIB' not in A.redact_secrets(
    '-----BEGIN PRIVATE KEY-----\nMIIBsecret\n-----END PRIVATE KEY-----'))
check('url creds redacted', 'hunter2' not in A.redact_secrets('postgres://user:hunter2@host/db'))

print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
