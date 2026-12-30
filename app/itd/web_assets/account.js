'use strict';

const roleNames = {admin:'Администратор', editor:'Редактор', viewer:'Наблюдатель'};
const accountTabLabels = {profile:'Личные данные', templates:'Шаблоны документов', users:'Пользователи', tokens:'Токены API', assistants:'Ассистенты', providers:'Провайдеры'};
const providerProtocolLabels = {chat:'OpenAI Chat Completions', anthropic:'Anthropic Messages', gemini:'Gemini'};
// Fixed-length sentinel for a stored secret; the real key never leaves the server.
const providerKeyMask = '••••••••••••';
let currentUser;
let accountTab='profile';
let accountData=null;
let accountProviderEdit='';
let accountProviders=null;
let accountProvidersError='';
let accountLoading=null;
let sessionSuspended=false;
let viewerObserver;
const viewerRestrictions=new Map();
const viewerActionStyles=new Map();
const viewerDenied=new Map();
const viewerWriteActions='[type="submit"],[data-action="save"],[data-action="new-object"],[data-action="import"],[data-action="add-org"],[data-action="add-rep"],[data-action="remove-org"],[data-action="add-project"],[data-editor],[data-manual],[data-pick-file],[data-upload-target],[data-files-check],[data-files-apply],[data-file-delete],[data-record-delete],[data-remove-project],[data-remove-rep],[data-remove-file],[data-copy-entry],[data-material-add],[data-material-remove],[data-incoming-add],[data-incoming-remove],[data-final],[data-preview-draft],[data-resource-import-commit],[data-version-add],[data-signer-remove],[data-signature-toggle],[data-delete-document-version],[data-regenerate-document]';
function clearViewerRestrictions(){
 viewerObserver?.disconnect();viewerObserver=undefined;
 for(const [control,properties] of viewerRestrictions)for(const [name,value] of Object.entries(properties))control[name]=value;
 viewerRestrictions.clear();
 for(const [control,style] of viewerActionStyles){if(style.value)control.style.setProperty('display',style.value,style.priority);else control.style.removeProperty('display');}
 viewerActionStyles.clear();
 for(const [control,state] of viewerDenied){if(state.title===null)control.removeAttribute('title');else control.setAttribute('title',state.title);if(state.ariaDisabled===null)control.removeAttribute('aria-disabled');else control.setAttribute('aria-disabled',state.ariaDisabled);}
 viewerDenied.clear();
 document.querySelectorAll('[data-read-only-note]').forEach(note=>note.remove());
}
function restrictViewerAction(control){
 restrictViewerControl(control,'disabled');
 // Menu items have no usable disabled state, so they remain hidden; ordinary buttons stay visible with a reason.
 if(control.closest('[role="menu"],[role="menuitem"],.astryx-menu')){
  if(!viewerActionStyles.has(control))viewerActionStyles.set(control,{value:control.style.getPropertyValue('display'),priority:control.style.getPropertyPriority('display')});
  control.style.setProperty('display','none','important');
  return;
 }
 if(!viewerDenied.has(control))viewerDenied.set(control,{title:control.getAttribute('title'),ariaDisabled:control.getAttribute('aria-disabled')});
 control.setAttribute('aria-disabled','true');
 control.title='Нет прав';
}
function restrictViewerControl(control,property){
 if(control[property])return;
 const properties=viewerRestrictions.get(control)||{};
 if(!Object.hasOwn(properties,property))properties[property]=control[property];
 viewerRestrictions.set(control,properties);control[property]=true;
}
let finishPrompt;
let promptAccepted=false;
const promptWindow = createWorkspaceDialog('prompt-dialog', {
 onClose:()=>{
  const resolve=finishPrompt;
  finishPrompt=undefined;
  document.querySelector('#prompt-content').replaceChildren();
  resolve?.(promptAccepted);
  promptAccepted=false;
 }
});
const loginWindow = createWorkspaceDialog('login-dialog', {beforeClose:()=>sessionSuspended});

function confirmWorkspace(message, label='Продолжить', cancelLabel='Назад'){
 $('#prompt-content').innerHTML=`<p>${esc(message)}</p><div class="account-actions"><button type="button" class="secondary" data-dialog-close>${esc(cancelLabel)}</button><button type="button" id="prompt-confirm">${esc(label)}</button></div>`;
 return new Promise(resolve=>{
  finishPrompt=resolve;
  $('#prompt-confirm').onclick=()=>{promptAccepted=true;promptWindow.close(true);};
  promptWindow.open({title:'Подтверждение',focus:$('#prompt-content [data-dialog-close]')});
 });
}

function chooseWorkspace(message, saveLabel, discardLabel){
 $('#prompt-content').innerHTML=`<p>${esc(message)}</p><div class="account-actions"><button type="button" class="secondary" data-dialog-close>Отменить</button><button type="button" class="secondary" id="prompt-discard">${esc(discardLabel)}</button><button type="button" id="prompt-confirm">${esc(saveLabel)}</button></div>`;
 return new Promise(resolve=>{
  finishPrompt=resolve;
  $('#prompt-confirm').onclick=()=>{promptAccepted='save';promptWindow.close(true);};
  $('#prompt-discard').onclick=()=>{promptAccepted='discard';promptWindow.close(true);};
  promptWindow.open({title:'Несохранённые изменения',focus:$('#prompt-content [data-dialog-close]')});
 });
}

function notifyWorkspace(message){
 $('#prompt-content').innerHTML=`<p>${esc(message)}</p><div class="account-actions"><button type="button" data-dialog-close>Понятно</button></div>`;
 promptWindow.open({title:'Уведомление',focus:$('#prompt-content [data-dialog-close]')});
}
function showCode(code){
 $('#prompt-content').innerHTML=`<p class="hint">Сохраните код или передайте ссылку владельцу аккаунта. Код показан один раз.</p>
 <label class="field"><span>Код входа</span><input id="issued-code" value="${esc(code)}" readonly></label>
 <div class="account-actions"><button type="button" id="copy-code">Копировать код</button><button type="button" class="secondary" id="copy-link">Копировать ссылку</button></div>
 <p class="account-message" role="status"></p>`;
 async function copy(value){
  const message=$('#prompt-content .account-message');
  try{await navigator.clipboard.writeText(value);message.textContent='Скопировано.';}
  catch(_){$('#issued-code').value=value;$('#issued-code').select();message.textContent='Скопируйте выделенное значение.';}
 }
 $('#copy-code').onclick=()=>copy(code);
 $('#copy-link').onclick=()=>copy(location.origin+'/#'+code);
 promptWindow.open({title:'Новый код входа',focus:$('#copy-code')});
}

function keepSession(session){
 token=session;
 if(session)sessionStorage.setItem('itd-session',session);
 else sessionStorage.removeItem('itd-session');
}

function setProfile(user){
 user={...user,workspace_id:user.workspace_id??currentUser?.workspace_id};
 currentUser=user;
 document.body.dataset.role=user.role;
 if(user.role!=='viewer')clearViewerRestrictions();
 if(user.role==='viewer'&&!viewerObserver){
  const readOnly=()=>{
   for(const control of viewerRestrictions.keys())if(!control.isConnected)viewerRestrictions.delete(control);
   for(const control of viewerActionStyles.keys())if(!control.isConnected)viewerActionStyles.delete(control);
   for(const control of viewerDenied.keys())if(!control.isConnected)viewerDenied.delete(control);
   const content=document.getElementById('editor-content');
   if(content.firstElementChild&&!content.querySelector('[data-read-only-note]')){const note=document.createElement('p');note.dataset.readOnlyNote='';note.className='hint';note.textContent='Просмотр. изменение сведений недоступно для вашей роли.';content.prepend(note);}

   document.querySelectorAll('#editor-dialog [data-action="cancel-entry"]').forEach(button=>{if(button.textContent!=='Закрыть')button.textContent='Закрыть';});
   document.querySelectorAll('#new-object,:is(#content,#editor-content,#editor-footer,#actions,#sidebar) button:is('+viewerWriteActions+')').forEach(control=>{if(!control.closest('#account-page'))restrictViewerAction(control);});
   document.querySelectorAll('#content :is(input,textarea,select),#editor-content :is(input,textarea,select)').forEach(el=>{
    if(el.closest('.astryx-data-view,.astryx-table-workspace,#account-page'))return;
    const nativeInput=el.closest('.date-island')?._nativeInput;
    if(nativeInput?.matches('[data-filter],[data-table-control]'))return;
    const nativeSelect=el.closest('.select-island')?._nativeSelect;
    if(nativeSelect?.matches('#project-select,[data-journal-project],[data-table-control]'))return;
    if(el.matches('#project-select,[data-filter],[data-check-search],[data-table-control]')||
       el.closest('.smart-select')?.querySelector('select')?.matches('#project-select,[data-journal-project],[data-table-control]')||
       el.matches('[data-journal-project]'))return;
    restrictViewerControl(el,el.matches('select,input[type=checkbox],input[type=radio],input[type=file],.smart-input')?'disabled':'readOnly');
   });
  };
  viewerObserver=new MutationObserver(readOnly);
  for(const id of ['content','editor-content','editor-footer'])viewerObserver.observe(document.getElementById(id),{childList:true,subtree:true});
  readOnly();
 }
 const avatar=$('#account-open');
 avatar.textContent='Настройки';
 avatar.setAttribute('aria-label','Настройки');
 avatar.title=`${personName(user)}. ${roleNames[user.role]}`;
 avatar.hidden=false;
 $('#session-logout').hidden=false;
}

async function logoutWorkspace(){
 if((dirty||formDirty)&&!await confirmWorkspace('Выйти без сохранения изменений?','Выйти'))return;
 try{await api('/api/logout',{});}catch(error){if(error.status!==403)throw error;}
 leaveWorkspace();
}

function personName(user={}){
 return [user.position,user.last_name,user.first_name,user.middle_name].filter(Boolean).join(' ');
}
function accountNames(user={}){
 return `<div class="grid">
 <label class="field wide"><span>Должность</span><input name="position" autocomplete="organization-title" maxlength="150" value="${esc(user.position||'')}"></label>
 <label class="field"><span>Фамилия</span><input name="last_name" autocomplete="family-name" required maxlength="80" value="${esc(user.last_name||'')}"></label>
 <label class="field"><span>Имя</span><input name="first_name" autocomplete="given-name" required maxlength="80" value="${esc(user.first_name||'')}"></label>
 <label class="field"><span>Отчество</span><input name="middle_name" autocomplete="additional-name" maxlength="80" value="${esc(user.middle_name||'')}"></label>
 </div>`;
}
function roleField(value){
 return `<label class="field"><span>Роль</span><select name="role">${Object.entries(roleNames).map(([role,label])=>option(role,label,value)).join('')}</select></label>`;
}
function accountCard(key, heading, body, iconName){
  return `<section data-astryx-section data-account-panel="${key}"${key===accountTab?'':' hidden'}><div class="card-title">${icon(iconName)}<h3>${heading}</h3></div>${body}</section>`;
}
function accountTabs(tabs){
  return `<nav class="tabs" data-tabs-horizontal aria-label="Разделы настроек">${tabs.map(([key,label])=>`<button type="button" data-account-tab="${key}" class="${key===accountTab?'active':''}" ${key===accountTab?'aria-current="page"':''}>${label}</button>`).join('')}</nav>`;
}
function usersPanel(model){
 const {users}=model;
 return accountCard('users','Пользователи',`<form class="account-form" data-account-action="role">
 <label class="field"><span>Пользователь</span><select name="id" required>
 <option value="">Выберите пользователя…</option>
 ${users.map(u=>option(u.id,`${personName(u)}. ${roleNames[u.role]}${u.id===currentUser.id?' (вы)':''}`)).join('')}
 </select></label>
 <div id="account-user-tools" hidden>${roleField('viewer')}
 <div class="account-actions"><button type="submit" class="secondary" id="account-save-role">Сохранить роль</button>
 <button type="button" class="secondary" data-account-task="rotate">Сменить код входа</button>
 <button type="button" class="secondary" data-account-task="delete">Удалить пользователя</button></div></div>
 </form>
 <details class="ux-disclosure"><summary>Добавить пользователя</summary><div class="disclosure-body">
 <form class="account-form" data-account-action="create">${accountNames()}${roleField('viewer')}<button type="submit">Добавить пользователя</button></form>
 </div></details>`,'user');
}
function assistantsPanel(){
 return accountCard('assistants','Ассистенты',`<p class="hint">Модель, инструкция и навык ассистента. Используется вся база знаний.</p><div id="assistant-settings-app"></div>`,'clipboard');
}
function providerTable(){
 const rows=(accountProviders?.profiles||[]).map(profile=>[
  esc(profile.name),
  esc(providerProtocolLabels[profile.protocol]||profile.protocol),
  `<span class="cell-text">${esc(profile.base_url)}</span>`,
  profile.key_configured?'Сохранён':profile.allow_anonymous?'Без ключа':'—',
  `<button type="button" class="secondary" data-account-task="provider-edit" data-provider-name="${esc(profile.name)}">Изменить</button>`
 ]);
 return journalTable(['Название','Протокол','Адрес API','Ключ','Действия'],rows);
}
function providerPanel(){
 if(accountProvidersError)return accountCard('providers','Провайдеры',
  `<p role="alert">${esc(accountProvidersError)}</p><div class="account-actions"><button type="button" class="secondary" data-account-task="providers-retry">Повторить загрузку</button></div>`,'cloud');
 if(!accountProviders)return accountCard('providers','Провайдеры','<p class="hint" role="status">Загрузка подключений…</p>','cloud');
 const presets=accountProviders.presets||[];
 const selected=accountProviderEdit&&accountProviderEdit!=='new'?(accountProviders.profiles||[]).find(p=>p.name===accountProviderEdit)||null:null;
 const editing=Boolean(selected);
 const protocol=selected?.protocol||'chat';
 const keyConfigured=Boolean(selected?.key_configured);
 const keyPlaceholder=editing?(keyConfigured?providerKeyMask:'Ключ не задан'):'Введите ключ API';
 const keyHint=editing&&keyConfigured?'Ключ сохранён. Оставьте поле пустым, чтобы не менять; введите новый только для замены.'
  :editing?'Ключ не задан. Введите ключ или разрешите подключение без него.'
  :'Ключ передаётся на сервер и больше не показывается.';
 return accountCard('providers','Провайдеры',`<p class="hint">Подключения к моделям хранятся на сервере. Ключ не возвращается в браузер.</p>
 ${providerTable()}
 <form class="account-form" data-account-action="provider">
 <h4>${editing?'Изменение подключения «'+esc(selected.name)+'»':'Новое подключение'}</h4>
 ${editing?'':`<label class="field"><span>Готовый провайдер</span><select name="preset"><option value="">Свой вариант</option>${presets.map(p=>option(p.name,p.name+' ('+(providerProtocolLabels[p.protocol]||p.protocol)+')')).join('')}</select></label>`}
 <label class="field"><span>Название подключения</span><input name="name" required maxlength="100" pattern="[A-Za-z0-9_-]+" autocomplete="off" value="${esc(selected?.name||'')}" ${editing?'readonly':''}></label>
 <p class="hint">Латиница, цифры, дефис или подчёркивание. После сохранения имя подключения не меняется.</p>
 <label class="field"><span>Протокол</span><select name="protocol">${Object.entries(providerProtocolLabels).map(([value,label])=>option(value,label,protocol)).join('')}</select></label>
 <label class="field wide"><span>Адрес API</span><input name="base_url" type="url" required maxlength="2000" autocomplete="off" placeholder="https://api.example.com/v1" value="${esc(selected?.base_url||'')}"></label>
 <label class="field"><span>Ключ API</span><input name="api_key" type="password" maxlength="8192" autocomplete="new-password" spellcheck="false" placeholder="${esc(keyPlaceholder)}"></label>
 <p class="hint">${esc(keyHint)}</p>
 <label class="choice"><input type="checkbox" name="allow_anonymous" ${selected?.allow_anonymous?'checked':''}>Подключение без ключа (локальный сервис)</label>
 <div class="account-actions"><button type="submit" class="secondary">Сохранить подключение</button>${editing?'<button type="button" class="secondary" data-account-task="provider-new">Новое подключение</button>':''}</div>
 </form>`,'cloud');
}
async function loadProviders(){
 accountProvidersError='';
 try{
  const model=await api('/api/v1/assistant/admin');
  accountProviders={profiles:model.provider_profiles||[],presets:model.provider_presets||[]};
  return accountProviders;
 }catch(error){
  accountProvidersError=error.message;
  throw error;
 }
}
function endOfSelectedDay(value){
 const match=/^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value??''));
 if(!match)return NaN;
 const end=new Date(Number(match[1]),Number(match[2])-1,Number(match[3]),23,59,59,999);
 return end.getTime()/1000;
}
function tokenPanel(tokens, users=[]){
 const dateTime=value=>value?esc(new Date(value*1000).toLocaleString('ru-RU')):'—';
 const dateOnly=value=>value?esc(new Date(value*1000).toLocaleDateString('ru-RU')):'—';
 return accountCard('tokens','Токены API',`<p class="hint">Токен действует с правами владельца. При смене роли он отзывается. Сохраните новый токен: он показывается один раз.</p>
 <form class="account-form" data-account-action="token-create"><label class="field"><span>Название токена</span><input name="name" required maxlength="80" autocomplete="off"></label>
 <label class="field"><span>Действует до</span><input type="date" name="expires_at" required aria-label="Действует до"></label>
 <p class="hint">Дата действует включительно: токен остаётся рабочим до конца выбранного дня.</p>
 <button type="submit" class="secondary">Создать токен</button></form>
 ${journalTable(['Название','Владелец','Создан','Действует до','Последнее использование','Состояние','Действия'],tokens.map(t=>{
  const owner=users.find(u=>u.id===t.user_id)||currentUser;
  const active=!t.revoked_at&&t.expires_at>Date.now()/1000;
  return [esc(t.name),esc(personName(owner)),dateTime(t.created_at),dateOnly(t.expires_at),dateTime(t.last_used_at),t.revoked_at?'Отозван':active?'Действует':'Истёк',active?`<button type="button" class="secondary" data-account-task="token-revoke" data-token-id="${t.id}">Отозвать</button>`:'—'];
 }))}`,'file');
}
function showToken(value){
 $('#prompt-content').innerHTML=`<p class="hint">Сохраните токен. После закрытия окна получить его снова нельзя.</p><label class="field"><span>Токен API</span><input id="issued-token" readonly autocomplete="off"></label><div class="account-actions"><button type="button" id="copy-token">Копировать токен</button><button type="button" class="secondary" data-dialog-close>Закрыть</button></div><p class="account-message" role="status"></p>`;
 $('#issued-token').value=value;
 $('#copy-token').onclick=async()=>{
  const input=$('#issued-token');
  try{await navigator.clipboard.writeText(input.value);$('#prompt-content .account-message').textContent='Скопировано.';}
  catch(_){input.focus();input.select();$('#prompt-content .account-message').textContent='Скопируйте выделенное значение.';}
 };
 promptWindow.open({title:'Новый токен API',focus:$('#copy-token')});
}
function accountPage(){
 if(!accountData){
  loadAccount().catch(error=>notifyWorkspace(error.message));
  return title('Настройки','Личные данные, доступ и токены API.')+'<p class="hint" role="status">Загрузка…</p>';
 }
 const {model,tokens}=accountData;
 const user=currentUser;
 const keys=Object.keys(accountTabLabels).filter(key=>model||!['assistants','users','providers'].includes(key));
 if(!keys.includes(accountTab))accountTab='profile';
 return title('Настройки','Личные данные, шаблоны, пользователи, токены, ассистенты и провайдеры.')+`<div id="account-page">
 <p class="account-message" role="status"></p>${accountTabs(keys.map(key=>[key,accountTabLabels[key]]))}
 ${accountCard('profile','Личные данные',`<p class="hint">${roleNames[user.role]}</p><form class="account-form" data-account-action="profile">${accountNames(user)}
 <div class="account-actions"><button type="submit" class="secondary">Сохранить сведения</button>
 <button type="button" class="secondary" data-account-task="self-rotate">Сменить код входа</button>
 <button type="button" class="secondary" data-account-task="logout">Выйти из системы</button></div></form>`,'user')}
 ${accountCard('templates','Шаблоны документов',`<p class="hint">Общие бланки DOCX для выбранной базы. Для настройки полей выберите рабочий раздел.</p><div id="templates-app"></div>`,'file')}
 ${model?usersPanel(model):''}
 ${tokenPanel(tokens,model?.users)}
 ${model?assistantsPanel():''}
 ${model?providerPanel():''}
 </div>`;
}

let accountBusy=false;
async function accountAction(run, message=$('#account-page .account-message')){
 if(accountBusy)return;
 accountBusy=true;
 if(message)message.textContent='';
 try{await run();}
 catch(error){
  if(message)message.textContent=error.message;
  else notifyWorkspace(error.message);
 }
 finally{accountBusy=false;}
}

async function loadAccount(){
 if(accountLoading)return accountLoading;
 accountLoading=(async()=>{
  try{
   const model=currentUser.role==='admin'?await api('/api/admin'):null;
   const tokens=await api(currentUser.role==='admin'?'/api/admin/tokens':'/api/account/tokens');
   accountData={model,tokens};
   if(workspaceView==='account')render();
  }finally{accountLoading=null;}
 })();
 return accountLoading;
}

async function updateAccount(){
 await loadAccount();
}

async function openAccount(){
 if(workspaceView!=='account')accountTab='profile';
 await loadAccount();
 navigate('account');
}

function suspendWorkspace(){
 if(sessionSuspended||!currentUser)return;
 sessionSuspended=true;keepSession('');
 updateDatabaseStatus('session');
 document.querySelectorAll('[data-session-resume]').forEach(button=>button.hidden=false);
 $('#login-cancel').hidden=false;
 notice('Сеанс завершён. Ввод сохранён в открытой форме. Войдите снова для продолжения.');
}

function leaveWorkspace(){
 keepSession('');
 dirty=false;
 formDirty=false;
 // Query-параметры (?view=, deep-link карточки) сохраняются при перезагрузке.
 location.replace(location.pathname+location.search);
}

function startAccount(){
 const form=$('#login-form');
 document.querySelectorAll('[data-session-resume]').forEach(button=>button.addEventListener('click',()=>loginWindow.open({focus:form.elements.code})));
 async function signIn(code){
  const message=form.querySelector('.account-message');
  const submit=form.querySelector('button');
  submit.disabled=true;
  message.textContent='';
  try{
   const result=await api('/api/login',{code});
   if(sessionSuspended&&currentUser){
    const same=currentUser.id===result.user.id&&currentUser.role===result.user.role&&currentUser.workspace_id===result.user.workspace_id;
    if(!same){
     if(!await confirmWorkspace('Пользователь, права или рабочая база изменились. Открыть новое рабочее пространство и удалить несохранённый ввод?','Открыть'))return;
     keepSession(result.session);dirty=false;formDirty=false;location.replace(location.pathname+location.search);return;
    }
    keepSession(result.session);sessionSuspended=false;document.querySelectorAll('[data-session-resume]').forEach(button=>button.hidden=true);$('#login-cancel').hidden=true;
    updateDatabaseStatus('checking');checkDatabaseStatus();
    form.reset();loginWindow.close(true);notice('Сеанс восстановлен. Проверьте актуальность данных перед сохранением.');
    const focus=$('#editor-dialog').open?$('#editor-content textarea,#editor-content input:not(.smart-native)'):$('#account-open');focus?.focus({preventScroll:true});return;
   }
   keepSession(result.session);
   form.reset();
   loginWindow.close(true);
   openWorkspace(result.user);
  }catch(error){
   keepSession('');
   form.reset();
   message.textContent=error.message;
   loginWindow.open({focus:form.elements.code});
  }finally{submit.disabled=false;}
 }
 function openWorkspace(user){
  setProfile(user);
  document.body.dataset.auth='ready';
  startWorkspace();
 }
 form.addEventListener('submit',e=>{
  e.preventDefault();
  e.stopPropagation();
  const raw=form.elements.code.value.trim();
  signIn(raw.includes('/#')?raw.split('/#').pop():raw);
 });
 $('#session-logout').addEventListener('click',()=>accountAction(logoutWorkspace));
 $('#account-open').addEventListener('click',()=>accountAction(openAccount));
 const content=$('#content');
 content.addEventListener('submit',e=>{
  if(!e.target.closest('#account-page'))return;
  e.preventDefault();
  e.stopPropagation();
  const form=e.target;
  const operation=form.dataset.accountAction;
  const data=Object.fromEntries(new FormData(form));
  accountAction(async()=>{
   if(operation==='token-create'){
    const result=await api('/api/account/tokens/create',{name:data.name,expires_at:endOfSelectedDay(data.expires_at)});
    showToken(result.token);
    await updateAccount();
   }else if(operation==='profile'){
    setProfile(await api('/api/account/profile',data));
    $('#account-page .account-message').textContent='Личные данные сохранены.';
   }else if(operation==='role'){
    await api('/api/admin/role',{...data,id:Number(data.id)});
    await updateAccount();
    $('#account-page .account-message').textContent='Роль сохранена.';
   }else if(operation==='create'){
    const result=await api('/api/admin/create',data);
    showCode(result.code);
    await updateAccount();
   }else if(operation==='provider'){
    const payload={name:String(data.name||'').trim(),protocol:String(data.protocol||'chat'),base_url:String(data.base_url||'').trim(),api_key:String(data.api_key||''),allow_anonymous:data.allow_anonymous==='on'};
    await api('/api/v1/assistant/provider',payload);
    await loadProviders();
    accountProviderEdit=payload.name;
    render();
    $('#account-page .account-message').textContent='Подключение сохранено.';
   }
  });
 });
 content.addEventListener('click',e=>{
  const button=e.target.closest('[data-account-task]');
  if(!button||!button.closest('#account-page'))return;
  accountAction(async()=>{
   const task=button.dataset.accountTask;
   if(task==='provider-edit'){
    accountProviderEdit=button.dataset.providerName;
    render();
    return;
   }
   if(task==='provider-new'){
    accountProviderEdit='new';
    render();
    return;
   }
   if(task==='providers-retry'){
    try{await loadProviders();}finally{render();}
    return;
   }
   const id=Number($('[data-account-action="role"]')?.elements.id.value);
   if(task==='token-revoke'){
    if(!await confirmWorkspace('Отозвать токен? Запросы с ним перестанут работать.','Отозвать'))return;
    await api(currentUser.role==='admin'?'/api/admin/tokens/revoke':'/api/account/tokens/revoke',{id:Number(button.dataset.tokenId)});
    await updateAccount();
   }else if(task==='logout'){
    await logoutWorkspace();
   }else if(task==='delete'){
    if(!await confirmWorkspace('Удалить выбранного пользователя? Его сеансы завершатся.','Удалить'))return;
    await api('/api/admin/delete',{id});
    await updateAccount();
    $('#account-page .account-message').textContent='Пользователь удалён.';
   }else{
    if(!await confirmWorkspace('Сменить код входа? Прежний код и другие сеансы перестанут работать.','Сменить код'))return;
    const result=await (task==='self-rotate'?api('/api/account/rotate',{}):api('/api/admin/rotate',{id}));
    if(result.session)keepSession(result.session);
    showCode(result.code);
   }
  });
 });
 content.addEventListener('click',e=>{
   const tab=e.target.closest('[data-account-tab]');
   if(!tab||!tab.closest('#account-page'))return;
   accountTab=tab.dataset.accountTab;
   if(accountTab==='providers'&&!accountProviders&&!accountProvidersError){
    accountAction(async()=>{try{await loadProviders();}finally{render();}});
   }else{
    render();
   }
  });
  content.addEventListener('change',e=>{
   const select=e.target;
   if(select.name==='preset'&&select.closest('[data-account-action="provider"]')){
    const preset=accountProviders?.presets.find(p=>p.name===select.value);
    if(!preset)return;
    const form=select.form;
    form.elements.name.value=preset.name;
    form.elements.base_url.value=preset.base_url;
    form.elements.protocol.value=preset.protocol;
    form.elements.protocol.dispatchEvent(new Event('change',{bubbles:true}));
    return;
   }
   if(select.name!=='id'||!select.closest('[data-account-action="role"]'))return;
   const form=select.form;
   const target=accountData?.model?.users.find(u=>u.id===Number(select.value));
   $('#account-user-tools').hidden=!target;
   if(!target)return;
   form.elements.role.value=target.role;
   form.elements.role.dispatchEvent(new Event('smart-sync'));
   form.elements.role.closest('.field').hidden=target.id===currentUser.id;
   $('#account-save-role').hidden=target.id===currentUser.id;
   form.querySelector('[data-account-task="delete"]').hidden=target.id===currentUser.id;
  });
  window.addEventListener('hashchange',()=>{
  if(/^[A-Za-z0-9_-]{43}$/.test(location.hash.slice(1)))location.reload();
 });
 (async()=>{
  const fragment=location.hash.slice(1);
  if(/^[A-Za-z0-9_-]{43}$/.test(fragment)){
   history.replaceState(null,'',location.pathname+location.search);
   await signIn(fragment);
   return;
  }
  if(token){
   try{openWorkspace(await api('/api/account'));return;}
   catch(error){if(error.status===403)keepSession('');form.querySelector('.account-message').textContent=error.message;}
  }
  loginWindow.open({focus:form.elements.code});
 })();
}
