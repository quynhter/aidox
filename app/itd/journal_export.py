"""Печатные журналы по сохранённым данным объекта и раздела.

Печать идёт по формам каталога templates.json: для каждого вида журнала
доступны все его формы из разных комплектов (ОЖР — приказы №1026/пр и
РД-11-05-2007, входной контроль — СП 48.13330.2019 и СП 543.1325800.2024,
прокладка кабелей — И 1.13-07). Пользователь выбирает форму; по умолчанию
берётся рекомендуемая (действующая, затем приоритет и дата).
"""
from .journals import journal_data

# Заголовки форм каталога, относящихся к каждому виду журнала.
JOURNAL_TITLES = {
    'ojr': ('Общий журнал работ',),
    'incoming': ('Журнал входного контроля',),
    'cable': ('Журнал прокладки кабелей',),
}


def journal_forms(kind):
    """Формы каталога для вида журнала; первая — рекомендуемая."""
    from .form_data import SPECIAL_CODES
    from .template_library import templates
    if kind not in JOURNAL_TITLES:
        raise ValueError('Выберите журнал')
    titles = JOURNAL_TITLES[kind]
    items = [item for item in templates()
             if item.get('code') not in SPECIAL_CODES and item['title'].startswith(titles)]
    items.sort(key=lambda item: (item.get('status') != 'active',
                                 -int(item.get('priority') or 0),
                                 str(item.get('valid_from') or ''),
                                 item['filename']))
    return [{'code': item['code'], 'title': item['title'], 'form_set': item['group'],
             'status': item.get('status'), 'recommended': index == 0}
            for index, item in enumerate(items)]


def ojr_roots(connection, project_id):
    journal = journal_data(connection, project_id)
    roots = ojr_roots_from_journal(journal)
    from .workspace import DOC_ROLES, ROLES
    roots.update(
        assignments=[{'role': DOC_ROLES.get(item['role_key'], item['role_key']),
                      'role_key': item['role_key'],
                      'org': (item.get('organization') or {}).get('full_name', ''),
                      'person': (item.get('person') or {}).get('fio', ''),
                      'basis': (item.get('person') or {}).get('order_doc', '')}
                     for item in journal['title_assignments']],
        participants=[{'org': item['full_name'], 'roles': ', '.join(ROLES.get(r, r) for r in item['roles']),
                       'people': ', '.join(p['fio'] for p in item['representatives'] if p.get('fio'))}
                      for item in journal['participants']])
    return roots


def export(c, project_id, kind, templates, output, code=None):
    from .acts import find_template
    from .docx_render import render_docx
    from .form_defaults import document_project
    from .participants import participants_context
    from .template_library import by_code, render_fields
    from .template_objects import build_template_context, CONTEXT_KEY

    forms = journal_forms(kind)
    if not forms:
        raise ValueError('Для вида журнала нет форм в каталоге templates.json')
    item = next((form for form in forms if form['code'] == code), None) if code else forms[0]
    if item is None:
        raise ValueError('Форма журнала не найдена в каталоге; выберите доступную форму')
    entry = by_code(item['code'])
    if entry is None:
        raise ValueError('Шаблон журнала отсутствует в каталоге templates.json')
    project = c.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone()
    if project is None:
        raise ValueError('Раздел не найден')
    project = dict(project)
    obj = dict(c.execute('SELECT * FROM objects WHERE id=?', (project['object_id'],)).fetchone())
    roots = {'project': document_project(project, obj), 'object': obj, 'act': {},
             **participants_context(c, project_id)}
    if kind == 'ojr':
        values, rows = _ojr_values(journal_data(c, project_id), obj, item['code'])
    elif kind == 'incoming':
        values, rows = _incoming_values(c, project_id, obj, roots)
    else:
        values, rows = _cable_values(c, project_id, obj, roots)
    fields = render_fields(entry['filename'])
    context = {field['key']: (rows.get(field['key'], []) if field['kind'] == 'table'
                              else values.get(field['key'], '')) for field in fields}
    context[CONTEXT_KEY] = build_template_context(item['code'], context, roots=roots, fields=fields)
    render_docx(find_template(templates, item['code']), context, output, draft=True)
    return item['title'] + '.docx'


# ---------- общие помощники ----------

def _clean(value):
    return '' if value is None else value


def _serial_rows(values_list):
    """Строки без номера; номер проставляется в первую колонку."""
    return [{'c'+str(index): _clean(value) for index, value in enumerate([number, *values], 1)}
            for number, values in enumerate(values_list, 1)]


def _date(value, fmt='date_ru'):
    from .fields import formatted
    return formatted(value, {'format': fmt}) if value else ''


def _joined(*parts, sep='; '):
    return sep.join(part for part in parts if part)


def _assignments_by_role(journal, role):
    return [item for item in journal['title_assignments'] if item['role_key'] == role]


def _role_org(journal, role):
    items = _assignments_by_role(journal, role)
    if items:
        return (items[0].get('organization') or {}).get('full_name', '')
    for participant in journal.get('participants', []):
        if role in participant.get('roles', []):
            return participant.get('full_name', '')
    return ''


def _representative_rows(journal, role, columns):
    """Уполномоченные представители роли; columns: 5 (без реестра) или 6."""
    rows = []
    for item in _assignments_by_role(journal, role):
        person = item.get('person') or {}
        if not person.get('fio'):
            continue
        row = [person.get('fio', ''), person.get('position', ''), person.get('order_doc', '')]
        if columns == 6:
            row.append(person.get('nrs_id', ''))
        row.append('')
        rows.append(row)
    return _serial_rows(rows)


def _designer_rows(journal):
    """Представители проектировщика: организация, лицо, документ, реестр."""
    rows = []
    for item in _assignments_by_role(journal, 'designer'):
        person = item.get('person') or {}
        org = (item.get('organization') or {}).get('full_name', '')
        row = [org, _joined(person.get('fio', ''), person.get('position', '')),
               person.get('order_doc', '')]
        if person.get('nrs_id'):
            row.append(person['nrs_id'])
        row.append('')
        rows.append(row)
    return _serial_rows(rows)


def _other_builder_rows(journal):
    """Другие лица, осуществляющие строительство (субподрядчики)."""
    rows = []
    for item in _assignments_by_role(journal, 'subcontractor'):
        person = item.get('person') or {}
        org = (item.get('organization') or {}).get('full_name', '')
        rows.append([org, _joined(person.get('fio', ''), person.get('position', '')), '', ''])
    return _serial_rows(rows)


def _permit_text(obj):
    parts = []
    if obj.get('permit_num'):
        parts.append('№ ' + obj['permit_num'])
    if obj.get('permit_date'):
        parts.append('от ' + _date(obj['permit_date']))
    if obj.get('permit_authority'):
        parts.append('выдано: ' + obj['permit_authority'])
    return 'Разрешение на строительство: ' + _joined(*parts) if parts else ''


def _expertise_text(obj):
    parts = []
    if obj.get('expertise_num'):
        parts.append('№ ' + obj['expertise_num'])
    if obj.get('expertise_date'):
        parts.append('от ' + _date(obj['expertise_date']))
    if obj.get('expertise_authority'):
        parts.append(obj['expertise_authority'])
    return 'Заключение экспертизы: ' + _joined(*parts) if parts else ''


def _gsn_text(journal, obj):
    lines = []
    for item in journal['title_assignments']:
        if item['role_key'] != 'gsn':
            continue
        person = item.get('person') or {}
        org = (item.get('organization') or {}).get('full_name', '')
        lines.append(_joined(org, person.get('fio', ''), person.get('order_doc', '')))
    if not lines and obj.get('gsn_case'):
        lines.append('Дело государственного строительного надзора: ' + obj['gsn_case'])
    return _joined(*lines)


def _object_text(obj):
    return _joined('Объект: ' + (obj.get('name') or ''),
                   'Адрес: ' + obj['address'] if obj.get('address') else '',
                   'Вид строительства: ' + obj['construction_type'] if obj.get('construction_type') else '')


def _section1_rows(records):
    """Раздел 1: инженерно-технический персонал."""
    rows = []
    for row in records:
        scope = row.get('scope') or ''
        rows.append([row.get('organization') or '', row.get('person') or '',
                     _joined(_date(row.get('start_date')), scope), _date(row.get('end_date')), ''])
    return _serial_rows(rows)


def _section2_rows(records):
    """Раздел 2: специальные журналы и авторский надзор."""
    rows = []
    for row in records:
        issued = _date(row.get('issued_date'))
        rows.append([_joined(row.get('name') or '', 'от ' + issued if issued else ''),
                     row.get('keeper') or '', _date(row.get('transfer_date')),
                     row.get('recipient') or ''])
    return _serial_rows(rows)


def _work_text(row):
    return _joined(row.get('title') or '', row.get('details') or '')


def _responsible_text(row):
    person = row.get('responsible_person') or {}
    return _joined(person.get('fio', ''), person.get('position', '')) or row.get('responsible') or ''


def _section3_rows(records, columns):
    """Раздел 3: выполнение работ; columns 5 (с условиями) или 4."""
    rows = []
    for row in records:
        row_values = [_date(row.get('entry_date'))]
        if columns == 5:
            row_values.append(row.get('conditions') or '')
        row_values.extend([_work_text(row), _responsible_text(row)])
        rows.append(row_values)
    return _serial_rows(rows)


def _control_rows(records, columns):
    """Разделы стройконтроля/надзора; columns 7 (с пустой колонкой) или 6."""
    rows = []
    for row in records:
        info = _joined(_date(row.get('entry_date')), _work_text(row), sep=': ')
        tail = [row.get('defects') or '', row.get('deadline') or '']
        if columns == 7:
            tail.append('')
        tail.extend([_date(row.get('resolved_date')),
                     _responsible_text(row) or row.get('resolved_by') or ''])
        rows.append([info, *tail])
    return _serial_rows(rows)


def _gsn_control_rows(records):
    """Раздел 7 РД-11-05: государственный строительный надзор, 5 колонок."""
    rows = []
    for row in records:
        rows.append([_joined(row.get('defects') or '', _work_text(row), sep=': '),
                     row.get('deadline') or '', _date(row.get('resolved_date')),
                     _responsible_text(row) or row.get('resolved_by') or ''])
    return _serial_rows(rows)


def _section5_rows(records):
    """Перечень исполнительной документации: подписанные документы."""
    rows = []
    for row in records:
        signers = _joined(*[person.get('fio', '') for person in row.get('signed_by') or []
                            if person.get('fio')], sep=', ')
        number = '№ ' + row['act_num'] if row.get('act_num') else ''
        rows.append([_joined(row.get('form_name') or '', number, row.get('work_description') or ''),
                     _joined(_date(row.get('date_signed')), signers)])
    return _serial_rows(rows)


# ---------- виды журналов ----------

def _ojr_values(journal, obj, code):
    roots = ojr_roots_from_journal(journal)
    start, end = roots['work_start'], roots['work_end']
    rows = {'table_1': [], 'table_20': [], 'table_15': [], 'table_18': [], 'table_23': []}
    if code == '1026_пр_1':
        values = {
            'field_2': _role_org(journal, 'developer'),
            'field_4': _role_org(journal, 'customer'),
            'field_6': _role_org(journal, 'operator'),
            'field_8': _permit_text(obj),
            'field_9': _role_org(journal, 'designer'),
            'field_11': _expertise_text(obj),
            'field_12': _role_org(journal, 'builder'),
            'field_18': _gsn_text(journal, obj),
            'field_19': _object_text(obj),
            'work_start': _date(start), 'work_end': _date(end),
            'text_1': '', 'text_2': '', 'text_3': _date(start), 'text_4': _date(end),
        }
        rows.update({'table_3': _representative_rows(journal, 'developer', 6),
                     'table_5': _representative_rows(journal, 'customer', 6),
                     'table_7': _representative_rows(journal, 'operator', 5),
                     'table_10': _designer_rows(journal),
                     'table_13': _representative_rows(journal, 'builder', 6),
                     'table_14': _representative_rows(journal, 'customer_control', 5),
                     'table_16': _representative_rows(journal, 'builder_control', 5),
                     'table_17': _other_builder_rows(journal),
                     'table_21': _section1_rows(roots['section1']),
                     'table_22': _section2_rows(roots['section2']),
                     'table_23': _section3_rows(roots['section3'], 5),
                     'table_24': _control_rows(roots['section4'], 7),
                     'table_25': _section5_rows(roots['section5']),
                     'table_26': _control_rows(roots['section6'], 7)})
    elif code == 'РД-11-05-2007_1':
        values = {
            'field_1': _role_org(journal, 'developer'),
            'field_3': _role_org(journal, 'customer'),
            'field_5': _permit_text(obj),
            'field_6': _role_org(journal, 'designer'),
            'field_8': _expertise_text(obj),
            'field_9': _role_org(journal, 'builder'),
            'field_14': _gsn_text(journal, obj),
            'field_15': _object_text(obj),
            'field_16': _date(start), 'field_17': _date(end),
            'text_1': '', 'text_2': obj.get('construction_type') or '',
            'text_3': _joined(obj.get('name') or '', obj.get('address') or ''),
            'text_4': '', 'text_5': '', 'text_6': obj.get('gsn_case') or '',
            'text_7': '', 'text_8': '', 'text_9': _date(start), 'text_10': _date(end),
        }
        rows.update({'table_2': _representative_rows(journal, 'developer', 5),
                     'table_4': _representative_rows(journal, 'customer', 5),
                     'table_7': _designer_rows(journal),
                     'table_10': _representative_rows(journal, 'builder', 5),
                     'table_11': _representative_rows(journal, 'customer_control', 5),
                     'table_12': _representative_rows(journal, 'builder_control', 5),
                     'table_13': _other_builder_rows(journal),
                     'table_19': _section1_rows(roots['section1']),
                     'table_20': _section2_rows(roots['section2']),
                     'table_21': _section3_rows(roots['section3'], 4),
                     'table_22': _control_rows(roots['section4'], 6),
                     'table_24': _section5_rows(roots['section5']),
                     'table_25': _gsn_control_rows(roots['section6'])})
    else:
        raise ValueError('Для общего журнала работ не подготовлена форма ' + code)
    values.update({f'other_person_{index}': '' for index in (1, 2, 3)})
    return values, rows


def ojr_roots_from_journal(journal):
    """Корни разделов ОЖР из готовой выборки journal_data."""
    roots = {'section'+key: [{**row, **row.get('resolved_fields', {})} for row in records]
             for key, records in journal['sections'].items()}
    roots['work_start'] = journal['construction_dates']['start']
    roots['work_end'] = journal['construction_dates']['end']
    for old in roots['section2']:
        old.setdefault('name', old.get('title'))
    for record in journal['special']:
        roots['section2'].append({**record, 'keeper': (record.get('keeper') or {}).get('fio', ''),
                                        'recipient': (record.get('recipient') or {}).get('fio', '')})
    return roots


def _incoming_values(c, project_id, obj, roots):
    journal = journal_data(c, project_id)
    entries = journal['incoming']
    rows = incoming_rows(c, entries)
    dates = [entry['entry_date'] for entry in entries if entry['entry_date']]
    values = {
        'object_name': obj.get('name') or '',
        'object_address': obj.get('address') or '',
        'builder_org': (roots['organizations'].get('builder') or {}).get('full_name', ''),
    }
    for prefix, value in (('start', min(dates, default=None)), ('end', max(dates, default=None))):
        for part, fmt in (('day', 'day_2digits'), ('month', 'month_genitive_ru'), ('year', 'year_2digits')):
            values[f'{prefix}_{part}'] = _date(value, fmt)
    values.update({f'other_person_{index}': '' for index in (1, 2, 3)})
    return values, {'table_3': rows}


def _cable_values(c, project_id, obj, roots):
    journal = journal_data(c, project_id)
    entries = [entry for entry in journal['sections']['3']
               if entry['project_id'] == project_id and entry['work_type'] == 'cable']
    rows = cable_rows(entries)
    foremen = {_responsible_text(entry) or entry.get('responsible') or '' for entry in entries}
    foremen.discard('')
    values = {
        'city': obj.get('city') or '',
        'installer_org': (roots['organizations'].get('builder') or {}).get('full_name', ''),
        'customer_org': (roots['organizations'].get('customer') or {}).get('full_name', ''),
        'division': '',
        'object_name': obj.get('name') or '',
        'site': '',
        'date': _date(today()),
        'foreman_fio': next(iter(foremen)) if len(foremen) == 1 else '',
    }
    values.update({f'other_person_{index}': '' for index in (1, 2, 3)})
    return values, {'cable_laying': rows}


def today():
    from datetime import date
    return date.today().isoformat()


def cells(values):
    return {'c'+str(index): _clean(value) for index, value in enumerate(values, 1)}


def incoming_rows(c, entries):
    results = {'accepted': 'Принято', 'rejected': 'Не принято', 'pending': 'Проверка не завершена'}
    rows = []
    for no, entry in enumerate(entries, 1):
        resource, supply, fields = entry.get('resource') or {}, entry.get('supply') or {}, entry['work_fields']
        quantity = entry['quantity'] if entry['quantity'] is not None else supply.get('quantity')
        unit = entry.get('unit') or supply.get('unit') or resource.get('unit')
        attachment = c.execute('SELECT title,doc_num FROM attachments WHERE id=?',
                               (entry['attachment_id'],)).fetchone()
        rows.append(cells([no, formatted_date(entry['entry_date']),
                           resource.get('name') or entry['title'],
                           ' '.join(str(x) for x in (quantity, unit) if x not in (None, '')),
                           supply.get('supplier') or resource.get('supplier'),
                           ' '.join(x for x in attachment if x) if attachment else '',
                           results.get(fields.get('incoming_result', 'pending')), '', '', '']))
    return rows


def cable_rows(entries):
    keys = ('date', 'cable_number_fibre', 'voltage_cross_section_cable', 'length',
            'length_drum_cable', 'joint', 'temperature', 'cable_heating_duration', 'representative')
    rows = []
    for entry in entries:
        fields = entry['work_fields']
        person = entry.get('responsible_person') or {}
        rows.append(dict(zip(keys, map(_clean, (formatted_date(entry['entry_date']),
                                                fields.get('line_number'), fields.get('mark'),
                                                entry.get('quantity'), fields.get('drum'),
                                                fields.get('couplings'), fields.get('temperature'),
                                                fields.get('heating'),
                                                person.get('fio') or entry.get('responsible'))))))
    return rows


def formatted_date(value):
    from .fields import formatted
    return formatted(value, {'format': 'date_ru'})