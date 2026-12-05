const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function load(fetch) {
  const source=fs.readFileSync('static/app.js','utf8');
  const scheduled=[],cleared=[];
  const context=vm.createContext({fetch,AbortController,TypeError,t:text=>text,
    setTimeout:(callback,delay)=>{scheduled.push({callback,delay});return scheduled.length;},
    clearTimeout:handle=>cleared.push(handle)});
  vm.runInContext(source.slice(source.indexOf('async function api('),source.indexOf('function toast(')),context);
  return {api:context.api,scheduled,cleared};
}

test('request returns server data and clears its deadline',async()=>{
  const calls=[];
  const client=load(async(...args)=>{calls.push(args);return {ok:true,json:async()=>({saved:true})};});
  assert.equal((await client.api('tasks','POST',{title:'Семинар'})).saved,true);
  assert.equal(calls.length,1);
  assert.equal(calls[0][0],'/api/tasks');
  assert.equal(calls[0][1].body,JSON.stringify({title:'Семинар'}));
  assert.equal(client.scheduled[0].delay,30000);
  assert.deepEqual(client.cleared,[1]);
});

test('an overdue mutation is aborted once and never automatically repeated',async()=>{
  let calls=0;
  const client=load((url,{signal})=>new Promise((resolve,reject)=>{
    calls++;signal.addEventListener('abort',()=>reject(Object.assign(new Error('aborted'),{name:'AbortError'})));
  }));
  const pending=client.api('ai/actions/7/confirm','POST',{});
  client.scheduled[0].callback();
  await assert.rejects(pending,/проверь результат перед повторной отправкой/);
  assert.equal(calls,1);
  assert.deepEqual(client.cleared,[1]);
});

test('chat has a longer deadline and body-read abort remains a timeout',async()=>{
  const client=load(async()=>({ok:true,json:async()=>{throw Object.assign(new Error('aborted'),{name:'AbortError'});}}));
  await assert.rejects(client.api('chat','POST',{message:'Привет'}),/Сервер долго отвечает/);
  assert.equal(client.scheduled[0].delay,105000);
  assert.deepEqual(client.cleared,[1]);
});

test('HTML, connectivity failures and server errors produce usable messages',async()=>{
  const cases=[
    [async()=>({ok:false,json:async()=>{throw new SyntaxError('HTML');}}),/непонятный ответ/],
    [async()=>{throw new TypeError('Failed to fetch');},/Проверь подключение/],
    [async()=>({ok:false,json:async()=>({error:'Нужен вход'})}),/Нужен вход/],
  ];
  for(const [fetch,expected] of cases){
    const client=load(fetch);
    await assert.rejects(client.api('state'),expected);
    assert.deepEqual(client.cleared,[1]);
  }
});
