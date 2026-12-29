const site = 'https://queued-tablet-2f9v.here.now';
chrome.runtime.onMessage.addListener((request, sender, reply) => {
  if (sender.frameId !== 0 || !sender.url || new URL(sender.url).origin !== site ||
      !['attachment', 'submitted'].includes(request?.kind)) return false;
  chrome.runtime.sendNativeMessage('com.textcopy.happy', request, result => {
    const failed = chrome.runtime.lastError;
    reply(failed ? 'unavailable' : result);
  });
  return true;
});
