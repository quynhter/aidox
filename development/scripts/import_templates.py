"""Перенос бланков в единый каталог app/templates/templates.json.

Скрипт читает книгу «Формы ИД.xlsx», находит исходный DOCX, приводит оформление
к общему виду (A4, поля 1,5/1,5/1,0/1,0 см, Times New Roman) и записывает
templates.json. Сам по себе он не регистрирует формы в рабочей БД и не удаляет
старые файлы: это отдельные согласованные действия.

Запуск (из корня проекта):
    PYTHONPATH=app development/.venv/bin/python development/scripts/import_templates.py \
        --excel "/path/Формы ИД.xlsx" \
        --source "/path/Работа с шаблонами/templates (новые)" \
        --only "СП 77.13330.2016:СП_77.13330.2016_А.1;СП_77.13330.2016_А.2;СП_77.13330.2016_А.3" --dry-run
"""
from __future__ import annotations

import argparse
import copy
import json
import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from itd.custom_templates import inspect_doc

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / 'app' / 'templates'
PARTICIPANTS_SAMPLE = ROOT / 'app' / 'templates' / 'TPL_78fda30820404c84a7d30f638cf704ab.docx'
FORMAT_VERSION = 1

# Поля, которые заполняются из карточки раздела или документа.
# Значение: (kind, default, format, role, presentation).
FIELD_DEFAULTS = {
    'СП_77.13330.2016_А.1': {
        'city': ('reference', '{{ $db.project.city }}', None, None, None),
        'date': ('reference', '{{ $db.act.date_signed }}', 'dd.MM.yyyy', None, None),
        'construction': ('reference', '{{ $db.organizations.customer.full_name }}', None, None, None),
        'construction_representative': ('reference', '{{ $db.signatories.customer.fio }}', None, None, None),
        'installer': ('reference', '{{ $db.organizations.installer.full_name }}', None, None, None),
        'installer_representative': ('reference', '{{ $db.signatories.installer.fio }}', None, None, None),
        'object': ('reference', '{{ $db.object.name }}', None, None, None),
        'project': ('reference', '{{ $db.organizations.designer.full_name }}', None, None, None),
        'project_cipher': ('reference', '{{ $db.project.code }}', None, None, None),
        'construction_representative_initials': ('signatory', None, None, 'customer', 'fio_short'),
        'installer_representative_initials': ('signatory', None, None, 'installer', 'fio_short'),
        'other_person_1': ('literal', '', None, None, None),
        'other_person_2': ('literal', '', None, None, None),
        'other_person_3': ('literal', '', None, None, None),
    },
    'СП_77.13330.2016_А.2': {
        'city': ('reference', '{{ $db.project.city }}', None, None, None),
        'date': ('reference', '{{ $db.act.date_signed }}', 'dd.MM.yyyy', None, None),
        'object': ('reference', '{{ $db.object.name }}', None, None, None),
        'general_contractor': ('reference', '{{ $db.organizations.builder.full_name }}', None, None, None),
        'general_contractor_representative': ('reference', '{{ $db.signatories.builder.fio }}', None, None, None),
        'installer': ('reference', '{{ $db.organizations.installer.full_name }}', None, None, None),
        'installer_representative': ('reference', '{{ $db.signatories.installer.fio }}', None, None, None),
        'customer_control': ('reference', '{{ $db.organizations.customer_control.full_name }}', None, None, None),
        'project': ('literal', '', None, None, None),
        'notes': ('literal', '', None, None, None),
        'attachments': ('literal', '', None, None, None),
        'general_contractor_representative_initials': ('signatory', None, None, 'builder', 'fio_short'),
        'installer_representative_initials': ('signatory', None, None, 'installer', 'fio_short'),
        'customer_representative_initials': ('signatory', None, None, 'customer_control', 'fio_short'),
        'other_person_1': ('literal', '', None, None, None),
        'other_person_2': ('literal', '', None, None, None),
        'other_person_3': ('literal', '', None, None, None),
    },
    'СП_77.13330.2016_А.3': {
        'city': ('reference', '{{ $db.project.city }}', None, None, None),
        'date': ('reference', '{{ $db.act.date_signed }}', 'dd.MM.yyyy', None, None),
        'customer': ('reference', '{{ $db.organizations.customer.full_name }}', None, None, None),
        'customer_representative': ('reference', '{{ $db.signatories.customer.fio }}', None, None, None),
        'installer': ('reference', '{{ $db.organizations.installer.full_name }}', None, None, None),
        'installer_representative': ('reference', '{{ $db.signatories.installer.fio }}', None, None, None),
        'project': ('literal', '', None, None, None),
        'location_fibre': ('literal', '', None, None, None),
        'specification_reference': ('literal', '', None, None, None),
        'customer_representative_initials': ('signatory', None, None, 'customer', 'fio_short'),
        'installer_representative_initials': ('signatory', None, None, 'installer', 'fio_short'),
        'other_person_1': ('literal', '', None, None, None),
        'other_person_2': ('literal', '', None, None, None),
        'other_person_3': ('literal', '', None, None, None),
    },
    'СП_77.13330.2016_А.4': {
        'date_made': ('literal', '', None, None, None),
    },
    'СП_77.13330.2016_А.5': {
        'city': ('reference', '{{ $db.project.city }}', None, None, None),
        'date': ('reference', '{{ $db.act.date_signed }}', 'dd.MM.yyyy', None, None),
        'construction': ('reference', '{{ $db.organizations.builder.full_name }}', None, None, None),
        'construction_representative': ('reference', '{{ $db.signatories.builder.fio }}', None, None, None),
        'installer': ('reference', '{{ $db.organizations.installer.full_name }}', None, None, None),
        'installer_representative': ('reference', '{{ $db.signatories.installer.fio }}', None, None, None),
        'work_start': ('literal', '', None, None, None),
        'work_end': ('literal', '', None, None, None),
        'other_person_1': ('literal', '', None, None, None),
        'other_person_2': ('literal', '', None, None, None),
        'other_person_3': ('literal', '', None, None, None),
    },
}

COLUMN_LABELS = {
    'serial_number': '№ п/п',
    'number_design_documentation_fibre': 'Номер чертежа',
    'quantity': 'Количество',
    'notes': 'Примечания',
    'type': 'Тип, марка',
    'value': 'Значение',
    'length': 'Длина ОК, м',
    'number_fibre': 'Номер ОВ',
    'passport_attenuation_fibre': 'Паспортное затухание, дБ',
    'input_power': 'Авх, дБ',
    'output_power': 'Авых, дБ',
    'attenuation': 'Затухание А, дБ',
    'attenuation_coefficient': 'Коэффициент затухания α, дБ/км',
    'inspection_date': 'Дата проверки',
}


def load_excel(path: Path):
    import openpyxl

    book = openpyxl.load_workbook(path, data_only=True)
    forms = []
    for row in book['Формы ИД'].iter_rows(min_row=2, values_only=True):
        if not row or not row[0]:
            continue
        forms.append({'name': str(row[0]).strip(), 'code': str(row[1]).strip(),
                      'description': str(row[2]).strip() if row[2] else ''})
    documents = []
    for row in book['Документы'].iter_rows(min_row=2, values_only=True):
        if not row or not row[0]:
            continue
        documents.append({
            'form': str(row[0]).strip(),
            'title': str(row[1]).strip(),
            'number': str(row[2]).strip() if row[2] else '',
            'code': str(row[3]).strip(),
        })
    return forms, documents


def status_of(description: str):
    """Статус и даты из описания формы; 1026/пр получает приоритет."""
    active = re.search(r'Действует с (\d{2}\.\d{2}\.\d{4})', description)
    archived = re.search(r'Действовал до (\d{2}\.\d{2}\.\d{4})', description)
    if active:
        return 'active', _iso(active.group(1))
    if archived:
        return 'archived', None
    return 'active', None


def _iso(value: str) -> str:
    day, month, year = value.split('.')
    return f'{year}-{month}-{day}'


SOURCE_ALIASES = {
    '344_пр_1': 'МИНСТРОЙ_344_АОГРО',
    '344_пр_2': 'МИНСТРОЙ_344_АРООКС',
    '344_пр_3': 'МИНСТРОЙ_344_АОСР',
    '344_пр_4': 'МИНСТРОЙ_344_АООК',
    '344_пр_5': 'МИНСТРОЙ_344_АОУСИТО',
}


def canon(value: str) -> str:
    value = re.sub(r'[^0-9a-zа-я]+', '_', value.lower()).strip('_')
    return '_'.join(part.lstrip('0') or '0' if part.isdigit() else part for part in value.split('_'))


def alias_for(code: str, title: str) -> str | None:
    if code in SOURCE_ALIASES:
        return SOURCE_ALIASES[code]
    if code == 'СП_77.13330.2016_А.19':
        lowered = title.lower()
        if 'муфт' in lowered:
            return 'СП_77_А_19_МУФТА'
        if 'измерен' in lowered:
            return 'СП_77_А_19_ИЗМЕРЕНИЯ'
        if 'участ' in lowered:
            return 'СП_77_А_19_УЧАСТОК'
    return None


def source_file(source: Path, form: dict, code: str, title: str = '') -> Path | None:
    """Находит DOCX по шифру документа среди папок комплекта."""
    alias = alias_for(code, title)
    if alias:
        for path in source.rglob(alias + '.docx'):
            if not path.name.startswith('~$'):
                return path
    direct = source / (code + '.docx')
    if direct.is_file():
        return direct
    folder_names = [form['name'], form['name'].replace('/', '_')]
    form_code = form['code']
    suffix = code[len(form_code) + 1:] if code.startswith(form_code + '_') else code
    wanted = canon(suffix)
    for name in folder_names:
        folder = source / name
        if not folder.is_dir():
            continue
        for path in folder.glob('*.docx'):
            if path.name.startswith('~$'):
                continue
            if canon(path.stem).endswith('_' + wanted):
                return path
    return None


def set_run_font(run, name='Times New Roman'):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn('w:rFonts'))
    if rfonts is None:
        rfonts = rpr.makeelement(qn('w:rFonts'), {})
        rpr.insert(0, rfonts)
    for attr in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
        rfonts.set(qn(attr), name)


MARKER_REPLACEMENTS = {
    'СП_77.13330.2016_А.4': {
        'form.drum_number': 'drum_number',
        'form.cable_type': 'cable_type',
        'form.quantity_fibre': 'quantity_fibre',
        'form.type': 'type',
        'form.number_organisation': 'number_organisation',
        'form.date': 'date_made',
        'form.fibre_measurements': 'measurements',
        'representatives.inspector.details': 'inspector',
        'item.power': 'item.input_power',
        'item.attenuation_date_test': 'item.attenuation',
        'item.attenuation': 'item.output_power',
        'item.value_2': 'item.inspection_date',
        'item.value': 'item.attenuation_coefficient',
    },
    'СП_77.13330.2016_А.5': {
        'organisations.construction_party.full_name': 'construction',
        'representatives.construction_party.details': 'construction_representative',
        'organisations.installer.full_name': 'installer',
        'representatives.installer.details': 'installer_representative',
        'project.documentation.object_and_project': 'object_and_project',
        'form.attachments_documentation': 'attachments_documentation',
        'form.attachments_voltage_equipment': 'attachments_voltage_equipment',
        'form.work_start.day': 'work_start',
        'form.work_start.month': 'work_start',
        'form.work_start.year': 'work_start',
        'form.work_end_2.day': 'work_end',
        'form.work_end_2.month': 'work_end',
        'form.work_end_2.year': 'work_end',
    },
}

PARAGRAPH_REWRITES = {
    'СП_77.13330.2016_А.5': [
        ('Монтажные работы начаты', 'Монтажные работы начаты «{{ work_start }}» г.'),
        ('и окончены', 'и окончены «{{ work_end }}» г.'),
    ],
}


def replace_markers(document, code: str):
    mapping = MARKER_REPLACEMENTS.get(code)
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
    for prefix, text in PARAGRAPH_REWRITES.get(code, []):
        for paragraph in document.paragraphs:
            if paragraph.text.strip().startswith(prefix):
                if paragraph.runs:
                    paragraph.runs[0].text = text
                    for run in paragraph.runs[1:]:
                        run.text = ''
                else:
                    paragraph.add_run(text)
                break


def normalize_docx(source: Path, target: Path, *, participants: bool, code: str = '') -> dict:
    document = Document(source)
    for section in document.sections:
        landscape = section.orientation == WD_ORIENT.LANDSCAPE
        section.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
        section.page_width = Cm(29.7 if landscape else 21.0)
        section.page_height = Cm(21.0 if landscape else 29.7)
        section.left_margin = Cm(1.5)
        section.right_margin = Cm(1.5)
        section.top_margin = Cm(1.0)
        section.bottom_margin = Cm(1.0)
    normal = document.styles['Normal']
    normal.font.name = 'Times New Roman'
    normal.font.size = Pt(12)
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn('w:rFonts'))
    if rfonts is None:
        rfonts = rpr.makeelement(qn('w:rFonts'), {})
        rpr.insert(0, rfonts)
    for attr in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
        rfonts.set(qn(attr), 'Times New Roman')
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
    replace_markers(document, code)
    inserted = False
    if participants and not any('Иные лица' in p.text for p in document.paragraphs):
        insert_participants(document)
        inserted = True
    target.parent.mkdir(parents=True, exist_ok=True)
    document.save(target)
    return {'participants_inserted': inserted}


def insert_participants(document):
    sample = Document(PARTICIPANTS_SAMPLE)
    body = sample.element.body
    start = next(i for i, paragraph in enumerate(sample.paragraphs) if 'Иные лица' in paragraph.text)
    elements = []
    for child in body.iterchildren():
        if child.tag == qn('w:p'):
            text = ''.join(node.text or '' for node in child.iter(qn('w:t')))
            if 'Иные лица' in text:
                elements = [child]
                continue
        if elements:
            if child.tag == qn('w:sectPr'):
                break
            elements.append(child)
    target_body = document.element.body
    sect = target_body.find(qn('w:sectPr'))
    for element in elements:
        target_body.insert(list(target_body).index(sect), copy.deepcopy(element))


def human_label(key: str) -> str:
    if key.startswith('other_person_'):
        return 'Иное лицо ' + key.rsplit('_', 1)[-1]
    if key in COLUMN_LABELS:
        return COLUMN_LABELS[key]
    return key.replace('_', ' ').strip().capitalize()


def build_fields(code: str, docx: Path, labels: dict[str, str]) -> dict:
    detected = inspect_doc(docx.read_bytes())
    fields = {}
    for item in detected:
        key = item['key']
        if key == 'serial_number':
            continue
        if item['kind'] == 'table':
            columns = {}
            for column in item.get('fields', []):
                column_key = column['key']
                columns[column_key] = {
                    'key': column_key,
                    'label': human_label(column_key),
                    'kind': 'reference' if column_key == 'serial_number' else 'literal',
                    'format': None,
                    'default': '{{ $db.row.number }}' if column_key == 'serial_number' else '',
                }
            fields[key] = {
                'key': key,
                'label': labels.get(key) or human_label(key),
                'kind': 'table',
                'format': None,
                'default': '',
                'fields': columns,
            }
            continue
        kind, default, fmt, role, presentation = FIELD_DEFAULTS.get(code, {}).get(
            key, ('literal', '', None, None, None))
        field = {
            'key': key,
            'label': labels.get(key) or human_label(key),
            'kind': kind,
            'format': fmt,
            'default': default,
        }
        if role:
            field['role'] = role
        if presentation:
            field['presentation'] = presentation
        if item['kind'] == 'table':
            field['fields'] = {}
        fields[key] = field
    return fields


def entry_for(document, form, target: Path):
    labels = {key: value for key, value in FORM_LABELS.get(document['code'], {}).items()}
    status, valid_from = status_of(form['description'])
    priority = 100 if document['code'].startswith('1026_пр') else 0
    return {
        'filename': target.name,
        'code': document['code'],
        'title': document['title'],
        'group': form['name'],
        'status': status,
        'valid_from': valid_from,
        'priority': priority,
        'fields': build_fields(document['code'], target, labels),
    }


# Подписи из поставки; новые бланки сохраняют те же ключи.
FORM_LABELS = {
    'СП_77.13330.2016_А.1': {
        'city': 'Город', 'date': 'Дата подписания', 'construction': 'Заказчик, генподрядчик',
        'construction_representative': 'Представитель заказчика, генподрядчика',
        'installer': 'Монтажная организация', 'installer_representative': 'Представитель монтажной организации',
        'object': 'Наименование объекта', 'project': 'Проектная организация', 'project_cipher': 'Шифр проекта',
        'construction_representative_initials': 'Рабочую документацию сдал',
        'installer_representative_initials': 'Рабочую документацию принял',
        'table_5': 'Переданы в производство работ',
    },
    'СП_77.13330.2016_А.2': {
        'city': 'Город', 'date': 'Дата подписания', 'object': 'Наименование объекта',
        'general_contractor': 'Генподрядчик', 'general_contractor_representative': 'Представитель генподрядчика',
        'installer': 'Монтажная организация', 'installer_representative': 'Представитель монтажной организации',
        'customer_control': 'Представитель технадзора заказчика',
        'project': 'Вид монтажных работ и номер проекта', 'notes': 'Особые замечания', 'attachments': 'Приложение',
        'general_contractor_representative_initials': 'Инициалы представителя генподрядчика',
        'installer_representative_initials': 'Инициалы представителя монтажной организации',
        'customer_representative_initials': 'Инициалы представителя заказчика',
    },
    'СП_77.13330.2016_А.3': {
        'city': 'Город', 'date': 'Дата подписания', 'customer': 'Заказчик',
        'customer_representative': 'Представитель заказчика', 'installer': 'Монтажная организация',
        'installer_representative': 'Представитель монтажной организации', 'project': 'Вид монтажных работ',
        'location_fibre': 'Конкретный объект монтажа', 'specification_reference': 'Обозначение спецификации (СО1)',
        'customer_representative_initials': 'Инициалы представителя заказчика',
        'installer_representative_initials': 'Инициалы представителя монтажной организации',
        'item': 'Передаваемые технические средства и материалы',
    },
    'СП_77.13330.2016_А.4': {
        'drum_number': '№ бухты барабана', 'cable_type': 'Марка кабеля',
        'quantity_fibre': 'Количество оптических волокон', 'type': 'Тип прибора',
        'number_organisation': 'Заводской номер прибора', 'date_made': 'Год выпуска прибора',
        'measurements': 'Измерения оптических волокон', 'inspector': 'Проверку производил',
    },
    'СП_77.13330.2016_А.5': {
        'city': 'Город', 'date': 'Дата подписания', 'construction': 'Генподрядчик (заказчик)',
        'construction_representative': 'Представитель генподрядчика (заказчика)',
        'installer': 'Монтажная организация', 'installer_representative': 'Представитель монтажной организации',
        'object_and_project': 'Наименование объекта и обозначение рабочей документации',
        'work_start': 'Дата начала монтажных работ', 'work_end': 'Дата окончания монтажных работ',
        'attachments_documentation': 'Перечень прилагаемой документации',
        'attachments_voltage_equipment': 'Дополнительная прилагаемая документация',
    },
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--excel', required=True, type=Path)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    parser.add_argument('--only', default='', help='Комплект:шифры через запятую')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    forms, documents = load_excel(args.excel)
    selected = {}
    if args.only:
        for part in args.only.split(','):
            group, _, codes = part.partition(':')
            selected.setdefault(group.strip(), set()).update(c.strip() for c in codes.split(';') if c.strip())
    registry = {'format': FORMAT_VERSION,
                'description': 'Единый каталог шаблонов ИД: файл, комплект, поля и значения по умолчанию.',
                'templates': []}
    report = {'imported': [], 'skipped': [], 'missing': []}
    existing = {}
    registry_path = args.out / 'templates.json'
    if registry_path.exists():
        old = json.loads(registry_path.read_text(encoding='utf-8'))
        existing = {item['filename']: item for item in old.get('templates', [])}
    for form in forms:
        group_docs = [d for d in documents if d['form'] == form['name']]
        for document in group_docs:
            if selected and document['code'] not in selected.get(form['name'], set()):
                continue
            source = source_file(args.source, form, document['code'], document['title'])
            if source is None:
                report['missing'].append(document['code'])
                continue
            target = args.out / (document['code'] + '.docx')
            try:
                if not args.dry_run:
                    normalize_docx(source, target, participants='журнал' not in document['title'].lower(), code=document['code'])
                    existing[target.name] = entry_for(document, form, target)
                report['imported'].append({'code': document['code'], 'source': str(source), 'target': str(target)})
            except Exception as error:  # noqa: BLE001 - отчёт важнее падения пакета
                report['skipped'].append({'code': document['code'], 'error': str(error)})
    if not args.dry_run:
        registry['templates'] = [existing[key] for key in sorted(existing)]
        registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    report_path = ROOT / 'development' / 'templates-import-report.json'
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'imported': len(report['imported']), 'skipped': len(report['skipped']),
                      'missing': len(report['missing'])}, ensure_ascii=False))
    if report['skipped']:
        print(json.dumps(report['skipped'], ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
