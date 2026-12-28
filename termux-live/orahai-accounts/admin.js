const el = x => document.getElementById(x);
const csrfHeaders = { 'X-Orah-Request': '1' };

async function call(action) {
  const r = await fetch('/account/admin', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...csrfHeaders },
    credentials: 'same-origin',
    body: JSON.stringify({ action })
  });
  if (!r.ok) throw Error('Owner authorization required or service unavailable (' + r.status + ')');
  return r.json();
}

async function refresh(action = 'status') {
  try {
    const d = await call(action);
    el('controls').hidden = false;
    el('status').textContent = 'Trusted device verified';
    el('phase').textContent = d.growth.phase + (d.paused ? ' · Paused' : '');
    el('counts').textContent = d.growth.proposals + ' staged · ' + d.growth.releases + ' released · ' + d.growth.cycles + ' cycles';
    el('resources').textContent = d.ram + ' MiB available RAM · ' + d.disk + ' MiB free storage';
    el('models').textContent = d.models.join(', ');
    el('proposals').replaceChildren(...d.growth.recent.map(x => {
      const a = document.createElement('article');
      a.textContent = x.id + ' · ' + x.title + ' · ' + x.state;
      return a;
    }));
  } catch (e) {
    el('controls').hidden = true;
    el('status').textContent = e.message;
  }
}

el('refresh').onclick = () => refresh();
el('pause').onclick = () => refresh('pause');
el('resume').onclick = () => refresh('resume');
refresh();
setInterval(() => refresh(), 15000);

el('ownerLogin').onclick = async () => {
  const token = el('ownerToken').value;
  el('ownerToken').value = '';
  const r = await fetch('/account/device-login', {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + token.replace(/^Bearer /i, ''), ...csrfHeaders },
    credentials: 'same-origin',
    body: ''
  });
  if (!r.ok) { el('status').textContent = 'Administrator authentication failed'; return; }
  refresh();
};
el('ownerLogout').onclick = async () => {
  el('ownerToken').value = '';
  await fetch('/account/device-logout', {
    method: 'POST',
    headers: csrfHeaders,
    credentials: 'same-origin'
  });
  refresh();
};
window.addEventListener('pagehide', () => { el('ownerToken').value = ''; });
