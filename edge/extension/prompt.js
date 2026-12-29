// Runs only in the top frame of the configured Happy Web fork.
(() => {
  const session = () => /^\/session\/[^/]+\/?$/.test(location.pathname);
  const isBox = el => el instanceof HTMLTextAreaElement &&
    (el.placeholder === 'Type a message ...' || el.placeholder === 'What would you like to work on?') &&
    el.getClientRects().length && !el.closest('[aria-hidden=true]');
  let pending, timer, selectionBox;
  function reset() {
    clearInterval(timer);
    pending = null;
  }

  function warn() {
    const status = document.createElement('div');
    status.role = 'status';
    status.textContent = 'TextCopy could not queue this prompt. Check the tray app and Edge connection.';
    status.style.cssText = 'position:fixed;bottom:8px;left:8px;background:#222;color:white;padding:12px;z-index:2147483647';
    document.body.append(status);
    setTimeout(() => status.remove(), 5000);
  }

  function submit() {
    const {text, submitted, id} = pending;
    reset();
    chrome.runtime.sendMessage({kind:'submitted', id, submitted, text})
      .then(result => { if (!['queued', 'inactive'].includes(result)) warn(); }, warn);
  }

  function arm(box) {
    if (!isBox(box) || box.readOnly || !box.value.trim()) return;
    const initial = box.placeholder === 'What would you like to work on?';
    if (!initial && !session()) return;
    reset();
    pending = {box, initial, path: location.pathname, text: box.value,
               id: crypto.randomUUID(), submitted: new Date().toISOString()};
    const deadline = Date.now() + (initial ? 90000 : 30000);
    timer = setInterval(() => {
      if (Date.now() > deadline) return reset();
      if (!initial) {
        if (!box.isConnected || location.pathname !== pending.path) reset();
        return;
      }
      // New chat navigates after acceptance. Require the matching outgoing
      // bubble too, so cancelling creation or switching chats cannot save drafts.
      if (session() && location.pathname !== pending.path) {
        const normalized = value => value.replace(/\s+/g, ' ').trim();
        for (const node of document.querySelectorAll('div')) {
          if (!node.firstChild) continue;
          const style = getComputedStyle(node);
          if (style.borderRadius === '20px' && node.getClientRects().length &&
              normalized(node.textContent) === normalized(pending.text)) {
            pending.text = pending.text.trim();
            return submit();
          }
        }
      }
    }, 250);
  }

  document.addEventListener('keydown', e => {
    if (e.isTrusted && e.key === 'Enter' && !e.shiftKey && !e.isComposing && !e.repeat)
      arm(e.target);
  }, true);
  document.addEventListener('click', e => {
    if (!e.isTrusted) return;
    const box = [...document.querySelectorAll('textarea')].find(isBox);
    if (!box || box === e.target) return;
    // The desktop send button is an unlabelled 32px circle. It is only
    // a candidate until the app confirms by clearing this same composer.
    const rect = box.getBoundingClientRect();
    const nearby = e.clientY >= rect.top - 60 && e.clientY <= rect.bottom + 130 &&
                   e.clientX >= rect.left - 60 && e.clientX <= rect.right + 120;
    let send = e.target.closest('[aria-label="Send"]');
    if (!send && nearby && session()) {
      for (let node = e.target; node && node !== document.body; node = node.parentElement) {
        const style = getComputedStyle(node);
        if (style.width === '32px' && style.height === '32px' && style.borderRadius === '16px') {
          send = node;
          break;
        }
      }
    }
    if (send && !send.closest('[aria-disabled="true"],[disabled]')) arm(box);
  }, true);
  document.addEventListener('input', e => {
    if (!pending || pending.box !== e.target) return;
    if (e.isTrusted) return reset();
    if (!pending.initial && e.target.value === '' && location.pathname === pending.path &&
        e.constructor === Event && isBox(e.target)) submit();
    else if (e.target.value) reset();
  }, true);
  window.addEventListener('pagehide', reset);

  document.addEventListener('mousedown', e => {
    selectionBox = e.isTrusted && e.button === 0 && isBox(e.target) ? e.target : null;
  }, true);
  document.addEventListener('mouseup', async e => {
    const box = selectionBox;
    selectionBox = null;
    if (!box || !e.isTrusted || e.button !== 0 || document.activeElement !== box) return;
    const selected = () => box.value.slice(box.selectionStart, box.selectionEnd);
    const text = selected();
    if (!text) return;
    try {
      // Only a settings query leaves Edge. The selection never enters the note queue.
      const flag = await chrome.runtime.sendMessage({kind:'selection'});
      if (flag === 'copy' && document.hasFocus() && document.activeElement === box &&
          selected() === text && !selectionBox) await navigator.clipboard.writeText(text);
    } catch { /* The desktop selection watcher can still handle native copy. */ }
  }, true);
})();
