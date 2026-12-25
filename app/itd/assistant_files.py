"""Read user-selected chat attachments without archiving them in the workspace."""
import base64
import hashlib
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

from .readers import read_document

MAX_BYTES = 16 * 1024 * 1024
MAX_TEXT = 400_000
MAX_IMAGE_PAGES = 24
MAX_IMAGE_BASE64 = 6_400_000          # изображения одного PDF, символов Base64
MAX_TOTAL_IMAGE_BASE64 = 12_800_000   # все изображения сообщения, символов Base64
TEXT_FORMATS = {'.txt', '.md', '.csv', '.tsv', '.json'}
OFFICE_FORMATS = {'.docx', '.xlsx'}
IMAGE_FORMATS = {'.png', '.jpg', '.jpeg', '.webp'}
IMAGE_MIME = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
              '.webp': 'image/webp'}


class AttachmentError(ValueError):
    """Messages here may be shown directly to the user."""


def attachment_text(data, suffix):
    if suffix in TEXT_FORMATS:
        return data.decode('utf-8-sig')
    if suffix in IMAGE_FORMATS:
        return ''
    return parts_text(attachment_parts(data, suffix))


def pdf_images(data, *, max_pages=MAX_IMAGE_PAGES, budget=MAX_IMAGE_BASE64):
    """Page images for a vision model; the text layer may be absent in a scan."""
    try:
        import pymupdf
    except ImportError as error:
        raise AttachmentError('Для чтения сканов PDF установите pymupdf.') from error
    result, total = [], 0
    with pymupdf.open(stream=data, filetype='pdf') as document:
        for index, page in enumerate(document):
            if index >= max_pages:
                break
            pix = page.get_pixmap(dpi=130, colorspace=pymupdf.csRGB, alpha=False)
            try:
                raw = pix.tobytes('jpeg', jpg_quality=82)
            except TypeError:
                raw = pix.tobytes('jpeg')
            encoded = base64.b64encode(raw).decode('ascii')
            if total + len(encoded) > budget:
                break
            result.append({'mime': 'image/jpeg', 'data': encoded, 'page': index + 1})
            total += len(encoded)
    return result


def attachment_images(data, suffix, *, budget=MAX_IMAGE_BASE64):
    if suffix in IMAGE_FORMATS:
        return [{'mime': IMAGE_MIME[suffix], 'data': base64.b64encode(data).decode('ascii')}]
    if suffix == '.pdf':
        try:
            return pdf_images(data, budget=budget)
        except Exception:
            # A text PDF still works when the renderer cannot produce page images.
            return []
    return []


def attachment_parts(data, suffix):
    if suffix in OFFICE_FORMATS:
        with ZipFile(BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 64 * 1024 * 1024:
                raise AttachmentError('Распакованный документ слишком велик.')
    with TemporaryDirectory() as directory:
        path = Path(directory) / ('attachment' + suffix)
        path.write_bytes(data)
        return read_document(path, strict_pdf=suffix == '.pdf')['parts']


def _text_cell(value):
    if value is None:
        return ''
    # Табуляции и переносы внутри ячейки ломают TSV-строку.
    return str(value).replace('\t', ' ').replace('\r', ' ').replace('\n', ' ')


def parts_text(parts):
    """Читаемый текст; строки таблиц группированы по листам как TSV с маркером листа."""
    lines = []
    title, rows = None, []

    def flush():
        nonlocal title, rows
        if title is not None:
            lines.append(f'=== Лист: {title} ===')
            lines.extend(rows)
        title, rows = None, []

    for part in parts:
        if 'values' not in part:
            flush()
            if 'text' in part and part['text'].strip():
                lines.append(part['text'])
            for table in [part.get('rows', []), *part.get('tables', [])]:
                lines.extend('\t'.join(_text_cell(cell) for cell in row) for row in table)
            continue
        sheet = str(part.get('sheet') or '')
        if sheet != title:
            flush()
            title = sheet
        cells = [_text_cell(value) for value in part['values']]
        while cells and not cells[-1].strip():
            cells.pop()
        if any(cells):
            rows.append('\t'.join(cells))
    flush()
    return '\n'.join(lines)


def read_attachments(files, *, keep_source=False):
    if not isinstance(files, list) or len(files) > 4:
        raise AttachmentError('К сообщению можно приложить до четырёх файлов.')
    result = []
    size = characters = 0
    images_left = MAX_TOTAL_IMAGE_BASE64
    for item in files:
        if not isinstance(item, dict):
            raise AttachmentError('Некорректное вложение.')
        name = item.get('name')
        if (not isinstance(name, str) or not 1 <= len(name) <= 255
                or '/' in name or '\\' in name or any(ord(char) < 32 for char in name)):
            raise AttachmentError('Некорректное имя файла.')
        suffix = Path(name).suffix.lower()
        if suffix not in TEXT_FORMATS | OFFICE_FORMATS | IMAGE_FORMATS | {'.pdf'}:
            raise AttachmentError('Формат файла не поддерживается.')
        try:
            data = base64.b64decode(item['data'], validate=True)
        except (KeyError, ValueError, TypeError):
            raise AttachmentError('Не удалось прочитать вложение.') from None
        size += len(data)
        if size > MAX_BYTES:
            raise AttachmentError('Общий размер вложений превышает 16 МиБ. '
                                  'Прикрепите фрагмент или загрузите документ в рабочее пространство.')
        try:
            content = attachment_text(data, suffix)
            # Бюджет страниц ограничен и сверху бюджетом всего сообщения: несколько PDF
            # вместе не раздувают запрос сверх пропускной способности провайдеров.
            images = (attachment_images(data, suffix, budget=min(MAX_IMAGE_BASE64, images_left))
                      if keep_source else [])
        except AttachmentError:
            raise
        except Exception:
            raise AttachmentError('Не удалось прочитать документ. Для текстовых файлов используйте UTF-8.') from None
        used_images = sum(len(image['data']) for image in images)
        if used_images > images_left:
            raise AttachmentError('Суммарный размер изображений вложений превышает лимит сообщения. '
                                  'Уменьшите количество или размер изображений и прикрепите их отдельно.')
        images_left -= used_images
        if not content.strip() and not images:
            raise AttachmentError('В документе нет текста для чтения.')
        characters += len(content)
        if characters > MAX_TEXT:
            raise AttachmentError((f'Текст вложений превышает {MAX_TEXT:,} символов. '
                                   'Прикрепите фрагмент; для больших таблиц выгрузите нужные листы в CSV.'
                                   ).replace(',', ' '))
        file = {'name': name, 'text': content}
        if images:
            file['images'] = images
        if keep_source:
            file.update(id=uuid4().hex, sha256=hashlib.sha256(data).hexdigest(),
                        content=base64.b64encode(data).decode('ascii'))
        result.append(file)
    return result
