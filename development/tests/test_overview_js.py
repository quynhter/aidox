"""«Обзор»: после «Ежедневной работы» идёт «Общая статистика» с карточками готовности объектов."""
from pathlib import Path
import shutil
import subprocess
import unittest

ASSETS = Path(__file__).parents[2] / 'app/itd/web_assets'


@unittest.skipUnless(shutil.which('node'), 'Нужен Node')
class OverviewCounterTests(unittest.TestCase):
    def test_overview_does_not_show_package_set_section(self):
        source = (ASSETS / 'app.js').read_text()
        functions = source[source.index('function overviewPage('):source.index('const editorWindow=')]
        result = subprocess.run(['node', '-e', r'''
const assert=require('node:assert/strict');
const state={object:{id:1,name:'Объект'},projects:[{id:1}]};
const pdata={workflow:{matrix:{set:{name:'Комплект'},stats:{percent:50,complete:1,in_work:1,missing:1}}},check:{findings:[{code:'requirement_missing'}]}};
const esc=v=>String(v??''),icon=()=>'',title=(a,b)=>'<h1>'+a+'</h1>',projectSelector=()=>'',overviewSummaryHtml=()=>'',statisticsSectionHtml=()=>'<section data-astryx-section><h3>Общая статистика</h3></section>';
FUNCTIONS
const html=overviewPage();
assert.doesNotMatch(html,/Комплекты ИТД/);
assert.doesNotMatch(html,/готовность активного набора/);
assert.doesNotMatch(html,/вопрос/);
assert.match(html,/Ежедневная работа/);
assert.match(html,/Общая статистика/);
'''.replace('FUNCTIONS', functions)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_statistics_cards_render_objects_sections_and_legend(self):
        source = (ASSETS / 'app.js').read_text()
        functions = source[source.index('function invalidateStatistics('):source.index('function overviewPage(')]
        result = subprocess.run(['node', '-e', r'''
const assert=require('node:assert/strict');
let statisticsData=null;
const esc=v=>String(v??''),icon=n=>'<svg data-icon="'+n+'"></svg>';
FUNCTIONS
statisticsData=null;
assert.match(statisticsSectionHtml(),/data-astryx-loading/);
statisticsData={objects:[],failed:true};
assert.match(statisticsSectionHtml(),/Статистику загрузить не удалось/);
statisticsData={objects:[]};
assert.match(statisticsSectionHtml(),/Объектов пока нет/);
statisticsData={objects:[
 {object_id:7,name:'Полное наименование объекта',display_name:'Рабочее название',sections:[
  {project_id:11,section_code:'ЭОМ',name:'Электромонтажные работы',sets_count:2,percent:50},
  {project_id:12,section_code:'',name:'Пусконаладка',sets_count:0,percent:0}],percent:25},
 {object_id:8,name:'Объект без разделов',display_name:null,sections:[],percent:0}]};
const html=statisticsSectionHtml();
assert.match(html,/Общая статистика/);
assert.match(html,/data-open-object="7"/);
assert.match(html,/Рабочее название/);
assert.doesNotMatch(html,/Полное наименование объекта/);
assert.match(html,/width:25%/);
assert.match(html,/width:0%/);
assert.match(html,/<span>ЭОМ<\/span><\/span><span class="stat-legend-value">50%</);
assert.match(html,/<span>Пусконаладка<\/span><\/span><span class="stat-legend-value">0%</);
assert.match(html,/stat-card-value">25%/);
assert.match(html,/Объект без разделов/);
assert.match(html,/Разделы РД ещё не добавлены/);
assert.doesNotMatch(html,/вопрос/);
'''.replace('FUNCTIONS', functions)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()