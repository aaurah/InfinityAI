const CACHE='orahai-pwa-v5.6.5-multi-thinking';
const SHELL=['/','/style.css','/app.js','/studio.js','/manifest.webmanifest','/icon-192.png','/icon-512.png'];
const REMOTE=self.location.hostname==='ai.orahdex.site';
self.addEventListener('install',e=>e.waitUntil((REMOTE?Promise.resolve():caches.open(CACHE).then(c=>c.addAll(SHELL))).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('orahai-pwa-')&&(REMOTE||k!==CACHE)).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{if(REMOTE)return;let u=new URL(e.request.url);if(e.request.method==='GET'&&u.origin===self.location.origin&&SHELL.includes(u.pathname))e.respondWith(fetch(e.request).catch(()=>caches.match(e.request)))});
