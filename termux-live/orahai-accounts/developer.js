const $ = x => document.getElementById(x);
let secretTimer = null;

function clearSecret(message) {
  clearTimeout(secretTimer);
  secretTimer = null;
  $('secret').textContent = message || '';
  if ($('copySecret')) $('copySecret').hidden = true;
  if ($('hideSecret')) $('hideSecret').hidden = true;
}

async function api(d) {
  const r = await fetch('/account/api-keys', d ? {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Orah-Request': '1' },
    credentials: 'same-origin',
    body: JSON.stringify(d)
  } : { credentials: 'same-origin' });
  const j = await r.json();
  if (!r.ok) throw Error(j.error);
  return j;
}

async function load() {
  try {
    const j = await api();
    $('status').textContent = 'Customer API workspace';
    $('keys').replaceChildren();
    for (const k of j.keys) {
      const row = document.createElement('div');
      row.textContent = k.label + ' · ' + k.calls + ' successful calls · ' + (k.revoked ? 'Revoked' : 'Active');
      if (!k.revoked) {
        const b = document.createElement('button');
        b.textContent = 'Revoke';
        b.onclick = async () => {
          try { await api({ action: 'revoke', id: k.id }); await load(); }
          catch (e) { $('status').textContent = e.message; }
        };
        row.append(b);
      }
      $('keys').append(row);
    }
  } catch (e) {
    $('status').textContent = e.message + ' — return to OrahAI to sign in.';
  }
}

$('create').onclick = async () => {
  clearSecret('');
  try {
    const j = await api({ action: 'create', label: $('label').value });
    $('label').value = '';
    $('secret').textContent = 'Copy now; shown only once and hidden automatically in 60 seconds: ' + j.key;
    if ($('copySecret')) {
      $('copySecret').hidden = false;
      $('copySecret').onclick = async () => {
        try {
          await navigator.clipboard.writeText(j.key);
          clearSecret('API key copied and hidden.');
        } catch {
          $('status').textContent = 'Copy unavailable — copy the key manually, then hide it.';
        }
      };
    }
    if ($('hideSecret')) {
      $('hideSecret').hidden = false;
      $('hideSecret').onclick = () => clearSecret('API key hidden. It cannot be shown again.');
    }
    clearTimeout(secretTimer);
    secretTimer = setTimeout(() => clearSecret('API key hidden automatically. It cannot be shown again.'), 60000);
    await load();
  } catch (e) {
    $('status').textContent = e.message;
  }
};

window.addEventListener('pagehide', () => clearSecret(''));
document.addEventListener('visibilitychange', () => {
  if (document.hidden) clearSecret('API key hidden. It cannot be shown again.');
});
load();
