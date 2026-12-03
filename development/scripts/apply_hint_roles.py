"""Заполняет default по подсказкам и ближайшему тексту бланка."""
from __future__ import annotations
import json, re, sys
from pathlib import Path
from docx import Document
from docx.oxml.ns import qn
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
ROLES = [
    ('строительный контроль застройщика', 'customer_control'),
    ('строительного контроля застройщика', 'customer_control'),
    ('строительный контроль', 'builder_control'),
    ('строительного контроля', 'builder_control'),
    ('технический заказчик', 'customer'),
    ('технического заказчика', 'customer'),
    ('застройщик', 'customer'),
    ('застройщика', 'customer'),
    ('лицо, осуществляющее строительство', 'builder'),
    ('лица, осуществляющего строительство', 'builder'),
    ('генподрядчик', 'builder'),
    ('исполнитель работ', 'work_performer'),
    ('выполнившего работы', 'work_performer'),
    ('проектировщик', 'designer'),
    ('проектной документации', 'designer'),
]
HINTS = {
    'position_fio': ('должность', 'ф.и.о', 'фамилия'),
    'fio': ('ф.и.о', 'фамилия', 'имя, отчество'),
    'org': ('наименование организации', 'полное и (или) сокращенное', 'юридического лица'),
    'ogrn': ('огрн',), 'inn': ('инн',), 'sro': ('саморегулируем', 'сро'),
}


def text_of(document):
    result = []
    body = document.element.body
    for child in body.iterchildren():
        if child.tag == qn('w:p'):
            result.append(''.join(node.text or '' for node in child.iter(qn('w:t'))))
        elif child.tag == qn('w:tbl'):
            for row in child.findall(qn('w:tr')):
                cells = [' '.join(''.join(t.text or '' for t in p.iter(qn('w:t')))
                                  for p in cell.findall(qn('w:p')))
                         for cell in row.findall(qn('w:tc'))]
                result.append(' | '.join(cells))
    return result


def xlsx_texts(path):
    book = load_workbook(path, data_only=True); sheet = book.active
    rows = [[str(cell.value) if cell.value is not None else '' for cell in row]
            for row in sheet.iter_rows()]
    return [' | '.join(row) for row in rows]


def context_for(texts, marker, before=4):
    for index, text in enumerate(texts):
        if marker in text:
            return ' '.join(texts[max(0, index - before):index + 1])
    return ''


def role_in(text):
    low = text.lower()
    for word, role in ROLES:
        if word in low:
            return role
    return None


def expression(hint, role):
    low = hint.lower()
    if not role:
        return ''
    if any(word in low for word in ('должность',)) and any(word in low for word in ('ф.и.о', 'фамилия')):
        return f'{{{{ $db.signatories.{role}.position }}}} {{{{ $db.signatories.{role}.fio }}}}'
    if any(word in low for word in ('ф.и.о', 'фамилия', 'имя, отчество')):
        return f'{{{{ $db.signatories.{role}.fio }}}}'
    if any(word in low for word in ('огрн',)):
        return f'{{{{ $db.organizations.{role}.ogrn }}}}'
    if any(word in low for word in ('инн',)):
        return f'{{{{ $db.organizations.{role}.inn }}}}'
    if any(word in low for word in ('саморегулируем', 'сро')):
        return f'{{{{ $db.organizations.{role}.sro_info }}}}'
    if any(word in low for word in ('наименование организации', 'полное и (или) сокращенное', 'юридического лица')):
        return f'{{{{ $db.organizations.{role}.full_name }}}}'
    return ''


def main():
    path = ROOT / 'app/templates/templates.json'
    data = json.loads(path.read_text())
    matched = 0
    for entry in data['templates']:
        file = ROOT / 'app/templates' / entry['filename']
        if not file.is_file(): continue
        if file.suffix == '.docx':
            texts = text_of(Document(file))
        else:
            texts = xlsx_texts(file)
        for key, field in entry['fields'].items():
            if field.get('default') or not field.get('hint'): continue
            context = context_for(texts, key)
            role = role_in(context + ' ' + field['hint'])
            value = expression(field['hint'], role)
            if value:
                field['default'] = value
                matched += 1
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    print('matched', matched)


if __name__ == '__main__': main()
