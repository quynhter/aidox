"""Задачи: миграция, переходы, права, версия, связи, CSV и HTTP."""
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

from fastapi.testclient import TestClient

import itd.db as db_module
from itd import archive, deletion, notifications, package_sets, remarks, tasks
from itd.accounts import Accounts
from itd.acts import add_act, register_form
from itd.db import add_object, add_project, connect, initialize
from itd.errors import ConflictError
from itd.http_api import create_app
from itd.server_state import WorkspaceState
from itd.services.context import Actor, ServiceContext, local_actor, scope
from itd.services.operations import execute_cli
from itd.services.queries import task_csv


def dump(database):
    with closing(sqlite3.connect(database)) as connection:
        return '\n'.join(connection.iterdump())


def legacy_database(path, maximum):
    folder = path.parent / f'legacy-{maximum}'
    folder.mkdir(exist_ok=True)
    for migration in sorted(db_module.MIGRATIONS.glob('[0-9][0-9][0-9]_*.sql')):
        if int(migration.name.split('_', 1)[0]) <= maximum:
            shutil.copy(migration, folder / migration.name)
    original = db_module.MIGRATIONS
    db_module.MIGRATIONS = folder
    try:
        initialize(path)
    finally:
        db_module.MIGRATIONS = original


class TaskFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-tasks-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / 'itd.db'
        initialize(self.db)
        self.ctx = ServiceContext(database=self.db, root=self.root / 'ИТД')
        self.accounts = Accounts(Path(str(self.db) + '.accounts.sqlite3'))
        self.accounts.initialize()
        def user(first, last, role):
            return self.accounts.create({'first_name': first, 'last_name': last, 'role': role})['user']
        self.admin_user = self.accounts.list()[0]
        self.assignee_user = user('Пётр', 'Иванов', 'editor')
        self.author_user = user('Анна', 'Петрова', 'editor')
        self.viewer_user = user('Олег', 'Сидоров', 'viewer')
        self.admin = Actor(user_id=self.admin_user['id'], role='admin', source='web', name='Администратор ИТД')
        self.author = Actor(user_id=self.author_user['id'], role='editor', source='web', name='Анна Петрова')
        self.assignee = Actor(user_id=self.assignee_user['id'], role='editor', source='web', name='Пётр Иванов')
        self.viewer = Actor(user_id=self.viewer_user['id'], role='viewer', source='web', name='Олег Сидоров')
        with connect(self.db) as c:
            self.object_id = add_object(c, 'Учебный объект')
            self.project_id = add_project(c, object_id=self.object_id, section_code='ЭОМ',
                                          code='РД-01', name='Электроснабжение')
            register_form(c, code='АОСР', name='Акт освидетельствования',
                          fields=[{'key': 'city', 'kind': 'reference', 'source': 'project.city'}])
            self.act_id = add_act(c, project_id=self.project_id, act_type='АОСР')
            self.set_id = package_sets.create_set(c, {'project_id': self.project_id,
                                                      'name': 'Основной комплект'})['id']
            c.execute('UPDATE acts SET package_set_id=? WHERE id=?', (self.set_id, self.act_id))

    def as_actor(self, actor):
        return scope(self.ctx, actor)

    def create(self, actor=None, **fields):
        data = {'object_id': self.object_id, 'project_id': self.project_id,
                'title': 'Проверить крепление', 'assignee_user_id': self.assignee_user['id'],
                'due_date': '2026-02-01', 'priority': 'Обычный', **fields}
        with self.as_actor(actor or self.author), connect(self.db) as c:
            return tasks.create(c, data)

    def move(self, actor, task_id, action, version, reason=None):
        with self.as_actor(actor), connect(self.db) as c:
            return tasks.transition(c, task_id, action, reason, version)

    def test_creation_assignment_and_transition_matrix(self):
        task = self.create(package_set_id=self.set_id,
                           links=[{'kind': 'document', 'record_id': self.act_id}])
        self.assertEqual((task['status'], task['version']), ('Новая', 1))
        self.assertEqual(task['assignee_name'], 'Иванов Пётр')
        self.assertEqual(task['creator_name'], 'Анна Петрова')
        self.assertIn('Акт освидетельствования', task['binding']['links'][0]['label'])
        self.assertEqual(task['package_set_id'], self.set_id)
        self.assertTrue(task['capabilities']['edit'])
        self.assertNotIn('start', [item['key'] for item in task['capabilities']['actions']])
        with self.as_actor(self.assignee), connect(self.db) as c:
            self.assertEqual([item['key'] for item in tasks.detail(c, task['id'])['capabilities']['actions']],
                             ['start'])
        started = self.move(self.assignee, task['id'], 'start', 1)
        self.assertEqual((started['status'], started['version']), ('В работе', 2))
        submitted = self.move(self.assignee, task['id'], 'submit', 2)
        self.assertEqual(submitted['status'], 'На проверке')
        accepted = self.move(self.author, task['id'], 'accept', 3)
        self.assertEqual((accepted['status'], accepted['version']), ('Выполнена', 4))
        self.assertEqual(accepted['capabilities']['actions'], [])
        with self.assertRaises(PermissionError):
            self.move(self.author, task['id'], 'start', 4)

    def test_return_requires_reason_and_reassignment_resets_status(self):
        task = self.create()
        self.move(self.assignee, task['id'], 'start', 1)
        self.move(self.assignee, task['id'], 'submit', 2)
        with self.as_actor(self.author), connect(self.db) as c:
            with self.assertRaises(ValueError):
                tasks.transition(c, task['id'], 'return', None, 3)
        returned = self.move(self.author, task['id'], 'return', 3, 'Не приложены фото')
        self.assertEqual(returned['status'], 'В работе')
        self.assertEqual(returned['history'][0]['reason'], 'Не приложены фото')
        with self.as_actor(self.author), connect(self.db) as c:
            updated = tasks.update(c, task['id'], {'assignee_user_id': self.author_user['id']}, 4)
        self.assertEqual(updated['status'], 'Новая')
        self.assertEqual(updated['assignee_name'], 'Петрова Анна')
        self.assertEqual([row['event'] for row in updated['history']][:2], ['Статус', 'Исполнитель'])
        self.assertEqual(updated['version'], 5)

    def test_unassigned_claim_and_foreign_actions_are_denied(self):
        task = self.create(assignee_user_id=None)
        with self.as_actor(self.viewer), connect(self.db) as c:
            with self.assertRaises(PermissionError):
                tasks.transition(c, task['id'], 'claim', None, 1)
        claimed = self.move(self.assignee, task['id'], 'claim', 1)
        self.assertEqual(claimed['status'], 'В работе')
        self.assertEqual(claimed['assignee_name'], 'Пётр Иванов')
        other = Actor(user_id=self.author_user['id'], role='editor', source='web', name='Анна Петрова')
        with self.as_actor(other), connect(self.db) as c:
            with self.assertRaises(PermissionError):
                tasks.transition(c, task['id'], 'claim', None, claimed['version'])

    def test_editor_edits_only_own_and_admin_edits_any(self):
        task = self.create()
        other = Actor(user_id=self.viewer_user['id'], role='editor', source='web', name='Другой')
        with self.as_actor(other), connect(self.db) as c:
            with self.assertRaises(PermissionError):
                tasks.update(c, task['id'], {'title': 'Чужая правка'}, 1)
            with self.assertRaises(PermissionError):
                tasks.add_comment(c, task['id'], 'Чужой комментарий')
        with self.as_actor(self.assignee), connect(self.db) as c:
            commented = tasks.add_comment(c, task['id'], 'Фото приложу')
            self.assertEqual(commented['text'], 'Фото приложу')
        with self.as_actor(self.admin), connect(self.db) as c:
            updated = tasks.update(c, task['id'], {'title': 'Правка администратора'}, 1)
            self.assertEqual(updated['title'], 'Правка администратора')
            with self.assertRaises(ConflictError):
                tasks.update(c, task['id'], {'title': 'Устаревшая'}, 1)

    def test_viewer_cannot_create_comment_or_move(self):
        task = self.create()
        with self.as_actor(self.viewer), connect(self.db) as c:
            with self.assertRaises(PermissionError):
                tasks.create(c, {'object_id': self.object_id, 'title': 'Нельзя'})
            with self.assertRaises(PermissionError):
                tasks.add_comment(c, task['id'], 'Нельзя')
            with self.assertRaises(PermissionError):
                tasks.transition(c, task['id'], 'start', None, 1)
        with self.as_actor(self.author), connect(self.db) as c:
            with self.assertRaises(ValueError):
                tasks.create(c, {'object_id': self.object_id, 'title': 'Наблюдатель',
                                 'assignee_user_id': self.viewer_user['id']})

    def test_filters_scope_sort_and_counters(self):
        first = self.create(title='Прокладка кабеля', priority='Высокий', due_date='2026-01-01')
        self.create(title='Проверка щита', priority='Низкий', due_date='2026-03-01',
                   assignee_user_id=None)
        self.create(title='Монтаж лотка', priority='Срочный')
        self.move(self.assignee, first['id'], 'start', 1)
        self.move(self.assignee, first['id'], 'submit', 2)
        with self.as_actor(self.author), connect(self.db) as c:
            all_rows = tasks.list_rows(c, {'object_id': self.object_id})
            self.assertEqual(all_rows['total'], 3)
            self.assertEqual(all_rows['counters'], {'total': 3, 'active': 3, 'overdue': 3, 'review': 1, 'done': 0})
            mine = tasks.list_rows(c, {'scope': 'mine', 'user_id': self.author_user['id']})
            self.assertEqual(mine['total'], 0)
            created = tasks.list_rows(c, {'scope': 'created', 'user_id': self.author_user['id']})
            self.assertEqual(created['total'], 3)
            assigned = tasks.list_rows(c, {'scope': 'mine', 'user_id': self.assignee_user['id']})
            self.assertEqual(assigned['total'], 2)
            urgent = tasks.list_rows(c, {'priority': 'Срочный'})
            self.assertEqual([row['title'] for row in urgent['tasks']], ['Монтаж лотка'])
            found = tasks.list_rows(c, {'q': 'прокладка'})
            self.assertEqual([row['title'] for row in found['tasks']], ['Прокладка кабеля'])
            over = tasks.list_rows(c, {'sort': 'priority'})
            self.assertEqual(over['tasks'][0]['priority'], 'Срочный')
            page = tasks.list_rows(c, {'limit': 1, 'page': 2})
            self.assertEqual((page['page_size'], page['total']), (1, 3))
            self.assertEqual(len(page['tasks']), 1)
            self.assertEqual(tasks.summary(c, {})['active'], 3)

    def test_csv_columns_and_formula_protection(self):
        self.create(title='=SUM(A1:A2)', description='Описание')
        with connect(self.db) as c:
            text = task_csv(tasks.list_rows(c, {})['tasks'])
        self.assertTrue(text.startswith('"№";"Задача"'))
        self.assertIn('"\'=SUM(A1:A2)"', text)
        self.assertIn('Иванов Пётр', text)
        self.assertIn('Новая', text)

    def test_notifications_are_event_based_and_private(self):
        task = self.create()
        with connect(self.db) as c:
            notes = notifications.list_for_user(c, self.assignee_user['id'])
            self.assertEqual([item['kind'] for item in notes['items']], ['task-new'])
            self.assertEqual(notifications.list_for_user(c, self.author_user['id'])['items'], [])
        self.move(self.assignee, task['id'], 'start', 1)
        self.move(self.assignee, task['id'], 'submit', 2)
        with connect(self.db) as c:
            self.assertIn('task-status', [item['kind'] for item in
                                          notifications.list_for_user(c, self.author_user['id'])['items']])
        with self.as_actor(self.admin), connect(self.db) as c:
            notifications.mark_read(c, self.author_user['id'])
        with connect(self.db) as c:
            self.assertEqual(notifications.list_for_user(c, self.author_user['id'])['unread'], 0)

    def test_binding_links_are_cleared_when_record_is_deleted(self):
        task = self.create(links=[{'kind': 'document', 'record_id': self.act_id}])
        with self.as_actor(self.admin), connect(self.db) as c:
            plan = deletion.preview(c, self.project_id, 'acts', self.act_id)
            deletion.apply(c, self.project_id, 'acts', self.act_id, plan['token'])
        with connect(self.db) as c:
            self.assertIsNone(c.execute('SELECT 1 FROM task_links WHERE task_id=?',
                                        (task['id'],)).fetchone())
            self.assertEqual(c.execute('SELECT version FROM tasks WHERE id=?',
                                       (task['id'],)).fetchone()[0], 2)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM task_history WHERE task_id=? AND event='Снята связь'",
                                       (task['id'],)).fetchone()[0], 1)
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])
        with connect(self.db) as c:
            resource_id = c.execute(
                'INSERT INTO resources (project_id,name,unit,qty_proj,category) VALUES (?,?,?,?,?)',
                (self.project_id, 'Шкаф', 'шт.', 1,
                 'Шкафы, пульты, клеммные и распределительные коробки')).lastrowid
        resource_task = self.create(title='По спецификации',
                                    links=[{'kind': 'specification', 'record_id': resource_id}])
        with connect(self.db) as c:
            c.execute('DELETE FROM resources WHERE id=?', (resource_id,))
            self.assertIsNone(c.execute('SELECT 1 FROM task_links WHERE task_id=?',
                                        (resource_task['id'],)).fetchone())

    def test_binding_requires_matching_project_and_keeps_free_form(self):
        with connect(self.db) as c:
            scheme_id = c.execute(
                'INSERT INTO schemes (project_id,num,name,package_set_id) VALUES (?,?,?,?)',
                (self.project_id, '1', 'Схема', self.set_id)).lastrowid
        linked = self.create(links=[{'kind': 'scheme', 'record_id': scheme_id}])
        self.assertEqual(linked['binding']['links'][0]['label'], '1 «Схема»')
        free = self.create(title='Свободная форма', object_id=None, project_id=None)
        self.assertIsNone(free['object_id'])
        self.assertEqual(free['binding']['links'], [])
        with self.as_actor(self.author), connect(self.db) as c:
            with self.assertRaises(ValueError):
                tasks.create(c, {'title': 'Чужая связь', 'object_id': self.object_id,
                                 'project_id': self.project_id,
                                 'links': [{'kind': 'scheme', 'record_id': scheme_id + 999}]})
            with self.assertRaises(ValueError):
                tasks.create(c, {'title': 'Без раздела',
                                 'links': [{'kind': 'document', 'record_id': self.act_id}]})
        with connect(self.db) as c:
            other_set = package_sets.create_set(c, {'project_id': self.project_id,
                                                    'name': 'Другой комплект', 'is_active': 0})['id']
        with self.as_actor(self.author), connect(self.db) as c:
            with self.assertRaises(ValueError):
                tasks.create(c, {'title': 'Чужой комплект', 'object_id': self.object_id,
                                 'project_id': self.project_id, 'package_set_id': other_set,
                                 'links': [{'kind': 'document', 'record_id': self.act_id}]})

    def test_reads_do_not_change_business_rows(self):
        task = self.create()
        before = dump(self.db)
        with self.as_actor(self.viewer), connect(self.db) as c:
            c.execute('PRAGMA query_only = ON')
            changes = c.total_changes
            tasks.list_rows(c, {'object_id': self.object_id})
            tasks.detail(c, task['id'])
            tasks.summary(c, {})
            self.assertEqual(c.total_changes, changes)
        self.assertEqual(before, dump(self.db))

    def test_migration_030_applies_to_029_copy_and_is_idempotent(self):
        database = self.root / 'old.db'
        legacy_database(database, 29)
        with connect(database) as c:
            self.assertFalse(c.execute("SELECT 1 FROM sqlite_master WHERE name='tasks'").fetchone())
            versions = [row[0] for row in c.execute('SELECT version FROM schema_migrations ORDER BY version')]
            self.assertEqual(versions[-1], 29)
        initialize(database)
        with connect(database) as c:
            versions = [row[0] for row in c.execute('SELECT version FROM schema_migrations ORDER BY version')]
            self.assertIn(30, versions)
            self.assertEqual(versions, sorted(versions))
            triggers = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            self.assertIn('tasks_unlink_act_delete', triggers)
            self.assertIn('tasks_unlink_remark_update', triggers)
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])
        initialize(database)

    def test_cli_task_list_and_show_without_writing(self):
        task = self.create()
        before = dump(self.db)
        ctx = ServiceContext(database=self.db)
        actor = local_actor()
        listed = execute_cli(ctx, actor, SimpleNamespace(
            command='task-list', object_id=None, project_id=None, status=None, priority=None,
            scope='all', query=None, sort='due', page=1, limit=50))
        self.assertEqual(listed['total'], 1)
        self.assertEqual(listed['tasks'][0]['id'], task['id'])
        shown = execute_cli(ctx, actor, SimpleNamespace(command='task-show', task_id=task['id']))
        self.assertEqual(shown['title'], task['title'])
        self.assertEqual(before, dump(self.db))

    def file(self, name, content):
        folder = self.root / 'files'
        folder.mkdir(exist_ok=True)
        path = folder / name
        path.write_bytes(content)
        return path


class TaskHttpTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-tasks-http-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = WorkspaceState(self.root / 'test.db')
        _, code = self.state.prepare()
        self.client = TestClient(create_app(self.state), base_url='http://127.0.0.1:8765')
        self.addCleanup(self.client.close)
        response = self.client.post('/api/v1/login', json={'code': code})
        self.assertEqual(response.status_code, 200, response.text)
        self.admin = response.json()['session']
        with connect(self.state.database) as c:
            self.object_id = add_object(c, 'Объект HTTP')
            self.project_id = add_project(c, object_id=self.object_id, section_code='ЭОМ',
                                          code='РД-01', name='Электроснабжение')

    def token(self, role, first='Тест'):
        user = self.state.accounts.create({'first_name': first, 'last_name': role, 'role': role})
        return self.state.accounts.login(user['code'])['session'], user['user']

    def post(self, token, action, data, project_id=0):
        return self.client.post('/api/v1/action', headers={'X-ITD-Token': token},
                                json={'project_id': project_id, 'action': action, 'data': data})

    def create(self, token, assignee=None):
        data = {'object_id': self.object_id, 'title': 'Задача HTTP'}
        if assignee is not None:
            data['assignee_user_id'] = assignee
        response = self.post(token, 'task-create', data)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_viewer_reads_and_assignees_require_editor(self):
        editor, user = self.token('editor')
        viewer, _ = self.token('viewer')
        task = self.create(editor, user['id'])
        before = dump(self.state.database)
        for route in (f'/api/v1/tasks?object_id={self.object_id}', f'/api/v1/task?id={task["id"]}',
                      f'/api/v1/binding-options?project_id={self.project_id}&kind=document',
                      f'/api/v1/binding-package-sets?project_id={self.project_id}'):
            self.assertEqual(self.client.get(route, headers={'X-ITD-Token': viewer}).status_code, 200, route)
        self.assertEqual(before, dump(self.state.database))
        self.assertEqual(self.client.get('/api/v1/assignees', headers={'X-ITD-Token': viewer}).status_code, 403)
        assignees = self.client.get('/api/v1/assignees', headers={'X-ITD-Token': editor})
        self.assertEqual(assignees.status_code, 200)
        self.assertTrue(all(item['role'] in ('editor', 'admin') for item in assignees.json()))
        self.assertEqual(self.post(viewer, 'task-create', {'object_id': self.object_id, 'title': 'Нельзя'}).status_code, 403)
        self.assertEqual(self.post(viewer, 'task-transition', {'id': task['id'], 'action': 'start', 'expected': 1}).status_code, 403)
        self.assertEqual(self.post(viewer, 'task-comment', {'id': task['id'], 'text': 'Нельзя'}).status_code, 403)

    def test_transitions_conflict_not_found_and_audited_csv(self):
        editor, user = self.token('editor')
        other, _ = self.token('editor', 'Другой')
        task = self.create(editor, user['id'])
        stale = self.post(editor, 'task-transition', {'id': task['id'], 'action': 'start', 'expected': 99})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()['error']['code'], 'conflict')
        self.assertEqual(self.post(other, 'task-transition', {'id': task['id'], 'action': 'start', 'expected': 1}).status_code, 403)
        moved = self.post(editor, 'task-transition', {'id': task['id'], 'action': 'start', 'expected': 1})
        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual(moved.json()['status'], 'В работе')
        self.assertEqual(self.post(editor, 'task-comment', {'id': task['id'], 'text': 'Готово'}).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/task?id=9999', headers={'X-ITD-Token': editor}).status_code, 404)
        csv = self.client.get('/api/v1/task-csv?object_id=' + str(self.object_id), headers={'X-ITD-Token': editor})
        self.assertEqual(csv.status_code, 200)
        self.assertIn('Задача HTTP', csv.content.decode('utf-8-sig'))
        audit = Path(str(self.state.database) + '.audit.sqlite3')
        with closing(sqlite3.connect(audit)) as c:
            self.assertEqual(c.execute('SELECT operation FROM read_events').fetchall(), [('task-csv',)])

    def test_assets_are_served(self):
        for name in ('tasks.js', 'bindings.js'):
            response = self.client.get('/' + name)
            self.assertEqual(response.status_code, 200, name)
            self.assertIn('text/javascript', response.headers['content-type'])
            self.assertIn('/' + name, self.client.get('/').text)


if __name__ == '__main__':
    unittest.main()
