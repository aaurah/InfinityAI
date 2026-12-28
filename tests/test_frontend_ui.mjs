// Frontend UI tests: pure logic extracted from account.js + static assertions.
// Run: node tests/test_frontend_ui.mjs
import assert from 'node:assert';
import fs from 'node:fs';
import vm from 'node:vm';

const js = fs.readFileSync(new URL('../account.js', import.meta.url), 'utf8');
const html = fs.readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const css = fs.readFileSync(new URL('../account.css', import.meta.url), 'utf8');

const pure = js.slice(js.indexOf('/* UI-PURE-START */'), js.indexOf('/* UI-PURE-END */'));
const ctx = {};
vm.createContext(ctx);
vm.runInContext(pure, ctx);
const { publicLabel, brandedModel, slugify, approxTokens, searchChats, sortChats, chatSnippet, chatToMarkdown, validateImport } = ctx;

const chats = [
  { id: '1', title: 'Cooking', pinned: false, updatedAt: 10, messages: [{ role: 'user', content: 'pasta recipe please' }] },
  { id: '2', title: 'Code help', pinned: true, updatedAt: 5, messages: [{ role: 'assistant', content: 'use a binary search tree' }] },
  { id: '3', title: 'Old', archived: true, updatedAt: 99, messages: [{ role: 'user', content: 'pasta' }] },
];
// search: title + content, multi-word, archive, archived excluded by default
assert.equal(searchChats(chats, 'pasta').map(c => c.id).join(), '1');
assert.equal(searchChats(chats, 'binary search').map(c => c.id).join(), '2');
assert.equal(searchChats(chats, 'archive').map(c => c.id).join(), '3');
assert.equal(searchChats(chats, '').length, 2);
// pin sort: pinned first, then recent
assert.equal(sortChats(searchChats(chats, '')).map(c => c.id).join(), '2,1');
// snippet + slug + tokens
assert.ok(chatSnippet(chats[0], 'pasta').includes('pasta'));
assert.equal(slugify('Hello World! 2026'), 'hello-world-2026');
assert.equal(slugify('!!!'), 'chat');
assert.equal(approxTokens('12345678'), 2);
// markdown export
const md = chatToMarkdown({ title: 'T', messages: [{ role: 'user', content: 'hi' }, { role: 'assistant', content: 'yo', model: 'M' }] });
assert.ok(md.startsWith('# T') && md.includes('## You') && md.includes('OrahAI · Orah Nexus'));
// import validation: good, XSS payload stays inert text, bad shapes rejected, caps
const imp = validateImport({ chats: [{ title: '<script>alert(1)</script>', messages: [{ role: 'user', content: '<img onerror=x>' }, { role: 'system', content: 'drop' }] }] });
assert.equal(imp.length, 1);
assert.equal(imp[0].messages.length, 1);
assert.equal(imp[0].messages[0].content, '<img onerror=x>'); // rendered via textContent only
assert.throws(() => validateImport({ nope: 1 }));
assert.throws(() => validateImport({ chats: [{ title: 'x', messages: [] }] }));
// static: no XSS sinks, duplicates identical, ids wired, a11y basics
for (const bad of ['innerHTML', 'insertAdjacentHTML', 'document.write', 'eval(']) assert.ok(!js.includes(bad), bad);
for (const f of ['index.html', 'account.js', 'account.css', 'sw.js', 'manifest.webmanifest']) {
  assert.equal(fs.readFileSync(new URL('../' + f, import.meta.url), 'utf8'),
    fs.readFileSync(new URL('../termux-live/orahai-accounts/' + f, import.meta.url), 'utf8'), f + ' duplicate drift');
}
for (const id of ['exportAll', 'importChats', 'importFile', 'shortcutsOpen', 'shortcutsDialog', 'scrollBottom', 'charCount', 'chatExportJson', 'chatRenameInput']) {
  assert.ok(html.includes('id="' + id + '"'), 'missing #' + id);
  assert.ok(js.includes("$('" + id + "')") || id === 'shortcutsDialog', 'unwired #' + id);
}
assert.ok(html.includes('aria-expanded="false"') && html.includes('type="search"'));
assert.ok(css.includes('min-height:44px') && css.includes('prefers-reduced-motion'));
assert.ok(js.includes('chatDeletedWhileProcessing'), 'delete-while-processing preserved');
// raw internal model ids + device labels must never render in public UI
assert.ok(!js.includes('iPhone') && !html.includes('iPhone'), 'device label leaked');
assert.ok(js.includes("friendly.includes(m)?m:'Orah Nexus'"), 'brandedModel must hide raw model ids');
assert.ok(js.includes('new Option(brandedModel('), 'model select must use friendly labels');
assert.ok(!js.includes('qwen'), 'raw model id in frontend');
assert.equal(brandedModel('qwen4-35b-a3b-nvfp4-fast-gguf'), 'Orah Nexus');
assert.equal(brandedModel('android:some-model'), 'Orah Nexus');
assert.equal(publicLabel('AI offline · open the iPhone app'), 'AI offline');
assert.equal(publicLabel('OrahAI · qwen4-35b-a3b-nvfp4-fast-gguf'), 'OrahAI · Orah Nexus');
console.log('frontend UI tests: all pass');
