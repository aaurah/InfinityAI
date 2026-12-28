(() => {
  const el = x => document.getElementById(x);
  const d = el('settingsDialog');
  el('settingsSearch').oninput = e => {
    const q = e.target.value.toLowerCase();
    d.querySelectorAll('.setting-row').forEach(r => { r.hidden = !r.textContent.toLowerCase().includes(q); });
    d.querySelectorAll('.setting-group').forEach(g => { g.hidden = !g.querySelector('.setting-row:not([hidden])'); });
  };
  d.querySelectorAll('[data-setting-action]').forEach(b => {
    b.onclick = () => {
      const a = b.dataset.settingAction;
      if (a === 'developer') { location.href = '/developer'; return; }
      const target = el(a);
      if (a === 'accountLogout' && (!target || target.hidden)) { alert('You are not signed in'); return; }
      d.close();
      target?.click();
    };
  });
  el('settings').addEventListener('click', () => {
    let bytes = 0;
    try { bytes = new Blob([localStorage.getItem('orah-chats') || '']).size; } catch {}
    el('settingsStorage').textContent = bytes
      ? 'Saved chat data on this browser: ' + (bytes / 1024).toFixed(1) + ' KB. Saving is opt-in; saved copies exclude images and background-generation data.'
      : 'No saved chat data on this browser. Saving is off unless you opt in under Data controls.';
  });
})();
