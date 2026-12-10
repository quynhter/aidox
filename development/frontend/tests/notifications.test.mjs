import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from '../dependencies.mjs';

const source=readFileSync(new URL('../../../app/itd/web_assets/notifications.js',import.meta.url),'utf8');
const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));

function setup(){
 const dom=new JSDOM('<html><body><div id="notifications-control"><button id="notifications-open" hidden><span id="notifications-count" hidden>0</span></button></div></body></html>',{runScripts:'outside-only'}),w=dom.window,d=w.document;
 w.esc=escape;w.$=selector=>d.querySelector(selector);w.workspaceView='overview';
 w.eval(source+'\nwindow.refreshNotifications=refreshNotifications;window.openNotification=openNotification;window.notificationsPage=notificationsPage;window.__setNotificationsData=value=>{notificationsData=value;};');
 return {dom,w,d};
}

test('header badge shows unread count for the current user',async()=>{
 const {dom,w,d}=setup();
 w.api=async path=>{assert.match(path,/^\/api\/notifications/);return {unread:3,items:[]};};
 await w.refreshNotifications();
 const button=d.querySelector('#notifications-open'),badge=d.querySelector('#notifications-count');
 assert.equal(button.hidden,false);
 assert.equal(badge.hidden,false);
 assert.equal(badge.textContent,'3');
 assert.match(button.getAttribute('aria-label'),/3/);
 dom.window.close();
});

test('task notification marks itself read and opens the task card',async()=>{
 const {dom,w}=setup();
 const calls=[],opened=[];
 w.api=async(path,data)=>{calls.push([path,data]);return {unread:0,items:[]};};
 w.openTask=id=>opened.push(id);
 w.__setNotificationsData({unread:1,items:[{id:5,kind:'task-status',text:'Задача на проверке',link:'task:9',is_read:0,created_at:'2026-01-01T00:00:00Z'}]});
 await w.openNotification(5);
 assert.deepEqual(JSON.parse(JSON.stringify(calls[0])),['/api/notification-read',{ids:[5]}]);
 assert.deepEqual(opened,[9]);
 dom.window.close();
});

test('notifications page describes remark and task events',()=>{
 const {dom,w}=setup();
 w.title=(heading,subtitle)=>'<h1>'+heading+'</h1><p>'+subtitle+'</p>';
 w.icon=()=>'';
 w.__setNotificationsData({unread:0,items:[]});
 const html=w.notificationsPage();
 assert.match(html,/События замечаний и задач/);
 assert.match(html,/исполнител/);
 assert.match(html,/замечания или задачи/);
 dom.window.close();
});

test('notification badge centers a single-line count in a 20px circle',()=>{
 const css=readFileSync(new URL('../../../app/itd/web_assets/design.css',import.meta.url),'utf8');
 assert.match(css,/#notifications-count\{[^}]*display:inline-flex[^}]*align-items:center[^}]*justify-content:center/,'badge uses flex centering');
 assert.match(css,/#notifications-count\{[^}]*min-width:20px[^}]*height:20px[^}]*line-height:1/,'badge is a 20px circle with a single-line count');
});
