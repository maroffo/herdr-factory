import test from 'node:test';
import assert from 'node:assert/strict';
import factory from '../pi/extensions/factory.ts';

const worker = {name:'test', address:'host/t1', turn:2, created:123, children:[], status:'done'};
async function invoke(input, confirm=true) {
  const commands = {}, calls = [];
  factory({registerCommand:(k,v)=>commands[k]=v, exec:async (_,args)=>{
    calls.push(args);
    if(args[0]==='release' && args[1]==='plan') return {code:0,stdout:`Ticket: ${'c'.repeat(64)}`};
    if(args[0]==='trial' && args[1]==='plan') return {code:0,stdout:`${args[2]}.json ${'b'.repeat(64)}\n${args[2]}.brief.json ${'c'.repeat(64)}`};
    return {code:0,stdout:JSON.stringify(args[0]==='status'?{workers:[worker],machines:[]}:worker)};
  }});
  const ui = {confirm:async()=>confirm,notify:(message,type)=>assert.notEqual(type,'error',message),
    select:async(_,options)=>options.find(x=>x.startsWith('host/')) || 'inspect'};
  await commands.factory.handler(input,{hasUI:true,cwd:'/local',ui});
  return calls;
}

test('English wizard, remote host and tab policy',async()=>{
  const commands = {}, calls = [];
  factory({registerCommand:(k,v)=>commands[k]=v,exec:async(_,args)=>{
    calls.push(args);
    return {code:0,stdout:JSON.stringify({workers:[],machines:[{name:'remote',state:'connected'}]})};
  }});
  const choices = ['+ New task','remote','Orchestrator only'];
  const ui = {select:async(_,options)=>options.find(x=>x===choices[0] && choices.shift()),
    input:async title=>title.startsWith('Absolute')?'/repo':'demo',editor:async()=> 'task',
    confirm:async title=>title.startsWith('Check providers'),notify:(_,type)=>assert.notEqual(type,'error')};
  await commands.factory.handler('',{hasUI:true,cwd:'/local',ui});
  assert.deepEqual(calls.at(-1),['start','--on','remote','--cwd','/repo','--name','demo','--tabs','root','--','task']);
});
test('shadow views never launch a worker',async()=>{
  for(const view of ['scan','prs','reviews','backlog'])
    assert.deepEqual(await invoke(`${view} example/repo`),[[view,'example/repo']]);
});
test('organization, project and controller views are read-only commands',async()=>{
  assert.deepEqual(await invoke('scan org:example'),[['scan','org:example']]);
  assert.deepEqual(await invoke('backlog project:example/23'),[['backlog','project:example/23']]);
  assert.deepEqual(await invoke('bridles'),[['bridles']]);
});
test('supervised release confirms the exact ticket for a single live action',async()=>{
  const head='a'.repeat(40);
  assert.deepEqual(await invoke(`release status ${head}`),[['release','status',head]]);
  assert.deepEqual(await invoke(`release step ${head}`,false),[['release','plan',head]]);
  assert.deepEqual(await invoke(`release step ${head}`),[['release','plan',head],['release','step',head,'--ticket','c'.repeat(64)]]);
});
test('lab is read-only by default and requires confirmation for a synthetic run',async()=>{
  assert.deepEqual(await invoke('lab'),[['lab','status']]);
  assert.deepEqual(await invoke('lab run',false),[]);
  assert.deepEqual(await invoke('lab run'),[['lab','run','--synthetic']]);
});
test('trial execution and offline preflight confirm separate digests',async()=>{
  const key='a'.repeat(24);
  for(const [op,hex] of [['run','b'],['preflight','c']]) {
    assert.deepEqual(await invoke(`trial ${op} ${key}`,false),[['trial','plan',key]]);
    assert.deepEqual(await invoke(`trial ${op} ${key}`),[['trial','plan',key],['trial',op,key,'--digest',hex.repeat(64)]]);
  }
});
test('QA run requires confirmation of the exact plan',async()=>{
  const commands = {}, calls = [];
  const spec = {profile:'demo',runner:'native',target:'fixture',commit:'abc',build:'sha256:test',journeys:[],plan_hash:'hash'};
  factory({registerCommand:(k,v)=>commands[k]=v,exec:async(_,args)=>{
    calls.push(args);
    return {code:0,stdout:JSON.stringify(spec)};
  }});
  for(const confirm of [false,true]) {
    calls.length=0;
    await commands.factory.handler('qa run demo',{hasUI:true,cwd:'/local',ui:{
      confirm:async(_,message)=>confirm && message.includes('fixture'),notify:(_,type)=>assert.notEqual(type,'error')}});
    assert.deepEqual(calls[0],['qa','plan','demo','--json']);
    assert.equal(calls.length,confirm?2:1);
    if(confirm) assert.deepEqual(calls[1],['qa','run','demo','--plan-hash','hash']);
  }
});
test('loops never fall through to a new task; tick and unlock require confirmation',async()=>{
  assert.deepEqual(await invoke('loops status'),[['loops','status']]);
  assert.deepEqual(await invoke('loops stop'),[['loops','stop']]);
  for(const op of ['tick','go']) {
    assert.deepEqual(await invoke(`loops ${op}`,false),[]);
    assert.deepEqual(await invoke(`loops ${op}`),[['loops',op]]);
  }
});
test('dashboard inspection does not send anything',async()=>{
  assert.deepEqual(await invoke(''),[['status','--json'],['inspect','--','host/t1']]);
});
test('remote path, literal task and multiline text',async()=>{
  const task = 'Fix "this"; $(false)\n--name not-an-option';
  assert.deepEqual(await invoke('start --on host --cwd "/my dir" '+task),
    [['start','--on','host','--cwd','/my dir','--',task]]);
});
test('actions require confirmation',async()=>{
  for(const action of ['resume test go','stop test','pause test'])
    assert.deepEqual(await invoke(action,false),[['inspect','--','test']]);
  assert.deepEqual(await invoke('start example',false),[]);
});
test('resume uses inspected identity and address',async()=>{
  assert.deepEqual((await invoke('resume test next')).at(-1),['resume','--created','123','--turn','2','--','host/t1','next']);
});
