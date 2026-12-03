"""Общий контекст ИД и независимые столбцы связей/действий."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

ASSETS=Path(__file__).parents[2]/'app/itd/web_assets'

@unittest.skipUnless(shutil.which('node'),'Нужен Node')
class IdNavigationTests(unittest.TestCase):
    def run_js(self,script):
        result=subprocess.run(['node','-e',script],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_main_documents_only_shows_the_act_list(self):
        source=(ASSETS/'app.js').read_text()
        page=source[source.index('function projectGuard('):source.index('function actName(')]
        self.run_js(r'''
const assert=require('node:assert/strict');
const esc=v=>String(v??''),icon=()=>'',formatDateTime=v=>v,checkPage=()=>'',uploadZone=()=>'',journalTable=(headers,rows)=>headers.join('|')+rows.flat().join('|'),option=(v,t)=>'<option>'+t+'</option>';
let workspaceView='documents';
const resourceViews=['resources','incoming','facts'],journalViews=['ojr','journal','cable','work'];
const pdata={check:{findings:[]},acts:[],attachments:[],package_set:{id:1,name:'Основной комплект'}};
const packageSetsPanel=()=>'<div id="package-sets-app"></div>';
const title=name=>'<h1 class="sr">'+name+'</h1>';
const state={object:{id:1},projects:[]},currentUser={role:'viewer'};
PAGE
const html=idPage();
assert.match(html,/id="documents-app"/); // Buttons/data now belong to the API-backed Astryx component.
assert.doesNotMatch(html,/class="table-total"/); // The shared footer owns the record count.
assert.doesNotMatch(html,/Файлы документов|Исходные файлы|Ведомость|Скачать ZIP|Проверка|Сдача/);
workspaceView='schemes';assert.match(idPage(),/id="schemes-app"/);
workspaceView='registry';assert.match(idPage(),/id="registry-app"/);
workspaceView='package-sets';assert.match(idPage(),/id="package-sets-app"/);
'''.replace('PAGE',page))

    def test_installed_count_uses_one_source_and_preserves_unknown_zero(self):
        module=(ASSETS.parents[2]/'app/frontend/src/table-values.js').resolve().as_uri()
        self.run_js('import('+json.dumps(module)+').then(({installedValue})=>{'+r"""
const assert=require('node:assert/strict');
const summary={confirmed_ids:[1,2],confirmed_total:8};
assert.equal(installedValue({qty_fact:10,consumed:8},summary).value,10);
assert.equal(installedValue({qty_fact:0},summary).value,0);
assert.equal(installedValue({qty_fact:null},summary).value,8);
assert.equal(installedValue({qty_fact:null},{confirmed_ids:[],confirmed_total:null}).value,null);
assert.equal(installedValue({qty_fact:null},{confirmed_ids:[1],confirmed_total:null}).value,null);
"""+'});')

    def test_ojr_title_uses_all_assigned_roles_and_follows_object_card(self):
        module=(ASSETS.parents[2]/'app/frontend/src/journal-model.mjs').resolve().as_uri()
        self.run_js('import('+json.dumps(module)+').then(({journalBlocks})=>{'+r"""
const assert=require('node:assert/strict');
const project={journals:{object:{name:'Сведения об объекте'},title_assignments:[
 {role_key:'builder',organization:{full_name:'Организация подрядчика'},person:{fio:'Иванов',position:'Инженер'}},
 {role_key:'builder',organization:{full_name:'Организация подрядчика'},person:{fio:'Петров',position:'Инженер'}},
 {role_key:'foreman',organization:{full_name:'Организация монтажника'},person:{fio:'Сидоров',position:'Прораб'},section_code:'ЭОМ'}]}};
const blocks=journalBlocks(project,'0',{document_roles:{builder:'Подрядчик',foreman:'Производитель работ'}});
assert.equal(blocks[0].title,'Сведения об объекте');assert.equal(blocks[1].title,'Уполномоченные представители');
assert.ok(blocks[1].tools.includes('assign'));
assert.ok(!journalBlocks(project,'automatic')[0].tools.includes('assign'));
const text=JSON.stringify(blocks);for(const value of ['Подрядчик','Иванов','Петров','Производитель работ','Организация монтажника','Раздел ЭОМ'])assert.ok(text.includes(value));
"""+'});')

    def test_resource_and_ojr_deep_links_share_one_id_context(self):
        source=(ASSETS/'app.js').read_text()
        constants='\n'.join(line for line in source.splitlines() if line.startswith(('const idViews=','const docViewLabels=','const resourceViews=','const journalViews=','let resourcePanel=')))
        navigate=source[source.index('function navigate('):source.index('function render(')]
        page=source[source.index('function projectGuard('):source.index('function actName(')]
        crumbs=source[source.index('function crumbTrail('):source.index('async function api(')]
        self.assertIn("['resources','Ресурсы','bricks']",source)
        section_tabs=source[source.index('function mountSectionTabs('):source.index('async function journalTabChange(')]
        self.assertNotIn("label:'Ресурсы'",section_tabs)
        self.run_js(r'''
const assert=require('node:assert/strict');
let workspaceView,step,editEntry,journalSection,accountTab='profile';
let pdata={package_set:{name:'Основной комплект'}};
const state={object:{id:1},projects:[]};
const location={href:'http://127.0.0.1/?view=overview'},history={replaceState(){}};
const window={scrollTo(){}},notice=()=>{},render=()=>{},refreshJournals=()=>{};
const title=name=>'<h1>'+name+'</h1>',projectSelector=()=>'<select id="project-select"></select>',icon=()=>'',card=()=>'';
const packageSetsPanel=()=>'<div id="package-sets-app"></div>';
const workPage=()=>'',incomingPage=()=>'<div id="incoming-app"></div>',journalsPage=()=>'<nav>Разделы ОЖР</nav>',schemesPage=()=>'<section>SCHEMES CONTENT</section>',factsPage=()=>'',checkPage=()=>'';
const resourcePage=()=>resourcePanel==='incoming'?incomingPage():resourcePanel==='facts'?'<div id="facts-app"></div>':'<div id="resource-list-app"></div>',ojrPage=()=>'<nav aria-label="Разделы ОЖР">Титульный лист / Раздел 1</nav>';
const disclosure={open:false},document={querySelector:()=>disclosure};
CONSTANTS
NAVIGATE
CRUMBS
PAGE
for(const [view,marker] of [['resources','resource-list-app'],['incoming','incoming-app'],['facts','facts-app']]){
 navigate(view);assert.equal(step,3,'Ресурсы должны оставаться в рабочем разделе');
 assert.equal(workspaceView,view);const html=resourcesPage();assert.ok(html.includes(marker));
 assert.equal((html.match(/id="project-select"/g)||[]).length,0);
 assert.equal((html.match(/<h1>/g)||[]).length,1);
 assert.ok(html.includes('Ресурсы'));assert.equal(html.includes('Исполнительная документация'),false);
 assert.ok(idPage().includes(marker));assert.equal(idPage().includes('Исполнительная документация'),false);
}
navigate('incoming');assert.equal(resourcePanel,'incoming');
navigate('facts');assert.equal(resourcePanel,'facts');
navigate('resources');assert.equal(resourcePanel,'list');
assert.deepEqual(idViews,['package-sets','registry','documents','schemes']);
for(const [view,marker] of [['package-sets','package-sets-app'],['registry','registry-app'],['documents','documents-app'],['schemes','schemes-app']]){
 navigate(view);assert.equal(step,3,'Раздел ИТД должен оставаться в рабочем разделе');
 assert.equal(workspaceView,view);const html=idPage();assert.ok(html.includes(marker));
 assert.equal((html.match(/<h1>/g)||[]).length,1);
 assert.ok(html.includes('Исполнительная документация'));
}
assert.deepEqual(crumbTrail('package-sets').map(item=>item.label),['Объекты','Исполнительная документация','Комплекты ИТД']);
assert.deepEqual(crumbTrail('registry').map(item=>item.label),['Объекты','Исполнительная документация','Комплекты ИТД','Основной комплект','Реестр ИТД']);
assert.deepEqual(crumbTrail('documents').map(item=>item.label),['Объекты','Исполнительная документация','Комплекты ИТД','Основной комплект','Основные документы']);
assert.deepEqual(crumbTrail('schemes').map(item=>item.label),['Объекты','Исполнительная документация','Комплекты ИТД','Основной комплект','Исполнительные схемы']);
navigate('templates');assert.equal(workspaceView,'account');assert.equal(accountTab,'templates');assert.equal(step,0);
navigate('delivery');assert.equal(workspaceView,'package-sets');
navigate('check');assert.equal(workspaceView,'package-sets');
navigate('ojr');assert.equal(step,3);assert.ok(journalViews.includes(workspaceView));
const journalHtml=idPage();assert.ok(journalHtml.includes('Разделы ОЖР'));assert.ok(journalHtml.includes('Журналы'));
assert.equal((journalHtml.match(/<h1>/g)||[]).length,1);assert.equal(journalHtml.includes('Исполнительная документация'),false);
navigate('work');assert.equal(journalSection,'3');assert.ok(journalViews.includes(workspaceView));
navigate('permits');assert.equal(workspaceView,'object');assert.equal(step,0);assert.equal(disclosure.open,true);
'''.replace('CONSTANTS',constants).replace('NAVIGATE',navigate).replace('CRUMBS',crumbs).replace('PAGE',page))

    def test_ojr_work_section_uses_the_project_work_editor(self):
        source=(ASSETS/'ojr-ui.js').read_text()
        functions=source[source.index('function ojrPage('):source.index('function journalTool(')]
        self.run_js(r'''
const assert=require('node:assert/strict'),esc=v=>String(v??'');
const pdata={project:{section_code:'СПС'},journals:{section_names:{'3':'Выполнение работ'}}};
let journalSection='3';
const generalJournalPage=()=>{throw Error('Нельзя показывать общую таблицу всех разделов');};
const workPage=()=>'<button>Сформировать акт</button>SELECTED PROJECT WORK';
FUNCTIONS
const html=ojrPage();assert.doesNotMatch(html,/Работы выбранного раздела|journal-purpose/);
assert.match(html,/SELECTED PROJECT WORK/);assert.match(html,/Сформировать акт/);
journalSection='1';assert.match(ojrPage(),/id="journal-app"/);
'''.replace('FUNCTIONS',functions))

    def test_work_name_opens_card_and_actions_are_not_in_table(self):
        source=(ASSETS.parents[2]/'app/frontend/src/work-records.jsx').read_text()
        self.assertIn('perform(onOpen,entry,project)',source)
        self.assertIn('perform(onActPreview,entry.act_id)',source)
        self.assertNotIn('Дублировать',source)
        module=(ASSETS.parents[2]/'app/frontend/src/work-table.mjs').resolve().as_uri()
        self.run_js('import('+json.dumps(module)+').then(({workLabels,workSources,workValues})=>{'+r"""
const assert=require('node:assert/strict');
const entry={id:7,entry_date:'2026-11-02',title:'Монтаж',act_id:3,attachment_id:9};
const project={acts:[{id:3,act_num:'А-03'}],attachments:[{id:9,title:'Основание'}]};
assert.deepEqual(workLabels.slice(1,3),['Наименование работы','Описание']);assert.deepEqual(workLabels.slice(8),['Акт','Источник']);
assert.deepEqual(workSources(entry,project),{act:'А-03',attachment:'Основание'});
assert.deepEqual(workValues(entry,project).slice(8),['А-03','Основание']);
"""+'});')

if __name__=='__main__':unittest.main()
