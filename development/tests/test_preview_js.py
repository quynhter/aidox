"""Кнопки встроенного просмотра и единые отступы окон."""
from pathlib import Path
import unittest

ROOT = Path(__file__).parents[2]
ASSETS = ROOT / 'app/itd/web_assets'
FRONTEND = ROOT / 'app/frontend/src'


class PreviewUiTests(unittest.TestCase):
    def test_preview_script_is_loaded_before_document_versions(self):
        index = (ASSETS / 'index.html').read_text()
        self.assertIn('src="/preview.js"', index)
        self.assertLess(index.index('src="/preview.js"'), index.index('src="/document-versions.js"'))
        self.assertIn("'/api/preview'", (ROOT / 'app/itd/services/permissions.py').read_text())

    def test_document_versions_have_open_buttons_next_to_downloads(self):
        source = (ASSETS / 'document-versions.js').read_text()
        self.assertIn('data-preview-signed', source)
        self.assertIn('data-preview-document', source)
        signed = source[source.index('data-preview-signed') - 400:source.index('data-preview-signed') + 400]
        self.assertIn('data-download-signed', signed)
        self.assertLess(signed.index('data-preview-signed'), signed.index('data-download-signed'))

    def test_incoming_and_scheme_sections_are_grouped_with_headings(self):
        journals = (ASSETS / 'journals.js').read_text()
        manual = (ASSETS / 'manual.js').read_text()
        self.assertIn('<h3>Документ входного контроля</h3>', journals)
        self.assertIn('previewAttachmentButton(file.id)', journals)
        self.assertIn('<h3>Файлы схемы</h3>', manual)
        self.assertIn('previewAttachmentButton(file.id)', manual)
        remarks = (ASSETS / 'remarks.js').read_text()
        self.assertIn('previewRemarkButton(file.id,file.original_name)', remarks)

    def test_preview_has_html_fallback_for_docx_and_xlsx(self):
        source = (ASSETS / 'preview.js').read_text()
        self.assertIn("['.docx', '.xlsx'].includes(suffix)", source)
        self.assertIn("blob.type.startsWith('text/html')", source)
        self.assertIn('document-preview-html', source)

    def test_ready_viewers_are_loaded_offline(self):
        index = (ASSETS / 'index.html').read_text()
        for name in ('/jszip.min.js', '/docx-preview.min.js', '/xlsx-viewer.js',
                     '/xlsx-viewer-glue.js', '/papaparse.min.js', '/xlsx-viewer.css'):
            self.assertIn(name, index)
        source = (ASSETS / 'preview.js').read_text()
        self.assertIn('window.docx.renderAsync', source)
        self.assertIn('window.Papa.parse', source)
        self.assertIn('xlsxViewer()', source)

    def test_xlsx_contrast_and_csv_use_shared_table(self):
        source = (ASSETS / 'preview.js').read_text()
        self.assertIn('fixXlsxContrast', source)
        self.assertIn('journalTable(headers, body.map', source)
        self.assertIn("nativeTable.setAttribute('data-table-standalone', '')", source)
        self.assertIn('enhanceDataTable(nativeTable)', source)
        self.assertIn('tableColumnType(header.textContent)', source)
        self.assertNotIn('data-csv-search', source)
        css = (FRONTEND / 'workspace.css').read_text()
        self.assertIn('.document-preview-csv{flex:1;min-height:0;overflow:auto;background:var(--surface);color:var(--ink);padding:16px}', css)
        self.assertIn('.document-preview-csv .astryx-data-view{margin-top:0;min-width:0}', css)
        self.assertNotIn('.document-preview-csv-toolbar', css)

    def test_image_preview_has_independent_zoom(self):
        source = (ASSETS / 'preview.js').read_text()
        self.assertIn('setupImageViewer()', source)
        self.assertIn('data-image-zoom-in', source)
        self.assertIn('data-image-fit', source)
        css = (FRONTEND / 'workspace.css').read_text()
        self.assertIn('.document-preview-image-viewport{', css)
        self.assertIn('.document-preview-image-tools{', css)

    def test_preview_is_fullscreen_and_has_no_inset_dialog_ring(self):
        source = (ASSETS / 'preview.js').read_text()
        self.assertIn('workspace-dialog--full', source)
        css = (FRONTEND / 'workspace.css').read_text()
        self.assertIn('.itd-dialog--full{width:100vw!important', css)
        self.assertIn('.itd-dialog{color:var(--ink);background:var(--color-background-popover);box-shadow:0 12px 24px var(--color-shadow)}', css)

    def test_dialog_preview_sections_have_no_extra_padding(self):
        css = (FRONTEND / 'workspace.css').read_text()
        rule = '.dialog-content .preview-section{'
        start = css.index(rule)
        body = css[start:css.index('}', start)]
        self.assertIn('padding:0', body)
        self.assertIn('border:0', body)
        self.assertIn('.dialog-content .preview-section>legend{padding-inline:0}', css)
        self.assertIn('.document-preview-frame{', css)


if __name__ == '__main__':
    unittest.main()
