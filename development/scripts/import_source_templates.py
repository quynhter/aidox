"""Перенос исходных DOCX с точечными метками в templates.json (без БД).

Скрипт берёт документы из папки исходников, заменяет пути на простые ключи,
добавляет циклы таблиц, приводит оформление и дописывает записи в каталог.
Подписи полей — из LABELS или человекочитаемого ключа; спорные места требуют
последующей проверки.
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
from import_templates import normalize_docx  # noqa: E402
from itd.custom_templates import inspect_doc  # noqa: E402

LABELS = {
    'builder_org': 'Строительная организация',
    'object_name': 'Наименование объекта',
    'object_address': 'Адрес объекта',
    'project_code': 'Шифр проекта',
    'customer_control_rep': 'Представитель застройщика (технического заказчика)',
    'builder_control_rep': 'Представитель лица, осуществляющего строительство, по строительному контролю',
    'work_performer_rep': 'Представитель лица, выполнившего работы',
    'certificate_voltage_number': 'Номер акта освидетельствования',
    'certificate_number_fibre': 'Акт освидетельствования и приёмки траншеи',
    'certificate_number_fibre_2': 'Акт освидетельствования арматурного каркаса',
    'number_fibre': 'Номер захватки (бареты)',
    'voltage_elevation_work': 'Отметка начала работ',
    'voltage_elevation': 'Отметка начала работ',
    'depth_work': 'Глубина траншеи, м',
    'voltage_depth': 'Глубина, м',
    'voltage_fibre': 'Заполнение траншеи бетоном',
    'concrete_class': 'Класс бетона',
    'voltage_concrete_class': 'Класс бетона',
    'dimensions': 'Размеры захватки (бареты), м',
    'dimensions_depth': 'Размеры и глубина, м',
    'dimensions_diameter_length': 'Размеры сваи (диаметр, длина), м',
    'representatives_builder_control_details': 'Представитель строительного контроля',
    'representatives_work_performer_details': 'Представитель исполнителя работ',
    'certificate_quality_documents_concrete': 'Документы качества на бетон',
    'certificate_voltage_number_2': 'Номер акта освидетельствования',
    'elevation': 'Отметка',
    'elevation_2': 'Отметка',
    'elevation_system_fibre': 'Отметка',
    'power_coating': 'Мощность покрытия',
    'deviations': 'Отклонения',
    'duration_method_fibre': 'Продолжительность и метод',
    'location_fibre': 'Расположение',
    'structure_work_fibre': 'Конструкция работ',
    'concrete_date_fibre': 'Дата бетонирования',
    'duration': 'Продолжительность',
    'concrete_date_duration': 'Дата и продолжительность бетонирования',
    'concrete_date_duration_2': 'Дата и продолжительность бетонирования',
    'concrete_structure_date': 'Дата бетонирования конструкции',
    'voltage_elevation_2': 'Отметка',
    'voltage_diameter_depth': 'Диаметр и глубина, м',
    'deviations_voltage': 'Отклонения',
    'voltage_duration_method': 'Продолжительность и метод',
    'voltage_welding_fibre': 'Сварка',
    'certificate_number_fibre_2': 'Акт освидетельствования арматурного каркаса',
}
ROLES = {'customer_control': 'Представитель застройщика', 'builder_control': 'Строительный контроль',
         'work_performer': 'Исполнитель работ', 'builder': 'Лицо, осуществляющее строительство',
         'customer': 'Заказчик', 'designer': 'Проектировщик', 'ppr_designer': 'Разработчик ППР'}


def simple(path: str) -> str:
    if path.startswith('form.'):
        return path[5:]
    if path.startswith('object.'):
        return 'object_' + path[7:]
    if path.startswith('organisations.'):
        _, role, attr = path.split('.', 2)
        return role + ('_org' if attr == 'full_name' else '_' + attr)
    if path.startswith('representatives.'):
        _, role, attr = path.split('.', 2)
        return role + ('_rep' if attr == 'details' else '_' + attr)
    if path.startswith('project.documentation.'):
        return path.rsplit('.', 1)[-1]
    if path.startswith('project.'):
        return 'project_' + path[8:]
    if path.startswith('item.'):
        return path[5:]
    return path.replace('.', '_')


TOKENS = {
    'act': 'акт', 'certificate': 'свидетельство', 'number': 'номер', 'date': 'дата',
    'work': 'работы', 'start': 'начало', 'end': 'окончание', 'object': 'объект',
    'project': 'проект', 'documentation': 'документация', 'pressure': 'давление',
    'test': 'испытание', 'result': 'результат', 'conclusion': 'заключение',
    'quality': 'качество', 'document': 'документ', 'material': 'материал',
    'equipment': 'оборудование', 'pipe': 'трубопровод', 'pipeline': 'трубопровод',
    'weld': 'сварка', 'welding': 'сварка', 'joint': 'соединение', 'insulation': 'изоляция',
    'coating': 'покрытие', 'concrete': 'бетон', 'reinforcement': 'арматура',
    'formwork': 'опалубка', 'temperature': 'температура', 'density': 'плотность',
    'depth': 'глубина', 'length': 'длина', 'width': 'ширина', 'height': 'высота',
    'diameter': 'диаметр', 'volume': 'объём', 'mass': 'масса', 'mark': 'марка',
    'type': 'тип', 'name': 'наименование', 'address': 'адрес', 'position': 'должность',
    'fio': 'Ф.И.О.', 'signature': 'подпись', 'representative': 'представитель',
    'organization': 'организация', 'organisation': 'организация', 'customer': 'заказчик',
    'builder': 'лицо, осуществляющее строительство', 'installer': 'монтажная организация',
    'designer': 'проектная организация', 'control': 'контроль', 'supervision': 'надзор',
    'commission': 'комиссия', 'permission': 'разрешение', 'passport': 'паспорт',
    'scheme': 'схема', 'drawing': 'чертёж', 'location': 'расположение',
    'duration': 'продолжительность', 'elevation': 'отметка', 'deviation': 'отклонение',
    'deviations': 'отклонения', 'area': 'площадь', 'section': 'сечение',
}


def label(key: str) -> str:
    if key in LABELS:
        return LABELS[key]
    words = [TOKENS.get(part, part) for part in key.split('_') if part]
    return ' '.join(words).strip().capitalize() or key


def replace_markers(document, mapping):
    ordered = sorted(mapping, key=len, reverse=True)

    def apply(text):
        for index, old in enumerate(ordered):
            text = text.replace(old, f'\x00{index}\x00')
        for index, old in enumerate(ordered):
            text = text.replace(f'\x00{index}\x00', mapping[old])
        return text

    def rewrite(paragraph):
        changed = False
        for run in paragraph.runs:
            if any(old in run.text for old in ordered):
                run.text = apply(run.text); changed = True
        if not changed and any(old in paragraph.text for old in ordered):
            text = apply(paragraph.text)
            if paragraph.runs:
                paragraph.runs[0].text = text
                for run in paragraph.runs[1:]: run.text = ''
            else: paragraph.add_run(text)

    for paragraph in document.paragraphs: rewrite(paragraph)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs: rewrite(paragraph)


def wrap_tables(document, mapping):
    if any('{%tr' in paragraph.text for paragraph in document.paragraphs):
        return
    for table in document.tables:
        indexed = [(index, row) for index, row in enumerate(table.rows)
                   if any('{{' in cell.text for cell in row.cells)]
        if not indexed:
            continue
        group = [indexed[0]]
        for item in indexed[1:]:
            if item[0] == group[-1][0] + 1:
                group.append(item)
            else:
                break
        first = group[0][1]
        prefix = None
        for cell in first.cells:
            match = re.search(r'{{\s*([A-Za-z_][\w]*)\.[\w.]+', cell.text)
            if match:
                prefix = match.group(1)
                break
        if not prefix or not prefix.startswith('form.'):
            continue
        if any(f'{{%tr for item in {prefix} %}}' in c.text for r in table.rows for c in r.cells):
            continue
        end_row = copy.deepcopy(group[-1][1]._tr)
        group[-1][1]._tr.addnext(end_row)
        begin_row = copy.deepcopy(first._tr)
        first._tr.addprevious(begin_row)
        for row, tag in ((begin_row, f'{{%tr for item in {prefix} %}}'), (end_row, '{%tr endfor %}')):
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



def rewrite_split_dates(document):
    """Заменяет три метки дня/месяца/года одной датой; возвращает ключи дат."""
    date_keys = set()
    pattern = re.compile(r'["«]?\s*\{\{\s*([\w.]+)\.day\s*\}\}\s*["»]?\s*'
                         r'\{\{\s*\1\.month\s*\}\}\s*'
                         r'(?:20)?\{\{\s*\1\.year\s*\}\}\s*(?:г\.?)?')
    dotted = re.compile(r'\{\{\s*([\w.]+)\.day\s*\}\}\.\s*'
                        r'\{\{\s*\1\.month\s*\}\}\.\s*'
                        r'\{\{\s*\1\.year\s*\}\}')

    bare = re.compile(r'["«]?\s*\{\{\s*day\s*\}\}\s*["»]?\s*'
                      r'\{\{\s*month\s*\}\}\s*(?:20)?\{\{\s*year\s*\}\}\s*(?:г\.?)?')

    def rewrite(paragraph):
        text = paragraph.text
        new = pattern.sub(lambda m: '{{ ' + simple(m.group(1)) + ' }}', text)
        new = dotted.sub(lambda m: '{{ ' + simple(m.group(1)) + ' }}', new)
        if bare.search(new):
            date_keys.add('date')
            new = bare.sub('{{ date }}', new)
        if new != text:
            for match in pattern.finditer(text):
                date_keys.add(simple(match.group(1)))
            for match in dotted.finditer(text):
                date_keys.add(simple(match.group(1)))
            if paragraph.runs:
                paragraph.runs[0].text = new
                for run in paragraph.runs[1:]:
                    run.text = ''
            else:
                paragraph.add_run(new)

    for paragraph in document.paragraphs:
        rewrite(paragraph)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    rewrite(paragraph)
    return date_keys


def loop_sources(document):
    text = '\n'.join(paragraph.text for paragraph in document.paragraphs)
    text += '\n'.join(cell.text for table in document.tables
                       for row in table.rows for cell in row.cells)
    return {match.group(1) for match in re.finditer(r'{%\s*(?:tr|p)\s+for\s+item\s+in\s+([\w.]+)\s*%}', text)}

def convert(source: Path, target: Path, code: str, title: str):
    normalize_docx(source, target, participants='журнал' not in title.lower(), code=code)
    document = Document(target)
    all_text = '\n'.join(p.text for p in document.paragraphs)
    all_text += '\n'.join(c.text for t in document.tables for r in t.rows for c in r.cells)
    if '{% if' in all_text or '{%if' in all_text:
        raise ValueError('условные поля требуют ручной разметки')
    date_keys = rewrite_split_dates(document)
    loops = loop_sources(document)
    import zipfile
    with zipfile.ZipFile(target) as archive:
        xml = archive.read('word/document.xml').decode('utf-8', 'ignore')
    tags = re.findall(r'{{.*?}}|{%.*?%}', ''.join(re.findall(r'<w:t[^>]*>(.*?)</w:t>', xml, re.S)))
    paths = {t[2:-2].strip() for t in tags if t.startswith('{{')}
    mapping = {}
    for path in paths:
        if path == 'serial_number':
            continue
        for loop in loops:
            if path.startswith(loop + '.'):
                mapping[path] = 'item.' + path[len(loop) + 1:]
                break
        else:
            mapping[path] = simple(path)
            if '.' in path and path.rpartition('.')[0].startswith('form.'):
                mapping[path] = path.rsplit('.', 1)[-1]
    for loop in loops:
        mapping[loop] = simple(loop)
    wrap_tables(document, mapping)
    replace_markers(document, mapping)
    document.save(target)
    with zipfile.ZipFile(target) as archive:
        text = archive.read('word/document.xml').decode('utf-8', 'ignore')
    if re.search(r'\.(day|month|year)\s*\}\}', text):
        raise ValueError('остались раздельные даты')
    detected = inspect_doc(target.read_bytes())
    fields = {}
    for field in detected:
        key = field['key']
        if key == 'serial_number':
            continue
        original = next((path for path, new in mapping.items() if new == key), None)
        kind = field['kind']
        if kind == 'table':
            columns = {}
            for column in field.get('fields', []):
                columns[column['key']] = {'key': column['key'], 'label': label(column['key']),
                                           'kind': 'literal', 'format': None, 'default': ''}
            fields[key] = {'key': key, 'label': label(key), 'kind': 'table', 'format': None,
                           'default': '', 'fields': columns}
        else:
            reference = original and original.split('.')[0] in {'object', 'organisations', 'representatives', 'project'}
            fields[key] = {'key': key, 'label': label(key), 'kind': 'reference' if reference else 'literal',
                           'format': 'date_ru' if key in date_keys else None,
                           'default': f'{{{{ $db.{original} }}}}' if reference else ''}
    import zipfile as _zip
    with _zip.ZipFile(target) as archive:
        text = archive.read('word/document.xml').decode('utf-8', 'ignore')
    for marker in re.findall(r'\{\{([^}]+)\}\}', ''.join(re.findall(r'<w:t[^>]*>(.*?)</w:t>', text, re.S))):
        raw = marker.strip()
        if raw == 'serial_number' or raw.startswith('item.'):
            continue
        key = simple(raw)
        key = re.sub(r'[^A-Za-z_0-9]', '_', key)
        if key not in fields and re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', key):
            fields[key] = {'key': key, 'label': label(key), 'kind': 'literal',
                           'format': 'date_ru' if key in date_keys else None, 'default': ''}
    for number in (1, 2, 3):
        fields.setdefault(f'other_person_{number}', {
            'key': f'other_person_{number}', 'label': f'Иное лицо {number}',
            'kind': 'literal', 'format': None, 'default': ''})
    return fields


def main():
    import argparse
    import openpyxl
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--excel', required=True, type=Path)
    parser.add_argument('--codes', required=True, help='шифры через запятую')
    args = parser.parse_args()
    catalog_path = ROOT / 'app/templates/templates.json'
    data = json.loads(catalog_path.read_text())
    by_code = {item['code']: item for item in data['templates']}
    report = json.loads((ROOT / 'development/templates-import-report.json').read_text())
    sources = {item['code']: Path(item['source']) for item in report['imported']}
    book = openpyxl.load_workbook(args.excel, data_only=True)
    docs = {str(row[3]).strip(): (str(row[0]).strip(), str(row[1]).strip())
            for row in book['Документы'].iter_rows(min_row=2, values_only=True) if row[0]}
    ok, failed = [], []
    for code in [item.strip() for item in args.codes.split(',') if item.strip()]:
        source = sources[code]
        form, title = docs[code]
        target = ROOT / 'app/templates' / (code + '.docx')
        try:
            fields = convert(source, target, code, title)
            by_code[code] = {'filename': target.name, 'code': code, 'title': title,
                             'group': form, 'status': 'active', 'valid_from': None,
                             'priority': 0, 'fields': fields}
            ok.append(code)
        except Exception as error:  # noqa: BLE001 - отчёт важнее остановки
            target.unlink(missing_ok=True)
            failed.append((code, str(error)))
    data['templates'] = [by_code[key] for key in sorted(by_code)]
    catalog_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'ok': ok, 'failed': failed}, ensure_ascii=False))


if __name__ == '__main__':
    main()
