"""Черновая разметка XLSX-бланка: подписи-заглушки в скобках -> поля."""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]


def mark(source: Path, target: Path, code: str, title: str):
    book = load_workbook(source)
    sheet = book.active
    fields = {}
    number = 0
    for row in sheet.iter_rows():
        for cell in row:
            value = cell.value
            if not isinstance(value, str):
                continue
            text = value.strip()
            if text == '№' and cell.column < sheet.max_column:
                number += 1
                key = f'field_{number}'
                cell.value = '{{ ' + key + ' }}'
                fields[key] = {'key': key, 'label': 'Номер документа', 'kind': 'literal',
                               'format': None, 'default': ''}
            elif text.startswith('(') and len(text) > 8:
                number += 1
                key = f'field_{number}'
                label = re.sub(r'^\(|\)$', '', text).strip(' .,;')[:120] or f'Поле {number}'
                cell.value = '{{ ' + key + ' }}'
                fields[key] = {'key': key, 'label': label, 'kind': 'literal',
                               'format': None, 'default': label}
            elif re.fullmatch(r'_{4,}', text):
                number += 1
                key = f'field_{number}'
                cell.value = '{{ ' + key + ' }}'
                fields[key] = {'key': key, 'label': f'Поле {number}', 'kind': 'literal',
                               'format': None, 'default': ''}
    book.save(target)
    return fields


def main():
    source, code, title = sys.argv[1:4]
    group = sys.argv[4] if len(sys.argv) > 4 else ''
    target = ROOT / 'app/templates' / (code + '.xlsx')
    fields = mark(Path(source), target, code, title)
    p = ROOT / 'app/templates/templates.json'
    data = json.loads(p.read_text())
    data['templates'] = [t for t in data['templates'] if t['code'] != code]
    data['templates'].append({'filename': target.name, 'code': code, 'title': title,
                              'group': group, 'status': 'active', 'valid_from': None,
                              'priority': 0, 'fields': fields})
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    print(len(fields))


if __name__ == '__main__':
    main()
