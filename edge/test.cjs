const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try {
 const page=await browser.newPage();
 await page.route('**/*',r=>r.fulfill({contentType:'text/html',body:'<textarea placeholder="Type a message ..."></textarea><button style="width:32px;height:32px;border-radius:16px">Go</button>'}));
 await page.goto('https://queued-tablet-2f9v.here.now/session/test');
 await page.evaluate(()=>{
  window.requests=[];window.copied=[];
  window.chrome.runtime={sendMessage:async m=>{requests.push(m);return m.kind==='selection'?'copy':'queued'}};
  navigator.clipboard.writeText=async t=>copied.push(t);
  const box=document.querySelector('textarea');
  function accepted(){box.value='';box.dispatchEvent(new Event('input',{bubbles:true}))}
  document.querySelector('button').onclick=accepted;
  box.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();if(box.value!=='failed')accepted()}};
 });
 await page.addScriptTag({path:'edge/extension/prompt.js'});
 const box=page.locator('textarea');
 await box.fill('failed');await box.press('Enter');await box.fill('draft');await box.press('Shift+Enter');await box.fill('');
 assert.equal(await page.evaluate(()=>requests.length),0);
 await box.fill('Hello world');await box.dblclick({position:{x:18,y:9}});
 assert.equal(await page.evaluate(()=>copied[0]),await box.evaluate(el=>el.value.slice(el.selectionStart,el.selectionEnd)));
 await box.press('Enter');
 await box.fill('Click');await page.locator('button').click();
 await page.evaluate(()=>{history.pushState({},'', '/new');document.querySelector('textarea').placeholder='What would you like to work on?';document.querySelector('button').setAttribute('aria-label','Send')});
 await box.fill('First message');await page.locator('button').click();
 await page.evaluate(()=>{history.pushState({},'', '/session/new');document.body.insertAdjacentHTML('beforeend','<div style="border-radius:20px">First message</div>')});
 await page.waitForTimeout(500);
 assert.deepEqual(await page.evaluate(()=>requests.filter(x=>x.kind==='submitted').map(x=>x.text)),['Hello world','Click','First message']);
 console.log('Edge fixture passed');
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
