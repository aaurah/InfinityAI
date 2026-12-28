/* OrahAI brand-new Settings controller: category tabs, live search,
   setting actions and storage summary. No secrets are read or shown. */
(() => {
  const el = id => document.getElementById(id);
  const dialog = el('settingsDialog');
  if (!dialog) return;
  const tabs = [...dialog.querySelectorAll('[data-settings-tab]')];
  const panels = [...dialog.querySelectorAll('[data-settings-panel]')];
  const rows = [...dialog.querySelectorAll('.setting-row')];

  function showTab(name) {
    tabs.forEach(tab => tab.setAttribute('aria-selected', String(tab.dataset.settingsTab === name)));
    panels.forEach(panel => { panel.hidden = panel.dataset.settingsPanel !== name; });
  }
  tabs.forEach(tab => { tab.onclick = () => { el('settingsSearch').value = ''; rows.forEach(r => { r.hidden = false; }); showTab(tab.dataset.settingsTab); }; });

  el('settingsSearch').addEventListener('input', event => {
    const query = event.target.value.trim().toLowerCase();
    if (!query) { rows.forEach(r => { r.hidden = false; }); showTab('appearance'); return; }
    panels.forEach(panel => { panel.hidden = false; });
    tabs.forEach(tab => tab.setAttribute('aria-selected', 'false'));
    rows.forEach(row => { row.hidden = !row.textContent.toLowerCase().includes(query); });
    panels.forEach(panel => { panel.hidden = !panel.querySelector('.setting-row:not([hidden])'); });
  });

  dialog.querySelectorAll('[data-setting-action]').forEach(button => {
    button.onclick = () => {
      const action = button.dataset.settingAction;
      if (action === 'developer') { location.href = '/developer'; return; }
      const target = el(action);
      if (action === 'accountLogout' && (!target || target.hidden)) { alert('You are not signed in'); return; }
      dialog.close();
      if (target) target.click();
    };
  });

  el('settings').addEventListener('click', () => {
    let bytes = 0;
    try { bytes = new Blob([localStorage.getItem('orah-chats') || '']).size; } catch {}
    el('settingsStorage').textContent = bytes
      ? 'Saved chat data on this browser: ' + (bytes / 1024).toFixed(1) + ' KB. Saving is opt-in; saved copies exclude images and background-generation data.'
      : 'No saved chat data on this browser. Saving is off unless you opt in under Data controls.';
  });

  const shortcuts = el('closeShortcuts');
  if (shortcuts) shortcuts.onclick = () => el('shortcutsDialog').close();
})();
