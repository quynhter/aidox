"""Задачи: поручения по объекту с исполнителем, сроком, статусом и связью.

Исполнитель и автор — пользователи отдельной БД accounts: хранится id и снимок
имени, поэтому удаление пользователя не ломает задачу. Переходы проверяются
на сервере; смена исполнителя сбрасывает выполнение в «Новая» и увеличивает
версию, чтобы открытая карточка не перезаписала чужие изменения.
"""
from datetime import date, datetime, timezone
from pathlib import Path

from .changes import log_event
from .db import calendar_date, required_text
from .errors import ConflictError, NotFoundError
from .remarks import resolve_scope
from .workflow import payload

PRIORITIES = ('Низкий', 'Обычный', 'Высокий', 'Срочный')
STATUSES = ('Новая', 'В работе', 'На проверке', 'Выполнена', 'Отменена')
CLOSED = frozenset(('Выполнена', 'Отменена'))
TARGET_FIELDS = ('act_id', 'target_release_id', 'attachment_id', 'remark_id')
CREATE_FIELDS = ('object_id', 'project_id', 'title', 'description', 'assignee_user_id',
                 'due_date', 'priority', *TARGET_FIELDS)
UPDATE_FIELDS = ('project_id', 'title', 'description', 'assignee_user_id',
                 'due_date', 'priority', *TARGET_FIELDS)
MAX_TITLE = 240
MAX_DESCRIPTION = 10000
MAX_COMMENT = 5000
LABELS = {
    'title': 'Название', 'description': 'Описание', 'assignee_user_id': 'Исполнитель',
    'due_date': 'Срок', 'priority': 'Приоритет', 'project_id': 'Раздел',
    'act_id': 'Документ', 'target_release_id': 'Выпуск', 'attachment_id': 'Вложение',
    'remark_id': 'Замечание',
}
EVENTS = {
    'start': 'Работа начата', 'claim': 'Задача взята в работу', 'submit': 'Задача на проверке',
    'accept': 'Результат принят', 'return': 'Возврат на доработку', 'cancel': 'Задача отменена',
}
SORTS = {
    'due': 't.due_date IS NULL, t.due_date, t.id DESC',
    'updated': 't.updated_at DESC, t.id DESC',
    'title': 't.title COLLATE NOCASE, t.id',
    'priority': ("CASE t.priority WHEN 'Срочный' THEN 0 WHEN 'Высокий' THEN 1 "
                 "WHEN 'Обычный' THEN 2 ELSE 3 END, t.id"),
}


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
        raise PermissionError('Наблюдателю доступен только просмотр задач')
    return actor


def _user_id(actor):
    return actor.user_id if actor is not None and type(actor.user_id) is int else None


def _name(actor):
    user_id = _user_id(actor)
    return (getattr(actor, 'name', None) or (f'Пользователь {user_id}' if user_id else 'Локальный пользователь')
            if actor is not None else 'Система')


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


def _assignee_name(connection, user_id):
    from .notifications import account_users
    accounts = account_users(connection)
    account = next((item for item in accounts if item['id'] == user_id), None)
    if account is None or account['role'] not in ('editor', 'admin'):
        raise ValueError('Исполнитель недоступен: выберите редактора или администратора')
    return account['name'] or f'Пользователь {user_id}'


def _get(connection, task_id):
    task_id = _optional_id(task_id, 'Задача')
    row = connection.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    if row is None:
        raise NotFoundError('Задача не найдена')
    return dict(row)


def check_version(task, expected):
    if type(expected) is not int or expected <= 0:
        raise ValueError('Укажите version карточки задачи')
    if task['version'] != expected:
        raise ConflictError('Карточка задачи уже изменена. Перечитайте её и повторите действие')


def capabilities(actor, task):
    role = actor.role if actor is not None else 'viewer'
    user_id = _user_id(actor)
    admin = role == 'admin'
    creator = user_id is not None and task['creator_user_id'] == user_id
    assignee = user_id is not None and task['assignee_user_id'] == user_id
    active = task['status'] not in CLOSED
    manage = admin or creator
    execute = admin or assignee
    actions = []
    if task['status'] == 'Новая':
        if task['assignee_user_id'] is None:
            if role in ('editor', 'admin'):
                actions.append({'key': 'claim', 'label': 'Взять в работу', 'to': 'В работе'})
        elif execute:
            actions.append({'key': 'start', 'label': 'Начать работу', 'to': 'В работе'})
    elif task['status'] == 'В работе':
        if execute:
            actions.append({'key': 'submit', 'label': 'Передать на проверку', 'to': 'На проверке'})
    elif task['status'] == 'На проверке':
        if manage:
            actions.append({'key': 'accept', 'label': 'Принять результат', 'to': 'Выполнена'})
            actions.append({'key': 'return', 'label': 'Вернуть на доработку', 'to': 'В работе'})
    if active and manage:
        actions.append({'key': 'cancel', 'label': 'Отменить задачу', 'to': 'Отменена'})
    return {'edit': active and manage, 'comment': role in ('editor', 'admin') and (manage or assignee),
            'write': role in ('editor', 'admin'), 'delete': False, 'actions': actions}


def _history(connection, task_id, event, *, before=None, after=None, reason=None):
    actor = _actor()
    connection.execute(
        '''INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                                    before_value, after_value, reason)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (task_id, _now(), _user_id(actor) if actor is not None else None,
         _name(actor) if actor is not None else 'Система', event,
         None if before is None else str(before), None if after is None else str(after), reason),
    )


def _notify(connection, task, *, kind, text, event, recipients):
    from . import notifications
    unique = [user_id for user_id in dict.fromkeys(recipients) if type(user_id) is int and user_id > 0]
    notifications.notify_users(
        connection, unique, kind=kind, text=text, link=f"task:{task['id']}",
        dedupe_key=f"task:{task['id']}:{task['version']}:{event}",
        object_id=task['object_id'], project_id=task['project_id'],
    )


def create(connection, data):
    actor = _require('editor')
    d = payload(data, CREATE_FIELDS, ('object_id', 'title'))
    object_id, project_id, targets = resolve_scope(connection, d, TARGET_FIELDS)
    title = required_text(d.get('title'), 'название задачи')
    if len(title) > MAX_TITLE:
        raise ValueError(f'Название задачи: не длиннее {MAX_TITLE} символов')
    description = _optional_text(d.get('description'), 'Описание', limit=MAX_DESCRIPTION) or ''
    due_date = calendar_date(d.get('due_date'))
    priority = _optional_text(d.get('priority'), 'Приоритет') or 'Обычный'
    if priority not in PRIORITIES:
        raise ValueError('Неизвестный приоритет задачи')
    assignee_user_id = _optional_id(d.get('assignee_user_id'), 'Исполнитель')
    assignee_name = _assignee_name(connection, assignee_user_id) if assignee_user_id is not None else None
    now = _now()
    cursor = connection.execute(
        '''INSERT INTO tasks (object_id, project_id, title, description, assignee_user_id,
             assignee_name, creator_user_id, creator_name, due_date, priority, status,
             act_id, target_release_id, attachment_id, remark_id, version, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Новая', ?, ?, ?, ?, 1, ?, ?)''',
        (object_id, project_id, title, description, assignee_user_id, assignee_name,
         _user_id(actor), _name(actor), due_date, priority,
         targets['act_id'], targets['target_release_id'], targets['attachment_id'],
         targets['remark_id'], now, now),
    )
    task_id = cursor.lastrowid
    _history(connection, task_id, 'Создана задача', after='Новая')
    task = _get(connection, task_id)
    log_event(connection, 'task-create', entity='tasks', entity_id=task_id,
              after={'status': 'Новая', 'assignee_user_id': assignee_user_id})
    if assignee_user_id is not None:
        _notify(connection, task, kind='task-new', event='Создана задача',
                text=f"Назначена задача: {title}", recipients=[assignee_user_id])
    return detail(connection, task_id)


def update(connection, task_id, changes, expected):
    actor = _require('editor')
    task = _get(connection, task_id)
    check_version(task, expected)
    rights = capabilities(actor, task)
    if not rights['edit']:
        raise PermissionError('Изменить задачу может автор или администратор')
    if task['status'] in CLOSED:
        raise ValueError('Завершённую задачу нельзя изменить')
    d = payload(changes, UPDATE_FIELDS)
    if not d:
        raise ValueError('Изменения не заданы')
    combined = {**task, **d}
    object_id, project_id, targets = resolve_scope(connection, combined, TARGET_FIELDS)
    normalized = {}
    if 'title' in d:
        normalized['title'] = required_text(d.get('title'), 'название задачи')
        if len(normalized['title']) > MAX_TITLE:
            raise ValueError(f'Название задачи: не длиннее {MAX_TITLE} символов')
    if 'description' in d:
        normalized['description'] = _optional_text(d.get('description'), 'Описание',
                                                   limit=MAX_DESCRIPTION) or ''
    if 'due_date' in d:
        normalized['due_date'] = calendar_date(d.get('due_date'))
    if 'priority' in d:
        priority = _optional_text(d.get('priority'), 'Приоритет') or 'Обычный'
        if priority not in PRIORITIES:
            raise ValueError('Неизвестный приоритет задачи')
        normalized['priority'] = priority
    assignee_changed = False
    if 'assignee_user_id' in d:
        assignee_user_id = _optional_id(d.get('assignee_user_id'), 'Исполнитель')
        if assignee_user_id != task['assignee_user_id']:
            normalized['assignee_user_id'] = assignee_user_id
            normalized['assignee_name'] = (
                _assignee_name(connection, assignee_user_id) if assignee_user_id is not None else None
            )
            assignee_changed = True
    for field in TARGET_FIELDS:
        if field in d:
            normalized[field] = targets[field]
    normalized['project_id'] = project_id
    if assignee_changed and task['status'] not in CLOSED:
        normalized['status'] = 'Новая'
    changed = [field for field, value in normalized.items()
               if field not in ('status', 'version', 'updated_at', 'assignee_name')
               and value != task[field]]
    if not changed and not assignee_changed:
        return detail(connection, task_id)
    normalized['version'] = task['version'] + 1
    normalized['updated_at'] = _now()
    assignments = ', '.join(f'{field}=?' for field in normalized)
    connection.execute(f'UPDATE tasks SET {assignments} WHERE id=?', (*normalized.values(), task_id))
    for field in changed:
        before = task[field]
        after = normalized[field]
        if field in ('assignee_user_id',):
            before, after = task['assignee_name'], normalized.get('assignee_name')
        _history(connection, task_id, LABELS[field], before=before, after=after)
    if assignee_changed and task['status'] != normalized.get('status', task['status']):
        _history(connection, task_id, 'Статус', before=task['status'], after=normalized['status'],
                 reason='Смена исполнителя')
    after_task = _get(connection, task_id)
    log_event(connection, 'task-update', entity='tasks', entity_id=task_id,
              before={'title': task['title'], 'assignee_user_id': task['assignee_user_id']},
              after={'title': after_task['title'], 'assignee_user_id': after_task['assignee_user_id']})
    if assignee_changed and after_task['assignee_user_id'] is not None:
        _notify(connection, after_task, kind='task-assigned', event='Изменён исполнитель',
                text=f"Вы назначены исполнителем: {after_task['title']}",
                recipients=[after_task['assignee_user_id']])
    return detail(connection, task_id)


def transition(connection, task_id, action, reason=None, expected=None):
    actor = _require('editor')
    task = _get(connection, task_id)
    check_version(task, expected)
    action = _optional_text(action, 'действие')
    allowed = {item['key']: item for item in capabilities(actor, task)['actions']}
    if action not in allowed:
        raise PermissionError('Действие с этой задачей недоступно')
    reason = _optional_text(reason, 'пояснение', limit=2000)
    if action == 'return' and not reason:
        raise ValueError('Укажите причину возврата на доработку')
    normalized = {'status': allowed[action]['to'], 'version': task['version'] + 1,
                  'updated_at': _now()}
    if action == 'claim':
        user_id = _user_id(actor)
        if user_id is None:
            raise ValueError('Войдите пользователем, чтобы взять задачу в работу')
        normalized['assignee_user_id'] = user_id
        normalized['assignee_name'] = _name(actor)
    assignments = ', '.join(f'{field}=?' for field in normalized)
    connection.execute(f'UPDATE tasks SET {assignments} WHERE id=?', (*normalized.values(), task_id))
    _history(connection, task_id, EVENTS[action], before=task['status'], after=normalized['status'],
             reason=reason)
    if action == 'claim':
        _history(connection, task_id, LABELS['assignee_user_id'],
                 before=task['assignee_name'], after=normalized['assignee_name'])
    after_task = _get(connection, task_id)
    log_event(connection, 'task-transition', entity='tasks', entity_id=task_id,
              before={'status': task['status']}, after={'status': after_task['status'], 'action': action})
    recipients = {
        'claim': [task['creator_user_id']],
        'submit': [task['creator_user_id']],
        'accept': [task['assignee_user_id']],
        'return': [task['assignee_user_id']],
        'cancel': [task['assignee_user_id']],
    }.get(action, [])
    _notify(connection, after_task, kind='task-status', event=EVENTS[action],
            text=f"{EVENTS[action]}: {after_task['title']}", recipients=recipients)
    return detail(connection, task_id)


def add_comment(connection, task_id, text):
    actor = _require('editor')
    task = _get(connection, task_id)
    if not capabilities(actor, task)['comment']:
        raise PermissionError('Комментировать задачу может автор, исполнитель или администратор')
    value = required_text(text, 'комментарий')
    if len(value) > MAX_COMMENT:
        raise ValueError(f'Комментарий: не длиннее {MAX_COMMENT} символов')
    created_at = _now()
    cursor = connection.execute(
        '''INSERT INTO task_comments (task_id, text, author_user_id, author_name, created_at)
           VALUES (?, ?, ?, ?, ?)''',
        (task_id, value, _user_id(actor), _name(actor), created_at),
    )
    _history(connection, task_id, 'Комментарий', after=value)
    log_event(connection, 'task-comment', entity='tasks', entity_id=task_id)
    return {'id': cursor.lastrowid, 'task_id': task_id, 'text': value,
            'author_name': _name(actor), 'created_at': created_at}


def _target_label(row):
    if row['act_id'] is not None:
        parts = [part for part in (row['act_num'], row['form_name'] or row['act_type']) if part]
        return 'Документ ' + ' · '.join(parts) if parts else 'Документ'
    if row['target_release_id'] is not None:
        name = row['release_path'] or ''
        return ('Выпуск ' + Path(name).name) if name else 'Выпуск'
    if row['attachment_id'] is not None:
        name = row['attachment_title'] or row['attachment_name']
        return ('Вложение ' + name) if name else 'Вложение'
    if row['remark_id'] is not None:
        return 'Замечание ' + (row['remark_number'] or str(row['remark_id']))
    return ''


SELECT = '''SELECT t.*, o.name AS object_name, p.section_code, p.name AS project_name,
                  a.act_num, a.act_type, dt.name AS form_name,
                  rel.path AS release_path,
                  att.original_name AS attachment_name, att.title AS attachment_title,
                  r.number AS remark_number
           FROM tasks t
           JOIN objects o ON o.id=t.object_id
           LEFT JOIN projects p ON p.id=t.project_id
           LEFT JOIN acts a ON a.id=t.act_id
           LEFT JOIN document_types dt ON dt.code=a.act_type
           LEFT JOIN releases rel ON rel.id=t.target_release_id
           LEFT JOIN attachments att ON att.id=t.attachment_id
           LEFT JOIN remarks r ON r.id=t.remark_id'''


def _row_out(record):
    item = dict(record)
    item['target_label'] = _target_label(record)
    item['project_label'] = (
        f"{record['section_code']} «{record['project_name']}»"
        if record['project_id'] is not None and record['section_code'] else ''
    )
    item['overdue'] = bool(
        item['status'] not in CLOSED and item['due_date'] and item['due_date'] < _today()
    )
    return item


def _filters(connection, values):
    connection.create_function('task_fold', 1,
                               lambda value: str(value or '').lower(), deterministic=True)
    conditions = []
    parameters = []
    object_id = values.get('object_id')
    if object_id not in (None, '', 'all'):
        conditions.append('t.object_id=?')
        parameters.append(_optional_id(object_id, 'Объект'))
    project_id = values.get('project_id')
    if project_id not in (None, '', 'all'):
        conditions.append('t.project_id=?')
        parameters.append(_optional_id(project_id, 'Раздел'))
    status = values.get('status')
    if status not in (None, '', 'all'):
        if status not in STATUSES:
            raise ValueError('Неизвестный статус задачи')
        conditions.append('t.status=?')
        parameters.append(status)
    priority = values.get('priority')
    if priority not in (None, '', 'all'):
        if priority not in PRIORITIES:
            raise ValueError('Неизвестный приоритет задачи')
        conditions.append('t.priority=?')
        parameters.append(priority)
    query = values.get('q')
    if query:
        conditions.append("instr(task_fold(t.title || ' ' || t.description), ?) > 0")
        parameters.append(str(query).strip().lower())
    if values.get('overdue') in (True, 1, '1', 'true'):
        conditions.append("t.status NOT IN ('Выполнена','Отменена') AND t.due_date IS NOT NULL "
                          "AND t.due_date < date('now','localtime')")
    scope = values.get('scope')
    if scope == 'mine':
        user_id = values.get('user_id')
        if type(user_id) is not int:
            conditions.append('0')
        else:
            conditions.append('t.assignee_user_id=?')
            parameters.append(user_id)
    elif scope == 'created':
        user_id = values.get('user_id')
        if type(user_id) is not int:
            conditions.append('0')
        else:
            conditions.append('t.creator_user_id=?')
            parameters.append(user_id)
    return (' WHERE ' + ' AND '.join(conditions)) if conditions else '', tuple(parameters)


def _counters(connection, where, parameters):
    row = connection.execute(
        '''SELECT COUNT(*) AS total,
                  COALESCE(SUM(CASE WHEN t.status NOT IN ('Выполнена','Отменена') THEN 1 ELSE 0 END),0) AS active,
                  COALESCE(SUM(CASE WHEN t.status NOT IN ('Выполнена','Отменена') AND t.due_date IS NOT NULL
                       AND t.due_date < date('now','localtime') THEN 1 ELSE 0 END),0) AS overdue,
                  COALESCE(SUM(CASE WHEN t.status='На проверке' THEN 1 ELSE 0 END),0) AS review,
                  COALESCE(SUM(CASE WHEN t.status='Выполнена' THEN 1 ELSE 0 END),0) AS done
           FROM tasks t''' + where, parameters).fetchone()
    return dict(row)


def summary(connection, values=None):
    values = values or {}
    where, parameters = _filters(connection, values)
    return _counters(connection, where, parameters)


def list_rows(connection, values=None):
    values = values or {}
    where, parameters = _filters(connection, values)
    total = connection.execute('SELECT COUNT(*) FROM tasks t' + where, parameters).fetchone()[0]
    limit = values.get('limit', 50)
    if type(limit) is not int or limit <= 0:
        limit = 50
    limit = min(limit, 100)
    page = values.get('page', 1)
    if type(page) is not int or page <= 0:
        page = 1
    sort = SORTS.get(values.get('sort') or 'due', SORTS['due'])
    rows = connection.execute(
        SELECT + where + ' ORDER BY ' + sort + ' LIMIT ? OFFSET ?',
        (*parameters, limit, (page - 1) * limit),
    ).fetchall()
    counter_where, counter_parameters = _filters(connection, {
        key: value for key, value in values.items()
        if key not in ('status', 'priority', 'sort', 'page', 'limit', 'overdue')
    })
    return {'tasks': [_row_out(row) for row in rows],
            'counters': _counters(connection, counter_where, counter_parameters),
            'total': total, 'page': page, 'page_size': limit,
            'statuses': list(STATUSES), 'priorities': list(PRIORITIES)}


def history(connection, task_id):
    _get(connection, task_id)
    return [dict(row) for row in connection.execute(
        '''SELECT id, created_at, actor_user_id, actor_name, event, before_value, after_value, reason
           FROM task_history WHERE task_id=? ORDER BY id DESC''', (task_id,))]


def detail(connection, task_id):
    task_id = _optional_id(task_id, 'Задача')
    records = connection.execute(SELECT + ' WHERE t.id=?', (task_id,)).fetchall()
    if not records:
        raise NotFoundError('Задача не найдена')
    item = _row_out(records[0])
    item['comments'] = [dict(row) for row in connection.execute(
        '''SELECT id, text, author_user_id, author_name, created_at
           FROM task_comments WHERE task_id=? ORDER BY id''', (task_id,))]
    item['history'] = history(connection, task_id)
    item['capabilities'] = capabilities(_actor(), item)
    item['statuses'] = list(STATUSES)
    item['priorities'] = list(PRIORITIES)
    return item


def targets(connection, object_id):
    object_id = _optional_id(object_id, 'Объект')
    if not connection.execute('SELECT 1 FROM objects WHERE id=?', (object_id,)).fetchone():
        raise ValueError('Объект не найден')
    acts = [{'id': row['id'], 'kind': 'act',
             'label': f"Документ {row['act_num']}. {row['form_name'] or row['act_type']}"}
            for row in connection.execute(
                '''SELECT a.id, a.act_num, a.act_type, dt.name AS form_name
                   FROM acts a JOIN projects p ON p.id=a.project_id
                   LEFT JOIN document_types dt ON dt.code=a.act_type
                   WHERE p.object_id=? ORDER BY a.id DESC''', (object_id,))]
    releases = [{'id': row['id'], 'kind': 'release',
                 'label': 'Выпуск ' + (Path(row['path']).name or str(row['id']))}
                for row in connection.execute(
                    '''SELECT r.id, r.path FROM releases r JOIN projects p ON p.id=r.project_id
                       WHERE p.object_id=? ORDER BY r.id DESC''', (object_id,))]
    attachments = [{'id': row['id'], 'kind': 'attachment',
                    'label': 'Вложение ' + (row['title'] or row['original_name'])}
                   for row in connection.execute(
                       '''SELECT a.id, a.title, a.original_name FROM project_attachments pa
                          JOIN projects p ON p.id=pa.project_id
                          JOIN attachments a ON a.id=pa.attachment_id
                          WHERE p.object_id=? ORDER BY a.id DESC''', (object_id,))]
    remarks = [{'id': row['id'], 'kind': 'remark',
                'label': f"Замечание {row['number']}. {row['description'][:120]}"}
               for row in connection.execute(
                   '''SELECT id, number, description FROM remarks WHERE object_id=?
                      ORDER BY id DESC''', (object_id,))]
    return {'acts': acts, 'releases': releases, 'attachments': attachments, 'remarks': remarks}


def execute(connection, action, data):
    """Одна разрешённая операция задач; используется ручными входами и CLI."""
    if not isinstance(data, dict):
        raise ValueError('Ожидается объект данных')
    if action == 'task-create':
        return create(connection, data)
    if action == 'task-update':
        return update(connection, data.get('id'), data.get('changes'), data.get('expected'))
    if action == 'task-transition':
        return transition(connection, data.get('id'), data.get('action'),
                          data.get('reason'), data.get('expected'))
    if action == 'task-comment':
        return add_comment(connection, data.get('id'), data.get('text'))
    raise ValueError('Неизвестная операция с задачами')
