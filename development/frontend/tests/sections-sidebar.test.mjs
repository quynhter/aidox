import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from '../dependencies.mjs';

const source=readFileSync(new URL('../../../app/itd/web_assets/app.js',import.meta.url),'utf8');
// Ядро хранит состояние, помощники, render и страницы разделов/участников;
// обработчик — основной слушатель кликов с переключением карточек.
const core=source.slice(0,source.indexOf('function projectGuard('));
const handlerStart=source.indexOf("document.addEventListener('click',async e=>{const b=e.target.closest('button')");
const handler=source.slice(handlerStart,source.indexOf('\n});',handlerStart)+4);
const hook=`
window.__t={
 set(vars){for(const[key,value]of Object.entries(vars)){
  if(key==='state')state=value;else if(key==='projectIndex')projectIndex=value;else if(key==='workspaceView')workspaceView=value;
  else if(key==='step')step=value;else if(key==='meta')meta=value;else if(key==='pdata')pdata=value;
  else if(key==='pending')pending=value;else if(key==='dirty')dirty=value;else if(key==='formDirty')formDirty=value;
  else if(key==='orgIndex')orgIndex=value;else if(key==='projectId')projectId=value;}},
 render,projectsPanel,rdPage,projectSidebar,
 get projectIndex(){return projectIndex;},
 get dirty(){return dirty;},
 calm(){decorateSelects=()=>{};notice=()=>{};toast=()=>{};action=fn=>fn();}
};`;

function setup(){
 const dom=new JSDOM('<main><div id="sidebar"></div><div id="content"></div><div id="actions"></div></main><dialog id="editor-dialog"></dialog><div id="notice"></div><div id="toast"></div>',{runScripts:'outside-only',url:'http://localhost/?view=rd'});
 const w=dom.window,d=w.document,calls=[];
 w.templateSets=['basic'];
 w.uploadZone=()=>'<div class="dropzone"></div>';
 w.displayTableDate=value=>value||'';
 w.idPage=()=>'<h1>ИД</h1>';
 w.accountPage=()=>'';w.remarksPage=()=>'';w.notificationsPage=()=>'';w.tasksPage=()=>'';
 w.navigateGuarded=()=>{};w.suspendWorkspace=()=>{};
 w.createWorkspaceDialog=()=>({open:()=>{},close:()=>{},setTitle:()=>{}});
 w.journalSection='0';w.sessionSuspended=false;
 w.currentUser={role:'editor',workspace_id:'db',id:1};
 w.ITDDesign={renderNav:()=>{},renderSourceFiles:()=>{},renderRegistry:()=>{},renderProjectRecords:()=>{}};
 for(const name of ['mountRegistry','mountSourceFiles','mountSchemes','mountTemplates','mountDocuments','mountResources','mountFacts','mountIncoming','mountQuality','mountCable','mountWork','mountJournal','mountWorkflow','mountAssistantSettings','mountSectionTabs'])w[name]=()=>{};
 w.action=fn=>fn();
 w.loadProject=async(id,activate)=>calls.push(['loadProject',id,activate]);
 w.confirmWorkspace=async()=>true;
 w.openEditor=()=>{};w.closeEditor=()=>{};
 w.eval(core+'\n'+handler+'\n'+hook);
 w.__t.calm();
 return{dom,w,d,t:w.__t,calls};
}

test('Разделы показывают карточки слева и поля выбранной карточки справа',async()=>{
 const{dom,d,t,calls}=setup();
 t.set({
  meta:{roles:{contractor:'Подрядчик'},document_roles:{}},
  workspaceView:'rd',step:2,projectId:7,pdata:{attachments:[]},
  state:{object:{id:1},participants:[],projects:[
   {id:7,section_code:'P01',code:'1.1',name:'Раздел один',form_set:null},
   {section_code:'',code:'',name:'',form_set:null}],token:null},
  projectIndex:0,pending:[],dirty:false,formDirty:false
 });
 t.render();
 // Слева карточки как у участников; кнопка добавления внизу списка.
 const sidebar=d.querySelector('#sidebar');
 assert.equal(sidebar.hidden,false);
 const cards=[...sidebar.querySelectorAll('[data-project-card]')];
 assert.equal(cards.length,2);
 assert.equal(cards[0].classList.contains('selected'),true);
 assert.match(cards[0].textContent,/P01/);
 assert.match(cards[0].textContent,/Раздел один/);
 assert.match(sidebar.textContent,/Добавить раздел/);
 // Справа поля выбранного раздела; кнопка активации остаётся в div.split шапки.
 const content=d.querySelector('#content');
 assert.equal(content.querySelector('.split > h3').textContent,'Раздел один');
 const activate=content.querySelector('.split > [data-project="7"]');
 assert.ok(activate,'кнопка активации внутри div.split');
 assert.match(activate.textContent,/Выбран/);
 assert.ok(content.querySelector('[data-path="projects.0.name"]'));
 assert.equal(content.querySelector('[data-path="projects.1.name"]'),null,'поля других разделов скрыты');
 // Клик по карточке открывает поля этого раздела.
 cards[1].click();
 assert.equal(t.projectIndex,1);
 const cardsAfter=[...d.querySelectorAll('#sidebar [data-project-card]')];
 assert.equal(cardsAfter[1].classList.contains('selected'),true);
 assert.ok(d.querySelector('#content [data-path="projects.1.name"]'));
 assert.equal(d.querySelector('#content [data-path="projects.0.name"]'),null);
 // У несохранённого раздела в том же split вместо активации кнопка «Убрать».
 assert.ok(d.querySelector('#content .split > [data-remove-project="1"]'));
 assert.equal(d.querySelector('#content .split > [data-project]'),null);
 // Активация сохранённого раздела выбирает рабочий раздел.
 cardsAfter[0].click();
 d.querySelector('#content .split > [data-project="7"]').click();
 await new Promise(resolve=>setTimeout(resolve,0));
 assert.deepEqual(calls,[['loadProject','7',true]]);
 dom.window.close();
});

test('добавление раздела открывает новую карточку, а удаление несохранённого возвращает выбор',()=>{
 const{dom,d,t}=setup();
 t.set({
  meta:{roles:{},document_roles:{}},workspaceView:'rd',step:2,projectId:7,pdata:null,
  state:{object:{id:1},participants:[],projects:[{id:7,section_code:'P01',code:'',name:'Раздел',form_set:null}],token:null},
  projectIndex:0,pending:[],dirty:false,formDirty:false
 });
 t.render();
 d.querySelector('#sidebar [data-action="add-project"]').click();
 assert.equal(t.projectIndex,1);
 const cards=[...d.querySelectorAll('#sidebar [data-project-card]')];
 assert.equal(cards.length,2);
 assert.equal(cards[1].classList.contains('selected'),true);
 assert.match(cards[1].textContent,/Не сохранён/);
 assert.ok(d.querySelector('#content .split > [data-remove-project="1"]'));
 // Удаление несохранённого раздела возвращает выбор к сохранённому.
 d.querySelector('#content .split > [data-remove-project="1"]').click();
 assert.equal(t.projectIndex,0);
 assert.equal(d.querySelectorAll('#sidebar [data-project-card]').length,1);
 assert.equal(t.dirty,true);
 dom.window.close();
});

test('вкладка Участники сохраняет свой список карточек в боковой панели',()=>{
 const{dom,d,t}=setup();
 t.set({
  meta:{roles:{contractor:'Подрядчик'},document_roles:{}},
  workspaceView:'participants',step:1,projectId:null,pdata:null,
  state:{object:{id:1},participants:[{id:3,full_name:'Строитель',roles:['contractor'],document_roles:[],representatives:[]}],projects:[],token:null},
  orgIndex:0,projectIndex:0,pending:[],dirty:false,formDirty:false
 });
 t.render();
 const cards=[...d.querySelectorAll('#sidebar [data-org]')];
 assert.equal(cards.length,1);
 assert.match(cards[0].textContent,/Строитель/);
 assert.ok(d.querySelector('#content [data-path="participants.0.full_name"]'));
 dom.window.close();
});

test('остальные вкладки не показывают боковую панель разделов',()=>{
 const{dom,d,t}=setup();
 t.set({
  meta:{roles:{},document_roles:{}},workspaceView:'registry',step:3,projectId:7,pdata:{},
  state:{object:{id:1},participants:[],projects:[],token:null},projectIndex:0,pending:[],dirty:false,formDirty:false
 });
 t.render();
 const sidebar=d.querySelector('#sidebar');
 assert.equal(sidebar.hidden,true);
 assert.equal(sidebar.innerHTML,'');
 assert.equal(d.querySelector('main').classList.contains('no-sidebar'),true);
 dom.window.close();
});