"""Единый реестр замечаний: миграция, домен, права, аудит и HTTP."""
import base64
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

from fastapi.testclient import TestClient

import itd.db as db_module
from itd import archive, deletion, notifications, remarks
from itd.accounts import Accounts
from itd.acts import add_act, register_form
from itd.db import add_object, add_project, connect, initialize
from itd.errors import ConflictError
from itd.http_api import create_app
from itd.server_state import WorkspaceState
from itd.services.context import Actor, ServiceContext, local_actor, scope
from itd.services.operations import execute_cli
from itd.services.queries import remark_csv


def dump(database):
    with closing(sqlite3.connect(database)) as connection:
        return '\n'.join(connection.iterdump())


def legacy_027_database(path):
    """Собрать БД, к которой применены только миграции 001–027."""
    folder = path.parent / 'legacy-migrations'
    folder.mkdir(exist_ok=True)
    for migration in sorted(db_module.MIGRATIONS.glob('[0-9][0-9][0-9]_*.sql')):
        if int(migration.name.split('_', 1)[0]) <= 27:
            shutil.copy(migration, folder / migration.name)
    original = db_module.MIGRATIONS
    db_module.MIGRATIONS = folder
    try:
        initialize(path)
    finally:
        db_module.MIGRATIONS = original


class RemarkFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-remarks-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / 'itd.db'
        initialize(self.db)
        self.ctx = ServiceContext(database=self.db, root=self.root / 'ИТД')
        with connect(self.db) as c:
            self.object_id = add_object(c, 'Учебный объект')
            self.project_id = add_project(c, object_id=self.object_id, section_code='ЭОМ',
                                          code='РД-01', name='Электроснабжение', city='Город')
            register_form(c, code='АОСР', name='Акт освидетельствования',
                          fields=[{'key': 'city', 'kind': 'reference', 'source': 'project.city'}])
            self.act_id = add_act(c, project_id=self.project_id, act_type='АОСР')
            self.attachment_id = archive.import_file(
                c, archive_root=self.root / 'archive', source=self.file('фото.jpg', b'\xff\xd8photo'),
                doc_type='other', title='Фотография')['id']
            archive.link_file(c, attachment_id=self.attachment_id, entity='project',
                              entity_id=self.project_id)
        self.admin = Actor(user_id=1, role='admin', source='web')
        self.editor = Actor(user_id=2, role='editor', source='web')
        self.viewer = Actor(user_id=3, role='viewer', source='web')

    def file(self, name, content):
        folder = self.root / 'files'
        folder.mkdir(exist_ok=True)
        path = folder / name
        path.write_bytes(content)
        return path

    def as_actor(self, actor):
        return scope(self.ctx, actor)

    def create(self, actor=None, **fields):
        data = {'object_id': self.object_id, 'project_id': self.project_id,
                'description': 'Не заземлён корпус',
                'remark_date': '2026-01-10', 'due_date': '2026-02-10', **fields}
        with self.as_actor(actor or self.editor), connect(self.db) as c:
            return remarks.create(c, data)

    def test_numbering_is_sequential_per_year_and_survives_deletion(self):
        first = self.create()
        second = self.create(description='Второе замечание')
        other_year = self.create(remark_date='2025-12-01', due_date=None)
        self.assertEqual((first['number'], second['number']), ('ЗМ-2026-001', 'ЗМ-2026-002'))
        self.assertEqual(other_year['number'], 'ЗМ-2025-001')
        with self.as_actor(self.admin), connect(self.db) as c:
            remarks.delete(c, second['id'])
        third = self.create(description='Третье замечание')
        self.assertEqual(third['number'], 'ЗМ-2026-003')
        with connect(self.db) as c:
            self.assertEqual([tuple(row) for row in c.execute('SELECT year,last_number FROM remark_counters ORDER BY year')],
                             [(2025, 1), (2026, 3)])
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("INSERT INTO remarks (object_id,number,remark_date,description,status,author_name,created_at,updated_at) "
                          "VALUES (?, 'ЗМ-2026-001', '2026-01-01', 'Дубль', 'Новое', 'Тест', 'x', 'x')", (self.object_id,))

    def test_status_closing_flag_drives_closed_at_history_and_overdue(self):
        remark = self.create()
        self.assertTrue(remark['overdue'])
        self.assertEqual(remark['status'], 'Новое')
        with self.as_actor(self.editor), connect(self.db) as c:
            closed = remarks.set_status(c, remark['id'], 'Устранено', 'Заземлено', remark['revision'])
            self.assertEqual(closed['status'], 'Устранено')
            self.assertTrue(closed['closed_at'])
            self.assertFalse(closed['overdue'])
            reopened = remarks.set_status(c, remark['id'], 'В работе', None, closed['revision'])
            self.assertIsNone(reopened['closed_at'])
            self.assertTrue(reopened['overdue'])
            with self.assertRaises(ValueError):
                remarks.set_status(c, remark['id'], 'Неизвестно', None, reopened['revision'])
            with self.assertRaises(ValueError):
                remarks.set_status(c, remark['id'], 'В работе', None, reopened['revision'])
            self.assertEqual([row['action'] for row in reopened['history']],
                             ['Смена статуса', 'Смена статуса', 'Создано'])
            counters = remarks.list_rows(c, {})['counters']
            self.assertEqual((counters['total'], counters['open'], counters['overdue'], counters['closed']),
                             (1, 1, 1, 0))

    def test_scope_validates_project_and_links(self):
        with self.as_actor(self.editor), connect(self.db) as c:
            other = add_object(c, 'Другой объект')
            other_project = add_project(c, object_id=other, section_code='ВК', code='РД-02', name='Водоснабжение')
            register_form(c, code='АОСР2', name='Второй акт',
                          fields=[{'key': 'city', 'kind': 'reference', 'source': 'project.city'}])
            other_act = add_act(c, project_id=other_project, act_type='АОСР2')
            for data in (
                {'object_id': self.object_id, 'description': 'Чужой раздел', 'project_id': other_project},
                {'object_id': other, 'description': 'Чужая связь',
                 'links': [{'kind': 'document', 'record_id': self.act_id}]},
                {'object_id': self.object_id, 'description': 'Неизвестная запись',
                 'links': [{'kind': 'document', 'record_id': 9999}]},
                {'object_id': self.object_id, 'description': 'Связь без раздела',
                 'links': [{'kind': 'document', 'record_id': self.act_id}]},
                {'object_id': other, 'description': 'Другой объект',
                 'links': [{'kind': 'document', 'record_id': other_act}]},
            ):
                with self.subTest(data=data):
                    with self.assertRaises(ValueError):
                        remarks.create(c, data)
            free = remarks.create(c, {'description': 'Свободное замечание'})
            self.assertIsNone(free['object_id'])
            self.assertEqual(free['binding']['links'], [])
            self.assertIsNone(c.execute('SELECT 1 FROM remark_links').fetchone())
            self.assertEqual(c.execute('SELECT COUNT(*) FROM remarks').fetchone()[0], 1)

    def test_editor_edits_only_own_and_admin_deletes_with_audit(self):
        remark = self.create()
        with self.as_actor(self.viewer), connect(self.db) as c:
            with self.assertRaises(PermissionError):
                remarks.create(c, {'object_id': self.object_id, 'description': 'Наблюдатель'})
        with self.as_actor(Actor(user_id=9, role='editor', source='web')), connect(self.db) as c:
            with self.assertRaises(PermissionError):
                remarks.update(c, remark['id'], {'description': 'Чужая правка'}, remark['revision'])
            with self.assertRaises(PermissionError):
                remarks.delete(c, remark['id'])
        with self.as_actor(self.admin), connect(self.db) as c:
            updated = remarks.update(c, remark['id'], {'description': 'Правка администратора'}, remark['revision'])
            self.assertEqual(updated['revision'], 2)
            with self.assertRaises(ConflictError):
                remarks.update(c, remark['id'], {'description': 'Устаревшая'}, 1)
            remarks.delete(c, remark['id'])
            self.assertFalse(c.execute('SELECT 1 FROM remarks WHERE id=?', (remark['id'],)).fetchone())
            self.assertEqual(c.execute('SELECT COUNT(*) FROM audit_events WHERE operation=?',
                                       ('remark-delete',)).fetchone()[0], 1)
        with connect(self.db) as c:
            self.assertTrue(c.execute('SELECT 1 FROM attachments WHERE id=?', (self.attachment_id,)).fetchone())

    def test_comments_attachments_and_archive_are_kept_after_delete(self):
        remark = self.create()
        with self.as_actor(self.editor), connect(self.db) as c:
            comment = remarks.add_comment(c, remark['id'], 'Фото приложено')
            self.assertEqual(comment['text'], 'Фото приложено')
            first = remarks.attach_file(c, remark['id'], self.attachment_id)
            second = remarks.attach_file(c, remark['id'], self.attachment_id)
            self.assertFalse(first['duplicate'])
            self.assertTrue(second['duplicate'])
            upload = remarks.execute(c, 'remark-file', {
                'id': remark['id'], 'name': 'схема.pdf',
                'content': base64.b64encode(b'%PDF-1.4 test').decode('ascii')})
            self.assertFalse(upload['duplicate'])
            detail = remarks.detail(c, remark['id'])
            self.assertEqual([item['text'] for item in detail['comments']], ['Фото приложено'])
            self.assertEqual(len(detail['attachments']), 2)
            self.assertEqual([row['action'] for row in detail['history']][:2], ['Добавлено вложение', 'Добавлено вложение'])
            archive_files = list((self.root / 'archive').rglob('*'))
            stored = [path for path in archive_files if path.is_file()]
            self.assertGreaterEqual(len(stored), 2)
        with self.as_actor(self.admin), connect(self.db) as c:
            remarks.delete(c, remark['id'])
        with connect(self.db) as c:
            self.assertTrue(c.execute('SELECT 1 FROM attachments WHERE id=?', (self.attachment_id,)).fetchone())
            self.assertTrue(all(path.is_file() for path in stored))
            self.assertFalse(c.execute('SELECT 1 FROM remark_comments').fetchone())

    def test_csv_protects_formulas_and_includes_columns(self):
        remark = self.create(description='=SUM(A1:A2); описание',
                             links=[{'kind': 'document', 'record_id': self.act_id}])
        with connect(self.db) as c:
            text = remark_csv(remarks.list_rows(c, {})['remarks'])
        self.assertTrue(text.startswith('"Номер";"Дата"'))
        self.assertIn('"ЗМ-2026-001"', text)
        self.assertIn('"\'=SUM(A1:A2); описание"', text)
        self.assertIn('«Акт освидетельствования»', text)
        self.assertEqual(remark['number'], 'ЗМ-2026-001')

    def test_reads_do_not_change_business_rows(self):
        remark = self.create()
        before = dump(self.db)
        with self.as_actor(self.viewer), connect(self.db) as c:
            c.execute('PRAGMA query_only = ON')
            changes = c.total_changes
            remarks.list_rows(c, {'object_id': self.object_id, 'overdue': 1})
            remarks.detail(c, remark['id'])
            remarks.statuses(c)
            self.assertEqual(c.total_changes, changes)
        self.assertEqual(before, dump(self.db))

    def test_notifications_are_event_based_deduplicated_and_scoped(self):
        accounts = Accounts(Path(str(self.db) + '.accounts.sqlite3'))
        accounts.initialize()
        admin_id = accounts.list()[0]['id']
        editor_user = accounts.create({'first_name': 'Иван', 'last_name': 'Петров', 'role': 'editor'})['user']
        remark = self.create(actor=self.editor, responsible_user_id=editor_user['id'],
                             responsible_name='Петров Иван')
        self.assertEqual(remark['responsible_name'], 'Петров Иван')
        with self.as_actor(self.editor), connect(self.db) as c:
            notes = notifications.list_for_user(c, editor_user['id'])
            self.assertEqual([item['kind'] for item in notes['items']], ['remark-new'])
            self.assertEqual(notifications.list_for_user(c, admin_id)['items'], [])
            changed = remarks.set_status(c, remark['id'], 'В работе', None, remark['revision'])
            self.assertEqual(changed['status'], 'В работе')
            notes = notifications.list_for_user(c, editor_user['id'])
            self.assertEqual(len(notes['items']), 2)
            self.assertEqual(notes['unread'], 2)
            notifications.create(c, user_id=editor_user['id'], object_id=self.object_id,
                                 project_id=self.project_id, kind='remark-status', text='Повтор',
                                 link=f"remark:{remark['id']}", dedupe_key='fixed-key')
            notifications.create(c, user_id=editor_user['id'], object_id=self.object_id,
                                 project_id=self.project_id, kind='remark-status', text='Повтор',
                                 link=f"remark:{remark['id']}", dedupe_key='fixed-key')
            self.assertEqual(c.execute("SELECT COUNT(*) FROM notifications WHERE dedupe_key='fixed-key'").fetchone()[0], 1)
            notifications.mark_read(c, editor_user['id'])
            self.assertEqual(notifications.list_for_user(c, editor_user['id'])['unread'], 0)

    def test_cli_reads_the_register_without_writing(self):
        remark = self.create()
        before = dump(self.db)
        ctx = ServiceContext(database=self.db)
        actor = local_actor()
        listed = execute_cli(ctx, actor, SimpleNamespace(
            command='remark-list', object_id=None, project_id=None, status=None,
            query=None, overdue=False, limit=200))
        self.assertEqual(listed['counters']['total'], 1)
        self.assertEqual(listed['remarks'][0]['number'], remark['number'])
        shown = execute_cli(ctx, actor, SimpleNamespace(command='remark-show', remark_id=remark['id']))
        self.assertEqual(shown['number'], remark['number'])
        self.assertEqual(before, dump(self.db))

    def test_object_deletion_removes_remarks_and_their_notifications(self):
        remark = self.create()
        with connect(self.db) as c:
            self.assertTrue(c.execute('SELECT 1 FROM notifications WHERE link=?',
                                      (f"remark:{remark['id']}",)).fetchone())
        with self.as_actor(self.admin), connect(self.db) as c:
            plan = deletion.preview(c, self.project_id, 'objects', self.object_id)
            deletion.apply(c, self.project_id, 'objects', self.object_id, plan['token'])
        with connect(self.db) as c:
            self.assertFalse(c.execute('SELECT 1 FROM remarks').fetchone())
            self.assertFalse(c.execute("SELECT 1 FROM notifications WHERE link LIKE 'remark:%'").fetchone())
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_migration_applies_to_027_copy_and_removes_legacy_delivery_remarks(self):
        database = self.root / 'old.db'
        legacy_027_database(database)
        with connect(database) as c:
            versions = [row[0] for row in c.execute('SELECT version FROM schema_migrations ORDER BY version')]
            self.assertNotIn(28, versions)
            self.assertTrue(c.execute("SELECT 1 FROM sqlite_master WHERE name='delivery_remarks'").fetchone())
        initialize(database)
        with connect(database) as c:
            versions = [row[0] for row in c.execute('SELECT version FROM schema_migrations ORDER BY version')]
            self.assertIn(28, versions)
            self.assertIn(29, versions)
            self.assertEqual(versions, sorted(versions))
            self.assertFalse(c.execute("SELECT 1 FROM sqlite_master WHERE name='delivery_remarks'").fetchone())
            self.assertEqual(c.execute('PRAGMA table_info(delivery_remarks)').fetchall(), [])
            self.assertTrue(c.execute("SELECT 1 FROM sqlite_master WHERE name='remarks'").fetchone())
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(sorted(row[0] for row in c.execute('SELECT name FROM remark_statuses')),
                             sorted(['Новое', 'В работе', 'Устранено', 'Закрыто', 'Отклонено']))
            self.assertEqual([row[0] for row in c.execute(
                'SELECT name FROM remark_statuses WHERE closing=1 ORDER BY sort_order')],
                ['Устранено', 'Закрыто', 'Отклонено'])
        initialize(database)


class RemarkHttpTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-remarks-http-')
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

    def token(self, role):
        user = self.state.accounts.create({'first_name': 'Тест', 'last_name': role, 'role': role})
        return self.state.accounts.login(user['code'])['session']

    def post(self, token, action, data, project_id=0):
        return self.client.post('/api/v1/action', headers={'X-ITD-Token': token},
                                json={'project_id': project_id, 'action': action, 'data': data})

    def create(self, token):
        response = self.post(token, 'remark-create', {
            'object_id': self.object_id, 'description': 'Замечание HTTP',
            'remark_date': '2026-01-10', 'due_date': '2026-02-10'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_assets_are_served_and_linked_from_the_index(self):
        for name in ('remarks.js', 'notifications.js', 'bindings.js'):
            response = self.client.get('/' + name)
            self.assertEqual(response.status_code, 200, name)
            self.assertIn('text/javascript', response.headers['content-type'])
        index = self.client.get('/')
        self.assertEqual(index.status_code, 200)
        self.assertIn('/remarks.js', index.text)
        self.assertIn('/notifications.js', index.text)

    def test_viewer_reads_but_writes_and_deletes_are_forbidden(self):
        editor, viewer = self.token('editor'), self.token('viewer')
        remark = self.create(editor)
        before = dump(self.state.database)
        for route in (f'/api/v1/remarks?object_id={self.object_id}', f'/api/v1/remark?id={remark["id"]}',
                      '/api/v1/remark-statuses', '/api/v1/notifications',
                      f'/api/v1/remark-csv?object_id={self.object_id}'):
            response = self.client.get(route, headers={'X-ITD-Token': viewer})
            self.assertEqual(response.status_code, 200, (route, response.text))
        self.assertEqual(before, dump(self.state.database))
        self.assertEqual(self.post(viewer, 'remark-create', {'object_id': self.object_id,
                                                             'description': 'Нельзя'}).status_code, 403)
        self.assertEqual(self.post(viewer, 'remark-status', {'id': remark['id'], 'status': 'В работе',
                                                             'expected': 1}).status_code, 403)
        self.assertEqual(self.post(viewer, 'remark-delete', {'id': remark['id']}).status_code, 403)
        self.assertEqual(self.post(editor, 'remark-delete', {'id': remark['id']}).status_code, 403)
        self.assertEqual(self.post(editor, 'remark-status-add', {'name': 'На проверке'}).status_code, 403)
        added = self.post(self.admin, 'remark-status-add', {'name': 'На проверке', 'closing': 0})
        self.assertEqual(added.status_code, 200, added.text)
        self.assertIn('На проверке', [item['name'] for item in added.json()['statuses']])

    def test_codes_conflict_not_found_and_audited_csv(self):
        editor, admin = self.token('editor'), self.admin
        remark = self.create(editor)
        stale = self.post(editor, 'remark-update', {'id': remark['id'], 'changes': {'description': 'Новое'},
                                                    'expected': 99})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()['error']['code'], 'conflict')
        missing = self.client.get('/api/v1/remark?id=9999', headers={'X-ITD-Token': editor})
        self.assertEqual(missing.status_code, 404)
        bad = self.post(editor, 'remark-update', {'id': remark['id'], 'changes': {'description': 'x'}})
        self.assertEqual(bad.status_code, 400)
        csv = self.client.get('/api/v1/remark-csv?object_id=' + str(self.object_id),
                              headers={'X-ITD-Token': editor})
        self.assertEqual(csv.status_code, 200)
        self.assertIn('Замечание HTTP', csv.content.decode('utf-8-sig'))
        audit = Path(str(self.state.database) + '.audit.sqlite3')
        with closing(sqlite3.connect(audit)) as c:
            self.assertEqual(c.execute('SELECT operation,source FROM read_events').fetchall(),
                             [('remark-csv', 'web')])
        self.assertEqual(self.post(admin, 'remark-delete', {'id': remark['id']}).status_code, 200)
        self.assertEqual(self.client.get(f'/api/v1/remark?id={remark["id"]}',
                                         headers={'X-ITD-Token': admin}).status_code, 404)

    def test_notifications_are_private_and_marked_read_by_owner(self):
        editor, viewer = self.token('editor'), self.token('viewer')
        note = self.client.get('/api/v1/notifications', headers={'X-ITD-Token': editor}).json()
        self.assertEqual(note['items'], [])
        with closing(sqlite3.connect(self.state.accounts.path)) as c:
            editor_id = c.execute("SELECT id FROM users WHERE role='editor'").fetchone()[0]
        response = self.post(editor, 'remark-create', {
            'object_id': self.object_id, 'description': 'С ответственным',
            'responsible_user_id': editor_id, 'remark_date': '2026-01-10'})
        self.assertEqual(response.status_code, 200, response.text)
        notes = self.client.get('/api/v1/notifications', headers={'X-ITD-Token': editor}).json()
        self.assertEqual(notes['unread'], 1)
        self.assertEqual(self.client.get('/api/v1/notifications', headers={'X-ITD-Token': viewer}).json()['unread'], 0)
        self.assertEqual(self.client.post('/api/v1/notification-read', headers={'X-ITD-Token': viewer},
                                          json={'ids': [notes['items'][0]['id']]}).json()['updated'], 0)
        self.assertEqual(self.client.post('/api/v1/notification-read', headers={'X-ITD-Token': editor},
                                          json={}).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/notifications', headers={'X-ITD-Token': editor}).json()['unread'], 0)


if __name__ == '__main__':
    unittest.main()
