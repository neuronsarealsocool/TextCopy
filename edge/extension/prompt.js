// Runs only in the top frame of the configured Happy Web fork.
(() => {
  const session = () => /^\/session\/[^/]+\/?$/.test(location.pathname);
  const isBox = el => el instanceof HTMLTextAreaElement &&
    (el.placeholder === 'Type a message ...' || el.placeholder === 'What would you like to work on?') &&
    el.getClientRects().length && !el.closest('[aria-hidden=true]');
  let pending, timer;
  const bound = new WeakMap();
  const waiting = new WeakMap();
  const visibleBox = () => [...document.querySelectorAll('textarea')].find(isBox);

  // Happy renders 64px preview tiles with an 18px remove control in a strip
  // immediately before the input container. Follow keyed tiles through removal.
  function tiles(box) {
    let node = box;
    for (let n = 0; n < 5 && node; n++, node = node.parentElement) {
      const strip = node.previousElementSibling;
      if (!strip || !strip.getClientRects().length) continue;
      const result = [...strip.querySelectorAll('div')].filter(el => {
        if (el.childElementCount < 2 || !el.getClientRects().length) return false;
        const css = getComputedStyle(el);
        if (css.width !== '64px' || css.height !== '64px') return false;
        const button = getComputedStyle(el.lastElementChild);
        return button.width === '18px' && button.height === '18px';
      });
      if (result.length) return result;
    }
    return [];
  }

  function remember(box, files) {
    if (!box || !files.length) return;
    const existing = tiles(box);
    const batch = [...files].slice(0, 20 - existing.length)
      .filter(file => file.size > 0 && file.size <= 10 * 1024 * 1024);
    if (!batch.length) return;
    const state = waiting.get(box) || {files: [], known: new Set(existing), path: location.pathname};
    if (state.path !== location.pathname) return;
    state.files.push(...batch);
    if (waiting.has(box)) return;
    waiting.set(box, state);
    function stop() {
      clearTimeout(timeout);
      observer.disconnect();
      waiting.delete(box);
    }
    state.bind = () => {
      if (!isBox(box) || location.pathname !== state.path) return stop();
      for (const tile of tiles(box)) {
        if (state.known.has(tile)) continue;
        state.known.add(tile);
        // Non-image previews show the actual filename. Never match an
        // unrelated upload merely because it appeared while we were waiting.
        const index = state.files.findIndex(file => file.type.startsWith('image/')
          ? !tile.firstElementChild.textContent.trim()
          : tile.firstElementChild.textContent.endsWith(file.name));
        if (index < 0) continue;
        const [file] = state.files.splice(index, 1);
        bound.set(tile, {file, box, path: state.path});
      }
      if (!state.files.length) stop();
    };
    const observer = new MutationObserver(state.bind);
    const timeout = setTimeout(stop, 15000);
    observer.observe(document.body, {childList:true, subtree:true});
  }

  document.addEventListener('change', e => {
    if (e.isTrusted && e.target.matches?.('input[type=file][multiple][accept="*/*"]'))
      remember(visibleBox(), e.target.files);
  }, true);
  document.addEventListener('paste', e => {
    if (e.isTrusted && isBox(e.target))
      remember(e.target, [...e.clipboardData.files].filter(f => f.type.startsWith('image/')));
  }, true);
  document.addEventListener('drop', e => {
    if (!e.isTrusted) return;
    const boxes = [...document.querySelectorAll('textarea')].filter(isBox);
    const box = boxes.find(b => b.parentElement.contains(e.target)) ||
      boxes.find(b => b === document.activeElement) || (boxes.length === 1 && boxes[0]);
    remember(box, [...e.dataTransfer.files].filter(f => f.type.startsWith('image/')));
  }, true);

  function encode(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(reader.error);
      reader.onload = () => resolve(reader.result.split(',')[1]);
      reader.readAsDataURL(file);
    });
  }
  function reset() {
    clearInterval(timer);
    pending = null;
  }

  function warn(message) {
    const status = document.createElement('div');
    status.role = 'status';
    status.textContent = message || 'TextCopy could not queue this prompt. Check the tray app and Edge connection.';
    status.style.cssText = 'position:fixed;bottom:8px;left:8px;background:#222;color:white;padding:12px;z-index:2147483647';
    document.body.append(status);
    setTimeout(() => status.remove(), 5000);
  }

  function conversation() {
    if (!session()) return {};
    const conversationId = location.pathname.split('/')[2];
    // Happy's web header shows folder / conversation in adjacent text nodes.
    // Never infer the title from a message, the sidebar or the document title.
    for (const header of document.querySelectorAll('div[style*="z-index"]')) {
      const style = getComputedStyle(header);
      if (style.zIndex !== '1000' || style.position !== 'absolute' || style.top !== '0px' ||
          !header.getClientRects().length || header.closest('[aria-hidden=true]')) continue;
      for (const sep of header.querySelectorAll('div,span')) {
        const next = sep.nextElementSibling;
        if (!sep.childElementCount && sep.textContent.trim() === '/' && sep.previousElementSibling &&
            next && !next.childElementCount && next.getClientRects().length) {
          return {conversationId, conversationTitle: next.textContent.trim().slice(0, 200)};
        }
      }
    }
    return {conversationId};
  }

  async function submit() {
    const chat = pending.chat ?? conversation();
    const {text, submitted, id, files, missing} = pending;
    reset();
    // Transfer only after acceptance. One file per native message keeps
    // large multi-file batches below the browser's message limit.
    const names = [];
    let skipped = missing;
    for (const file of files) {
      try {
        const result = await chrome.runtime.sendMessage({
          kind:'attachment', id, index:names.length, data:await encode(file)
        });
        if (result === 'inactive') return;
        if (result !== 'staged') throw new Error('staging failed');
        names.push(file.name);
      } catch { skipped = true; break; }
    }
    if (skipped) warn('TextCopy could not copy every attachment. Check the daily note.');
    if (!text.trim() && !names.length) return;
    try {
      const result = await chrome.runtime.sendMessage({kind:'submitted', id, submitted, text, names, ...chat});
      if (!['queued', 'inactive'].includes(result)) warn();
    } catch { warn(); }
  }

  function arm(box) {
    if (!isBox(box) || box.readOnly) return;
    const initial = box.placeholder === 'What would you like to work on?';
    if (!initial && !session()) return;
    waiting.get(box)?.bind();
    const previews = tiles(box);
    const files = previews.map(tile => bound.get(tile))
      .filter(entry => entry?.box === box && entry.path === location.pathname)
      .map(entry => entry.file);
    if (!box.value.trim() && !previews.length) return;
    reset();
    pending = {box, initial, chat: initial ? null : conversation(), path: location.pathname, text: box.value, files,
               missing: previews.length !== files.length,
               id: crypto.randomUUID(), submitted: new Date().toISOString()};
    const deadline = Date.now() + (files.length ? 300000 : initial ? 90000 : 30000);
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
    const box = visibleBox();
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
})();
