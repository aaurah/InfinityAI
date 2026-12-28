"""All-format attachment tests: extraction, guards, ownership, limits.
Run: python3 tests/test_attachments.py  (stdlib only, no server needed)"""
import io, json, os, sys, tempfile, zipfile, zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'termux-live/orahai-accounts'))
import attachments as A

# isolate storage/db in a temp dir
tmp = tempfile.mkdtemp(prefix='att-test-')
A.STORE = Path(tmp) / 'store'; A.DB = Path(tmp) / 'attachments.db'

passed = failed = 0
def check(name, cond, extra=''):
    global passed, failed
    if cond: passed += 1; print('ok  ', name)
    else: failed += 1; print('FAIL', name, extra)

def make_zip(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items(): z.writestr(name, data)
    return buf.getvalue()

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
docx = make_zip({'word/document.xml':
    f'<w:document {NS}><w:body><w:p><w:r><w:t>Hello Word doc</w:t></w:r></w:p>'
    f'<w:p><w:r><w:t>Second para</w:t></w:r></w:p></w:body></w:document>'})
xlsx = make_zip({
    'xl/workbook.xml': '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                       '<sheets><sheet name="Sales" r:id="rId1"/></sheets></workbook>',
    'xl/_rels/workbook.xml.rels': '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
    'xl/sharedStrings.xml': '<sst><si><t>Product</t></si><si><t>Apples</t></si></sst>',
    'xl/worksheets/sheet1.xml': '<worksheet><sheetData>'
        '<row><c t="s"><v>0</v></c><c><v>Qty</v></c></row>'
        '<row><c t="s"><v>1</v></c><c><v>42</v></c></row></sheetData></worksheet>'})
pptx = make_zip({'ppt/slides/slide1.xml':
    '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><p:cSld><a:p><a:r><a:t>Slide title</a:t></a:r></a:p></p:cSld></p:sld>'})
pdf_stream = zlib.compress(b'BT (Hello PDF world) Tj ET')
pdf = (b'%%PDF-1.4\n1 0 obj<</Length %d/Filter/FlateDecode>>stream\n' % len(pdf_stream)
       + pdf_stream + b'\nendstream endobj\n%%EOF')
scanned_pdf = b'%PDF-1.4\n1 0 obj<</Type/Page>>endobj\n%%EOF'

for name, raw, kind, needle in [
    ('a.docx', docx, 'docx', 'Hello Word doc'),
    ('a.xlsx', xlsx, 'xlsx', 'Apples'),
    ('a.pptx', pptx, 'pptx', 'Slide title'),
    ('a.pdf', pdf, 'pdf', 'Hello PDF world'),
    ('a.csv', b'name,qty\nApples,42\n', 'text', 'Apples | 42'),
    ('a.json', b'{"k": [1,2]}', 'text', '"k"'),
    ('a.py', b'print("hi")\n', 'text', 'print'),
    ('a.html', b'<html><script>alert(1)</script><p>Visible text</p></html>', 'html', 'Visible text'),
    ('a.rtf', b'{\\rtf1 Hello RTF}', 'rtf', 'Hello RTF'),
    ('a.eml', b'From: x@y.z\r\nSubject: Hi there\r\nContent-Type: text/plain\r\n\r\nBody text here\r\n', 'eml', 'Body text here'),
]:
    k, _ = A.sniff(raw, name)
    st, text, note = A.extract(raw, name, k, 20000)
    check(f'{name} sniff={kind}', k == kind, k)
    check(f'{name} extracted', st == 'extracted' and needle in text, f'{st} {text[:80]}')

st, text, note = A.extract(scanned_pdf, 's.pdf', 'pdf', 20000)
check('scanned pdf honest preview-only', st == 'preview-only' and 'no text layer' in note)

# html script stripped
st, text, _ = A.extract(b'<script>alert(1)</script><p>ok</p>', 'x.html', 'html', 20000)
check('html script stripped', 'alert' not in text and 'ok' in text)

# svg sanitisation
svg = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><script>alert(2)</script><text>Label</text></svg>'
clean = A.sanitize_svg(svg).decode()
check('svg script/onload removed', 'alert' not in clean and 'Label' in clean)
st, text, _ = A.extract(svg, 'x.svg', 'svg', 20000)
check('svg label extracted', 'Label' in text)

# zip with text inside + traversal entry
z = make_zip({'notes.txt': 'inside zip text', '../evil.txt': 'pwned', '/abs.txt': 'pwned2'})
st, text, note = A.extract(z, 'a.zip', 'zip', 20000)
check('zip inner text extracted', 'inside zip text' in text)
check('zip traversal skipped', 'pwned' not in text and 'unsafe-path' in text)

# zip bomb guard: high-ratio entry skipped, never decompressed into context
bomb = make_zip({'big.txt': b'A' * (5 * 1024**2)})
st, text, note = A.extract(bomb, 'b.zip', 'zip', 20000)
check('zip bomb entry skipped', 'AAAA' not in text and 'zip-bomb-ratio' in text, f'{st} {note}')

# XML entity attack rejected
evil_docx = make_zip({'word/document.xml':
    '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x "boom">]>'
    f'<w:document {NS}><w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>'})
st, text, note = A.extract(evil_docx, 'e.docx', 'docx', 20000)
check('xml entity rejected', st == 'failed', f'{st} {note}')

# unknown binary stored-only; media preview-only for guest
st, text, note = A.extract(b'\x00\x01\x02\x03' * 100, 'x.bin', 'binary', 20000)
check('binary stored-only', st == 'stored-only')
st, text, note = A.extract(b'\x00' * 100, 'v.mp4', 'video', 20000, 'guest')
check('guest video preview-only + transcription note', st == 'preview-only' and 'account/owner' in note)

# storage, ownership, context wrapping, limits
code, p1 = A.store_upload(b'hello attachment', 'note.txt', 'guest', 'guest:aaa')
check('upload stored', code == 201 and p1['status'] == 'extracted', str(p1))
check('owner can read', A.get_owned(p1['id'], 'guest:aaa') is not None)
check('other guest cannot read', A.get_owned(p1['id'], 'guest:bbb') is None)
ctx = A.context_for([p1['id']], 'guest:aaa', 'guest')
check('context labelled untrusted', 'UNTRUSTED ATTACHMENT DATA' in ctx and 'hello attachment' in ctx)
check('context ownership enforced', A.context_for([p1['id']], 'guest:bbb', 'guest') is None)
check('context count cap', A.context_for(['a'*32]*6, 'guest:aaa', 'guest') is None)
code, p2 = A.store_upload(b'x' * (16 * 1024**2), 'big.bin', 'guest', 'guest:aaa')
check('guest oversize 413', code == 413, str(code))
code, p3 = A.store_upload(b'', 'empty.txt', 'guest', 'guest:aaa')
check('empty rejected', code == 400)
check('delete owned', A.delete_owned(p1['id'], 'guest:aaa') and A.get_owned(p1['id'], 'guest:aaa') is None)
check('safe_name traversal', A.safe_name('../../etc/passwd') == 'passwd')

# sniffing: extension lies
k, _ = A.sniff(pdf, 'fake.txt'); check('pdf magic beats .txt', k == 'pdf')
k, _ = A.sniff(docx, 'fake.zip'); check('docx magic beats .zip', k == 'docx')

print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
