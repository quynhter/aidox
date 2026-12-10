"""Привязка оригинала (паспорт, сертификат, качество) к позиции оборудования.

Файл сохраняется в общий архив, получает SHA-256 и связывается с разделом и
ресурсом теми же таблицами, что использует нативная карточка ресурса.
"""
from pathlib import Path
from tempfile import TemporaryDirectory

from .. import archive, storage
from ..assistant_files import AttachmentError
from ..db import atomic_operation
from ..workflow import same_project
from .specification_preview import file_bytes

DOCUMENT_TYPES = {'passport', 'certificate', 'quality', 'order', 'rd', 'scheme', 'other', 'contract'}


@atomic_operation
def bind(c, ctx, project_id, data):
    resource = same_project(c, 'resources', data.get('resource_id'), project_id)
    document_type = data.get('doc_type') or 'passport'
    if document_type not in DOCUMENT_TYPES:
        raise ValueError('Неизвестный тип документа')
    file = data.get('file')
    if not isinstance(file, dict):
        raise AttachmentError('Не передано вложение')
    content = file_bytes(file)
    with TemporaryDirectory(prefix='itd-resource-file-') as folder:
        source = Path(folder) / file['name']
        source.write_bytes(content)
        item_id = archive.import_file(
            c, archive_root=ctx.database.parent / 'archive', source=source,
            doc_type=document_type, title=data.get('title') or file['name'],
        )['id']
        item = c.execute('SELECT * FROM attachments WHERE id=?', (item_id,)).fetchone()
        storage.store_attachment(c, project_id, item, source)
    archive.link_file(c, attachment_id=item_id, entity='project', entity_id=project_id)
    archive.link_file(c, attachment_id=item_id, entity='resource', entity_id=resource['id'])
    return {'attachment_id': item_id, 'resource_id': resource['id'],
            'doc_type': item['file_kind'] or item['doc_type'], 'sha256': item['sha256'],
            'name': item['original_name']}
