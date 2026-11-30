'use strict';
// Реестр замечаний и карточка. Чтение и запись идут только через сервисный API;
// права проверяет сервер, интерфейс лишь не показывает недоступные действия.
let remarksData=null,remarksBusy=false,remarkDetailCache=null,remarksFilter={overdue:false};

function remarkToday(){
 const now=new Date(),pad=value=>String(value).padStart(2,'0');
 return `${now.getFullYear()}-${pad(now.getMonth()+1)}-${pad(now.getDate())}`;
}
function remarkStatusPill(item){
 return `<span class="pill remark-status ${item.closing?'is-closing':'is-open'}">${esc(item.status)}</span>`;
}
function remarkTargetOptions(){
 const options=[['','Без привязки']];
 for(const act of pdata?.acts||[])options.push(['act:'+act.id,`Документ ${act.act_num||act.id}. ${actName(act)}`]);
 for(const release of pdata?.releases||[]){
  const name=String(release.path||'').split(/[\\/]/).pop();
  options.push(['release:'+release.id,`Выпуск ${name||('№ '+release.id)}`]);
 }
 for(const file of pdata?.attachments||[])options.push(['attachment:'+file.id,`Вложение ${file.title||file.original_name}`]);
 return options.map(([value,label])=>option(value,label,'')).join('');
}
function remarkRowCells(item){
 return [
  `<button type="button" class="cell-open" data-open-remark="${item.id}">${esc(item.number)}</button>`,
  esc(item.remark_date?displayTableDate(item.remark_date):'—'),
  esc([item.object_name,item.project_label].filter(Boolean).join(' · ')||'—'),
  esc(item.target_label||'—'),
  esc(item.description),
  esc(item.responsible_name||'—'),
  esc(item.due_date?displayTableDate(item.due_date):'—'),
  item.overdue?'<span class="remark-overdue">Да</span>':'Нет',
  `<span class="status-text">${esc(item.status)}</span>`,
  `<button type="button" class="secondary" data-open-remark="${item.id}" aria-label="Открыть замечание ${esc(item.number)}">Открыть</button>`,
 ];
}
function remarksTableHtml(data){
 const headers=['Номер','Дата','Объект / раздел','Документ','Описание','Ответственный','Срок устранения','Просрочено','Статус','Действие'];
 return journalTable(headers,data.remarks.map(remarkRowCells));
}
function remarksPage(){
 const canWrite=currentUser&&currentUser.role!=='viewer';
 let html=title('Замечания','Единый реестр замечаний по объектам и документам.');
 if(remarksFilter.overdue)html+='<p class="filter-note" role="status">Показаны только просроченные замечания. <button type="button" class="ghost" data-remarks-filter-reset>Сбросить</button></p>';
 html+='<div class="toolbar">'
  +(canWrite?`<button type="button" data-remark-new>${icon('plus')}Добавить замечание</button>`:'')
  +'<button type="button" class="secondary" data-remark-export>Экспорт CSV</button></div>';
 if(!remarksData){
  return html+'<section data-astryx-section><div data-astryx-loading role="status"><span class="sr">Загрузка реестра замечаний…</span></div></section>';
 }
 const counters=remarksData.counters||{total:0,open:0,overdue:0,closed:0};
 html+=`<div class="summary-grid remark-counters"><div><strong>${counters.total}</strong><span>Всего замечаний</span></div>`
  +`<div><strong>${counters.open}</strong><span>Открыто</span></div>`
  +`<div><strong>${counters.overdue}</strong><span>Просрочено</span></div>`
  +`<div><strong>${counters.closed}</strong><span>Закрыто</span></div></div>`;
 html+=`<section data-astryx-section><div class="card-title">${icon('clipboard')}<h3>Реестр замечаний</h3></div>`
  +remarksTableHtml(remarksData)
  +'<p class="hint">Счётчики относятся ко всем замечаниям выборки; поиск и «Фильтр» сужают только список. Просрочка считается по сроку устранения и закрывающему статусу.</p></section>';
 return html;
}
async function loadRemarks(){
 const params=new URLSearchParams({limit:'500'});
 if(remarksFilter.overdue)params.set('overdue','1');
 remarksData=await api('/api/remarks?'+params.toString());
}
async function refreshRemarks(){
 remarksData=null;
 try{await loadRemarks();}
 catch(error){remarksData={remarks:[],counters:{total:0,open:0,overdue:0,closed:0},statuses:[]};throw error;}
 render();
}
function mountRemarks(){
 if(workspaceView!=='remarks'||remarksData!==null||remarksBusy)return;
 remarksBusy=true;
 const view=workspaceView;
 loadRemarks().catch(error=>{notice(error.message);remarksData={remarks:[],counters:{total:0,open:0,overdue:0,closed:0},statuses:[]};})
  .finally(()=>{remarksBusy=false;if(workspaceView===view)render();});
}
function exportRemarks(){
 const extra=remarksFilter.overdue?'&overdue=1':'';
 return action(()=>downloadManual('/api/v1/remark-csv?limit=500'+extra,'Замечания.csv'));
}
function remarkField(label,content,wide=false){return `<div class="field ${wide?'wide':''}"><span>${esc(label)}</span><p>${content||'—'}</p></div>`;}
function remarkCardHtml(item){
 const canEdit=item.capabilities?.edit,canWrite=item.capabilities?.write;
 const head=`<div class="remark-card-head"><h3>${esc(item.number)}</h3>${remarkStatusPill(item)}`
  +(item.overdue?'<span class="pill remark-status is-open">Просрочено</span>':'')+'</div>'
  +`<p class="small">${esc(item.object_name||'')}${item.project_label?' · '+esc(item.project_label):''}${item.target_label?' · '+esc(item.target_label):''}</p>`;
 const details=`<div class="grid">${remarkField('Дата замечания',esc(item.remark_date?displayTableDate(item.remark_date):'—'))}`
  +`${remarkField('Срок устранения',esc(item.due_date?displayTableDate(item.due_date):'—'))}`
  +`${remarkField('Ответственный',esc(item.responsible_name||'—'))}`
  +`${remarkField('Автор',esc(item.author_name||'—'))}`
  +`${remarkField('Дата закрытия',esc(item.closed_at?displayTableDate(item.closed_at):'—'))}`
  +`${remarkField('Описание',esc(item.description),true)}`+'</div>';
 const editor=canEdit?`<form id="remark-edit-form" data-id="${item.id}" data-revision="${item.revision}"><h3>Изменить сведения</h3><div class="grid">`
  +`<label class="field wide"><span>Описание *</span><textarea name="description" maxlength="5000" required>${esc(item.description)}</textarea></label>`
  +`<label class="field"><span>Дата замечания</span><input type="date" name="remark_date" value="${esc(item.remark_date||'')}"></label>`
  +`<label class="field"><span>Срок устранения</span><input type="date" name="due_date" value="${esc(item.due_date||'')}"></label>`
  +`<label class="field wide"><span>Ответственный</span><input name="responsible_name" maxlength="150" value="${esc(item.responsible_name||'')}"></label></div>`
  +'<div class="inline-form-actions"><button type="submit">Сохранить изменения</button></div></form>':'';
 const statuses=(item.statuses||[]).map(status=>option(status.name,status.name,item.status)).join('');
 const statusForm=canWrite?`<form id="remark-status-form" data-id="${item.id}" data-revision="${item.revision}"><h3>Сменить статус</h3><div class="grid">`
  +`<label class="field"><span>Новый статус</span><select name="status">${statuses}</select></label>`
  +`<label class="field wide"><span>Комментарий к смене статуса</span><input name="comment" maxlength="2000"></label></div>`
  +'<div class="inline-form-actions"><button type="submit">Сменить статус</button></div></form>':'';
 const commentForm=canWrite?`<form id="remark-comment-form" data-id="${item.id}"><label class="field wide"><span>Новый комментарий</span><textarea name="text" maxlength="2000" required></textarea></label>`
  +'<div class="inline-form-actions"><button type="submit">Добавить комментарий</button></div></form>':'';
 const comments=(item.comments||[]).length?`<ul class="remark-feed">${item.comments.map(comment=>`<li>${esc(comment.text)}<small>${esc(comment.author_name)} · ${esc(formatDateTime(comment.created_at))}</small></li>`).join('')}</ul>`:'<p class="small">Комментариев пока нет.</p>';
 const files=(item.attachments||[]).length?`<ul class="remark-files">${item.attachments.map(file=>`<li><button type="button" class="record-name" data-remark-file="${file.id}" data-file-name="${esc(file.original_name)}">${esc(file.original_name)}</button><small>${esc(file.title||'')}</small></li>`).join('')}</ul>`:'<p class="small">Вложений пока нет.</p>';
 const upload=canWrite?uploadZone('remark-upload-'+item.id,'Приложить файл',{maxMB:32}):'';
 const history=(item.history||[]).length?`<ol class="remark-feed">${item.history.map(record=>`<li>${esc(record.action)}${record.status_from||record.status_to?` · ${esc(record.status_from||'—')} → ${esc(record.status_to||'—')}`:''}${record.comment?`<br>${esc(record.comment)}`:''}<small>${esc(record.author_name)} · ${esc(formatDateTime(record.created_at))}</small></li>`).join('')}</ol>`:'<p class="small">История пуста.</p>';
 const remove=item.capabilities?.delete?`<div class="toolbar"><button type="button" class="secondary danger" data-remark-delete="${item.id}">Удалить замечание</button></div>`:'';
 const taskLink=canWrite&&typeof openTaskForm==='function'
  ?`<div class="toolbar"><button type="button" class="secondary" data-task-from-remark="${item.id}">Создать задачу по замечанию</button></div>`:'';
 return head+details+editor+statusForm
  +`<h3>Комментарии</h3>${comments}${commentForm}`
  +`<h3>Вложения</h3>${files}${upload}`
  +`<h3>История</h3>${history}${taskLink}${remove}`;
}
async function openRemark(id){
 if(!$('#editor-dialog').open){formDirty=false;openEditor('manual');}
 editorWindow.setTitle('Замечание');
 $('#editor-content').innerHTML='<p class="small" role="status">Загрузка карточки…</p>';
 const data=await api('/api/remark?id='+id);
 remarkDetailCache=data;
 $('#editor-content').innerHTML=remarkCardHtml(data);
 decorateSelects();
 $('#editor-dialog .dialog-title')?.focus({preventScroll:true});
}
function openRemarkForm(){
 if(!state.object?.id){notice('Сначала выберите объект.');return;}
 if(dirty||formDirty){notice('Сначала сохраните изменения.');return;}
 if(!$('#editor-dialog').open){formDirty=false;openEditor('manual');}
 editorWindow.setTitle('Новое замечание');
 const projectOptions=(state.projects||[]).filter(project=>project.id).map(project=>option(project.id,`${project.code} «${project.name}»`,projectId)).join('');
 $('#editor-content').innerHTML=`<form id="remark-create-form"><div class="grid">`
  +`<label class="field wide"><span>Объект</span><input readonly value="${esc(state.object.display_name||state.object.name||'')}"></label>`
  +`<label class="field"><span>Раздел</span><select name="project_id"><option value="">Без раздела</option>${projectOptions}</select></label>`
  +`<label class="field"><span>Цель замечания</span><select name="target">${remarkTargetOptions()}</select></label>`
  +`<label class="field"><span>Дата замечания *</span><input type="date" name="remark_date" value="${remarkToday()}" required></label>`
  +`<label class="field"><span>Срок устранения</span><input type="date" name="due_date"></label>`
  +`<label class="field wide"><span>Ответственный</span><input name="responsible_name" maxlength="150"></label>`
  +`<label class="field wide"><span>Описание *</span><textarea name="description" maxlength="5000" required></textarea></label></div>`
  +'<p class="hint">Замечание относится к объекту; акт, выпуск, вложение или передача — необязательная цель, не более одной.</p>'
  +'<div class="ux-form-actions"><button type="submit">Создать замечание</button><button type="button" class="secondary" data-action="cancel-entry">Отменить</button></div></form>';
 decorateSelects();
 $('#editor-content textarea[name="description"]')?.focus();
}
function remarkTargetPayload(value){
 const result={act_id:null,target_release_id:null,attachment_id:null};
 if(!value)return result;
 const [kind,id]=value.split(':');
 const field={act:'act_id',release:'target_release_id',attachment:'attachment_id'}[kind];
 if(field)result[field]=Number(id);
 return result;
}
async function createRemark(form){
 const values=new FormData(form),target=remarkTargetPayload(values.get('target'));
 const data={object_id:state.object.id,description:values.get('description'),
  remark_date:values.get('remark_date')||null,due_date:values.get('due_date')||null,
  responsible_name:values.get('responsible_name')||null,
  project_id:values.get('project_id')?Number(values.get('project_id')):null,...target};
 const result=await api('/api/action',{project_id:projectId||0,action:'remark-create',data});
 closeEditor(true);
 await refreshRemarks();
 remarkChanged();
 toast('Замечание '+result.number+' создано');
 await openRemark(result.id);
}
async function saveRemark(form){
 const values=new FormData(form);
 const changes={description:values.get('description'),remark_date:values.get('remark_date')||null,due_date:values.get('due_date')||null,responsible_name:values.get('responsible_name')||null};
 try{
  const result=await api('/api/action',{project_id:projectId||0,action:'remark-update',
   data:{id:Number(form.dataset.id),changes,expected:Number(form.dataset.revision)}});
  await reopenRemark(result.id);
  toast('Изменения сохранены');
 }catch(error){
  if(error.status===409){notice(error.message+' Карточка перечитана, проверьте данные.');await reopenRemark(Number(form.dataset.id));return;}
  throw error;
 }
}
async function changeRemarkStatus(form){
 const values=new FormData(form);
 try{
  const result=await api('/api/action',{project_id:projectId||0,action:'remark-status',
   data:{id:Number(form.dataset.id),status:values.get('status'),comment:values.get('comment')||null,expected:Number(form.dataset.revision)}});
  await reopenRemark(result.id);
  toast('Статус изменён: '+result.status);
 }catch(error){
  if(error.status===409){notice(error.message+' Карточка перечитана.');await reopenRemark(Number(form.dataset.id));return;}
  throw error;
 }
}
async function addRemarkComment(form){
 const values=new FormData(form);
 await api('/api/action',{project_id:projectId||0,action:'remark-comment',data:{id:Number(form.dataset.id),text:values.get('text')}});
 await reopenRemark(Number(form.dataset.id));
 toast('Комментарий добавлен');}
function remarkChanged(){document.dispatchEvent(new Event('itd:notifications-changed'));}
async function reopenRemark(id){
 await openRemark(id);
 remarksData=null;
 try{await loadRemarks();}catch(_){/* карточка уже открыта; список обновится при переходе */}
 remarkChanged();
 if(workspaceView==='remarks')render();
}
async function uploadRemarkFile(remarkId,file){
 if(!file)return;
 if(file.size>32*1024*1024)throw Error('Файл больше 32 МБ');
 const content=await readUploadContent(file);
 await api('/api/action',{project_id:projectId||0,action:'remark-file',data:{id:remarkId,name:file.name,content}});
 await reopenRemark(remarkId);
 toast('Файл приложен');
}
async function deleteRemark(id){
 if(!await confirmWorkspace('Удалить замечание? Архивные файлы сохранятся, история удаления останется в аудите.','Удалить замечание'))return;
 await api('/api/action',{project_id:projectId||0,action:'remark-delete',data:{id}});
 closeEditor(true);
 remarkDetailCache=null;
 await refreshRemarks();
 remarkChanged();
 toast('Замечание удалено');
}
function submitRemarkForm(form){
 if(form.id==='remark-create-form')return action(()=>createRemark(form));
 if(form.id==='remark-edit-form')return action(()=>saveRemark(form));
 if(form.id==='remark-status-form')return action(()=>changeRemarkStatus(form));
 if(form.id==='remark-comment-form')return action(()=>addRemarkComment(form));
}
document.addEventListener('click',event=>{
 const open=event.target.closest('[data-open-remark]');
 if(open){event.preventDefault();action(()=>openRemark(Number(open.dataset.openRemark)));return;}
 const create=event.target.closest('[data-remark-new]');
 if(create){event.preventDefault();openRemarkForm();return;}
 const remove=event.target.closest('[data-remark-delete]');
 if(remove){event.preventDefault();action(()=>deleteRemark(Number(remove.dataset.remarkDelete)));return;}
 const reset=event.target.closest('[data-remarks-filter-reset]');
 if(reset){event.preventDefault();remarksFilter={overdue:false};remarksData=null;action(async()=>{await loadRemarks();render();});return;}
 const exportButton=event.target.closest('[data-remark-export]');
 if(exportButton){event.preventDefault();exportRemarks();return;}
 const fileButton=event.target.closest('[data-remark-file]');
 if(fileButton){event.preventDefault();action(()=>downloadManual('/api/v1/remark-file?attachment_id='+fileButton.dataset.remarkFile,fileButton.dataset.fileName||'Вложение'));return;}
});
document.addEventListener('change',event=>{
 const input=event.target.closest('input[type="file"][id^="remark-upload-"]');
 if(!input||!input.files?.length)return;
 const remarkId=Number(input.id.slice('remark-upload-'.length)),file=input.files[0];
 input.value='';
 action(()=>uploadRemarkFile(remarkId,file));
});
