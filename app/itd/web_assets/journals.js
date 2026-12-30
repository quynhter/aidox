'use strict';
let journalSection='0',journalRefreshBusy=false;
const journalFields={
 '1':{organization:'Организация',person:'Фамилия, инициалы и должность работника',start_date:'Начало работ на объекте',end_date:'Окончание работ на объекте',scope:'Вид работ',authority:'Основание полномочий'},
 '2':{issued_date:'Дата выдачи журнала',keeper:'Организация и представитель, ведущие журнал',transfer_date:'Дата передачи заказчику',recipient:'Представитель, принявший журнал'},
 '4':{defects:'Выявленные недостатки',deadline:'Срок устранения',resolved_date:'Дата устранения',resolved_by:'Представитель, подтвердивший устранение'},
 '6':{defects:'Выявленные нарушения',deadline:'Срок устранения',resolved_date:'Фактическая дата устранения',resolved_by:'Должностное лицо, подтвердившее устранение'}
};
function journalTable(headers,rows,{ids=null,entity=null,records=null}={}){
 const selectable=Array.isArray(ids),columns=headers.length+(selectable?1:0);
 const head=(selectable?'<th class="row-check"><input type="checkbox" data-select-visible aria-label="Выбрать все видимые строки"></th>':'')+headers.map(h=>`<th>${esc(h)}</th>`).join('');
 const body=rows.map((cells,i)=>{
  const id=selectable?esc(ids[i]):'';
  const record=records?.[i]||(entity&&ids?{entity,id:ids[i]}:null);
  const recordAttrs=record?` data-record-entity="${esc(record.entity)}" data-record-id="${esc(record.id)}"`:'';
  return `<tr${recordAttrs}${selectable?` data-row-id="${id}"`:''}>${selectable?`<td class="row-check"><input type="checkbox" data-row-select="${id}" aria-label="Выбрать строку ${i+1}"></td>`:''}${cells.map(c=>`<td>${c}</td>`).join('')}<td class="table-fill" data-table-fill aria-hidden="true"></td></tr>`;
 }).join('');
 return `<div class="table-scroll"><table${selectable?' data-selectable':''}><thead><tr>${head}<th class="table-fill" data-table-fill aria-hidden="true"></th></tr></thead><tbody>${rows.length?body:`<tr><td colspan="${columns+1}" class="empty">Сведения пока не внесены.</td></tr>`}</tbody></table></div>`;
}
function journalValue(value){return esc(value==null?'Не указано':typeof value==='number'?formatTableNumber(value):displayTableDate(value));}
const journalHelp={
 '1':'Укажите работника, вид работ и известные сроки его участия.',
 '2':'Запишите выдачу или передачу специального журнала.',
 '3':'Записывайте выполненные работы. Эти же записи доступны для подготовки актов.',
 '4':'Опишите проведённый контроль. Недостатки и их устранение укажите, если эти сведения известны.',
 '5':'Здесь показаны подписанные акты всех разделов объекта. Состав подписантов фиксируется при подтверждении подписания.',
 '6':'Внесите сведения о состоявшемся мероприятии госстройнадзора.'
};
const incomingResultNames={pending:'Проверка не завершена',accepted:'Входной контроль пройден',rejected:'Не принято'};
const documentReviewNames={matches:'Соответствует',mismatch:'Выявлено несоответствие',uncertain:'Применимость не подтверждена'};
function resourceQualityDocs(resourceId){
 const rid=Number(resourceId||0);
 if(!rid||!Array.isArray(pdata.resource_attachments))return [];
 return pdata.resource_attachments.filter(row=>Number(row.resource_id)===rid)
  .map(row=>pdata.attachments.find(file=>file.id===row.attachment_id))
  .filter(file=>file&&sourceType(file)==='quality');
}
function incomingDocumentTableHtml(resourceId,blockKey){
 const docs=resourceQualityDocs(resourceId);
 if(!docs.length)return '<p class="hint">Документы качества ресурса не загружены.</p>';
 const types=pdata.journals.incoming_document_types||{};
 return journalTable(['Тип документа','Наименование','Номер документа','Начальная дата','Конечная дата','Действия'],
  docs.map(file=>[
   esc(types[file.quality_type]||'Не указан'),`<button type="button" class="cell-open" data-doc-edit="${file.id}">${esc(file.title)||'Не указано'}</button>`,esc(file.doc_num||'Не указан'),
   file.doc_date?esc(displayTableDate(file.doc_date)):'Не указана',
   file.date_end?esc(displayTableDate(file.date_end)):'Не указана',
   `<button type="button" data-original="${file.id}">Скачать</button> <button type="button" class="secondary danger" data-doc-unlink="${file.id}">Удалить</button>`
  ])).replace('<table>',`<table data-table-standalone data-table-key="incoming-quality-${esc(blockKey)}">`);
}
function refreshIncomingTable(block){
 const container=block.querySelector('[data-quality-documents]');
 if(!container)return;
 container.innerHTML=incomingDocumentTableHtml(block.querySelector('[name="resource_id"]').value,block.dataset.tableKey);
 const table=container.querySelector('table');
 if(table){
  for(const header of table.tHead.rows[0].cells){
   if(!header.hasAttribute('data-table-fill'))header.classList.add('table-'+tableColumnType(header.textContent));
  }
  enhanceDataTable(table);
 }
}
async function runIncomingOcr(block,file){
 const status=block.querySelector('[data-ocr-status]');
 status.hidden=false;status.textContent='Распознавание реквизитов документа…';
 try{
  const content=await readUploadContent(file);
  const result=await api('/api/quality-ocr',{project_id:projectId,file:{name:file.name,content}});
  const set=(name,value)=>{const field=block.querySelector(`[name="${name}"]`);if(!field)return;
   if(field.tagName==='SELECT'){field.value=value||'';enhanceSelect(field);}else field.value=value||'';};
  set('document_type',result.type);
  if(result.name)set('doc_title',result.name);
  set('doc_num',result.number);
  set('date_start',result.first_date);
  set('date_end',result.second_date);
  block.querySelector('[name="doc_title"]').required=result.type==='other';
  status.textContent='Реквизиты распознаны; проверьте их и при необходимости исправьте.';
 }catch(error){
  status.hidden=true;
  if(!/не настроен/.test(error.message||''))notice('Реквизиты документа не распознаны; заполните их вручную.');
 }
}
function applyIncomingUnlink(block,attachmentId){
 refreshIncomingTable(block);
 if(Number(block.dataset.attachment||0)!==attachmentId)return;
 block.dataset.attachment='';
 const name=block.querySelector('[data-incoming-filename]');
 name.querySelector('span').textContent='';
 const preview=block.querySelector('[data-incoming-preview]');
 if(preview)preview.hidden=true;
 block.querySelector('[data-document-fields]').hidden=true;
 block.querySelector('[data-document-review]').hidden=true;
 for(const field of block.querySelectorAll('[data-document-fields] [name]')){
  if(field.tagName==='SELECT'){field.value='';enhanceSelect(field);}else field.value='';
  field.required=false;
 }
}
let qualityDocWindow=null;
function qualityDialog(){return qualityDocWindow||(qualityDocWindow=createWorkspaceDialog('quality-doc-dialog'));}
function openQualityDocEditor(attachmentId){
 const file=pdata.attachments.find(item=>item.id===Number(attachmentId));
 if(!file)return;
 const types=pdata.journals.incoming_document_types||{};
 $('#quality-doc-content').innerHTML=`<form id="quality-doc-form" data-id="${file.id}"><div class="grid">
  <label class="field wide"><span>Тип документа</span><select name="quality_type"><option value="">Выберите тип…</option>${Object.entries(types).map(([value,label])=>option(value,label,file.quality_type||'')).join('')}</select></label>
  <label class="field wide"><span>Наименование</span><input name="title" type="text" value="${esc(file.title)}" ${file.quality_type==='other'?'required':''}></label>
  <label class="field"><span>Номер документа</span><input name="doc_num" type="text" value="${esc(file.doc_num||'')}"></label>
  <label class="field"><span>Начальная дата</span><input name="doc_date" type="date" value="${esc(file.doc_date||'')}"></label>
  <label class="field"><span>Конечная дата</span><input name="date_end" type="date" value="${esc(file.date_end||'')}"></label>
 </div><p class="account-message" role="alert" hidden data-error></p>
 <div class="ux-form-actions"><button type="submit">Сохранить реквизиты</button><button type="button" class="secondary" data-quality-doc-cancel>Отменить</button></div></form>`;
 const form=$('#quality-doc-form');
 enhanceSelect(form.querySelector('[name="quality_type"]'));
 form.querySelector('[name="quality_type"]').addEventListener('change',event=>{
  form.querySelector('[name="title"]').required=event.target.value==='other';
 });
 form.querySelector('[data-quality-doc-cancel]').addEventListener('click',()=>qualityDialog().close(true));
 form.addEventListener('submit',async event=>{
  event.preventDefault();
  const data=new FormData(form),value=name=>{const item=data.get(name);return item===''?null:item;};
  const error=form.querySelector('[data-error]');error.hidden=true;
  try{
   await api('/api/action',{project_id:projectId,action:'update',data:{entity:'attachments',id:file.id,
    changes:{quality_type:value('quality_type'),title:value('title'),doc_num:value('doc_num'),
             doc_date:value('doc_date'),date_end:value('date_end')},
    expected:{title:file.title,doc_num:file.doc_num,doc_date:file.doc_date,date_end:file.date_end,quality_type:file.quality_type}}});
   qualityDialog().close(true);
   toast('Реквизиты документа сохранены');
   await loadProject(projectId);
   refreshIncomingForms();
  }catch(saveError){
   error.textContent=saveError.message||'Не удалось сохранить реквизиты документа';
   error.hidden=false;
  }
 });
 qualityDialog().open({title:'Реквизиты документа качества'});
}
function refreshIncomingForms(){
 if(!$('#incoming-day-form'))return;
 for(const block of document.querySelectorAll('[data-incoming-resource]')){
  refreshIncomingTable(block);
  const attachmentId=Number(block.dataset.attachment||0);
  if(!attachmentId)continue;
  const file=pdata.attachments.find(item=>item.id===attachmentId);
  if(!file)continue;
  const set=(name,value)=>{const field=block.querySelector(`[name="${name}"]`);if(!field)return;
   if(field.tagName==='SELECT'){field.value=value||'';enhanceSelect(field);}else field.value=value||'';};
  set('document_type',file.quality_type||'');
  set('doc_title',file.title);
  set('doc_num',file.doc_num);
  set('date_start',file.doc_date);
  set('date_end',file.date_end);
 }
}
function incomingJournalBody(){
 return filteredEntries('incoming').map(e=>{
  const w=e.work_fields,s=e.supply,outcome=w.incoming_result||'pending';
  return `<tr><td>${journalValue(e.entry_date)}</td><td><button type="button" class="cell-open" data-edit-entry="${e.id}">${esc(e.resource?.name||e.title)}</button></td><td>${journalValue(e.quantity??s?.quantity)}</td><td>${esc(e.unit||s?.unit||e.resource?.unit)}</td><td>${esc(incomingResultNames[outcome])}</td><td>${esc(e.details)}</td></tr>`;
 }).join('')||'<tr><td colspan="6" class="empty">Записей входного контроля пока нет.</td></tr>';
}
function incomingJournalTable(){
 return `<div class="toolbar"><button data-editor="incoming">Добавить запись</button></div><div class="table-scroll"><table><thead><tr><th>Дата</th><th>Ресурс</th><th>Количество</th><th>Ед. изм.</th><th>Результат</th><th>Примечание</th></tr></thead><tbody id="entry-rows">${incomingJournalBody()}</tbody></table></div>`;
}
function entryResourceSelect(e){return `<label class="field wide"><span>Материал или оборудование</span><select name="resource_id"><option value="">Укажу вручную</option>${pdata.resources.map(r=>option(r.id,r.name,e.resource_id)).join('')}</select></label>`;}
let incomingBlockNumber=0;
function incomingBlock(entry={}){
 const key=++incomingBlockNumber;
 const w=typeof entry.work_fields==='string'?JSON.parse(entry.work_fields):entry.work_fields||{};
 const file=pdata.attachments.find(a=>a.id===entry.attachment_id);
 const review=pdata.quality_reviews.find(r=>r.id===w.quality_review_id&&r.attachment_id===file?.id);
 const canReview=file&&sourceType(file)==='quality';
 const types=pdata.journals.incoming_document_types||{};
 const docType=file?(file.quality_type||w.incoming_document_type||''):'';
 return `<fieldset class="preview-section incoming-resource" data-incoming-resource data-id="${entry.id||''}" data-revision="${entry.revision||''}" data-original-resource="${entry.resource_id||''}" data-original-quality="${Boolean(canReview)}" data-attachment="${entry.attachment_id||''}" data-table-key="${key}"><legend>Ресурс</legend><div class="grid">
 <label class="field wide"><span>Ресурс *</span><select name="resource_id" required><option value="">Выберите ресурс…</option>${pdata.resources.map(r=>option(r.id,resourceLabel(r.id),entry.resource_id)).join('')}</select></label>
 ${input('quantity','Кол-во',entry.quantity,'number')}
 <label class="field"><span>Результат</span><select name="result">${Object.entries(incomingResultNames).map(([value,label])=>option(value,label,w.incoming_result||'pending')).join('')}</select></label>
 ${input('details','Примечание',entry.details,'text',true)}
   </div>
 <section class="workspace-stack incoming-document" aria-label="Документ входного контроля">
  <h3>Документ входного контроля</h3>
  ${uploadZone('incoming-file-'+key,'Выбрать файл')}
  <p class="hint document-file-row" aria-live="polite" data-incoming-filename data-original-name="${esc(file?.original_name||'')}"><span>${esc(file?.original_name||'')}</span><span data-incoming-preview ${file&&typeof canPreviewFile==='function'&&canPreviewFile(file.original_name)?'':'hidden'}>${file&&typeof previewAttachmentButton==='function'?previewAttachmentButton(file.id):''}</span></p>
   <div class="grid" data-document-fields ${file?'':'hidden'}>
    <label class="field wide"><span>Тип документа</span><select name="document_type"><option value="">Выберите тип…</option>${Object.entries(types).map(([value,label])=>option(value,label,docType)).join('')}</select></label>
    <label class="field wide"><span>Наименование</span><input name="doc_title" type="text" value="${esc(file?.title||'')}" ${docType==='other'?'required':''}></label>
    <label class="field"><span>Номер документа</span><input name="doc_num" type="text" value="${esc(file?.doc_num||'')}"></label>
    <label class="field"><span>Начальная дата</span><input name="date_start" type="date" value="${esc(file?.doc_date||'')}"></label>
    <label class="field"><span>Конечная дата</span><input name="date_end" type="date" value="${esc(file?.date_end||'')}"></label>
   </div>
   <p class="hint" data-ocr-status hidden>Распознавание реквизитов документа…</p>
   <div data-quality-documents>${incomingDocumentTableHtml(entry.resource_id,key)}</div>
  <details class="ux-disclosure" data-document-review ${canReview?'':'hidden'}>
 <summary>Сверка документа</summary>
 ${review?`<p class="hint" data-document-review-history>Последняя сверка: ${esc(documentReviewNames[review.status])}. ${esc(displayTableDate(review.checked_date))}. ${esc(review.checked_by)}</p>`:''}
 <div class="grid"><label class="field wide"><span>Результат новой сверки</span><select name="review_status"><option value="">Оставить без новой сверки</option>${Object.entries(documentReviewNames).map(([value,label])=>option(value,label)).join('')}</select></label>
 ${input('review_by','Кто сверил')}${input('review_note','Что сверили','', 'text',true)}</div></details>
 </section>
 ${entry.id?'':'<button type="button" class="secondary" data-incoming-remove>Убрать ресурс</button>'}</fieldset>`;
}
function incomingEntryEditor(entry){
 const sameDay=entry.id&&entry.entry_date?pdata.journals.incoming.filter(row=>row.entry_date===entry.entry_date):[];
 const unique=new Set(sameDay.map(row=>row.resource_id));
 const entries=sameDay.length&&unique.size===sameDay.length&&!unique.has(null)?sameDay:entry.id?[entry]:[];
 return `<form id="incoming-day-form"><div class="grid">${input('date','Дата входного контроля *',entry.entry_date,'date')}</div>
 <div data-incoming-blocks>${entries.map(incomingBlock).join('')}</div>
 <div class="toolbar"><button type="button" class="secondary" data-incoming-add>Добавить ресурс</button></div>
 <div class="ux-form-actions"><button type="submit">Сохранить запись</button><button type="button" class="secondary" data-action="cancel-entry">Отменить</button></div></form>`;
}
function syncIncomingChoices(form){
 const selects=[...form.querySelectorAll('select[name="resource_id"]')];
 const selected=new Set(selects.map(select=>select.value).filter(Boolean));
 const date=form.elements.namedItem('date').value;
 const editing=new Set([...form.querySelectorAll('[data-incoming-resource]')].map(block=>Number(block.dataset.id)));
 for(const row of pdata.journals.incoming){
  if(row.entry_date===date&&!editing.has(row.id))selected.add(String(row.resource_id));
 }
 for(const select of selects){
  const value=select.value;
  select.innerHTML='<option value="">Выберите ресурс…</option>'+pdata.resources
   .filter(r=>String(r.id)===value||!selected.has(String(r.id)))
   .map(r=>option(r.id,resourceLabel(r.id),value)).join('');
  enhanceSelect(select);
 }
}
async function submitIncomingDay(form){
 const blocks=[...form.querySelectorAll('[data-incoming-resource]')];
 if(!blocks.length)throw Error('Добавьте хотя бы один ресурс');
 const files=blocks.map(block=>block.querySelector('input[type="file"]').files[0]);
 if(files.reduce((total,file)=>total+(file?.size||0),0)>32*1024*1024)throw Error('Общий размер файлов одной записи — до 32 МБ');
 const resources=await Promise.all(blocks.map(async(block,index)=>{
  const read=name=>block.querySelector(`[name="${name}"]`).value;
  const file=files[index],quantity=read('quantity');
  const status=block.querySelector('[data-document-review]').hidden?'':read('review_status');
  const docVisible=!block.querySelector('[data-document-fields]').hidden;
  if(docVisible&&read('document_type')==='other'&&!read('doc_title'))throw Error('Укажите наименование документа для типа «Другой документ»');
  return {id:Number(block.dataset.id)||null,revision:Number(block.dataset.revision)||null,resource_id:Number(read('resource_id')),
   quantity:quantity===''?null:Number(quantity),result:read('result'),details:read('details'),document_type:read('document_type'),
   ...(docVisible?{title:read('doc_title')||null,doc_num:read('doc_num')||null,date_start:read('date_start')||null,date_end:read('date_end')||null}:{}),
   ...(status?{review:{status,checked_by:read('review_by'),note:read('review_note')}}:{}),
   ...(file?{file:{name:file.name,content:await readUploadContent(file)}}:{})};
 }));
 if(!await saveDatedJournal('/api/incoming-day',{project_id:projectId,day:{date:form.elements.namedItem('date').value,resources}},'day'))return;
 closeEditor(true);
 await reloadJournalWorkspace();
 await loadProject(projectId);
 render();
 toast('Запись сохранена');
}
document.addEventListener('click',event=>{
 const button=event.target.closest('[data-incoming-add],[data-incoming-remove]');
 const form=button?.closest('#incoming-day-form');
 if(!form)return;
 if(button.hasAttribute('data-incoming-add')){
  const date=form.elements.namedItem('date');
  if(!date.value){notice('Сначала выберите дату входного контроля');date.focus();return;}
  if(form.querySelectorAll('[data-incoming-resource]').length>=pdata.resources.length){notice('Все доступные ресурсы уже добавлены');return;}
  form.querySelector('[data-incoming-blocks]').insertAdjacentHTML('beforeend',incomingBlock());
  decorateSelects();
  syncIncomingChoices(form);
  form.querySelector('[data-incoming-resource]:last-child .smart-input')?.focus();
 }else{
  button.closest('[data-incoming-resource]').remove();
  syncIncomingChoices(form);
  form.querySelector('[data-incoming-add]').focus();
 }
 formDirty=true;
});
document.addEventListener('click',event=>{
 const button=event.target.closest('[data-doc-edit],[data-doc-unlink]');
 if(!button)return;
 const block=button.closest('[data-incoming-resource]');
 if(!block)return;
 if(button.hasAttribute('data-doc-edit')){openQualityDocEditor(Number(button.dataset.docEdit));return;}
 const attachmentId=Number(button.dataset.docUnlink);
 const resourceId=Number(block.querySelector('[name="resource_id"]').value);
 action(async()=>{
  await api('/api/quality-unlink',{project_id:projectId,resource_id:resourceId,attachment_id:attachmentId});
  applyIncomingUnlink(block,attachmentId);
  toast('Документ отвязан от ресурса');
 });
});
document.addEventListener('change',event=>{
 const field=event.target,form=field.closest('#incoming-day-form');
 if(!form)return;
 if(field.name==='resource_id'||field.name==='date')syncIncomingChoices(form);
 const block=field.closest('[data-incoming-resource]');
 if(!block)return;
 const file=block.querySelector('input[type="file"]').files[0];
 const name=block.querySelector('[data-incoming-filename]');
 const type=block.querySelector('[name="document_type"]');
 const sameResource=block.querySelector('[name="resource_id"]').value===block.dataset.originalResource;
 const preview=block.querySelector('[data-incoming-preview]');
 if(preview)preview.hidden=Boolean(file)||!sameResource||!preview.innerHTML.trim();
 name.querySelector('span').textContent=file?.name||(sameResource?name.dataset.originalName:'');
 type.required=Boolean(file);
 const review=block.querySelector('[data-document-review]');
 review.hidden=file?!type.value||type.value==='other':!sameResource||block.dataset.originalQuality!=='true';
 const history=review.querySelector('[data-document-review-history]');
 if(history)history.hidden=Boolean(file)||!sameResource;
 const status=block.querySelector('[name="review_status"]');
 if(field.type==='file'||field.name==='resource_id'){
  status.value='';
  enhanceSelect(status);
  for(const key of ['review_by','review_note'])block.querySelector(`[name="${key}"]`).value='';
 }
 const docFields=block.querySelector('[data-document-fields]');
 const clearDocFields=()=>{
  for(const key of ['document_type','doc_title','doc_num','date_start','date_end']){
   const el=block.querySelector(`[name="${key}"]`);
   if(!el)continue;
   if(el.tagName==='SELECT'){el.value='';enhanceSelect(el);}else el.value='';
   el.required=false;
  }
 };
 if(field.type==='file'){
  if(file){
   docFields.hidden=false;
   const title=block.querySelector('[name="doc_title"]');
   if(title&&!title.value)title.value=file.name.replace(/\.[^.]+$/,'');
   runIncomingOcr(block,file);
  }else{
   const original=Boolean(name.dataset.originalName)&&sameResource;
   docFields.hidden=!original;
   if(!original)clearDocFields();
  }
 }
 if(field.name==='resource_id'){
  refreshIncomingTable(block);
  if(!file){docFields.hidden=true;clearDocFields();}
 }
 if(field.name==='document_type'){
  const title=block.querySelector('[name="doc_title"]');
  if(title)title.required=field.value==='other';
 }
 const required=!review.hidden&&Boolean(status.value);
 for(const key of ['review_by','review_note'])block.querySelector(`[name="${key}"]`).required=required;
});
function specializedEntryEditor(kind,e){
 if(kind==='incoming')return incomingEntryEditor(e);
 const w=typeof e.work_fields==='string'?JSON.parse(e.work_fields):e.work_fields||{};
 const allFields=Object.assign({},...Object.values(journalFields));
 const fieldInput=(k,l)=>input('work_'+k,journalFields[w.journal_section]?.[k]||l,w[k],k.endsWith('_date')||k==='deadline'?'date':'text',true).replace('<label ',`<label data-journal-field="${k}" ${journalFields[w.journal_section]?.[k]?'':'hidden'} `);
 const section=`<label class="field"><span>Раздел ОЖР</span><select name="work_journal_section"><option value="">Без раздела</option>${['1','2','4','6'].map(s=>option(s,s+'. '+pdata.journals.section_names[s],w.journal_section)).join('')}</select></label>`;
 const people=`<div class="grid wide" data-journal-person ${w.journal_section==='1'?'':'hidden'}><label class="field"><span>Выбрать организацию</span><select name="work_org_id"><option value="">Введу вручную</option>${pdata.journals.directory.organizations.map(o=>option(o.id,o.full_name,w.org_id)).join('')}</select></label><label class="field"><span>Выбрать работника</span><select name="work_person_id"><option value="">Введу вручную</option>${pdata.journals.directory.people.filter(r=>r.status==='Действует'||r.id===w.person_id).map(r=>option(r.id,representativeLabel(r),w.person_id)).join('')}</select></label></div>`;
 const titleLabel={'1':'Краткое описание *','2':'Название журнала *','4':'Что проверяли *','6':'Контрольное мероприятие *'}[w.journal_section]||'Содержание записи *';
 return `<form id="entry-form" data-kind="journal"><p class="ux-form-intro">${esc(journalHelp[w.journal_section]||'Выберите раздел для этой записи.')} Обязательное поле отмечено *.</p>${w.journal_section?`<details class="ux-disclosure"><summary>Раздел ОЖР: ${esc(pdata.journals.section_names[w.journal_section])}</summary>${section}</details>`:section}<div class="grid">${input('title',titleLabel,e.title,'text',true)}${input('entry_date','Дата записи',e.entry_date,'date')}${input('responsible','Ответственный: должность, ФИО',e.responsible)}${people}${Object.entries(allFields).filter(([k])=>!['resolved_date','resolved_by','organization','person','authority'].includes(k)).map(([k,l])=>fieldInput(k,l)).join('')}</div><details class="ux-disclosure" data-journal-resolution ${['4','6'].includes(w.journal_section)?'':'hidden'} ${w.resolved_date||w.resolved_by?'open':''}><summary>Сведения об устранении</summary><div class="grid">${['resolved_date','resolved_by'].map(k=>fieldInput(k,allFields[k])).join('')}</div></details><details class="ux-disclosure" ${e.details||e.resource_id||e.attachment_id?'open':''}><summary>Место, примечание и документ-основание</summary><div class="grid">${input('details','Место и дополнительные сведения',e.details,'text',true)}${entryResourceSelect(e)}${attachmentSelectForEntry(e)}</div></details><div class="ux-form-actions"><button type="submit">Сохранить запись</button><button type="button" class="secondary" data-action="cancel-entry">Отменить</button></div></form>`;
}
function attachmentSelectForEntry(e){return `<label class="field wide"><span>Документ-основание</span><select name="attachment_id"><option value="">Не выбран</option>${pdata.attachments.filter(a=>pdata.project_attachment_ids.includes(a.id)).map(a=>option(a.id,a.title,e.attachment_id)).join('')}</select></label>`;}
async function refreshJournals(){
 if(typeof sessionSuspended!=='undefined'&&sessionSuspended)return;
 if(journalRefreshBusy||busy||dirty||formDirty||!projectId||!['journal','incoming','work','resources','quality','ojr','facts','cable','schemes','documents','registry','rd','delivery'].includes(workspaceView)||$('#editor-dialog').open||$('#write-preview-dialog')?.open||document.hidden||document.activeElement?.matches?.('input,textarea,select,[role=combobox]'))return;
 journalRefreshBusy=true;
 const pid=projectId,view=workspaceView;
 try{const revision=pdata?._revision;const next=await api('/api/project?project_id='+pid+'&poll=1'+(revision&&Date.now()-(pdata._checkedAt||0)<60000?'&revision='+encodeURIComponent(revision):''));if(pid!==projectId||view!==workspaceView||dirty||formDirty||busy||$('#editor-dialog').open||$('#write-preview-dialog')?.open)return;
 if(next.unchanged)return;
 if(JSON.stringify({...next,_checkedAt:0,_revision:null})!==JSON.stringify({...pdata,_checkedAt:0,_revision:null})){if(next._revision)next._checkedAt=Date.now();pdata=next;selectedEntries=new Set([...selectedEntries].filter(id=>pdata.workspace_entries.some(e=>e.id===id&&!e.act_id)));const positions=[...(document.querySelectorAll?.('#content .table-scroll')||[])].map(el=>[el.scrollLeft,el.scrollTop]);render();[...(document.querySelectorAll?.('#content .table-scroll')||[])].forEach((el,i)=>{if(positions[i])[el.scrollLeft,el.scrollTop]=positions[i];});}
 if(next._revision&&pdata){pdata._revision=next._revision;pdata._checkedAt=Date.now();}
 }catch(_){/* Статус соединения отображается отдельно; введённые данные сохраняются. */}finally{journalRefreshBusy=false;}
}
setInterval(refreshJournals,5000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshJournals();});

document.addEventListener('change',e=>{if(e.target.name!=='work_journal_section')return;const fields=journalFields[e.target.value]||{};document.querySelectorAll('[data-journal-field]').forEach(el=>{el.hidden=!fields[el.dataset.journalField];if(!el.hidden)el.querySelector('span').textContent=fields[el.dataset.journalField];});document.querySelector('[data-journal-person]').hidden=e.target.value!=='1';document.querySelector('[data-journal-resolution]').hidden=!['4','6'].includes(e.target.value);if(e.target.value!=='1')for(const name of ['work_org_id','work_person_id'])e.target.form.elements.namedItem(name).value='';});

document.addEventListener('change',e=>{if(e.target.name!=='work_type')return;const panel=e.target.closest('form')?.querySelector('[data-cable-fields]');if(panel){panel.hidden=e.target.value!=='cable';panel.open=!panel.hidden;}});
