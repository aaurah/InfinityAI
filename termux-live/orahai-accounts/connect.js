(() => {
  const el = id => document.getElementById(id);
  const status = t => { el('authStatus').textContent = t; };
  const csrfHeaders = { 'Content-Type': 'application/json', 'X-Orah-Request': '1' };

  async function post(p, d) {
    const r = await fetch('/account/handoff-' + p, {
      method: 'POST',
      headers: csrfHeaders,
      credentials: 'same-origin',
      body: JSON.stringify(d)
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(j.error || ('Connection failed (HTTP ' + r.status + ')'));
    return j;
  }

  // Backend contract (see tranche summary): handoff-start returns
  // { id, binding_code, expires_at | expires_in, ...claim secret fields }.
  // The binding code is shown only on the requesting device and must be
  // typed on the approving device; it is never put in the connect URL.
  function expiryMs(data) {
    if (!data) return null;
    if (Number.isFinite(Number(data.expires_in)) && data.expires_in !== undefined && data.expires_in !== null) return Date.now() + Number(data.expires_in) * 1000;
    if (Number.isFinite(data.expires_at)) return data.expires_at < 1e12 ? data.expires_at * 1000 : data.expires_at;
    const parsed = Date.parse(data.expires_at || '');
    return Number.isFinite(parsed) ? parsed : null;
  }
  function expiryText(ms) {
    if (!ms) return 'This link is single-use and expires soon. If it expires, start again in your original browser.';
    const seconds = Math.max(0, Math.round((ms - Date.now()) / 1000));
    if (seconds <= 0) return 'This connection link has expired. Start again in your original browser.';
    return 'Expires in ' + Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0') + ' · single-use.';
  }
  function clearHandoffDom() {
    if (el('handoffUrl')) el('handoffUrl').value = '';
    if (el('metaHandoff')) el('metaHandoff').removeAttribute('href');
    if (el('handoffBindingCode')) el('handoffBindingCode').textContent = '';
    if (el('handoffCode')) el('handoffCode').value = '';
    if (el('handoffConfirmAddress')) el('handoffConfirmAddress').checked = false;
  }

  const params = new URLSearchParams(location.search);
  const id = params.get('connect');
  if (id) {
    // Strip the connect id from the visible URL/history immediately; it is
    // kept only in this closure for the approval calls.
    params.delete('connect');
    const clean = location.pathname + (params.toString() ? '?' + params.toString() : '') + location.hash;
    try { history.replaceState(null, '', clean); } catch {}

    el('mobileConnect').hidden = true;
    el('walletHandoff').hidden = true;
    if (el('handoffApprove')) el('handoffApprove').hidden = false;
    el('accountDialog').showModal();
    status('Approve only if you started this login yourself. Enter the binding code shown in your original browser — never approve a link or code someone sent you.');
    if (el('handoffApproveExpiry')) {
      el('handoffApproveExpiry').textContent = 'This approval link is single-use and expires soon. If approval fails as expired, start again in your original browser.';
    }
    const button = el('walletLogin');
    button.textContent = 'Check wallet address';
    let pendingAddress = '';
    let challengeExpiry = null;

    button.onclick = async () => {
      try {
        const code = (el('handoffCode')?.value || '').trim();
        if (!/^\d{6}$/.test(code)) {
          throw Error('Enter the 6-digit binding code shown in your original browser.');
        }
        if (challengeExpiry && Date.now() > challengeExpiry) {
          button.disabled = true;
          clearHandoffDom();
          throw Error('This connection link has expired. Start again in your original browser.');
        }
        const p = window.ethereum;
        if (!p) throw Error('Open this link in your wallet browser');

        if (!pendingAddress) {
          const [address] = await p.request({ method: 'eth_requestAccounts' });
          if (!address) throw Error('Wallet did not return an address.');
          pendingAddress = address;
          if (el('handoffAddress')) {
            el('handoffAddress').textContent = 'Approving wallet address: ' + address;
          }
          if (el('handoffConfirmAddress')) el('handoffConfirmAddress').checked = false;
          button.textContent = 'Confirm address and sign approval';
          status('Check the address above is your wallet and the binding code matches your original browser, then tick the confirmation and sign.');
          return;
        }

        if (!el('handoffConfirmAddress')?.checked) {
          throw Error('Tick the confirmation that ' + pendingAddress + ' is your wallet and the binding code matches.');
        }
        const address = pendingAddress;
        const c = await post('challenge', { id, address, binding_code: code, confirm_address: address });
        challengeExpiry = expiryMs(c);
        if (challengeExpiry && Date.now() > challengeExpiry) {
          button.disabled = true;
          clearHandoffDom();
          throw Error('This connection link has expired. Start again in your original browser.');
        }
        if (c.binding_code && String(c.binding_code) !== code) {
          throw Error('Binding code does not match. Approval stopped — do not sign.');
        }
        if (c.confirm_address && c.confirm_address.toLowerCase() !== address.toLowerCase()) {
          throw Error('Server challenge is for a different address. Approval stopped — do not sign.');
        }
        if (el('handoffApproveExpiry')) el('handoffApproveExpiry').textContent = expiryText(challengeExpiry);
        const message = '0x' + Array.from(new TextEncoder().encode(c.message), b => b.toString(16).padStart(2, '0')).join('');
        const signature = await p.request({ method: 'personal_sign', params: [message, address] });
        await post('approve', { id, signature, address, binding_code: code, confirm_address: address });
        button.disabled = true;
        clearHandoffDom();
        status('Approved for ' + address + '. Return to your original browser — it should sign in within a few seconds.');
      } catch (e) {
        if (el('handoffConfirmAddress')) el('handoffConfirmAddress').checked = false;
        status(e.message);
      }
    };
    return;
  }

  let timer = null;
  let countdown = null;
  function stopHandoff(message) {
    clearInterval(timer); timer = null;
    clearInterval(countdown); countdown = null;
    try { sessionStorage.removeItem('orah-connect'); } catch {}
    clearHandoffDom();
    if (el('walletHandoff')) el('walletHandoff').hidden = true;
    if (message) status(message);
  }

  function show(s) {
    const bindingCode = /^\d{1,6}$/.test(String(s?.binding_code ?? '')) ? String(s.binding_code).padStart(6, '0') : '';
    if (!s || !s.id || !bindingCode) {
      // Fail closed: without a server-issued binding code the two browsers
      // cannot be bound together, so do not offer an approvable link.
      stopHandoff('Secure wallet connection unavailable: the server did not provide a binding code. Update required — connection not started.');
      return;
    }
    const expires = expiryMs(s);
    if (expires && Date.now() > expires) {
      stopHandoff('This connection link has expired. Start again to get a new binding code.');
      return;
    }
    const url = 'https://ai.orahdex.site/?connect=' + encodeURIComponent(s.id);
    el('walletHandoff').hidden = false;
    el('metaHandoff').href = 'https://metamask.app.link/dapp/' + url.replace('https://', '');
    el('handoffUrl').value = url;
    if (el('handoffBindingCode')) el('handoffBindingCode').textContent = bindingCode;
    const updateExpiry = () => {
      if (el('handoffExpiry')) el('handoffExpiry').textContent = expiryText(expires);
      if (expires && Date.now() > expires) {
        stopHandoff('This connection link has expired. Start again to get a new binding code.');
      }
    };
    updateExpiry();
    clearInterval(countdown);
    countdown = setInterval(updateExpiry, 1000);
    el('copyHandoff').onclick = async () => {
      try {
        await navigator.clipboard.writeText(url);
        status('Connection link copied. Open it in your wallet browser and enter binding code ' + bindingCode + ' there. Never share the code with anyone else.');
      } catch {
        el('handoffUrl').select();
        status('Copy the selected connection link, then enter binding code ' + bindingCode + ' in your wallet browser.');
      }
    };
    status('Waiting for wallet approval. In your wallet browser, enter binding code ' + bindingCode + ' and confirm your wallet address before signing.');
    clearInterval(timer);
    let busy = false;
    timer = setInterval(async () => {
      if (busy) return;
      busy = true;
      try {
        let r = await post('claim', { ...s, binding_code: bindingCode });
        if (r.requires_confirmation && r.approving_address) {
          // Backend two-step claim: show approving address, confirm, re-claim.
          clearInterval(timer); timer = null;
          const addr = r.approving_address;
          if (!window.confirm('Wallet ' + addr + ' approved this connection. Sign in as this wallet?')) {
            stopHandoff('Wallet connection cancelled — address not confirmed.');
            return;
          }
          r = await post('claim', { ...s, binding_code: bindingCode, confirm_address: addr });
        }
        if (r.ok) {
          const address = r.address || r.confirm_address || '';
          stopHandoff(address
            ? 'Wallet approved for ' + address + '. Signed in.'
            : 'Wallet approved. Signed in.');
          setTimeout(() => location.reload(), address ? 1500 : 0);
        }
      } catch (e) {
        stopHandoff(/expir/i.test(e.message)
          ? 'This connection link has expired. Start again to get a new binding code.'
          : e.message);
      } finally {
        busy = false;
      }
    }, 3000);
  }

  el('mobileConnect').onclick = async () => {
    status('Creating secure wallet connection…');
    try {
      const s = await post('start', {});
      try { sessionStorage.setItem('orah-connect', JSON.stringify(s)); } catch {}
      show(s);
    } catch (e) {
      status(e.message);
    }
  };

  try {
    const s = JSON.parse(sessionStorage.getItem('orah-connect'));
    if (s) {
      el('accountDialog').showModal();
      show(s);
    }
  } catch {}
})();
