import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM,VirtualConsole} from '../dependencies.mjs';
import {packageSetCard,packageSetCounters,packageSetList,packageSetPermissions,packageSetStats} from '../../../app/frontend/src/package-sets-model.mjs';

const asset=name=>readFileSync(new URL('../../../app/itd/web_assets/'+name,import.meta.url),'utf8');
const bundle=asset('design.js');
const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const tick=(ms=20)=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(fn){for(let i=0;i<60;i++){if(fn())return;await tick();}assert.ok(fn(),'package sets island did not settle');}

function setup({role='editor'}={}){
 const dom=new JSDOM('<html><body><div id="content"></div><dialog id="editor-dialog"><h2 class="dialog-title"></h2><div id="editor-content"></div></dialog><div id="notice"></div><div id="editor-notice"></div></body></html>',{runScripts:'outside-only'}),w=dom.window,d=w.document;
 w.esc=escape;
 w.$=selector=>d.querySelector(selector);
 w.option=(value,label,selected)=>`<option value="${escape(value)}"${value==selected?' selected':''}>${escape(label)}</option>`;
 w.icon=()=>'';
 w.title=(name,sub)=>`<div class="title-row"><h1>${escape(name)}</h1><p>${escape(sub)}</p></div>`;
 w.card=(title,content)=>`<section class="card"><h2>${escape(title)}</h2>${content}</section>`;
 w.currentUser={role,workspace_id:'ws-1'};w.projectId=2;w.workspaceView='package-sets';
 w.formDirty=false;w.dirty=false;
 w.pdata={forms:[{code:'АОСР',name:'Акт освидетельствования'}],project_attachment_ids:[9]};
 w.state={object:{id:1,name:'Объект'},projects:[{id:2,code:'РД-01',name:'Электроснабжение'}]};
 w.eval(asset('package-sets.js')+'\nwindow.packageSetsPage=packageSetsPage;window.packageSetsPanel=packageSetsPanel;window.packageSetDetailHtml=packageSetDetailHtml;window.packageRequirementItem=packageRequirementItem;window.mountPackageSets=mountPackageSets;'
  +'window.__setPackageSetsData=value=>{packageSetsData=value;};window.__setPackageSetDetail=value=>{packageSetDetail=value;};window.__setTargets=value=>{packageSetTargets=value;};window.__packageSetsData=()=>packageSetsData;');
 return {dom,w,d};
}

function island({role='editor',sets=[set,second],theme='light'}={}){
 const errors=[],log=new VirtualConsole();log.on('jsdomError',error=>errors.push(error));log.on('error',error=>errors.push(error));
 const dom=new JSDOM(`<html data-theme="${theme}"><body><div id="content"><div id="package-sets-app"></div></div><div id="command-root"></div></body></html>`,{url:'http://localhost/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:log}),w=dom.window,d=w.document;
 w.CSS={supports:()=>false,escape:String};w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
 w.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};w.IntersectionObserver=class{observe(){}unobserve(){}disconnect(){}};
 w.HTMLElement.prototype.scrollIntoView=function(){};
 w.eval(bundle);
 const calls=[];
 w.ITDDesign.renderPackageSets(d.querySelector('#package-sets-app'),{data:{sets},role,workspaceId:'ws-1',projectId:2,
  onOpen:id=>calls.push(['open',id]),onNew:()=>calls.push(['new']),onExportMissing:()=>calls.push(['exportMissing']),
  onActivate:id=>calls.push(['activate',id]),onDelete:id=>calls.push(['delete',id])});
 return until(()=>d.querySelector('.package-set-grid')||d.querySelector('.astryx-empty-state')).then(()=>({dom,w,d,calls,errors}));
}

const stats={total:4,complete:2,in_work:1,missing:1,not_applicable:0,optional_total:1,optional_missing:1,percent:63};
const set={id:3,project_id:2,name:'Комплект ИД',responsible:'Иванов',note:'Для сдачи',is_active:1,requirements_count:2,stats};
const second={...set,id:4,name:'Дополнительный',responsible:null,note:null,is_active:0,requirements_count:4,stats:{...stats,total:4,complete:0,in_work:0,missing:4,not_applicable:0,optional_total:0,optional_missing:0,documents_total:1,documents_complete:0,units_total:5,units_complete:0,percent:0}};
const requirement={id:7,set_id:3,title:'Акт АОСР',work_scope:'Монтаж щита',basis:'Согласованный перечень',kind:'act',act_type:'АОСР',state:'required',reason:null,is_required:1,sort_order:10,state_value:'complete',availability:'final',state_reason:null,links:[{id:4,kind:'act',target_id:5,label:'Документ 01/ЭОМ, АОСР',state:'complete',availability:'final',reason:null}]};
const detail={set,requirements:[requirement],stats,deliveries:[{id:8,set_id:3,transfer_date:'2026-12-01',recipient:'Заказчик',basis:'Письмо'}]};

test('model normalizes progress and counters and keeps role actions explicit',()=>{
 const card=packageSetCard(set);
 assert.equal(card.name,'Комплект ИД');
 assert.equal(card.responsible,'Иванов');
 assert.equal(card.isActive,true);
 assert.equal(card.requirementsCount,2);
 assert.equal(card.stats.percent,63);
 assert.deepEqual(card.counters.map(counter=>[counter.key,counter.label,counter.value]),[
  ['complete','Готово',2],['in_work','В работе',1],['missing','Не закрыто',1],['not_applicable','Не применяется',0]]);
 assert.deepEqual(packageSetCounters(null).map(counter=>counter.value),[0,0,0,0]);
 assert.deepEqual(packageSetStats({stats:{percent:140,complete:-2,missing:'3'}}),{
  total:0,complete:0,in_work:0,missing:3,not_applicable:0,optional_total:0,optional_missing:0,
  documents_total:0,documents_complete:0,units_total:0,units_complete:0,percent:100});
 assert.equal(packageSetCard({}).responsible,'Ответственный не указан');
 assert.deepEqual(packageSetList({sets:[set]}),[set]);
 assert.deepEqual(packageSetList(null),[]);
 assert.deepEqual(packageSetPermissions('admin',{is_active:0}),{canWrite:true,canCreate:true,canOpen:true,canActivate:true,canDelete:true});
 assert.deepEqual(packageSetPermissions('editor',{is_active:1}),{canWrite:true,canCreate:true,canOpen:true,canActivate:false,canDelete:false});
 assert.equal(packageSetPermissions('editor',{isActive:true}).canActivate,false);
 assert.deepEqual(packageSetPermissions('viewer',{is_active:0}),{canWrite:false,canCreate:false,canOpen:true,canActivate:false,canDelete:false});
});

test('standalone document counters pass through the presentation model',()=>{
 const card=packageSetCard({...set,id:10,stats:{...stats,documents_total:2,documents_complete:1,
  units_total:6,units_complete:3,percent:50}});
 assert.equal(card.stats.documents_total,2);
 assert.equal(card.stats.documents_complete,1);
 assert.equal(card.stats.units_total,6);
 assert.equal(card.stats.units_complete,3);
});

test('page shell defers the list to the island and keeps the native loading placeholder',()=>{
 const loading=setup({role:'editor'});
 const placeholder=loading.w.packageSetsPage();
 assert.match(placeholder,/Комплекты ИТД/);
 assert.match(placeholder,/Загрузка комплектов/);
 assert.doesNotMatch(placeholder,/package-sets-app/);
 assert.doesNotMatch(placeholder,/data-package-set-open|<table|data-package-set-new|data-package-csv/);
 loading.dom.window.close();
 const loaded=setup({role:'editor'});
 loaded.w.__setPackageSetsData({sets:[set]});
 const page=loaded.w.packageSetsPage();
 assert.match(page,/Комплекты ИТД/);
 assert.match(page,/<div id="package-sets-app"><\/div>/);
 assert.doesNotMatch(page,/data-package-set-open|<table|data-package-set-new|data-package-csv/);
 loaded.dom.window.close();
});

test('native bridge loads the sets once and passes data, rights and callbacks to the island',async()=>{
 const {dom,w,d}=setup({role:'editor'});
 const requests=[],mounts=[],downloads=[],titles=[];
 let renders=0;
 w.ITDDesign={renderPackageSets:(host,props)=>mounts.push({host,props})};
 w.api=async path=>{
  requests.push(path);
  if(path.startsWith('/api/package-set?'))return detail;
  if(path.startsWith('/api/package-set-targets?'))return {acts:[],attachments:[],schemes:[],releases:[]};
  return {project_id:2,sets:[set]};
 };
 w.action=fn=>Promise.resolve(fn());
 w.downloadManual=async(path,name)=>downloads.push([path,name]);
 w.openEditor=()=>{};w.editorWindow={setTitle:value=>titles.push(value)};w.decorateSelects=()=>{};
 w.render=()=>{renders++;};
 w.mountPackageSets();
 assert.equal(mounts.length,0,'the island must wait for loaded data');
 await tick();
 assert.deepEqual(requests,['/api/package-sets?project_id=2']);
 assert.equal(renders,1,'the page is redrawn after the data arrives');
 d.getElementById('content').innerHTML=w.packageSetsPage();
 w.mountPackageSets();
 assert.equal(mounts.length,1);
 const {host,props}=mounts[0];
 assert.equal(host,d.querySelector('#package-sets-app'));
 assert.equal(props.data.sets[0].name,'Комплект ИД');
 assert.equal(props.role,'editor');
 assert.equal(props.workspaceId,'ws-1');
 assert.equal(props.projectId,2);
 for(const name of ['onOpen','onNew','onExportMissing','onActivate','onDelete'])assert.equal(typeof props[name],'function',name);
 await props.onExportMissing();
 assert.deepEqual(downloads,[['/api/v1/package-set/csv?project_id=2','Недостающие документы.csv']]);
 await props.onOpen(3);
 assert.deepEqual(requests.slice(-2),['/api/package-set?id=3','/api/package-set-targets?project_id=2&set_id=3'],'opening a card uses the native API');
 assert.equal(renders,1,'opening a card must not redraw the island before the server replies');
 await props.onNew();
 assert.deepEqual(titles,['Комплект ИТД','Новый комплект']);
 assert.equal(renders,1);
 dom.window.close();
});

test('detail lists requirements, links and management forms for editors',()=>{
 const {dom,w}=setup({role:'editor'});
 w.__setPackageSetDetail(detail);
 w.__setTargets({acts:[{id:5,kind:'act',label:'Документ 01/ЭОМ, АОСР'}],attachments:[],schemes:[],releases:[]});
 const html=w.packageSetDetailHtml(detail);
 assert.match(html,/Акт АОСР/);
 assert.match(html,/Готово/);
 assert.equal((html.match(/<section data-astryx-section/g)||[]).length,4,'head, requisites form, requirements and delivery');
  assert.doesNotMatch(html,/Связи</);
  assert.doesNotMatch(html,/ · /,'no middot separators in the set card');
 for(const title of ['Требования (1)','Сдача комплекта'])assert.match(html,new RegExp('<h3>'+title.replace(/[()]/g,char=>'\\'+char)+'<\\/h3>'));
 assert.match(html,/data-astryx-toolbar data-label="Действия комплекта"/);
 assert.match(html,/data-astryx-toolbar data-label="Действия требования"/);
 assert.match(html,/<span class="status-text">Готово<\/span>/);
 assert.equal((html.match(/class="pill/g)||[]).length,0,'Active status is not repeated in the card');
 assert.match(html,/data-requirement-unlink="7:4"/);
 assert.match(html,/data-requirement-edit="7"/);
 assert.match(html,/data-requirement-delete="7"/);
 assert.match(html,/data-requirement-link="7"/);
 assert.match(html,/id="package-set-form"/);
 assert.match(html,/id="package-delivery-form"/);
 assert.match(html,/01\.12\.2026/);
 assert.match(html,/Заказчик/);
 assert.match(html,/data-package-delivery-edit="8"/);
 assert.doesNotMatch(html,/data-package-set-back/);
 assert.doesNotMatch(html,/name="is_active"/);
 assert.match(html,/data-package-csv="3"/);
 assert.match(html,/Документ 01\/ЭОМ, АОСР/);
 dom.window.close();
});

test('viewer detail is read-only and requirement state labels are explicit',()=>{
 const {dom,w}=setup({role:'viewer'});
 const html=w.packageSetDetailHtml(detail);
 assert.doesNotMatch(html,/<form/);
 assert.doesNotMatch(html,/data-requirement-edit|data-requirement-unlink|data-requirement-delete|data-requirement-link/);
 assert.match(html,/data-package-csv="3"/);
 const mismatch=w.packageRequirementItem({...requirement,state_value:'binding_mismatch',links:[]},false);
 const notApplicable=w.packageRequirementItem({...requirement,state_value:'not_applicable',links:[]},false);
 assert.match(mismatch,/Связь не соответствует/);
 assert.match(notApplicable,/Не применяется/);
 dom.window.close();
});

test('native detail markup escapes user text and keeps requirement links readable',()=>{
 const {dom,w}=setup({role:'editor'});
 const unsafe={...detail,set:{...set,name:'<script>alert(1)</script>',responsible:'<img src=x onerror=alert(1)>',note:'"'}};
 const html=w.packageSetDetailHtml(unsafe);
 assert.doesNotMatch(html,/<script>alert/);
 assert.doesNotMatch(html,/<img src=x/);
 assert.match(html,/&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
 assert.match(html,/&lt;img src=x/);
 const item=w.packageRequirementItem({...requirement,title:'<script>alert(1)</script>',work_scope:'<b>',basis:'"'},false);
 assert.doesNotMatch(item,/<script>alert/);
 assert.match(item,/&lt;script&gt;alert/);
 assert.doesNotMatch(item,/data-requirement-edit/);
 dom.window.close();
});

test('island renders progress, counters, role actions and escapes text',async()=>{
 for(const theme of ['light','dark']){
  const unsafe={...second,id:9,name:'</h3><script>alert(1)</script>',responsible:'<img src=x onerror=alert(1)>',stats:{...second.stats,percent:100,missing:0,complete:4}};
  const {dom,w,d,calls,errors}=await island({role:'editor',theme,sets:[set,second,unsafe]});
  const cards=[...d.querySelectorAll('[data-package-set-card]')];
  assert.equal(cards.length,3);
  assert.match(cards[0].textContent,/Комплект ИД/);assert.match(cards[0].textContent,/Иванов/);
  assert.match(cards[1].textContent,/Ответственный не указан/);
  const active=cards[0].querySelector('.astryx-badge');
  assert.equal(active.textContent.trim(),'Активный');
  assert.equal(cards[1].querySelector('.astryx-badge'),null);
  const progress=[...d.querySelectorAll('[role="progressbar"]')];
  assert.deepEqual(progress.map(node=>node.getAttribute('aria-valuenow')),['63','0','100']);
  assert.deepEqual(progress.map(node=>node.getAttribute('aria-valuemax')),['100','100','100']);
  assert.match(d.querySelector('.astryx-progress-bar').textContent,/Готовность комплекта/);
  assert.match(cards[0].textContent,/63%/);
  assert.match(cards[0].textContent,/Готово/);assert.match(cards[0].textContent,/В работе/);assert.match(cards[0].textContent,/Не закрыто/);assert.match(cards[0].textContent,/Не применяется/);
  assert.deepEqual([...cards[0].querySelectorAll('[data-package-counter]')].map(node=>[node.dataset.packageCounter,node.querySelector('strong').textContent,node.querySelector('span').textContent]),[
   ['complete','2','Готово'],['in_work','1','В работе'],['missing','1','Не закрыто'],['not_applicable','0','Не применяется']]);
  assert.match(cards[0].textContent,/Необязательных требований: 1, отсутствует: 1/);
  assert.match(cards[1].textContent,/0%/);
  assert.match(cards[1].textContent,/Документов вне перечня: 1, готово 0/);
  assert.doesNotMatch(cards[1].textContent,/Необязательных требований/);
  assert.match(cards[2].textContent,/<script>alert\(1\)<\/script>/);
  assert.match(cards[2].textContent,/<img src=x onerror=alert\(1\)>/);
  assert.equal(cards[2].querySelectorAll('script,img').length,0,'React must escape the set name and responsible');
  const opening=[...d.querySelectorAll('[data-package-set-open]')];
  assert.deepEqual(opening.map(button=>button.dataset.packageSetOpen),['3','4','9']);
  opening[1].click();await tick();
  assert.deepEqual(calls,[['open',4]]);
  const add=[...d.querySelectorAll('[data-package-set-new]')];
  assert.equal(add.length,1);
  add[0].click();await tick();
  assert.deepEqual(calls.at(-1),['new']);
  const csv=[...d.querySelectorAll('[data-package-csv]')];
  assert.equal(csv.length,1);
  csv[0].click();await tick();
  assert.deepEqual(calls.at(-1),['exportMissing']);
  const activate=[...d.querySelectorAll('[data-package-set-activate]')];
  assert.deepEqual(activate.map(button=>button.dataset.packageSetActivate),['4','9']);
  activate[0].click();await tick();
  assert.deepEqual(calls.at(-1),['activate',4]);
  assert.equal(d.querySelectorAll('[data-package-set-delete]').length,0);
  assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
  dom.window.close();
 }
});

test('island hides creation for viewers, keeps export and open, and shows the empty state',async()=>{
 const viewer=await island({role:'viewer',sets:[set,second]});
 const labels=[...viewer.d.querySelectorAll('button')].map(button=>button.textContent.trim());
 assert.ok(!labels.includes('Добавить комплект'));
 assert.ok(labels.includes('Недостающие в CSV'));
 assert.ok(labels.includes('Открыть'));
 assert.equal(viewer.d.querySelectorAll('[data-package-set-new],[data-package-set-activate],[data-package-set-delete]').length,0);
 assert.equal(viewer.d.querySelectorAll('[data-package-set-open]').length,2);
 assert.equal(viewer.errors.length,0);
 viewer.dom.window.close();
 const admin=await island({role:'admin',sets:[set,second]});
 assert.deepEqual([...admin.d.querySelectorAll('[data-package-set-delete]')].map(button=>button.dataset.packageSetDelete),['3','4']);
 admin.d.querySelector('[data-package-set-delete]').click();await tick();
 assert.deepEqual(admin.calls,[['delete',3]]);
 assert.equal(admin.errors.length,0);
 admin.dom.window.close();
 const editor=await island({role:'editor',sets:[]});
 const empty=editor.d.querySelector('.astryx-empty-state');
 assert.ok(empty);
 assert.match(empty.textContent,/Начните с комплекта/);
 assert.match(empty.textContent,/Комплект объединяет требования раздела/);
 assert.ok([...editor.d.querySelectorAll('[data-package-set-new]')].length>=1,'an editor can start from the empty state');
 assert.ok([...editor.d.querySelectorAll('button')].some(button=>button.textContent.trim()==='Недостающие в CSV'));
 assert.equal(editor.errors.length,0);
 editor.dom.window.close();
 const viewerEmpty=await island({role:'viewer',sets:[]});
 assert.ok(viewerEmpty.d.querySelector('.astryx-empty-state'));
 assert.equal(viewerEmpty.d.querySelectorAll('[data-package-set-new]').length,0);
 assert.equal(viewerEmpty.errors.length,0);
 viewerEmpty.dom.window.close();
});
