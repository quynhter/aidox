import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from '../dependencies.mjs';

const asset=name=>readFileSync(new URL('../../../app/itd/web_assets/'+name,import.meta.url),'utf8');
const escape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));

function setup({role='editor'}={}){
 const dom=new JSDOM('<html><body><div id="content"></div><dialog id="editor-dialog"><h2 class="dialog-title"></h2><div id="editor-content"></div></dialog><div id="notice"></div><div id="editor-notice"></div></body></html>',{runScripts:'outside-only'}),w=dom.window,d=w.document;
 w.esc=escape;
 w.option=(value,label,selected)=>`<option value="${escape(value)}"${value==selected?' selected':''}>${escape(label)}</option>`;
 w.icon=()=>'';
 w.title=(name,sub)=>`<div class="title-row"><h1>${escape(name)}</h1><p>${escape(sub)}</p></div>`;
 w.card=(title,content)=>`<section class="card"><h2>${escape(title)}</h2>${content}</section>`;
 w.currentUser={role};w.projectId=2;
 w.pdata={forms:[{code:'АОСР',name:'Акт освидетельствования'}],project_attachment_ids:[9]};
 w.state={object:{id:1,name:'Объект'},projects:[{id:2,code:'РД-01',name:'Электроснабжение'}]};
 w.eval(asset('package-sets.js')+'\nwindow.packageSetsPage=packageSetsPage;window.packageSetCard=packageSetCard;window.packageSetDetailHtml=packageSetDetailHtml;window.packageRequirementItem=packageRequirementItem;window.packageStatePill=packageStatePill;window.__setPackageSetsData=value=>{packageSetsData=value;};window.__setPackageSetDetail=value=>{packageSetDetail=value;};window.__setTargets=value=>{packageSetTargets=value;};');
 return {dom,w,d};
}

const stats={total:4,complete:2,in_work:1,missing:1,not_applicable:0,optional_total:1,optional_missing:1,percent:63};
const set={id:3,project_id:2,name:'Комплект ИД',responsible:'Иванов',note:'Для сдачи',is_active:1,requirements_count:2,stats};
const requirement={id:7,set_id:3,title:'Акт АОСР',work_scope:'Монтаж щита',basis:'Согласованный перечень',kind:'act',act_type:'АОСР',state:'required',reason:null,is_required:1,sort_order:10,state_value:'complete',availability:'final',state_reason:null,links:[{id:4,kind:'act',target_id:5,label:'Документ 01/ЭОМ · АОСР',state:'complete',availability:'final',reason:null}]};
const detail={set,requirements:[requirement],stats};

test('cards show progress, counters and role actions',()=>{
 const editor=setup({role:'editor'});
 editor.w.__setPackageSetsData({sets:[set,{...set,id:4,name:'Дополнительный',is_active:0,stats:{...stats,percent:0}}]});
 const html=editor.w.packageSetsPage();
 assert.match(html,/Комплект ИД/);
 assert.match(html,/aria-label="Готовность комплекта"/);
 assert.match(html,/Готово 2 · в работе 1 · нет 1/);
 assert.match(html,/data-package-set-open="3"/);
 assert.match(html,/data-package-set-new/);
 assert.doesNotMatch(html,/data-package-set-delete/);
 const admin=setup({role:'admin'});
 admin.w.__setPackageSetsData({sets:[set]});
 assert.match(admin.w.packageSetsPage(),/data-package-set-delete="3"/);
 const viewer=setup({role:'viewer'});
 viewer.w.__setPackageSetsData({sets:[set]});
 assert.doesNotMatch(viewer.w.packageSetsPage(),/data-package-set-new/);
 assert.match(viewer.w.packageSetsPage(),/data-package-set-open="3"/);
 editor.dom.window.close();admin.dom.window.close();viewer.dom.window.close();
});

test('detail lists requirements, links and management forms for editors',()=>{
 const {dom,w}=setup({role:'editor'});
 w.__setPackageSetDetail(detail);
 w.__setTargets({acts:[{id:5,kind:'act',label:'Документ 01/ЭОМ · АОСР'}],attachments:[],schemes:[],releases:[]});
 const html=w.packageSetDetailHtml(detail);
 assert.match(html,/Акт АОСР/);
 assert.match(html,/Готово/);
 assert.match(html,/data-requirement-unlink="7:4"/);
 assert.match(html,/data-requirement-edit="7"/);
 assert.match(html,/data-requirement-delete="7"/);
 assert.match(html,/data-requirement-link="7"/);
 assert.match(html,/id="package-set-form"/);
 assert.match(html,/data-package-csv="3"/);
 assert.match(html,/Документ 01\/ЭОМ · АОСР/);
 dom.window.close();
});

test('viewer detail is read-only and state labels are explicit',()=>{
 const {dom,w}=setup({role:'viewer'});
 const html=w.packageSetDetailHtml(detail);
 assert.doesNotMatch(html,/<form/);
 assert.doesNotMatch(html,/data-requirement-edit|data-requirement-unlink|data-requirement-delete|data-requirement-link/);
 assert.match(html,/data-package-csv="3"/);
 assert.match(w.packageStatePill({state_value:'binding_mismatch'}),/Связь не соответствует/);
 assert.match(w.packageStatePill({state_value:'not_applicable'}),/Не применяется/);
 dom.window.close();
});

test('empty register explains how to start and requirement markup escapes text',()=>{
 const {dom,w}=setup({role:'editor'});
 w.__setPackageSetsData({sets:[]});
 assert.match(w.packageSetsPage(),/Начните с комплекта/);
 const item=w.packageRequirementItem({...requirement,title:'<script>alert(1)</script>',work_scope:'<b>',basis:'"'},false);
 assert.doesNotMatch(item,/<script>alert/);
 assert.match(item,/&lt;script&gt;alert/);
 assert.doesNotMatch(item,/data-requirement-edit/);
 dom.window.close();
});
