"""Сводка обзора: показатели, отсутствие записи при чтении и CSV-колонки."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient

from itd import package_sets, remarks, summary, tasks
from itd.accounts import Accounts
from itd.acts import add_act, register_form
from itd.db import add_object, add_project, connect, initialize
from itd.http_api import create_app
from itd.server_state import WorkspaceState
from itd.services.context import Actor, ServiceContext, scope
from itd.services.queries import remark_csv, task_csv


def dump(database):
    with closing(sqlite3.connect(database)) as connection:
        return '\n'.join(connection.iterdump())


class SummaryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-summary-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / 'itd.db'
        initialize(self.db)
        self.accounts = Accounts(Path(str(self.db) + '.accounts.sqlite3'))
        self.accounts.initialize()
        self.editor_user = self.accounts.create(
            {'first_name': 'Пётр', 'last_name': 'Иванов', 'role': 'editor'})['user']
        self.admin = Actor(user_id=1, role='admin', source='web', name='Администратор')
        self.editor = Actor(user_id=self.editor_user['id'], role='editor', source='web',
                            name='Пётр Иванов')
        with connect(self.db) as c:
            self.object_id = add_object(c, 'Объект сводки')
            self.project_id = add_project(c, object_id=self.object_id, section_code='ЭОМ',
                                          code='РД-01', name='Электроснабжение')

    def test_counts_match_lists_and_csv_columns(self):
        with scope(ServiceContext(database=self.db), self.editor), connect(self.db) as c:
            register_form(c, code='АОСР', name='Акт', fields=[{'key': 'city', 'kind': 'reference',
                                                              'source': 'project.city'}])
            remarks.create(c, {
                'object_id': self.object_id, 'description': 'Просроченное',
                'remark_date': '2020-01-01', 'due_date': '2020-02-01'})
            closed_remark = remarks.create(c, {'object_id': self.object_id, 'description': 'Закрытое',
                                               'remark_date': '2026-01-01'})
            remarks.set_status(c, closed_remark['id'], 'Закрыто', None, closed_remark['revision'])
            tasks.create(c, {'object_id': self.object_id, 'title': 'Активная',
                                      'assignee_user_id': self.editor_user['id'],
                                      'due_date': '2020-02-01'})
            done = tasks.create(c, {'object_id': self.object_id, 'title': 'Выполненная',
                                    'assignee_user_id': self.editor_user['id']})
            tasks.transition(c, done['id'], 'start', None, 1)
            tasks.transition(c, done['id'], 'submit', None, 2)
            tasks.transition(c, done['id'], 'accept', None, 3)
            set_item = package_sets.create_set(c, {'project_id': self.project_id, 'name': 'Комплект'})
            package_sets.add_requirement(c, set_item['id'], {
                'title': 'Нет акта', 'work_scope': 'Монтаж', 'basis': 'Перечень', 'kind': 'act'})
        before = dump(self.db)
        with connect(self.db) as c:
            c.execute('PRAGMA query_only = ON')
            changes = c.total_changes
            data = summary.overview(c, self.object_id, self.editor_user['id'])
            self.assertEqual(c.total_changes, changes)
            self.assertEqual(data['remarks'], {'open': 1, 'overdue': 1})
            self.assertEqual((data['tasks']['mine_active'], data['tasks']['mine_overdue'],
                              data['tasks']['active']), (1, 1, 1))
            self.assertEqual((data['sets']['total'], data['sets']['not_ready'],
                              data['sets']['missing']), (1, 1, 0))
            self.assertEqual(remarks.list_rows(c, {'object_id': self.object_id})['counters']['overdue'], 1)
            self.assertEqual(tasks.summary(c, {'object_id': self.object_id,
                                              'scope': 'mine', 'user_id': self.editor_user['id']})['active'], 1)
            remark_text = remark_csv(remarks.list_rows(c, {})['remarks'])
            task_text = task_csv(tasks.list_rows(c, {})['tasks'])
            self.assertIn('"Просрочено"', remark_text)
            self.assertIn('"Просрочено"', task_text)
        self.assertEqual(before, dump(self.db))
        self.assertEqual(data['limitations'], ['Сроки документов в модели не ведутся: карточка акта хранит '
                                              'дату подписания, а не плановый срок сдачи.'])

    def test_empty_set_with_signed_document_is_ready(self):
        with connect(self.db) as c:
            register_form(c, code='АОСР', name='Акт', fields=[])
            package_sets.create_set(c, {'project_id': self.project_id, 'name': 'Комплект'})
            act_id = add_act(c, project_id=self.project_id, act_type='АОСР')
            scan_id = c.execute(
                'INSERT INTO attachments (sha256, storage_path, original_name, byte_size, doc_type, title) '
                "VALUES (?, 'archive/scan.pdf', 'scan.pdf', 1, 'other', 'Скан')", ('a' * 64,)).lastrowid
            c.execute(
                'INSERT INTO document_versions (act_id, ordinal, card_json, signers_json, signed_attachment_id) '
                "VALUES (?, 1, '{}', '[]', ?)", (act_id, scan_id))
            c.execute(
                'INSERT INTO act_execution_status '
                "(act_id, state, work_description, basis, signers_json, signed_date) "
                "VALUES (?, 'signed', 'Работы', 'Основание', '{}', '2026-01-10')", (act_id,))
        with connect(self.db) as c:
            data = summary.overview(c, self.object_id, self.editor_user['id'])
            self.assertEqual((data['sets']['total'], data['sets']['not_ready'],
                              data['sets']['missing']), (1, 0, 0))

    def test_missing_set_counts_as_not_ready_and_no_remarks(self):
        with connect(self.db) as c:
            data = summary.overview(c, self.object_id, self.editor_user['id'])
            self.assertEqual((data['remarks']['open'], data['remarks']['overdue']), (0, 0))
            self.assertEqual((data['sets']['missing'], data['sets']['not_ready']), (1, 1))
            with self.assertRaises(ValueError):
                summary.overview(c, 9999)


class SummaryHttpTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-summary-http-')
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
            add_project(c, object_id=self.object_id, section_code='ЭОМ', code='РД', name='Раздел')

    def token(self, role):
        user = self.state.accounts.create({'first_name': 'Тест', 'last_name': role, 'role': role})
        return self.state.accounts.login(user['code'])['session']

    def test_viewer_reads_summary_without_writing(self):
        viewer = self.token('viewer')
        before = dump(self.state.database)
        response = self.client.get(f'/api/v1/overview?object_id={self.object_id}',
                                   headers={'X-ITD-Token': viewer})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['object_id'], self.object_id)
        self.assertEqual(before, dump(self.state.database))
        self.assertEqual(self.client.get('/api/v1/overview?object_id=9999',
                                         headers={'X-ITD-Token': viewer}).status_code, 400)
        index = self.client.get('/').text
        self.assertIn('notifications-control', index)
        self.assertIn('/notifications.js', index)
        self.assertEqual(self.client.get('/notifications.js').status_code, 200)


if __name__ == '__main__':
    unittest.main()
