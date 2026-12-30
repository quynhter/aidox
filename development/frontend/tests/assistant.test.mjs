import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM,VirtualConsole} from '../dependencies.mjs';
const bundle=await readFile(new URL('../../../app/itd/web_assets/design.js',import.meta.url),'utf8');
const tick=()=>new Promise(r=>setTimeout(r,35));
async function until(fn){for(let i=0;i<80;i++){if(fn())return;await tick();}assert.ok(fn(),'Chat UI did not settle');}
function setup(theme,available=true,threads=null,adminAssistants=[],stream=null,running=false){
 const errors=[],log=new VirtualConsole();log.on('jsdomError',e=>errors.push(e));log.on('error',e=>errors.push(e));
 const dom=new JSDOM('<html data-theme="'+theme+'"><body><div id="breadcrumbs"></div><main><div id="content"><input id="unsaved" value="Несохранённая карточка"></div><div id="actions"></div></main><div id="command-root"></div><div id="editor-content"></div><div id="editor-footer"></div><div id="account-content"></div><div id="prompt-content"></div></body></html>',{url:'http://localhost/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:log});
 const w=dom.window,d=w.document;w.CSS={supports:()=>false,escape:v=>v};w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});w.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};w.IntersectionObserver=class{observe(){}unobserve(){}disconnect(){}};w.HTMLElement.prototype.scrollIntoView=function(){};w.HTMLElement.prototype.scrollTo=function(){};w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};w.HTMLDialogElement.prototype.close=function(){this.open=false;};
 // jsdom не даёт окно TextDecoder/TextEncoder; бандл использует их в потоковом чтении чата.
 w.TextDecoder=class{constructor(encoding){this.decoder=new TextDecoder(encoding);}decode(buffer,options){return this.decoder.decode(buffer,options);}};
 w.TextEncoder=class{encode(text){return Uint8Array.from(new TextEncoder().encode(text));}};
 const requests=[];let connection=null;const thread={id:17,assistant_id:1,skill_path:'ai/skills/ai-technical-engineer/SKILL.md',skill_version:'fixture-version-1234',project_id:9,object_id:3};if(threads===null)threads=[thread];
 w.fetch=async(url,options={})=>{requests.push([url,options.body]);let value=[];if(url==='/api/v1/assistants')value=available?[{id:1,name:'Инженер'}]:[];
 if(url==='/api/v1/assistant/threads')value=options.method==='POST'?thread:threads;
 if(url.startsWith('/api/v1/assistant/thread?'))value=running?{thread:{...thread,title:'Новый чат',skill_current:true},messages:[{id:42,sender:'assistant',text:'…',status:'running',tool_calls:[]}]}:{thread,messages:[{id:42,sender:'assistant',text:'**Сохранённый ответ** <script>evil()</script>',status:'complete',tool_calls:[{call:{name:'objects-list',arguments:{}},result:{data:[]}}]}]};
 if(stream&&url.startsWith('/api/v1/assistant/events'))return {ok:true,status:200,body:stream(w)};
 if(url==='/api/v1/assistant/provider'){connection=JSON.parse(options.body);value={saved:true,name:connection.name};}
 if(url==='/api/v1/assistant/config-delete'){const {id}=JSON.parse(options.body);adminAssistants=adminAssistants.filter(a=>a.id!==id);value={id,deleted:true,threads_deleted:0};}
 if(url==='/api/v1/assistant/admin')value={assistants:adminAssistants,providers:connection?[connection.name]:available?['test']:[],provider_profiles:connection?[{name:connection.name,protocol:connection.protocol,base_url:connection.base_url,key_configured:true}]:[],corpora:['test'],skills:['ai-technical-engineer'],tools:[{name:'objects-list',description:'Список объектов'}]};
 return {ok:true,json:async()=>value};};
 w.eval(bundle);return {dom,w,d,errors,requests};
}
for(const theme of ['light','dark'])test('Assistant sidebar and keyboard preserve workspace in '+theme,async()=>{
 const {dom,w,d,errors,requests}=setup(theme);let navigations=0;
 const config={userId:4,role:'viewer',workspaceId:'test',projectId:9,sectionCode:'ЭОМ',projectLabel:'Электроснабжение',objectId:3,getToken:()=> 'fixture-only'};
 w.ITDDesign.renderNav([['overview','Обзор','']],'overview',()=>navigations++,[],config);
 await until(()=>d.querySelector('[data-assistant-open]'));
 assert.ok(!d.querySelector('.workspace-search-button'));
 const shortcut=new w.KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true,cancelable:true});
 d.dispatchEvent(shortcut);assert.equal(shortcut.defaultPrevented,false);
 const nav=d.querySelector('[data-assistant-open]');assert.equal(nav.title,'Ассистент');assert.ok(nav.tabIndex>=0);
 const labels=[...d.querySelectorAll('.workspace-nav [title]')].map(n=>n.title);assert.ok(labels.includes('Ассистент'));assert.ok(!labels.includes('Все объекты'));assert.ok(!labels.includes('Уведомления'));
 nav.focus();nav.click();await until(()=>d.querySelector('.assistant-panel'));
 assert.equal(d.activeElement.textContent,'Закрыть ассистента');assert.equal(d.activeElement.dataset.variant,'secondary');assert.ok(d.querySelector('.assistant-panel').textContent.includes('Раздел ЭОМ «Электроснабжение».'));assert.ok(!d.querySelector('.assistant-panel').textContent.includes(String.fromCharCode(183)));assert.equal(navigations,0);assert.equal(d.getElementById('unsaved').value,'Несохранённая карточка');
 const threadPosts=()=>requests.filter(([url,body])=>url==='/api/v1/assistant/threads'&&body);
 await until(()=>d.querySelector('[role="log"]')?.textContent.includes('Сохранённый ответ'));
 assert.ok([...d.querySelectorAll('.assistant-panel small')].some(s=>s.textContent.includes('Версия навыка')),'footer labels the skill version');
 assert.equal(d.querySelector('[role="log"] strong')?.textContent,'Сохранённый ответ');
 assert.equal(threadPosts().length,0,'opening the panel must not create a thread');
 [...d.querySelectorAll('.assistant-panel button')].find(b=>b.textContent==='Новый чат').click();
 await until(()=>!d.querySelector('[role="log"]')?.textContent.includes('Сохранённый ответ'));
 assert.equal(threadPosts().length,0,'an empty new chat must not be saved');
 const picker=d.querySelector('.assistant-composer input[type=file]');
 Object.defineProperty(picker,'files',{value:[new w.File(['fixture'], 'акт.txt')]});
 picker.dispatchEvent(new w.Event('change',{bubbles:true}));
 await until(()=>d.querySelector('[aria-label="Вложения"]')?.textContent.includes('акт.txt'));
 const send=[...d.querySelectorAll('.assistant-composer button')].find(b=>b.textContent==='Отправить');
 assert.ok(send&&!send.disabled);send.click();
 await until(()=>requests.some(([url])=>url==='/api/v1/assistant/messages'));
 const sent=JSON.parse(requests.find(([url])=>url==='/api/v1/assistant/messages')[1]);
 assert.equal(sent.text,'');assert.deepEqual(sent.attachments,[{name:'акт.txt',data:'Zml4dHVyZQ=='}]);
 assert.equal(d.querySelector('.assistant-panel script'),null);await until(()=>d.querySelector('.assistant-panel textarea,.assistant-panel [contenteditable="true"]'));assert.equal(threadPosts().length,1,'the thread is created only with the first message');
 d.querySelector('.assistant-panel').dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));await until(()=>!d.querySelector('.assistant-panel'));assert.equal(d.activeElement,nav);
 w.ITDDesign.renderNav([['overview','Обзор','']],'overview',()=>{},[],{...config,userId:5,workspaceId:'other'});await tick();assert.equal(d.querySelector('.assistant-panel'),null);
 assert.equal(errors.length,0,errors.map(e=>e.message).join('\n'));dom.window.close();
});
test('Assistant panel applies the generated thread title from the stream',async()=>{
 const frame='data: '+JSON.stringify({id:42,sender:'assistant',text:'Ответ готов',status:'complete',tool_calls:[],thread_title:'Проверка норматива'})+'\n\n';
 // Байты кодируются кодировщиком окна jsdom: TextDecoder бандла иначе отвергает Uint8Array из чужого региона выполнения.
 const stream=w=>({getReader(){let sent=false;return{releaseLock(){},async read(){if(sent)return{value:undefined,done:true};sent=true;return{value:new w.TextEncoder().encode(frame),done:false};}};}});
 const savedThread={id:17,assistant_id:1,skill_path:'ai/skills/ai-technical-engineer/SKILL.md',skill_version:'fixture-version-1234',project_id:9,object_id:3,title:'Новый чат',skill_current:true};
 const {dom,w,d,errors,requests}=setup('light',true,[savedThread],[],stream,true);
 try{
  w.ITDDesign.renderNav([],'overview',()=>{},[],{userId:4,role:'editor',workspaceId:'test',getToken:()=> 'fixture-only'});
  await until(()=>d.querySelector('[data-assistant-open]'));
  d.querySelector('[data-assistant-open]').click();
  await until(()=>d.querySelector('.assistant-panel'));
  await until(()=>requests.some(([url])=>url.startsWith('/api/v1/assistant/events')));
  await until(()=>d.querySelector('.assistant-panel')?.textContent.includes('Проверка норматива'));
  [...d.querySelectorAll('.assistant-panel button')].find(b=>b.textContent==='Переименовать').click();
  await until(()=>d.querySelector('.assistant-rename input')?.value==='Проверка норматива');
  assert.equal(errors.length,0,errors.map(e=>e.message).join('\n'));
 }finally{dom.window.close();}
});
test('Opening the assistant does not create an empty saved chat',async()=>{
 const {dom,w,d,errors,requests}=setup('light',true,[]);
 const config={userId:4,role:'editor',workspaceId:'test',projectId:9,objectId:3,getToken:()=> 'fixture-only'};
 w.ITDDesign.renderNav([],'overview',()=>{},[],config);
 await until(()=>d.querySelector('[data-assistant-open]'));
 d.querySelector('[data-assistant-open]').click();
 await until(()=>d.querySelector('.assistant-panel'));
 await tick();await tick();
 assert.ok(d.querySelector('.assistant-composer textarea,.assistant-composer [contenteditable="true"]'));
 assert.ok(d.querySelector('.assistant-panel').textContent.includes('сохранится после первого сообщения'));
 assert.equal(requests.filter(([url,body])=>url==='/api/v1/assistant/threads'&&body).length,0);
 assert.equal(errors.length,0,errors.map(e=>e.message).join('\n'));dom.window.close();
});
test('No available assistants hides nav; administrators configure them from settings',async()=>{
 const {dom,w,d,errors}=setup('light',false);w.ITDDesign.renderNav([],'overview',()=>{},[],{userId:1,role:'admin',workspaceId:'admin',getToken:()=> 'fixture'});await tick();await tick();assert.equal(d.querySelector('[data-assistant-open]'),null);
 const host=d.createElement('div');d.body.append(host);w.ITDDesign.renderAssistantSettings(host,{userId:1,role:'admin',workspaceId:'admin',getToken:()=> 'fixture'});
 await until(()=>d.querySelector('.assistant-admin input'));assert.ok(d.querySelector('.assistant-admin input'));assert.ok(d.querySelector('.assistant-admin').textContent.includes('Используется вся база знаний'));assert.ok(d.querySelector('.assistant-admin').textContent.includes('Используется навык «ai-technical-engineer»'),'a single skill is shown as text, not selected or typed');assert.equal(d.querySelector('.assistant-admin [aria-label="Навык"]'),null);assert.equal(d.querySelector('.assistant-admin [aria-label="Ссылка на навык"]'),null);assert.equal(d.querySelector('.assistant-admin [aria-label="Разрешённые инструменты"]'),null);assert.equal(d.querySelector('.assistant-admin [aria-label="Корпуса знаний"]'),null);assert.equal(d.querySelector('.assistant-panel'),null);assert.equal(errors.length,0);dom.window.close();
});

test('Administrator deletes an assistant only after confirmation',async()=>{
 const existing={id:7,name:'Старый инженер',instruction:'Проверяй',provider:'test',model:'fixture',active:true,ocr_enabled:false,skill_path:'ai/skills/ai-technical-engineer/SKILL.md'};
 const {dom,w,d,errors,requests}=setup('light',true,null,[existing]);
 w.ITDDesign.renderNav([],'overview',()=>{},[],{userId:1,role:'admin',workspaceId:'admin',getToken:()=> 'fixture'});
 const host=d.createElement('div');d.body.append(host);w.ITDDesign.renderAssistantSettings(host,{userId:1,role:'admin',workspaceId:'admin',getToken:()=> 'fixture'});
 await until(()=>d.querySelector('.assistant-admin [role="combobox"]'));
 const button=label=>[...d.querySelectorAll('.assistant-admin button')].find(b=>b.textContent.trim()===label);
 assert.equal(button('Удалить ассистента'),undefined);
 d.querySelectorAll('.assistant-admin [role="combobox"]')[0].click();
 await until(()=>[...d.querySelectorAll('[role="option"]')].some(option=>option.textContent.includes('Старый инженер')));
 [...d.querySelectorAll('[role="option"]')].find(option=>option.textContent.includes('Старый инженер')).click();
 await until(()=>button('Удалить ассистента'));
 button('Удалить ассистента').click();
 await until(()=>d.querySelector('[role="alertdialog"]'));
 assert.match(d.querySelector('[role="alertdialog"]').textContent,/Старый инженер.*все его чаты/);
 assert.equal(requests.filter(([url])=>url==='/api/v1/assistant/config-delete').length,0);
 [...d.querySelectorAll('[role="alertdialog"] button')].find(b=>b.textContent.trim()==='Удалить').click();
 await until(()=>requests.some(([url])=>url==='/api/v1/assistant/config-delete'));
 const posted=requests.find(([url])=>url==='/api/v1/assistant/config-delete');
 assert.deepEqual(JSON.parse(posted[1]),{id:7});
 await until(()=>d.querySelector('.assistant-admin p[role="status"]')?.textContent.includes('удалён'));
 assert.match(d.querySelector('.assistant-admin p[role="status"]').textContent,/Ассистент «Старый инженер» удалён\./);
 assert.equal(button('Удалить ассистента'),undefined);
 assert.equal(errors.length,0,errors.map(e=>e.message).join('\n'));dom.window.close();
});
for(const theme of ['light','dark'])test('Assistant settings hide provider editor and explain key storage in '+theme,async()=>{
 const {dom,w,d,errors,requests}=setup(theme,false);
 w.ITDDesign.renderNav([],'overview',()=>{},[],{userId:1,role:'admin',workspaceId:'admin',getToken:()=> 'fixture'});
 await tick();await tick();
 const host=d.createElement('div');d.body.append(host);w.ITDDesign.renderAssistantSettings(host,{userId:1,role:'admin',workspaceId:'admin',getToken:()=> 'fixture'});
 await until(()=>d.querySelector('.assistant-admin'));
 assert.equal(d.querySelector('.assistant-provider-settings'),null);
 assert.ok(!d.body.textContent.includes('Подключения к моделям'));
 assert.equal(d.querySelector('input[type="password"]'),null);
 assert.match(d.querySelector('.assistant-admin > p').textContent,/Выберите подключение и модель, задайте имя и инструкцию ассистента\. Ключ хранится на сервере, после сохранения поле очищается\. Подключение доступно сразу\./);
 assert.ok(!requests.some(([url])=>url==='/api/v1/assistant/provider'));
 assert.equal(errors.length,0,errors.map(e=>e.message).join('\n'));dom.window.close();
});
