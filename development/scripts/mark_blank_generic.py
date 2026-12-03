"""Черновая разметка пустого бланка: таблицы -> циклы, пустые ячейки -> поля.

Ключи генерируются как table_N/cN, field_N, text_N; подписи берутся из ближайшего
заголовка. Результат требует вычитки, но позволяет заполнять бланк в интерфейсе.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'development' / 'scripts'))
from import_templates import normalize_docx, set_run_font  # noqa: E402
from itd.custom_templates import inspect_doc  # noqa: E402


def blank(text): return not text.strip()


def add_loop(table, header_rows, data_rows, field_key):
    first = data_rows[0]
    begin = copy.deepcopy(first._tr)
    first._tr.addprevious(begin)
    end = copy.deepcopy(first._tr)
    data_rows[-1]._tr.addnext(end)
    for row, tag in ((begin, f'{{%tr for item in {field_key} %}}'), (end, '{%tr endfor %}')):
        cells = row.findall(qn('w:tc'))
        for cell in cells:
            for paragraph in cell.findall(qn('w:p')):
                for node in paragraph.findall(qn('w:r')):
                    for text in node.findall(qn('w:t')):
                        text.text = ''
        paragraph = cells[0].find(qn('w:p'))
        run = paragraph.makeelement(qn('w:r'), {})
        text = paragraph.makeelement(qn('w:t'), {})
        text.text = tag
        run.append(text)
        paragraph.append(run)


def set_cell(cell, value):
    paragraph = cell.paragraphs[0]
    for run in paragraph.runs:
        run.text = ''
    if paragraph.runs:
        paragraph.runs[0].text = value
    else:
        paragraph.add_run(value)


def mark(source: Path, target: Path, code: str, title: str):
    normalize_docx(source, target, participants='журнал' not in title.lower(), code=code)
    document = Document(target)
    fields = {}
    table_no = 0
    for table in document.tables:
        rows = list(table.rows)
        if len(rows) < 2 or len(table.columns) < 1:
            continue
        header = [c.text.strip().replace('\n', ' ') for c in rows[0].cells]
        data = [r for r in rows[1:] if all(not c.text.strip() for c in r.cells)]
        if len(table.columns) >= 2 and data:
            table_no += 1
            key = f'table_{table_no}'
            columns = {}
            for index, cell in enumerate(data[0].cells, 1):
                column = f'c{index}'
                columns[column] = {'key': column, 'label': header[index - 1] or f'Колонка {index}',
                                   'kind': 'literal', 'format': None, 'default': ''}
                set_cell(cell, '{{ item.' + column + ' }}')
            add_loop(table, [rows[0]], data, key)
            fields[key] = {'key': key, 'label': f'Таблица {table_no}', 'kind': 'table',
                           'format': None, 'default': '', 'fields': columns}
        elif len(table.columns) == 1:
            table_no += 1
            key = f'field_{table_no}'
            for row in rows:
                if all(not c.text.strip() for c in row.cells):
                    set_cell(row.cells[0], '{{ ' + key + ' }}')
                    fields[key] = {'key': key, 'label': header[0] or f'Поле {table_no}',
                                   'kind': 'literal', 'format': None, 'default': header[0] or ''}
                    break
    text_no = 0
    for paragraph in document.paragraphs:
        if '____' in paragraph.text:
            text_no += 1
            key = f'text_{text_no}'
            new = re.sub(r'_{4,}', '{{ ' + key + ' }}', paragraph.text)
            if paragraph.runs:
                paragraph.runs[0].text = new
                for run in paragraph.runs[1:]:
                    run.text = ''
            else:
                paragraph.add_run(new)
            fields[key] = {'key': key, 'label': paragraph.text[:80] or f'Поле {text_no}',
                           'kind': 'literal', 'format': None, 'default': paragraph.text[:200] or ''}
    for paragraph in document.paragraphs:
        for run in paragraph.runs:
            set_run_font(run)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        set_run_font(run)
    document.save(target)
    for number in (1, 2, 3):
        fields.setdefault(f'other_person_{number}', {'key': f'other_person_{number}',
                          'label': f'Иное лицо {number}', 'kind': 'literal', 'format': None, 'default': ''})
    return fields


def main():
    source, target, code, title = sys.argv[1:5]
    group = sys.argv[5] if len(sys.argv) > 5 else 'Приказ Минстроя №1026/пр'
    priority = int(sys.argv[6]) if len(sys.argv) > 6 else 100
    fields = mark(Path(source), Path(target), code, title)
    p = ROOT / 'app/templates/templates.json'
    data = json.loads(p.read_text())
    data['templates'] = [t for t in data['templates'] if t['code'] != code]
    data['templates'].append({'filename': code + '.docx', 'code': code, 'title': title,
                              'group': group, 'status': 'active',
                              'valid_from': None, 'priority': priority, 'fields': fields})
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    print(len(fields))


if __name__ == '__main__':
    main()
