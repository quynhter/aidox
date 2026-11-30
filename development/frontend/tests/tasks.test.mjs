import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from '../dependencies.mjs';

const asset=name=>readFileSync(new URL('../../../app/itd/web_assets/'+name,import.meta.url),'utf8');
const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));

function setup({role='editor'}={}){
 const dom=new JSDOM('<html><body><div id="content"></div><dialog id="editor-dialog"><h2 class="dialog-title"></h2><div id="editor-content"></div></dialog><div id="notice"></div><div id="editor-notice"></div></body></html>',{runScripts:'outside-only'}),w=dom.window,d=w.document;
 w.esc=escape;
 w.option=(value,label,selected)=>`<option value="${escape(value)}"${value==selected?' selected':''}>${escape(label)}</option>`;
 w.icon=()=>'';
 w.title=(name,sub)=>`<div class="title-row"><h1>${escape(name)}</h1><p>${escape(sub)}</p></div>`;
 w.card=(title,content)=>`<section class="card"><h2>${escape(title)}</h2>${content}</section>`;
 w.journalTable=(headers,rows)=>`<div class="table-scroll"><table><thead><tr>${headers.map(h=>`<th>${escape(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(cells=>`<tr>${cells.map(cell=>`<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
 w.displayTableDate=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')?value.split('-').reverse().join('.'):value;
 w.formatDateTime=value=>value;
 w.currentUser={role};w.projectId=2;w.workspaceView='tasks';
 w.state={object:{id:1,name:'Объект'},projects:[{id:2,code:'РД-01',name:'Электроснабжение'}]};
 w.eval(asset('tasks.js')+'\nwindow.tasksPage=tasksPage;window.taskCardHtml=taskCardHtml;window.taskTargetPayload=taskTargetPayload;window.taskTargetOptions=taskTargetOptions;window.taskRowCells=taskRowCells;window.tasksTableHtml=tasksTableHtml;window.__setTasksData=value=>{tasksData=value;};');
 return {dom,w,d};
}

const task={id:5,title:'Проверить крепление',status:'Новая',priority:'Высокий',object_name:'Объект',project_label:'РД-01 «Электроснабжение»',target_label:'Документ 01/ЭОМ',description:'Проверить <b>узел</b>',assignee_name:'Пётр Иванов',creator_name:'Анна Петрова',due_date:'2026-02-01',version:2,overdue:true};
const cardData={...task,comments:[{id:1,text:'Фото',author_name:'Пётр',created_at:'2026-01-11T10:00:00Z'}],history:[{id:1,event:'Создана задача',before_value:null,after_value:'Новая',reason:null,actor_name:'Анна',created_at:'2026-01-10T10:00:00Z'}],capabilities:{write:true,edit:true,comment:true,delete:false,actions:[{key:'start',label:'Начать работу',to:'В работе'},{key:'cancel',label:'Отменить задачу',to:'Отменена'}]}};
const targets={acts:[{id:4,kind:'act',label:'Документ 04. АОСР'}],releases:[{id:5,kind:'release',label:'Выпуск выпуск.pdf'}],attachments:[],remarks:[{id:6,kind:'remark',label:'Замечание ЗМ-2026-001'}]};

test('registry shows counters, scope toggles and escaped rows',()=>{
 const {dom,w}=setup({});
 w.__setTasksData({tasks:[task],counters:{active:3,overdue:2,review:1,done:4}});
 const html=w.tasksPage();
 for(const value of ['3','2','1','4'])assert.match(html,new RegExp(`<strong>${value}</strong>`));
 assert.match(html,/data-task-scope="all" aria-pressed="true"/);
 assert.match(html,/data-task-scope="mine" aria-pressed="false"/);
 assert.match(html,/data-task-new/);
 assert.match(html,/data-open-task="5"/);
 assert.match(html,/Проверить крепление/);
 assert.match(html,/task-priority high/);
 assert.match(html,/task-status is-open/);
 assert.match(html,/remark-overdue">Да/);
 dom.window.close();
});

test('viewer sees the register without creation controls',()=>{
 const {dom,w}=setup({role:'viewer'});
 w.__setTasksData({tasks:[task],counters:{active:1,overdue:1,review:0,done:0}});
 const html=w.tasksPage();
 assert.doesNotMatch(html,/data-task-new/);
 assert.match(html,/Экспорт CSV/);
 assert.match(html,/data-open-task="5"/);
 dom.window.close();
});

test('card exposes transitions, edit and comment forms by rights',()=>{
 const {dom,w}=setup({});
 const editorCard=w.taskCardHtml(cardData,[{id:2,name:'Пётр Иванов',role:'editor'}],targets);
 assert.match(editorCard,/id="task-edit-form"/);
 assert.match(editorCard,/id="task-comment-form"/);
 assert.match(editorCard,/data-task-transition="start"/);
 assert.match(editorCard,/data-task-transition="cancel"/);
 assert.match(editorCard,/id="task-transition-reason"/);
 assert.match(editorCard,/Проверить &lt;b&gt;узел&lt;\/b&gt;/);
 assert.match(editorCard,/Создана задача/);
 const viewerCard=w.taskCardHtml({...cardData,capabilities:{write:false,edit:false,comment:false,actions:[]}},[],targets);
 assert.doesNotMatch(viewerCard,/<form/);
 assert.doesNotMatch(viewerCard,/data-task-transition/);
 assert.match(viewerCard,/Пётр Иванов/);
 dom.window.close();
});

test('actions are native buttons and targets map exactly',()=>{
 const {dom,w}=setup({});
 const html=w.taskCardHtml(cardData,[],targets);
 assert.doesNotMatch(html,/onclick=|onchange=|href="javascript:/);
 for(const match of html.matchAll(/<button ([^>]*)>/g))assert.match(match[1],/type="(submit|button)"/);
 const payload=value=>JSON.parse(JSON.stringify(w.taskTargetPayload(value)));
 assert.deepEqual(payload(''),{act_id:null,target_release_id:null,attachment_id:null,remark_id:null});
 assert.deepEqual(payload('act:4'),{act_id:4,target_release_id:null,attachment_id:null,remark_id:null});
 assert.deepEqual(payload('remark:6'),{act_id:null,target_release_id:null,attachment_id:null,remark_id:6});
 assert.match(w.taskTargetOptions(targets,'remark:6'),/<optgroup label="Документы">/);
 assert.match(w.taskTargetOptions(targets,'remark:6'),/value="remark:6" selected/);
 dom.window.close();
});

test('shared table builder derives date and select filters from task columns',()=>{
 const second={...task,id:6,status:'Выполнена',priority:'Низкий',due_date:'2026-03-01',assignee_name:'Анна Петрова',overdue:false};
 const third={...task,id:7,status:'В работе',priority:'Высокий',due_date:'2026-04-01',assignee_name:'Олег Сидоров',overdue:false};
 const fourth={...task,id:8,status:'Новая',priority:'Срочный',due_date:'2026-05-01',overdue:false};
 const {dom,w,d}=setup({});
 const host=d.createElement('div');host.innerHTML=w.tasksTableHtml({tasks:[task,second,third,fourth]});d.body.append(host);
 const ui=asset('ui.js'),tables=asset('tables.js');
 const source=tables.slice(0,tables.indexOf('function savedTablePreferences('))
  +tables.slice(tables.indexOf('function tableLabel('),tables.indexOf('function buildTableFilters('))
  +ui.slice(ui.indexOf('function tableColumnType('),ui.indexOf('function addTableFiller('));
 w.eval(source+'\nwindow.tableFilterColumns=tableFilterColumns;');
 const table=host.querySelector('table'),model={headers:[...table.tHead.rows[0].cells],rows:[...table.tBodies[0].rows],values:new WeakMap()};
 const filters=w.tableFilterColumns(model,model.rows);
 const actual=JSON.parse(JSON.stringify(filters.map(column=>[model.headers[column.index].textContent.trim(),column.kind])));
 assert.deepEqual(actual,[['Исполнитель','select'],['Срок','date'],['Приоритет','select'],['Состояние','select'],['Просрочено','select']]);
 dom.window.close();
});
