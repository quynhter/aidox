'use strict';
// Комплекты ИД: наборы требований, связи с документами и недостающие позиции.
let packageSetsData=null,packageSetsBusy=false,packageSetDetail=null;
let packageSetTargets=null,packageSetTargetsProject=null;

const packageKindLabels={act:'Акт',attachment:'Документ из архива',scheme:'Схема',xlsx:'Ведомость XLSX'};
const packageStateLabels={complete:'Готово',in_work:'В работе',missing:'Нет документа',inactive:'Документ неактивен',binding_mismatch:'Связь не соответствует',not_applicable:'Не применяется'};
const packageTargetFields={act:'act_id',attachment:'attachment_id',scheme:'scheme_id',xlsx:'release_id'};

function packageStatePill(item){
 const tone={complete:'is-done',in_work:'is-review',missing:'is-open',inactive:'is-cancelled',binding_mismatch:'is-cancelled',not_applicable:'is-cancelled'}[item.state_value]||'is-open';
 return `<span class="pill task-status ${tone}">${esc(packageStateLabels[item.state_value]||item.state_value)}</span>`;
}
function packageSetCard(item){
 const stats=item.stats||{};
 const canWrite=currentUser&&currentUser.role!=='viewer';
 return `<section class="card package-set-card"><div class="split"><h3>${esc(item.name)}</h3>`
  +(item.is_active?'<span class="pill package-active">Активный</span>':'')+'</div>'
  +`<p class="small">${item.responsible?esc(item.responsible):'Ответственный не указан'}</p>`
  +`<progress class="package-progress" max="100" value="${Number(stats.percent)||0}" aria-label="Готовность комплекта">${Number(stats.percent)||0}%</progress>`
  +`<p class="small">Готово ${stats.complete||0} · в работе ${stats.in_work||0} · нет ${stats.missing||0} · не применяется ${stats.not_applicable||0}`
  +(stats.optional_total?` · необязательных ${stats.optional_total}`:'')+'</p>'
  +'<div class="toolbar"><button type="button" data-package-set-open="'+item.id+'">Открыть</button>'
  +(!item.is_active&&canWrite?`<button type="button" class="secondary" data-package-set-activate="${item.id}">Сделать активным</button>`:'')
  +(currentUser?.role==='admin'?`<button type="button" class="secondary danger" data-package-set-delete="${item.id}">Удалить</button>`:'')
  +'</div></section>';
}
function packageSetsPanel(){
 const canWrite=currentUser&&currentUser.role!=='viewer';
 let html='<div class="toolbar">'
  +(canWrite?`<button type="button" data-package-set-new>${icon('plus')}Добавить комплект</button>`:'')
  +'<button type="button" class="secondary" data-package-csv>Недостающие в CSV</button></div>';
 if(!packageSetsData)return html+'<section data-astryx-section><div data-astryx-loading role="status"><span class="sr">Загрузка комплектов…</span></div></section>';
 const sets=packageSetsData.sets||[];
 html+=sets.length?`<div class="package-set-grid">${sets.map(packageSetCard).join('')}</div>`
  :`<section data-astryx-section><div class="card-title">${icon('list')}<h3>Начните с комплекта</h3></div>`
    +`<p>Комплект объединяет требования раздела к исполнительной документации. Активный комплект используется в «Проверке».</p>`
    +(canWrite?'<button type="button" data-package-set-new>Добавить комплект</button>':'')+'</section>';
 html+=`<p class="hint">Необязательные требования не уменьшают готовность, но видны в карточке и выгрузке. Проверка читает только активный комплект.</p>`;
 return html;
}
function packageSetsPage(){return title('Комплекты ИД','Наборы требований раздела, связи с документами и готовность к сдаче.')+packageSetsPanel();}
async function loadPackageSets(){
 packageSetsData=await api('/api/package-sets?project_id='+projectId);
}
async function refreshPackageSets(){
 packageSetsData=null;
 try{await loadPackageSets();}catch(error){packageSetsData={sets:[]};throw error;}
 render();
}
function mountPackageSets(){
 if(packagePanel!=='package-sets'||packageSetsData!==null||packageSetsBusy)return;
 packageSetsBusy=true;
 const selected=projectId;
 loadPackageSets().catch(error=>{notice(error.message);packageSetsData={sets:[]};})
  .finally(()=>{packageSetsBusy=false;if(projectId===selected&&packagePanel==='package-sets')render();});
}
async function packageTargets(pid){
 if(packageSetTargets&&packageSetTargetsProject===pid)return packageSetTargets;
 packageSetTargets=await api('/api/package-set-targets?project_id='+pid);
 packageSetTargetsProject=pid;
 return packageSetTargets;
}
function packageTargetOptions(kind,selected=''){
 const list=packageSetTargets?.[{act:'acts',attachment:'attachments',scheme:'schemes',xlsx:'releases'}[kind]]||[];
 return '<option value="">Без связи</option>'+list.map(item=>{
  const value=kind+':'+item.id;
  return option(value,item.label,selected===value?'selected':'');
 }).join('');
}
function packageLinkValue(link){return link.kind+':'+link.target_id;}
function packageRequirementTargetOptions(kind,selected){
 const list=packageSetTargets?.[{act:'acts',attachment:'attachments',scheme:'schemes',xlsx:'releases'}[kind]]||[];
 return '<option value="">Не выбрано</option>'+list.map(item=>{
  const value=kind+':'+item.id;
  return option(value,item.label,selected===value?'selected':'');
 }).join('');
}
function packageRequirementItem(item,canWrite){
 const links=(item.links||[]).map(link=>`<li><span>${esc(link.label)}</span> <span class="status-text">${esc(packageStateLabels[link.state]||link.state)}</span>`
  +(canWrite?`<button type="button" class="ghost" data-requirement-unlink="${item.id}:${link.id}">Снять</button>`:'')+'</li>').join('');
 return `<li class="package-requirement"><div class="split"><strong>${esc(item.title)}</strong><span class="status-text">${esc(packageStateLabels[item.state_value]||item.state_value)}</span></div>`
  +`<p class="small">${esc(packageKindLabels[item.kind]||item.kind)}${item.is_required?'':' · необязательно'} · ${esc(item.work_scope)} · ${esc(item.basis)}</p>`
  +(item.state_reason?`<p class="small">${esc(item.state_reason)}</p>`:'')
  +`<ul class="package-links">${links||'<li class="small">Связанных документов нет.</li>'}</ul>`
  +(canWrite?`<div class="toolbar"><select data-package-link-select="${item.id}" aria-label="Документ для связи">${packageRequirementTargetOptions(item.kind,'')}</select>`
    +`<button type="button" class="secondary" data-requirement-link="${item.id}">Связать</button>`
    +`<button type="button" class="ghost" data-requirement-edit="${item.id}">Изменить</button>`
    +`<button type="button" class="ghost danger" data-requirement-delete="${item.id}">Удалить</button></div>`:'')
  +'</li>';
}
function packageSetDetailHtml(data){
 const set=data.set||{},stats=data.stats||{},canWrite=currentUser&&currentUser.role!=='viewer';
 const requirements=data.requirements||[];
 return `<div class="remark-card-head"><h3>${esc(set.name)}</h3>`
  +(set.is_active?'<span class="pill package-active">Активный</span>':'')+'</div>'
  +`<p class="small">${set.responsible?esc(set.responsible):'Ответственный не указан'}${set.note?' · '+esc(set.note):''}</p>`
  +`<progress class="package-progress" max="100" value="${Number(stats.percent)||0}" aria-label="Готовность комплекта">${Number(stats.percent)||0}%</progress>`
  +`<p class="small">Готово ${stats.complete||0} · в работе ${stats.in_work||0} · нет ${stats.missing||0} · не применяется ${stats.not_applicable||0}</p>`
  +'<div class="toolbar"><button type="button" class="secondary" data-package-csv="'+set.id+'">Недостающие в CSV</button>'
  +(canWrite&&!set.is_active?`<button type="button" class="secondary" data-package-set-activate="${set.id}">Сделать активным</button>`:'')
  +(canWrite?`<button type="button" data-requirement-new="${set.id}">${icon('plus')}Добавить требование</button>`:'')
  +`<button type="button" class="secondary" data-package-set-back>К списку комплектов</button></div>`
  +(canWrite?`<details class="ux-disclosure"><summary>Реквизиты комплекта</summary><form id="package-set-form" data-id="${set.id}"><div class="grid">`
    +`<label class="field"><span>Название *</span><input name="name" maxlength="200" value="${esc(set.name)}" required></label>`
    +`<label class="field"><span>Ответственный</span><input name="responsible" maxlength="150" value="${esc(set.responsible||'')}"></label>`
    +`<label class="field wide"><span>Примечание</span><textarea name="note" maxlength="2000">${esc(set.note||'')}</textarea></label></div>`
    +`<label class="choice"><input type="checkbox" name="is_active" ${set.is_active?'checked':''}>Использовать в «Проверке»</label>`
    +'<div class="inline-form-actions"><button type="submit">Сохранить реквизиты</button></div></form></details>':'')
  +`<h3>Требования (${requirements.length})</h3>`
  +(requirements.length?`<ul class="package-requirements">${requirements.map(item=>packageRequirementItem(item,canWrite)).join('')}</ul>`
    :'<div data-astryx-empty data-compact="1" data-title="В комплекте пока нет требований" data-description="Добавьте первый документ."></div>')
  +'<p class="hint">Связь с документом проверяет вид и реквизиты. Окончательный акт или выпуск считается готовым, черновик — в работе.</p>';
}
async function openPackageSet(id){
 if(!$('#editor-dialog').open){formDirty=false;openEditor('manual');}
 editorWindow.setTitle('Комплект ИД');
 $('#editor-content').innerHTML='<p class="small" role="status">Загрузка комплекта…</p>';
 const [data]=await Promise.all([api('/api/package-set?id='+id),packageTargets(projectId)]);
 packageSetDetail=data;
 $('#editor-content').innerHTML=packageSetDetailHtml(data);
 $('#editor-dialog .dialog-title')?.focus({preventScroll:true});
}
async function reopenPackageSet(id){
 await openPackageSet(id);
 await refreshPackageSets();
 document.dispatchEvent(new Event('itd:notifications-changed'));
}
async function openPackageSetForm(){
 if(!$('#editor-dialog').open){formDirty=false;openEditor('manual');}
 editorWindow.setTitle('Новый комплект');
 $('#editor-content').innerHTML=`<form id="package-set-create-form"><div class="grid">`
  +`<label class="field"><span>Название *</span><input name="name" maxlength="200" value="Комплект ИД" required></label>`
  +`<label class="field"><span>Ответственный</span><input name="responsible" maxlength="150"></label>`
  +`<label class="field wide"><span>Примечание</span><textarea name="note" maxlength="2000"></textarea></label></div>`
  +`<label class="choice"><input type="checkbox" name="is_active" checked>Использовать в «Проверке»</label>`
  +'<div class="ux-form-actions"><button type="submit">Создать комплект</button><button type="button" class="secondary" data-package-set-back>Отменить</button></div></form>';
 decorateSelects();
 $('#editor-content [name="name"]')?.focus();
}
function packageKindFields(kind,item){
 if(kind==='act'){
  const forms=(pdata.forms||[]).map(form=>option(form.code,form.name,item.act_type)).join('');
  return `<label class="field"><span>Форма акта</span><select name="act_type"><option value="">Любая форма</option>${forms}</select></label>`;
 }
 if(kind==='attachment'){
  const types={order:'Распорядительный документ',certificate:'Сертификат',passport:'Паспорт',rd:'Рабочая документация',scheme:'Схема',other:'Другой документ'};
  return `<label class="field"><span>Тип приложения</span><select name="attachment_type"><option value="">Любой тип</option>${Object.entries(types).map(([value,label])=>option(value,label,item.attachment_type)).join('')}</select></label>`;
 }
 return '';
}
async function openRequirementForm(setId, requirementId){
 const data=packageSetDetail;
 if(!data)return;
 const item=requirementId?(data.requirements||[]).find(row=>row.id===Number(requirementId))||{}:{};
 if(!$('#editor-dialog').open){formDirty=false;openEditor('manual');}
 editorWindow.setTitle(requirementId?'Требование комплекта':'Новое требование');
 const kind=item.kind||'act';
 const linked=(item.links||[]).length;
 $('#editor-content').innerHTML=`<form id="requirement-form" data-id="${item.id||''}" data-set-id="${setId}"><div class="grid">`
  +`<label class="field wide"><span>Какой документ нужен *</span><input name="title" maxlength="240" value="${esc(item.title||'')}" required></label>`
  +`<label class="field wide"><span>Для каких работ или участка *</span><textarea name="work_scope" maxlength="2000" required>${esc(item.work_scope||'')}</textarea></label>`
  +`<label class="field wide"><span>На основании чего нужен *</span><textarea name="basis" maxlength="2000" required>${esc(item.basis||'')}</textarea></label>`
  +`<label class="field"><span>Вид документа *</span><select name="kind">${Object.entries(packageKindLabels).map(([value,label])=>option(value,label,kind)).join('')}</select></label>`
  +`<div data-requirement-kind-fields>${packageKindFields(kind,item)}</div>`
  +`<label class="field"><span>Обязательность</span><select name="is_required">${option('1','Обязательно',item.is_required===0?'0':'1')}${option('0','Необязательно',item.is_required===0?'0':'1')}</select></label>`
  +`<label class="field"><span>Применимость</span><select name="state">${option('required','Требуется',item.state||'required')}${option('not_applicable','Не требуется',item.state||'required')}</select></label>`
  +`<label class="field wide"><span>Почему документ не требуется</span><textarea name="reason" maxlength="2000">${esc(item.reason||'')}</textarea></label>`
  +`<label class="field wide"><span>Связать с готовым документом${linked>1?' (заменит все текущие связи)':''}</span><select name="target" data-requirement-target>${packageRequirementTargetOptions(kind,'')}</select></label>`
  +'</div><p class="hint">Связь можно добавить позже и не одну. Смена вида требования при наличии связей не допускается.</p>'
  +`<div class="ux-form-actions"><button type="submit">${requirementId?'Сохранить требование':'Добавить требование'}</button>`
  +`<button type="button" class="secondary" data-requirement-back="${setId}">Назад к комплекту</button></div></form>`;
 decorateSelects();
 $('#editor-content [name="title"]')?.focus();
}
async function submitPackageSetForm(form){
 if(form.id==='package-set-create-form'){
  const values=new FormData(form);
  const result=await api('/api/action',{project_id:projectId,action:'package-set-add',
   data:{name:values.get('name'),responsible:values.get('responsible')||null,note:values.get('note')||null,is_active:values.has('is_active')?1:0}});
  closeEditor(true);await refreshPackageSets();toast('Комплект создан');await openPackageSet(result.id);return;
 }
 if(form.id==='package-set-form'){
  const values=new FormData(form);
  const result=await api('/api/action',{project_id:projectId,action:'package-set-update',
   data:{id:Number(form.dataset.id),name:values.get('name'),responsible:values.get('responsible')||null,
    note:values.get('note')||null,is_active:values.has('is_active')?1:0}});
  await reopenPackageSet(result.id);toast('Реквизиты комплекта сохранены');return;
 }
 if(form.id==='requirement-form')return submitRequirement(form);
}
async function submitRequirement(form){
 const values=new FormData(form),setId=Number(form.dataset.setId),id=Number(form.dataset.id)||null;
 const kind=values.get('kind');
 const changes={title:values.get('title'),work_scope:values.get('work_scope'),basis:values.get('basis'),
  kind,is_required:Number(values.get('is_required')),state:values.get('state'),
  reason:values.get('reason')||null,
  act_type:kind==='act'?(values.get('act_type')||null):null,
  attachment_type:kind==='attachment'?(values.get('attachment_type')||null):null};
 const target=values.get('target');
 if(target){
  const [targetKind,targetId]=String(target).split(':');
  changes[packageTargetFields[targetKind]]=Number(targetId);
 }
 if(id){
  const current=packageSetDetail?.requirements?.find(row=>row.id===id)||{};
  const expected=Object.fromEntries(['title','work_scope','basis','kind','is_required','state','reason','act_type','attachment_type']
   .filter(key=>key in current).map(key=>[key,current[key]]));
  const result=await api('/api/action',{project_id:projectId,action:'requirement-set',
   data:{id,changes,expected}});
  await reopenPackageSet(result.set_id||setId);
  toast('Требование сохранено');
 }else{
  await api('/api/action',{project_id:projectId,action:'requirement-add',
   data:{set_id:setId,...changes}});
  await reopenPackageSet(setId);
  toast('Требование добавлено');
 }
}
async function requirementLink(requirementId,select){
 const value=select?.value;
 if(!value){notice('Выберите документ для связи.');return;}
 const [kind,targetId]=String(value).split(':');
 await api('/api/action',{project_id:projectId,action:'requirement-link-add',
  data:{id:requirementId,kind,[packageTargetFields[kind]]:Number(targetId)}});
 await reopenPackageSet(packageSetDetail.set.id);
 toast('Связь добавлена');
}
async function requirementUnlink(requirementId,linkId){
 await api('/api/action',{project_id:projectId,action:'requirement-link-remove',
  data:{id:requirementId,link_id:linkId}});
 await reopenPackageSet(packageSetDetail.set.id);
 toast('Связь снята');
}
async function deleteRequirement(requirementId){
 if(!await confirmWorkspace('Удалить требование из комплекта? Связи с документами будут сняты.','Удалить требование'))return;
 await api('/api/action',{project_id:projectId,action:'requirement-delete',data:{id:requirementId}});
 await reopenPackageSet(packageSetDetail.set.id);
 toast('Требование удалено');
}
async function activatePackageSet(id){
 await api('/api/action',{project_id:projectId,action:'package-set-activate',data:{id}});
 await refreshPackageSets();
 if(packageSetDetail?.set?.id===id)await reopenPackageSet(id);
 toast('Комплект выбран для проверки');
}
async function deletePackageSet(id){
 if(!await confirmWorkspace('Удалить комплект? Удалить можно только набор без требований.','Удалить комплект'))return;
 await api('/api/action',{project_id:projectId,action:'package-set-delete',data:{id}});
 if(packageSetDetail?.set?.id===id){packageSetDetail=null;closeEditor(true);}
 await refreshPackageSets();
 toast('Комплект удалён');
}
function exportPackageMissing(setId){
 const suffix=setId?'&set_id='+setId:'';
 return action(()=>downloadManual('/api/v1/package-set/csv?project_id='+projectId+suffix,'Недостающие документы.csv'));
}
document.addEventListener('click',event=>{
 const open=event.target.closest('[data-package-set-open]');
 if(open){event.preventDefault();action(()=>openPackageSet(Number(open.dataset.packageSetOpen)));return;}
 const create=event.target.closest('[data-package-set-new]');
 if(create){event.preventDefault();action(()=>openPackageSetForm());return;}
 const activate=event.target.closest('[data-package-set-activate]');
 if(activate){event.preventDefault();action(()=>activatePackageSet(Number(activate.dataset.packageSetActivate)));return;}
 const remove=event.target.closest('[data-package-set-delete]');
 if(remove){event.preventDefault();action(()=>deletePackageSet(Number(remove.dataset.packageSetDelete)));return;}
 const back=event.target.closest('[data-package-set-back]');
 if(back){event.preventDefault();if(packageSetDetail)action(()=>openPackageSet(packageSetDetail.set.id));else closeEditor(true);return;}
 const csv=event.target.closest('[data-package-csv]');
 if(csv){event.preventDefault();exportPackageMissing(csv.dataset.packageCsv?Number(csv.dataset.packageCsv):null);return;}
 const newRequirement=event.target.closest('[data-requirement-new]');
 if(newRequirement){event.preventDefault();action(()=>openRequirementForm(Number(newRequirement.dataset.requirementNew),null));return;}
 const edit=event.target.closest('[data-requirement-edit]');
 if(edit){event.preventDefault();action(()=>openRequirementForm(packageSetDetail.set.id,Number(edit.dataset.requirementEdit)));return;}
 const requirementBack=event.target.closest('[data-requirement-back]');
 if(requirementBack){event.preventDefault();action(()=>openPackageSet(Number(requirementBack.dataset.requirementBack)));return;}
 const link=event.target.closest('[data-requirement-link]');
 if(link){event.preventDefault();const id=Number(link.dataset.requirementLink);action(()=>requirementLink(id,document.querySelector(`[data-package-link-select="${id}"]`)));return;}
 const unlink=event.target.closest('[data-requirement-unlink]');
 if(unlink){event.preventDefault();const [requirementId,linkId]=unlink.dataset.requirementUnlink.split(':').map(Number);action(()=>requirementUnlink(requirementId,linkId));return;}
 const requirementDelete=event.target.closest('[data-requirement-delete]');
 if(requirementDelete){event.preventDefault();action(()=>deleteRequirement(Number(requirementDelete.dataset.requirementDelete)));return;}
});
document.addEventListener('change',event=>{
 const kind=event.target.closest('#requirement-form [name="kind"]');
 if(!kind)return;
 const form=kind.closest('#requirement-form');
 const holder=form.querySelector('[data-requirement-kind-fields]');
 const target=form.querySelector('[data-requirement-target]');
 const item={act_type:null,attachment_type:null};
 holder.innerHTML=packageKindFields(kind.value,item);
 target.innerHTML=packageRequirementTargetOptions(kind.value,'');
 decorateSelects();
});
