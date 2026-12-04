"""Внутрисистемные уведомления: только события записи и чтение без записи.

Уведомления создаются в той же транзакции, что и деловое изменение. Просмотр
ничего не пишет: сроковые показатели считаются запросом в сводке, а не лениво.
"""
import sqlite3
from contextlib import closing
from pathlib import Path

from .changes import log_event

KINDS = ('remark-new', 'remark-status', 'remark-assigned',
         'task-new', 'task-status', 'task-assigned')


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _valid_user_id(value):
    return type(value) is int and value > 0


def _database_path(connection):
    row = next((item for item in connection.execute('PRAGMA database_list') if item[1] == 'main'), None)
    return Path(row[2]) if row and row[2] else None


def account_users(connection, role=None):
    """Чтение пользователей отдельной БД accounts; без записи и без падения задания."""
    database = _database_path(connection)
    if database is None:
        return []
    path = Path(str(database) + '.accounts.sqlite3')
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect(path, timeout=5)) as accounts:
            accounts.execute('PRAGMA query_only = ON')
            rows = accounts.execute(
                'SELECT id, first_name, last_name, middle_name, position, role FROM users ORDER BY last_name, first_name, id'
            ).fetchall()
    except sqlite3.Error:
        return []
    result = [{'id': row[0], 'first_name': row[1], 'last_name': row[2], 'middle_name': row[3],
               'position': row[4], 'role': row[5]} for row in rows]
    if role is not None:
        result = [item for item in result if item['role'] == role]
    for item in result:
        item['name'] = ' '.join(part for part in (item.get('position'), item.get('last_name'),
                                                  item.get('first_name'), item.get('middle_name')) if part).strip()
    return result


def user(connection, user_id):
    if not _valid_user_id(user_id):
        return None
    return next((item for item in account_users(connection) if item['id'] == user_id), None)


def admins(connection):
    return account_users(connection, 'admin')


def recipients(connection, *, author_user_id=None, responsible_user_id=None):
    """Ответственный, затем автор, при отсутствии обоих — администраторы."""
    for candidate in (responsible_user_id, author_user_id):
        if _valid_user_id(candidate):
            return [candidate]
    return [item['id'] for item in admins(connection)]


def create(connection, *, user_id, object_id, project_id, kind, text, link, dedupe_key):
    if not _valid_user_id(user_id):
        return None
    if kind not in KINDS:
        raise ValueError('Неизвестный вид уведомления')
    cursor = connection.execute(
        '''INSERT INTO notifications (user_id, object_id, project_id, kind, text, link, dedupe_key, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(user_id, dedupe_key) DO NOTHING''',
        (user_id, object_id, project_id, kind, text, link, dedupe_key, _now()),
    )
    return cursor.lastrowid if cursor.rowcount else None


def notify(connection, *, kind, text, link, dedupe_key, object_id, project_id=None,
           author_user_id=None, responsible_user_id=None):
    created = []
    for user_id in recipients(connection, author_user_id=author_user_id,
                              responsible_user_id=responsible_user_id):
        item = create(connection, user_id=user_id, object_id=object_id, project_id=project_id,
                      kind=kind, text=text, link=link, dedupe_key=dedupe_key)
        if item:
            created.append(item)
    return created


def notify_users(connection, user_ids, *, kind, text, link, dedupe_key, object_id, project_id=None):
    """Явный перечень получателей: исполнитель, автор или ответственный."""
    created = []
    for user_id in user_ids:
        item = create(connection, user_id=user_id, object_id=object_id, project_id=project_id,
                      kind=kind, text=text, link=link, dedupe_key=dedupe_key)
        if item:
            created.append(item)
    return created


def forget_link(connection, link):
    """Удаление записи не оставляет уведомлений с нерабочей ссылкой."""
    return connection.execute('DELETE FROM notifications WHERE link=?', (link,)).rowcount


def list_for_user(connection, user_id, *, limit=50):
    if not _valid_user_id(user_id):
        return {'items': [], 'unread': 0}
    limit = max(1, min(int(limit), 200))
    rows = connection.execute(
        '''SELECT id, object_id, project_id, kind, text, link, is_read, created_at
           FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT ?''', (user_id, limit)
    ).fetchall()
    unread = connection.execute(
        'SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0', (user_id,)
    ).fetchone()[0]
    return {'items': [dict(row) for row in rows], 'unread': unread}


def mark_read(connection, user_id, ids=None):
    if not _valid_user_id(user_id):
        raise PermissionError('Войдите в систему, чтобы отметить уведомления')
    if ids is None:
        cursor = connection.execute('UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0', (user_id,))
    else:
        if not isinstance(ids, list) or any(type(value) is not int or value <= 0 for value in ids):
            raise ValueError('Неверный перечень уведомлений')
        if not ids:
            return {'updated': 0}
        placeholders = ','.join('?' for _ in ids)
        cursor = connection.execute(
            f'UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0 AND id IN ({placeholders})',
            (user_id, *ids),
        )
    updated = cursor.rowcount
    if updated:
        log_event(connection, 'notification-read', entity='notifications')
    return {'updated': updated}
