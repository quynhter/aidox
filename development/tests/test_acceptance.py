"""Приёмочный сценарий: замечание → задача → устранение → сдача → комплект."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from itd import package_sets, remarks, tasks, workflow
from itd.accounts import Accounts
from itd.acts import add_act, register_form
from itd.db import add_object, add_project, connect, initialize
from itd.services.context import Actor, ServiceContext, scope


class AcceptanceTests(unittest.TestCase):
    def test_remark_task_resolution_delivery_and_package_flow(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-acceptance-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        database = root / 'itd.db'
        initialize(database)
        accounts = Accounts(Path(str(database) + '.accounts.sqlite3'))
        accounts.initialize()
        user = accounts.create({'first_name': 'Анна', 'last_name': 'Петрова', 'role': 'editor'})['user']
        actor = Actor(user_id=user['id'], role='editor', source='web', name='Анна Петрова')
        with connect(database) as c:
            object_id = add_object(c, 'Приёмочный объект')
            project_id = add_project(c, object_id=object_id, section_code='ЭОМ', code='РД',
                                     name='Электроснабжение')
            register_form(c, code='АОСР', name='Акт освидетельствования',
                          fields=[{'key': 'city', 'kind': 'reference', 'source': 'project.city'}])
            add_act(c, project_id=project_id, act_type='АОСР')

        def release(name, content):
            path = root / name
            path.write_bytes(content)
            with connect(database) as c:
                return c.execute(
                    '''INSERT INTO releases (project_id, act_id, kind, title, path, sha256, mode, selected)
                       VALUES (?, NULL, 'docx', ?, ?, ?, 'final', 0)''',
                    (project_id, name, str(path), hashlib.sha256(content).hexdigest())).lastrowid

        first = release('передан.pdf', b'%PDF first')
        corrected = release('исправлен.pdf', b'%PDF corrected')
        with scope(ServiceContext(database=database), actor), connect(database) as c:
            task_source = remarks.create(c, {'object_id': object_id, 'project_id': project_id,
                                             'description': 'Проверить крепление',
                                             'remark_date': '2026-06-01'})
            task = tasks.create(c, {'object_id': object_id, 'project_id': project_id,
                                    'title': 'Проверить крепление по замечанию',
                                    'assignee_user_id': user['id'], 'remark_id': task_source['id'],
                                    'due_date': '2026-06-05'})
            tasks.transition(c, task['id'], 'start', None, 1)
            tasks.transition(c, task['id'], 'submit', None, 2)
            accepted_task = tasks.transition(c, task['id'], 'accept', None, 3)
            self.assertEqual(accepted_task['status'], 'Выполнена')
            delivery = workflow.add_delivery(c, project_id, {
                'release_id': first, 'recipient': 'Технический заказчик',
                'event_date': '2026-06-10', 'source': 'Письмо 1', 'note': 'Передано'})
            workflow.set_delivery(c, delivery['id'], {
                'status': 'remarks', 'event_date': '2026-06-11',
                'source': 'Письмо 2', 'note': 'Замечания'}, {'revision': 1})
            remark = workflow.add_remark(c, delivery['id'], {
                'description': 'Уточнить дату', 'source': 'Лист замечаний, п. 1'})
            resolved = workflow.resolve_remark(c, remark['id'], {
                'resolution': 'Дата уточнена', 'resolution_source': 'Отчёт 12',
                'resolution_date': '2026-06-12', 'resolution_release_id': corrected},
                {'status': 'open'})
            self.assertEqual(resolved['status'], 'Устранено')
            workflow.set_delivery(c, delivery['id'], {
                'status': 'corrected', 'release_id': corrected, 'event_date': '2026-06-13',
                'source': 'Письмо 3', 'note': 'Исправлено'}, {'revision': 2, 'status': 'remarks'})
            workflow.set_delivery(c, delivery['id'], {
                'status': 'sent', 'event_date': '2026-06-14',
                'source': 'Письмо 4', 'note': 'Передано повторно'}, {'revision': 3, 'status': 'corrected'})
            workflow.set_delivery(c, delivery['id'], {
                'status': 'accepted', 'event_date': '2026-06-15',
                'source': 'Письмо 5', 'note': 'Принято'}, {'revision': 4, 'status': 'sent'})
            set_item = package_sets.create_set(c, {'project_id': project_id, 'name': 'Комплект ИД'})
            package_sets.add_requirement(c, set_item['id'], {
                'title': 'Схема щита', 'work_scope': 'Монтаж', 'basis': 'Перечень', 'kind': 'scheme'})
            report = workflow.report(c, project_id)
            self.assertFalse([finding for finding in report['findings'] if finding['code'] == 'open_remark'])
            self.assertIn('requirement_missing', [finding['code'] for finding in report['findings']])
            missing = package_sets.missing_rows(c, project_id)
            self.assertEqual(missing['rows'][0][1], 'Схема щита')
            self.assertEqual(missing['rows'][0][4], 'Документ отсутствует')
            self.assertEqual(c.execute('SELECT status FROM deliveries WHERE id=?',
                                       (delivery['id'],)).fetchone()[0], 'accepted')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM remarks WHERE delivery_id IS NOT NULL').fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
