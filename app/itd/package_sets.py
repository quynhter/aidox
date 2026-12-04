"""Именованные комплекты ИД: наборы требований, связи с документами и статистика.

Требование хранит вид документа и 0..N связей (акт, вложение, схема, выпуск).
Состояние считается по лучшей связи: окончательный документ — готово, черновик
или невыбранный выпуск — в работе. Готовность считается по единицам:
обязательное требование или активный акт вне перечня; акт, закрывающий
требование, входит в ту же единицу. Необязательные и неприменимые требования
процент не уменьшают, но видны отдельно. Проверка раздела читает активный
набор и не меняет смысл замечаний сдачи.
"""
from pathlib import Path

from .changes import log_event
from .db import calendar_date, required_text
from .errors import NotFoundError
from .workflow import expect, payload

KINDS = ('act', 'attachment', 'scheme', 'xlsx')
KIND_LABELS = {'act': 'Акт', 'attachment': 'Документ из архива',
               'scheme': 'Схема', 'xlsx': 'Ведомость XLSX'}
STATE_LABELS = {
    'complete': 'Готово', 'in_work': 'В работе', 'missing': 'Документ отсутствует',
    'not_applicable': 'Не применяется', 'inactive': 'Документ неактивен',
    'binding_mismatch': 'Связь не соответствует требованию',
}
TARGET_COLUMNS = {'act': 'act_id', 'attachment': 'attachment_id',
                  'scheme': 'scheme_id', 'xlsx': 'release_id'}
COLUMN_KINDS = {column: kind for kind, column in TARGET_COLUMNS.items()}
LINK_FIELDS = tuple(TARGET_COLUMNS.values())
SET_FIELDS = ('name', 'responsible', 'note', 'is_active')
DELIVERY_FIELDS = ('transfer_date', 'recipient', 'basis')
REQUIREMENT_FIELDS = ('title', 'work_scope', 'basis', 'kind', 'act_type',
                      'attachment_type', 'state', 'reason', 'is_required', 'sort_order')
RANK = {'complete': 4, 'in_work': 3, 'inactive': 2, 'binding_mismatch': 2, 'missing': 1}


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _optional_id(value, label):
    if value is None or value == '':
        return None
    if type(value) is not int or value <= 0:
        raise ValueError(f'{label}: требуется положительный целый идентификатор')
    return value


def _flag(value, label):
    if type(value) not in (bool, int) or value not in (0, 1):
        raise ValueError(f'{label}: требуется 0 или 1')
    return int(value)


def _optional_text(value, label, *, limit=None):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f'{label}: требуется текст')
    value = value.strip()
    if limit is not None and len(value) > limit:
        raise ValueError(f'{label}: не длиннее {limit} символов')
    return value or None


def _project(connection, project_id):
    project_id = _optional_id(project_id, 'Раздел')
    if project_id is None:
        raise ValueError('Укажите раздел')
    row = connection.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone()
    if row is None:
        raise ValueError('Раздел не найден')
    return dict(row)


def _set(connection, set_id):
    set_id = _optional_id(set_id, 'Комплект')
    row = connection.execute('SELECT * FROM package_sets WHERE id=?', (set_id,)).fetchone()
    if row is None:
        raise NotFoundError('Комплект не найден')
    return dict(row)


def _requirement(connection, requirement_id):
    requirement_id = _optional_id(requirement_id, 'Требование')
    row = connection.execute('SELECT * FROM package_requirements WHERE id=?', (requirement_id,)).fetchone()
    if row is None:
        raise NotFoundError('Требование не найдено')
    return dict(row)


def _deactivate_others(connection, project_id, set_id):
    connection.execute('UPDATE package_sets SET is_active=0 WHERE project_id=? AND id<>?',
                       (project_id, set_id))


def default_set(connection, project_id, *, create=False):
    row = connection.execute(
        '''SELECT * FROM package_sets WHERE project_id=?
           ORDER BY is_active DESC, id LIMIT 1''', (project_id,)).fetchone()
    if row is not None:
        return dict(row)
    if create:
        return create_set(connection, {'project_id': project_id, 'name': 'Основной комплект'})
    return None


def ensure_default_set(connection, project_id, responsible=None):
    """В разделе всегда есть ровно один активный комплект.

    Вызывается после создания раздела; повторный вызов не создаёт дубль.
    """
    if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='package_sets'").fetchone():
        return None
    project = _project(connection, project_id)
    existing = default_set(connection, project['id'])
    if existing is not None:
        if not existing['is_active']:
            activate_set(connection, existing['id'])
        return default_set(connection, project['id'])
    return create_set(connection, {'project_id': project['id'], 'name': 'Основной комплект',
                                   'responsible': responsible, 'is_active': 1})


def _active_count(connection, project_id):
    return connection.execute('SELECT count(*) FROM package_sets WHERE project_id=? AND is_active=1',
                              (project_id,)).fetchone()[0]


def create_set(connection, data):
    d = payload(data, (*SET_FIELDS, 'project_id'), ('project_id', 'name'))
    project = _project(connection, d['project_id'])
    name = required_text(d.get('name'), 'название комплекта')
    if len(name) > 200:
        raise ValueError('Название комплекта: не длиннее 200 символов')
    responsible = _optional_text(d.get('responsible'), 'Ответственный', limit=150)
    note = _optional_text(d.get('note'), 'Примечание', limit=2000)
    active = _flag(d.get('is_active', 1), 'Активный комплект')
    if not active and not _active_count(connection, project['id']):
        active = 1
    first_set = not connection.execute('SELECT 1 FROM package_sets WHERE project_id=?',
                                       (project['id'],)).fetchone()
    now = _now()
    cursor = connection.execute(
        '''INSERT INTO package_sets (project_id, name, responsible, note, is_active, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (project['id'], name, responsible, note, active, now, now),
    )
    set_id = cursor.lastrowid
    if first_set:
        # Документы, созданные до первого комплекта, становятся его документами.
        connection.execute('UPDATE acts SET package_set_id=? WHERE project_id=? AND package_set_id IS NULL',
                           (set_id, project['id']))
        connection.execute('UPDATE schemes SET package_set_id=? WHERE project_id=? AND package_set_id IS NULL',
                           (set_id, project['id']))
    if active:
        _deactivate_others(connection, project['id'], set_id)
    log_event(connection, 'package-set-create', entity='package_sets', entity_id=set_id,
              after={'name': name, 'is_active': active})
    return _set(connection, set_id)


def update_set(connection, set_id, data):
    before = _set(connection, set_id)
    d = payload(data, SET_FIELDS)
    if not d:
        raise ValueError('Изменения не заданы')
    normalized = {}
    if 'name' in d:
        normalized['name'] = required_text(d.get('name'), 'название комплекта')
    if 'responsible' in d:
        normalized['responsible'] = _optional_text(d.get('responsible'), 'Ответственный', limit=150)
    if 'note' in d:
        normalized['note'] = _optional_text(d.get('note'), 'Примечание', limit=2000)
    if 'is_active' in d:
        normalized['is_active'] = _flag(d.get('is_active'), 'Активный комплект')
        if not normalized['is_active'] and before['is_active'] and _active_count(connection, before['project_id']) <= 1:
            raise ValueError('В разделе должен оставаться активный комплект')
    normalized['updated_at'] = _now()
    assignments = ', '.join(f'{field}=?' for field in normalized)
    connection.execute(f'UPDATE package_sets SET {assignments} WHERE id=?',
                       (*normalized.values(), set_id))
    if normalized.get('is_active'):
        _deactivate_others(connection, before['project_id'], set_id)
    log_event(connection, 'package-set-update', entity='package_sets', entity_id=set_id,
              before={'name': before['name'], 'is_active': before['is_active']},
              after={key: normalized[key] for key in normalized if key != 'updated_at'})
    return _set(connection, set_id)


def activate_set(connection, set_id):
    item = _set(connection, set_id)
    connection.execute('UPDATE package_sets SET is_active=1, updated_at=? WHERE id=?', (_now(), set_id))
    _deactivate_others(connection, item['project_id'], set_id)
    log_event(connection, 'package-set-activate', entity='package_sets', entity_id=set_id)
    return _set(connection, set_id)


def delete_set(connection, set_id):
    item = _set(connection, set_id)
    if connection.execute('SELECT 1 FROM package_requirements WHERE set_id=?', (set_id,)).fetchone():
        raise ValueError('В комплекте есть требования: сначала удалите их или перенесите в другой набор')
    next_set = connection.execute(
        'SELECT * FROM package_sets WHERE project_id=? AND id<>? ORDER BY is_active DESC, id LIMIT 1',
        (item['project_id'], set_id)).fetchone()
    if next_set is None:
        raise ValueError('Нельзя удалить единственный комплект раздела')
    # Сначала переносим документы: FK ON DELETE SET NULL иначе обнулит ссылки.
    connection.execute('UPDATE acts SET package_set_id=? WHERE package_set_id=?',
                       (next_set['id'], set_id))
    connection.execute('UPDATE schemes SET package_set_id=? WHERE package_set_id=?',
                       (next_set['id'], set_id))
    removed = connection.execute('DELETE FROM package_sets WHERE id=?', (set_id,))
    if removed.rowcount and item['is_active'] and not _active_count(connection, item['project_id']):
        connection.execute('UPDATE package_sets SET is_active=1, updated_at=? WHERE id=?',
                           (_now(), next_set['id']))
    log_event(connection, 'package-set-delete', entity='package_sets', entity_id=set_id,
              before={'name': item['name']})
    return {'id': set_id, 'deleted': True}


def deliveries(connection, set_id):
    _set(connection, set_id)
    return [dict(row) for row in connection.execute(
        'SELECT * FROM package_set_deliveries WHERE set_id=? ORDER BY transfer_date DESC, id DESC',
        (set_id,))]


def _delivery(connection, delivery_id):
    delivery_id = _optional_id(delivery_id, 'Передача')
    row = connection.execute('SELECT * FROM package_set_deliveries WHERE id=?', (delivery_id,)).fetchone()
    if row is None:
        raise NotFoundError('Передача комплекта не найдена')
    return dict(row)


def _normalize_delivery(data):
    transfer_date = calendar_date(required_text(data.get('transfer_date'), 'дата передачи'))
    if transfer_date is None:
        raise ValueError('Укажите дату передачи')
    recipient = required_text(data.get('recipient'), 'получатель')
    if len(recipient) > 200:
        raise ValueError('Получатель: не длиннее 200 символов')
    basis = _optional_text(data.get('basis'), 'Основание', limit=2000)
    return {'transfer_date': transfer_date, 'recipient': recipient, 'basis': basis}


def add_delivery(connection, set_id, data):
    selected = _set(connection, set_id)
    d = payload(data, DELIVERY_FIELDS)
    normalized = _normalize_delivery(d)
    now = _now()
    delivery_id = connection.execute(
        '''INSERT INTO package_set_deliveries
           (set_id, transfer_date, recipient, basis, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?)''',
        (selected['id'], normalized['transfer_date'], normalized['recipient'],
         normalized['basis'], now, now)).lastrowid
    log_event(connection, 'package-delivery-add', entity='package_set_deliveries',
              entity_id=delivery_id, after={'set_id': selected['id']})
    return _delivery(connection, delivery_id)


def update_delivery(connection, delivery_id, data):
    before = _delivery(connection, delivery_id)
    d = payload(data, DELIVERY_FIELDS)
    normalized = {**before, **_normalize_delivery({**before, **d})}
    connection.execute(
        '''UPDATE package_set_deliveries
           SET transfer_date=?, recipient=?, basis=?, updated_at=? WHERE id=?''',
        (normalized['transfer_date'], normalized['recipient'], normalized['basis'],
         _now(), delivery_id))
    log_event(connection, 'package-delivery-update', entity='package_set_deliveries',
              entity_id=delivery_id, before={'recipient': before['recipient']},
              after={'recipient': normalized['recipient']})
    return _delivery(connection, delivery_id)


def delete_delivery(connection, delivery_id):
    before = _delivery(connection, delivery_id)
    connection.execute('DELETE FROM package_set_deliveries WHERE id=?', (delivery_id,))
    log_event(connection, 'package-delivery-delete', entity='package_set_deliveries',
              entity_id=delivery_id, before={'recipient': before['recipient']})
    return {'id': delivery_id, 'deleted': True}


def _normalize_requirement(connection, data, kind):
    title = required_text(data.get('title'), 'название требования')
    work_scope = required_text(data.get('work_scope'), 'работы требования')
    basis = required_text(data.get('basis'), 'основание требования')
    if kind not in KINDS:
        raise ValueError('Неверный вид требования')
    state = data.get('state') or 'required'
    if state not in ('required', 'not_applicable'):
        raise ValueError('Неверное состояние требования')
    reason = _optional_text(data.get('reason'), 'основание неприменимости', limit=2000)
    if state == 'not_applicable' and not reason:
        raise ValueError('Укажите основание неприменимости требования')
    act_type = _optional_text(data.get('act_type'), 'форма требования')
    attachment_type = _optional_text(data.get('attachment_type'), 'тип приложения')
    if act_type is not None:
        if kind != 'act' or not connection.execute('SELECT 1 FROM document_types WHERE code=?',
                                                   (act_type,)).fetchone():
            raise ValueError('Неверная форма требования')
    if attachment_type is not None and (kind != 'attachment' or attachment_type not in
                                        ('order', 'certificate', 'passport', 'rd', 'scheme', 'other')):
        raise ValueError('Неверный тип приложения')
    is_required = _flag(data.get('is_required', 1), 'Обязательность требования')
    sort_order = data.get('sort_order', 0)
    if type(sort_order) is not int:
        raise ValueError('Порядок требования: требуется целое число')
    return {'title': title, 'work_scope': work_scope, 'basis': basis, 'kind': kind,
            'act_type': act_type, 'attachment_type': attachment_type, 'state': state,
            'reason': reason if state == 'not_applicable' else reason,
            'is_required': is_required, 'sort_order': sort_order}


def _validate_target(connection, requirement, kind, target_id):
    target_id = _optional_id(target_id, KIND_LABELS[kind])
    if target_id is None:
        raise ValueError('Выберите документ для связи')
    if kind == 'act':
        target = connection.execute('SELECT * FROM acts WHERE id=?', (target_id,)).fetchone()
        if target is None:
            raise ValueError('Акт не найден')
        if target['project_id'] != requirement['project_id']:
            raise ValueError('Акт относится к другому разделу')
        if target['package_set_id'] != requirement['set_id']:
            raise ValueError('Акт относится к другому комплекту')
        if requirement['act_type'] and target['act_type'] != requirement['act_type']:
            raise ValueError('Форма акта не соответствует требованию')
    elif kind == 'attachment':
        target = connection.execute('SELECT * FROM attachments WHERE id=?', (target_id,)).fetchone()
        if target is None:
            raise ValueError('Вложение не найдено')
        if not connection.execute('SELECT 1 FROM project_attachments WHERE project_id=? AND attachment_id=?',
                                  (requirement['project_id'], target_id)).fetchone():
            raise ValueError('Сначала свяжите приложение с разделом через file-link')
        if requirement['attachment_type'] and target['doc_type'] != requirement['attachment_type']:
            raise ValueError('Тип приложения не соответствует требованию')
    elif kind == 'scheme':
        target = connection.execute('SELECT * FROM schemes WHERE id=?', (target_id,)).fetchone()
        if target is None:
            raise ValueError('Схема не найдена')
        if target['project_id'] != requirement['project_id']:
            raise ValueError('Схема относится к другому разделу')
        if target['package_set_id'] != requirement['set_id']:
            raise ValueError('Схема относится к другому комплекту')
    else:
        target = connection.execute('SELECT * FROM releases WHERE id=?', (target_id,)).fetchone()
        if target is None:
            raise ValueError('Выпуск не найден')
        if target['project_id'] != requirement['project_id']:
            raise ValueError('Выпуск относится к другому разделу')
        if target['act_id'] and connection.execute('SELECT package_set_id FROM acts WHERE id=?',
                                                   (target['act_id'],)).fetchone()[0] != requirement['set_id']:
            raise ValueError('Выпуск относится к другому комплекту')
        if target['kind'] != 'xlsx':
            raise ValueError('Требуется выпуск XLSX')
    return target_id


def _insert_link(connection, requirement, kind, target_id):
    if kind != requirement['kind']:
        raise ValueError('Вид связи не совпадает с видом требования')
    target_id = _validate_target(connection, requirement, kind, target_id)
    column = TARGET_COLUMNS[kind]
    if connection.execute(f'SELECT 1 FROM package_requirement_links WHERE requirement_id=? AND {column}=?',
                          (requirement['id'], target_id)).fetchone():
        return None
    cursor = connection.execute(
        f'INSERT INTO package_requirement_links (requirement_id, kind, {column}) VALUES (?, ?, ?)',
        (requirement['id'], kind, target_id))
    return cursor.lastrowid


def _links(connection, requirement_id):
    return [dict(row) for row in connection.execute(
        'SELECT * FROM package_requirement_links WHERE requirement_id=? ORDER BY id', (requirement_id,))]


def _legacy_targets(connection, requirement_id):
    links = _links(connection, requirement_id)
    result = {column: None for column in LINK_FIELDS}
    if len(links) == 1:
        column = TARGET_COLUMNS[links[0]['kind']]
        result[column] = links[0][column]
    return result


def _signed_with_scan(connection, act_id):
    """Документ готов для комплекта: все подписанты подписали и есть скан.

    Текущая (последняя) версия документа должна быть подписана, а её
    подписанный оригинал — приложен. Черновик, неполные подписи и документ
    без скана готовность не увеличивают.
    """
    row = connection.execute(
        '''SELECT s.state, v.signed_attachment_id FROM document_versions v
           LEFT JOIN act_execution_status s ON s.act_id=v.act_id
           WHERE v.act_id=? ORDER BY v.ordinal DESC LIMIT 1''', (act_id,)).fetchone()
    if row is None or row['state'] != 'signed':
        return False, 'Документ не подписан всеми подписантами'
    if not row['signed_attachment_id']:
        return False, 'Не приложен скан подписанного документа'
    return True, None


def _link_state(connection, requirement, link):
    kind = link['kind']
    if kind == 'act':
        row = connection.execute(
            '''SELECT a.*, dt.name AS form_name FROM acts a
               LEFT JOIN document_types dt ON dt.code=a.act_type WHERE a.id=?''', (link['act_id'],)).fetchone()
        if row is None:
            return 'binding_mismatch', 'binding_mismatch', 'Акт не найден', 'Акт'
        label = f"Документ {row['act_num']} · {row['form_name'] or row['act_type']}"
        if row['project_id'] != requirement['project_id']:
            return 'binding_mismatch', 'binding_mismatch', 'Акт относится к другому разделу', label
        if row['package_set_id'] != requirement['set_id']:
            return 'binding_mismatch', 'binding_mismatch', 'Акт относится к другому комплекту', label
        if requirement['act_type'] and row['act_type'] != requirement['act_type']:
            return 'binding_mismatch', 'binding_mismatch', 'Форма акта не соответствует требованию', label
        if not row['is_active']:
            return 'inactive', 'inactive', 'Акт неактивен', label
        ready, reason = _signed_with_scan(connection, row['id'])
        if ready:
            return 'complete', 'signed', None, label
        return 'in_work', 'prepared', reason, label
    if kind == 'attachment':
        row = connection.execute('SELECT * FROM attachments WHERE id=?', (link['attachment_id'],)).fetchone()
        if row is None:
            return 'binding_mismatch', 'binding_mismatch', 'Вложение не найдено', 'Вложение'
        label = 'Вложение ' + (row['title'] or row['original_name'])
        if not connection.execute('SELECT 1 FROM project_attachments WHERE project_id=? AND attachment_id=?',
                                  (requirement['project_id'], row['id'])).fetchone():
            return 'binding_mismatch', 'binding_mismatch', 'Вложение не связано с разделом', label
        if requirement['attachment_type'] and row['doc_type'] != requirement['attachment_type']:
            return 'binding_mismatch', 'binding_mismatch', 'Тип приложения не соответствует требованию', label
        return 'complete', 'file_present', None, label
    if kind == 'scheme':
        row = connection.execute('SELECT * FROM schemes WHERE id=?', (link['scheme_id'],)).fetchone()
        if row is None:
            return 'binding_mismatch', 'binding_mismatch', 'Схема не найдена', 'Схема'
        label = f"Схема {row['num']} · {row['name']}"
        if row['project_id'] != requirement['project_id']:
            return 'binding_mismatch', 'binding_mismatch', 'Схема относится к другому разделу', label
        if row['package_set_id'] != requirement['set_id']:
            return 'binding_mismatch', 'binding_mismatch', 'Схема относится к другому комплекту', label
        return 'complete', 'registered', None, label
    row = connection.execute('SELECT * FROM releases WHERE id=?', (link['release_id'],)).fetchone()
    if row is None:
        return 'binding_mismatch', 'binding_mismatch', 'Выпуск не найден', 'Выпуск'
    label = 'Выпуск ' + (Path(row['path']).name or str(row['id']))
    if row['project_id'] != requirement['project_id']:
        return 'binding_mismatch', 'binding_mismatch', 'Выпуск относится к другому разделу', label
    if row['act_id'] and connection.execute('SELECT package_set_id FROM acts WHERE id=?',
                                            (row['act_id'],)).fetchone()[0] != requirement['set_id']:
        return 'binding_mismatch', 'binding_mismatch', 'Выпуск относится к другому комплекту', label
    if row['kind'] != 'xlsx':
        return 'binding_mismatch', 'binding_mismatch', 'Требуется выпуск XLSX', label
    if not row['selected']:
        return 'in_work', 'unselected', 'Выпуск не выбран', label
    if row['mode'] == 'final':
        return 'complete', 'final', None, label
    return 'in_work', 'draft', 'Создан черновик выпуска', label


def _requirement_out(connection, requirement):
    links = []
    for link in _links(connection, requirement['id']):
        state, availability, reason, label = _link_state(connection, requirement, link)
        links.append({'id': link['id'], 'kind': link['kind'],
                      'target_id': link[TARGET_COLUMNS[link['kind']]],
                      'label': label, 'state': state,
                      'availability': availability, 'reason': reason})
    item = dict(requirement)
    item['links'] = links
    if requirement['state'] == 'not_applicable':
        item['state_value'] = 'not_applicable'
        item['availability'] = 'not_applicable'
        item['state_reason'] = requirement['reason']
    elif not links:
        item['state_value'] = 'missing'
        item['availability'] = 'missing'
        item['state_reason'] = 'Нет связанного документа'
    else:
        best = max(links, key=lambda link: RANK.get(link['state'], 0))
        item['state_value'] = best['state']
        item['availability'] = best['availability']
        item['state_reason'] = best['reason']
        item['best_link'] = best['label']
    if len(links) == 1:
        for kind, column in TARGET_COLUMNS.items():
            item[column] = links[0]['target_id'] if links[0]['kind'] == kind else None
    return item


def _requirements(connection, set_id):
    return [_requirement_out(connection, dict(row)) for row in connection.execute(
        'SELECT * FROM package_requirements WHERE set_id=? ORDER BY sort_order, id', (set_id,))]


def _stats(requirements, documents=None):
    """Готовность по единицам: обязательное требование или отдельный акт.

    Акт, закрывающий требование, входит в ту же единицу и второй раз не
    считается. Необязательные и неприменимые требования единиц не образуют.
    """
    documents = documents or {}
    total = len(requirements)
    complete = sum(1 for item in requirements if item['state_value'] == 'complete')
    in_work = sum(1 for item in requirements if item['state_value'] == 'in_work')
    not_applicable = sum(1 for item in requirements if item['state_value'] == 'not_applicable')
    missing = total - complete - in_work - not_applicable
    required = [item for item in requirements if item['is_required'] and item['state_value'] != 'not_applicable']
    documents_total = documents.get('total', 0)
    documents_complete = documents.get('complete', 0)
    units_total = len(required) + documents_total
    units_complete = sum(1 for item in required if item['state_value'] == 'complete') + documents_complete
    if units_total:
        percent = round(units_complete / units_total * 100)
    elif requirements:
        # Перечень задан, но обязательных пунктов нет: закрывать нечего.
        percent = 100
    else:
        percent = 0
    optional = [item for item in requirements if not item['is_required']]
    return {'total': total, 'complete': complete, 'in_work': in_work, 'missing': missing,
            'not_applicable': not_applicable, 'optional_total': len(optional),
            'optional_missing': sum(1 for item in optional if item['state_value'] == 'missing'),
            'documents_total': documents_total, 'documents_complete': documents_complete,
            'units_total': units_total, 'units_complete': units_complete,
            'percent': percent}


def _linked_act_ids(requirements):
    return {link['target_id'] for requirement in requirements
            for link in requirement.get('links', []) if link['kind'] == 'act'}


def _document_stats(connection, project_id, set_id, requirements):
    """Активные акты раздела, не входящие в требования комплекта.

    Документ, связанный с требованием, учитывается вместе с ним. Акты,
    связанные с необязательными или неприменимыми требованиями, отдельную
    единицу тоже не образуют: такие требования не уменьшают готовность.
    """
    linked = _linked_act_ids(requirements)
    if set_id is None:
        condition = 'a.project_id=? AND a.is_active=1'
        parameters = (project_id,)
    else:
        condition = ('a.project_id=? AND a.is_active=1 '
                     'AND (a.package_set_id=? OR a.package_set_id IS NULL)')
        parameters = (project_id, set_id)
    rows = connection.execute(
        f'''WITH latest AS (
                SELECT v.act_id, s.state, v.signed_attachment_id,
                       ROW_NUMBER() OVER (PARTITION BY v.act_id ORDER BY v.ordinal DESC) AS rn
                FROM document_versions v
                LEFT JOIN act_execution_status s ON s.act_id=v.act_id
            )
            SELECT a.id, latest.state, latest.signed_attachment_id
            FROM acts a
            LEFT JOIN latest ON latest.act_id=a.id AND latest.rn=1
            WHERE {condition}''', parameters)
    total = complete = 0
    for row in rows:
        if row['id'] in linked:
            continue
        total += 1
        if row['state'] == 'signed' and row['signed_attachment_id']:
            complete += 1
    return {'total': total, 'complete': complete}


def matrix(connection, project_id, set_id=None):
    project = _project(connection, project_id)
    if set_id is not None:
        selected = _set(connection, set_id)
        if selected['project_id'] != project['id']:
            raise ValueError('Комплект относится к другому разделу')
    else:
        selected = default_set(connection, project['id'])
    if selected is None:
        documents = _document_stats(connection, project['id'], None, [])
        return {'project_id': project['id'], 'set': None, 'requirements': [],
                'configured': False, 'stats': _stats([], documents),
                'scope': 'Только явно согласованный перечень; наличие файла не подтверждает его пригодность'}
    requirements = _requirements(connection, selected['id'])
    documents = _document_stats(connection, project['id'], selected['id'], requirements)
    return {'project_id': project['id'], 'set': selected, 'requirements': requirements,
            'configured': bool(requirements), 'stats': _stats(requirements, documents),
            'scope': 'Только явно согласованный перечень; наличие файла не подтверждает его пригодность'}


def stats(connection, project_id, set_id=None):
    return matrix(connection, project_id, set_id)['stats']


def list_sets(connection, project_id):
    project = _project(connection, project_id)
    result = []
    for row in connection.execute(
            'SELECT * FROM package_sets WHERE project_id=? ORDER BY is_active DESC, id', (project['id'],)):
        item = dict(row)
        requirements = _requirements(connection, item['id'])
        item['requirements_count'] = len(requirements)
        documents = _document_stats(connection, project['id'], item['id'], requirements)
        item['stats'] = _stats(requirements, documents)
        result.append(item)
    return {'project_id': project['id'], 'sets': result}


def detail(connection, set_id):
    item = _set(connection, set_id)
    data = matrix(connection, item['project_id'], item['id'])
    return {'set': data['set'], 'requirements': data['requirements'],
            'stats': data['stats'], 'scope': data['scope'],
            'deliveries': deliveries(connection, item['id'])}


def _candidate_targets(connection, project_id, set_id=None):
    acts = [{'id': row['id'], 'kind': 'act', 'act_type': row['act_type'],
             'label': f"Документ {row['act_num']} · {row['form_name'] or row['act_type']}"}
            for row in connection.execute(
                '''SELECT a.id, a.act_num, a.act_type, dt.name AS form_name
                   FROM acts a JOIN projects p ON p.id=a.project_id
                   LEFT JOIN document_types dt ON dt.code=a.act_type
                   WHERE p.id=?''' + (' AND a.package_set_id=?' if set_id is not None else '') +
                ' ORDER BY a.id DESC', (project_id, *((set_id,) if set_id is not None else ())))]
    attachments = [{'id': row['id'], 'kind': 'attachment', 'doc_type': row['doc_type'],
                    'label': 'Вложение ' + (row['title'] or row['original_name'])}
                   for row in connection.execute(
                       '''SELECT a.id, a.title, a.original_name, a.doc_type FROM project_attachments pa
                          JOIN attachments a ON a.id=pa.attachment_id
                          WHERE pa.project_id=? ORDER BY a.id DESC''', (project_id,))]
    schemes = [{'id': row['id'], 'kind': 'scheme',
                'label': f"Схема {row['num']} · {row['name']}"}
               for row in connection.execute(
                   'SELECT id, num, name FROM schemes WHERE project_id=?' +
                   (' AND package_set_id=?' if set_id is not None else '') + ' ORDER BY id DESC',
                   (project_id, *((set_id,) if set_id is not None else ())))]
    releases = [{'id': row['id'], 'kind': 'xlsx', 'mode': row['mode'], 'selected': row['selected'],
                 'label': 'Выпуск ' + (Path(row['path']).name or str(row['id']))}
                for row in connection.execute(
                    '''SELECT r.id, r.path, r.mode, r.selected FROM releases r
                       LEFT JOIN acts a ON a.id=r.act_id
                       WHERE r.project_id=? AND r.kind='xlsx' ''' +
                    (' AND (r.act_id IS NULL OR a.package_set_id=?)' if set_id is not None else '') +
                    ' ORDER BY r.id DESC',
                    (project_id, *((set_id,) if set_id is not None else ())))]
    return {'acts': acts, 'attachments': attachments, 'schemes': schemes, 'releases': releases}


def targets(connection, project_id, set_id=None):
    project = _project(connection, project_id)
    selected = _set(connection, set_id) if set_id is not None else default_set(connection, project['id'])
    if selected is not None and selected['project_id'] != project['id']:
        raise ValueError('Комплект относится к другому разделу')
    return {'project_id': project['id'], 'set_id': selected['id'] if selected else None,
            **_candidate_targets(connection, project['id'], selected['id'] if selected else None)}


def _target_from_data(connection, requirement, data):
    present = [(column, data.get(column)) for column in LINK_FIELDS
               if data.get(column) not in (None, '')]
    if len(present) > 1:
        raise ValueError('Выберите один документ для связи')
    if not present:
        return None
    column, value = present[0]
    kind = COLUMN_KINDS[column]
    if kind != requirement['kind']:
        raise ValueError('Вид связи не совпадает с видом требования')
    return kind, _validate_target(connection, requirement, kind, value)


def add_requirement_for_project(connection, project_id, data):
    project = _project(connection, project_id)
    selected = None
    if data.get('set_id') is not None:
        selected = _set(connection, data.get('set_id'))
        if selected['project_id'] != project['id']:
            raise ValueError('Комплект относится к другому разделу')
    else:
        selected = default_set(connection, project['id'], create=True)
    return add_requirement(connection, selected['id'], data)


def add_requirement(connection, set_id, data):
    selected = _set(connection, set_id)
    d = payload(data, (*REQUIREMENT_FIELDS, *LINK_FIELDS, 'set_id'))
    kind = d.get('kind')
    normalized = _normalize_requirement(connection, d, kind)
    if not normalized['sort_order']:
        normalized['sort_order'] = (connection.execute(
            'SELECT COALESCE(MAX(sort_order),0)+10 FROM package_requirements WHERE set_id=?',
            (selected['id'],)).fetchone()[0])
    cursor = connection.execute(
        '''INSERT INTO package_requirements
           (set_id, project_id, title, work_scope, basis, kind, act_type, attachment_type,
            state, reason, is_required, sort_order)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (selected['id'], selected['project_id'], normalized['title'], normalized['work_scope'],
         normalized['basis'], normalized['kind'], normalized['act_type'],
         normalized['attachment_type'], normalized['state'], normalized['reason'],
         normalized['is_required'], normalized['sort_order']))
    requirement = _requirement(connection, cursor.lastrowid)
    target = _target_from_data(connection, requirement, d)
    if target is not None:
        _insert_link(connection, requirement, target[0], target[1])
    log_event(connection, 'requirement-create', entity='package_requirements',
              entity_id=requirement['id'], after={'set_id': selected['id'],
                                                  'title': normalized['title']})
    return _requirement_out(connection, _requirement(connection, requirement['id']))


def set_requirement(connection, requirement_id, changes, expected):
    before = _requirement(connection, requirement_id)
    if expected is not None:
        view = {**before, **_legacy_targets(connection, requirement_id)}
        expected = ({key: value for key, value in expected.items() if key in view}
                    if isinstance(expected, dict) else expected)
        expect(view, expected)
    d = payload(changes, (*REQUIREMENT_FIELDS, *LINK_FIELDS))
    if not d:
        raise ValueError('Изменения не заданы')
    combined = {**before, **d}
    kind = combined['kind']
    if kind != before['kind']:
        if _links(connection, requirement_id):
            raise ValueError('Сначала снимите связи: вид требования меняется без автоматического переноса')
        combined['act_type'] = None
        combined['attachment_type'] = None
    normalized = _normalize_requirement(connection, combined, kind)
    target = _target_from_data(connection, {**before, 'kind': kind}, d)
    assignments = ', '.join(f'{field}=?' for field in normalized)
    connection.execute(f'UPDATE package_requirements SET {assignments} WHERE id=?',
                       (*normalized.values(), requirement_id))
    after = _requirement(connection, requirement_id)
    if target is not None:
        connection.execute('DELETE FROM package_requirement_links WHERE requirement_id=?', (requirement_id,))
        _insert_link(connection, after, target[0], target[1])
    log_event(connection, 'requirement-update', entity='package_requirements',
              entity_id=requirement_id, before={'title': before['title'], 'state': before['state']},
              after={'title': after['title'], 'state': after['state']})
    return _requirement_out(connection, _requirement(connection, requirement_id))


def delete_requirement(connection, requirement_id):
    before = _requirement(connection, requirement_id)
    connection.execute('DELETE FROM package_requirements WHERE id=?', (requirement_id,))
    log_event(connection, 'requirement-delete', entity='package_requirements',
              entity_id=requirement_id, before={'title': before['title']})
    return {'id': requirement_id, 'deleted': True}


def add_link(connection, requirement_id, data):
    requirement = _requirement(connection, requirement_id)
    d = payload(data, ('id', 'kind', *LINK_FIELDS))
    kind = d.get('kind') or requirement['kind']
    if kind != requirement['kind']:
        raise ValueError('Вид связи не совпадает с видом требования')
    target = _target_from_data(connection, requirement, d)
    if target is None:
        raise ValueError('Выберите документ для связи')
    link_id = _insert_link(connection, requirement, target[0], target[1])
    log_event(connection, 'requirement-link', entity='package_requirements',
              entity_id=requirement_id, after={'kind': target[0], 'target_id': target[1]})
    return {'link_id': link_id, 'duplicate': link_id is None,
            **(_requirement_out(connection, _requirement(connection, requirement_id)))}


def remove_link(connection, requirement_id, link_id):
    requirement = _requirement(connection, requirement_id)
    link = connection.execute('SELECT * FROM package_requirement_links WHERE id=? AND requirement_id=?',
                              (link_id, requirement_id)).fetchone()
    if link is None:
        raise NotFoundError('Связь требования не найдена')
    connection.execute('DELETE FROM package_requirement_links WHERE id=?', (link_id,))
    log_event(connection, 'requirement-unlink', entity='package_requirements',
              entity_id=requirement_id, before={'link_id': link_id})
    return _requirement_out(connection, requirement)


def missing_rows(connection, project_id, set_id=None):
    data = matrix(connection, project_id, set_id)
    rows = []
    for item in data['requirements']:
        if item['state_value'] in ('complete', 'not_applicable'):
            continue
        rows.append((len(rows) + 1, item['title'], KIND_LABELS[item['kind']],
                     'Да' if item['is_required'] else 'Нет',
                     STATE_LABELS[item['state_value']],
                     item.get('state_reason') or ''))
    return {'set': data['set'], 'rows': rows}


def execute(connection, project_id, action, data):
    if not isinstance(data, dict):
        raise ValueError('Ожидается объект данных')
    if action == 'package-set-add':
        return create_set(connection, {'project_id': project_id, **data})
    if action == 'package-set-update':
        return update_set(connection, data.get('id'),
                          {key: data[key] for key in SET_FIELDS if key in data})
    if action == 'package-set-activate':
        return activate_set(connection, data.get('id'))
    if action == 'package-set-delete':
        return delete_set(connection, data.get('id'))
    if action == 'package-delivery-add':
        return add_delivery(connection, data.get('set_id'),
                            {key: data[key] for key in DELIVERY_FIELDS if key in data})
    if action == 'package-delivery-set':
        return update_delivery(connection, data.get('id'),
                               {key: data[key] for key in DELIVERY_FIELDS if key in data})
    if action == 'package-delivery-delete':
        return delete_delivery(connection, data.get('id'))
    if action == 'requirement-add':
        return add_requirement_for_project(connection, project_id, data)
    if action == 'requirement-set':
        return set_requirement(connection, data.get('id'), data.get('changes'), data.get('expected'))
    if action == 'requirement-delete':
        return delete_requirement(connection, data.get('id'))
    if action == 'requirement-link-add':
        return add_link(connection, data.get('id'), data)
    if action == 'requirement-link-remove':
        return remove_link(connection, data.get('id'), data.get('link_id'))
    raise ValueError('Неизвестная операция с комплектом')
