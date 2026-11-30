import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM,VirtualConsole} from '../dependencies.mjs';
import {displayTaskDate,taskColumns,taskCounters,taskCsv,taskRow,taskScopes,taskTableHeaders} from '../../../app/frontend/src/tasks-model.mjs';

const asset=name=>readFileSync(new URL('../../../app/itd/web_assets/'+name,import.meta.url),'utf8');
const bundle=asset('design.js');
const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const tick=(ms=20)=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(fn){for(let i=0;i<60;i++){if(fn())return;await tick();}assert.ok(fn(),'tasks island did not settle');}

function setup({role='editor',tasks=null}={}){
 const dom=new JSDOM('<html><body><div id="content"></div><dialog id="editor-dialog"><h2 class="dialog-title"></h2><div id="editor-content"></div></dialog><div id="notice"></div><div id="editor-notice"></div></body></html>',{runScripts:'outside-only'}),w=dom.window,d=w.document;
 w.esc=escape;
 w.$=selector=>d.querySelector(selector);
 w.option=(value,label,selected)=>`<option value="${escape(value)}"${value==selected?' selected':''}>${escape(label)}</option>`;
 w.icon=()=>'';
 w.title=(name,sub)=>`<div class="title-row"><h1>${escape(name)}</h1><p>${escape(sub)}</p></div>`;
 w.card=(title,content)=>`<section class="card"><h2>${escape(title)}</h2>${content}</section>`;
 w.journalTable=(headers,rows)=>`<div class="table-scroll"><table><thead><tr>${headers.map(h=>`<th>${escape(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(cells=>`<tr>${cells.map(cell=>`<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
 w.displayTableDate=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')?value.split('-').reverse().join('.'):value;
 w.formatDateTime=value=>value;
 w.formDirty=false;w.dirty=false;
 w.currentUser={role,workspace_id:'ws-1'};
 w.projectId=2;w.workspaceView='tasks';
 w.state={object:{id:1,name:'Объект'},projects:[{id:2,code:'РД-01',name:'Электроснабжение'}]};
 w.eval(asset('tasks.js')+'\nwindow.tasksPage=tasksPage;window.taskCardHtml=taskCardHtml;window.taskTargetPayload=taskTargetPayload;window.taskTargetOptions=taskTargetOptions;window.mountTasks=mountTasks;window.resetTasksFilter=resetTasksFilter;'
  +'window.__setTasksData=value=>{tasksData=value;};window.__tasksData=()=>tasksData;window.__setScope=value=>{tasksScope=value;};window.__scope=()=>tasksScope;window.__setOverdue=value=>{tasksOverdue=value;};window.__overdue=()=>tasksOverdue;');
 w.__setTasksData(tasks);
 return {dom,w,d};
}

function island({role='editor',data,scope='all',filterOverdue=false,theme='light'}={}){
 const errors=[],log=new VirtualConsole();log.on('jsdomError',error=>errors.push(error));log.on('error',error=>errors.push(error));
 const dom=new JSDOM(`<html data-theme="${theme}"><body><div id="content"><div id="tasks-app"></div></div><div id="command-root"></div></body></html>`,{url:'http://localhost/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:log}),w=dom.window,d=w.document;
 w.CSS={supports:()=>false,escape:String};w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
 w.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};w.IntersectionObserver=class{observe(){}unobserve(){}disconnect(){}};
 w.HTMLElement.prototype.scrollIntoView=function(){};
 w.eval(bundle);
 const calls=[];
 w.ITDDesign.renderTasks(d.querySelector('#tasks-app'),{data,role,workspaceId:'ws-1',projectId:2,scope,filterOverdue,
  onOpen:id=>calls.push(['open',id]),onNew:()=>calls.push(['new']),onExport:()=>calls.push(['export']),
  onScope:value=>calls.push(['scope',value]),onOverdue:()=>calls.push(['overdue']),onResetFilter:()=>calls.push(['reset'])});
 return until(()=>d.querySelector('.astryx-data-grid')).then(()=>({dom,w,d,calls,errors}));
}

const task={id:5,title:'Проверить крепление',status:'Новая',priority:'Высокий',object_name:'Объект',project_label:'РД-01 «Электроснабжение»',target_label:'Документ 01/ЭОМ',description:'Проверить <b>узел</b>',assignee_name:'Пётр Иванов',creator_name:'Анна Петрова',due_date:'2026-02-01',version:2,overdue:true};
const second={...task,id:6,title:'Согласовать схему',status:'Выполнена',priority:'Низкий',assignee_name:'Анна Петрова',due_date:'2026-03-01',overdue:false,object_name:'Другой объект',project_label:''};
const counters={active:3,overdue:2,review:1,done:4};
const cardData={...task,comments:[{id:1,text:'Фото',author_name:'Пётр',created_at:'2026-01-11T10:00:00Z'}],history:[{id:1,event:'Создана задача',before_value:null,after_value:'Новая',reason:null,actor_name:'Анна',created_at:'2026-01-10T10:00:00Z'}],capabilities:{write:true,edit:true,comment:true,delete:false,actions:[{key:'start',label:'Начать работу',to:'В работе'},{key:'cancel',label:'Отменить задачу',to:'Отменена'}]}};
const targets={acts:[{id:4,kind:'act',label:'Документ 04. АОСР'}],releases:[{id:5,kind:'release',label:'Выпуск выпуск.pdf'}],attachments:[],remarks:[{id:6,kind:'remark',label:'Замечание ЗМ-2026-001'}]};

test('page shell defers the registry to the island and keeps the native loading placeholder',()=>{
 const loading=setup({tasks:null});
 const placeholder=loading.w.tasksPage();
 assert.match(placeholder,/Задачи/);
 assert.match(placeholder,/Поручения по объектам/);
 assert.match(placeholder,/Загрузка задач/);
 assert.doesNotMatch(placeholder,/tasks-app/);
 assert.doesNotMatch(placeholder,/<table/);
 assert.doesNotMatch(placeholder,/data-task-new|data-task-scope|data-task-export/);
 loading.dom.window.close();
 const loaded=setup({tasks:{tasks:[task],counters}});
 const page=loaded.w.tasksPage();
 assert.match(page,/Задачи/);
 assert.match(page,/<div id="tasks-app"><\/div>/);
 assert.doesNotMatch(page,/data-open-task|<table|data-task-new|data-task-export|data-task-scope/);
 loaded.dom.window.close();
});

test('native bridge loads the registry once and passes data, rights, scope and actions to the island',async()=>{
 const {dom,w,d}=setup({role:'editor',tasks:null});
 const requests=[],mounts=[],downloads=[];
 let renders=0;
 w.ITDDesign={renderTasks:(host,props)=>mounts.push({host,props})};
 w.api=async path=>{requests.push(path);return path.startsWith('/api/task?')?{...task,capabilities:{write:false,edit:false,comment:false,actions:[]}}:{tasks:[task,second],counters};};
 w.action=fn=>Promise.resolve(fn());
 w.downloadManual=async(path,name)=>downloads.push([path,name]);
 w.openEditor=()=>{};w.editorWindow={setTitle(){}};w.decorateSelects=()=>{};
 w.render=()=>{renders++;};
 w.mountTasks();
 assert.equal(mounts.length,0,'the island must wait for loaded data');
 await tick();
 assert.deepEqual(requests,['/api/tasks?limit=100&scope=all']);
 assert.equal(renders,1,'the page is redrawn after the data arrives');
 d.getElementById('content').innerHTML=w.tasksPage();
 w.mountTasks();
 assert.equal(mounts.length,1);
 const {host,props}=mounts[0];
 assert.equal(host,d.querySelector('#tasks-app'));
 assert.equal(props.data.tasks[0].title,'Проверить крепление');
 assert.deepEqual({...props.data.counters},counters);
 assert.equal(props.role,'editor');
 assert.equal(props.workspaceId,'ws-1');
 assert.equal(props.projectId,2);
 assert.equal(props.scope,'all');
 assert.equal(props.filterOverdue,false);
 for(const name of ['onOpen','onNew','onExport','onScope','onOverdue','onResetFilter'])assert.equal(typeof props[name],'function',name);
 await props.onExport();
 assert.deepEqual(downloads,[['/api/v1/task-csv?scope=all','Задачи.csv']]);
 await props.onOpen(5);
 assert.equal(renders,1,'opening a card must not redraw the island before the server replies');
 await props.onScope('mine');
 await tick();
 assert.equal(w.__scope(),'mine');
 assert.deepEqual(requests.slice(-1),['/api/tasks?limit=100&scope=mine']);
 assert.equal(renders,2);
 await props.onOverdue();
 await tick();
 assert.equal(w.__overdue(),true);
 assert.deepEqual(requests.slice(-1),['/api/tasks?limit=100&scope=mine&overdue=1']);
 await props.onScope('created');
 await tick();
 assert.deepEqual(requests.slice(-1),['/api/tasks?limit=100&scope=created&overdue=1']);
 w.__setOverdue(true);
 w.__setTasksData(null);
 props.onResetFilter();
 await tick();
 assert.equal(w.__overdue(),false);
 assert.deepEqual(requests.slice(-1),['/api/tasks?limit=100&scope=created'],'the reset reloads the full registry');
 assert.deepEqual(requests,[
  '/api/tasks?limit=100&scope=all',
  '/api/task?id=5',
  '/api/tasks?limit=100&scope=mine',
  '/api/tasks?limit=100&scope=mine&overdue=1',
  '/api/tasks?limit=100&scope=created&overdue=1',
  '/api/tasks?limit=100&scope=created',
 ],'scope, overdue and reset keep the native API contracts');
 dom.window.close();
});

test('card exposes transitions, edit and comment forms by rights',()=>{
 const {dom,w}=setup({});
 const editorCard=w.taskCardHtml(cardData,[{id:2,name:'Пётр Иванов',role:'editor'}],targets);
 assert.match(editorCard,/<section data-astryx-section data-variant="transparent" data-padding="2"/);
 assert.match(editorCard,/<h3>Сведения<\/h3>/);
 assert.match(editorCard,/data-astryx-toolbar data-label="Действия перехода"/);
 assert.match(editorCard,/data-task-status>Новая</);
 assert.match(editorCard,/data-task-priority>Высокий</);
 assert.equal((editorCard.match(/class="pill/g)||[]).length,1,'Badge marks only the overdue exception');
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

test('registry columns keep date types, scope labels and guarded CSV without the action column',()=>{
 assert.deepEqual(taskColumns.map(column=>[column.label,column.type||'text',!!column.action]),[
  ['Задача','text',false],['Объект / раздел','text',false],['Исполнитель','text',false],['Срок','date',false],
  ['Приоритет','text',false],['Состояние','text',false],['Просрочено','text',false],['Действие','text',true]]);
 const headers=taskTableHeaders();
 assert.deepEqual(headers.filter(header=>!header.action).map(header=>header.label),
  ['Задача','Объект / раздел','Исполнитель','Срок','Приоритет','Состояние','Просрочено']);
 assert.deepEqual(headers.filter(header=>header.type==='date').map(header=>header.label),['Срок']);
 assert.deepEqual(headers.filter(header=>header.action).map(header=>header.label),['Действие']);
 assert.deepEqual(taskScopes,[['all','Все'],['mine','Мои'],['created','Поставленные мной']]);
 assert.equal(displayTaskDate('2026-02-01'),'01.02.2026');
 assert.equal(displayTaskDate(null),'—');
 const values=taskRow({...task,title:'=SUM(A1:A2); задача'});
 assert.equal(values.due_date,'01.02.2026');assert.equal(values.overdue,'Да');
 assert.equal(values.object,'Объект · РД-01 «Электроснабжение»');
 assert.equal(values.assignee,'Пётр Иванов');
 assert.deepEqual(taskCounters({counters}).map(counter=>[counter.key,counter.value,counter.label]),[
  ['active',3,'Активные'],['overdue',2,'Просрочены'],['review',1,'На проверке'],['done',4,'Выполнены']]);
 assert.deepEqual(taskCounters(null).map(counter=>counter.value),[0,0,0,0]);
 const csv=taskCsv([{...task,title:'=SUM(A1:A2); задача'},second]);
 assert.ok(csv.startsWith('\ufeff'));
 const lines=csv.split('\r\n');
 assert.equal(lines.length,3);
 assert.equal(lines[0].replace(/^\ufeff/,''),'"Задача";"Объект / раздел";"Исполнитель";"Срок";"Приоритет";"Состояние";"Просрочено"');
 assert.doesNotMatch(csv,/"Действие"/);
 assert.match(lines[1],/^"'=SUM\(A1:A2\); задача";/);
});

test('island renders counters, escapes text and opens a card through the open selector',async()=>{
 for(const theme of ['light','dark']){
  const unsafe={...second,title:'</td><script>alert(1)</script>'};
  const {dom,w,d,calls,errors}=await island({role:'editor',theme,data:{tasks:[task,unsafe],counters}});
  assert.deepEqual([...d.querySelectorAll('[data-task-counter]')].map(node=>[node.dataset.taskCounter,node.querySelector('strong').textContent,node.querySelector('span').textContent]),[
   ['active','3','Активные'],['overdue','2','Просрочены'],['review','1','На проверке'],['done','4','Выполнены']]);
  const grid=d.querySelector('.astryx-data-grid');
  assert.equal(d.querySelectorAll('.astryx-data-grid tbody tr').length,2);
  assert.match(grid.textContent,/Проверить крепление/);assert.match(grid.textContent,/01.02.2026/);assert.match(grid.textContent,/01.03.2026/);
  assert.match(grid.textContent,/<script>alert\(1\)<\/script>/);
  assert.equal(grid.querySelectorAll('script').length,0,'React must escape the title');
  const opening=[...d.querySelectorAll('[data-open-task]')];
  assert.deepEqual(opening.map(button=>button.dataset.openTask),['5','5','6','6']);
  assert.equal(opening[1].getAttribute('aria-label'),'Открыть задачу Проверить крепление');
  opening[0].click();await tick();
  assert.deepEqual(calls,[['open',5]],'both the title and the action open the same card once');
  assert.equal(d.querySelectorAll('.astryx-data-grid .astryx-badge').length,1,'Badge marks only the overdue exception');
  assert.equal(d.querySelector('.filter-note'),null);
  const scopes=[...d.querySelectorAll('[data-task-scope]')];
  assert.deepEqual(scopes.map(button=>[button.dataset.taskScope,button.getAttribute('aria-pressed')]),[['all','true'],['mine','false'],['created','false']]);
  scopes[1].click();await tick();
  assert.deepEqual(calls.at(-1),['scope','mine']);
  const overdue=d.querySelector('[data-task-overdue]');
  assert.equal(overdue.getAttribute('aria-pressed'),'false');
  overdue.click();await tick();
  assert.deepEqual(calls.at(-1),['overdue']);
  const csv=[...d.querySelectorAll('button')].find(button=>button.textContent.trim()==='Экспорт CSV');
  assert.ok(csv,'CSV export stays available for every role');
  csv.click();await tick();
  assert.deepEqual(calls.at(-1),['export']);
  assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
  dom.window.close();
 }
});

test('island hides creation for viewers, shows the overdue note and the empty state',async()=>{
 const viewer=await island({role:'viewer',data:{tasks:[task],counters},filterOverdue:true});
 const labels=[...viewer.d.querySelectorAll('button')].map(button=>button.textContent.trim());
 assert.ok(!labels.includes('Добавить задачу'));
 assert.ok(labels.includes('Экспорт CSV'));
 assert.equal(viewer.d.querySelector('[data-task-overdue]').getAttribute('aria-pressed'),'true');
 const note=viewer.d.querySelector('.filter-note');
 assert.ok(note);assert.equal(note.getAttribute('role'),'status');assert.match(note.textContent,/Показаны только просроченные задачи/);
 [...note.querySelectorAll('button')].find(button=>button.textContent.trim()==='Сбросить').click();await tick();
 assert.deepEqual(viewer.calls,[['reset']]);
 assert.equal(viewer.errors.length,0);
 viewer.dom.window.close();
 const editor=await island({role:'editor',data:{tasks:[],counters:{active:0,overdue:0,review:0,done:0}}});
 assert.ok([...editor.d.querySelectorAll('button')].some(button=>button.textContent.trim()==='Добавить задачу'));
 assert.match(editor.d.querySelector('.astryx-data-grid').textContent,/Записей пока нет/);
 assert.match(editor.d.querySelector('.astryx-data-grid').textContent,/Добавьте первую запись/);
 assert.equal(editor.d.querySelectorAll('.astryx-data-grid .astryx-badge').length,0);
 assert.equal(editor.errors.length,0);
 editor.dom.window.close();
});

test('island keeps shared filters, date column, column settings and pagination',async()=>{
 const rows=Array.from({length:63},(_,index)=>({...task,id:index+1,title:'Задача '+String(index+1).padStart(3,'0'),status:index%2?'Выполнена':'Новая',overdue:index%2===0,due_date:'2026-02-'+(index%28+1>9?index%28+1:'0'+(index%28+1))}));
 const {dom,w,d,errors}=await island({role:'editor',data:{tasks:rows,counters:{active:63,overdue:32,review:0,done:31}}});
 const view=d.querySelector('.astryx-data-grid');
 assert.ok(d.querySelector('[data-table-hooks="columnResize columnSettings filtering"]'));
 assert.equal(view.querySelectorAll('tbody tr').length,50);
 assert.match(d.querySelector('.astryx-page-line').textContent,/1–50 из 63/);
 d.querySelector('[aria-label="Перейти на страницу 2"]').click();await tick();
 assert.equal(view.querySelectorAll('tbody tr').length,13);
 const search=d.querySelector('[data-table-control="search"]');
 const setValue=Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype,'value').set;
 setValue.call(search,'Задача 057');
 search.dispatchEvent(new w.Event('input',{bubbles:true}));
 await tick();
 assert.equal(view.querySelectorAll('tbody tr').length,1);
 assert.match(view.textContent,/Задача 057/);
 assert.match(d.querySelector('.astryx-page-line').textContent,/1–1 из 1/);
 setValue.call(search,'');search.dispatchEvent(new w.Event('input',{bubbles:true}));
 await tick();
 assert.ok(d.querySelector('.astryx-data-grid th[data-column-key="due_date"]'),'the date column keeps its model key');
 assert.ok(d.querySelector('.astryx-data-grid th[data-column-key="title"]'));
 const sortOnce=()=>d.querySelector('.astryx-data-grid th[data-column-key="due_date"] button');
 sortOnce().click();await tick();
 sortOnce().click();await tick(60);
 assert.match(view.querySelector('tbody tr').textContent,/28\.02\.2026/,'dates sort as dates, not text');
 const columns=d.querySelector('[data-table-control="columns"]');
 columns.click();await until(()=>d.querySelector('.astryx-column-picker'));
 [...d.querySelectorAll('.astryx-column-picker input')].at(-1).click();await tick(60);
 const visibleHeaders=[...d.querySelectorAll('.astryx-data-grid thead th')].map(th=>th.textContent.trim());
 assert.equal(visibleHeaders.length,8,'seven business columns plus the flexible gutter');
 assert.ok(!visibleHeaders.includes('Действие'));
 assert.ok(visibleHeaders.includes('Состояние'));
 const combo=d.querySelector('.astryx-column-filters [role="combobox"]');
 assert.ok(combo,'the shared filter panel stays above the table');
 combo.click();
 const panel=()=>d.getElementById(combo.getAttribute('aria-controls'));
 await until(()=>panel()?.textContent.includes('Исполнитель'));
 const options=panel();
 assert.deepEqual([...options.querySelectorAll('[role="option"]')].map(option=>option.textContent.trim()),
  ['Задача','Объект / раздел','Исполнитель','Срок','Приоритет','Состояние','Просрочено']);
 assert.doesNotMatch(options.textContent,/Действие/);
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});
