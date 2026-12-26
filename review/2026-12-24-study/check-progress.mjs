import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const html = fs.readFileSync(new URL('../../cloud/mobile.html', import.meta.url), 'utf8');
const source = html.slice(html.indexOf('async function submitQuestion'), html.indexOf('function wav(samples)'));

test('last voice timing separates the browser wait from local transcription', () => {
  const node = {hidden:true};
  const render = html.slice(html.indexOf('function showVoiceTiming'),html.indexOf('async function api'));
  const ctx = {$:key=>{assert.equal(key,'voice-timing');return node}};
  vm.runInNewContext(render,ctx);
  ctx.showVoiceTiming({captured:1000,upload:1200,transcribed:4200,asr:2400,sent:4300,shown:4900,played:5100});
  assert.equal(node.hidden,false);
  assert.match(node.textContent,/Recording prep 0\.20 s · Transcribing 3\.00 s \(2\.40 s on the laptop\) · Answer 0\.60 s · Text to playback 0\.20 s/);
  ctx.showVoiceTiming(null);
  assert.equal(node.hidden,true);
  assert.equal(node.textContent,'');
});

for (const stopped of [false, true]) {
  test(stopped ? 'Stop suppresses late progress and reply' : 'slow chat shows progress until reply', async () => {
    const elements = {question:{}, answer:{}, chat:{}, "share-screen":{hidden:true}};
    const states = [];
    let finish, progress, cleared = false;
    const context = {
      request:null, requestId:null, authenticating:false, conversation:false, lastAudio:null,
      generation:0, laptop:true, sharedRetry:null, playerSource:null, AbortController,
      crypto:{randomUUID:()=> 'fake'}, $:key=>elements[key],
      ownerPhrase:()=>false, stopPhrase:()=>false, cancelTurn(){}, archiveExchange(){},
      controls(){}, queueListen(){}, state:(mode,text)=>states.push([mode,text]),
      api:()=>new Promise(resolve=>{ finish=resolve }),
      setTimeout(fn,ms){assert.equal(ms,7000);progress=fn;return 1},
      clearTimeout(id){assert.equal(id,1);cleared=true}
    };
    const pending = vm.runInNewContext(source+"\nsubmitQuestion('test',false)",context);
    if(stopped) context.generation++;
    progress();
    assert.equal(states.length,stopped ? 1 : 2);
    if(!stopped) assert.match(states.at(-1)[1],/Still working/);
    finish({text:'Done'});
    await pending;
    assert.ok(cleared);
    assert.equal(elements.answer.textContent,stopped ? '' : 'Done');
    assert.equal(states.at(-1)[0],stopped ? 'thinking' : 'ready');
  });
}

test('Interrupt and talk aborts the old turn before starting the microphone', () => {
  const player = {onended() {}, stop() { calls.push('stop audio') }, disconnect() {}};
  const controller = new AbortController();
  const interrupt = {};
  const calls = [];
  const question = {textContent:'Which subject?'};
  const context = {
    document:{hidden:false}, playerSource:player, request:controller, requestId:'old',
    conversation:true, generation:4, lastAudio:'old audio',
    $:key=>({'interrupt-voice':interrupt, auth:{hidden:true}, question})[key],
    stopCapture(){ calls.push('stop capture') },
    api(path, body){ calls.push([path, body.id]); return Promise.resolve() },
    beginConversation(){
      assert.equal(context.playerSource,null);
      assert.equal(context.generation,5);
      assert.ok(controller.signal.aborted);
      calls.push('start microphone');
    }
  };
  const take = (start, end) => html.slice(html.indexOf(start), html.indexOf(end));
  vm.runInNewContext(take('function silence()', 'function stopCapture()') +
    take('function cancelTurn()', 'function locked()') +
    take("$('interrupt-voice').onclick", 'noisyRoomButton.onclick='), context);
  interrupt.onclick();
  assert.deepEqual(calls,['stop capture','stop audio',['/stop','old'],'start microphone']);
  assert.equal(question.textContent,'Which subject?');
});
