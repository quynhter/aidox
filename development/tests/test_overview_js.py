"""Счётчик вопросов комплекта на странице «Обзор» согласуется с числом."""
from pathlib import Path
import shutil
import subprocess
import unittest

ASSETS = Path(__file__).parents[2] / 'app/itd/web_assets'


@unittest.skipUnless(shutil.which('node'), 'Нужен Node')
class OverviewCounterTests(unittest.TestCase):
    def test_question_counter_uses_russian_plural_forms(self):
        source = (ASSETS / 'app.js').read_text()
        start = source.index('function pluralRu(')
        helper = source[start:source.index('\n}', start) + 2]
        functions = helper + '\n' + source[source.index('function overviewPage('):source.index('const editorWindow=')]
        result = subprocess.run(['node', '-e', r'''
const assert=require('node:assert/strict');
const state={object:{id:1,name:'Объект'},projects:[{id:1}]};
const pdata={workflow:{matrix:{set:{name:'Комплект'},stats:{percent:50,complete:1,in_work:1,missing:1}}},check:{findings:[{code:'requirement_missing'}]}};
const esc=v=>String(v??''),icon=()=>'',title=(a,b)=>'<h1>'+a+'</h1>',projectSelector=()=>'',overviewSummaryHtml=()=>'';
FUNCTIONS
assert.match(overviewPage(),/1 вопрос</);
assert.doesNotMatch(overviewPage(),/1 вопросов/);
pdata.check.findings=[{code:'requirement_missing'},{code:'requirement_missing'}];
assert.match(overviewPage(),/2 вопроса</);
pdata.check.findings=Array.from({length:5},()=>({code:'requirement_missing'}));
assert.match(overviewPage(),/5 вопросов</);
pdata.check.findings=[];
assert.match(overviewPage(),/Нет вопросов/);
'''.replace('FUNCTIONS', functions)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
