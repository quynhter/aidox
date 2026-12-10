import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM,VirtualConsole} from '../dependencies.mjs';
const bundle=await readFile(new URL('../../../app/itd/web_assets/design.js',import.meta.url),'utf8');
const tick=()=>new Promise(resolve=>setTimeout(resolve,35));
async function until(fn){for(let i=0;i<80;i++){if(fn())return;await tick();}assert.ok(fn(),'UI did not settle');}
function setup(content='<div id="content"></div>'){
 const errors=[],log=new VirtualConsole();log.on('jsdomError',e=>errors.push(e));log.on('error',e=>errors.push(e));
 const dom=new JSDOM(`<html data-theme="light"><body><div id="breadcrumbs"></div><main>${content}<div id="actions"></div></main><div id="command-root"></div></body></html>`,{url:'http://localhost/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:log});
 const w=dom.window,d=w.document;
 w.CSS={supports:()=>false,escape:value=>value};w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
 w.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};w.IntersectionObserver=class{observe(){}unobserve(){}disconnect(){}};
 w.HTMLElement.prototype.scrollIntoView=function(){};w.HTMLElement.prototype.scrollTo=function(){};
 w.eval(bundle);return {dom,w,d,errors};
}

test('grouped sidebar keeps working destinations and uses full journal names',async()=>{
 const {dom,w,d,errors}=setup(),navigated=[];
 w.ITDDesign.renderNav([],'registry',view=>navigated.push(view),[],{userId:1,role:'editor',workspaceId:'db',getToken:()=>'fixture'},{grouped:true});
 await until(()=>d.querySelector('.workspace-nav button'));
 const buttons=[...d.querySelectorAll('.workspace-nav button')];
 const labels=buttons.map(button=>button.textContent.trim());
 const ordered=['Обзор','Задачи','Объект','Разделы РД','Участники','Ресурсы','Документация','Комплекты ИТД','Реестр ИТД','Основные документы','Исполнительные схемы','Журналы','Общий журнал','Входной контроль','Прокладка кабеля','Замечания'];
 for(const label of ordered)assert.ok(labels.includes(label),'Missing grouped navigation item: '+label);
 const positions=ordered.map(label=>labels.indexOf(label));
 assert.deepEqual(positions,[...positions].sort((a,b)=>a-b),'Menu items must follow the declared order');
 assert.ok(!labels.includes('Проверка'),'Проверка must not be present in the navigation');
 assert.ok(!labels.includes('Проверка'),'Проверка must not be present in the navigation');assert.ok(!labels.includes('Сдача'),'Сдача is moved into the package set card');assert.ok(!labels.includes('Шаблоны документов'),'Templates are moved into settings');
 const sectionsButton=buttons.find(button=>button.textContent.trim()==='Разделы РД');
 assert.ok(sectionsButton,'Разделы РД must stay one button');
 assert.equal(sectionsButton.hasAttribute('aria-expanded'),false,'Разделы РД must not expand a list');
 sectionsButton.click();
 assert.deepEqual(navigated,['rd']);
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});

test('section tabs render sub-tabs left to right without a dropdown',async()=>{
 const {dom,w,d,errors}=setup('<div id="section-tabs" class="section-tabs"></div>');
 const changes=[];
 w.ITDDesign.renderSectionTabs(d.getElementById('section-tabs'),{label:'Разделы ОЖР',value:'2',onChange:value=>changes.push(value),items:[['0','Титульный лист'],['1','Персонал'],['2','Журналы'],['3','Работы'],['4','Строительный контроль'],['5','Документы'],['6','Госстройнадзор']].map(([value,label])=>({value,label}))});
 await until(()=>d.querySelectorAll('#section-tabs [data-tab-value]').length===7);
 assert.equal(d.querySelectorAll('#section-tabs [data-tab-menu]').length,0,'Section tabs must not contain a dropdown');
 assert.equal(d.querySelectorAll('#section-tabs [data-tab-value]').length,7);
 const work=d.querySelector('#section-tabs [data-tab-value="3"]');
 work.click();
 await tick();
 assert.deepEqual(changes,['3']);
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});

test('section headings keep native markup and section padding is reset everywhere',async()=>{
 const {dom,w,d,errors}=setup('<div id="content" class="content-stack"><section data-astryx-section><div class="card-title"><h3 id="section-heading">Заголовок раздела</h3></div><p>Текст</p></section></div>');
 await until(()=>d.querySelector('.section-island [data-native-content] h3'));
 assert.equal(d.getElementById('section-heading').classList.contains('astryx-heading'),false,'Section headings must not receive the Astryx heading primitive');
 const css=await readFile(new URL('../../../app/itd/web_assets/design.css',import.meta.url),'utf8');
 assert.match(css,/\.astryx-section[^{]*\{[^}]*--astryx-section-padding:0/);
 assert.match(css,/\.astryx-section \[data-native-content\]\{[^}]*gap:var\(--workspace-gap\)/);
 assert.match(css,/#content\{[^}]*padding-bottom:12px/,'main content has a small bottom padding');
 assert.match(css,/\.astryx-table-header-cell\[data-column-key="?__xds_selection"?\][^{}]*\{[^}]*text-align:center/,'selection header is centered');
 assert.match(css,/\.astryx-table-cell:first-child:has\(\.astryx-checkbox-input\)[^{}]*\{[^}]*text-align:center/,'selection cell is centered');
 assert.match(css,/\.astryx-section \[data-native-content\]>\.project-row\{[^}]*padding:0/);
 assert.match(css,/\.astryx-section \.toolbar-content\[data-native-content\]\{[^}]*flex-direction:row[^}]*justify-content:flex-start/,'toolbar content stays a left-aligned row');
 assert.match(css,/\.astryx-section>:is\(\.card-title,h1,h2,h3,h4\)\{[^}]*margin-block-start/);
 assert.match(css,/\.card-title\{margin:0\}/);
 assert.match(css,/--container-padding-inline-start:0px!important/,'container padding keeps length units for max() and calc()');
 assert.doesNotMatch(css,/--(?:container|astryx-section)-padding[^:;]*:0!important/,'bare zero makes Astryx max() and calc() declarations invalid');
 assert.match(css,/th,\.astryx-table-header-cell\{text-align:center!important\}/);
 assert.match(css,/\.astryx-table-header-cell button[^{]*\{[^}]*justify-content:center/);
 assert.match(css,/\.workspace-nav \.astryx-side-nav-item \.astryx-icon\[data-size="?sm"?\][^{]*\{[^}]*width:19px/);
 assert.match(css,/\.workspace-nav>div>div:has\(>\.astryx-side-nav-item\[aria-label\]\)\{align-items:center\}/,'collapsed rail centers top-level items');
 assert.match(css,/\.workspace-nav div:has\(>button\.astryx-side-nav-item\)\{padding-block:2px\}/,'every sidebar row keeps the same 4px rhythm through wrapper half-steps');
 assert.match(css,/\.astryx-side-nav-section>div:has\(\.astryx-side-nav-item\)\{gap:0\}/,'section item gap yields to the shared wrapper rhythm');
 assert.match(css,/\.workspace-nav div:has\(>button\.astryx-side-nav-item\)>div\[role=group\]>div\{padding-block-start:2px\}/,'collapsible children keep the same half-step from their trigger');
 assert.match(css,/@media\(min-width:768px\)\{\.workspace-nav div:has\(>button\.nav-mobile-only\)\{display:none\}\}/,'desktop hides the mobile-only wrapper without an empty padding strip');
 assert.match(css,/\.astryx-table-cell\{text-align:center!important\}/,'every Astryx table cell is centered');
 assert.match(css,/\.table-scroll:not\(\[data-document-table\]\) td\{text-align:center\}/,'native application table values are centered');
 assert.match(css,/\.table-scroll \.record-name,\.table-scroll \.cell-open,\.table-scroll \.link-button\{[^}]*text-align:center/,'table link cells are centered');
 assert.match(css,/html\[data-focus-quiet\] :is\(:focus,:focus-visible,:focus-within\)\{outline:none!important\}/,'Escape removes the returning focus ring');
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});

test('shift-click and Escape leave no residual text selection or focus ring',async()=>{
 const {dom,w,d,errors}=setup('<div id="content"><div class="astryx-table-cell">Строка реестра</div><textarea></textarea></div>');
 await until(()=>d.querySelector('.astryx-table-cell'));
 const cell=d.querySelector('.astryx-table-cell'),field=d.querySelector('textarea');
 const shiftCell=new w.MouseEvent('mousedown',{bubbles:true,cancelable:true,shiftKey:true});
 cell.dispatchEvent(shiftCell);
 assert.equal(shiftCell.defaultPrevented,true,'Shift-click in the table must not start a text selection');
 const shiftField=new w.MouseEvent('mousedown',{bubbles:true,cancelable:true,shiftKey:true});
 field.dispatchEvent(shiftField);
 assert.equal(shiftField.defaultPrevented,false,'Text selection inside inputs stays available');
 const plain=new w.MouseEvent('mousedown',{bubbles:true,cancelable:true});
 cell.dispatchEvent(plain);
 assert.equal(plain.defaultPrevented,false,'A plain click keeps its default action');
 d.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
 assert.equal(d.documentElement.dataset.focusQuiet,'','Escape suppresses the returning focus ring');
 d.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Tab',bubbles:true}));
 assert.equal(d.documentElement.dataset.focusQuiet,undefined,'Tab restores keyboard focus rings');
 assert.equal(errors.length,0,errors.map(error=>error.detail?.stack||error.message).join('\n'));
 dom.window.close();
});
