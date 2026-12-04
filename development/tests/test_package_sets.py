"""Комплекты ИД: миграция, статистика, несколько связей, CSV, права и отчёт."""
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

from fastapi.testclient import TestClient

import itd.db as db_module
from itd import archive, package_sets, workflow
from itd.acts import add_act, register_form
from itd.registry import registry_rows
from itd.resources import add_scheme
from itd.db import add_object, add_project, connect, initialize
from itd.http_api import create_app
from itd.server_state import WorkspaceState
from itd.services.context import ServiceContext, local_actor
from itd.services.operations import execute_cli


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


class PackageSetFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-package-sets-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / 'itd.db'
        initialize(self.db)
        with connect(self.db) as c:
            self.object_id = add_object(c, 'Учебный объект')
            self.project_id = add_project(c, object_id=self.object_id, section_code='ЭОМ',
                                          code='РД-01', name='Электроснабжение')
            register_form(c, code='АОСР', name='Акт освидетельствования',
                          fields=[{'key': 'city', 'kind': 'reference', 'source': 'project.city'}])
            register_form(c, code='АОСР2', name='Второй акт',
                          fields=[{'key': 'city', 'kind': 'reference', 'source': 'project.city'}])
            self.act_id = add_act(c, project_id=self.project_id, act_type='АОСР')
            self.other_act_id = add_act(c, project_id=self.project_id, act_type='АОСР2')
            self.release_id = c.execute(
                '''INSERT INTO releases (project_id, act_id, kind, title, path, sha256, mode, selected)
                   VALUES (?, ?, 'docx', 'Акт', 'ИТД/акт.pdf', ?, 'final', 1)''',
                (self.project_id, self.act_id, 'a' * 64)).lastrowid
            self.scheme_id = c.execute(
                'INSERT INTO schemes (project_id, num, name) VALUES (?, ?, ?)',
                (self.project_id, '1', 'Схема щита')).lastrowid
            self.attachment_id = archive.import_file(
                c, archive_root=self.root / 'archive', source=self.file('паспорт.pdf', b'%PDF passport'),
                doc_type='passport', title='Паспорт')['id']
            archive.link_file(c, attachment_id=self.attachment_id, entity='project',
                              entity_id=self.project_id)
            # Полностью подписанный документ со сканом увеличивает готовность.
            c.execute(
                '''INSERT INTO document_versions
                   (act_id, ordinal, card_json, signers_json, release_id, signed_attachment_id)
                   VALUES (?, 1, '{}', '[]', ?, ?)''',
                (self.act_id, self.release_id, self.attachment_id))
            c.execute(
                '''INSERT INTO act_execution_status
                   (act_id, state, work_description, basis, signers_json, signed_date)
                   VALUES (?, 'signed', 'Работы', 'Основание', '{}', '2026-01-10')''',
                (self.act_id,))
            self.xlsx_id = c.execute(
                '''INSERT INTO releases (project_id, act_id, kind, title, path, sha256, mode, selected)
                   VALUES (?, NULL, 'xlsx', 'Ведомость', 'ИТД/ведомость.xlsx', ?, 'final', 1)''',
                (self.project_id, 'b' * 64)).lastrowid
    def seed(self, **fields):
        with connect(self.db) as c:
            return package_sets.add_requirement(c, self.set_id, {
                'title': 'Документ', 'work_scope': 'Монтаж', 'basis': 'Согласованный перечень',
                'kind': 'act', **fields})

    def file(self, name, content):
        folder = self.root / 'files'
        folder.mkdir(exist_ok=True)
        path = folder / name
        path.write_bytes(content)
        return path


class PackageSetTests(PackageSetFixture):
    def setUp(self):
        super().setUp()
        # Набор создаётся через домен после подготовки данных.
        with connect(self.db) as c:
            self.set_id = package_sets.create_set(c, {'project_id': self.project_id,
                                                      'name': 'Комплект ИД'})['id']

    def test_migration_030_preserves_flat_matrix_and_targets(self):
        database = self.root / 'old.db'
        legacy_database(database, 30)
        with connect(database) as c:
            oid = add_object(c, 'Старый объект')
            pid = add_project(c, object_id=oid, section_code='ЭОМ', code='РД', name='Раздел')
            register_form(c, code='АОСР', name='Акт', fields=[{'key': 'city', 'kind': 'reference',
                                                               'source': 'project.city'}])
            aid = add_act(c, project_id=pid, act_type='АОСР')
            c.execute("INSERT INTO package_requirements (project_id,title,work_scope,basis,kind,act_type,act_id,state) "
                      "VALUES (?,?,?,?,?,?,?,?)",
                      (pid, 'Акт монтажа', 'Монтаж', 'Перечень', 'act', 'АОСР', aid, 'required'))
        initialize(database)
        with connect(database) as c:
            versions = [row[0] for row in c.execute('SELECT version FROM schema_migrations ORDER BY version')]
            self.assertIn(31, versions)
            self.assertEqual(versions, sorted(versions))
            sets = [dict(row) for row in c.execute('SELECT * FROM package_sets')]
            self.assertEqual([(item['project_id'], item['name'], item['is_active']) for item in sets],
                             [(pid, 'Комплект ИД', 1)])
            requirement = dict(c.execute('SELECT * FROM package_requirements').fetchone())
            self.assertEqual((requirement['title'], requirement['set_id'], requirement['is_required']),
                             ('Акт монтажа', sets[0]['id'], 1))
            self.assertNotIn('act_id', requirement)
            links = [dict(row) for row in c.execute('SELECT * FROM package_requirement_links')]
            self.assertEqual([(link['kind'], link['act_id']) for link in links], [('act', aid)])
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])
        initialize(database)

    def test_set_crud_activation_and_delete_guard(self):
        with connect(self.db) as c:
            second = package_sets.create_set(c, {'project_id': self.project_id, 'name': 'Второй',
                                                 'responsible': 'Иванов', 'is_active': 0})
            self.assertEqual(package_sets.default_set(c, self.project_id)['id'], self.set_id)
            activated = package_sets.activate_set(c, second['id'])
            self.assertEqual(activated['is_active'], 1)
            self.assertEqual(package_sets.default_set(c, self.project_id)['id'], second['id'])
            updated = package_sets.update_set(c, second['id'], {'name': 'Основной', 'note': 'Для сдачи'})
            self.assertEqual((updated['name'], updated['note']), ('Основной', 'Для сдачи'))
            package_sets.delete_set(c, second['id'])
            self.assertEqual([item['name'] for item in package_sets.list_sets(c, self.project_id)['sets']],
                             ['Комплект ИД'])
        self.seed(act_id=self.act_id)
        with connect(self.db) as c:
            with self.assertRaises(ValueError):
                package_sets.delete_set(c, self.set_id)

    def test_stats_percent_excludes_optional_and_not_applicable(self):
        with connect(self.db) as c:
            package_sets.add_requirement(c, self.set_id, {
                'title': 'Готовый', 'work_scope': 'Монтаж', 'basis': 'Перечень',
                'kind': 'act', 'act_id': self.act_id})
            draft_act = add_act(c, project_id=self.project_id, act_type='АОСР')
            package_sets.add_requirement(c, self.set_id, {
                'title': 'Черновик', 'work_scope': 'Монтаж', 'basis': 'Перечень',
                'kind': 'act', 'act_id': draft_act})
            package_sets.add_requirement(c, self.set_id, {
                'title': 'Нет документа', 'work_scope': 'Монтаж', 'basis': 'Перечень', 'kind': 'scheme'})
            package_sets.add_requirement(c, self.set_id, {
                'title': 'Не требуется', 'work_scope': 'Монтаж', 'basis': 'Перечень',
                'kind': 'scheme', 'state': 'not_applicable', 'reason': 'Работы исключены'})
            package_sets.add_requirement(c, self.set_id, {
                'title': 'Необязательный', 'work_scope': 'Монтаж', 'basis': 'Перечень',
                'kind': 'scheme', 'is_required': 0})
            stats = package_sets.stats(c, self.project_id, self.set_id)
            self.assertEqual((stats['total'], stats['complete'], stats['in_work'], stats['missing'],
                              stats['not_applicable']), (5, 1, 1, 2, 1))
            self.assertEqual((stats['optional_total'], stats['optional_missing']), (1, 1))
            # Кроме трёх обязательных требований есть черновик акта вне
            # перечня: он образует четвёртую единицу готовности.
            self.assertEqual((stats['documents_total'], stats['documents_complete']), (1, 0))
            self.assertEqual((stats['units_total'], stats['units_complete']), (4, 1))
            self.assertEqual(stats['percent'], 25)

    def test_readiness_without_requirements_uses_signed_documents(self):
        with connect(self.db) as c:
            c.execute('UPDATE acts SET is_active=0 WHERE id<>?', (self.act_id,))
            stats = package_sets.stats(c, self.project_id, self.set_id)
            self.assertEqual((stats['total'], stats['documents_total'],
                              stats['documents_complete'], stats['units_total'],
                              stats['units_complete'], stats['percent']),
                             (0, 1, 1, 1, 1, 100))
            c.execute('UPDATE acts SET is_active=0')
            stats = package_sets.stats(c, self.project_id, self.set_id)
            self.assertEqual((stats['documents_total'], stats['units_total'], stats['percent']),
                             (0, 0, 0))

    def test_requirement_and_its_document_count_as_one_unit(self):
        with connect(self.db) as c:
            c.execute('UPDATE acts SET is_active=0 WHERE id<>?', (self.act_id,))
            package_sets.add_requirement(c, self.set_id, {
                'title': 'Акт', 'work_scope': 'Монтаж', 'basis': 'Перечень',
                'kind': 'act', 'act_id': self.act_id})
            stats = package_sets.stats(c, self.project_id, self.set_id)
            self.assertEqual((stats['documents_total'], stats['units_total'],
                              stats['units_complete'], stats['percent']), (0, 1, 1, 100))
            c.execute('UPDATE acts SET is_active=1 WHERE id=?', (self.other_act_id,))
            stats = package_sets.stats(c, self.project_id, self.set_id)
            self.assertEqual((stats['documents_total'], stats['documents_complete'],
                              stats['units_total'], stats['units_complete'], stats['percent']),
                             (1, 0, 2, 1, 50))

    def test_multiple_links_best_state_and_cross_requirement_reuse(self):
        with connect(self.db) as c:
            requirement = package_sets.add_requirement(c, self.set_id, {
                'title': 'Акт монтажа', 'work_scope': 'Монтаж', 'basis': 'Перечень',
                'kind': 'act'})
            self.assertEqual(requirement['state_value'], 'missing')
            draft_act = add_act(c, project_id=self.project_id, act_type='АОСР')
            package_sets.add_link(c, requirement['id'], {'kind': 'act', 'act_id': draft_act})
            linked = package_sets.add_link(c, requirement['id'], {'kind': 'act', 'act_id': self.act_id})
            self.assertEqual(len(linked['links']), 2)
            self.assertEqual((linked['state_value'], linked['availability']), ('complete', 'signed'))
            # Один и тот же акт закрывает второе требование.
            second = package_sets.add_requirement(c, self.set_id, {
                'title': 'Повторно', 'work_scope': 'Монтаж', 'basis': 'Перечень',
                'kind': 'act', 'act_id': self.act_id})
            self.assertEqual(second['state_value'], 'complete')
            links = linked['links']
            final_link = next(link for link in links if link['target_id'] == self.act_id)
            after = package_sets.remove_link(c, requirement['id'], final_link['id'])
            self.assertEqual((after['state_value'], after['availability']), ('in_work', 'prepared'))

    def test_binding_mismatch_is_reported_and_not_silently_complete(self):
        with connect(self.db) as c:
            requirement = package_sets.add_requirement(c, self.set_id, {
                'title': 'Акт по форме', 'work_scope': 'Монтаж', 'basis': 'Перечень',
                'kind': 'act', 'act_type': 'АОСР', 'act_id': self.act_id})
            self.assertEqual(requirement['state_value'], 'complete')
            c.execute("UPDATE acts SET act_type='АОСР2' WHERE id=?", (self.act_id,))
            matrix = package_sets.matrix(c, self.project_id, self.set_id)
            self.assertEqual(matrix['requirements'][0]['state_value'], 'binding_mismatch')
            report = workflow.report(c, self.project_id)
            self.assertIn('requirement_binding_mismatch', [finding['code'] for finding in report['findings']])

    def test_report_distinguishes_no_set_empty_set_and_missing(self):
        self.seed(act_id=self.act_id)
        with connect(self.db) as c:
            self.assertTrue(package_sets.matrix(c, self.project_id)['configured'])
            empty = package_sets.create_set(c, {'project_id': self.project_id, 'name': 'Пустой'})
            report = workflow.report(c, self.project_id)
            self.assertIn('set_empty', [finding['code'] for finding in report['findings']])
            package_sets.activate_set(c, self.set_id)
            package_sets.delete_set(c, empty['id'])
            package_sets.add_requirement(c, self.set_id, {
                'title': 'Нет документа', 'work_scope': 'Монтаж', 'basis': 'Перечень', 'kind': 'scheme'})
            report = workflow.report(c, self.project_id)
            self.assertIn('requirement_missing', [finding['code'] for finding in report['findings']])
            # Необязательное требование не блокирует проверку.
            package_sets.add_requirement(c, self.set_id, {
                'title': 'Необязательный', 'work_scope': 'Монтаж', 'basis': 'Перечень',
                'kind': 'scheme', 'is_required': 0})
            report = workflow.report(c, self.project_id)
            missing = [finding for finding in report['findings'] if finding['code'] == 'requirement_missing']
            self.assertEqual(len(missing), 1)
            # Пустой перечень при наличии документов не даёт set_empty:
            # готовность считается по этим документам.
            empty_with_documents = package_sets.create_set(
                c, {'project_id': self.project_id, 'name': 'С документами'})
            c.execute('UPDATE acts SET package_set_id=? WHERE id IN (?,?)',
                      (empty_with_documents['id'], self.act_id, self.other_act_id))
            package_sets.activate_set(c, empty_with_documents['id'])
            report = workflow.report(c, self.project_id)
            self.assertNotIn('set_empty', [finding['code'] for finding in report['findings']])
        database = self.root / 'fresh-empty.db'
        initialize(database)
        with connect(database) as c:
            oid = add_object(c, 'Без комплекта')
            pid = add_project(c, object_id=oid, section_code='ВК', code='РД', name='Раздел')
            self.assertIn('requirements_not_configured',
                          [finding['code'] for finding in workflow.report(c, pid)['findings']])

    def test_missing_csv_columns_and_audited_route(self):
        self.seed(act_id=self.act_id)
        with connect(self.db) as c:
            data = package_sets.missing_rows(c, self.project_id, self.set_id)
            self.assertEqual(data['rows'], [])
            package_sets.add_requirement(c, self.set_id, {
                'title': 'Нет схемы', 'work_scope': 'Монтаж', 'basis': 'Перечень', 'kind': 'scheme'})
            data = package_sets.missing_rows(c, self.project_id, self.set_id)
            self.assertEqual(data['rows'][0][1], 'Нет схемы')
            self.assertEqual(data['rows'][0][3], 'Да')
            self.assertEqual(data['rows'][0][4], 'Документ отсутствует')

    def test_default_set_contains_position_last_and_first_name_and_stays_active(self):
        with connect(self.db) as c:
            oid = add_object(c, 'Новый объект')
            pid = add_project(c, object_id=oid, section_code='АР', code='РД-АР', name='Архитектура')
            created = package_sets.ensure_default_set(c, pid, 'Инженер Петров Иван')
            self.assertEqual((created['name'], created['responsible'], created['is_active']),
                             ('Основной комплект', 'Инженер Петров Иван', 1))
            second = package_sets.create_set(c, {'project_id': pid, 'name': 'Второй', 'is_active': 0})
            self.assertEqual(package_sets.default_set(c, pid)['id'], created['id'])
            package_sets.activate_set(c, second['id'])
            self.assertEqual(package_sets.default_set(c, pid)['id'], second['id'])
            with self.assertRaises(ValueError):
                package_sets.update_set(c, second['id'], {'is_active': 0})
            package_sets.delete_set(c, second['id'])
            self.assertEqual(package_sets.default_set(c, pid)['id'], created['id'])
            self.assertEqual(package_sets.default_set(c, pid)['is_active'], 1)

    def test_deleting_active_set_promotes_next_and_reassigns_documents(self):
        with connect(self.db) as c:
            second = package_sets.create_set(c, {'project_id': self.project_id, 'name': 'Второй',
                                                 'is_active': 0})
            package_sets.delete_set(c, self.set_id)
            active = package_sets.default_set(c, self.project_id)
            self.assertEqual(active['id'], second['id'])
            self.assertEqual(active['is_active'], 1)
            self.assertEqual(c.execute('SELECT package_set_id FROM acts WHERE id=?',
                                       (self.act_id,)).fetchone()[0], second['id'])
            self.assertEqual(c.execute('SELECT package_set_id FROM schemes WHERE id=?',
                                       (self.scheme_id,)).fetchone()[0], second['id'])

    def test_readiness_requires_all_signatures_and_signed_scan(self):
        with connect(self.db) as c:
            act_id = add_act(c, project_id=self.project_id, act_type='АОСР2')
            requirement = package_sets.add_requirement(c, self.set_id, {
                'title': 'Документ', 'work_scope': 'Монтаж', 'basis': 'Перечень',
                'kind': 'act', 'act_id': act_id})
            self.assertEqual(requirement['state_value'], 'in_work')
            self.assertIn('не подписан', requirement['state_reason'])
            c.execute("INSERT INTO document_versions(act_id,ordinal,card_json,signers_json) "
                      "VALUES (?,1,'{}','[]')", (act_id,))
            c.execute("INSERT INTO act_execution_status"
                      "(act_id,state,work_description,basis,signers_json,signed_date) "
                      "VALUES (?,'signed','Работы','Основание','{}','2026-02-01')", (act_id,))
            requirement = package_sets.matrix(c, self.project_id, self.set_id)['requirements'][0]
            self.assertEqual(requirement['state_value'], 'in_work')
            self.assertIn('скан', requirement['state_reason'])
            c.execute('UPDATE document_versions SET signed_attachment_id=? WHERE act_id=?',
                      (self.attachment_id, act_id))
            requirement = package_sets.matrix(c, self.project_id, self.set_id)['requirements'][0]
            self.assertEqual(requirement['state_value'], 'complete')

    def test_documents_and_registry_follow_active_set(self):
        with connect(self.db) as c:
            second = package_sets.create_set(c, {'project_id': self.project_id, 'name': 'Второй',
                                                 'is_active': 0})
            package_sets.activate_set(c, second['id'])
            act_id = add_act(c, project_id=self.project_id, act_type='АОСР2')
            scheme_id = add_scheme(c, project_id=self.project_id, num='2', name='Схема второго')
            self.assertEqual(c.execute('SELECT package_set_id FROM acts WHERE id=?',
                                       (act_id,)).fetchone()[0], second['id'])
            self.assertEqual(c.execute('SELECT package_set_id FROM schemes WHERE id=?',
                                       (scheme_id,)).fetchone()[0], second['id'])
            rows = registry_rows(c, self.project_id, detailed=True, set_id=second['id'])
            self.assertIn(act_id, [row['id'] for row in rows if row['entity'] == 'act'])
            self.assertNotIn(self.act_id, [row['id'] for row in rows if row['entity'] == 'act'])
            self.assertIn(scheme_id, [row['id'] for row in rows if row['entity'] == 'scheme'])
            self.assertNotIn(self.scheme_id, [row['id'] for row in rows if row['entity'] == 'scheme'])

    def test_package_deliveries_crud(self):
        with connect(self.db) as c:
            item = package_sets.add_delivery(c, self.set_id, {
                'transfer_date': '2026-03-01', 'recipient': 'Заказчик', 'basis': 'Письмо'})
            self.assertEqual((item['transfer_date'], item['recipient'], item['basis']),
                             ('2026-03-01', 'Заказчик', 'Письмо'))
            updated = package_sets.update_delivery(c, item['id'], {
                'transfer_date': '2026-03-02', 'recipient': 'Генподрядчик', 'basis': 'Акт'})
            self.assertEqual((updated['transfer_date'], updated['recipient']),
                             ('2026-03-02', 'Генподрядчик'))
            self.assertEqual(len(package_sets.deliveries(c, self.set_id)), 1)
            self.assertEqual(package_sets.detail(c, self.set_id)['deliveries'][0]['id'], item['id'])
            package_sets.delete_delivery(c, item['id'])
            self.assertEqual(package_sets.deliveries(c, self.set_id), [])

    def test_reads_do_not_change_business_rows(self):
        self.seed(act_id=self.act_id)
        before = dump(self.db)
        with connect(self.db) as c:
            c.execute('PRAGMA query_only = ON')
            changes = c.total_changes
            package_sets.list_sets(c, self.project_id)
            package_sets.detail(c, self.set_id)
            package_sets.matrix(c, self.project_id, self.set_id)
            package_sets.targets(c, self.project_id)
            package_sets.missing_rows(c, self.project_id, self.set_id)
            self.assertEqual(c.total_changes, changes)
        self.assertEqual(before, dump(self.db))

    def test_cli_package_set_list_without_writing(self):
        self.seed(act_id=self.act_id)
        before = dump(self.db)
        ctx = ServiceContext(database=self.db)
        result = execute_cli(ctx, local_actor(), SimpleNamespace(
            command='package-set-list', project_id=self.project_id, set_id=None))
        self.assertEqual(result['sets'][0]['requirements_count'], 1)
        self.assertEqual(result['sets'][0]['stats']['complete'], 1)
        detail = execute_cli(ctx, local_actor(), SimpleNamespace(
            command='package-set-list', project_id=self.project_id, set_id=self.set_id))
        self.assertEqual(detail['set']['id'], self.set_id)
        self.assertEqual(before, dump(self.db))


class PackageSetHttpTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-package-sets-http-')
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

    def post(self, token, action, data):
        return self.client.post('/api/v1/action', headers={'X-ITD-Token': token},
                                json={'project_id': self.project_id, 'action': action, 'data': data})

    def test_viewer_reads_and_cannot_write(self):
        editor, viewer = self.token('editor'), self.token('viewer')
        created = self.post(editor, 'package-set-add', {'name': 'Комплект ИД'})
        self.assertEqual(created.status_code, 200, created.text)
        set_id = created.json()['id']
        before = dump(self.state.database)
        for route in (f'/api/v1/package-sets?project_id={self.project_id}',
                      f'/api/v1/package-set?id={set_id}',
                      f'/api/v1/package-set-targets?project_id={self.project_id}',
                      f'/api/v1/package-set/csv?project_id={self.project_id}'):
            self.assertEqual(self.client.get(route, headers={'X-ITD-Token': viewer}).status_code, 200, route)
        self.assertEqual(before, dump(self.state.database))
        self.assertEqual(self.post(viewer, 'package-set-add', {'name': 'Нельзя'}).status_code, 403)
        self.assertEqual(self.post(viewer, 'requirement-add', {
            'set_id': set_id, 'title': 'Нельзя', 'work_scope': 'Монтаж', 'basis': 'Перечень',
            'kind': 'scheme'}).status_code, 403)
        self.assertEqual(self.post(viewer, 'package-set-delete', {'id': set_id}).status_code, 403)
        self.assertEqual(self.post(editor, 'package-set-delete', {'id': set_id}).status_code, 403)
        # Единственный комплект удалить нельзя: в разделе всегда остаётся активный.
        self.assertEqual(self.post(self.admin, 'package-set-delete', {'id': set_id}).status_code, 400)
        extra = self.post(editor, 'package-set-add', {'name': 'Второй', 'is_active': 0})
        self.assertEqual(extra.status_code, 200, extra.text)
        self.assertEqual(self.post(self.admin, 'package-set-delete', {'id': set_id}).status_code, 200)

    def test_project_creation_makes_active_main_set_with_user_position(self):
        self.assertEqual(self.client.post('/api/v1/account/profile', headers={'X-ITD-Token': self.admin},
                         json={'first_name': 'Администратор', 'last_name': 'ИТД',
                               'position': 'Инженер'}).status_code, 200)
        payload = {'object': {'name': 'Объект с комплектом'}, 'participants': [],
                   'projects': [{'section_code': 'АР', 'code': 'РД-АР', 'name': 'Архитектура'}]}
        saved = self.client.post('/api/v1/save', headers={'X-ITD-Token': self.admin}, json=payload)
        self.assertEqual(saved.status_code, 200, saved.text)
        project_id = saved.json()['projects'][0]['id']
        sets = self.client.get(f'/api/v1/package-sets?project_id={project_id}',
                               headers={'X-ITD-Token': self.admin}).json()['sets']
        self.assertEqual([(item['name'], item['responsible'], item['is_active']) for item in sets],
                         [('Основной комплект', 'Инженер ИТД Администратор', 1)])
        project = self.client.get(f'/api/v1/project?project_id={project_id}',
                                  headers={'X-ITD-Token': self.admin}).json()
        self.assertEqual(project['package_set']['name'], 'Основной комплект')

    def test_requirement_links_csv_and_conflict(self):
        editor = self.token('editor')
        created = self.post(editor, 'package-set-add', {'name': 'Комплект ИД'})
        set_id = created.json()['id']
        requirement = self.post(editor, 'requirement-add', {
            'set_id': set_id, 'title': 'Схема', 'work_scope': 'Монтаж', 'basis': 'Перечень',
            'kind': 'scheme'})
        self.assertEqual(requirement.status_code, 200, requirement.text)
        requirement_id = requirement.json()['id']
        with connect(self.state.database) as c:
            scheme_id = c.execute(
                'INSERT INTO schemes (project_id,package_set_id,num,name) VALUES (?,?,?,?)',
                (self.project_id, set_id, '1', 'Схема щита')).lastrowid
        linked = self.post(editor, 'requirement-link-add', {'id': requirement_id, 'kind': 'scheme',
                                                            'scheme_id': scheme_id})
        self.assertEqual(linked.status_code, 200, linked.text)
        self.assertEqual(linked.json()['state_value'], 'complete')
        stale = self.post(editor, 'requirement-set', {
            'id': requirement_id, 'changes': {'title': 'Другое'},
            'expected': {'title': 'Не совпадает'}})
        self.assertEqual(stale.status_code, 400)
        csv = self.client.get(f'/api/v1/package-set/csv?project_id={self.project_id}&set_id={set_id}',
                              headers={'X-ITD-Token': editor})
        self.assertEqual(csv.status_code, 200)
        audit = Path(str(self.state.database) + '.audit.sqlite3')
        with closing(sqlite3.connect(audit)) as c:
            self.assertIn(('package-set-csv',), c.execute('SELECT operation FROM read_events').fetchall())
        self.assertIn('/package-sets.js', self.client.get('/').text)
        self.assertEqual(self.client.get('/package-sets.js').status_code, 200)


if __name__ == '__main__':
    unittest.main()
