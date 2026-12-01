"""Единый реестр замечаний: номер, срок, статус, история, комментарии и вложения.

Замечание принадлежит объекту; раздел, акт, выпуск, вложение или передача —
необязательная цель, не более одной. Словарь ``remark_statuses`` — единственный
источник признака «закрыто». Номер выдаётся счётчиком за год, поэтому удаление
последнего замечания не повторяет номер.
"""
import base64
import binascii
from datetime import date, datetime, timezone
from pathlib import Path
import tempfile

from .changes import log_event
from .db import calendar_date, required_text
from .errors import ConflictError, NotFoundError
from .workflow import payload

CREATE_FIELDS = (
    'object_id', 'project_id', 'act_id', 'target_release_id', 'attachment_id', 'delivery_id',
    'remark_date', 'description', 'responsible_name', 'responsible_user_id', 'due_date', 'status',
)
UPDATE_FIELDS = (
    'project_id', 'act_id', 'target_release_id', 'attachment_id', 'delivery_id',
    'remark_date', 'description', 'responsible_name', 'responsible_user_id', 'due_date',
)
TARGET_FIELDS = ('act_id', 'target_release_id', 'attachment_id', 'delivery_id')
STATUS_ADD_FIELDS = ('name', 'closing', 'sort_order')
MAX_DESCRIPTION = 5000
MAX_COMMENT = 2000
MAX_UPLOAD = 32 * 1024 * 1024


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _today():
    return date.today().isoformat()


def _actor():
    from .services.context import current_actor
    return current_actor.get()


def _require(role='editor'):
    from .services.permissions import RANK
    actor = _actor()
    if actor is None or RANK.get(actor.role, -1) < RANK[role]:
        if role == 'admin':
            raise PermissionError('Удалять замечания и менять словарь статусов может администратор')
        raise PermissionError('Наблюдателю доступен только просмотр замечаний')
    return actor


def _author(actor):
    user_id = actor.user_id if type(actor.user_id) is int else None
    name = getattr(actor, 'name', None) or (f'Пользователь {user_id}' if user_id else 'Локальный пользователь')
    return user_id, name


def _optional_id(value, label):
    if value is None or value == '':
        return None
    if type(value) is not int or value <= 0:
        raise ValueError(f'{label}: требуется положительный целый идентификатор')
    return value


def _optional_text(value, label, *, limit=None):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f'{label}: требуется текст')
    value = value.strip()
    if limit is not None and len(value) > limit:
        raise ValueError(f'{label}: не длиннее {limit} символов')
    return value or None


def _flag(value, label):
    if type(value) not in (bool, int) or value not in (0, 1):
        raise ValueError(f'{label}: требуется 0 или 1')
    return int(value)


def _project_of(connection, table, record_id, label):
    row = connection.execute(f'SELECT project_id FROM {table} WHERE id=?', (record_id,)).fetchone()
    if row is None:
        raise ValueError(f'{label} не найден')
    if row[0] is None:
        raise ValueError(f'{label} не относится к разделу')
    return row[0]


def _project_object(connection, project_id):
    row = connection.execute('SELECT object_id FROM projects WHERE id=?', (project_id,)).fetchone()
    if row is None:
        raise ValueError('Раздел не найден')
    return row[0]


def _attachment_projects(connection, attachment_id):
    rows = connection.execute(
        '''SELECT p.id, p.object_id FROM project_attachments pa JOIN projects p ON p.id=pa.project_id
           WHERE pa.attachment_id=?
           UNION SELECT p.id, p.object_id FROM act_attachments aa JOIN acts a ON a.id=aa.act_id
             JOIN projects p ON p.id=a.project_id WHERE aa.attachment_id=?
           UNION SELECT p.id, p.object_id FROM resource_attachments ra JOIN resources r ON r.id=ra.resource_id
             JOIN projects p ON p.id=r.project_id WHERE ra.attachment_id=?
           UNION SELECT p.id, p.object_id FROM scheme_attachments sa JOIN schemes s ON s.id=sa.scheme_id
             JOIN projects p ON p.id=s.project_id WHERE sa.attachment_id=?
           UNION SELECT p.id, p.object_id FROM object_attachments oa JOIN projects p ON p.object_id=oa.object_id
             WHERE oa.attachment_id=?''',
        (attachment_id,) * 5,
    ).fetchall()
    if not rows:
        raise ValueError('Вложение не связано с объектом')
    return {(row[0], row[1]) for row in rows}


def resolve_scope(connection, values, target_fields=TARGET_FIELDS):
    """Проверяет принадлежность цели объекту и выводит раздел, если он не задан."""
    object_id = _optional_id(values.get('object_id'), 'Объект')
    if object_id is None:
        raise ValueError('Укажите объект замечания')
    if not connection.execute('SELECT 1 FROM objects WHERE id=?', (object_id,)).fetchone():
        raise ValueError('Объект не найден')
    project_id = _optional_id(values.get('project_id'), 'Раздел')
    targets = {field: _optional_id(values.get(field), field) for field in target_fields}
    present = [field for field, value in targets.items() if value is not None]
    if len(present) > 1:
        raise ValueError('Замечание может относиться только к одной цели: акт, выпуск, вложение или передача')
    if project_id is not None and _project_object(connection, project_id) != object_id:
        raise ValueError('Раздел относится к другому объекту')
    if present:
        field = present[0]
        target_id = targets[field]
        if field == 'act_id':
            derived = _project_of(connection, 'acts', target_id, 'Акт')
        elif field == 'target_release_id':
            derived = _project_of(connection, 'releases', target_id, 'Выпуск')
        elif field == 'delivery_id':
            derived = _project_of(connection, 'deliveries', target_id, 'Передача')
        elif field == 'remark_id':
            linked = connection.execute('SELECT object_id, project_id FROM remarks WHERE id=?',
                                        (target_id,)).fetchone()
            if linked is None:
                raise ValueError('Связанное замечание не найдено')
            if linked[0] != object_id:
                raise ValueError('Связанное замечание относится к другому объекту')
            derived = linked[1]
        else:
            candidates = _attachment_projects(connection, target_id)
            if object_id not in {object_id_ for _, object_id_ in candidates}:
                raise ValueError('Вложение относится к другому объекту')
            if project_id is not None:
                if (project_id, object_id) not in candidates:
                    raise ValueError('Вложение не связано с выбранным разделом')
                derived = None
            else:
                projects = {project for project, object_id_ in candidates if object_id_ == object_id}
                derived = next(iter(projects)) if len(projects) == 1 else None
        if derived is not None:
            if _project_object(connection, derived) != object_id:
                raise ValueError('Цель замечания относится к другому объекту')
            if project_id is not None and project_id != derived:
                raise ValueError('Цель замечания относится к другому разделу')
            project_id = derived
    return object_id, project_id, targets


def statuses(connection):
    return [dict(row) for row in connection.execute(
        'SELECT name, sort_order, closing FROM remark_statuses ORDER BY sort_order, name'
    )]


def _status(connection, name):
    row = connection.execute('SELECT * FROM remark_statuses WHERE name=?', (name,)).fetchone()
    if row is None:
        raise ValueError('Неизвестный статус замечания')
    return dict(row)


def _default_status(connection):
    row = connection.execute('SELECT name FROM remark_statuses ORDER BY sort_order, name LIMIT 1').fetchone()
    if row is None:
        raise ValueError('Словарь статусов замечаний не заполнен')
    return row[0]


def next_number(connection, year=None):
    year = int(year or date.today().year)
    row = connection.execute(
        '''INSERT INTO remark_counters (year, last_number) VALUES (?, 1)
           ON CONFLICT(year) DO UPDATE SET last_number=last_number+1
           RETURNING last_number''', (year,)
    ).fetchone()
    return f'ЗМ-{year}-{row[0]:03d}'


def _get(connection, remark_id):
    remark_id = _optional_id(remark_id, 'Замечание')
    row = connection.execute('SELECT * FROM remarks WHERE id=?', (remark_id,)).fetchone()
    if row is None:
        raise NotFoundError('Замечание не найдено')
    return dict(row)


def _check_revision(before, expected):
    if type(expected) is not int or expected <= 0:
        raise ValueError('Укажите revision карточки замечания')
    if before['revision'] != expected:
        raise ConflictError('Карточка замечания уже изменена. Перечитайте её и повторите действие')


def _can_edit(actor, before):
    if actor.role == 'admin':
        return
    if before['author_user_id'] is None or before['author_user_id'] != actor.user_id:
        raise PermissionError('Изменить чужое замечание может только администратор')


def _history(connection, remark_id, action, *, status_from=None, status_to=None, comment=None):
    actor = _actor()
    user_id, name = _author(actor) if actor is not None else (None, 'Система')
    connection.execute(
        '''INSERT INTO remark_history (remark_id, created_at, author_user_id, author_name, action,
                                      status_from, status_to, comment)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (remark_id, _now(), user_id, name, action, status_from, status_to, comment),
    )


def _responsible_name(connection, responsible_user_id, responsible_name):
    if responsible_user_id is None:
        return responsible_name
    from .notifications import user
    account = user(connection, responsible_user_id)
    if account is None:
        return responsible_name
    if account['role'] == 'viewer':
        raise ValueError('Ответственным может быть редактор или администратор')
    return responsible_name or account['name'] or f'Пользователь {responsible_user_id}'


def _notify(connection, remark, *, kind, text, dedupe_key):
    from . import notifications
    return notifications.notify(
        connection, kind=kind, text=text, link=f"remark:{remark['id']}", dedupe_key=dedupe_key,
        object_id=remark['object_id'], project_id=remark['project_id'],
        author_user_id=remark['author_user_id'], responsible_user_id=remark['responsible_user_id'],
    )


def create(connection, data, *, source=None, enforce=True):
    actor = _require('editor') if enforce else _actor()
    d = payload(data, CREATE_FIELDS, ('object_id', 'description'))
    object_id, project_id, targets = resolve_scope(connection, d)
    description = required_text(d.get('description'), 'описание замечания')
    if len(description) > MAX_DESCRIPTION:
        raise ValueError(f'Описание замечания: не длиннее {MAX_DESCRIPTION} символов')
    remark_date = calendar_date(d.get('remark_date')) or _today()
    due_date = calendar_date(d.get('due_date'))
    if due_date and due_date < remark_date:
        raise ValueError('Срок замечания раньше даты замечания')
    status = _optional_text(d.get('status'), 'Статус') or _default_status(connection)
    status_row = _status(connection, status)
    responsible_name = _optional_text(d.get('responsible_name'), 'Ответственный', limit=150)
    responsible_user_id = _optional_id(d.get('responsible_user_id'), 'Ответственный')
    responsible_name = _responsible_name(connection, responsible_user_id, responsible_name)
    author_user_id, author_name = _author(actor) if actor is not None else (None, 'Система')
    number = next_number(connection, int(remark_date[:4]))
    now = _now()
    cursor = connection.execute(
        '''INSERT INTO remarks (object_id, project_id, act_id, target_release_id, attachment_id, delivery_id,
             number, remark_date, description, responsible_name, responsible_user_id, due_date, status,
             closed_at, author_user_id, author_name, created_at, updated_at, revision)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)''',
        (object_id, project_id, targets['act_id'], targets['target_release_id'],
         targets['attachment_id'], targets['delivery_id'], number, remark_date, description, responsible_name,
         responsible_user_id, due_date, status, remark_date if status_row['closing'] else None,
         author_user_id, author_name, now, now),
    )
    remark_id = cursor.lastrowid
    _history(connection, remark_id, 'Создано', status_to=status, comment=source)
    remark = _get(connection, remark_id)
    log_event(connection, 'remark-create', entity='remarks', entity_id=remark_id,
              after={'number': number, 'status': status})
    _notify(connection, remark, kind='remark-new',
            text=f"Новое замечание {number}: срок {due_date or 'не указан'}",
            dedupe_key=f'remark-new:{remark_id}')
    return detail(connection, remark_id)


def resolve_delivery(connection, remark_id, data, expected, *, enforce=True):
    """Закрыть замечание сдачи: только при стадии remarks и финальном выпуске."""
    from .workflow import expect, release_for_delivery
    if enforce:
        _require('editor')
    before = _get(connection, remark_id)
    if before['delivery_id'] is None:
        raise ValueError('Замечание не относится к сдаче')
    if _status(connection, before['status'])['closing']:
        raise ValueError('Замечание уже закрыто')
    delivery = connection.execute('SELECT * FROM deliveries WHERE id=?', (before['delivery_id'],)).fetchone()
    if delivery is None:
        raise ValueError('Передача не найдена')
    if delivery['status'] != 'remarks':
        raise ValueError('Сначала зарегистрируйте возврат с замечаниями через delivery-set')
    if expected is not None:
        if isinstance(expected, dict) and expected.get('status') == 'open':
            expected = {**expected, 'status': before['status']}
        if isinstance(expected, dict):
            expected = {key: value for key, value in expected.items() if key in before}
        expect(before, expected)
    d = payload(data, ('resolution', 'resolution_source', 'resolution_date', 'resolution_release_id'),
                ('resolution', 'resolution_source', 'resolution_date', 'resolution_release_id'))
    d['resolution'] = required_text(d.get('resolution'), 'что исправлено')
    d['resolution_source'] = required_text(d.get('resolution_source'), 'основание устранения')
    d['resolution_date'] = calendar_date(d.get('resolution_date'))
    if not d['resolution_date']:
        raise ValueError('Нужна дата устранения')
    last_event = connection.execute('SELECT MAX(event_date) FROM delivery_events WHERE delivery_id=?',
                                    (before['delivery_id'],)).fetchone()[0]
    if last_event and d['resolution_date'] < last_event:
        raise ValueError('Устранение раньше получения замечаний')
    release_for_delivery(connection, d['resolution_release_id'], delivery['project_id'])
    now = _now()
    connection.execute(
        """UPDATE remarks SET resolution=?, resolution_source=?, resolution_date=?,
             resolution_release_id=?, status='Устранено', closed_at=?, updated_at=?,
             revision=revision+1 WHERE id=?""",
        (d['resolution'], d['resolution_source'], d['resolution_date'],
         d['resolution_release_id'], d['resolution_date'], now, remark_id))
    _history(connection, remark_id, 'Снято замечание сдачи', status_from=before['status'],
             status_to='Устранено', comment=d['resolution'])
    after = _get(connection, remark_id)
    log_event(connection, 'remark-delivery-resolve', entity='remarks', entity_id=remark_id,
              before={'status': before['status']}, after={'status': 'Устранено',
                                                          'resolution_release_id': d['resolution_release_id']})
    _notify(connection, after, kind='remark-status',
            text=f"Замечание {after['number']}: устранено при сдаче",
            dedupe_key=f"remark-delivery:{remark_id}:{after['revision']}")
    return detail(connection, remark_id)


def update(connection, remark_id, changes, expected):
    actor = _require('editor')
    before = _get(connection, remark_id)
    _check_revision(before, expected)
    _can_edit(actor, before)
    d = payload(changes, UPDATE_FIELDS)
    if not d:
        raise ValueError('Изменения не заданы')
    combined = {**before, **d}
    object_id, project_id, _targets = resolve_scope(connection, combined)
    normalized = {}
    if 'description' in d:
        normalized['description'] = required_text(d.get('description'), 'описание замечания')
        if len(normalized['description']) > MAX_DESCRIPTION:
            raise ValueError(f'Описание замечания: не длиннее {MAX_DESCRIPTION} символов')
    if 'remark_date' in d:
        normalized['remark_date'] = calendar_date(d.get('remark_date')) or before['remark_date']
    if 'due_date' in d:
        normalized['due_date'] = calendar_date(d.get('due_date'))
        effective_date = normalized.get('remark_date', before['remark_date'])
        if normalized['due_date'] and normalized['due_date'] < effective_date:
            raise ValueError('Срок замечания раньше даты замечания')
    if 'responsible_name' in d:
        normalized['responsible_name'] = _optional_text(d.get('responsible_name'), 'Ответственный', limit=150)
    responsible_changed = False
    if 'responsible_user_id' in d:
        user_id = _optional_id(d.get('responsible_user_id'), 'Ответственный')
        normalized['responsible_user_id'] = user_id
        normalized['responsible_name'] = _responsible_name(
            connection, user_id, normalized.get('responsible_name', before['responsible_name'])
        )
        responsible_changed = user_id != before['responsible_user_id'] and user_id is not None
    if {'act_id', 'target_release_id', 'attachment_id', 'delivery_id'} & set(d):
        for field in TARGET_FIELDS:
            if field in d:
                normalized[field] = _optional_id(d.get(field), field)
    normalized['project_id'] = project_id
    normalized['updated_at'] = _now()
    normalized['revision'] = before['revision'] + 1
    assignments = ', '.join(f'{field}=?' for field in normalized)
    connection.execute(f'UPDATE remarks SET {assignments} WHERE id=?', (*normalized.values(), remark_id))
    after = _get(connection, remark_id)
    _history(connection, remark_id, 'Изменено')
    log_event(connection, 'remark-update', entity='remarks', entity_id=remark_id,
              before={'description': before['description'], 'due_date': before['due_date'],
                      'responsible_user_id': before['responsible_user_id']},
              after={'description': after['description'], 'due_date': after['due_date'],
                     'responsible_user_id': after['responsible_user_id']})
    if responsible_changed:
        _notify(connection, after, kind='remark-assigned',
                text=f"Замечание {after['number']}: вы назначены ответственным",
                dedupe_key=f"remark-assigned:{remark_id}:{after['revision']}")
    return detail(connection, remark_id)


def set_status(connection, remark_id, status, comment=None, expected=None):
    _require('editor')
    before = _get(connection, remark_id)
    _check_revision(before, expected)
    name = _optional_text(status, 'Статус')
    if not name:
        raise ValueError('Выберите статус замечания')
    status_row = _status(connection, name)
    if name == before['status']:
        raise ValueError('Замечание уже в этом статусе')
    comment = _optional_text(comment, 'Комментарий', limit=MAX_COMMENT)
    closed_at = (before['closed_at'] or _today()) if status_row['closing'] else None
    connection.execute(
        'UPDATE remarks SET status=?, closed_at=?, updated_at=?, revision=revision+1 WHERE id=?',
        (name, closed_at, _now(), remark_id),
    )
    _history(connection, remark_id, 'Смена статуса', status_from=before['status'],
             status_to=name, comment=comment)
    after = _get(connection, remark_id)
    log_event(connection, 'remark-status', entity='remarks', entity_id=remark_id,
              before={'status': before['status']}, after={'status': name})
    suffix = f' ({comment})' if comment else ''
    _notify(connection, after, kind='remark-status',
            text=f"Замечание {after['number']}: статус «{name}»{suffix}".strip(),
            dedupe_key=f"remark-status:{remark_id}:{after['revision']}")
    return detail(connection, remark_id)


def add_comment(connection, remark_id, text):
    _require('editor')
    _get(connection, remark_id)
    value = required_text(text, 'комментарий')
    if len(value) > MAX_COMMENT:
        raise ValueError(f'Комментарий: не длиннее {MAX_COMMENT} символов')
    actor = _actor()
    user_id, name = _author(actor)
    created_at = _now()
    cursor = connection.execute(
        '''INSERT INTO remark_comments (remark_id, text, author_user_id, author_name, created_at)
           VALUES (?, ?, ?, ?, ?)''', (remark_id, value, user_id, name, created_at),
    )
    _history(connection, remark_id, 'Комментарий', comment=value)
    log_event(connection, 'remark-comment', entity='remarks', entity_id=remark_id)
    return {'id': cursor.lastrowid, 'remark_id': remark_id, 'text': value,
            'author_name': name, 'created_at': created_at}


def attach_file(connection, remark_id, attachment_id):
    _require('editor')
    _get(connection, remark_id)
    attachment_id = _optional_id(attachment_id, 'Вложение')
    attachment = connection.execute('SELECT * FROM attachments WHERE id=?', (attachment_id,)).fetchone()
    if attachment is None:
        raise ValueError('Файл не найден в архиве оригиналов')
    cursor = connection.execute(
        'INSERT OR IGNORE INTO remark_attachments (remark_id, attachment_id) VALUES (?, ?)',
        (remark_id, attachment_id),
    )
    duplicate = cursor.rowcount == 0
    if not duplicate:
        _history(connection, remark_id, 'Добавлено вложение', comment=attachment['original_name'])
        log_event(connection, 'remark-attachment', entity='remarks', entity_id=remark_id,
                  after={'attachment_id': attachment_id})
    return {'attachment_id': attachment_id, 'duplicate': duplicate}


def attach_upload(connection, remark_id, *, name, content, archive_root):
    _require('editor')
    _get(connection, remark_id)
    if not isinstance(name, str) or not name.strip() or '/' in name or '\\' in name or name in ('.', '..'):
        raise ValueError('Недопустимое имя файла')
    try:
        raw = base64.b64decode(content, validate=True)
    except (binascii.Error, TypeError, ValueError) as error:
        raise ValueError('Не удалось прочитать файл вложения') from error
    if len(raw) > MAX_UPLOAD:
        raise ValueError('Файл вложения больше 32 МБ')
    from .archive import import_file
    with tempfile.TemporaryDirectory(prefix='itd-remark-') as folder:
        source = Path(folder) / name
        source.write_bytes(raw)
        result = import_file(connection, archive_root=archive_root, source=source,
                             doc_type='other', title=name)
    attached = attach_file(connection, remark_id, result['id'])
    return {'attachment_id': result['id'], 'duplicate_hash': result['duplicate'],
            'duplicate': attached['duplicate']}


def delete(connection, remark_id):
    _require('admin')
    before = _get(connection, remark_id)
    from . import notifications
    notifications.forget_link(connection, f'remark:{remark_id}')
    log_event(connection, 'remark-delete', entity='remarks', entity_id=remark_id,
              before={'number': before['number'], 'description': before['description'],
                      'status': before['status']})
    connection.execute('DELETE FROM remarks WHERE id=?', (remark_id,))
    return {'id': remark_id, 'deleted': True}


def add_status(connection, data):
    _require('admin')
    d = payload(data, STATUS_ADD_FIELDS, ('name',))
    name = required_text(d.get('name'), 'название статуса')
    if len(name) > 100:
        raise ValueError('Название статуса: не длиннее 100 символов')
    closing = _flag(d.get('closing', 0), 'Закрывающий статус')
    sort_order = d.get('sort_order', 0)
    if type(sort_order) is not int:
        raise ValueError('Порядок статуса: требуется целое число')
    if connection.execute('SELECT 1 FROM remark_statuses WHERE name=?', (name,)).fetchone():
        raise ValueError('Такой статус уже есть в словаре')
    connection.execute('INSERT INTO remark_statuses (name, sort_order, closing) VALUES (?, ?, ?)',
                       (name, sort_order, closing))
    log_event(connection, 'remark-status-add', entity='remark_statuses')
    return {'statuses': statuses(connection)}


def _row_value(row, key):
    return row[key] if key in row.keys() else None


def _display_date(value):
    try:
        return date.fromisoformat(value).strftime('%d.%m.%Y')
    except (TypeError, ValueError):
        return ''


def _target_label(row):
    if row['act_id'] is not None:
        parts = [part for part in (row['act_num'], row['act_type']) if part]
        return 'Документ ' + ' · '.join(parts) if parts else 'Документ'
    if row['target_release_id'] is not None:
        name = row['release_path'] or ''
        return 'Выпуск ' + Path(name).name if name else 'Выпуск'
    if row['attachment_id'] is not None:
        return ('Вложение ' + row['attachment_name']) if row['attachment_name'] else 'Вложение'
    if row['delivery_id'] is not None:
        number = _row_value(row, 'delivery_number')
        text = 'Передача № ' + str(number if number is not None else row['delivery_id'])
        event_date = _display_date(_row_value(row, 'delivery_date'))
        return text + (' от ' + event_date if event_date else '')
    return ''


def _select_rows(connection, where='', parameters=(), limit=None):
    sql = '''WITH first_event AS (
                  SELECT delivery_id, MIN(event_date) AS event_date
                  FROM delivery_events GROUP BY delivery_id
              ), delivery_numbers AS (
                  SELECT d.id, f.event_date,
                         ROW_NUMBER() OVER (PARTITION BY d.project_id
                           ORDER BY COALESCE(f.event_date,'9999-12-31'), d.id) AS number
                  FROM deliveries d LEFT JOIN first_event f ON f.delivery_id=d.id
              )
           SELECT r.*, s.closing,
                  o.name AS object_name,
                  p.section_code, p.name AS project_name,
                  a.act_num, a.act_type,
                  rel.path AS release_path,
                  att.original_name AS attachment_name,
                  dn.number AS delivery_number, dn.event_date AS delivery_date
           FROM remarks r
           JOIN objects o ON o.id=r.object_id
           JOIN remark_statuses s ON s.name=r.status
           LEFT JOIN projects p ON p.id=r.project_id
           LEFT JOIN acts a ON a.id=r.act_id
           LEFT JOIN releases rel ON rel.id=r.target_release_id
           LEFT JOIN attachments att ON att.id=r.attachment_id
           LEFT JOIN delivery_numbers dn ON dn.id=r.delivery_id
           ''' + where + ' ORDER BY r.remark_date DESC, r.id DESC'
    if limit is not None:
        sql += ' LIMIT ?'
        parameters = (*parameters, limit)
    return connection.execute(sql, parameters).fetchall()


def _row(record):
    item = dict(record)
    item['closing'] = int(record['closing'])
    item['target_label'] = _target_label(record)
    item['project_label'] = (
        f"{record['section_code']} «{record['project_name']}»"
        if record['project_id'] is not None and record['section_code'] else ''
    )
    item['overdue'] = bool(
        not item['closing'] and item['due_date'] and item['due_date'] < _today()
    )
    return item


def _filters(values):
    conditions = []
    parameters = []
    object_id = values.get('object_id')
    if object_id not in (None, '', 'all'):
        conditions.append('r.object_id=?')
        parameters.append(_optional_id(object_id, 'Объект'))
    project_id = values.get('project_id')
    if project_id not in (None, '', 'all'):
        conditions.append('r.project_id=?')
        parameters.append(_optional_id(project_id, 'Раздел'))
    status = values.get('status')
    if status not in (None, '', 'all'):
        conditions.append('r.status=?')
        parameters.append(status)
    query = values.get('q')
    if query:
        like = f"%{query.strip()}%"
        conditions.append("(r.description LIKE ? OR r.number LIKE ? OR COALESCE(r.responsible_name,'') LIKE ?)")
        parameters.extend((like, like, like))
    if values.get('overdue') in (True, 1, '1', 'true'):
        conditions.append("s.closing=0 AND r.due_date IS NOT NULL AND r.due_date < date('now','localtime')")
    return (' WHERE ' + ' AND '.join(conditions)) if conditions else '', tuple(parameters)


def list_rows(connection, values=None):
    values = values or {}
    where, parameters = _filters(values)
    limit = values.get('limit', 200)
    if type(limit) is not int or limit <= 0:
        limit = 200
    limit = min(limit, 500)
    rows = _select_rows(connection, where, parameters, limit)
    counter_where, counter_parameters = _filters({
        key: value for key, value in values.items() if key not in ('status', 'overdue', 'limit')
    })
    counters = connection.execute(
        '''SELECT COUNT(*) AS total,
                  COALESCE(SUM(CASE WHEN s.closing=0 THEN 1 ELSE 0 END),0) AS open,
                  COALESCE(SUM(CASE WHEN s.closing=0 AND r.due_date IS NOT NULL
                       AND r.due_date < date('now','localtime') THEN 1 ELSE 0 END),0) AS overdue,
                  COALESCE(SUM(CASE WHEN s.closing=1 THEN 1 ELSE 0 END),0) AS closed
           FROM remarks r JOIN remark_statuses s ON s.name=r.status''' + counter_where,
        counter_parameters,
    ).fetchone()
    return {'remarks': [_row(record) for record in rows],
            'counters': dict(counters), 'statuses': statuses(connection)}


def history(connection, remark_id):
    _get(connection, remark_id)
    return [dict(row) for row in connection.execute(
        '''SELECT id, created_at, author_user_id, author_name, action, status_from, status_to, comment
           FROM remark_history WHERE remark_id=? ORDER BY id DESC''', (remark_id,)
    )]


def detail(connection, remark_id):
    remark_id = _optional_id(remark_id, 'Замечание')
    records = _select_rows(connection, ' WHERE r.id=?', (remark_id,))
    if not records:
        raise NotFoundError('Замечание не найдено')
    item = _row(records[0])
    item['comments'] = [dict(row) for row in connection.execute(
        '''SELECT id, text, author_user_id, author_name, created_at
           FROM remark_comments WHERE remark_id=? ORDER BY id''', (remark_id,)
    )]
    item['attachments'] = [dict(row) for row in connection.execute(
        '''SELECT a.id, a.original_name, a.title, a.doc_type, a.byte_size, a.sha256
           FROM remark_attachments ra JOIN attachments a ON a.id=ra.attachment_id
           WHERE ra.remark_id=? ORDER BY a.id''', (remark_id,)
    )]
    item['history'] = history(connection, remark_id)
    actor = _actor()
    role = actor.role if actor is not None else 'viewer'
    can_write = role in ('editor', 'admin')
    can_edit = role == 'admin' or (
        can_write and actor is not None and item['author_user_id'] == actor.user_id
    )
    item['capabilities'] = {'write': can_write, 'edit': can_edit, 'delete': role == 'admin'}
    item['statuses'] = statuses(connection)
    return item


def execute(connection, action, data, *, archive_root=None):
    """Одна разрешённая операция реестра; используется ручными входами и CLI."""
    if not isinstance(data, dict):
        raise ValueError('Ожидается объект данных')
    if action == 'remark-create':
        return create(connection, data)
    if action == 'remark-update':
        return update(connection, data.get('id'), data.get('changes'), data.get('expected'))
    if action == 'remark-status':
        return set_status(connection, data.get('id'), data.get('status'),
                          data.get('comment'), data.get('expected'))
    if action == 'remark-comment':
        return add_comment(connection, data.get('id'), data.get('text'))
    if action == 'remark-file':
        if data.get('attachment_id') is not None:
            return attach_file(connection, data.get('id'), data.get('attachment_id'))
        if archive_root is None:
            database = next((row[2] for row in connection.execute('PRAGMA database_list') if row[1] == 'main'), '')
            archive_root = Path(database).parent / 'archive'
        return attach_upload(connection, data.get('id'), name=data.get('name'),
                             content=data.get('content'), archive_root=archive_root)
    if action == 'remark-delete':
        return delete(connection, data.get('id'))
    if action == 'remark-status-add':
        return add_status(connection, data)
    raise ValueError('Неизвестная операция с замечаниями')
