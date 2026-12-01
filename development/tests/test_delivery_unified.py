"""Сведение замечаний сдачи: миграция 032, закрытие, отчёт и удаление."""
import hashlib
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

import itd.db as db_module
from itd import deletion, workflow
from itd.accounts import Accounts
from itd.db import add_object, add_project, connect, initialize
from itd.services.context import Actor, ServiceContext, scope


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


class DeliveryUnifiedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-delivery-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / 'itd.db'
        self.accounts = Accounts(Path(str(self.db) + '.accounts.sqlite3'))
        self.accounts.initialize()
        self.admin_user = self.accounts.list()[0]
        self.editor_user = self.accounts.create(
            {'first_name': 'Пётр', 'last_name': 'Иванов', 'role': 'editor'})['user']
        self.admin = Actor(user_id=self.admin_user['id'], role='admin', source='web', name='Администратор')
        self.editor = Actor(user_id=self.editor_user['id'], role='editor', source='web', name='Пётр Иванов')

    def file(self, name, content):
        path = self.root / name
        path.write_bytes(content)
        return path

    def legacy_fixture(self, database):
        legacy_database(database, 31)
        release_file = self.file('акт.pdf', b'%PDF delivery')
        resolution_file = self.file('исправлено.pdf', b'%PDF corrected')
        with connect(database) as c:
            object_id = add_object(c, 'Объект сдачи')
            project_id = add_project(c, object_id=object_id, section_code='ЭОМ', code='РД',
                                     name='Электроснабжение')
            release_id = c.execute(
                '''INSERT INTO releases (project_id, act_id, kind, title, path, sha256, mode, selected)
                   VALUES (?, NULL, 'docx', 'Переданный', ?, ?, 'final', 1)''',
                (project_id, str(release_file), hashlib.sha256(release_file.read_bytes()).hexdigest())).lastrowid
            corrected_id = c.execute(
                '''INSERT INTO releases (project_id, act_id, kind, title, path, sha256, mode, selected)
                   VALUES (?, NULL, 'docx', 'Исправленный', ?, ?, 'final', 0)''',
                (project_id, str(resolution_file), hashlib.sha256(resolution_file.read_bytes()).hexdigest())).lastrowid
            delivery_id = c.execute(
                '''INSERT INTO deliveries (project_id, release_id, recipient, status, revision)
                   VALUES (?, ?, 'Заказчик', 'remarks', 2)''',
                (project_id, release_id)).lastrowid
            for revision, status in ((1, 'sent'), (2, 'remarks')):
                c.execute('''INSERT INTO delivery_events
                             (delivery_id, release_id, status, event_date, source, note, revision)
                             VALUES (?, ?, ?, '2026-05-01', 'Письмо', 'Событие', ?)''',
                          (delivery_id, release_id, status, revision))
            open_id = c.execute(
                '''INSERT INTO delivery_remarks
                   (delivery_id, release_id, description, source, status)
                   VALUES (?, ?, 'Уточнить дату', 'Лист замечаний, п. 1', 'open')''',
                (delivery_id, release_id)).lastrowid
            resolved_id = c.execute(
                '''INSERT INTO delivery_remarks
                   (delivery_id, release_id, description, source, status, resolution,
                    resolution_source, resolution_date, resolution_release_id)
                   VALUES (?, ?, 'Заменить лист', 'Лист замечаний, п. 2', 'resolved',
                           'Лист заменён', 'Письмо 20', '2026-05-02', ?)''',
                (delivery_id, release_id, corrected_id)).lastrowid
            general_id = c.execute(
                '''INSERT INTO remarks (object_id, project_id, number, remark_date, description,
                     status, author_name, created_at, updated_at)
                   VALUES (?, ?, 'ЗМ-2026-001', '2026-05-01', 'Общее замечание', 'Новое',
                           'Тест', '2026-05-01T00:00:00Z', '2026-05-01T00:00:00Z')''',
                (object_id, project_id)).lastrowid
            c.execute('INSERT INTO remark_counters (year, last_number) VALUES (2026, 1) '
                      'ON CONFLICT(year) DO UPDATE SET last_number=MAX(last_number,1)')
        return {'object_id': object_id, 'project_id': project_id, 'delivery_id': delivery_id,
                'release_id': release_id, 'corrected_id': corrected_id, 'open_id': open_id,
                'resolved_id': resolved_id, 'general_id': general_id}

    def test_migration_moves_rows_and_removes_legacy_table(self):
        database = self.root / 'old.db'
        data = self.legacy_fixture(database)
        initialize(database)
        with connect(database) as c:
            versions = [row[0] for row in c.execute('SELECT version FROM schema_migrations ORDER BY version')]
            self.assertEqual(versions[-1], 34)
            migrated = [dict(row) for row in c.execute(
                'SELECT * FROM remarks WHERE legacy_delivery_remark_id IS NOT NULL ORDER BY id')]
            self.assertEqual(len(migrated), 2)
            self.assertEqual([item['legacy_delivery_remark_id'] for item in migrated],
                             [data['open_id'], data['resolved_id']])
            self.assertTrue(all(item['delivery_id'] == data['delivery_id'] for item in migrated))
            self.assertEqual([item['status'] for item in migrated], ['Новое', 'Устранено'])
            self.assertEqual(migrated[0]['number'], 'ЗМ-2026-002')
            self.assertEqual(migrated[1]['number'], 'ЗМ-2026-003')
            self.assertEqual(migrated[1]['closed_at'], '2026-05-02')
            self.assertEqual(migrated[1]['resolution_release_id'], data['corrected_id'])
            self.assertEqual(migrated[0]['remark_date'], '2026-05-01')
            history = [dict(row) for row in c.execute(
                'SELECT * FROM remark_history WHERE remark_id IN (?,?) ORDER BY id', (migrated[0]['id'], migrated[1]['id']))]
            self.assertTrue(any(row['comment'] == 'Лист замечаний, п. 1' for row in history))
            self.assertEqual(c.execute('SELECT last_number FROM remark_counters WHERE year=2026').fetchone()[0], 3)
            self.assertFalse(c.execute("SELECT 1 FROM sqlite_master WHERE name='delivery_remarks'").fetchone())
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])
        initialize(database)

    def test_report_and_delivery_close_use_unified_remarks(self):
        database = self.root / 'live.db'
        data = self.legacy_fixture(database)
        initialize(database)
        with connect(database) as c:
            unified_open = c.execute('SELECT id FROM remarks WHERE legacy_delivery_remark_id=?',
                                     (data['open_id'],)).fetchone()[0]
        with scope(ServiceContext(database=database), self.editor), connect(database) as c:
            findings = workflow.report(c, data['project_id'])['findings']
            open_findings = [item for item in findings if item['code'] == 'open_remark']
            self.assertEqual([item['remark_id'] for item in open_findings], [unified_open])
            with self.assertRaises(ValueError):
                workflow.set_delivery(c, data['delivery_id'], {
                    'status': 'corrected', 'release_id': data['corrected_id'],
                    'event_date': '2026-05-03', 'source': 'Письмо', 'note': 'Исправлено'},
                    {'revision': 2, 'status': 'remarks'})
            with self.assertRaises(ValueError):
                workflow.resolve_remark(c, unified_open, {
                    'resolution': 'Уточнено', 'resolution_source': 'Отчёт',
                    'resolution_date': '2026-04-01', 'resolution_release_id': data['corrected_id']},
                    {'status': 'open'})
            resolved = workflow.resolve_remark(c, unified_open, {
                'resolution': 'Дата уточнена', 'resolution_source': 'Отчёт 02',
                'resolution_date': '2026-05-02', 'resolution_release_id': data['corrected_id']},
                {'status': 'open'})
            self.assertEqual(resolved['status'], 'Устранено')
            self.assertEqual(resolved['resolution_release_id'], data['corrected_id'])
            self.assertFalse([item for item in workflow.report(c, data['project_id'])['findings']
                              if item['code'] == 'open_remark'])
            moved = workflow.set_delivery(c, data['delivery_id'], {
                'status': 'corrected', 'release_id': data['corrected_id'],
                'event_date': '2026-05-03', 'source': 'Письмо', 'note': 'Исправлено'},
                {'revision': 2, 'status': 'remarks'})
            self.assertEqual(moved['status'], 'corrected')
            context = workflow.workflow_context(c, data['project_id'])
            self.assertEqual([item['status'] for item in context['remarks']], ['Устранено', 'Устранено'])
            self.assertTrue(all(item['closing'] == 1 for item in context['remarks']))
            self.assertFalse(c.execute("SELECT 1 FROM sqlite_master WHERE name='delivery_remarks'").fetchone())

    def test_removing_delivery_removes_its_remarks_and_keeps_general(self):
        database = self.root / 'delete.db'
        data = self.legacy_fixture(database)
        initialize(database)
        with connect(database) as c:
            unified_open = c.execute('SELECT id FROM remarks WHERE legacy_delivery_remark_id=?',
                                     (data['open_id'],)).fetchone()[0]
        with scope(ServiceContext(database=database), self.editor), connect(database) as c:
            with self.assertRaises(PermissionError):
                deletion.preview(c, data['project_id'], 'remarks', unified_open)
        with scope(ServiceContext(database=database), self.admin), connect(database) as c:
            plan = deletion.preview(c, data['project_id'], 'deliveries', data['delivery_id'])
            deletion.apply(c, data['project_id'], 'deliveries', data['delivery_id'], plan['token'])
            delivery_remarks = c.execute('SELECT COUNT(*) FROM remarks WHERE delivery_id IS NOT NULL').fetchone()[0]
            self.assertEqual(delivery_remarks, 0)
            self.assertTrue(c.execute('SELECT 1 FROM remarks WHERE id=?', (data['general_id'],)).fetchone())
            self.assertFalse(c.execute("SELECT 1 FROM sqlite_master WHERE name='delivery_remarks'").fetchone())
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])
        with scope(ServiceContext(database=database), self.admin), connect(database) as c:
            plan = deletion.preview(c, data['project_id'], 'remarks', data['general_id'])
            deletion.apply(c, data['project_id'], 'remarks', data['general_id'], plan['token'])
            self.assertFalse(c.execute('SELECT 1 FROM remarks WHERE id=?', (data['general_id'],)).fetchone())


if __name__ == '__main__':
    unittest.main()
