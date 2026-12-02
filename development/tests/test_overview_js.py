"""«Обзор» больше не показывает раздел «Комплекты ИТД» и счётчик вопросов."""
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
const esc=v=>String(v??''),icon=()=>'',title=(a,b)=>'<h1>'+a+'</h1>',projectSelector=()=>'',overviewSummaryHtml=()=>'';
FUNCTIONS
const html=overviewPage();
assert.doesNotMatch(html,/Комплекты ИТД/);
assert.doesNotMatch(html,/готовность активного набора/);
assert.doesNotMatch(html,/вопрос/);
assert.match(html,/Ежедневная работа/);
'''.replace('FUNCTIONS', functions)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
