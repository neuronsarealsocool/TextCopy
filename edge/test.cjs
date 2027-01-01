const {chromium}=require('playwright');
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 const scratch=fs.mkdtempSync(path.join(require("node:os").tmpdir(),"textcopy-edge-"));
 try {
 const page=await browser.newPage();page.setDefaultTimeout(5000);
 await page.route('**/*',r=>r.fulfill({contentType:'text/html',body:'<textarea placeholder="Type a message ..."></textarea><button style="width:32px;height:32px;border-radius:16px">Go</button>'}));
 await page.goto('https://queued-tablet-2f9v.here.now/session/test');
 await page.evaluate(()=>{
  document.body.insertAdjacentHTML('beforeend','<div style="position:absolute;top:0;right:0;z-index:1000"><div>Folder</div><div>/</div><div>Test chat</div></div>');
  window.requests=[];
  window.chrome.runtime={sendMessage:async m=>{requests.push(m);return m.kind==='attachment'?'staged':'queued'}};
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
 assert.equal(await page.evaluate(()=>requests.length),0);
 await box.press('Enter');
 await box.fill('Click');await page.locator('button').click();
 await page.evaluate(()=>{history.pushState({},'', '/new');document.querySelector('textarea').placeholder='What would you like to work on?';document.querySelector('button').setAttribute('aria-label','Send')});
 await box.fill('First message');await page.locator('button').click();
 await page.evaluate(()=>{history.pushState({},'', '/session/new');document.body.insertAdjacentHTML('beforeend','<div style="border-radius:20px">First message</div>')});
 await page.waitForTimeout(500);
 assert.equal(await page.evaluate(()=>requests[0].conversationTitle),'Test chat');
 assert.deepEqual(await page.evaluate(()=>requests.map(x=>x.conversationId)),['test','test','new']);
 assert.deepEqual(await page.evaluate(()=>requests.filter(x=>x.kind==='submitted').map(x=>x.text)),['Hello world','Click','First message']);
 await page.evaluate(()=>{
  const picker=document.createElement('input');
  picker.type='file';picker.accept='*/*';picker.multiple=true;
  document.body.append(picker);
  const input=document.querySelector('textarea');
  input.placeholder='Type a message ...';
  const strip=document.createElement('section');
  input.before(strip);
  picker.onchange=()=>{
   for(const file of picker.files) {
    const tile=document.createElement('div');
    tile.style.cssText='width:64px;height:64px';
    tile.innerHTML='<div></div><div style="width:18px;height:18px"></div>';
    if(!file.type.startsWith('image/')) tile.firstChild.textContent=file.name;
    strip.append(tile);
   }
  };
  input.addEventListener('input',()=>{if(!input.value)strip.replaceChildren()});
  requests.length=0;
 });
 const picker=page.locator('input[type=file]');
 const picture={name:'example.png',mimeType:'image/png',buffer:Buffer.from('image bytes')};
 const doc={name:'read me.pdf',mimeType:'application/pdf',buffer:Buffer.from('pdf bytes')};
 const paths=[picture,doc,{...picture,name:'remove.png'}].map(f=>{
  const dest=path.join(scratch,f.name);
  fs.writeFileSync(dest,f.buffer);
  return dest;
 });
 await picker.setInputFiles(paths);
 await page.evaluate(()=>document.querySelector('section').lastChild.remove());
 assert.equal(await page.evaluate(()=>requests.length),0);
 await box.fill('With files');
 await page.locator('button').click();
 await page.waitForFunction(()=>requests.length===3);
 const batch=await page.evaluate(()=>requests);
 assert.deepEqual(batch[2].names,['example.png','read me.pdf']);
 assert.equal(batch[0].data,picture.buffer.toString('base64'));
 assert.equal(batch[1].data,doc.buffer.toString('base64'));
 await picker.setInputFiles(paths[1]);
 await page.locator('button').click();
 await page.waitForFunction(()=>requests.length===5);
 assert.deepEqual(await page.evaluate(()=>requests[4].names),['read me.pdf']);
 assert.equal(await page.evaluate(()=>requests[4].text),'');
 console.log('Edge fixture passed');
 } finally {await browser.close();fs.rmSync(scratch,{recursive:true,force:true})}
})().catch(e=>{console.error(e);process.exitCode=1});
