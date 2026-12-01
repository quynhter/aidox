'use strict';
// Только свои уведомления: список, непрочитанные и отметка о прочтении.
let notificationsData=null,notificationsBusy=false;
const notificationKindNames={'remark-new':'Новое замечание','remark-status':'Смена статуса','remark-assigned':'Назначение ответственным','task-new':'Новая задача','task-status':'Состояние задачи','task-assigned':'Назначение исполнителем'};
function notificationKind(kind){return notificationKindNames[kind]||'Событие';}
function notificationsPage(){
 let html=title('Уведомления','События замечаний и задач: назначение ответственным или исполнителем, смена статуса и результата. Показаны только ваши уведомления.');
 if(!notificationsData)return html+'<section data-astryx-section><div data-astryx-loading role="status"><span class="sr">Загрузка уведомлений…</span></div></section>';
 const items=notificationsData.items||[];
 html+=`<div class="toolbar"><button type="button" data-notifications-read ${notificationsData.unread?'':'disabled'}>Прочитать все</button>`
  +`<span class="small" role="status">Непрочитанных: ${notificationsData.unread}</span></div>`;
 html+=`<section data-astryx-section><div class="card-title">${icon('clock')}<h3>События</h3></div>`+(items.length?`<ul class="remark-feed notifications-list">${items.map(item=>`<li${item.is_read?'':' class="is-unread"'}>`
  +`<button type="button" class="ghost" data-notification-open="${item.id}">${esc(item.text)}</button>`
  +`<small>${esc(notificationKind(item.kind))} · ${esc(formatDateTime(item.created_at))}${item.is_read?'':' · не прочитано'}</small></li>`).join('')}</ul>`
  :'<div data-astryx-empty data-title="Уведомлений пока нет" data-description="Они появятся при назначении ответственного или исполнителя и смене статуса замечания или задачи."></div>')+'</section>';
 return html;
}
async function loadNotifications(){notificationsData=await api('/api/notifications?limit=100');}
function mountNotifications(){
 if(workspaceView!=='notifications'||notificationsData!==null||notificationsBusy)return;
 notificationsBusy=true;
 const view=workspaceView;
 loadNotifications().catch(error=>{notice(error.message);notificationsData={items:[],unread:0};})
  .finally(()=>{notificationsBusy=false;if(workspaceView===view)render();});
}
async function refreshNotifications(){
 const button=$('#notifications-open');if(!button)return;
 try{
  const data=await api('/api/notifications?limit=1');
  const badge=$('#notifications-count');
  if(badge){badge.textContent=String(data.unread);badge.hidden=!data.unread;}
  button.hidden=false;
  button.setAttribute('aria-label',data.unread?`Уведомления, непрочитанных: ${data.unread}`:'Уведомления');
 }catch(_){/* счётчик не мешает работе формы */}
}
async function markNotificationsRead(ids=null){
 await api('/api/notification-read',ids===null?{}:{ids});
 notificationsData=null;
 if(workspaceView==='notifications'){await loadNotifications();render();}
 await refreshNotifications();
}
async function openNotification(id){
 const item=(notificationsData?.items||[]).find(entry=>entry.id===id);
 if(!item)return;
 if(!item.is_read)await markNotificationsRead([id]);
 const link=String(item.link||'');
 if(link.startsWith('remark:')){
  await openRemark(Number(link.slice('remark:'.length)));
 }else if(link.startsWith('task:')&&typeof openTask==='function'){
  await openTask(Number(link.slice('task:'.length)));
 }else{
  toast(item.text);
 }
}
function startNotifications(){
 const button=$('#notifications-open');
 if(button&&!button.dataset.bound){
  button.dataset.bound='1';
  button.addEventListener('click',()=>navigateGuarded('notifications'));
 }
 refreshNotifications();
}
document.addEventListener('itd:notifications-changed',()=>refreshNotifications());
document.addEventListener('click',event=>{
 const read=event.target.closest('[data-notifications-read]');
 if(read){event.preventDefault();action(()=>markNotificationsRead());return;}
 const open=event.target.closest('[data-notification-open]');
 if(open){event.preventDefault();action(()=>openNotification(Number(open.dataset.notificationOpen)));return;}
});
