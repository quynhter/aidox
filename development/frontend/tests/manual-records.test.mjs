import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync,readFileSync} from 'node:fs';
import {JSDOM} from '../dependencies.mjs';
const asset=name=>readFileSync(new URL('../../../app/itd/web_assets/'+name,import.meta.url),'utf8');
const escape=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');

test('manual section is removed while the shared act and scheme editors stay available',()=>{
 const app=asset('app.js'),manual=asset('manual.js');
 assert.doesNotMatch(app,/\bmanage\b|manualPage|mountManual/);
 assert.doesNotMatch(manual,/function manualPage|function mountManual/);
 assert.match(manual,/function manualEditor/);
 assert.match(manual,/function openManual/);
 assert.match(manual,/function originalManualFile/);
 assert.match(manual,/function previewAct/);
 assert.equal(existsSync(new URL('../../../app/frontend/src/manual-records.jsx',import.meta.url)),false);

 const dom=new JSDOM('<dialog id="editor-dialog"><div id="editor-content"></div></dialog>',{runScripts:'outside-only'}),w=dom.window,d=w.document;
 let title='';
 w.esc=escape;w.option=(value,text,selected)=>`<option value="${escape(value)}"${value===selected?' selected':''}>${escape(text)}</option>`;
 w.cleanFieldLabel=value=>value;w.uploadZone=(id,label)=>`<div data-upload="${id}">${label}</div>`;
 w.card=(heading,body)=>`<section class="card"><h2>${escape(heading)}</h2>${body}</section>`;
 w.pdata={schemes:[{id:5,num:'СХ-1',name:'Схема щита'}],scheme_files:[],acts:[],resources:[],attachments:[],manual:{supplies:[],requirements_records:[]},workflow:{fact_records:[],deliveries:[],remarks:[]},releases:[],forms:[],catalog:[],project_attachment_ids:[]};
 w.state={participants:[]};w.meta={};w.dirty=false;w.toast=()=>{};w.$=selector=>d.querySelector(selector);
 w.openEditor=()=>{};w.editorWindow={setTitle:value=>{title=value;}};w.decorateSelects=()=>{};
 w.eval(manual+'\nwindow.manualEditor=manualEditor;window.openManual=openManual;');
 assert.equal(typeof w.manualPage,'undefined');assert.equal(typeof w.mountManual,'undefined');
 const html=w.manualEditor('scheme-edit','5');
 assert.match(html,/id="manual-form" data-operation="scheme-edit"/);
 assert.match(html,/value="СХ-1"/);assert.match(html,/Схема щита/);
 assert.match(html,/data-upload="scheme-file"/);
 w.openManual('scheme-edit','5');
 assert.equal(title,'Карточка схемы');
 assert.match(d.getElementById('editor-content').innerHTML,/id="manual-form"/);
 dom.window.close();
});
