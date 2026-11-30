'use strict';
// Задачи: реестр и карточка. Права, переходы и версия проверяются сервером.
let tasksData=null,tasksBusy=false,tasksScope='all',tasksOverdue=false,taskDetailCache=null;
let taskAssigneesCache=null,taskTargetsCache=null,taskTargetsObject=null;

function taskToday(){
 const now=new Date(),pad=value=>String(value).padStart(2,'0');
 return `${now.getFullYear()}-${pad(now.getMonth()+1)}-${pad(now.getDate())}`;
}
function taskStatusText(item){
 return `<span class="status-text" data-task-status>${esc(item.status)}</span>`;
}
function taskPriorityText(item){
 return `<span class="status-text" data-task-priority>${esc(item.priority)}</span>`;
}
function taskBadge(label){
 return `<span class="pill remark-status is-open">${esc(label)}</span>`;
}
function taskSection(title,content,label=''){
 return `<section data-astryx-section data-variant="transparent" data-padding="2"${label?` aria-label="${esc(label)}"`:''}>`
  +(title?`<h3>${esc(title)}</h3>`:'')+content+'</section>';
}
function taskToolbar(label,content){
 return `<div data-astryx-toolbar data-label="${esc(label)}">${content}</div>`;
}
function taskTargets(objectId){
 if(taskTargetsCache&&taskTargetsObject===objectId)return Promise.resolve(taskTargetsCache);
 return api('/api/task-targets?object_id='+objectId).then(value=>{taskTargetsCache=value;taskTargetsObject=objectId;return value;});
}
function taskAssignees(){
 if(taskAssigneesCache)return Promise.resolve(taskAssigneesCache);
 return api('/api/assignees').then(value=>{taskAssigneesCache=value;return value;});
}
function taskTargetValue(item){
 if(item.act_id)return 'act:'+item.act_id;
 if(item.target_release_id)return 'release:'+item.target_release_id;
 if(item.attachment_id)return 'attachment:'+item.attachment_id;
 if(item.remark_id)return 'remark:'+item.remark_id;
 return '';
}
function taskTargetPayload(value){
 const result={act_id:null,target_release_id:null,attachment_id:null,remark_id:null};
 if(!value)return result;
 const [kind,id]=String(value).split(':'),field={act:'act_id',release:'target_release_id',attachment:'attachment_id',remark:'remark_id'}[kind];
 if(field&&Number(id)>0)result[field]=Number(id);
 return result;
}
function taskTargetOptions(targets,selected=''){
 const groups=[['Документы',targets?.acts||[]],['Выпуски',targets?.releases||[]],['Вложения',targets?.attachments||[]],['Замечания',targets?.remarks||[]]];
 const groupsHtml=groups.filter(([,items])=>items.length).map(([label,items])=>
  `<optgroup label="${esc(label)}">${items.map(item=>option(item.kind+':'+item.id,item.label,selected)).join('')}</optgroup>`).join('');
 const known=groups.some(([,items])=>items.some(item=>item.kind+':'+item.id===selected));
 const missing=selected&&!known?`<option value="${esc(selected)}" selected>Связанная запись недоступна</option>`:'';
 return `<option value="">Без привязки</option>${missing}${groupsHtml}`;
}
function taskAssigneeOptions(assignees,selected,fallback){
 const items=(assignees||[]).map(item=>option(item.id,item.name,selected)).join('');
 const known=(assignees||[]).some(item=>String(item.id)===String(selected));
 const missing=selected&&!known?option(selected,fallback||('Пользователь '+selected),selected):'';
 return `<option value="">Не назначен</option>${missing}${items}`;
}
function tasksPage(){
 let html=title('Задачи','Поручения по объектам: исполнитель, срок, приоритет и связь с документом или замечанием.');
 if(!tasksData){
  return html+'<section data-astryx-section><div data-astryx-loading role="status"><span class="sr">Загрузка задач…</span></div></section>';
 }
 return html+'<div id="tasks-app"></div>';
}
async function loadTasks(){
 const params=new URLSearchParams({limit:'100',scope:tasksScope});
 if(tasksOverdue)params.set('overdue','1');
 tasksData=await api('/api/tasks?'+params.toString());
}
async function refreshTasks(){
 tasksData=null;
 try{await loadTasks();}catch(error){tasksData={tasks:[],counters:{active:0,overdue:0,review:0,done:0}};throw error;}
 render();
}
// Реестр задач перенесён в React-остров (#tasks-app, window.ITDDesign.renderTasks).
// Нативный слой оставляет загрузку, карточку, переходы, права и серверные действия.
function mountTasksIsland(){
 const host=$('#tasks-app');
 if(!host||!tasksData)return false;
 if(typeof window.ITDDesign?.renderTasks!=='function'){host.textContent='Не удалось загрузить реестр задач. Обновите страницу.';return false;}
 const pid=projectId,workspace=currentUser?.workspace_id||'';
 window.ITDDesign.renderTasks(host,{data:tasksData,role:currentUser?.role||'viewer',workspaceId:workspace,projectId:pid,scope:tasksScope,filterOverdue:!!tasksOverdue,
  onOpen:id=>action(()=>openTask(Number(id))),
  onNew:()=>action(()=>openTaskForm()),
  onExport:()=>exportTasks(),
  onScope:value=>action(()=>switchTaskScope(value)),
  onOverdue:()=>action(()=>switchTaskOverdue()),
  onResetFilter:resetTasksFilter});
 return true;
}
function resetTasksFilter(){
 if(!tasksOverdue)return;
 tasksOverdue=false;tasksData=null;
 action(async()=>{await loadTasks();render();});
}
function mountTasks(){
 if(workspaceView!=='tasks')return;
 if(tasksData){mountTasksIsland();return;}
 if(tasksBusy)return;
 tasksBusy=true;
 const view=workspaceView;
 loadTasks().catch(error=>{notice(error.message);tasksData={tasks:[],counters:{active:0,overdue:0,review:0,done:0}};})
  .finally(()=>{tasksBusy=false;if(workspaceView===view)render();});
}
async function switchTaskOverdue(){
 tasksOverdue=!tasksOverdue;tasksData=null;
 try{await loadTasks();}catch(error){notice(error.message);}
 render();
}
async function switchTaskScope(scope){
 if(tasksScope===scope)return;
 tasksScope=scope;tasksData=null;
 try{await loadTasks();}catch(error){notice(error.message);}
 render();
}
function exportTasks(){const extra=tasksOverdue?'&overdue=1':'';return action(()=>downloadManual('/api/v1/task-csv?scope='+tasksScope+extra,'Задачи.csv'));}
function taskField(label,content,wide=false){return `<div class="field ${wide?'wide':''}"><span>${esc(label)}</span><p>${content||'—'}</p></div>`;}
function taskCardHtml(item,assignees,targets){
 const rights=item.capabilities||{},actions=rights.actions||[];
 const place=[item.object_name,item.project_label,item.target_label].filter(Boolean).map(esc).join(' · ');
 const head=taskSection('',`<header class="remark-card-head"><h3>${esc(item.title)}</h3>${taskStatusText(item)}${taskPriorityText(item)}`
  +(item.overdue?taskBadge('Просрочено'):'')+'</header>'
  +`<p class="small">${place||'Объект не указан'}</p>`,'Задача');
 const details=taskSection('Сведения',`<div class="grid">`
  +`${taskField('Исполнитель',esc(item.assignee_name||'Не назначен'))}`
  +`${taskField('Автор',esc(item.creator_name||'—'))}`
  +`${taskField('Срок',esc(item.due_date?displayTableDate(item.due_date):'—'))}`
  +`${taskField('Приоритет',esc(item.priority))}`
  +`${taskField('Состояние',esc(item.status))}`
  +`${taskField('Описание',esc(item.description||'—'),true)}`+'</div>');
 const transition=actions.length?taskSection('Переходы',`<label class="field wide"><span>Пояснение к переходу (обязательно для возврата)</span>`
  +'<input id="task-transition-reason" maxlength="2000"></label>'
  +taskToolbar('Действия перехода',actions.map(action=>`<button type="button" class="${action.key==='cancel'?'secondary danger':'secondary'}" data-task-transition="${action.key}" data-task-id="${item.id}">${esc(action.label)}</button>`).join(''))):'';
 const editor=rights.edit?taskSection('Изменить задачу',`<form id="task-edit-form" data-id="${item.id}" data-version="${item.version}"><div class="grid">`
  +`<label class="field wide"><span>Название *</span><input name="title" maxlength="240" value="${esc(item.title)}" required></label>`
  +`<label class="field wide"><span>Описание</span><textarea name="description" maxlength="10000">${esc(item.description||'')}</textarea></label>`
  +`<label class="field"><span>Исполнитель</span><select name="assignee_user_id">${taskAssigneeOptions(assignees,item.assignee_user_id,item.assignee_name)}</select></label>`
  +`<label class="field"><span>Срок</span><input type="date" name="due_date" value="${esc(item.due_date||'')}"></label>`
  +`<label class="field"><span>Приоритет</span><select name="priority">${['Низкий','Обычный','Высокий','Срочный'].map(value=>option(value,value,item.priority)).join('')}</select></label>`
  +`<label class="field wide"><span>Связанная запись</span><select name="target">${taskTargetOptions(targets,taskTargetValue(item))}</select></label></div>`
  +taskToolbar('Действия формы изменения','<button type="submit">Сохранить изменения</button>')+'</form>'):'';
 const comments=(item.comments||[]).length?`<ul class="remark-feed">${item.comments.map(comment=>`<li>${esc(comment.text)}<small>${esc(comment.author_name)} · ${esc(formatDateTime(comment.created_at))}</small></li>`).join('')}</ul>`:'<p class="small">Комментариев пока нет.</p>';
 const commentForm=rights.comment?`<form id="task-comment-form" data-id="${item.id}"><label class="field wide"><span>Новый комментарий</span><textarea name="text" maxlength="5000" required></textarea></label>`
  +taskToolbar('Действия добавления комментария','<button type="submit">Добавить комментарий</button>')+'</form>':'';
 const commentsSection=taskSection('Комментарии',comments+commentForm);
 const historySection=taskSection('История',(item.history||[]).length?`<ol class="remark-feed">${item.history.map(record=>`<li>${esc(record.event)}`
  +(record.before_value||record.after_value?` · ${esc(record.before_value||'—')} → ${esc(record.after_value||'—')}`:'')
  +(record.reason?`<br>${esc(record.reason)}`:'')
  +`<small>${esc(record.actor_name)} · ${esc(formatDateTime(record.created_at))}</small></li>`).join('')}</ol>`:'<p class="small">История пуста.</p>');
 return head+details+transition+editor+commentsSection+historySection;
}
async function openTask(id){
 if(!$('#editor-dialog').open){formDirty=false;openEditor('manual');}
 editorWindow.setTitle('Задача');
 $('#editor-content').innerHTML='<p class="small" role="status">Загрузка карточки…</p>';
 const item=await api('/api/task?id='+id);
 const canWrite=item.capabilities?.write;
 const [assignees,targets]=canWrite?await Promise.all([taskAssignees(),taskTargets(item.object_id)]):[[],null];
 taskDetailCache=item;
 $('#editor-content').innerHTML=taskCardHtml(item,assignees,targets);
 decorateSelects();
 $('#editor-dialog .dialog-title')?.focus({preventScroll:true});
}
async function reopenTask(id){
 await openTask(id);
 tasksData=null;
 try{await loadTasks();}catch(_){}
 document.dispatchEvent(new Event('itd:notifications-changed'));
 if(workspaceView==='tasks')render();
}
async function openTaskForm(prefill={}){
 if(!state.object?.id){notice('Сначала выберите объект.');return;}
 if(dirty||formDirty){notice('Сначала сохраните изменения.');return;}
 const targets=await taskTargets(state.object.id);
 const assignees=await taskAssignees();
 if(!$('#editor-dialog').open){formDirty=false;openEditor('manual');}
 editorWindow.setTitle('Новая задача');
 const projects=(state.projects||[]).filter(project=>project.id).map(project=>option(project.id,`${project.code} «${project.name}»`,projectId)).join('');
 const selectedTarget=prefill.remarkId?'remark:'+prefill.remarkId:prefill.target||'';
 $('#editor-content').innerHTML=`<form id="task-create-form"><div class="grid">`
  +`<label class="field wide"><span>Объект</span><input readonly value="${esc(state.object.display_name||state.object.name||'')}"></label>`
  +`<label class="field"><span>Раздел</span><select name="project_id"><option value="">Без раздела</option>${projects}</select></label>`
  +`<label class="field"><span>Исполнитель</span><select name="assignee_user_id">${taskAssigneeOptions(assignees,'')}</select></label>`
  +`<label class="field wide"><span>Название *</span><input name="title" maxlength="240" value="${esc(prefill.title||'')}" required></label>`
  +`<label class="field wide"><span>Описание</span><textarea name="description" maxlength="10000">${esc(prefill.description||'')}</textarea></label>`
  +`<label class="field"><span>Срок</span><input type="date" name="due_date" value="${esc(prefill.dueDate||'')}"></label>`
  +`<label class="field"><span>Приоритет</span><select name="priority">${['Низкий','Обычный','Высокий','Срочный'].map(value=>option(value,value,'Обычный')).join('')}</select></label>`
  +`<label class="field wide"><span>Связанная запись</span><select name="target">${taskTargetOptions(targets,selectedTarget)}</select></label></div>`
  +'<p class="hint">Задача относится к объекту; документ, выпуск, вложение или замечание — необязательная связь, не более одной.</p>'
  +'<div class="ux-form-actions"><button type="submit">Создать задачу</button><button type="button" class="secondary" data-action="cancel-entry">Отменить</button></div></form>';
 decorateSelects();
 $('#editor-content [name="title"]')?.focus();
}
async function createTask(form){
 const values=new FormData(form),target=taskTargetPayload(values.get('target'));
 const data={object_id:state.object.id,title:values.get('title'),
  description:values.get('description')||'',due_date:values.get('due_date')||null,
  priority:values.get('priority')||'Обычный',
  assignee_user_id:values.get('assignee_user_id')?Number(values.get('assignee_user_id')):null,
  project_id:values.get('project_id')?Number(values.get('project_id')):null,...target};
 const result=await api('/api/action',{project_id:projectId||0,action:'task-create',data});
 closeEditor(true);
 await refreshTasks();
 document.dispatchEvent(new Event('itd:notifications-changed'));
 toast('Задача создана');
 await openTask(result.id);
}
async function saveTask(form){
 const values=new FormData(form),target=taskTargetPayload(values.get('target'));
 const changes={title:values.get('title'),description:values.get('description')||'',
  due_date:values.get('due_date')||null,priority:values.get('priority'),
  assignee_user_id:values.get('assignee_user_id')?Number(values.get('assignee_user_id')):null,...target};
 try{
  const result=await api('/api/action',{project_id:projectId||0,action:'task-update',
   data:{id:Number(form.dataset.id),changes,expected:Number(form.dataset.version)}});
  await reopenTask(result.id);
  toast('Изменения сохранены');
 }catch(error){
  if(error.status===409){notice(error.message+' Карточка перечитана, проверьте данные.');await reopenTask(Number(form.dataset.id));return;}
  throw error;
 }
}
async function changeTaskStatus(id,action){
 const reason=$('#task-transition-reason')?.value||'';
 if(action==='return'&&!reason.trim()){notice('Укажите причину возврата на доработку.');$('#task-transition-reason')?.focus();return;}
 const item=taskDetailCache?.id===id?taskDetailCache:await api('/api/task?id='+id);
 try{
  const result=await api('/api/action',{project_id:projectId||0,action:'task-transition',
   data:{id,action,reason:reason||null,expected:item.version}});
  await reopenTask(result.id);
  toast('Состояние изменено: '+result.status);
 }catch(error){
  if(error.status===409){notice(error.message+' Карточка перечитана.');await reopenTask(id);return;}
  throw error;
 }
}
async function addTaskComment(form){
 const values=new FormData(form);
 await api('/api/action',{project_id:projectId||0,action:'task-comment',data:{id:Number(form.dataset.id),text:values.get('text')}});
 await reopenTask(Number(form.dataset.id));
 toast('Комментарий добавлен');
}
function submitTaskForm(form){
 if(form.id==='task-create-form')return action(()=>createTask(form));
 if(form.id==='task-edit-form')return action(()=>saveTask(form));
 if(form.id==='task-comment-form')return action(()=>addTaskComment(form));
}
document.addEventListener('click',event=>{
 // Кнопки реестра рисует React-остров; он же вызывает колбэки, поэтому делегирование
 // остаётся только для нативной карточки и перехода из замечания.
 const transition=event.target.closest('[data-task-transition]');
 if(transition){event.preventDefault();action(()=>changeTaskStatus(Number(transition.dataset.taskId),transition.dataset.taskTransition));return;}
 const fromRemark=event.target.closest('[data-task-from-remark]');
 if(fromRemark){event.preventDefault();action(()=>openTaskForm({remarkId:Number(fromRemark.dataset.taskFromRemark)}));return;}
});
