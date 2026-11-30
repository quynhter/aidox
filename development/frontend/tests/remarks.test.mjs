import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from '../dependencies.mjs';

const asset=name=>readFileSync(new URL('../../../app/itd/web_assets/'+name,import.meta.url),'utf8');
const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));

function setup({role='editor',remarks=null,RDOM=null}={}){
 const dom=new JSDOM('<html><body><div id="content"></div><dialog id="editor-dialog"><h2 class="dialog-title"></h2><div id="editor-content"></div></dialog><div id="notice"></div><div id="editor-notice"></div></body></html>',{runScripts:'outside-only'}),w=dom.window,d=w.document;
 w.esc=escape;
 w.option=(value,label,selected)=>`<option value="${escape(value)}"${value===selected?' selected':''}>${escape(label)}</option>`;
 w.icon=()=>'';
 w.title=(name,sub)=>`<div class="title-row"><h1>${escape(name)}</h1><p>${escape(sub)}</p></div>`;
 w.card=(title,content)=>`<section class="card"><h2>${escape(title)}</h2>${content}</section>`;
 w.journalTable=(headers,rows)=>`<div class="table-scroll"><table><thead><tr>${headers.map(h=>`<th>${escape(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(cells=>`<tr>${cells.map(cell=>`<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
 w.displayTableDate=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')?value.split('-').reverse().join('.'):value;
 w.formatDateTime=value=>value;
 w.uploadZone=(id,label)=>`<div class="file-drop"><input type="file" id="${id}" hidden></div>`;
 w.currentUser={role};
 w.projectId=2;
 w.workspaceView='remarks';
 w.pdata={acts:[{id:4,act_num:'01/ЭОМ',act_type:'АОСР'}],releases:[{id:5,path:'ИТД/выпуск.pdf'}],attachments:[{id:6,title:'Схема',original_name:'схема.pdf'}]};
 w.state={object:{id:1,name:'Объект'},projects:[{id:2,code:'РД-01',name:'Электроснабжение'}]};
 w.eval(asset('remarks.js')+'\nwindow.remarksPage=remarksPage;window.remarkCardHtml=remarkCardHtml;window.remarkTargetPayload=remarkTargetPayload;window.remarkRowCells=remarkRowCells;window.remarksTableHtml=remarksTableHtml;window.__setRemarksData=value=>{remarksData=value;};');
 w.__setRemarksData(remarks);
 return {dom,w,d};
}

const row={id:7,number:'ЗМ-2026-001',remark_date:'2026-01-10',object_name:'Объект',project_label:'РД-01 «Электроснабжение»',target_label:'Документ 01/ЭОМ · АОСР',description:'</td><script>alert(1)</script>',responsible_name:'Петров',due_date:'2026-02-10',status:'Новое',closing:0,overdue:true};
const detail={...row,author_name:'Пользователь 2',closed_at:null,revision:3,comments:[{id:1,text:'Фото',author_name:'Петров',created_at:'2026-01-11T10:00:00Z'}],attachments:[{id:9,original_name:'фото.jpg',title:'Фото'}],history:[{id:1,action:'Создано',status_from:null,status_to:'Новое',comment:null,author_name:'Петров',created_at:'2026-01-10T10:00:00Z'}],statuses:[{name:'Новое',closing:0},{name:'В работе',closing:0},{name:'Устранено',closing:1}],capabilities:{write:true,edit:true,delete:false}};

test('registry table escapes text, marks overdue and opens the card by button',()=>{
 const {dom,w,d}=setup({remarks:{remarks:[row],counters:{total:1,open:1,overdue:1,closed:0},statuses:[]}});
 const html=w.remarksPage();
 assert.match(html,/Реестр замечаний/);
 assert.match(html,/ЗМ-2026-001/);
 assert.match(html,/Срок устранения/);
 assert.match(html,/Просрочено/);
 assert.match(html,/class="remark-overdue">Да/);
 assert.match(html,/data-open-remark="7"/);
 assert.doesNotMatch(html,/<script>alert/);
 assert.match(html,/&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
 const empty=setup({remarks:{remarks:[],counters:{total:0,open:0,overdue:0,closed:0},statuses:[]}});
 assert.match(empty.w.remarksPage(),/Счётчики относятся ко всем замечаниям/);
 dom.window.close();empty.dom.window.close();
});

test('counters and creation are shown by role; viewer keeps read-only list',()=>{
 const editor=setup({role:'editor',remarks:{remarks:[row],counters:{total:4,open:2,overdue:1,closed:2},statuses:[]}});
 const editorHtml=editor.w.remarksPage();
 for(const value of ['4','2','1','2'])assert.match(editorHtml,new RegExp(`<strong>${value}</strong>`));
 assert.match(editorHtml,/data-remark-new/);
 const viewer=setup({role:'viewer',remarks:{remarks:[row],counters:{total:1,open:1,overdue:1,closed:0},statuses:[]}});
 assert.doesNotMatch(viewer.w.remarksPage(),/data-remark-new/);
 assert.match(viewer.w.remarksPage(),/Экспорт CSV/);
 editor.dom.window.close();viewer.dom.window.close();
});

test('card shows editable forms only for an authorized editor and delete only for admin',()=>{
 const {dom,w,d}=setup({role:'editor'});
 const editorCard=w.remarkCardHtml(detail);
 assert.match(editorCard,/id="remark-edit-form"/);
 assert.match(editorCard,/id="remark-status-form"/);
 assert.match(editorCard,/id="remark-comment-form"/);
 assert.match(editorCard,/id="remark-upload-7"/);
 assert.doesNotMatch(editorCard,/data-remark-delete/);
 assert.match(editorCard,/Фото/);
 assert.match(editorCard,/Создано/);
 const adminCard=w.remarkCardHtml({...detail,capabilities:{write:true,edit:true,delete:true}});
 assert.match(adminCard,/data-remark-delete="7"/);
 const viewerCard=w.remarkCardHtml({...detail,capabilities:{write:false,edit:false,delete:false}});
 assert.doesNotMatch(viewerCard,/<form/);
 assert.doesNotMatch(viewerCard,/data-remark-delete/);
 assert.match(viewerCard,/Петров/);
 dom.window.close();
});

test('card actions are native buttons and targets map to exact identifiers',()=>{
 const {dom,w}=setup({role:'editor'});
 const card=w.remarkCardHtml(detail);
 assert.doesNotMatch(card,/onclick=|onchange=|href="javascript:/);
 for(const match of card.matchAll(/<button ([^>]*)>/g))assert.match(match[1],/type="(submit|button)"/);
 const payload=value=>JSON.parse(JSON.stringify(w.remarkTargetPayload(value)));
 assert.deepEqual(payload(''),{act_id:null,target_release_id:null,attachment_id:null});
 assert.deepEqual(payload('act:4'),{act_id:4,target_release_id:null,attachment_id:null});
 assert.deepEqual(payload('release:5'),{act_id:null,target_release_id:5,attachment_id:null});
 assert.deepEqual(payload('attachment:6'),{act_id:null,target_release_id:null,attachment_id:6});
 dom.window.close();
});

test('shared table builder derives date and select filters from the registry columns',()=>{
 const second={...row,id:8,number:'ЗМ-2026-002',status:'Закрыто',closing:1,overdue:false,object_name:'Другой объект',remark_date:'2026-02-01'};
 const third={...row,id:9,number:'ЗМ-2026-003',remark_date:'2026-03-01',due_date:'2026-04-01'};
 const {dom,w,d}=setup({remarks:{remarks:[row,second,third],counters:{total:3,open:2,overdue:2,closed:1},statuses:[]}});
 const host=d.createElement('div');host.innerHTML=w.remarksTableHtml({remarks:[row,second,third]});
 d.body.append(host);
 const ui=asset('ui.js'),tables=asset('tables.js');
 const source=tables.slice(0,tables.indexOf('function savedTablePreferences('))
  +tables.slice(tables.indexOf('function tableLabel('),tables.indexOf('function buildTableFilters('))
  +ui.slice(ui.indexOf('function tableColumnType('),ui.indexOf('function addTableFiller('));
 w.eval(source+'\nwindow.tableFilterColumns=tableFilterColumns;');
 const table=host.querySelector('table');
 const model={headers:[...table.tHead.rows[0].cells],rows:[...table.tBodies[0].rows],values:new WeakMap()};
 const filters=w.tableFilterColumns(model,model.rows),byLabel=label=>filters.find(column=>model.headers[column.index].textContent.trim()===label);
 const actual=JSON.parse(JSON.stringify(filters.map(column=>[model.headers[column.index].textContent.trim(),column.kind])));
 assert.deepEqual(actual,[
  ['Дата','date'],['Объект / раздел','select'],['Срок устранения','date'],['Просрочено','select'],['Статус','select']]);
 assert.deepEqual([...byLabel('Просрочено').options],['Да','Нет']);
 assert.deepEqual([...byLabel('Статус').options],['Закрыто','Новое']);
 assert.equal(byLabel('Объект / раздел').options.length,2);
 dom.window.close();
});

test('notifications page lists only provided events and allows reading all',()=>{
 const dom=new JSDOM('<html><body><div id="content"></div></body></html>',{runScripts:'outside-only'}),w=dom.window;
 w.esc=escape;w.icon=()=>'';w.title=(name,sub)=>`<h1>${escape(name)}</h1><p>${escape(sub)}</p>`;w.card=(title,content)=>`<section class="card"><h2>${escape(title)}</h2>${content}</section>`;w.formatDateTime=value=>value;
 w.eval(asset('notifications.js')+'\nwindow.notificationsPage=notificationsPage;window.__setNotificationsData=value=>{notificationsData=value;};');
 w.__setNotificationsData({unread:1,items:[{id:3,kind:'remark-status',text:'Замечание ЗМ-2026-001: статус «В работе»',link:'remark:7',is_read:0,created_at:'2026-01-11T10:00:00Z'}]});
 const html=w.notificationsPage();
 assert.match(html,/data-notification-open="3"/);
 assert.match(html,/data-notifications-read/);
 assert.match(html,/Смена статуса/);
 assert.match(html,/не прочитано/);
 w.__setNotificationsData({unread:0,items:[]});
 const empty=w.notificationsPage();
 assert.match(empty,/Уведомлений пока нет/);
 assert.match(empty,/data-notifications-read disabled/);
 dom.window.close();
});
