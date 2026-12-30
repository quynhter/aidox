'use strict';
// Комплект раздела: наборы требований, связи с документами и недостающие позиции.
let packageSetsData=null,packageSetsBusy=false,packageSetDetail=null;
let packageSetTargets=null,packageSetTargetsKey=null;

const packageKindLabels={act:'Акт',attachment:'Документ из архива',scheme:'Схема',xlsx:'Ведомость XLSX'};
const packageStateLabels={complete:'Готово',in_work:'В работе',missing:'Нет документа',inactive:'Документ неактивен',binding_mismatch:'Связь не соответствует',not_applicable:'Не применяется'};
const packageTargetFields={act:'act_id',attachment:'attachment_id',scheme:'scheme_id',xlsx:'release_id'};

function packageSetsPanel(){
 if(!packageSetsData)return '<section data-astryx-section><div data-astryx-loading role="status"><span class="sr">Загрузка комплектов…</span></div></section>';
 return '<div id="package-sets-app"></div>';
}
function packageSetsPage(){return title('Комплекты ИТД','Наборы требований раздела, связи с документами и готовность к сдаче.')+packageSetsPanel();}
async function loadPackageSets(){
 packageSetsData=await api('/api/package-sets?project_id='+projectId);
}
function invalidatePackageSets(){packageSetsData=null;packageSetDetail=null;}
async function refreshPackageSets(){
 packageSetsData=null;
 try{await loadPackageSets();}catch(error){packageSetsData={sets:[]};throw error;}
 render();
}
// Список комплектов перенесён в React-остров (#package-sets-app, window.ITDDesign.renderPackageSets).
// Нативный слой оставляет загрузку, карточку комплекта, требования, диалоги, права и серверные действия.
function mountPackageSetsIsland(){
 const host=$('#package-sets-app');
 if(!host||!packageSetsData)return false;
 if(typeof window.ITDDesign?.renderPackageSets!=='function'){host.textContent='Не удалось загрузить комплекты. Обновите страницу.';return false;}
 const pid=projectId,workspace=currentUser?.workspace_id||'';
 window.ITDDesign.renderPackageSets(host,{data:packageSetsData,role:currentUser?.role||'viewer',workspaceId:workspace,projectId:pid,
  onOpen:id=>action(()=>openPackageSet(Number(id))),
  onNew:()=>action(()=>openPackageSetForm()),
  onExportMissing:id=>exportPackageMissing(id?Number(id):null),
  onActivate:id=>action(()=>activatePackageSet(Number(id))),
  onDelete:id=>action(()=>deletePackageSet(Number(id)))});
 return true;
}
function mountPackageSets(){
 if(workspaceView!=='package-sets')return;
 if(packageSetsData){mountPackageSetsIsland();return;}
 if(packageSetsBusy)return;
 packageSetsBusy=true;
 const selected=projectId;
 loadPackageSets().catch(error=>{notice(error.message);packageSetsData={sets:[]};})
  .finally(()=>{packageSetsBusy=false;if(projectId===selected&&workspaceView==='package-sets')render();});
}
async function packageTargets(pid,setId){
 const key=pid+':'+(setId||'');
 if(packageSetTargets&&packageSetTargetsKey===key)return packageSetTargets;
 packageSetTargets=await api('/api/package-set-targets?project_id='+pid+(setId?'&set_id='+setId:''));
 packageSetTargetsKey=key;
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
function packageStateText(value){
 return `<span class="status-text">${esc(packageStateLabels[value]||value)}</span>`;
}
function packageStateMarkup(value){
 const exception=value==='binding_mismatch'||value==='inactive';
 return exception?`<span class="pill remark-status is-open">${esc(packageStateLabels[value]||value)}</span>`:packageStateText(value);
}
function packageSection(title,content,label=''){
 return `<section data-astryx-section data-variant="transparent" data-padding="2"${label?` aria-label="${esc(label)}"`:''}>`
  +(title?`<h3>${esc(title)}</h3>`:'')+content+'</section>';
}
function packageToolbar(label,content){
 return `<div data-astryx-toolbar data-label="${esc(label)}">${content}</div>`;
}
function packageField(label,content,wide=false){return `<div class="field ${wide?'wide':''}"><span>${esc(label)}</span><p>${content||'—'}</p></div>`;}
// Сведения требования показываются подписанными строками: вид документа,
// работы или участок, основание; обязательность — отдельной строкой.
function packageRequirementFacts(item){
 const facts=[['Вид документа',packageKindLabels[item.kind]||item.kind],['Работы или участок',item.work_scope],['Основание',item.basis]];
 if(!item.is_required)facts.push(['Обязательность','Необязательное']);
 return `<div class="package-req-facts">${facts.map(([label,value])=>`<div class="field"><span>${esc(label)}</span><p>${esc(value||'—')}</p></div>`).join('')}</div>`;
}
// Пояснение состояния: для «Нет документа» оно дублирует состояние и не выводится.
function packageStateNote(item){
 if(item.state_value==='missing'||!item.state_reason)return '';
 const text=item.state_value==='not_applicable'?`Причина: ${item.state_reason}`:item.state_reason;
 return `<p class="small package-state-note">${esc(text)}</p>`;
}
function packageRequirementItem(item,canWrite){
 const links=(item.links||[]).map(link=>`<li><span>${esc(link.label)}</span> ${packageStateMarkup(link.state)}`
  +(canWrite?`<button type="button" class="ghost" data-requirement-unlink="${item.id}:${link.id}">Снять</button>`:'')+'</li>').join('');
 const actions=canWrite?packageToolbar('Действия требования',
  `<label class="field package-link-field"><span class="sr">Документ для связи</span><select data-package-link-select="${item.id}" aria-label="Документ для связи">${packageRequirementTargetOptions(item.kind,'')}</select></label>`
  +`<button type="button" class="secondary" data-requirement-link="${item.id}">Связать</button>`
  +`<button type="button" class="ghost" data-requirement-edit="${item.id}">Изменить</button>`
  +`<button type="button" class="ghost danger" data-requirement-delete="${item.id}">Удалить</button>`):'';
 return `<li class="package-requirement"><div class="split"><strong>${esc(item.title)}</strong>${packageStateMarkup(item.state_value)}</div>`
  +packageStateNote(item)
  +packageRequirementFacts(item)
  +`<ul class="package-links">${links||'<li class="small">Связанных документов нет.</li>'}</ul>`
  +actions
  +'</li>';
}
function packageSetDetailHtml(data){
 const set=data.set||{},stats=data.stats||{},canWrite=currentUser&&currentUser.role!=='viewer';
 const requirements=data.requirements||[],deliveries=data.deliveries||[];
 const dateText=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')?value.split('-').reverse().join('.'):(value||'—');
 const actions=(canWrite?`<button type="button" data-requirement-new="${set.id}">${icon('plus')}Добавить требование</button>`:'')
  +'<button type="button" class="secondary" data-package-csv="'+set.id+'">Недостающие в CSV</button>';
 const documentsLine=(Number(stats.documents_total)||0)>0
  ?`<p class="small" data-package-documents="${set.id}">Документов вне перечня: ${stats.documents_total||0}, готово ${stats.documents_complete||0}.</p>`:'';
 const head=packageSection('',`<header class="remark-card-head"><h3>${esc(set.name)}</h3></header>`
  +packageToolbar('Действия комплекта',actions)
  +`<progress class="package-progress" max="100" value="${Number(stats.percent)||0}" aria-label="Готовность комплекта">${Number(stats.percent)||0}%</progress>`
  +`<p class="small">Готово ${stats.complete||0} В работе ${stats.in_work||0} Не закрыто ${stats.missing||0} Не применяется ${stats.not_applicable||0}</p>`
  +documentsLine,'Комплект');
 const attributes=canWrite?packageSection('',`<form id="package-set-form" data-id="${set.id}"><div class="grid">`
  +`<label class="field"><span>Название *</span><input name="name" maxlength="200" value="${esc(set.name)}" required></label>`
  +`<label class="field"><span>Ответственный</span><input name="responsible" maxlength="150" value="${esc(set.responsible||'')}"></label>`
  +`<label class="field wide"><span>Примечание</span><textarea name="note" maxlength="2000">${esc(set.note||'')}</textarea></label></div>`
  +packageToolbar('Действия формы реквизитов','<button type="submit">Сохранить</button>')+'</form>')
  :packageSection('',`<div class="grid">${packageField('Название',esc(set.name))}${packageField('Ответственный',esc(set.responsible||'—'))}${packageField('Примечание',esc(set.note||'—'),true)}</div>`);
 const requirementsSection=packageSection(`Требования (${requirements.length})`,
  (requirements.length?`<ul class="package-requirements">${requirements.map(item=>packageRequirementItem(item,canWrite)).join('')}</ul>`
   :'<div data-astryx-empty data-compact="1" data-title="В комплекте пока нет требований" data-description="Добавьте первый документ."></div>'));
 const deliveryRows=deliveries.map(item=>`<li data-package-delivery="${item.id}"><div><strong>${esc(dateText(item.transfer_date))}</strong><small>${esc(item.recipient)}</small>${item.basis?`<small>Основание: ${esc(item.basis)}</small>`:''}</div>`
  +(canWrite?`<div class="table-actions"><button type="button" class="secondary" data-package-delivery-edit="${item.id}">Изменить</button><button type="button" class="ghost danger" data-package-delivery-delete="${item.id}">Удалить</button></div>`:'')+'</li>').join('');
 const deliveryForm=canWrite?`<form id="package-delivery-form" data-set-id="${set.id}"><div class="grid">`
  +`<label class="field"><span>Дата передачи *</span><input type="date" name="transfer_date" required value="${new Date().toISOString().slice(0,10)}"></label>`
  +`<label class="field"><span>Получатель *</span><input name="recipient" maxlength="200" required></label>`
  +`<label class="field wide"><span>Основание</span><textarea name="basis" maxlength="2000"></textarea></label></div>`
  +`<div class="toolbar"><button type="submit" data-package-delivery-submit>Добавить передачу</button><button type="button" class="secondary" data-package-delivery-reset hidden>Отменить</button></div></form>`:'';
 const deliverySection=packageSection('Сдача комплекта',
  `<ul class="file-list package-deliveries">${deliveryRows||'<li class="small">Передач пока нет.</li>'}</ul>`+deliveryForm);
 return head+attributes+requirementsSection+deliverySection;
}
async function openPackageSet(id){
 if(!$('#editor-dialog').open){formDirty=false;openEditor('manual');}
 editorWindow.setTitle('Комплект ИТД');
 $('#editor-content').innerHTML='<p class="small" role="status">Загрузка комплекта…</p>';
 const [data]=await Promise.all([api('/api/package-set?id='+id),packageTargets(projectId,id)]);
 if(typeof setCardParam==='function')setCardParam('set',id);
 packageSetDetail=data;
 $('#editor-content').innerHTML=packageSetDetailHtml(data);
 decorateSelects();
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
  +`<label class="field"><span>Название *</span><input name="name" maxlength="200" value="Комплект ИТД" required></label>`
  +`<label class="field"><span>Ответственный</span><input name="responsible" maxlength="150"></label>`
  +`<label class="field wide"><span>Примечание</span><textarea name="note" maxlength="2000"></textarea></label></div>`
  +`<label class="choice"><input type="checkbox" name="is_active" checked>Сделать активным</label>`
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
  closeEditor(true);await loadProject(projectId);await refreshPackageSets();toast('Комплект создан');await openPackageSet(result.id);return;
 }
 if(form.id==='package-set-form'){
  const values=new FormData(form);
  const result=await api('/api/action',{project_id:projectId,action:'package-set-update',
   data:{id:Number(form.dataset.id),name:values.get('name'),responsible:values.get('responsible')||null,
    note:values.get('note')||null}});
  await loadProject(projectId);
  await reopenPackageSet(result.id);toast('Реквизиты комплекта сохранены');return;
 }
 if(form.id==='package-delivery-form')return submitPackageDelivery(form);
 if(form.id==='requirement-form')return submitRequirement(form);
}
async function submitPackageDelivery(form){
 const values=new FormData(form),setId=Number(form.dataset.setId),id=Number(form.dataset.id)||null;
 const data={transfer_date:values.get('transfer_date'),recipient:values.get('recipient'),basis:values.get('basis')||null};
 if(id)await api('/api/action',{project_id:projectId,action:'package-delivery-set',data:{id,...data}});
 else await api('/api/action',{project_id:projectId,action:'package-delivery-add',data:{set_id:setId,...data}});
 await reopenPackageSet(setId);
 toast(id?'Передача обновлена':'Передача добавлена');
}
function fillPackageDeliveryForm(button){
 const form=$('#package-delivery-form');if(!form)return;
 const item=packageSetDetail?.deliveries?.find(row=>row.id===Number(button.dataset.packageDeliveryEdit));
 if(!item)return;
 form.dataset.id=String(item.id);
 form.elements.transfer_date.value=item.transfer_date||'';
 form.elements.recipient.value=item.recipient||'';
 form.elements.basis.value=item.basis||'';
 form.querySelector('[data-package-delivery-submit]').textContent='Сохранить передачу';
 form.querySelector('[data-package-delivery-reset]').hidden=false;
 form.elements.recipient.focus();
}
function resetPackageDeliveryForm(){
 const form=$('#package-delivery-form');if(!form)return;
 form.dataset.id='';
 form.reset();
 form.elements.transfer_date.value=new Date().toISOString().slice(0,10);
 const submit=form.querySelector('[data-package-delivery-submit]');
 if(submit)submit.textContent='Добавить передачу';
 const reset=form.querySelector('[data-package-delivery-reset]');
 if(reset)reset.hidden=true;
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
 await loadProject(projectId);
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
async function deletePackageDelivery(id){
 const item=packageSetDetail?.deliveries?.find(row=>row.id===id);if(!item)return;
 if(!await confirmWorkspace('Удалить передачу от '+item.transfer_date+'?','Удалить передачу'))return;
 await api('/api/action',{project_id:projectId,action:'package-delivery-delete',data:{id}});
 await reopenPackageSet(packageSetDetail.set.id);
 toast('Передача удалена');
}
function exportPackageMissing(setId){
 const suffix=setId?'&set_id='+setId:'';
 return action(()=>downloadManual('/api/v1/package-set/csv?project_id='+projectId+suffix,'Недостающие документы.csv'));
}
document.addEventListener('click',event=>{
 // Кнопки списка рисует React-остров; он же вызывает колбэки, поэтому делегирование
 // остаётся только для нативной карточки комплекта, требований и диалогов.
 if(event.target.closest('#package-sets-app'))return;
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
 const deliveryEdit=event.target.closest('[data-package-delivery-edit]');
 if(deliveryEdit){event.preventDefault();fillPackageDeliveryForm(deliveryEdit);return;}
 const deliveryDelete=event.target.closest('[data-package-delivery-delete]');
 if(deliveryDelete){event.preventDefault();action(()=>deletePackageDelivery(Number(deliveryDelete.dataset.packageDeliveryDelete)));return;}
 const deliveryReset=event.target.closest('[data-package-delivery-reset]');
 if(deliveryReset){event.preventDefault();resetPackageDeliveryForm();return;}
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
