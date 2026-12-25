"""Полномочия ассистента и MCP: подготовка, применение, объект, файлы, OCR, выпуск."""
import asyncio
import base64
import hashlib
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from zipfile import ZipFile
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from itd import db, document_versions as versions, llm, tools
from itd.assistant_runtime import Runtime
from itd.mcp_server import create_app as mcp_app
from itd.acts import add_act, register_form
from itd.assistant_files import read_attachments
from itd.read_audit import sidecar_path
from itd.resources import CATEGORIES, add_resource
from itd.server_state import WorkspaceState
from itd.services.context import Actor, ServiceContext, accounts_namespace


VERSIONS = {'knowledge_version': 'test-knowledge', 'skills_version': 'test-skills',
            'index_status': 'missing'}
PROFILE = {'protocol': 'chat', 'base_url': 'http://127.0.0.1:1/v1', 'api_key': 'fixture'}


def pdf_bytes():
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def attachment(name, data):
    return {'name': name, 'content': base64.b64encode(data).decode('ascii')}


class AgentParticipantTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='itd-participant-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = WorkspaceState(self.root / 'test.db')
        self.state.prepare()
        self.state.templates = self.root / 'templates'
        self.state.templates.mkdir()
        self.database = self.state.database
        self.ctx = ServiceContext(database=self.database, templates=self.state.templates,
                                  accounts_namespace=accounts_namespace(self.state.accounts.path))
        with db.connect(self.database) as c:
            oid = db.add_object(c, 'Учебный объект')
            self.pid = db.add_project(c, object_id=oid, section_code='ЭОМ', code='P', name='Раздел РД')
        user = self.state.accounts.create({'role': 'editor', 'first_name': 'Тест', 'last_name': 'РД'})
        self.uid = user['user']['id']
        self.assistant = Actor(source='assistant', role='editor', user_id=self.uid, on_behalf_of=self.uid)
        viewer = self.state.accounts.create({'role': 'viewer', 'first_name': 'Наблюдатель', 'last_name': 'РД'})
        self.viewer = Actor(source='assistant', role='viewer', user_id=viewer['user']['id'],
                            on_behalf_of=viewer['user']['id'])
        for target in ('itd.tools.versions', 'itd.mcp_server.versions'):
            mocked = patch(target, return_value=VERSIONS)
            mocked.start()
            self.addCleanup(mocked.stop)

    def invoke(self, actor, name, payload):
        return tools.invoke(self.ctx, actor, name, payload)

    def prepare_apply(self, actor, name, payload):
        draft = self.invoke(actor, name, payload)
        self.assertIn('data', draft, draft)
        view = draft['data']
        self.assertTrue(view['applicable'], view)
        result = self.invoke(actor, 'preview-apply', {'project_id': view['project_id'],
                                                      'preview_id': view['preview_id']})
        self.assertIn('data', result, result)
        self.assertTrue(result['data']['applied'])
        return view, result['data']['result']

    def test_assistant_applies_preview_and_audit_keeps_source(self):
        view, result = self.prepare_apply(self.assistant, 'preview-resources', {
            'project_id': self.pid,
            'rows': [{'operation': 'add', 'name': 'Кабель', 'unit': 'м',
                      'category': 'Кабельная продукция'}],
        })
        self.assertNotIn('preview_hash', view)
        self.assertEqual(result['row'], 1)
        with db.connect(self.database) as c:
            self.assertEqual([row[0] for row in c.execute('SELECT name FROM resources')], ['Кабель'])
            event, = c.execute("SELECT operation,source,result FROM audit_events "
                               "WHERE operation='write-preview-apply'").fetchall()
            self.assertEqual(tuple(event), ('write-preview-apply', 'assistant', 'success'))
        with db.connect(sidecar_path(self.database)) as c:
            event, = c.execute("SELECT source,result,preview_id FROM read_events "
                               "WHERE operation='preview-apply'").fetchall()
            self.assertEqual((event['source'], event['result'], event['preview_id']),
                             ('assistant', 'success', view['preview_id']))
        repeated = self.invoke(self.assistant, 'preview-apply', {
            'project_id': self.pid, 'preview_id': view['preview_id']})
        self.assertEqual(repeated['error']['code'], 'preview_conflict')

    def test_mcp_applies_its_own_preview_and_viewer_is_limited(self):
        mcp = self.assistant.model_copy(update={'source': 'mcp'})
        self.prepare_apply(mcp, 'preview-resources', {
            'project_id': self.pid,
            'rows': [{'operation': 'add', 'name': 'Шкаф', 'unit': 'шт',
                      'category': CATEGORIES[0]}],
        })
        with db.connect(sidecar_path(self.database)) as c:
            self.assertIn('mcp', {row[0] for row in c.execute('SELECT source FROM read_events')})
        self.assertNotIn('preview-apply', {tool.name for tool in tools.available(self.viewer)})
        refused = self.invoke(self.viewer, 'preview-apply', {'project_id': self.pid,
                                                             'preview_id': '0' * 32})
        self.assertEqual(refused['error']['code'], 'forbidden')

    def test_mcp_http_transport_applies_its_own_proposal(self):
        token = self.state.accounts.create_token(
            self.uid, {'name': 'MCP', 'expires_at': time.time() + 3600})
        headers = {'Authorization': 'Bearer ' + token['token'],
                   'Accept': 'application/json, text/event-stream',
                   'MCP-Protocol-Version': '2025-06-18'}
        with TestClient(mcp_app(self.ctx, self.state.accounts),
                        base_url='http://127.0.0.1:8766') as client:
            def rpc(method, params=None):
                return client.post('/mcp', headers=headers,
                                   json={'jsonrpc': '2.0', 'id': 1, 'method': method,
                                         'params': params or {}})

            listed = rpc('tools/list').json()['result']['tools']
            self.assertIn('preview-apply', {tool['name'] for tool in listed})
            draft = rpc('tools/call', {
                'name': 'preview-resources',
                'arguments': {'project_id': self.pid, 'rows': [
                    {'operation': 'add', 'name': 'Из MCP', 'unit': 'шт',
                     'category': CATEGORIES[1]}]},
            }).json()['result']['structuredContent']['data']
            applied = rpc('tools/call', {
                'name': 'preview-apply',
                'arguments': {'project_id': self.pid, 'preview_id': draft['preview_id']},
            }).json()['result']
            self.assertFalse(applied['isError'], applied)
            self.assertTrue(applied['structuredContent']['data']['applied'])
        with db.connect(self.database) as c:
            self.assertEqual(c.execute('SELECT name FROM resources').fetchone()[0], 'Из MCP')
            self.assertEqual(c.execute("SELECT source FROM audit_events "
                                       "WHERE operation='write-preview-apply'").fetchone()[0], 'mcp')

    def test_bootstrap_creates_object_sections_and_participants(self):
        payload = {
            'object_name': 'Новый объект',
            'sections': [{'key': 's1', 'section_code': 'ЭОМ', 'code': 'P-1',
                          'name': 'Электроснабжение'}],
            'organizations': [
                {'key': 'o1', 'full_name': 'ООО Заказчик', 'inn': '7700000001',
                 'roles': ['customer']},
                {'key': 'o2', 'full_name': 'ООО Подрядчик', 'roles': ['builder']},
            ],
            'signatories': [
                {'key': 'p1', 'org_key': 'o1', 'fio': 'Иванов Иван Иванович',
                 'position': 'Директор', 'roles': ['customer']},
                {'key': 'p2', 'org_key': 'o2', 'fio': 'Петров Пётр Петрович',
                 'position': 'Главный инженер', 'roles': ['builder']},
            ],
            'assignments': [
                {'entity': 'organization', 'key': 'o1', 'role': 'customer', 'scope': 'object'},
                {'entity': 'organization', 'key': 'o2', 'role': 'builder', 'scope': 'object'},
            ],
        }
        view = self.invoke(self.assistant, 'preview-object-bootstrap', payload)['data']
        self.assertEqual(view['project_id'], 0)
        self.assertTrue(view['applicable'], view['checks'])
        applied = self.invoke(self.assistant, 'preview-apply', {
            'project_id': 0, 'preview_id': view['preview_id']})['data']
        result = applied['result']
        self.assertGreater(result['object_id'], 0)
        self.assertEqual(result['projects'][0]['key'], 's1')
        with db.connect(self.database) as c:
            oid = result['object_id']
            pid = result['projects'][0]['id']
            self.assertEqual(c.execute('SELECT name FROM objects WHERE id=?', (oid,)).fetchone()[0],
                             'Новый объект')
            self.assertEqual(c.execute('SELECT section_code FROM projects WHERE id=?', (pid,)).fetchone()[0],
                             'ЭОМ')
            self.assertEqual(c.execute('SELECT count(*) FROM package_sets WHERE project_id=?',
                                       (pid,)).fetchone()[0], 1)
            roles = {row[0] for row in c.execute(
                'SELECT role_key FROM object_participants WHERE object_id=?', (oid,))}
            self.assertEqual(roles, {'customer', 'builder'})
            self.assertEqual(c.execute('SELECT count(*) FROM organization_assignments '
                                       'WHERE object_id=?', (oid,)).fetchone()[0], 2)
            self.assertEqual(c.execute('SELECT count(*) FROM signatory_assignments '
                                       'WHERE object_id=?', (oid,)).fetchone()[0], 2)

    def test_bootstrap_duplicate_object_is_a_check_error(self):
        first = {'object_name': 'Повтор', 'sections': [
            {'key': 's1', 'section_code': 'ЭОМ', 'code': 'P', 'name': 'Раздел'}]}
        self.prepare_apply(self.assistant, 'preview-object-bootstrap', first)
        second = self.invoke(self.assistant, 'preview-object-bootstrap', first)['data']
        self.assertFalse(second['applicable'])
        self.assertIn('id', second['checks'][0]['message'])
        refused = self.invoke(self.assistant, 'preview-apply', {
            'project_id': 0, 'preview_id': second['preview_id']})
        self.assertEqual(refused['error']['code'], 'preview_conflict')

    def test_passport_binds_to_resource_and_fact_keeps_file(self):
        with db.connect(self.database) as c:
            rid = add_resource(c, project_id=self.pid, name='Шкаф', unit='шт',
                               category=CATEGORIES[0])
        document = attachment('Паспорт.pdf', pdf_bytes())
        self.prepare_apply(self.assistant, 'preview-resource-files', {
            'project_id': self.pid,
            'rows': [{'operation': 'bind', 'resource_id': rid, 'file': document,
                      'doc_type': 'passport'}],
        })
        with db.connect(self.database) as c:
            self.assertEqual(c.execute('SELECT doc_type FROM attachments').fetchone()[0], 'passport')
            self.assertEqual(c.execute('SELECT resource_id FROM resource_attachments').fetchone()[0], rid)
        fact_file = attachment('Фото.pdf', pdf_bytes())
        self.prepare_apply(self.assistant, 'preview-installation-facts', {
            'project_id': self.pid,
            'rows': [{'operation': 'add', 'resource_id': rid, 'source_key': 'pro-1',
                      'location': 'Щитовая', 'work_description': 'Установлен шкаф',
                      'source': 'Таблица прораба', 'reported_by': 'Прораб',
                      'status': 'confirmed', 'quantity': 1, 'unit': 'шт', 'file': fact_file}],
        })
        with db.connect(self.database) as c:
            fact = c.execute('SELECT resource_id,attachment_id,status FROM work_facts').fetchone()
            self.assertEqual((fact['resource_id'], fact['status']), (rid, 'confirmed'))
            self.assertIsNotNone(fact['attachment_id'])
            self.assertTrue(c.execute('SELECT 1 FROM resource_attachments WHERE resource_id=? '
                                      'AND attachment_id=?', (rid, fact['attachment_id'])).fetchone())

    def test_specification_accepts_ocr_rows_for_textless_pdf(self):
        mcp = self.assistant.model_copy(update={'source': 'mcp'})
        self.prepare_apply(mcp, 'preview-specification', {
            'project_id': self.pid,
            'attachment': attachment('Сканированная спецификация.pdf', pdf_bytes()),
            'rows': [{'position': '1', 'name': 'Кабель', 'unit': 'м', 'quantity': 10,
                      'reference': 'РД-01', 'category': CATEGORIES[3]}],
        })
        with db.connect(self.database) as c:
            self.assertEqual(c.execute('SELECT name FROM resources').fetchone()[0], 'Кабель')
            self.assertEqual(c.execute('SELECT doc_type FROM attachments').fetchone()[0], 'rd')

    def test_assistant_specification_uses_chat_attachment_id(self):
        data = pdf_bytes()
        identity = 'a' * 32
        source = {'name': 'Скан из чата.pdf', 'content': base64.b64encode(data).decode('ascii'),
                  'sha256': hashlib.sha256(data).hexdigest()}
        draft = self.invoke(self.assistant, 'preview-specification', {
            'project_id': self.pid,
            'attachment': {'attachment_id': identity},
            'rows': [{'position': '1', 'name': 'Щит', 'unit': 'шт', 'quantity': 2,
                      'reference': 'РД-02', 'category': CATEGORIES[0]}],
        })
        # The chat attachment id is only resolvable with the thread's source map.
        self.assertEqual(draft['error']['code'], 'invalid_attachment')
        draft = tools.invoke(self.ctx, self.assistant, 'preview-specification', {
            'project_id': self.pid,
            'attachment': {'attachment_id': identity},
            'rows': [{'position': '1', 'name': 'Щит', 'unit': 'шт', 'quantity': 2,
                      'reference': 'РД-02', 'category': CATEGORIES[0]}],
        }, attachments={identity: source})
        self.assertTrue(draft['data']['applicable'], draft)
        applied = self.invoke(self.assistant, 'preview-apply', {
            'project_id': self.pid, 'preview_id': draft['data']['preview_id']})
        self.assertTrue(applied['data']['applied'])
        with db.connect(self.database) as c:
            self.assertEqual(c.execute('SELECT name FROM resources').fetchone()[0], 'Щит')

    def test_pdf_attachment_exposes_page_images_for_all_protocols(self):
        files = read_attachments([{'name': 'scan.pdf',
                                   'data': base64.b64encode(pdf_bytes()).decode('ascii')}],
                                 keep_source=True)
        self.assertEqual(files[0]['text'], '')
        self.assertEqual(len(files[0]['images']), 1)
        self.assertEqual(files[0]['images'][0]['mime'], 'image/jpeg')
        history = [{'role': 'user', 'content': 'Распознай таблицу',
                    'images': files[0]['images']}]
        for protocol, marker in (('chat', 'image_url'), ('anthropic', '"type": "image"'),
                                 ('gemini', 'inlineData')):
            endpoint, headers, body = llm.request(
                {'protocol': protocol, 'base_url': 'http://127.0.0.1:1/v1', 'api_key': 'k'},
                'model', 'system', history, [])
            self.assertIn(marker, json.dumps(body, ensure_ascii=False))

    def test_pdf_page_cap_and_shared_message_image_budget(self):
        import pymupdf
        from itd import assistant_files
        document = pymupdf.open()
        for index in range(assistant_files.MAX_IMAGE_PAGES + 6):
            page = document.new_page()
            if index == 0:
                page.insert_text((72, 72), 'Specification')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scan.pdf'
            document.save(path)
            document.close()
            packet = base64.b64encode(path.read_bytes()).decode('ascii')
        files = read_attachments([{'name': 'scan.pdf', 'data': packet}], keep_source=True)
        self.assertEqual(len(files[0]['images']), assistant_files.MAX_IMAGE_PAGES)
        spent = sum(len(image['data']) for image in files[0]['images'])
        # Второй PDF в то же сообщение не проходит ни по страницам, по бюджету:
        # остаётся только его текстовый слой.
        with patch('itd.assistant_files.MAX_TOTAL_IMAGE_BASE64', spent + 16):
            pair = read_attachments([{'name': 'a.pdf', 'data': packet},
                                     {'name': 'b.pdf', 'data': packet}], keep_source=True)
        self.assertNotIn('images', pair[1])
        total = sum(len(image['data']) for file in pair for image in file.get('images', []))
        self.assertLessEqual(total, spent + 16)

    def test_assistant_runtime_applies_its_own_proposal_in_one_turn(self):
        runtime = Runtime(self.state.accounts)
        root = Actor(source='web', role='admin', user_id=1)
        assistant_id = runtime.chats.save(root, {
            'name': 'Инженер', 'provider': 'test', 'model': 'test'}, {'test': PROFILE})['id']
        rounds = []

        async def provider(profile, model, system, messages, permitted):
            names = [tool.name for tool in permitted]
            self.assertIn('preview-apply', names)
            rounds.append(names)
            if len(rounds) == 1:
                yield 'call', {'name': 'preview-resources', 'id': 't1', 'arguments': {
                    'project_id': self.pid,
                    'rows': [{'operation': 'add', 'name': 'Автомат', 'unit': 'шт',
                              'category': CATEGORIES[1]}]}}
            elif len(rounds) == 2:
                draft = json.loads(messages[-1]['content'])['data']
                yield 'call', {'name': 'preview-apply', 'id': 't2', 'arguments': {
                    'project_id': self.pid, 'preview_id': draft['preview_id']}}
            else:
                yield 'delta', 'Готово'

        async def run():
            thread = runtime.chats.create(self.ctx, self.assistant,
                                          {'assistant_id': assistant_id, 'project_id': self.pid})
            with patch('itd.llm.profiles', return_value={'test': PROFILE}), \
                    patch('itd.llm.stream', provider):
                out = await runtime.start(self.ctx, self.assistant, {
                    'thread_id': thread['id'], 'text': 'Добавь автомат', 'request_key': 'key'}, 
                    lambda: self.assistant)
                await runtime.tasks[out['message_id']]
            return runtime.chats.history(self.ctx, self.assistant, thread['id'])['messages'][-1]

        message = asyncio.run(run())
        self.assertEqual(message['status'], 'complete', message)
        self.assertEqual([call['call']['name'] for call in message['tool_calls']],
                         ['preview-resources', 'preview-apply'])
        self.assertTrue(message['tool_calls'][1]['result']['data']['applied'])
        with db.connect(self.database) as c:
            self.assertEqual(c.execute('SELECT name FROM resources').fetchone()[0], 'Автомат')
            self.assertEqual(c.execute("SELECT source FROM audit_events "
                                       "WHERE operation='write-preview-apply'").fetchone()[0],
                             'assistant')

    def test_document_generate_returns_a_draft_release(self):
        template = self.state.templates / 'GEN_TEST.docx'
        document = Document()
        document.add_paragraph('{{ works }}')
        document.save(template)
        with db.connect(self.database) as c:
            register_form(c, code='GEN_TEST', name='Акт', fields=[
                {'key': 'works', 'kind': 'literal', 'value': 'Монтаж', 'required': True}])
            aid = add_act(c, project_id=self.pid, act_type='GEN_TEST')
            version = versions.ensure(c, self.pid, aid)[-1]
        result = self.invoke(self.assistant, 'document-generate', {
            'project_id': self.pid, 'act_id': aid,
            'id': version['id'], 'revision': version['revision'],
        })
        self.assertIn('data', result, result)
        self.assertGreater(result['data']['release_id'], 0)
        self.assertTrue(Path(result['data']['output']).is_file())
        package = self.invoke(self.assistant, 'package-export', {'project_id': self.pid})
        self.assertIn('data', package, package)
        archive = Path(package['data']['output'])
        self.assertTrue(archive.is_file())
        with ZipFile(archive) as zipped:
            self.assertTrue(any('Черновики' in name for name in zipped.namelist()))
        with db.connect(self.database) as c:
            self.assertIn('document-generate', {row[0] for row in c.execute(
                "SELECT operation FROM audit_events WHERE source='assistant'")})


if __name__ == '__main__':
    unittest.main()
