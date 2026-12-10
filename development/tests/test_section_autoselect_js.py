"""При смене объекта раздел выбирается без участия пользователя."""
from pathlib import Path
import shutil
import subprocess
import unittest

ASSETS = Path(__file__).parents[2] / 'app/itd/web_assets'


@unittest.skipUnless(shutil.which('node'), 'Нужен Node')
class SectionAutoSelectTests(unittest.TestCase):
    def run_js(self, script):
        result = subprocess.run(['node', '-e', script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def source_parts(self):
        source = (ASSETS / 'app.js').read_text()
        sections = source[source.index('function orderedSections('):source.index('function rdPage(')]
        load = source[source.index('async function loadObject('):source.index('async function save(')]
        return sections, load

    def test_object_switch_selects_first_section_alphabetically(self):
        sections, load = self.source_parts()
        self.run_js(r'''
const assert=require('node:assert/strict');
let state={},meta={active_project_id:null},orgIndex=0,pending=[],dirty=false,formDirty=false,projectId=null,loaded='не вызывался',activated=null,workspace=null;
const authorityUploads=new Map();
const api=async()=>JSON.parse(JSON.stringify(workspace));
const loadProject=async(pid,activate=false)=>{loaded=pid;activated=activate;projectId=pid;};
const $=()=>({value:'',dispatchEvent(){}});
const render=()=>{};
SECTIONS
LOAD
(async()=>{
const rows=[{id:3,section_code:'ЭОМ',code:'C3',name:'Э'},{id:5,section_code:'АВК',code:'C5',name:'А'},{id:9,section_code:'АСУТП',code:'C9',name:'Б'}];
workspace={object:{id:1},participants:[],projects:rows};
// Открытие объекта при старте: раздел выбран, но контекст не переписывается.
await loadObject(1);
assert.equal(loaded,5); // «АВК» идёт раньше «АСУТП» и «ЭОМ»
assert.equal(activated,false);
assert.deepEqual(state.projects.map(p=>p.id),[3,5,9]); // исходный порядок не меняется
// Смена объекта: выбранный автоматически раздел становится рабочим.
await loadObject(1,{activate:true});assert.equal(loaded,5);assert.equal(activated,true);
// Активный раздел этого объекта сохраняется, даже если он не первый, и не переписывается.
meta={active_project_id:3};await loadObject(1,{activate:true});assert.equal(loaded,3);assert.equal(activated,false);
// Раздел другого объекта не подходит: выбирается первый раздел нового объекта.
meta={active_project_id:99};await loadObject(1,{activate:true});assert.equal(loaded,5);assert.equal(activated,true);
// Без разделов выбор остаётся пустым.
workspace={object:{id:2},participants:[],projects:[]};await loadObject(2,{activate:true});assert.equal(loaded,null);
// Новый объект без сохранения и объект без id не ломают выбор.
workspace={object:{},participants:[],projects:[]};await loadObject(null);assert.equal(loaded,null);
})().catch(error=>{console.error(error);process.exit(1);});
'''.replace('SECTIONS', sections).replace('LOAD', load))
        source = (ASSETS / 'app.js').read_text()
        self.assertIn("loadObject(el.value,{activate:true})", source)
        self.assertIn("loadObject(b.dataset.openObject,{activate:true})", source)

    def test_section_list_is_alphabetical_and_keeps_selection(self):
        sections, _ = self.source_parts()
        self.run_js(r'''
const assert=require('node:assert/strict');
const esc=v=>String(v??''),option=(v,t,selected)=>'<option value="'+esc(v)+'"'+(v==selected?' selected':'')+'>'+esc(t)+'</option>';
let projectId=9;
const state={projects:[{id:3,section_code:'ЭОМ',code:'C3',name:'Э'},{id:5,section_code:'АВК',code:'C5',name:'А'},{id:9,section_code:'АСУТП',code:'C9',name:'Б'},{section_code:'',code:'',name:'Новый раздел'}]};
SECTIONS
const html=projectSelector();
assert.deepEqual([...html.matchAll(/value="(\d+)"/g)].map(m=>Number(m[1])),[5,9,3]);
assert.ok(html.includes('<option value="9" selected>'));
assert.equal(state.projects[0].id,3); // список берётся копией
'''.replace('SECTIONS', sections))

    def test_numeric_designations_sort_naturally(self):
        sections, _ = self.source_parts()
        self.run_js(r'''
const assert=require('node:assert/strict');
SECTIONS
const rows=[{id:1,section_code:'ВК-10'},{id:2,section_code:'ВК-2'},{id:3,section_code:'ВК-1'}];
assert.deepEqual(orderedSections(rows).map(p=>p.section_code),['ВК-1','ВК-2','ВК-10']);
assert.equal(orderedSections(undefined).length,0);
'''.replace('SECTIONS', sections))


if __name__ == '__main__':
    unittest.main()
