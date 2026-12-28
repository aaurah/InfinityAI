(() => {
  const el = id => document.getElementById(id);
  const csrfHeaders = { 'Content-Type': 'application/json', 'X-Orah-Request': '1' };

  function clearPassword() {
    const field = el('authPassword');
    if (field) field.value = '';
  }

  async function call(path, data) {
    const r = await fetch('/account/' + path, {
      method: 'POST',
      headers: csrfHeaders,
      credentials: 'same-origin',
      body: JSON.stringify(data)
    });
    const d = await r.json();
    if (!r.ok) throw Error(d.error || 'Request failed');
    return d;
  }

  async function refresh() {
    const d = await fetch('/account/me', { cache: 'no-store', credentials: 'same-origin' }).then(r => r.json());
    el('accountLabel').textContent = d.signedIn ? d.account.replace('@wallet.invalid', '') : 'Guest';
    el('accountLogout').hidden = !d.signedIn;
  }

  el('accountOpen').onclick = () => el('accountDialog').showModal();
  el('accountClose').onclick = () => { clearPassword(); el('accountDialog').close(); };
  el('accountDialog').addEventListener('close', clearPassword);

  async function run(fn) {
    el('authStatus').textContent = 'Working…';
    try {
      await fn();
      await refresh();
      el('authStatus').textContent = 'Success';
      el('accountDialog').close();
    } catch (e) {
      el('authStatus').textContent = e.message;
    } finally {
      clearPassword();
    }
  }

  el('accountLogin').onclick = () => {
    el('authPassword').autocomplete = 'current-password';
    run(() => call('login', { email: el('authEmail').value, password: el('authPassword').value }));
  };
  el('accountSignup').onclick = async () => {
    el('authPassword').autocomplete = 'new-password';
    el('authStatus').textContent = 'Working…';
    try {
      const d = await call('signup', { email: el('authEmail').value, password: el('authPassword').value });
      // Generic anti-enumeration response; signup does not auto-login.
      el('authStatus').textContent = d.message || 'If this email can be registered, your account is ready — now sign in.';
    } catch (e) {
      el('authStatus').textContent = e.message;
    } finally {
      clearPassword();
    }
  };
  el('accountLogout').onclick = () => run(async () => {
    try {
      await call('logout', {});
    } finally {
      // Clear sensitive browser data even if the server logout request fails:
      // local chats/images, handoff state and in-memory MCP tokens must not
      // survive sign-out on a shared device. account.js owns that state and
      // listens for this event.
      clearPassword();
      window.dispatchEvent(new Event('orah:logout'));
      try {
        localStorage.removeItem('orah-chats');
        localStorage.removeItem('orah-active');
        sessionStorage.removeItem('orah-connect');
      } catch {}
    }
  });
  el('walletLogin').onclick = () => run(async () => {
    const p = window.ethereum;
    if (!p) throw Error('Open OrahAI in your wallet browser or install MetaMask or Rabby.');
    const [address] = await p.request({ method: 'eth_requestAccounts' });
    if (!address) throw Error('Wallet did not return an address.');
    if (!confirm('Sign in to OrahAI with this wallet address?\n\n' + address + '\n\nOnly approve if this is your wallet.')) {
      throw Error('Wallet sign-in cancelled.');
    }
    const c = await call('wallet-challenge', { address, confirm_address: address });
    if (c.confirm_address && c.confirm_address.toLowerCase() !== address.toLowerCase()) {
      throw Error('Server challenge is for a different address. Sign-in stopped.');
    }
    const message = '0x' + Array.from(new TextEncoder().encode(c.message), b => b.toString(16).padStart(2, '0')).join('');
    const signature = await p.request({ method: 'personal_sign', params: [message, address] });
    await call('wallet-login', { nonce: c.nonce, signature, confirm_address: address });
  });
  refresh().catch(() => {});
})();
