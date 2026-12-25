import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM,VirtualConsole} from '../dependencies.mjs';

const bundle=readFileSync(new URL('../../../app/itd/web_assets/design.js',import.meta.url),'utf8');
const tick=(ms=20)=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(fn){for(let i=0;i<60;i++){if(fn())return;await tick();}assert.ok(fn(),'card bridge did not settle');}

test('native card sections and action toolbars keep their controls and submit owners',async()=>{
 const errors=[],log=new VirtualConsole();log.on('jsdomError',e=>errors.push(e));log.on('error',e=>errors.push(e));
 const dom=new JSDOM(`<html data-theme="light"><body><div id="content"></div><dialog id="editor-dialog" class="workspace-dialog"><div class="dialog-bar"><h2 class="dialog-title" tabindex="-1">Карточка</h2></div><div id="editor-content" class="dialog-content"><form id="card-form"><section data-astryx-section data-variant="transparent" data-padding="2"><h3>Сведения</h3><div data-astryx-toolbar data-label="Действия формы"><button type="submit" id="bridge-save" class="secondary">Сохранить</button></div></section></form></div><div id="editor-footer" class="dialog-footer" hidden></div></body></html>`,{url:'http://localhost/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:log}),w=dom.window,d=w.document;
 w.CSS={supports:()=>false,escape:String};w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
 w.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};w.IntersectionObserver=class{observe(){}unobserve(){}disconnect(){}};
 w.HTMLElement.prototype.scrollIntoView=function(){};
 w.eval(bundle);
 const button=d.getElementById('bridge-save'),form=d.getElementById('card-form');
 let clicks=0,submissions=0;
 button.addEventListener('click',()=>clicks++);
 form.addEventListener('submit',event=>{event.preventDefault();submissions++;});
 await until(()=>d.querySelector('#editor-content [role="toolbar"]')?.closest('.section-island'));
 const toolbar=d.querySelector('#editor-content [role="toolbar"]');
 assert.equal(toolbar.getAttribute('aria-label'),'Действия формы');
 await until(()=>d.querySelector('#bridge-save.astryx-button')&&d.querySelector('.section-island :is(h2,h3,h4)'));
 assert.equal(d.getElementById('bridge-save'),button,'the native submit control is moved, not cloned');
 assert.equal(d.querySelectorAll('section[data-astryx-section], [data-astryx-toolbar]').length,0,'native wrappers are replaced by Astryx islands');
 assert.equal(d.querySelector('.section-island :is(h2,h3,h4)').textContent,'Сведения');
 button.click();await tick();
 assert.equal(clicks,1);
 assert.equal(submissions,1,'the toolbar stays inside its original form');
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});

const asset=name=>readFileSync(new URL('../../../app/itd/web_assets/'+name,import.meta.url),'utf8');
const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));

function boot(){
 const errors=[],log=new VirtualConsole();log.on('jsdomError',e=>errors.push(e));log.on('error',e=>errors.push(e));
 const dom=new JSDOM(`<html data-theme="light"><body><div id="content"></div><dialog id="editor-dialog" class="workspace-dialog"><div class="dialog-bar"><h2 class="dialog-title" tabindex="-1">Карточка</h2></div><div id="editor-content" class="dialog-content"></div><div id="editor-footer" class="dialog-footer" hidden></div></dialog></body></html>`,{url:'http://localhost/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:log}),w=dom.window,d=w.document;
 w.CSS={supports:()=>false,escape:String};w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
 w.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};w.IntersectionObserver=class{observe(){}unobserve(){}disconnect(){}};
 w.HTMLElement.prototype.scrollIntoView=function(){};
 w.HTMLDialogElement.prototype.showModal=function(){this.open=true};w.HTMLDialogElement.prototype.close=function(){this.open=false};
 w.esc=escape;w.option=(value,label,selected)=>`<option value="${escape(value)}"${value==selected?' selected':''}>${escape(label)}</option>`;
 w.eval(bundle);
 return {dom,w,d,errors};
}

test('real remark card becomes Astryx sections and toolbars while keeping native form data',async()=>{
 const {dom,w,d,errors}=boot();
 w.displayTableDate=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')?value.split('-').reverse().join('.'):value;
 w.formatDateTime=value=>value;
 w.uploadZone=(id,label)=>`<div class="file-drop" role="group" aria-label="${escape(label)}"><input type="file" id="${id}" hidden></div>`;
 w.eval(asset('remarks.js')+'\nwindow.remarkCardHtml=remarkCardHtml;');
 w.ITDDesign.openDialog(d.getElementById('editor-dialog'));
 await until(()=>d.querySelector('.astryx-dialog'));
 const detail={id:7,number:'ЗМ-2026-001',remark_date:'2026-01-10',due_date:'2026-02-10',status:'Новое',closing:0,overdue:true,object_name:'Объект',project_label:'РД-01',target_label:'Документ 01/ЭОМ',description:'Проверить узел',responsible_name:'Петров',author_name:'Анна',closed_at:null,revision:3,comments:[],attachments:[],history:[],statuses:[{name:'Новое'},{name:'Устранено'}],capabilities:{write:true,edit:true,delete:true}};
 d.getElementById('editor-content').innerHTML=w.remarkCardHtml(detail);
 await until(()=>d.querySelectorAll('#editor-content .section-island').length===8&&d.querySelectorAll('#editor-content [role="toolbar"]').length===4&&d.querySelectorAll('#editor-content .section-island :is(h1,h2,h3,h4)').length===8);
 assert.deepEqual([...d.querySelectorAll('#editor-content [role="toolbar"]')].map(node=>node.getAttribute('aria-label')),[
  'Действия формы изменения','Действия смены статуса','Действия добавления комментария','Действия с замечанием']);
 assert.deepEqual([...d.querySelectorAll('#editor-content .section-island :is(h1,h2,h3,h4)')].map(node=>node.textContent),[
  'ЗМ-2026-001','Сведения','Изменить сведения','Сменить статус','Комментарии','Вложения','История','Действия']);
 assert.equal(d.querySelectorAll('#editor-content section[data-astryx-section],#editor-content [data-astryx-toolbar]').length,0);
 const form=d.getElementById('remark-edit-form');
 assert.ok(form);
 assert.equal(new w.FormData(form).get('description'),'Проверить узел');
 assert.equal(new w.FormData(form).get('responsible_user_id'),'');
 assert.match(form.innerHTML,/data-binding-host/);
 assert.equal(d.querySelectorAll('#remark-edit-form .date-island').length,2,'date inputs keep native values behind Astryx DateInput');
 assert.equal(d.querySelectorAll('#remark-edit-form .itd-field-control').length,1,'text controls get the shared Field frame');
 assert.equal(d.getElementById('editor-footer').childElementCount,0,'card action groups stay inside their forms');
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});

test('token expiry date is enhanced by Astryx DateInput and keeps form values',async()=>{
 const {dom,w,d,errors}=boot();
 d.getElementById('content').innerHTML='<form id="token-form"><label class="field"><span>Действует до</span><input type="date" name="expires_at" required aria-label="Действует до"></label></form>';
 const native=d.querySelector('input[name="expires_at"]');
 await until(()=>d.querySelector('.date-island input,.date-island button'));
 assert.ok(native.hidden,'native date input is replaced by Astryx DateInput');
 assert.ok(d.querySelector('.date-island input,.date-island button'),'Astryx DateInput is rendered');
 native.value='2030-01-02';native.dispatchEvent(new w.Event('change',{bubbles:true}));
 assert.equal(new w.FormData(d.getElementById('token-form')).get('expires_at'),'2030-01-02','native form keeps the date for submission');
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});

test('real package set card becomes Реквизиты, Требования and Сдача sections with ProgressBar',async()=>{
 const {dom,w,d,errors}=boot();
 w.icon=()=>'';
 w.currentUser={role:'editor'};
 w.eval(asset('package-sets.js')+'\nwindow.packageSetDetailHtml=packageSetDetailHtml;');
 w.eval('packageSetTargets={acts:[{id:5,kind:"act",label:"Документ 01/ЭОМ, АОСР"}],attachments:[],schemes:[],releases:[]};');
 const detail={set:{id:3,name:'Комплект ИД',responsible:'Иванов',note:'Для сдачи',is_active:1},stats:{total:1,complete:1,in_work:0,missing:0,not_applicable:0,optional_total:0,optional_missing:0,percent:100},deliveries:[],requirements:[{id:7,title:'Акт АОСР',work_scope:'Монтаж щита',basis:'Перечень',kind:'act',is_required:1,state_value:'complete',links:[{id:4,kind:'act',target_id:5,label:'Документ 01/ЭОМ, АОСР',state:'complete'}]}]};
 d.getElementById('editor-content').innerHTML=w.packageSetDetailHtml(detail);
 await until(()=>d.querySelectorAll('#editor-content .section-island').length===4&&d.querySelectorAll('#editor-content [role="toolbar"]').length===3&&d.querySelector('[role="progressbar"]')&&d.querySelectorAll('#editor-content .section-island :is(h1,h2,h3,h4)').length===3);
 assert.deepEqual([...d.querySelectorAll('#editor-content .section-island :is(h1,h2,h3,h4)')].map(node=>node.textContent),['Комплект ИД','Требования (1)','Сдача комплекта']);
 assert.deepEqual([...d.querySelectorAll('#editor-content [role="toolbar"]')].map(node=>node.getAttribute('aria-label')),[
  'Действия комплекта','Действия формы реквизитов','Действия требования']);
 assert.equal(d.querySelector('[role="progressbar"]').getAttribute('aria-valuenow'),'100');
 assert.match(d.querySelector('.package-requirement .package-links').textContent,/Документ 01\/ЭОМ, АОСР/);
 assert.match(d.querySelector('.package-req-facts').textContent,/Вид документа\s*Акт/);
 assert.ok(d.getElementById('package-set-form'));
 assert.equal(new w.FormData(d.getElementById('package-set-form')).get('name'),'Комплект ИД');
 const nativeSelect=d.querySelector('[data-package-link-select="7"]');
 w.ITDDesign.enhanceSelect(nativeSelect);
 await until(()=>nativeSelect.nextElementSibling?.querySelector('[role="combobox"]'));
 assert.equal(new w.FormData(d.getElementById('package-set-form')).get('name'),'Комплект ИД','select enhancement leaves native forms intact');
 const save=d.querySelector('#package-set-form [role="toolbar"] button');
 assert.equal(save.getAttribute('type'),'submit');
 assert.equal(d.querySelectorAll('#editor-content section[data-astryx-section],#editor-content [data-astryx-toolbar]').length,0);
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});

test('real package set card shows standalone document counters',async()=>{
 const {dom,w,d,errors}=boot();
 w.icon=()=>'';
 w.currentUser={role:'editor'};
 w.eval(asset('package-sets.js')+'\nwindow.packageSetDetailHtml=packageSetDetailHtml;');
 const detail={set:{id:9,name:'Основной комплект',responsible:'Иванов',note:null,is_active:1},stats:{total:0,complete:0,in_work:0,missing:0,not_applicable:0,optional_total:0,optional_missing:0,documents_total:1,documents_complete:0,units_total:1,units_complete:0,percent:0},deliveries:[],requirements:[]};
 d.getElementById('editor-content').innerHTML=w.packageSetDetailHtml(detail);
 await until(()=>d.querySelector('[data-package-documents="9"]')&&d.querySelector('[role="progressbar"]'));
 assert.match(d.querySelector('[data-package-documents="9"]').textContent,/Документов вне перечня: 1, готово 0/);
 assert.equal(d.querySelector('[role="progressbar"]').getAttribute('aria-valuenow'),'0');
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});

test('real task card becomes Astryx sections and toolbars with native transition controls',async()=>{
 const {dom,w,d,errors}=boot();
 w.displayTableDate=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')?value.split('-').reverse().join('.'):value;
 w.formatDateTime=value=>value;
 w.eval(asset('tasks.js')+'\nwindow.taskCardHtml=taskCardHtml;');
 const card={id:5,title:'Проверить крепление',status:'Новая',priority:'Высокий',object_name:'Объект',project_label:'РД-01',target_label:'Документ 01/ЭОМ',description:'Проверить узел',assignee_name:'Пётр Иванов',creator_name:'Анна Петрова',due_date:'2026-02-01',version:2,overdue:true,assignee_user_id:2,comments:[{id:1,text:'Фото',author_name:'Пётр',created_at:'2026-01-11T10:00:00Z'}],history:[{id:1,event:'Создана задача',before_value:null,after_value:'Новая',reason:null,actor_name:'Анна',created_at:'2026-01-10T10:00:00Z'}],capabilities:{write:true,edit:true,comment:true,actions:[{key:'start',label:'Начать работу'},{key:'cancel',label:'Отменить задачу'}]}};
 const targets={acts:[{id:4,kind:'act',label:'Документ 04. АОСР'}],releases:[],attachments:[],remarks:[]};
 d.getElementById('editor-content').innerHTML=w.taskCardHtml(card,[{id:2,name:'Пётр Иванов',role:'editor'}],targets);
 await until(()=>d.querySelectorAll('#editor-content .section-island').length===6&&d.querySelectorAll('#editor-content [role="toolbar"]').length===3&&d.querySelectorAll('#editor-content .section-island :is(h1,h2,h3,h4)').length===6);
 assert.deepEqual([...d.querySelectorAll('#editor-content [role="toolbar"]')].map(node=>node.getAttribute('aria-label')),[
  'Действия перехода','Действия формы изменения','Действия добавления комментария']);
 assert.deepEqual([...d.querySelectorAll('#editor-content .section-island :is(h1,h2,h3,h4)')].map(node=>node.textContent),[
  'Проверить крепление','Сведения','Переходы','Изменить задачу','Комментарии','История']);
 assert.deepEqual([...d.querySelectorAll('[data-task-transition]')].map(node=>[node.dataset.taskTransition,node.textContent]),[['start','Начать работу'],['cancel','Отменить задачу']]);
 assert.equal(new w.FormData(d.getElementById('task-edit-form')).get('title'),'Проверить крепление');
 assert.equal(d.querySelectorAll('#task-edit-form .date-island').length,1);
 assert.ok(d.getElementById('task-transition-reason'));
 assert.equal(d.querySelectorAll('#editor-content section[data-astryx-section],#editor-content [data-astryx-toolbar]').length,0);
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});

test('section and toolbar bridges still run after the workspace dialog moves into the Astryx portal',async()=>{
 const {dom,w,d,errors}=boot();
 const dialog=d.getElementById('editor-dialog');
 w.ITDDesign.openDialog(dialog);
 await until(()=>d.querySelector('.astryx-dialog'));
 d.getElementById('editor-content').innerHTML='<section data-astryx-section data-padding="2"><h3>Сведения</h3><div data-astryx-toolbar data-label="Действия"><button type="button" id="dialog-action" class="secondary">Действие</button></div></section>';
 let clicks=0;d.getElementById('dialog-action').addEventListener('click',()=>clicks++);
 await until(()=>d.querySelector('.astryx-dialog .section-island [role="toolbar"]')&&d.querySelector('#dialog-action.astryx-button'));
 assert.equal(d.getElementById('dialog-action').closest('.astryx-dialog')!==null,true,'the card stays inside the Astryx dialog');
 assert.equal(d.querySelector('.astryx-dialog [role="toolbar"]').getAttribute('aria-label'),'Действия');
 d.getElementById('dialog-action').click();await tick();
 assert.equal(clicks,1);
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});
