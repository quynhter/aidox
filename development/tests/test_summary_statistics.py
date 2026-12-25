"""Общая статистика обзора: формула готовности объекта и раздела, чтение без записи."""
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from itd.db import add_object, add_project, connect, initialize
from itd import package_sets, summary
from itd.web import create_server


class SummaryStatisticsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / 'itd.db'
        initialize(self.db)

    def dump(self):
        with closing(sqlite3.connect(self.db)) as c:
            return '\n'.join(c.iterdump())

    def build(self):
        """Объект А: раздел АР (комплекты 0 % и 100 %) и раздел ЭОМ без комплектов; объект Б без разделов."""
        with connect(self.db) as c:
            object_a = add_object(c, 'Объект А')
            c.execute('UPDATE objects SET display_name=? WHERE id=?', ('Рабочее А', object_a))
            section_one = add_project(c, object_id=object_a, section_code='АР', code='РД',
                                      name='Раздел АР')
            first = package_sets.create_set(c, {'project_id': section_one, 'name': 'Основной'})
            package_sets.add_requirement(c, first['id'], {'title': 'Акт', 'work_scope': 'Работы',
                                                          'basis': 'Основание', 'kind': 'act',
                                                          'is_required': 1})
            second = package_sets.create_set(c, {'project_id': section_one, 'name': 'Запасной'})
            package_sets.add_requirement(c, second['id'], {'title': 'Паспорт', 'work_scope': 'Работы',
                                                           'basis': 'Основание', 'kind': 'attachment',
                                                           'state': 'not_applicable',
                                                           'reason': 'Не требуется', 'is_required': 1})
            add_project(c, object_id=object_a, section_code='ЭОМ', code='РД2', name='Раздел ЭОМ')
            add_object(c, 'Объект Б')
            return object_a, section_one

    def test_percent_average_formula_and_read_only(self):
        self.build()
        before = self.dump()
        with connect(self.db) as c:
            result = summary.statistics(c)
        # Просмотр не меняет ни одной таблицы деловой БД.
        self.assertEqual(before, self.dump())
        objects = result['objects']
        self.assertEqual(len(objects), 2)
        object_a = objects[0]
        self.assertEqual(object_a['name'], 'Объект А')
        self.assertEqual(object_a['display_name'], 'Рабочее А')
        sections = {item['section_code']: item for item in object_a['sections']}
        # Раздел: среднее процентов его комплектов — (0 + 100) / 2 = 50.
        self.assertEqual(sections['АР']['percent'], 50)
        self.assertEqual(sections['АР']['sets_count'], 2)
        # Раздел без комплектов даёт 0 %.
        self.assertEqual(sections['ЭОМ']['percent'], 0)
        self.assertEqual(sections['ЭОМ']['sets_count'], 0)
        # Объект: среднее процентов его разделов — (50 + 0) / 2 = 25.
        self.assertEqual(object_a['percent'], 25)
        self.assertEqual(objects[1]['name'], 'Объект Б')
        self.assertEqual(objects[1]['sections'], [])
        self.assertEqual(objects[1]['percent'], 0)

    def test_http_route_serves_statistics_to_viewers(self):
        self.build()
        server = create_server(self.db, 0)
        self.addCleanup(server.server_close)
        _, code = server.prepare()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)

        def http(route, token='', data=None):
            req = Request(server.origin + route,
                          headers={'X-ITD-Token': token, 'Content-Type': 'application/json'},
                          data=None if data is None else json.dumps(data).encode())
            try:
                response = urlopen(req, timeout=10)
            except HTTPError as error:
                response = error
            with response:
                body = response.read()
                return response.code, json.loads(body) if body else None

        status, admin = http('/api/login', data={'code': code})
        self.assertEqual(status, 200)
        token = admin['session']
        self.assertEqual(http('/api/statistics')[0], 403)
        status, data = http('/api/statistics', token)
        self.assertEqual(status, 200)
        self.assertEqual([item['name'] for item in data['objects']], ['Объект А', 'Объект Б'])
        created = http('/api/admin/create', token, {'first_name': 'Наблюдатель',
                                                    'last_name': 'Наблюдатель', 'role': 'viewer'})[1]
        status, viewer = http('/api/login', data={'code': created['code']})
        self.assertEqual(status, 200)
        status, viewer_data = http('/api/statistics', viewer['session'])
        self.assertEqual(status, 200)
        self.assertEqual(viewer_data['objects'][0]['percent'], 25)


if __name__ == '__main__':
    unittest.main()