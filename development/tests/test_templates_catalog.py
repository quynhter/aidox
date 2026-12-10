"""Единый каталог шаблонов: схема, поля и общее оформление DOCX."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from docx import Document

from itd import template_library
from itd.acts import add_act, generate
from itd.db import add_object, add_project, connect, initialize
from itd.form_catalog import available_forms, ensure_act_form
from itd.acts import register_form
from itd.docx_render import render_docx

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / 'app' / 'templates'
CATALOG = TEMPLATES / 'templates.json'


class TemplateCatalogTests(unittest.TestCase):
    def test_catalog_entries_are_complete_and_unique(self):
        data = template_library.load()
        self.assertEqual(data['format'], 1)
        entries = data['templates']
        self.assertGreaterEqual(len(entries), 3)
        names = [item['filename'] for item in entries]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(names), len({item['code'] for item in entries}))
        for item in entries:
            with self.subTest(filename=item['filename']):
                self.assertTrue((TEMPLATES / item['filename']).is_file())
                self.assertTrue(item['group'])
                self.assertTrue(item['title'])
                self.assertIsInstance(item['fields'], dict)

    def test_fields_have_labels_kinds_and_table_columns(self):
        fields = template_library.fields('СП_77.13330.2016_А.1.docx')
        self.assertEqual(fields['city']['label'], 'Город')
        self.assertEqual(fields['city']['kind'], 'reference')
        self.assertEqual(fields['table_5']['label'], 'Переданы в производство работ')
        self.assertEqual(fields['table_5']['kind'], 'table')
        self.assertEqual(fields['table_5']['fields']['serial_number']['key'], 'serial_number')
        self.assertEqual(fields['table_5']['fields']['quantity']['label'], 'Количество')
        for key, field in fields.items():
            with self.subTest(key=key):
                self.assertEqual(field['key'], key)
                self.assertIn(field['kind'], {'literal', 'reference', 'table', 'signatory'})

    def test_converted_legacy_markers_keep_meaning(self):
        a4 = template_library.fields('СП_77.13330.2016_А.4.docx')
        self.assertEqual(a4['measurements']['label'], 'Измерения оптических волокон')
        self.assertEqual(list(a4['measurements']['fields']),
                         ['length', 'number_fibre', 'passport_attenuation_fibre',
                          'input_power', 'output_power', 'attenuation',
                          'attenuation_coefficient', 'inspection_date'])
        self.assertEqual(a4['measurements']['fields']['input_power']['label'], 'Авх, дБ')
        a5 = template_library.fields('СП_77.13330.2016_А.5.docx')
        self.assertEqual(a5['work_start']['label'], 'Дата начала монтажных работ')
        self.assertEqual(a5['work_end']['kind'], 'literal')
        self.assertNotIn('form.work_start.day', a5)

    def test_render_fields_bridge_to_existing_engine(self):
        rendered = {field['key']: field for field in
                    template_library.render_fields('СП_77.13330.2016_А.3.docx')}
        self.assertEqual(rendered['city']['source'], 'project.city')
        self.assertEqual(rendered['location_fibre']['value'], '')
        self.assertEqual(rendered['customer_representative_initials']['kind'], 'signatory')
        self.assertEqual(rendered['customer_representative_initials']['role'], 'customer')
        table = rendered['item']
        self.assertEqual(table['kind'], 'table')
        self.assertEqual(table['fields'][0]['source'], 'row.number')

    def test_docx_use_common_page_and_font(self):
        for item in template_library.templates():
            if item['filename'].endswith('.xlsx'):
                continue
            document = Document(TEMPLATES / item['filename'])
            with self.subTest(filename=item['filename']):
                for section in document.sections:
                    size = sorted((section.page_width.cm, section.page_height.cm))
                    self.assertAlmostEqual(size[0], 21.0, places=1)
                    self.assertAlmostEqual(size[1], 29.7, places=1)
                    self.assertAlmostEqual(section.left_margin.cm, 1.5, places=1)
                    self.assertAlmostEqual(section.right_margin.cm, 1.5, places=1)
                    self.assertAlmostEqual(section.top_margin.cm, 1.0, places=1)
                    self.assertAlmostEqual(section.bottom_margin.cm, 1.0, places=1)
                self.assertEqual(document.styles['Normal'].font.name, 'Times New Roman')
                self.assertEqual(document.styles['Normal'].font.size.pt, 12)
                runs = [run for paragraph in document.paragraphs for run in paragraph.runs]
                runs += [run for table in document.tables for row in table.rows
                         for cell in row.cells for paragraph in cell.paragraphs
                         for run in paragraph.runs]
                self.assertTrue(runs)
                self.assertEqual({run.font.name for run in runs}, {'Times New Roman'})
                if ('журнал' not in item['title'].lower() and item['code'] not in {'СП_48_И', 'РЕЕСТР_ИТД', 'ОЖР'}):
                    self.assertTrue(any('Иные лица' in p.text for p in document.paragraphs))

    def test_no_split_date_markers(self):
        for item in template_library.templates():
            if item['filename'].endswith('.xlsx'):
                continue
            text = '\n'.join(p.text for p in Document(TEMPLATES / item['filename']).paragraphs)
            for marker in ('{{ day }}', '{{ month }}', '{{ year }}'):
                self.assertNotIn(marker, text)

    def test_catalog_template_renders_rows_and_participants(self):
        context = {
            'city': 'Москва', 'date': '03.12.2026', 'construction': 'ООО «Заказчик»',
            'construction_representative': 'Иванов И.И.', 'installer': 'ООО «Монтаж»',
            'installer_representative': 'Петров П.П.', 'object': 'Объект',
            'project': 'Проект', 'project_cipher': '123-ЭОМ',
            'table_5': [
                {'number_design_documentation_fibre': 'Чертёж 1', 'quantity': 2, 'notes': 'нет'},
                {'number_design_documentation_fibre': 'Чертёж 2', 'quantity': 3, 'notes': 'да'},
            ],
            'construction_representative_initials': 'Иванов И.И.',
            'installer_representative_initials': 'Петров П.П.',
            'other_person_1': '', 'other_person_2': '', 'other_person_3': '',
        }
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out.docx'
            render_docx(TEMPLATES / 'СП_77.13330.2016_А.1.docx', context, output)
            document = Document(output)
            text = '\n'.join(p.text for p in document.paragraphs)
            text += '\n'.join(c.text for table in document.tables
                              for row in table.rows for c in row.cells)
            self.assertNotIn('{{', text)
            self.assertNotIn('{%', text)
            self.assertIn('Иные лица', text)
            rows = [row for table in document.tables for row in table.rows
                    if any('Чертёж 1' in cell.text or 'Чертёж 2' in cell.text for cell in row.cells)]
            self.assertEqual(len(rows), 2)

    def test_every_catalog_template_renders_with_dummy_values(self):
        for item in template_library.templates():
            fields = template_library.fields(item['filename'])
            context = {}
            for key, field in fields.items():
                context[key] = ([{column: 'X' for column in field.get('fields', {})}]
                                if field['kind'] == 'table' else 'X')
            with tempfile.TemporaryDirectory() as tmp:
                with self.subTest(filename=item['filename']):
                    if item['filename'].endswith('.xlsx'):
                        from openpyxl import load_workbook
                        from itd.xlsx_render import render_xlsx
                        output = Path(tmp) / 'out.xlsx'
                        render_xlsx(TEMPLATES / item['filename'], context, output)
                        sheet = load_workbook(output).active
                        text = '\n'.join(str(cell.value) for row in sheet.iter_rows()
                                          for cell in row if cell.value is not None)
                    else:
                        output = Path(tmp) / 'out.docx'
                        render_docx(TEMPLATES / item['filename'], context, output)
                        document = Document(output)
                        text = '\n'.join(p.text for p in document.paragraphs)
                        text += '\n'.join(cell.text for table in document.tables
                                          for row in table.rows for cell in row.cells)
                    self.assertNotIn('{{', text)
                    self.assertNotIn('{%', text)

    def test_catalog_form_is_available_registered_and_generated(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / 'test.db'
            initialize(database)
            with connect(database) as connection:
                obj = add_object(connection, 'Объект')
                project = add_project(connection, object_id=obj, section_code='ЭОМ',
                                      code='ТЕСТ-ЭОМ', name='Электрооборудование')
                forms = available_forms(connection, project)
                codes = {form['code'] for form in forms}
                self.assertIn('СП_77.13330.2016_А.1', codes)
                self.assertNotIn('И_1_13_07_18', codes)
                ensure_act_form(connection, project, 'СП_77.13330.2016_А.1')
                act = add_act(connection, project_id=project,
                              act_type='СП_77.13330.2016_А.1')
                output = Path(tmp) / 'act.docx'
                generate(connection, act_id=act, templates_dir=TEMPLATES,
                         output=output, draft=True)
                document = Document(output)
                text = '\n'.join(p.text for p in document.paragraphs)
                text += '\n'.join(cell.text for table in document.tables
                                  for row in table.rows for cell in row.cells)
                self.assertNotIn('{{', text)
                self.assertNotIn('{%', text)

    def test_user_template_updates_catalog(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            shutil.copy(CATALOG, folder / 'templates.json')
            database = folder / 'test.db'
            initialize(database)
            code = 'TPL_' + 'a' * 32
            with connect(database) as connection:
                register_form(connection, code=code, name='Пользовательский акт',
                              form_group='act', fields=[
                                  {'key': 'title', 'label': 'Заголовок', 'kind': 'literal',
                                   'value': 'Значение'}])
                connection.execute("INSERT INTO document_templates(code,form_set,original_name) "
                                   "VALUES(?,?,?)", (code, 'Иной комплект', 'Пользовательский.docx'))
                self.assertTrue(template_library.sync_from_db(connection, code, folder))
                entries = template_library.load(folder / 'templates.json')['templates']
                entry = next(item for item in entries if item['code'] == code)
                self.assertEqual(entry['fields']['title']['default'], 'Значение')
                self.assertTrue(template_library.remove(code, folder))
                entries = template_library.load(folder / 'templates.json')['templates']
                self.assertNotIn(code, {item['code'] for item in entries})

    def test_preferred_chooses_active_then_priority(self):
        items = [
            {'filename': 'old.docx', 'title': 'Акт', 'status': 'archived', 'priority': 0, 'valid_from': '2010-01-01'},
            {'filename': 'new.docx', 'title': 'Акт', 'status': 'active', 'priority': 0, 'valid_from': '2023-09-01'},
            {'filename': 'priority.docx', 'title': 'Акт', 'status': 'active', 'priority': 100, 'valid_from': None},
        ]
        self.assertEqual(template_library.preferred(items)[0]['filename'], 'priority.docx')

    def test_xlsx_fields_sit_on_fill_lines(self):
        """Метка поля стоит на линии заполнения, а не на ячейке-подсказке."""
        from openpyxl import load_workbook
        marker = re.compile(r'^\s*\{\{\s*[A-Za-z_][A-Za-z_0-9.]*\s*\}\}\s*$')
        for item in template_library.templates():
            if not item['filename'].endswith('.xlsx'):
                continue
            sheet = load_workbook(TEMPLATES / item['filename']).active
            for row in sheet.iter_rows():
                for cell in row:
                    if not (isinstance(cell.value, str) and marker.match(cell.value)):
                        continue
                    with self.subTest(filename=item['filename'], cell=cell.coordinate):
                        merged = next((rng for rng in sheet.merged_cells.ranges
                                       if rng.min_row <= cell.row <= rng.max_row
                                       and rng.min_col <= cell.column <= rng.max_col), None)
                        self.assertTrue(cell.border.bottom.style or
                                        (merged is not None and merged.max_col > merged.min_col),
                                        f'{cell.coordinate}: поле не на линии заполнения')

    def test_xlsx_template_replaces_cells(self):
        from openpyxl import Workbook, load_workbook
        from itd.xlsx_render import render_xlsx
        with tempfile.TemporaryDirectory() as tmp:
            template = Path(tmp) / 'template.xlsx'
            book = Workbook()
            sheet = book.active
            sheet['A1'] = '{{ city }}'
            sheet['A2'] = 'Объект: {{ object.name }}'
            book.save(template)
            output = Path(tmp) / 'out.xlsx'
            render_xlsx(template, {'city': 'Москва', 'object': {'name': 'Дом'}}, output)
            result = load_workbook(output).active
            self.assertEqual(result['A1'].value, 'Москва')
            self.assertEqual(result['A2'].value, 'Объект: Дом')

    def test_xlsx_template_repeats_rows(self):
        from openpyxl import Workbook, load_workbook
        from itd.xlsx_render import render_xlsx
        with tempfile.TemporaryDirectory() as tmp:
            template = Path(tmp) / 'template.xlsx'
            book = Workbook(); sheet = book.active
            sheet['A1'] = '{% row for item in works %}'
            sheet['B1'] = '{{ item.name }}'
            book.save(template)
            output = Path(tmp) / 'out.xlsx'
            render_xlsx(template, {'works': [{'name': 'Работа 1'}, {'name': 'Работа 2'}]}, output)
            result = load_workbook(output).active
            self.assertEqual(result['B1'].value, 'Работа 1')
            self.assertEqual(result['B2'].value, 'Работа 2')

    def test_xlsx_form_generates_through_acts(self):
        from openpyxl import Workbook, load_workbook
        from itd.acts import register_form
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp); database = folder / 'test.db'
            initialize(database)
            templates = folder / 'templates'; templates.mkdir()
            book = Workbook(); book.active['A1'] = '{{ city }}'
            book.save(templates / 'XLSX_T.xlsx')
            with connect(database) as connection:
                obj = add_object(connection, 'Объект')
                project = add_project(connection, object_id=obj, section_code='ЭОМ',
                                      code='ТЕСТ', name='Раздел')
                register_form(connection, code='XLSX_T', name='Excel-акт', fields=[
                    {'key': 'city', 'label': 'Город', 'kind': 'literal', 'value': 'Москва'}])
                act = add_act(connection, project_id=project, act_type='XLSX_T')
                output = folder / 'out.xlsx'
                generate(connection, act_id=act, templates_dir=templates,
                         output=output, draft=True)
                self.assertEqual(load_workbook(output).active['A1'].value, 'Москва')

    def test_invalid_catalog_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'templates.json'
            base = {'format': 1, 'templates': [
                {'filename': 'a.docx', 'group': 'G', 'fields': {'x': {
                    'key': 'x', 'label': 'X', 'kind': 'literal', 'default': ''}}}]}
            path.write_text(json.dumps(base), encoding='utf-8')
            template_library.load(path)
            for broken in (
                {**base, 'format': 2},
                {'format': 1, 'templates': [{**base['templates'][0], 'filename': '../a.docx'}]},
                {'format': 1, 'templates': [base['templates'][0], base['templates'][0]]},
                {'format': 1, 'templates': [{**base['templates'][0], 'fields': {
                    'x': {'key': 'x', 'label': 'X', 'kind': 'literal', 'default': 1}}}]},
                {'format': 1, 'templates': [{**base['templates'][0], 'fields': {
                    'x': {'key': 'x', 'label': 'X', 'kind': 'table'}}}]},
            ):
                with self.subTest(broken=broken):
                    path.write_text(json.dumps(broken, ensure_ascii=False), encoding='utf-8')
                    with self.assertRaises(ValueError):
                        template_library.load(path)


if __name__ == '__main__':
    unittest.main()
