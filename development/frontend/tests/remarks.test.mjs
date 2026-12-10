import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM,VirtualConsole} from '../dependencies.mjs';
import {displayRemarkDate,remarkColumns,remarkCsv,remarkRow,remarkTableHeaders} from '../../../app/frontend/src/remarks-model.mjs';

const asset=name=>readFileSync(new URL('../../../app/itd/web_assets/'+name,import.meta.url),'utf8');
const bundle=asset('design.js');
const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const tick=(ms=20)=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(fn){for(let i=0;i<60;i++){if(fn())return;await tick();}assert.ok(fn(),'remarks island did not settle');}

function setup({role='editor',remarks=null}={}){
 const dom=new JSDOM('<html><body><div id="content"></div><dialog id="editor-dialog"><h2 class="dialog-title"></h2><div id="editor-content"></div></dialog><div id="notice"></div><div id="editor-notice"></div></body></html>',{runScripts:'outside-only'}),w=dom.window,d=w.document;
 w.esc=escape;
 w.$=selector=>d.querySelector(selector);
 w.option=(value,label,selected)=>`<option value="${escape(value)}"${value===selected?' selected':''}>${escape(label)}</option>`;
 w.icon=()=>'';
 w.title=(name,sub)=>`<div class="title-row"><h1>${escape(name)}</h1><p>${escape(sub)}</p></div>`;
 w.card=(title,content)=>`<section class="card"><h2>${escape(title)}</h2>${content}</section>`;
 w.journalTable=(headers,rows)=>`<div class="table-scroll"><table><thead><tr>${headers.map(h=>`<th>${escape(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(cells=>`<tr>${cells.map(cell=>`<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
 w.displayTableDate=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')?value.split('-').reverse().join('.'):value;
 w.formatDateTime=value=>value;
 w.uploadZone=(id,label)=>`<div class="file-drop"><input type="file" id="${id}" hidden></div>`;
 w.currentUser={role,workspace_id:'ws-1'};
 w.projectId=2;
 w.workspaceView='remarks';
 w.formDirty=false;w.dirty=false;
 w.pdata={acts:[{id:4,act_num:'01/ЭОМ',act_type:'АОСР'}],releases:[{id:5,path:'ИТД/выпуск.pdf'}],attachments:[{id:6,title:'Схема',original_name:'схема.pdf'}]};
 w.state={object:{id:1,name:'Объект'},projects:[{id:2,code:'РД-01',name:'Электроснабжение'}]};
 w.eval(asset('bindings.js')+asset('remarks.js')+'\nwindow.remarksPage=remarksPage;window.remarkCardHtml=remarkCardHtml;window.mountRemarks=mountRemarks;window.__setRemarksData=value=>{remarksData=value;};window.__setRemarksFilter=value=>{remarksFilter=value;};window.__remarksFilter=()=>remarksFilter;');
 w.__setRemarksData(remarks);
 return {dom,w,d};
}

function island({role='editor',data,filterOverdue=false,theme='light'}={}){
 const errors=[],log=new VirtualConsole();log.on('jsdomError',error=>errors.push(error));log.on('error',error=>errors.push(error));
 const dom=new JSDOM(`<html data-theme="${theme}"><body><div id="content"><div id="remarks-app"></div></div><div id="command-root"></div></body></html>`,{url:'http://localhost/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:log}),w=dom.window,d=w.document;
 w.CSS={supports:()=>false,escape:String};w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
 w.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};w.IntersectionObserver=class{observe(){}unobserve(){}disconnect(){}};
 w.HTMLElement.prototype.scrollIntoView=function(){};
 w.eval(bundle);
 const calls=[];
 w.ITDDesign.renderRemarks(d.querySelector('#remarks-app'),{data,role,workspaceId:'ws-1',projectId:2,filterOverdue,onOpen:id=>calls.push(['open',id]),onNew:()=>calls.push(['new']),onExport:()=>calls.push(['export']),onResetFilter:()=>calls.push(['reset'])});
 return until(()=>d.querySelector('.astryx-data-grid')).then(()=>({dom,w,d,calls,errors}));
}

const row={id:7,number:'ЗМ-2026-001',remark_date:'2026-01-10',object_name:'Объект',project_label:'РД-01 «Электроснабжение»',target_label:'Документ 01/ЭОМ · АОСР',description:'</td><script>alert(1)</script>',responsible_name:'Петров',due_date:'2026-02-10',status:'Новое',closing:0,overdue:true};
const second={...row,id:8,number:'ЗМ-2026-002',status:'Закрыто',closing:1,overdue:false,object_name:'Другой объект',remark_date:'2026-02-01',description:'Повторная проверка'};
const counters={total:4,open:2,overdue:1,closed:2};
const detail={...row,author_name:'Пользователь 2',closed_at:null,revision:3,comments:[{id:1,text:'Фото',author_name:'Петров',created_at:'2026-01-11T10:00:00Z'}],attachments:[{id:9,original_name:'фото.jpg',title:'Фото'}],history:[{id:1,action:'Создано',status_from:null,status_to:'Новое',comment:null,author_name:'Петров',created_at:'2026-01-10T10:00:00Z'}],statuses:[{name:'Новое',closing:0},{name:'В работе',closing:0},{name:'Устранено',closing:1}],capabilities:{write:true,edit:true,delete:false}};

test('page shell defers the registry to the island and keeps the native loading placeholder',()=>{
 const loading=setup({remarks:null});
 const placeholder=loading.w.remarksPage();
 assert.match(placeholder,/Замечания/);
 assert.match(placeholder,/Загрузка реестра замечаний/);
 assert.doesNotMatch(placeholder,/remarks-app/);
 assert.doesNotMatch(placeholder,/<table/);
 loading.dom.window.close();
 const loaded=setup({remarks:{remarks:[row],counters,statuses:[]}});
 const page=loaded.w.remarksPage();
 assert.match(page,/Замечания/);
 assert.match(page,/<div id="remarks-app"><\/div>/);
 assert.doesNotMatch(page,/data-open-remark|<table|data-remark-new|data-remark-export/);
 loaded.dom.window.close();
});

test('native bridge loads the registry once and passes data, rights and actions to the island',async()=>{
 const {dom,w,d}=setup({role:'editor',remarks:null});
 const requests=[],mounts=[],downloads=[];
 let renders=0;
 w.ITDDesign={renderRemarks:(host,props)=>mounts.push({host,props})};
 w.api=async path=>{requests.push(path);if(path==='/api/assignees')return [{id:2,name:'Петров Иван',role:'editor'}];return path.startsWith('/api/remark?')?detail:{remarks:[row],counters,statuses:[]};};
 w.action=fn=>Promise.resolve(fn());
 w.downloadManual=async(path,name)=>downloads.push([path,name]);
 w.openEditor=()=>{};w.editorWindow={setTitle(){}};w.decorateSelects=()=>{};
 w.render=()=>{renders++;};
 w.mountRemarks();
 assert.equal(mounts.length,0,'the island must wait for loaded data');
 await tick();
 assert.deepEqual(requests,['/api/remarks?limit=500']);
 assert.equal(renders,1,'the page is redrawn after the data arrives');
 d.getElementById('content').innerHTML=w.remarksPage();
 w.mountRemarks();
 assert.equal(mounts.length,1);
 const {host,props}=mounts[0];
 assert.equal(host,d.querySelector('#remarks-app'));
 assert.equal(props.data.remarks[0].number,'ЗМ-2026-001');
 assert.deepEqual({...props.data.counters},counters);
 assert.equal(props.role,'editor');
 assert.equal(props.workspaceId,'ws-1');
 assert.equal(props.projectId,2);
 assert.equal(props.filterOverdue,false);
 for(const name of ['onOpen','onNew','onExport','onResetFilter'])assert.equal(typeof props[name],'function',name);
 await props.onExport();
 assert.deepEqual(downloads,[['/api/v1/remark-csv?limit=500','Замечания.csv']]);
 await props.onOpen(7);
 assert.equal(renders,1,'opening a card must not redraw the island before the server replies');
 w.__setRemarksFilter({overdue:true});
 props.onResetFilter();
 await tick();
 assert.deepEqual({...w.__remarksFilter()},{overdue:false});
 assert.deepEqual(requests,['/api/remarks?limit=500','/api/remark?id=7','/api/assignees','/api/remarks?limit=500'],'the reset reloads the full registry');
 assert.equal(renders,2);
 dom.window.close();
});

test('card shows editable forms only for an authorized editor and delete only for admin',()=>{
 const {dom,w}=setup({role:'editor'});
 const editorCard=w.remarkCardHtml(detail);
 assert.match(editorCard,/<section data-astryx-section data-variant="transparent" data-padding="2"/);
 assert.match(editorCard,/<h3>Сведения<\/h3>/);
 assert.match(editorCard,/data-astryx-toolbar data-label="Действия формы изменения"/);
 assert.match(editorCard,/data-remark-status>Новое</);
 assert.equal((editorCard.match(/class="pill/g)||[]).length,1,'Badge marks only the overdue exception');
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
 const unsafeCard=w.remarkCardHtml({...detail,description:'</td><script>alert(1)</script>'});
 assert.doesNotMatch(unsafeCard,/<script>alert/);
 assert.match(unsafeCard,/&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
 dom.window.close();
});

test('card actions are native buttons and the editor keeps the binding host',()=>{
 const {dom,w}=setup({role:'editor'});
 const card=w.remarkCardHtml(detail,[]);
 assert.doesNotMatch(card,/onclick=|onchange=|href="javascript:/);
 for(const match of card.matchAll(/<button ([^>]*)>/g))assert.match(match[1],/type="(submit|button)"/);
 assert.match(card,/data-binding-host/);
 assert.doesNotMatch(card,/name="target"/);
 assert.doesNotMatch(card,/name="responsible_name"/);
 assert.match(card,/name="responsible_user_id"/);
 dom.window.close();
});

test('registry columns keep date types, exclude the action column from filters and export guarded CSV',()=>{
 assert.deepEqual(remarkColumns.map(column=>[column.label,column.type||'text',!!column.action]),[
  ['Номер','text',false],['Дата','date',false],['Объект / раздел','text',false],['Связанные записи','text',false],
  ['Описание','text',false],['Ответственный','text',false],['Срок устранения','date',false],
  ['Просрочено','text',false],['Статус','text',false],['Действие','text',true]]);
 const headers=remarkTableHeaders();
 assert.deepEqual(headers.filter(header=>!header.action).map(header=>header.label),
  ['Номер','Дата','Объект / раздел','Связанные записи','Описание','Ответственный','Срок устранения','Просрочено','Статус']);
 assert.deepEqual(headers.filter(header=>header.type==='date').map(header=>header.label),['Дата','Срок устранения']);
 assert.deepEqual(headers.filter(header=>header.action).map(header=>header.label),['Действие']);
 assert.equal(displayRemarkDate('2026-01-10'),'10.01.2026');
 assert.equal(displayRemarkDate(null),'—');
 const values=remarkRow({...row,description:'=SUM(A1:A2); описание'});
 assert.equal(values.remark_date,'10.01.2026');assert.equal(values.due_date,'10.02.2026');
 assert.equal(values.overdue,'Да');assert.equal(values.object,'Объект · РД-01 «Электроснабжение»');
 const csv=remarkCsv([{...row,description:'=SUM(A1:A2); описание'},second]);
 assert.ok(csv.startsWith('\ufeff'));
 const lines=csv.split('\r\n');
 assert.equal(lines.length,3);
 assert.equal(lines[0].replace(/^\ufeff/,''),'"Номер";"Дата";"Объект / раздел";"Связанные записи";"Описание";"Ответственный";"Срок устранения";"Просрочено";"Статус"');
 assert.doesNotMatch(csv,/"Действие"/);
 assert.match(lines[1],/";"'=SUM\(A1:A2\); описание";/);
});

test('island renders counters, escapes text and opens a card through the open selector',async()=>{
 for(const theme of ['light','dark']){
  const {dom,w,d,calls,errors}=await island({role:'editor',theme,data:{remarks:[row,second],counters,statuses:[]}});
  assert.deepEqual([...d.querySelectorAll('[data-remark-counter]')].map(node=>[node.dataset.remarkCounter,node.querySelector('strong').textContent,node.querySelector('span').textContent]),[
   ['total','4','Всего замечаний'],['open','2','Открыто'],['overdue','1','Просрочено'],['closed','2','Закрыто']]);
  const grid=d.querySelector('.astryx-data-grid');
  assert.equal(d.querySelectorAll('.astryx-data-grid tbody tr').length,2);
  assert.match(grid.textContent,/ЗМ-2026-001/);assert.match(grid.textContent,/10.01.2026/);assert.match(grid.textContent,/10.02.2026/);
  assert.match(grid.textContent,/<script>alert\(1\)<\/script>/);
  assert.equal(grid.querySelectorAll('script').length,0,'React must escape the description');
  const opening=[...d.querySelectorAll('[data-open-remark]')];
  assert.deepEqual(opening.map(button=>button.dataset.openRemark),['7','7','8','8']);
  assert.equal(opening[1].getAttribute('aria-label'),'Открыть замечание ЗМ-2026-001');
  opening[0].click();await tick();
  assert.deepEqual(calls,[['open',7]],'both the number and the action open the same card once');
  assert.equal(d.querySelectorAll('.astryx-data-grid .astryx-badge').length,1,'Badge marks only the overdue exception');
  assert.equal(d.querySelector('.filter-note'),null);
  // Единственный «Экспорт CSV» остаётся в общем меню таблицы; кнопка в панели
  // убрана как дублирующая.
  const tableMenu=d.querySelector('[aria-label="Действия с таблицей"]');
  assert.ok(tableMenu,'CSV export stays available for every role');
  tableMenu.click();
  await until(()=>[...d.querySelectorAll('[role="menuitem"]')].some(item=>item.textContent.trim()==='Экспорт CSV'));
  assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
  dom.window.close();
 }
});

test('island hides creation for viewers, shows the overdue note and the empty state',async()=>{
 const viewer=await island({role:'viewer',data:{remarks:[row],counters,statuses:[]},filterOverdue:true});
 const labels=[...viewer.d.querySelectorAll('button')].map(button=>button.textContent.trim());
 assert.ok(!labels.includes('Добавить замечание'));
 assert.ok(!labels.includes('Экспорт CSV'),'the duplicate toolbar export button is gone');
 assert.ok(viewer.d.querySelector('[aria-label="Действия с таблицей"]'),'viewers keep the table actions menu that offers CSV export');
 const note=viewer.d.querySelector('.filter-note');
 assert.ok(note);assert.equal(note.getAttribute('role'),'status');assert.match(note.textContent,/Показаны только просроченные замечания/);
 [...note.querySelectorAll('button')].find(button=>button.textContent.trim()==='Сбросить').click();await tick();
 assert.deepEqual(viewer.calls,[['reset']]);
 assert.equal(viewer.errors.length,0);
 viewer.dom.window.close();
 const editor=await island({role:'editor',data:{remarks:[],counters:{total:0,open:0,overdue:0,closed:0},statuses:[]}});
 assert.ok([...editor.d.querySelectorAll('button')].some(button=>button.textContent.trim()==='Добавить замечание'));
 assert.match(editor.d.querySelector('.astryx-data-grid').textContent,/Записей пока нет/);
 assert.match(editor.d.querySelector('.astryx-data-grid').textContent,/Добавьте первую запись/);
 assert.equal(editor.d.querySelectorAll('.astryx-data-grid .astryx-badge').length,0);
 assert.equal(editor.errors.length,0);
 editor.dom.window.close();
});

test('island keeps shared search, filter columns, column settings and pagination',async()=>{
 const rows=Array.from({length:63},(_,index)=>({...row,id:index+1,number:'ЗМ-2026-'+String(index+1).padStart(3,'0'),status:index%2?'Закрыто':'Новое',overdue:index%2===0}));
 const {dom,w,d,errors}=await island({role:'editor',data:{remarks:rows,counters:{total:63,open:32,overdue:32,closed:31},statuses:[]}});
 const view=d.querySelector('.astryx-data-grid');
 assert.ok(d.querySelector('[data-table-hooks="columnResize columnSettings filtering"]'));
 assert.equal(view.querySelectorAll('tbody tr').length,50);
 assert.match(d.querySelector('.astryx-page-line').textContent,/1–50 из 63/);
 d.querySelector('[aria-label="Перейти на страницу 2"]').click();await tick();
 assert.equal(view.querySelectorAll('tbody tr').length,13);
 const search=d.querySelector('[data-table-control="search"]');
 const setValue=Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype,'value').set;
 setValue.call(search,'ЗМ-2026-002');
 search.dispatchEvent(new w.Event('input',{bubbles:true}));
 await tick();
 assert.equal(view.querySelectorAll('tbody tr').length,1);
 assert.match(view.textContent,/ЗМ-2026-002/);
 assert.match(d.querySelector('.astryx-page-line').textContent,/1–1 из 1/);
 setValue.call(search,'');search.dispatchEvent(new w.Event('input',{bubbles:true}));
 await tick();
 const columns=d.querySelector('[data-table-control="columns"]');
 columns.click();await until(()=>d.querySelector('.astryx-column-picker'));
 [...d.querySelectorAll('.astryx-column-picker input')].at(-1).click();await tick(60);
 const visibleHeaders=[...d.querySelectorAll('.astryx-data-grid thead th')].map(th=>th.textContent.trim());
 assert.equal(visibleHeaders.length,10,'nine business columns plus the flexible gutter');
 assert.ok(!visibleHeaders.includes('Действие'));
 assert.ok(visibleHeaders.includes('Статус'));
 const combo=d.querySelector('.astryx-column-filters [role="combobox"]');
 assert.ok(combo,'the shared filter panel stays above the table');
 combo.click();
 const panel=()=>d.getElementById(combo.getAttribute('aria-controls'));
 await until(()=>panel()?.textContent.includes('Номер'));
 assert.equal(combo.getAttribute('aria-expanded'),'true');
 const options=panel();
 assert.equal(options.textContent,['Номер','Дата','Объект / раздел','Связанные записи','Описание','Ответственный','Срок устранения','Просрочено','Статус'].join(''));
 assert.doesNotMatch(options.textContent,/Действие/);
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});
