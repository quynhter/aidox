"""Реквизиты документов качества: входной контроль, отвязка, ZIP-выдача и OCR."""
import base64
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from itd import db as db_module
from itd.archive import import_file, link_file
from itd.changes import update_record
from itd.db import add_object, add_project, connect, initialize
from itd.http_api import create_app
from itd.incoming import save_incoming_day
from itd.resources import CATEGORIES, add_resource
from itd.server_state import WorkspaceState
from itd.services.assistants import Chats
from itd.services.context import Actor, ServiceContext
from itd.services.projections import project_data
from itd.services.quality import recognize_document, unlink_resource_document

PROFILE = {'protocol': 'chat', 'base_url': 'http://127.0.0.1:1/v1', 'api_key': 'test-secret-not-real'}


class QualityDocumentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-quality-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / 'itd.db'
        initialize(self.path)
        with connect(self.path) as c:
            obj = add_object(c, 'Учебный объект')
            self.project = add_project(c, object_id=obj, section_code='АСУ', code='КАЧ', name='Качество')
            self.resource = add_resource(c, project_id=self.project, name='Шкаф навесной', unit='шт.',
                                         category=CATEGORIES[0])

    def upload(self, c, name='Паспорт.pdf', content=b'fixture-passport'):
        source = self.root / name
        source.write_bytes(content)
        result = import_file(c, archive_root=self.root / 'archive', source=source,
                             doc_type='quality', title=name)
        link_file(c, attachment_id=result['id'], entity='project', entity_id=self.project)
        return result['id']

    def incoming_day(self, c, date='2026-07-01', **extra):
        item = dict(resource_id=self.resource, result='accepted', quantity=1)
        item.update(extra)
        return save_incoming_day(c, self.project, {'date': date, 'resources': [item]},
                                 self.root / 'archive')['entries']

    def test_incoming_day_saves_and_updates_quality_attributes(self):
        with connect(self.path) as c:
            entries = self.incoming_day(c, document_type='quality_certificate',
                                        title='Сертификат качества', doc_num='№ 123',
                                        date_start='2026-01-15', date_end='2026-12-31',
                                        file={'name': 'Сертификат.pdf',
                                              'content': base64.b64encode(b'certificate').decode()})
            saved = entries[0]
            attachment = c.execute('SELECT * FROM attachments WHERE id=?', (saved['attachment_id'],)).fetchone()
            self.assertEqual(attachment['quality_type'], 'quality_certificate')
            self.assertEqual(attachment['title'], 'Сертификат качества')
            self.assertEqual(attachment['doc_num'], '№ 123')
            self.assertEqual(attachment['doc_date'], '2026-01-15')
            self.assertEqual(attachment['date_end'], '2026-12-31')
            self.assertEqual(attachment['file_kind'], 'quality')
            self.assertEqual(json.loads(saved['work_fields'])['incoming_document_type'], 'quality_certificate')
            self.assertTrue(c.execute('SELECT 1 FROM resource_attachments WHERE resource_id=? AND attachment_id=?',
                                      (self.resource, saved['attachment_id'])).fetchone())
            # Повторное сохранение той же записи обновляет реквизиты документа.
            entries = self.incoming_day(c, date='2026-07-01', id=saved['id'], revision=saved['revision'],
                                        doc_num='№ 124', date_end='2027-01-01')
            attachment = c.execute('SELECT * FROM attachments WHERE id=?', (entries[0]['attachment_id'],)).fetchone()
            self.assertEqual(attachment['doc_num'], '№ 124')
            self.assertEqual(attachment['date_end'], '2027-01-01')
            self.assertEqual(attachment['title'], 'Сертификат качества')
            # Запись без документа и без реквизитов не трогает вложение и не падает.
            entries = self.incoming_day(c, date='2026-07-02', resource_id=self.resource)
            self.assertIsNone(entries[0]['attachment_id'])

    def test_incoming_day_rejects_inconsistent_document_data(self):
        with connect(self.path) as c:
            with self.assertRaisesRegex(ValueError, 'раньше начальной'):
                self.incoming_day(c, date='2026-07-02', document_type='passport',
                                  date_start='2026-02-01', date_end='2026-01-01',
                                  file={'name': 'Паспорт.pdf', 'content': base64.b64encode(b'p').decode()})
            with self.assertRaisesRegex(ValueError, 'Некорректная дата'):
                self.incoming_day(c, date='2026-07-03', document_type='passport', date_start='15.01.2026',
                                  file={'name': 'Паспорт.pdf', 'content': base64.b64encode(b'p').decode()})
            with self.assertRaisesRegex(ValueError, 'Выберите тип документа'):
                self.incoming_day(c, date='2026-07-04', document_type='bogus',
                                  file={'name': 'Паспорт.pdf', 'content': base64.b64encode(b'p').decode()})
            self.assertEqual(c.execute('SELECT count(*) FROM attachments').fetchone()[0], 0)

    def test_unlink_keeps_original_and_project_link(self):
        with connect(self.path) as c:
            saved = self.incoming_day(c, document_type='manual',
                                      file={'name': 'Инструкция.pdf',
                                            'content': base64.b64encode(b'instruction').decode()})[0]
            aid = saved['attachment_id']
            result = unlink_resource_document(c, self.project,
                                              {'resource_id': self.resource, 'attachment_id': aid})
            self.assertEqual(result['resource_links_removed'], 1)
            self.assertEqual(result['entries_updated'], 1)
            self.assertIsNone(c.execute('SELECT attachment_id FROM workspace_entries WHERE id=?',
                                        (saved['id'],)).fetchone()[0])
            self.assertIsNone(c.execute('SELECT 1 FROM resource_attachments WHERE resource_id=? AND attachment_id=?',
                                        (self.resource, aid)).fetchone())
            self.assertIsNotNone(c.execute('SELECT 1 FROM attachments WHERE id=?', (aid,)).fetchone())
            self.assertIsNotNone(c.execute('SELECT 1 FROM project_attachments WHERE project_id=? AND attachment_id=?',
                                           (self.project, aid)).fetchone())
            with self.assertRaisesRegex(ValueError, 'Ресурс не найден'):
                unlink_resource_document(c, self.project,
                                         {'resource_id': self.resource + 1000, 'attachment_id': aid})
            with self.assertRaises(ValueError):
                unlink_resource_document(c, self.project, {'resource_id': '1', 'attachment_id': aid})

    def test_quality_documents_projection_lists_only_quality_documents(self):
        with connect(self.path) as c:
            aid = self.upload(c)
            link_file(c, attachment_id=aid, entity='resource', entity_id=self.resource)
            rd = import_file(c, archive_root=self.root / 'archive', source=self._source(c, 'Схема.pdf', b'rd'),
                             doc_type='scheme', title='Схема')
            link_file(c, attachment_id=rd['id'], entity='resource', entity_id=self.resource)
            rows = project_data(c, self.project)['quality_documents']
            self.assertEqual([row['id'] for row in rows], [aid])
            row = rows[0]
            self.assertEqual(row['resource_name'], 'Шкаф навесной')
            self.assertEqual(row['object_name'], 'Учебный объект')
            self.assertEqual(row['section_code'], 'АСУ')
            self.assertEqual(row['section_name'], 'Качество')
            self.assertIsNone(row['quality_type'])

    def _source(self, c, name, content):
        source = self.root / name
        source.write_bytes(content)
        return source

    def test_update_record_validates_quality_fields(self):
        with connect(self.path) as c:
            aid = self.upload(c)
            update_record(c, entity='attachments', record_id=aid,
                          changes={'quality_type': 'passport', 'doc_date': '2026-01-01', 'date_end': '2026-06-01'},
                          expected={'title': 'Паспорт.pdf'})
            row = c.execute('SELECT quality_type, doc_date, date_end FROM attachments WHERE id=?', (aid,)).fetchone()
            self.assertEqual(tuple(row), ('passport', '2026-01-01', '2026-06-01'))
            with self.assertRaisesRegex(ValueError, 'Неизвестный тип'):
                update_record(c, entity='attachments', record_id=aid, changes={'quality_type': 'bogus'})
            with self.assertRaisesRegex(ValueError, 'раньше начальной'):
                update_record(c, entity='attachments', record_id=aid,
                              changes={'doc_date': '2026-02-01', 'date_end': '2026-01-01'})

    def test_migration_backfills_type_from_incoming_entries(self):
        legacy = self.root / 'legacy'
        legacy.mkdir()
        for migration in sorted(db_module.MIGRATIONS.glob('[0-9][0-9][0-9]_*.sql')):
            if int(migration.name.split('_', 1)[0]) <= 36:
                shutil.copy(migration, legacy / migration.name)
        path = self.root / 'old.db'
        original = db_module.MIGRATIONS
        db_module.MIGRATIONS = legacy
        try:
            initialize(path)
        finally:
            db_module.MIGRATIONS = original
        with connect(path) as c:
            obj = add_object(c, 'Старый объект')
            pid = add_project(c, object_id=obj, section_code='СПС', code='СТАР', name='Раздел')
            rid = add_resource(c, project_id=pid, name='Кабель', unit='м', category=CATEGORIES[3])
            source = self._source(c, 'Инструкция.pdf', b'old-instruction')
            attachment = import_file(c, archive_root=self.root / 'archive-old', source=source,
                                     doc_type='quality', title='Инструкция')['id']
            link_file(c, attachment_id=attachment, entity='resource', entity_id=rid)
            c.execute("""INSERT INTO workspace_entries
                (project_id, kind, entry_date, title, resource_id, attachment_id, work_fields)
                VALUES (?, 'incoming', '2026-07-01', ?, ?, ?, ?)""",
                      (pid, 'Кабель', rid, attachment,
                       json.dumps({'incoming_result': 'accepted', 'incoming_document_type': 'manual'})))
        initialize(path)
        with connect(path) as c:
            self.assertEqual(c.execute('SELECT quality_type FROM attachments WHERE id=?', (attachment,)).fetchone()[0],
                             'manual')
            self.assertIsNone(c.execute('SELECT date_end FROM attachments WHERE id=?', (attachment,)).fetchone()[0])


class QualityServiceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='itd-quality-svc-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = WorkspaceState(self.root / 'test.db')
        self.state.prepare()
        self.ctx = ServiceContext(database=self.state.database)
        editor = self.state.accounts.create({'first_name': 'Тест', 'last_name': 'Качество', 'role': 'editor'})
        self.session = self.state.accounts.login(editor['code'])['session']
        self.client = TestClient(create_app(self.state), base_url='http://127.0.0.1:8765')
        self.headers = {'X-ITD-Token': self.session}
        with connect(self.state.database) as c:
            obj = add_object(c, 'Учебный объект')
            self.project = add_project(c, object_id=obj, section_code='АСУ', code='OCR', name='Раздел OCR')
            self.resource = add_resource(c, project_id=self.project, name='Шкаф навесной', unit='шт.',
                                         category=CATEGORIES[0])
        self.addCleanup(patch.stopall)

    def add_assistant(self, name='OCR-ассистент', ocr=True, active=1):
        with self.state.accounts.connect() as c, c:
            c.execute("""INSERT INTO assistants
                (name, instruction, provider, model, allowed_tools, knowledge_bases, active,
                 skill_path, skill_version, ocr_enabled)
                VALUES (?, '', 'test', 'fixture', '[]', '[]', ?,
                 'ai/skills/ai-technical-engineer/SKILL.md', '0', ?)""", (name, active, int(ocr)))
            return c.execute('SELECT last_insert_rowid()').fetchone()[0]

    def incoming_document(self, c, name='Инструкция.txt', content='текст инструкции'.encode()):
        entries = save_incoming_day(c, self.project, {'date': '2026-07-01', 'resources': [
            dict(resource_id=self.resource, result='accepted', quantity=1, document_type='manual',
                 file={'name': name, 'content': base64.b64encode(content).decode()})]},
            self.ctx.database.parent / 'archive')['entries']
        return entries[0]

    def test_ocr_requires_flagged_assistant(self):
        with connect(self.state.database) as c:
            with self.assertRaisesRegex(ValueError, 'не настроен'):
                recognize_document(c, self.ctx, self.project,
                                   {'file': {'name': 'cert.txt', 'content': base64.b64encode('текст'.encode()).decode()}})

    def test_ocr_recognizes_attributes_through_flagged_assistant(self):
        self.add_assistant()
        payloads = []

        async def provider(profile, model, system, history, permitted):
            payloads.append((system, history))
            yield 'delta', ('{"number": "№ 7", "type": "quality_certificate", "name": "", '
                           '"first_date": "2026-01-10", "second_date": ""}')

        with patch('itd.llm.profiles', return_value={'test': PROFILE}), patch('itd.llm.stream', provider):
            with connect(self.state.database) as c:
                result = recognize_document(c, self.ctx, self.project,
                                            {'file': {'name': 'cert.txt',
                                                      'content': base64.b64encode('Сертификат качества № 7'.encode()).decode()}})
        self.assertEqual(result, {'number': '№ 7', 'type': 'quality_certificate', 'name': '',
                                  'first_date': '2026-01-10', 'second_date': ''})
        system, history = payloads[0]
        self.assertIn('quality_certificate', system)
        self.assertEqual(history[0]['content'], 'Сертификат качества № 7')
        sidecar = Path(str(self.state.database) + '.audit.sqlite3')
        with closing(sqlite3.connect(sidecar)) as c:
            self.assertIn('quality-ocr', [row[0] for row in c.execute('SELECT operation FROM read_events')])

    def test_ocr_falls_back_to_other_type_and_reads_attachment(self):
        self.add_assistant()

        async def provider(profile, model, system, history, permitted):
            yield 'delta', '```json\n{"number": "", "type": "неизвестно", "name": "Бланк", ' \
                           '"first_date": "", "second_date": ""}\n```'

        with connect(self.state.database) as c:
            saved = self.incoming_document(c)
        with patch('itd.llm.profiles', return_value={'test': PROFILE}), patch('itd.llm.stream', provider):
            with connect(self.state.database) as c:
                result = recognize_document(c, self.ctx, self.project,
                                            {'attachment_id': saved['attachment_id']})
        self.assertEqual(result['type'], 'other')
        self.assertEqual(result['name'], 'Бланк')

    def test_ocr_flag_belongs_to_one_assistant(self):
        admin = Actor(user_id=1, role='admin', source='assistant', on_behalf_of=1)
        chats = Chats(self.state.accounts)
        data = {'name': 'Ассистент А', 'provider': 'test', 'model': 'fixture',
                'allowed_tools': [], 'knowledge_bases': [], 'ocr_enabled': True}
        first = chats.save(admin, data, {'test': PROFILE})['id']
        second = chats.save(admin, dict(data, name='Ассистент Б'), {'test': PROFILE})['id']
        with self.state.accounts.connect() as c:
            flags = dict(c.execute('SELECT id, ocr_enabled FROM assistants').fetchall())
        self.assertEqual(flags[first], 0)
        self.assertEqual(flags[second], 1)

    def test_quality_package_downloads_selected_documents_with_audit(self):
        with connect(self.state.database) as c:
            saved = self.incoming_document(c)
        aid = saved['attachment_id']
        url = f'/api/v1/quality-package?project_id={self.project}&attachment_ids={aid}'
        archive = self.client.get(url, headers=self.headers)
        self.assertEqual(archive.status_code, 200, archive.text)
        with ZipFile(BytesIO(archive.content)) as zipped:
            member = [name for name in zipped.namelist() if name.endswith('Инструкция.txt')]
            self.assertEqual(len(member), 1)
            self.assertEqual(zipped.read(member[0]), 'текст инструкции'.encode())
        sidecar = Path(str(self.state.database) + '.audit.sqlite3')
        with closing(sqlite3.connect(sidecar)) as c:
            self.assertIn('quality-package-download',
                          [row[0] for row in c.execute('SELECT operation FROM read_events')])
        sidecar.unlink()
        sidecar.mkdir()
        rejected = self.client.get(url, headers=self.headers)
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(rejected.headers['content-type'], 'application/json')

    def test_quality_package_requires_resource_linked_documents(self):
        with connect(self.state.database) as c:
            other = add_resource(c, project_id=self.project, name='Без документа', unit='шт.',
                                 category=CATEGORIES[0])
        missing = self.client.get(f'/api/v1/quality-package?project_id={self.project}&attachment_ids={other}',
                                  headers=self.headers)
        self.assertEqual(missing.status_code, 400)