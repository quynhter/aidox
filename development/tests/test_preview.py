"""Предпросмотр документов: PDF, изображения и проверка встроенной выдачи."""
import unittest
from pathlib import Path
from types import SimpleNamespace

from test_web_workspace import WorkspaceFixture
from itd.archive import digest, import_file, link_file
from itd.db import connect
from itd.docx_preview import render_docx
from itd.preview import (PreviewUnavailable, capabilities, preview_attachment,
                         preview_release, preview_remark_file)
from itd.services.permissions import web_policy


def make_pdf(path):
    from pypdf import PdfWriter
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    with path.open('wb') as handle:
        writer.write(handle)
    return path


class PreviewTests(WorkspaceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        state = self.create()
        self.pid = state['projects'][0]['id']
        self.archive = Path(self.tmp.name) / 'archive'

    def attachment(self, name='Инструкция.pdf'):
        source = make_pdf(Path(self.tmp.name) / name)
        with connect(self.path) as c:
            item = import_file(c, archive_root=self.archive, source=source,
                               doc_type='other', title=name)
            return item['id']

    def test_pdf_attachment_preview_is_inline_and_reads_verified_original(self):
        aid = self.attachment()
        with connect(self.path) as c:
            link_file(c, attachment_id=aid, entity='project', entity_id=self.pid)
            result = preview_attachment(c, SimpleNamespace(database=self.path), self.pid, aid)
        self.assertEqual(result.mime, 'application/pdf')
        self.assertTrue(result.inline)
        self.assertTrue(result.content.startswith(b'%PDF-'))
        self.assertEqual(result.filename, 'Инструкция.pdf')

    def test_unlinked_attachment_is_not_previewed(self):
        aid = self.attachment()
        with connect(self.path) as c, self.assertRaises(ValueError):
            preview_attachment(c, SimpleNamespace(database=self.path), self.pid, aid)

    def test_raw_docx_preview_returns_original_for_browser_viewer(self):
        from docx import Document
        from itd.archive import import_file, link_file
        source_path = Path(self.tmp.name) / 'Акт.docx'
        document = Document()
        document.add_paragraph('Содержимое')
        document.save(source_path)
        with connect(self.path) as c:
            item = import_file(c, archive_root=self.archive, source=source_path,
                               doc_type='other', title='Акт.docx')
            link_file(c, attachment_id=item['id'], entity='project', entity_id=self.pid)
            result = preview_attachment(c, SimpleNamespace(database=self.path), self.pid,
                                        item['id'], raw=True)
        self.assertEqual(result.mime,
                         'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        self.assertTrue(result.inline)
        self.assertTrue(result.content.startswith(b'PK'))

    def test_remark_attachment_preview_checks_attachment_and_hash(self):
        aid = self.attachment('Вложение.pdf')
        with connect(self.path) as c:
            status = c.execute('SELECT name FROM remark_statuses LIMIT 1').fetchone()[0]
            oid = c.execute('SELECT object_id FROM projects WHERE id=?', (self.pid,)).fetchone()[0]
            c.execute('''INSERT INTO remarks(object_id,number,remark_date,description,status,
                         author_name,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)''',
                      (oid, 'ЗМ-1', '2026-01-01', 'Проверка', status, 'Тест',
                       '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'))
            rid = c.execute('SELECT last_insert_rowid()').fetchone()[0]
            c.execute('INSERT INTO remark_attachments(remark_id,attachment_id) VALUES(?,?)',
                      (rid, aid))
            result = preview_remark_file(c, SimpleNamespace(database=self.path), aid)
            self.assertEqual(result.mime, 'application/pdf')
            self.assertTrue(result.inline)
            c.execute('DELETE FROM remark_attachments WHERE remark_id=?', (rid,))
            with self.assertRaises(ValueError):
                preview_remark_file(c, SimpleNamespace(database=self.path), aid)

    def test_release_preview_checks_hash_and_returns_inline_pdf(self):
        path = make_pdf(Path(self.tmp.name) / 'release.pdf')
        with connect(self.path) as c:
            c.execute('''INSERT INTO releases(project_id,kind,title,path,sha256,mode)
                         VALUES(?,?,?,?,?,?)''',
                      (self.pid, 'docx', 'Проверка', str(path), digest(path), 'draft'))
            rid = c.execute('SELECT last_insert_rowid()').fetchone()[0]
            result = preview_release(c, self.pid, rid)
            self.assertEqual(result.mime, 'application/pdf')
            self.assertTrue(result.inline)
            self.assertEqual(result.filename, 'Проверка.pdf')
            c.execute('UPDATE releases SET sha256=? WHERE id=?', ('0' * 64, rid))
            with self.assertRaises(ValueError):
                preview_release(c, self.pid, rid)

    def test_unsupported_format_is_explained_and_google_is_not_used(self):
        from itd.preview import render
        with self.assertRaisesRegex(PreviewUnavailable, 'Скачайте документ'):
            render(b'\x00\x01\x02', 'Алгоритм.bin')
        status = capabilities()
        self.assertTrue(status['pdf'])
        self.assertTrue(status['images'])
        self.assertTrue(status['docx'])
        self.assertTrue(status['xlsx'])
        self.assertEqual(status['engine'], 'local')
        self.assertFalse(status['google_docs_viewer'])

    def test_docx_layout_keeps_indents_alignment_widths_and_merges(self):
        from io import BytesIO
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Cm

        document = Document()
        section = document.sections[0]
        section.page_width = Cm(21)
        section.left_margin = Cm(2)
        section.right_margin = Cm(2)
        paragraph = document.add_paragraph('Основной текст с отступом.')
        paragraph.paragraph_format.first_line_indent = Cm(1.25)
        paragraph.paragraph_format.left_indent = Cm(0.5)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        table = document.add_table(rows=2, cols=3)
        table.style = 'Table Grid'
        table.autofit = False
        table.columns[0].width = Cm(3)
        table.columns[1].width = Cm(6)
        table.columns[2].width = Cm(4)
        table.cell(0, 0).text = 'A'
        table.cell(0, 1).text = 'B'
        table.cell(0, 2).text = 'C'
        table.cell(1, 0).merge(table.cell(1, 1)).text = 'Объединено'
        table.cell(1, 2).text = 'D'
        second = document.add_table(rows=2, cols=2)
        second.style = 'Table Grid'
        second.cell(0, 0).text = 'Верх'
        second.cell(0, 1).text = 'Право'
        second.cell(0, 0).merge(second.cell(1, 0)).text = 'Вертикально'
        source = BytesIO()
        document.save(source)
        output = render_docx(source.getvalue())
        self.assertIn('class="docx-page"', output)
        self.assertIn('text-align:justify', output)
        self.assertIn('margin-left:', output)
        self.assertIn('text-indent:', output)
        self.assertIn('margin-left:14.15pt', output)
        self.assertIn('text-indent:35.45pt', output)
        self.assertIn('colspan="2"', output)
        self.assertIn('rowspan="2"', output)
        self.assertIn('border-collapse:collapse', output)
        self.assertIn('width:', output)
        self.assertIn('border-top:', output)
        self.assertIn('padding:', output)
        self.assertNotIn('font-family:"', output)

    def test_extensionless_and_unknown_files_are_detected_by_content(self):
        from itd.preview import render
        text, mime = render('Привет, ИТД'.encode(), 'README')
        self.assertEqual(mime, 'text/html; charset=utf-8')
        self.assertIn('Привет, ИТД'.encode(), text)
        data, mime = render(b'%PDF-1.4\nbody', 'scan')
        self.assertEqual(mime, 'application/pdf')
        data, mime = render(b'\x89PNG\r\n\x1a\nrest', 'picture')
        self.assertEqual(mime, 'image/png')
        with self.assertRaisesRegex(PreviewUnavailable, 'Скачайте документ'):
            render(b'\x00\x01\x02', 'binary')

    def test_docx_and_xlsx_have_safe_html_preview_without_libreoffice(self):
        from io import BytesIO
        from docx import Document
        from openpyxl import Workbook
        from itd.preview import render

        document = Document()
        document.add_heading('Заголовок', level=1)
        paragraph = document.add_paragraph()
        run = paragraph.add_run('Жирный')
        run.bold = True
        paragraph.add_run(' <script>alert(1)</script>')
        source = BytesIO()
        document.save(source)
        data, mime = render(source.getvalue(), 'Акт.docx')
        self.assertEqual(mime, 'text/html; charset=utf-8')
        self.assertIn(b'<h1 ', data)
        self.assertIn('font-weight:700'.encode(), data)
        self.assertIn(b'&lt;script&gt;alert(1)&lt;/script&gt;', data)
        self.assertNotIn(b'<script>', data)

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Лист'
        sheet['A1'] = '<b>Значение</b>'
        sheet['B2'] = 42
        source = BytesIO()
        workbook.save(source)
        data, mime = render(source.getvalue(), 'Ведомость.xlsx')
        self.assertEqual(mime, 'text/html; charset=utf-8')
        self.assertIn(b'<table', data)
        self.assertIn(b'&lt;b&gt;', data)
        self.assertIn(b'42', data)

    def test_preview_routes_have_separate_read_permissions(self):
        self.assertEqual(web_policy('/api/preview', read=True).role, 'editor')
        self.assertEqual(web_policy('/api/preview/status', read=True).role, 'viewer')
