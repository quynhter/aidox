import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from '../dependencies.mjs';
const asset=name=>readFileSync(new URL(`../../../app/itd/web_assets/${name}`,import.meta.url),'utf8');
const tick=()=>new Promise(r=>setTimeout(r,0));
async function settle(){for(let i=0;i<12;i++)await tick();}

for(const theme of ['light','dark'])test(`settings tabs and provider connections ${theme}`,async()=>{
 const dom=new JSDOM(`<html data-theme="${theme}"><body><form id="login-form"><input name="code"><button>Войти</button><p class="account-message"></p></form><button id="login-cancel"></button><button id="session-logout"></button><button id="account-open"></button><div id="content"></div><div id="prompt-content"></div></body></html>`,{url:'http://localhost/',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window,d=w.document,calls=[],profiles=[
  {name:'Polza',protocol:'chat',base_url:'https://polza.ai/api/v1',key_configured:true,allow_anonymous:false},
 ],presets=[{name:'deepseek',protocol:'chat',base_url:'https://api.deepseek.com/v1'}];
 const user={id:1,first_name:'Админ',last_name:'Тест',position:'',role:'admin'};
 w.$=s=>d.querySelector(s);w.esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 w.option=(v,t,selected)=>`<option value="${w.esc(v)}" ${v==selected?'selected':''}>${w.esc(t)}</option>`;
 w.enhanceSelect=()=>{};w.enhanceDataTable=()=>{};w.title=(name,subtitle)=>`<h1>${name}</h1><p>${subtitle}</p>`;w.icon=()=>'';
 w.workspaceView='account';w.render=()=>{d.getElementById('content').innerHTML=w.accountPage();};
 w.createWorkspaceDialog=(id,options={})=>{const result={open:()=>{},close:()=>options.onClose?.()};return result;};
 w.api=async(route,data)=>{
  calls.push({route,data});
  if(route==='/api/admin')return {users:[user],settings:{}};
  if(route==='/api/admin/tokens')return [];
  if(route==='/api/v1/assistant/admin')return {provider_profiles:profiles,provider_presets:presets,assistants:[],tools:[]};
  if(route==='/api/v1/assistant/provider'){
   profiles.push({name:data.name,protocol:data.protocol,base_url:data.base_url,key_configured:Boolean(data.api_key),allow_anonymous:data.allow_anonymous});
   return {name:data.name,saved:true};
  }
  throw Error('Unexpected request '+route);
 };
 w.token='';w.dirty=false;w.formDirty=false;
 w.eval(asset('journals.js').split('function journalValue')[0]+'\nwindow.journalTable=journalTable;');
 w.eval(asset('account.js')+'\ncurrentUser='+JSON.stringify(user)+';window.accountPage=accountPage;window.startAccount=startAccount;window.updateAccount=updateAccount;');
 w.startAccount();
 await w.updateAccount();
 await settle();

 const tabs=[...d.querySelectorAll('[data-account-tab]')].map(button=>button.textContent);
 assert.deepEqual(tabs,['Личные данные','Шаблоны документов','Пользователи','Токены API','Ассистенты','Провайдеры']);
 assert.equal(d.querySelector('[data-account-panel="access"]'),null);
 const profileButtons=[...d.querySelectorAll('[data-account-panel="profile"] button')].map(button=>button.textContent.trim());
 assert.deepEqual(profileButtons,['Сохранить сведения','Сменить код входа','Выйти из системы']);

 d.querySelector('[data-account-tab="providers"]').click();
 await settle();
 let panel=d.querySelector('[data-account-panel="providers"]');
 assert.ok(calls.some(call=>call.route==='/api/v1/assistant/admin'));
 assert.ok(panel.textContent.includes('Polza'));
 assert.ok(panel.textContent.includes('Сохранён'));
 assert.equal(panel.querySelector('input[name="api_key"]').placeholder,'Введите ключ API');

 panel.querySelector('[data-account-task="provider-edit"]').click();
 await settle();
 panel=d.querySelector('[data-account-panel="providers"]');
 const key=panel.querySelector('input[name="api_key"]');
 assert.equal(key.type,'password');assert.equal(key.value,'');assert.equal(key.placeholder,'••••••••••••');
 assert.equal(panel.querySelector('input[name="name"]').readOnly,true);
 assert.equal(panel.querySelector('input[name="base_url"]').value,'https://polza.ai/api/v1');

 panel.querySelector('[data-account-task="provider-new"]').click();
 await settle();
 panel=d.querySelector('[data-account-panel="providers"]');
 const form=panel.querySelector('[data-account-action="provider"]');
 const set=(name,value)=>{const field=form.elements[name];field.value=value;field.dispatchEvent(new w.Event('input',{bubbles:true}));field.dispatchEvent(new w.Event('change',{bubbles:true}));};
 form.elements.preset.value='deepseek';form.elements.preset.dispatchEvent(new w.Event('change',{bubbles:true}));
 assert.equal(form.elements.name.value,'deepseek');
 assert.equal(form.elements.base_url.value,'https://api.deepseek.com/v1');
 set('name','custom-local');set('base_url','http://127.0.0.1:11434/v1');
 form.elements.allow_anonymous.checked=true;
 form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
 await settle();
 const request=calls.find(call=>call.route==='/api/v1/assistant/provider');
 assert.equal(request.data.name,'custom-local');
 assert.equal(request.data.protocol,'chat');
 assert.equal(request.data.base_url,'http://127.0.0.1:11434/v1');
 assert.equal(request.data.api_key,'');
 assert.equal(request.data.allow_anonymous,true);
 panel=d.querySelector('[data-account-panel="providers"]');
 assert.ok(panel.textContent.includes('custom-local'));
 assert.ok(panel.textContent.includes('Без ключа'));
 assert.equal(d.querySelector('#account-page .account-message').textContent,'Подключение сохранено.');
 dom.window.close();
});
