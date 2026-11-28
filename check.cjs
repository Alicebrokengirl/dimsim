// Real browser acceptance check with Edge on an ephemeral loopback port.
const {spawn}=require('node:child_process'),fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {pathToFileURL}=require('node:url'),assert=require('node:assert/strict');
const wait=ms=>new Promise(r=>setTimeout(r,ms));
async function run(){
  const out=path.join(__dirname,'captures');fs.mkdirSync(out,{recursive:true});
  const profile=fs.mkdtempSync(path.join(os.tmpdir(),'dym-check-'));
  const edge=process.env.DYM_EDGE||'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
  const p=spawn(edge,['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
  let n=0,session,ws;const pending=new Map(),errors=[];
  function send(method,params={},sid=session){return new Promise((res,rej)=>{const id=++n;pending.set(id,[res,rej]);ws.send(JSON.stringify({id,method,params,...(sid?{sessionId:sid}:{})}));});}
  async function js(expression){const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.text);return r.result.value;}
  async function shot(name){const r=await send('Page.captureScreenshot',{format:'png'});fs.writeFileSync(path.join(out,name+'.png'),Buffer.from(r.data,'base64'));}
  async function space(){for(const type of ['keyDown','keyUp'])await send('Input.dispatchKeyEvent',{type,key:' ',code:'Space',windowsVirtualKeyCode:32});}
  const deadline=setTimeout(()=>{p.kill();throw Error('Browser check timed out');},55000);
  try{
    const portFile=path.join(profile,'DevToolsActivePort');for(let k=0;k<100 && !fs.existsSync(portFile);k++)await wait(100);
    const [port,suffix]=fs.readFileSync(portFile,'utf8').trim().split(/\r?\n/);
    ws=new WebSocket(`ws://127.0.0.1:${port}${suffix}`);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
    ws.onmessage=ev=>{const msg=JSON.parse(ev.data);if(msg.method==='Runtime.exceptionThrown')errors.push(msg.params.exceptionDetails.text);if(pending.has(msg.id)){const [resolve,reject]=pending.get(msg.id);pending.delete(msg.id);msg.error?reject(Error(msg.error.message)):resolve(msg.result);}};
    const target=(await send('Target.createTarget',{url:'about:blank'})).targetId;session=(await send('Target.attachToTarget',{targetId:target,flatten:true})).sessionId;
    await send('Runtime.enable');await send('Page.enable');await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
    await send('Page.navigate',{url:pathToFileURL(path.join(__dirname,'index.html')).href});
    for(let k=0;k<80 && !(await js("document.readyState==='complete' && !!window.DYM_SCENE && !!document.getElementById('stage')"));k++)await wait(100);
    assert.ok(await js("[...document.images].every(im=>im.complete&&im.naturalWidth>0)"));
    assert.ok(await js("document.querySelector('aside').getBoundingClientRect().left >= document.querySelector('.stage').getBoundingClientRect().right"));
    await shot('01-ready');await space();await wait(2300);await shot('02-flow');await space();
    const paused=await js("document.getElementById('duration').textContent");await wait(1100);assert.equal(await js("document.getElementById('duration').textContent"),paused);
    await space();await wait(3700);assert.ok(await js("document.body.classList.contains('alarm') && document.getElementById('sample-time').textContent==='5 с'"));await shot('03-alarm');
    await wait(10000);assert.equal(await js("document.getElementById('play-text').textContent"),'Повторити');
    await js("document.getElementById('play').click()");assert.ok(await js("!document.body.classList.contains('alarm')"));
    await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});await wait(300);assert.ok(await js('document.documentElement.scrollWidth<=innerWidth'));assert.deepEqual(errors,[]);
    console.log('SHOWCASE_OK offline assets, start, flow, pause/resume, measured alarm, replay and mobile width');
  }finally{clearTimeout(deadline);if(ws?.readyState===WebSocket.OPEN){await Promise.race([send('Browser.close',{},null).catch(()=>{}),wait(1000)]);ws.close();}p.kill();await wait(500);try{fs.rmSync(profile,{recursive:true,force:true});}catch{}}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
