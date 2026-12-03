"""Перенос уже зарегистрированных простых шаблонов в templates.json.

Берёт активные DOCX из рабочей БД, у которых метки уже простые (без точек),
переименовывает файл по шифру книги «Формы ИД», приводит оформление к общему
виду и дописывает записи в app/templates/templates.json. Рабочая БД только
читается. Старые файлы не удаляются.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'development' / 'scripts'))
from import_templates import normalize_docx, set_run_font  # noqa: E402

TEMPLATES = ROOT / 'app' / 'templates'
FORM_CODES = {
    'И 1.13-07': 'И_1.13-07',
    'СП 77.13330.2016': 'СП_77.13330.2016',
    'Приказ Минстроя №344_пр': '344_пр',
}
GROUP_NAMES = {'Приказ Минстроя №344_пр': 'Приказ Минстроя №344/пр'}

MILESTONE = {
    'МИНСТРОЙ_344_АОГРО': '344_пр_1',
    'МИНСТРОЙ_344_АРООКС': '344_пр_2',
    'МИНСТРОЙ_344_АОСР': '344_пр_3',
    'МИНСТРОЙ_344_АООК': '344_пр_4',
    'МИНСТРОЙ_344_АОУСИТО': '344_пр_5',
}


def excel_code(original: str, form_set: str) -> str:
    stem = original.removesuffix('.docx')
    if stem in MILESTONE:
        return MILESTONE[stem]
    if stem.startswith('И_1_13_07_'):
        return 'И_1.13-07_' + stem.rsplit('_', 1)[-1].lstrip('0')
    if stem.startswith('СП_77_А_'):
        return 'СП_77.13330.2016_А.' + stem.rsplit('_', 1)[-1]
    return stem


def simple_key(key: str, fields: list[dict]) -> str:
    if key.startswith('field_'):
        try:
            key = bytes.fromhex(key[6:]).decode()
        except ValueError:
            pass
    key = key.removeprefix('document.').removeprefix('form.')
    key = key.replace('.', '_')
    key = re.sub(r'[^A-Za-z_0-9]', '_', key)
    if not re.match(r'[A-Za-z_]', key):
        key = 'field_' + key
    existing = {field['key'] for field in fields}
    candidate, index = key, 2
    while candidate in existing:
        candidate = f'{key}_{index}'
        index += 1
    return candidate


def replace_in_document(document, mapping: dict[str, str]):
    if not mapping:
        return
    ordered = sorted(mapping, key=len, reverse=True)

    def apply(text: str) -> str:
        for index, old in enumerate(ordered):
            text = text.replace(old, f'\x00{index}\x00')
        for index, old in enumerate(ordered):
            text = text.replace(f'\x00{index}\x00', mapping[old])
        return text

    def rewrite(paragraph):
        changed = False
        for run in paragraph.runs:
            if any(old in run.text for old in ordered):
                run.text = apply(run.text)
                changed = True
        if not changed and any(old in paragraph.text for old in ordered):
            text = apply(paragraph.text)
            if paragraph.runs:
                paragraph.runs[0].text = text
                for run in paragraph.runs[1:]:
                    run.text = ''
            else:
                paragraph.add_run(text)

    for paragraph in document.paragraphs:
        rewrite(paragraph)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    rewrite(paragraph)


def marker_map(text: str, fields: dict) -> dict[str, str]:
    tables = {key for key, field in fields.items() if field['kind'] == 'table'}
    keys = set(fields)
    mapping = {}
    for marker in set(re.findall(r'\{\{([^}]+)\}\}', text)):
        path = marker.strip()
        prefix, _, last = path.rpartition('.')
        if not prefix:
            continue
        if prefix in tables:
            mapping[path] = last
        elif last in keys:
            mapping[path] = last
        elif path.replace('.', '_') in keys:
            mapping[path] = path.replace('.', '_')
        else:
            mapping[path] = path.replace('.', '_')
    return mapping


def ensure_fonts(document):
    for paragraph in document.paragraphs:
        for run in paragraph.runs:
            set_run_font(run)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        set_run_font(run)
    for section in document.sections:
        for paragraph in section.header.paragraphs:
            for run in paragraph.runs:
                set_run_font(run)
        for paragraph in section.footer.paragraphs:
            for run in paragraph.runs:
                set_run_font(run)


def prepare_tables(document, fields: dict):
    """Явные циклы для таблиц: {{ table.col }} -> {%tr for item in table %}..."""
    import copy
    from docx.oxml.ns import qn
    for key, field in fields.items():
        if field['kind'] != 'table':
            continue
        for table in document.tables:
            rows = [row for row in table.rows
                    if any(f'{key}.' in cell.text for cell in row.cells)]
            if not rows:
                continue
            for row in table.rows:
                for cell in row.cells:
                    for paragraph in cell.paragraphs:
                        for run in paragraph.runs:
                            run.text = run.text.replace(f'{key}.', 'item.')
                            for column in field.get('fields', {}):
                                run.text = run.text.replace('{{ ' + column + ' }}',
                                                            '{{ item.' + column + ' }}')
            if any(f'{{%tr for item in {key} %}}' in cell.text
                   for row in table.rows for cell in row.cells):
                continue
            first, last = rows[0], rows[-1]
            end = copy.deepcopy(last._tr)
            last._tr.addnext(end)
            begin = copy.deepcopy(first._tr)
            first._tr.addprevious(begin)
            for row in (begin, end):
                cells = row.findall(qn('w:tc'))
                for cell in cells:
                    for paragraph in cell.findall(qn('w:p')):
                        for node in paragraph.findall(qn('w:r')):
                            for text in node.findall(qn('w:t')):
                                text.text = ''
                tag = f'{{%tr for item in {key} %}}' if row is begin else '{%tr endfor %}'
                cell = cells[0]
                paragraph = cell.find(qn('w:p'))
                run = paragraph.makeelement(qn('w:r'), {})
                text = paragraph.makeelement(qn('w:t'), {})
                text.text = tag
                run.append(text)
                paragraph.append(run)


def convert_fields(fields: list[dict]) -> dict:
    result = {}
    for field in fields:
        key = simple_key(field['key'], list(result.values()))
        item = {'key': key, 'label': field.get('label') or key.replace('_', ' ').capitalize(),
                'kind': field.get('kind', 'literal'), 'format': field.get('format'),
                'default': ''}
        kind = item['kind']
        source = field.get('source') or ''
        if kind == 'literal' and source:
            item['kind'] = 'reference'
            item['default'] = f'{{{{ $db.{source} }}}}'
        elif kind == 'reference':
            item['default'] = f'{{{{ $db.{source} }}}}' if source else ''
        elif kind == 'literal':
            value = field.get('value')
            if isinstance(value, str) and '{{' in value:
                item['kind'] = 'reference'
                item['default'] = value
            else:
                item['default'] = '' if value in (None, '') else str(value)
        elif kind == 'signatory':
            item['role'] = field.get('role')
            item['presentation'] = field.get('presentation') or 'fio'
            item['default'] = None
        elif kind == 'table':
            item['fields'] = convert_fields(field.get('fields', []))
        result[key] = item
    return result


def with_other_persons(fields: dict) -> dict:
    for number in (1, 2, 3):
        fields.setdefault(f'other_person_{number}', {
            'key': f'other_person_{number}', 'label': f'Иное лицо {number}',
            'kind': 'literal', 'format': None, 'default': ''})
    return fields


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', type=Path, default=ROOT / 'db' / 'itd.db')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--refresh', action='store_true')
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args()
    connection = sqlite3.connect(f'file:{args.db}?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    rows = connection.execute("""SELECT t.code,t.form_set,t.original_name,d.name,d.fields
        FROM document_templates t JOIN document_types d USING(code)
        WHERE t.deleted=0 ORDER BY t.form_set,t.original_name""").fetchall()
    existing = {}
    catalog = TEMPLATES / 'templates.json'
    if catalog.exists():
        existing = {item['code']: item for item in json.loads(catalog.read_text(encoding='utf-8'))['templates']}
    added = []
    for row in rows:
        code = excel_code(row['original_name'], row['form_set'])
        if args.refresh and code in existing and not code.startswith('СП_77.13330.2016_А.'):
            existing[code]['fields'] = with_other_persons(convert_fields(json.loads(row['fields'])))
            existing[code]['group'] = GROUP_NAMES.get(row['form_set'], row['form_set'])
            continue
        if code in existing and not args.force:
            continue
        if code.startswith('СП_77.13330.2016_А.') and code in existing:
            continue
        source = TEMPLATES / (row['code'] + '.docx')
        if not source.is_file():
            continue
        target = TEMPLATES / (code + '.docx')
        fields = with_other_persons(convert_fields(json.loads(row['fields'])))
        if not args.dry_run:
            normalize_docx(source, target, participants='журнал' not in row['name'].lower(), code=code)
            from docx import Document
            document = Document(target)
            prepare_tables(document, fields)
            import zipfile
            with zipfile.ZipFile(target) as archive:
                text = archive.read('word/document.xml').decode('utf-8', 'ignore')
            replace_in_document(document, marker_map(text, fields))
            ensure_fonts(document)
            document.save(target)
            existing[code] = {
                'filename': target.name, 'code': code, 'title': row['name'],
                'group': GROUP_NAMES.get(row['form_set'], row['form_set']), 'status': 'active', 'valid_from': None, 'priority': 0,
                'fields': fields,
            }
        added.append(code)
    if not args.dry_run:
        data = json.loads(catalog.read_text(encoding='utf-8')) if catalog.exists() else {
            'format': 1, 'description': 'Единый каталог шаблонов ИД.', 'templates': []}
        data['templates'] = [existing[key] for key in sorted(existing)]
        catalog.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'added': added, 'count': len(added)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
