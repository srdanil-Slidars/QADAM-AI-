const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function load(request) {
  const nodes={};
  for(const selector of ['#themeToggle','#mobileMenu','#mainNav','#moreNav']){
    nodes[selector]={disabled:false,classList:{remove(){}},setAttribute(key,value){this[key]=value;}};
  }
  nodes['#languageSelect']={};
  const root={nodeType:1,querySelectorAll:()=>[],closest:()=>false,hasAttribute:()=>false};
  const notices=[];
  const document={body:root,documentElement:{dataset:{theme:'light'}},querySelector:selector=>nodes[selector]||null,
    querySelectorAll:()=>[],getElementById:()=>null,createTreeWalker:()=>({nextNode:()=>false})};
  const context=vm.createContext({NodeFilter:{SHOW_TEXT:4},document,testApi:request,notices});
  vm.runInContext(fs.readFileSync('static/i18n.js','utf8'),context);
  const source=fs.readFileSync('static/app.js','utf8');
  vm.runInContext(source.slice(0,source.indexOf("document.addEventListener('click'")),context);
  vm.runInContext(source.slice(source.indexOf("$('#themeToggle').onclick="),source.indexOf("$('#mobileMenu').onclick=")),context);
  vm.runInContext(source.slice(source.indexOf("$('#languageSelect').onchange=")),context);
  vm.runInContext("state={settings:{theme:'light',language:'ru'},tasks:[]}; api=testApi; toast=message=>notices.push(message);",context);
  return {nodes,context,document,notices};
}

test('changing language during a pending theme save keeps the selected theme',async()=>{
  let finishTheme;
  const client=load((url,method,data)=>data.theme?new Promise(resolve=>{finishTheme=resolve;}):Promise.resolve({ok:true}));
  const pending=client.nodes['#themeToggle'].onclick();
  assert.equal(client.document.documentElement.dataset.theme,'dark');
  await client.nodes['#languageSelect'].onchange({target:{value:'en'}});
  assert.equal(client.document.documentElement.dataset.theme,'dark');
  assert.equal(client.nodes['#themeToggle'].ariaLabel,'Switch to light theme');
  finishTheme({ok:true});await pending;
  assert.equal(vm.runInContext('state.settings.theme',client.context),'dark');
  assert.equal(client.nodes['#themeToggle'].disabled,false);
});

test('a failed theme save restores both display and state after a language change',async()=>{
  let failTheme;
  const client=load((url,method,data)=>data.theme?new Promise((resolve,reject)=>{failTheme=reject;}):Promise.resolve({ok:true}));
  const pending=client.nodes['#themeToggle'].onclick();
  await client.nodes['#languageSelect'].onchange({target:{value:'en'}});
  failTheme(Error('Test network failure'));await pending;
  assert.equal(client.document.documentElement.dataset.theme,'light');
  assert.equal(vm.runInContext('state.settings.theme',client.context),'light');
  assert.equal(client.nodes['#themeToggle'].ariaLabel,'Switch to dark theme');
  assert.equal(client.nodes['#themeToggle'].disabled,false);
  assert.deepEqual(client.notices,['Test network failure']);
});

test('task accessibility labels translate starter copy while preserving student text',()=>{
  const client=load(()=>Promise.resolve({ok:true}));
  for(const [language,expected] of [['en','Mark complete: Plan the study week'],['kk','Орындау: Оқу аптасына жоспар құру']]){
    vm.runInContext(`QadamI18n.set('${language}',false)`,client.context);
    const label=vm.runInContext("taskAccessibleLabel({title:'Составить план на учебную неделю',category:'Учёба',done:false})",client.context);
    assert.equal(label,expected);
    const own=vm.runInContext("taskAccessibleLabel({title:'Мои заметки <семинар>',category:'Моя задача',done:false})",client.context);
    assert.ok(own.endsWith(': Мои заметки <семинар>'));
  }
});
