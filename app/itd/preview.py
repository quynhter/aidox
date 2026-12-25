"""Встроенный просмотр документов без скачивания.

PDF и изображения отдаются браузеру как есть. Форматы Office
преобразуются в PDF локальным LibreOffice. Внешние сервисы не используются:
архив закрыт сеансом, а Google Docs Viewer требует публичный URL документа.
"""
from __future__ import annotations

import atexit
import hashlib
import html
import io
import logging
import shutil
import tempfile
import threading
from pathlib import Path

from .doctor import convert_docx, renderer_path

LOG = logging.getLogger('itd.db')

PDF_SUFFIXES = {'.pdf'}
IMAGE_MIMES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
               '.webp': 'image/webp', '.gif': 'image/gif'}
OFFICE_SUFFIXES = {'.docx', '.doc', '.xlsx', '.xls'}
TEXT_SUFFIXES = {'.txt', '.csv', '.tsv', '.md', '.json', '.xml', '.html', '.htm',
                 '.log', '.sql', '.ini', '.yaml', '.yml', '.py', '.js', '.css',
                 '.conf', '.cfg', '.text'}

_capabilities = None
_capabilities_lock = threading.Lock()
_cache_directory = None
_cache_lock = threading.Lock()


class PreviewUnavailable(ValueError):
    """Формат или локальный преобразователь не поддерживает просмотр."""


def _suffix(name):
    return Path(str(name or '')).suffix.lower()


def capabilities():
    """Быстрая проверка способа просмотра для интерфейса."""
    global _capabilities
    with _capabilities_lock:
        if _capabilities is None:
            executable = renderer_path()
            _capabilities = {
                'pdf': True,
                'images': True,
                'office': bool(executable),
                'office_error': None if executable else 'LibreOffice не найден',
                'docx': True,
                'xlsx': True,
                'fallback': 'html',
                'engine': 'local',
                'google_docs_viewer': False,
            }
        return dict(_capabilities)


def _cache_root():
    global _cache_directory
    with _cache_lock:
        if _cache_directory is None:
            _cache_directory = Path(tempfile.mkdtemp(prefix='itd-preview-'))
            atexit.register(shutil.rmtree, _cache_directory, ignore_errors=True)
        return _cache_directory


def _office_pdf(content, suffix):
    digest = hashlib.sha256(content).hexdigest()
    cache_root = _cache_root()
    target = cache_root / (digest + '.pdf')
    if target.is_file():
        return target.read_bytes()
    # Один преобразователь на процесс: LibreOffice не любит параллельные запуски.
    with _cache_lock:
        if target.is_file():
            return target.read_bytes()
        with tempfile.TemporaryDirectory(prefix='render-', dir=cache_root) as folder:
            source = Path(folder) / ('document' + suffix)
            source.write_bytes(content)
            try:
                output = convert_docx(source, folder)
            except Exception as error:
                LOG.warning('Не удалось подготовить предпросмотр: %s', type(error).__name__)
                raise PreviewUnavailable(
                    'Не удалось подготовить просмотр. Проверьте LibreOffice.') from error
            data = output.read_bytes()
        temporary = target.with_name(target.name + '.tmp')
        temporary.write_bytes(data)
        temporary.replace(target)
        return data


def render(content, name):
    """Вернуть (байты, MIME) для встроенного просмотра."""
    suffix = _suffix(name)
    if suffix in PDF_SUFFIXES:
        return content, 'application/pdf'
    if suffix in IMAGE_MIMES:
        return content, IMAGE_MIMES[suffix]
    if suffix in TEXT_SUFFIXES:
        return _text_html(content).encode('utf-8'), 'text/html; charset=utf-8'
    if suffix in OFFICE_SUFFIXES:
        if capabilities()['office']:
            try:
                return _office_pdf(content, suffix), 'application/pdf'
            except PreviewUnavailable:
                if suffix not in ('.docx', '.xlsx'):
                    raise
                LOG.warning('LibreOffice не подготовил %s; используется HTML-просмотр', suffix)
        if suffix == '.docx':
            try:
                return _docx_html(content).encode('utf-8'), 'text/html; charset=utf-8'
            except Exception as error:
                LOG.warning('Не удалось прочитать DOCX для просмотра: %s', type(error).__name__)
                raise PreviewUnavailable(
                    'Не удалось прочитать документ для просмотра. Скачайте файл.') from error
        if suffix == '.xlsx':
            try:
                return _xlsx_html(content).encode('utf-8'), 'text/html; charset=utf-8'
            except Exception as error:
                LOG.warning('Не удалось прочитать XLSX для просмотра: %s', type(error).__name__)
                raise PreviewUnavailable(
                    'Не удалось прочитать таблицу для просмотра. Скачайте файл.') from error
        raise PreviewUnavailable(
            'Просмотр этого формата недоступен: не найден LibreOffice. Скачайте документ.')
    return _content_kind(content)


def _content_kind(content):
    """Определить тип по содержимому: расширение не всегда есть."""
    if content.startswith(b'%PDF-'):
        return content, 'application/pdf'
    if content.startswith(b'\x89PNG\r\n\x1a\n'):
        return content, 'image/png'
    if content.startswith(b'\xff\xd8\xff'):
        return content, 'image/jpeg'
    if content.startswith((b'GIF87a', b'GIF89a')):
        return content, 'image/gif'
    if len(content) >= 12 and content[:4] == b'RIFF' and content[8:12] == b'WEBP':
        return content, 'image/webp'
    if _looks_text(content):
        return _text_html(content).encode('utf-8'), 'text/html; charset=utf-8'
    raise PreviewUnavailable(
        'Для этого формата предпросмотр недоступен. Скачайте документ.')


def _looks_text(content):
    sample = content[:65536]
    if not sample or b'\x00' in sample:
        return False
    for encoding in ('utf-8', 'cp1251'):
        try:
            text = sample.decode(encoding)
        except UnicodeDecodeError:
            continue
        if text and sum(ch.isprintable() or ch in '\n\r\t' for ch in text) / len(text) > .95:
            return True
    return False


def _text_html(content):
    limit = 2 * 1024 * 1024
    text = content[:limit].decode('utf-8', 'replace')
    if len(content) > limit:
        text += '\n\n[Показаны первые 2 МБ]'
    return _html_document('Просмотр текста', '<pre>' + html.escape(text) + '</pre>')


def _html_document(title, body):
    return ('<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            '<meta name="color-scheme" content="light dark">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<link rel="stylesheet" href="/preview.css">'
            f'<title>{html.escape(title)}</title></head><body>'
            '<div class="document-preview-text">'
            '<p><strong>Упрощённый просмотр.</strong> Для точного вида документа '
            'скачайте файл.</p>' + body + '</div></body></html>')


def _docx_html(content):
    from .docx_preview import render_docx
    return render_docx(content)

def _xlsx_html(content):
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    blocks = []
    try:
        for sheet in list(workbook.worksheets)[:10]:
            blocks.append(f'<h2>{html.escape(sheet.title)}</h2>')
            rows = []
            for index, row in enumerate(sheet.iter_rows(values_only=True)):
                if index >= 200:
                    break
                cells = []
                for value in list(row)[:50]:
                    cells.append(f'<td>{html.escape("" if value is None else str(value))}</td>')
                rows.append('<tr>' + ''.join(cells) + '</tr>')
            if not rows:
                rows.append('<tr><td>Лист пуст.</td></tr>')
            blocks.append('<table border="1" cellspacing="0" cellpadding="6">' + ''.join(rows) + '</table>')
            if (sheet.max_row or 0) > 200 or (sheet.max_column or 0) > 50:
                blocks.append('<p>Показаны первые 200 строк и 50 столбцов.</p>')
        if len(workbook.worksheets) > 10:
            blocks.append('<p>Показаны первые 10 листов.</p>')
    finally:
        workbook.close()
    return _html_document('Просмотр документа', ''.join(blocks))


def preview_attachment(connection, ctx, project_id, attachment_id, raw=False):
    from .archive import archived_path, digest
    from .services.queries import FileResult
    from .storage import stored_file

    project = connection.execute('SELECT object_id FROM projects WHERE id=?',
                                 (project_id,)).fetchone()
    if project is None:
        raise ValueError('Раздел не найден')
    item = connection.execute('''SELECT a.* FROM attachments a WHERE a.id=? AND a.id IN (
        SELECT attachment_id FROM project_attachments WHERE project_id=?
        UNION SELECT ra.attachment_id FROM resource_attachments ra
              JOIN resources r ON r.id=ra.resource_id WHERE r.project_id=?
        UNION SELECT aa.attachment_id FROM act_attachments aa
              JOIN acts a ON a.id=aa.act_id WHERE a.project_id=?
        UNION SELECT sa.attachment_id FROM scheme_attachments sa
              JOIN schemes s ON s.id=sa.scheme_id WHERE s.project_id=?
        UNION SELECT attachment_id FROM object_attachments WHERE object_id=?
    )''', (attachment_id, project_id, project_id, project_id, project_id,
           project['object_id'])).fetchone()
    if item is None:
        raise ValueError('Оригинал не связан с разделом')
    stored = connection.execute(
        'SELECT id,path FROM files WHERE project_id=? AND attachment_id=?',
        (project_id, attachment_id)).fetchone()
    path = (stored_file(connection, stored) if stored else
            archived_path(ctx.database.parent / 'archive', item['storage_path']))
    if not path.is_file() or digest(path) != item['sha256']:
        raise ValueError('Целостность оригинала не подтверждена')
    content = path.read_bytes()
    if raw:
        return FileResult(content, _raw_mime(item['original_name']),
                          item['original_name'], inline=True)
    data, mime = render(content, item['original_name'])
    return FileResult(data, mime, item['original_name'], inline=True)


def preview_remark_file(connection, ctx, attachment_id, raw=False):
    from .archive import archived_path, digest
    from .services.queries import FileResult
    from .storage import stored_file

    item = connection.execute(
        'SELECT a.* FROM attachments a JOIN remark_attachments ra '
        'ON ra.attachment_id=a.id WHERE a.id=?', (attachment_id,)).fetchone()
    if item is None:
        raise ValueError('Файл не приложен к замечанию')
    stored = connection.execute('SELECT id,path FROM files WHERE attachment_id=?',
                                (attachment_id,)).fetchone()
    path = (stored_file(connection, stored) if stored else
            archived_path(ctx.database.parent / 'archive', item['storage_path']))
    if not path.is_file() or digest(path) != item['sha256']:
        raise ValueError('Целостность вложения не подтверждена')
    content = path.read_bytes()
    if raw:
        return FileResult(content, _raw_mime(item['original_name']),
                          item['original_name'], inline=True)
    data, mime = render(content, item['original_name'])
    return FileResult(data, mime, item['original_name'], inline=True)


def preview_release(connection, project_id, release_id, raw=False):
    from .archive import digest
    from .releases import workspace
    from .services.queries import FileResult

    release = connection.execute(
        'SELECT * FROM releases WHERE id=? AND project_id=?',
        (release_id, project_id)).fetchone()
    if release is None:
        raise ValueError('Опубликованный выпуск не найден')
    path = Path(release['path'])
    if not path.is_absolute():
        path = workspace(connection) / path
    if not path.is_file() or digest(path) != release['sha256']:
        raise ValueError('Проверка целостности выпуска не пройдена')
    title = (release['title'] or 'Документ').strip()
    name = title + (path.suffix or ('.xlsx' if release['kind'] == 'xlsx' else '.docx'))
    content = path.read_bytes()
    if raw:
        return FileResult(content, _raw_mime(name), name, inline=True)
    data, mime = render(content, name)
    return FileResult(data, mime, name, inline=True)


def _raw_mime(name):
    suffix = _suffix(name)
    return {
        '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        '.csv': 'text/csv; charset=utf-8',
        '.tsv': 'text/tab-separated-values; charset=utf-8',
    }.get(suffix, 'application/octet-stream')
