// Synthetic DOM/media/network only. No credentials, sensors or provider access.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('cloud/mobile.html','utf8').match(/<script nonce="__NONCE__">([\s\S]*?)<\/script>/)[1];
const flush=async()=>{for(let i=0;i<18;i++)await new Promise(setImmediate)};
function env(o={}){
 const els={},events={},calls=[],timers=new Map(),intervals=new Map(),players=[],contexts=[],tracks=[];let id=0,now=0,level=0,rec=null,serial=0;
 const node=()=>({children:[],textContent:'',style:{},listeners:{},addEventListener(name,handler){this.listeners[name]=handler},append(child){child.parent=this;this.children.push(child)},replaceChildren(){this.children=[]},get firstElementChild(){return this.children[0]},remove(){this.parent.children.splice(this.parent.children.indexOf(this),1)}});
 const el=n=>els[n]??=Object.assign(node(),{hidden:['chat','session','composer','share-screen','screen-view','screen-viewport','screen-tools','screen-image','screen-form'].includes(n),disabled:false,value:'',open:false,attrs:{},dataset:{},setAttribute(k,v){this.attrs[k]=v},removeAttribute(k){delete this[k]},focus(){this.focused=true;this.onfocus?.()},blur(){if(this.focused){this.focused=false;this.onblur?.()}}});
 class Context{constructor(){this.state='suspended';contexts.push(this)}async resume(){if(o.suspended){this.state='suspended';return}if(o.hangAudio)return new Promise(()=>{});if(this.state==='closed')throw Error('Closed');this.state='running'}async close(){this.state='closed'}async decodeAudioData(){return {duration:1}}createMediaStreamSource(){return {connect(){},disconnect(){}}}createAnalyser(){return {fftSize:2048,connect(){},disconnect(){},getFloatTimeDomainData(a){a.fill(level)}}}createBufferSource(){const p={connect(){},disconnect(){},start(){this.started=true},stop(){this.stopped=true}};players.push(p);return p}}
 class Recorder{static isTypeSupported(){return true}constructor(){this.mimeType='audio/mp4';this.state='inactive';rec=this}start(){this.state='recording'}stop(){if(this.state!=='recording')return;this.state='inactive';queueMicrotask(()=>{this.ondataavailable({data:new Blob(['FAKE'])});this.onstop()})}}
 const document={body:{dataset:{}},hidden:false,getElementById:el,createElement:node,addEventListener:(n,f)=>events[n]=f},window={isSecureContext:true,AudioContext:Context,MediaRecorder:Recorder,OfflineAudioContext:true,addEventListener:(n,f)=>events[n]=f};
 const navigator={credentials:{async get(){if(o.delayedAuth)await o.delayedAuth;return {id:'fake',rawId:new Uint8Array(1),response:{clientDataJSON:new Uint8Array(1),authenticatorData:new Uint8Array(1),signature:new Uint8Array(1)},getClientExtensionResults(){return {}}}}},mediaDevices:{async getUserMedia(){if(o.delayedMic)await o.delayedMic;if(o.micError)throw Object.assign(Error('Denied'),{name:'NotAllowedError'});const t={stopped:false,stop(){this.stopped=true}};tracks.push(t);return {getTracks:()=>[t]}}}};
 const context=vm.createContext({document,window,navigator,location:{hash:'',pathname:'/'},history:{replaceState(){}},AudioContext:Context,MediaRecorder:Recorder,OfflineAudioContext:class{createBufferSource(){return {connect(){},start(){}}}async startRendering(){return {getChannelData:()=>new Float32Array(16000)}}},crypto:{randomUUID:()=> (++serial).toString(16).padStart(32,'0')},Blob,URL,Image:class{async decode(){if(o.decodePending)await o.decodePending}},Uint8Array,Float32Array,ArrayBuffer,DataView,AbortController,atob,btoa,queueMicrotask,performance:{now:()=>now},
 setTimeout:(f,t)=>{timers.set(++id,{f,t});return id},clearTimeout:i=>timers.delete(i),setInterval:f=>{intervals.set(++id,f);return id},clearInterval:i=>intervals.delete(i),
 fetch:async(path,config)=>{calls.push({path,config});if(path==='/chat'&&o.delayedChat)await o.delayedChat;if(path==='/transcribe'&&o.delayedTranscript)await o.delayedTranscript;
 if(path==='/screen/frame'&&o.frameFailures>0){o.frameFailures--;throw Error('Synthetic frame interruption')}
 if(path==='/screen/frame'&&o.frameStatus)return {ok:false,status:o.frameStatus};
 if(path==='/screen/frame'&&o.screenPhase==='active'){
  const revision=o.frameRevision??1;
  if(JSON.parse(config.body).after!==revision)
   return {ok:true,headers:{get:name=>name==='X-LYA-Frame'?String(revision):'image/jpeg'},blob:async()=>new Blob(['FAKE'])};
  return {ok:true,headers:{get:()=> 'application/json'},json:async()=>({phase:'live'})};
 }
 if(path==='/screen/input'){
  if(o.inputPending)await o.inputPending;
  return {ok:true,json:async()=>({phase:'active',applied:o.inputApplied!==false})};
 }
 if(path.startsWith('/screen/'))return {headers:{get:()=> 'application/json'},ok:true,json:async()=>({phase:o.screenPhase,reason:o.screenEnd})};
 const body=path==='/session'?{expires_in:850,owner_verified:false,voice_available:o.voice!==false,laptop_screen_available:o.screen}:path==='/chat'?{text:'Synthetic reply',...(o.noAudio?{voice_unavailable:true}:{audio:btoa('FAKE')})}:path==='/transcribe'?{text:o.transcript??'A synthetic question'}:path==='/auth/begin'?{ticket:'fake',phase:'get',publicKey:{challenge:'YQ',allowCredentials:[]}}:path==='/auth/share-screen'?{share:'fake-share'}:{};
 const code=path==='/transcribe'&&o.transcriptError?429:path==='/session'&&o.sessionExpired?401:200;return {ok:code===200,status:code,json:async()=>code===200?body:{error:'Synthetic limit'}}}});
 vm.runInContext(source,context);
 return {el,events,calls,timers,players,tracks,contexts,document,o,context,run:s=>vm.runInContext(s,context),rec:()=>rec,count:p=>calls.filter(c=>c.path===p).length,
 async timer(ms){const e=[...timers].find(([,v])=>v.t===ms);assert.ok(e,'Timer '+ms);timers.delete(e[0]);e[1].f();await flush()},
 feed(v,n){level=v;for(let i=0;i<n;i++){now+=80;for(const f of [...intervals.values()])f()}},async question(){this.feed(.04,20);this.feed(0,40);await flush()}};
}
let passed=0;async function test(n,f){await f();passed++;console.log('PASS '+n)}
async function main(){
 await test('automatic valid-session listening',async()=>{const e=env();await flush();assert.equal(e.rec().state,'recording');assert.equal(e.el('composer').hidden,false);assert.equal(e.el('presence').attrs['aria-pressed'],'true')});
 await test('quiet pause keeps voice without sending silence',async()=>{const e=env();await flush();e.feed(0,300);await flush();assert.equal(e.rec().state,'recording');assert.equal(e.count('/transcribe'),0)});
 await test('bounded silence rotates without provider use',async()=>{const e=env();await flush();await e.timer(120000);assert.equal(e.count('/transcribe'),0);await e.timer(100);assert.equal(e.rec().state,'recording')});
 await test('pause-based submit, reply, automatic relisten',async()=>{const e=env();await flush();e.feed(.04,20);e.feed(0,10);await flush();assert.equal(e.count('/chat'),0);e.feed(0,35);await flush();assert.equal(e.count('/chat'),1);assert.equal(e.rec().state,'inactive');assert.ok(e.players.at(-1).started);e.players.at(-1).onended();await e.timer(100);assert.equal(e.rec().state,'recording')});
 await test('unfinished long speech discarded then recovers',async()=>{const e=env();await flush();e.feed(.04,10);await e.timer(120000);assert.equal(e.count('/transcribe'),0);await e.timer(100);assert.equal(e.rec().state,'recording')});
 await test('typing releases microphone',async()=>{const e=env();await flush();e.el('text').focus();await flush();assert.ok(e.tracks.every(t=>t.stopped));assert.equal(e.run('conversation'),false);assert.equal(e.document.body.dataset.state,'typing')});
 await test('typed Enter sends with spoken false',async()=>{const e=env();await flush();e.el('text').focus();e.el('text').value='My typed question';e.el('text').onkeydown({key:'Enter',isComposing:false,preventDefault(){}});await flush();assert.equal(JSON.parse(e.calls.find(c=>c.path==='/chat').config.body).spoken,false);assert.equal(e.el('answer').textContent,'Synthetic reply');assert.equal(e.el('text').value,'');assert.equal(e.players.length,0)});
 await test('IME Enter does not submit',async()=>{const e=env();await flush();e.el('text').focus();e.el('text').value='தமிழ்';e.el('text').onkeydown({key:'Enter',isComposing:true,preventDefault(){throw Error('IME')}});assert.equal(e.count('/chat'),0)});
 await test('empty composer blur resumes voice',async()=>{const e=env();await flush();e.el('text').focus();await flush();e.el('text').blur();await e.timer(100);assert.equal(e.rec().state,'recording')});
 await test('crystal switches typing to voice preserving draft',async()=>{const e=env();await flush();e.el('text').focus();e.el('text').value='draft';await e.el('presence').onclick();await flush();assert.equal(e.rec().state,'recording');assert.equal(e.el('text').value,'draft')});
 await test('owner phrase opens passkey flow, never model',async()=>{const e=env();await flush();e.el('text').focus();await e.run("submitQuestion('LYA, owner mode',false)");assert.equal(e.el('session').open,true);assert.ok(e.el('owner').focused);assert.equal(e.count('/chat'),0);await e.el('owner').onclick();await flush();assert.equal(JSON.parse(e.calls.find(c=>c.path==='/auth/begin').config.body).mode,'owner')});
 await test('spoken stop cancels without model',async()=>{const e=env({transcript:'LYA, stop'});await flush();await e.question();assert.equal(e.run('conversation'),false);assert.equal(e.count('/chat'),0);assert.ok(e.tracks.every(t=>t.stopped))});
 await test('crystal interrupts reply and resumes',async()=>{const e=env();await flush();await e.question();await e.el('presence').onclick();assert.ok(e.players.at(-1).stopped);await e.el('presence').onclick();await flush();assert.equal(e.rec().state,'recording')});
 await test('missing reply audio keeps text and voice mode',async()=>{const e=env({noAudio:true});await flush();await e.question();assert.equal(e.el('answer').textContent,'Synthetic reply');await e.timer(100);assert.equal(e.rec().state,'recording')});
 await test('blocked autoplay has crystal recovery and typing',async()=>{const e=env({suspended:true});await flush();assert.equal(e.rec(),null);assert.match(e.el('status').textContent,/crystal/);assert.equal(e.el('composer').hidden,false);e.o.suspended=false;await e.el('presence').onclick();await flush();assert.equal(e.rec().state,'recording')});
 await test('pending autoplay promise times out visibly',async()=>{const e=env({hangAudio:true});await flush();await e.timer(1500);assert.match(e.el('status').textContent,/crystal/);assert.equal(e.el('composer').hidden,false)});
 await test('microphone denial supports retry',async()=>{const e=env({micError:true});await flush();assert.match(e.el('status').textContent,/microphone/);e.o.micError=false;await e.el('presence').onclick();await flush();assert.equal(e.rec().state,'recording')});
 await test('late microphone grant after cancellation released',async()=>{let release;const e=env({delayedMic:new Promise(r=>release=r)});await flush();e.run('pause()');release();await flush();assert.ok(e.tracks.every(t=>t.stopped));assert.equal(e.rec(),null)});
 await test('stale reply discarded after typing',async()=>{let release;const e=env({delayedChat:new Promise(r=>release=r)});await flush();await e.question();e.el('text').focus();release();await flush();assert.equal(e.el('answer').textContent,'');assert.equal(e.players.length,0);assert.ok(e.count('/stop')>0)});
 await test('stale transcript discarded after pause',async()=>{let release;const e=env({delayedTranscript:new Promise(r=>release=r)});await flush();await e.question();e.run('pause()');release();await flush();assert.equal(e.count('/chat'),0)});
 await test('quota failure does not auto-retry',async()=>{const e=env({transcriptError:true});await flush();await e.question();assert.match(e.el('status').textContent,/Type below/);assert.equal(e.count('/transcribe'),1);assert.equal(e.run('conversation'),false)});
 await test('session expiry releases media and clears draft',async()=>{const e=env();await flush();e.el('text').value='draft';await e.timer(850000);assert.equal(e.el('text').value,'');assert.equal(e.el('chat').hidden,true);assert.ok(e.tracks.every(t=>t.stopped))});
 await test('background clears media, reply and draft',async()=>{const e=env();await flush();e.el('text').value='draft';e.document.hidden=true;e.events.visibilitychange();await flush();assert.ok(e.tracks.every(t=>t.stopped));assert.ok(e.contexts.every(c=>c.state==='closed'));assert.equal(e.el('text').value,'');assert.equal(e.el('answer').textContent,'')});
 await test('explicit pause survives hide and restore',async()=>{const e=env();await flush();e.run('pause()');e.document.hidden=true;e.events.visibilitychange();e.document.hidden=false;e.events.visibilitychange();await flush();assert.equal(e.run('conversation'),false)});
 await test('pagehide cleanup and bfcache auth recheck',async()=>{const e=env();await flush();e.events.pagehide();await flush();assert.ok(e.tracks.every(t=>t.stopped));e.o.sessionExpired=true;e.events.pageshow({persisted:true});await flush();assert.equal(e.el('chat').hidden,true)});
 await test('no voice still permits text chat',async()=>{const e=env({voice:false});await flush();assert.equal(e.el('composer').hidden,false);assert.equal(e.el('presence').disabled,true);e.el('text').focus();e.el('text').value='hello';e.el('composer').onsubmit({preventDefault(){}});await flush();assert.equal(e.el('answer').textContent,'Synthetic reply')});
 await test('exact commands and WAV format preserved',async()=>{const e=env();await flush();const b=e.run('wav(new Float32Array([-1,0,1]))'),v=new DataView(b);assert.equal(b.byteLength,50);assert.equal(v.getUint32(24,true),16000);assert.equal(v.getInt16(44,true),-32768);assert.equal(e.run("ownerPhrase('do not verify owner')"),false);assert.equal(e.run("stopPhrase('please explain stop signs')"),false);assert.ok(!/localStorage|indexedDB|serviceWorker/.test(source))});
 await test('backgrounded authentication releases sign-in for retry',async()=>{let release;const e=env({voice:false,delayedAuth:new Promise(r=>release=r)});await flush();const auth=e.el('owner').onclick();await flush();e.document.hidden=true;e.events.visibilitychange();release();await auth;await flush();assert.equal(e.run('authenticating'),false);assert.equal(e.el('sign').disabled,false);assert.equal(e.count('/auth/complete'),0);e.document.hidden=false;e.events.visibilitychange();await flush();assert.equal(e.el('composer').hidden,false)});
 await test('recent completed exchanges remain in order',async()=>{const e=env({voice:false});await flush();for(const text of ['First','Second','Third'])await e.run(`submitQuestion(${JSON.stringify(text)},false)`);assert.deepEqual(e.el('recent').children.map(n=>n.children[0].textContent),['First','Second']);assert.ok(e.el('recent').children.every(n=>n.children[1].textContent==='Synthetic reply'));assert.equal(e.el('question').textContent,'Third')});
 await test('history bounded to twelve exchanges including current',async()=>{const e=env({voice:false});await flush();for(let i=0;i<20;i++)await e.run(`submitQuestion('Question ${i}',false)`);assert.equal(e.el('recent').children.length,11);assert.equal(e.el('recent').children[0].children[0].textContent,'Question 8');assert.equal(e.el('question').textContent,'Question 19')});
 await test('history renders untrusted content as literal text',async()=>{const e=env({voice:false});await flush();await e.run(`submitQuestion('<img src=x onerror=alert(1)>',false)`);await e.run(`submitQuestion('next',false)`);const line=e.el('recent').children[0].children[0];assert.equal(line.textContent,'<img src=x onerror=alert(1)>');assert.equal(line.children.length,0)});
 await test('tap question stops listening and prefills without sending',async()=>{const e=env();await flush();await e.question();e.players.at(-1).onended();await e.timer(100);e.el('question').onclick();assert.equal(e.run('conversation'),false);assert.equal(e.run('typing'),true);assert.ok(e.tracks.every(t=>t.stopped));assert.equal(e.el('text').value,'A synthetic question');assert.match(e.el('status').textContent,/Correct/);assert.equal(e.count('/chat'),1)});
 await test('edit interrupts playing reply',async()=>{const e=env();await flush();await e.question();e.el('question').onclick();assert.ok(e.players.at(-1).stopped);assert.equal(e.el('answer').textContent,'Synthetic reply');assert.equal(e.el('text').value,'A synthetic question')});
 await test('correction resends with fresh request and preserves earlier exchange',async()=>{const e=env({voice:false});await flush();await e.run(`submitQuestion('Wrong words',false)`);e.el('question').onclick();e.el('text').value='Correct words';e.el('composer').onsubmit({preventDefault(){}});await flush();const requests=e.calls.filter(c=>c.path==='/chat').map(c=>JSON.parse(c.config.body));assert.equal(requests.length,2);assert.equal(requests[1].text,'Correct words');assert.equal(requests[1].spoken,false);assert.notEqual(requests[0].id,requests[1].id);assert.equal(e.el('recent').children[0].children[0].textContent,'Wrong words');assert.equal(e.el('question').textContent,'Correct words')});
 await test('edit during typed request cancels even if already typing',async()=>{let release;const e=env({voice:false,delayedChat:new Promise(r=>release=r)});await flush();e.el('text').focus();e.el('text').value='pending';e.el('composer').onsubmit({preventDefault(){}});await flush();e.el('question').onclick();assert.equal(e.count('/stop'),1);release();await flush();assert.equal(e.el('answer').textContent,'');assert.equal(e.el('text').value,'pending');assert.equal(e.el('recent').children.length,0);e.o.delayedChat=null;await e.run(`submitQuestion('corrected',false)`);assert.equal(e.el('recent').children.length,0)});
 await test('voice turns also enter recent conversation',async()=>{const e=env();await flush();await e.question();e.players.at(-1).onended();await e.timer(100);await e.question();assert.equal(e.el('recent').children.length,1);assert.equal(e.el('recent').children[0].children[0].textContent,'A synthetic question');assert.ok(e.players.at(-1).started)});
 await test('lock and expiry clear all history',async()=>{for(const action of ['lock','expiry']){const e=env({voice:false});await flush();await e.run(`submitQuestion('first',false)`);await e.run(`submitQuestion('second',false)`);if(action==='lock')e.el('lock').onclick();else await e.timer(850000);assert.equal(e.el('recent').children.length,0);assert.equal(e.el('question').textContent,'');assert.equal(e.el('text').value,'')}});
 await test('background and pagehide clear all history',async()=>{for(const action of ['visibilitychange','pagehide']){const e=env({voice:false});await flush();await e.run(`submitQuestion('first',false)`);await e.run(`submitQuestion('second',false)`);e.document.hidden=true;e.events[action]();assert.equal(e.el('recent').children.length,0);assert.equal(e.el('answer').textContent,'')}});
 await test('question editing blocked during authentication and when locked',async()=>{const e=env({voice:false});await flush();await e.run(`submitQuestion('first',false)`);e.run('authenticating=true;controls()');assert.equal(e.el('question').disabled,true);e.el('question').onclick();assert.equal(e.el('text').value,'');e.run('locked()');e.el('question').onclick();assert.equal(e.el('text').value,'')});
 await test('reply follows latest turn without moving someone reading history',async()=>{for(const scrollTop of [10,900]){let release;const e=env({voice:false,delayedChat:new Promise(r=>release=r)});await flush();const pending=e.run(`submitQuestion('pending',false)`);await flush();Object.assign(e.el('chat'),{scrollTop,scrollHeight:1000,clientHeight:100});release();await pending;assert.equal(e.el('chat').scrollTop,scrollTop===10?10:1000)}});
 await test('laptop screen command requires a separate passkey and local approval',async()=>{
  const e=env({voice:false,screen:true,screenPhase:'pending'});await flush();
  await e.run("submitQuestion('LYA, show the laptop screen',false)");
  assert.equal(e.el('session').open,true);assert.equal(e.count('/chat'),0);assert.equal(e.count('/auth/begin'),0);
  await e.el('share-screen').onclick();await flush();
  assert.equal(JSON.parse(e.calls.find(c=>c.path==='/auth/begin').config.body).mode,'share-screen');
  assert.equal(e.count('/auth/share-screen'),1);assert.equal(e.el('screen-image').hidden,true);
  assert.equal(e.el('composer').hidden,true);assert.match(e.el('screen-status').textContent,/Approve on the laptop/);
 });
 await test('screen typing stays separate from chat and backgrounding stops the share',async()=>{
  const e=env({voice:false,screen:true,screenPhase:'active'});await flush();await e.el('share-screen').onclick();await flush();
  assert.equal(e.el('screen-image').hidden,false);assert.match(e.el('screen-image').src,/^blob:/);
  e.el('screen-text').value='Synthetic local input';
  await e.el('screen-form').onsubmit({preventDefault(){}});
  assert.deepEqual(JSON.parse(e.calls.find(c=>c.path==='/screen/input').config.body),{share:'fake-share',text:'Synthetic local input'});
  assert.equal(e.count('/chat'),0);
  e.document.hidden=true;e.events.visibilitychange();
  assert.equal(e.count('/screen/stop'),1);assert.equal(e.el('screen-image').src,undefined);
  assert.equal(e.el('screen-view').hidden,true);assert.equal(e.el('screen-text').value,'');
 });
 await test('two failed screen responses retry within the same approval',async()=>{
  const e=env({voice:false,screen:true,screenPhase:'active',frameFailures:2});await flush();
  await e.el('share-screen').onclick();await flush();
  assert.equal(e.count('/screen/stop'),0);assert.equal(e.el('screen-image').hidden,true);
  assert.match(e.el('screen-status').textContent,/Reconnecting/);
  await e.timer(400);await e.timer(400);assert.equal(e.el('screen-image').hidden,false);assert.equal(e.count('/auth/share-screen'),1);
  e.o.screenPhase='ended';e.o.screenEnd='desktop-unavailable';await e.timer(240);
  assert.equal(e.el('screen-view').hidden,true);assert.match(e.el('status').textContent,/Windows is locked/);
 });
 await test('unchanged frames are reused and a zoomed tap hits its displayed position',async()=>{
  const e=env({voice:false,screen:true,screenPhase:'active'});await flush();
  await e.el('share-screen').onclick();await flush();
  const frame=e.el('screen-image'),url=frame.src;
  await e.timer(240);assert.equal(frame.src,url);assert.equal(e.el('screen-viewport').hidden,false);
  assert.equal(JSON.parse(e.calls.filter(c=>c.path==='/screen/frame').at(-1).config.body).after,1);
  e.o.frameRevision=2;await e.timer(350);assert.notEqual(frame.src,url);
  e.el('screen-zoom').onclick();assert.equal(e.el('screen-viewport').dataset.zoomed,'true');
  frame.getBoundingClientRect=()=>({left:-100,top:20,width:800,height:400});
  frame.onclick({clientX:100,clientY:120});await flush();
  assert.deepEqual(JSON.parse(e.calls.find(c=>c.path==='/screen/input').config.body),{share:'fake-share',x:2500,y:2500});
  e.el('screen-zoom').onclick();assert.equal(e.el('screen-viewport').scrollLeft,0);
 });
 await test('typing waits for Windows and keeps its draft and focus through a missed frame',async()=>{
  let resolve;
  const e=env({voice:false,screen:true,screenPhase:'active',inputPending:new Promise(r=>resolve=r),inputApplied:false});
  await flush();await e.el('share-screen').onclick();await flush();
  const input=e.el('screen-text');input.focus();input.value='Do not lose this';
  const sending=e.el('screen-form').onsubmit({preventDefault(){}});await flush();
  assert.equal(input.value,'Do not lose this');
  e.o.frameFailures=1;await e.timer(240);
  assert.equal(e.el('screen-form').hidden,false);assert.equal(input.focused,true);
  assert.equal(e.el('screen-image').hidden,false);
  assert.equal(e.el('screen-type').disabled,true);
  await e.timer(400);resolve();await sending;
  assert.equal(input.value,'Do not lose this');assert.match(e.el('screen-input-note').textContent,/Windows didn’t accept/);
  e.o.inputPending=null;e.o.inputApplied=true;
  await e.el('screen-form').onsubmit({preventDefault(){}});assert.equal(input.value,'');assert.equal(e.count('/screen/stop'),0);
 });
 await test('display and polling continue even if the image preload API never completes',async()=>{
  const e=env({voice:false,screen:true,screenPhase:'active',decodePending:new Promise(()=>{})});
  await flush();await e.el('share-screen').onclick();await flush();
  const old=e.el('screen-image').src;
  assert.match(old,/^blob:/);assert.equal(e.el('screen-image').hidden,false);
  e.o.frameRevision=2;await e.timer(240);
  assert.notEqual(e.el('screen-image').src,old);assert.equal(e.count('/screen/frame'),2);
 });
 await test('expired authentication stops screen polling and returns to sign-in',async()=>{
  const e=env({voice:false,screen:true,frameStatus:403});await flush();
  await e.el('share-screen').onclick();await flush();
  assert.equal(e.count('/screen/frame'),1);assert.equal(e.el('auth').hidden,false);
  assert.match(e.el('status').textContent,/Sign in again/);
 });
 await test('screen voice types a sentence into a marked field without chat',async()=>{
  const e=env({screen:true,screenPhase:'active',transcript:'LYA, in that search bar type "How does Atlas work?"'});
  await flush();await e.el('share-screen').onclick();await flush();await e.el('screen-voice').onclick();
  assert.equal(e.el('screen-voice').attrs['aria-pressed'],'true');
  const image=e.el('screen-image');image.getBoundingClientRect=()=>({left:0,top:0,width:400,height:200});
  image.onclick({clientX:200,clientY:50});assert.equal(e.count('/screen/input'),0);
  await e.question();
  assert.deepEqual(JSON.parse(e.calls.find(c=>c.path==='/screen/input').config.body),
   {share:'fake-share',x:5000,y:2500,revision:1,text:'How does Atlas work?'});
  assert.equal(e.count('/transcribe'),1);assert.equal(e.count('/chat'),0);
  assert.ok(e.tracks.every(track=>track.stopped));assert.equal(e.el('screen-voice').attrs['aria-pressed'],'false');
 });
 await test('voice close needs a tap and close all asks which window',async()=>{
  const e=env({screen:true,screenPhase:'active',transcript:'Close all'});await flush();await e.el('share-screen').onclick();await flush();
  await e.el('screen-voice').onclick();await e.question();assert.match(e.el('screen-input-note').textContent,/Which window/);
  e.o.transcript='Close this window';await e.el('screen-voice').onclick();await e.question();
  assert.equal(e.count('/screen/input'),0);assert.equal(e.el('screen-confirm-close').hidden,false);
  await e.el('screen-confirm-close').onclick();assert.deepEqual(JSON.parse(e.calls.find(c=>c.path==='/screen/input').config.body),
   {share:'fake-share',key:'close-window',revision:1});
 });
 await test('screen voice rejects a marked point when the frame changes',async()=>{
  const e=env({screen:true,screenPhase:'active',transcript:'Click this'});await flush();await e.el('share-screen').onclick();await flush();
  await e.el('screen-voice').onclick();const image=e.el('screen-image');
  image.getBoundingClientRect=()=>({left:0,top:0,width:400,height:200});image.onclick({clientX:200,clientY:50});
  e.o.frameRevision=2;await e.timer(240);await e.question();assert.equal(e.count('/screen/input'),0);
  assert.match(e.el('screen-input-note').textContent,/screen changed/);
 });
 await test('backgrounding during screen transcription cannot type after returning',async()=>{
  let release;const e=env({screen:true,screenPhase:'active',transcript:'Type private fixture',delayedTranscript:new Promise(r=>release=r)});
  await flush();await e.el('share-screen').onclick();await flush();await e.el('screen-voice').onclick();await e.question();
  assert.equal(e.count('/transcribe'),1);e.document.hidden=true;e.events.visibilitychange();release();await flush();
  assert.equal(e.count('/screen/input'),0);assert.equal(e.count('/chat'),0);assert.equal(e.count('/screen/stop'),1);
 });
 const result={success:true,synthetic_client_checks:passed,real_browser:false,real_audio:false,provider_call:false};fs.writeFileSync(process.argv[2]||'review/2026-10-12-mobile-natural/client-validation.json',JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify(result));
}
main().catch(e=>{console.error(e);process.exitCode=1});
