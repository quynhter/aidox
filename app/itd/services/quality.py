"""Документы качества ресурсов: отвязка, выдача ZIP и распознавание реквизитов."""
import asyncio
import base64
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from ..accounts import Accounts
from ..archive import archived_path, digest
from ..assistant_files import attachment_images, attachment_text
from ..changes import log_event
from ..db import calendar_date
from ..layout import path_component
from ..storage import stored_file

MAX_BYTES = 32 * 1024 * 1024
MAX_TEXT = 80000


def unlink_resource_document(c, project_id, data):
    """Снять документ с ресурса и записей входного контроля этого ресурса.

    Оригинал остаётся в архиве раздела; полное удаление — отдельное действие
    файлового менеджера.
    """
    resource_id = data.get('resource_id')
    attachment_id = data.get('attachment_id')
    if type(resource_id) is not int or type(attachment_id) is not int:
        raise ValueError('Неверная ссылка на документ')
    if not c.execute('SELECT 1 FROM resources WHERE id=? AND project_id=?',
                     (resource_id, project_id)).fetchone():
        raise ValueError('Ресурс не найден в разделе')
    if not c.execute('SELECT 1 FROM project_attachments WHERE project_id=? AND attachment_id=?',
                     (project_id, attachment_id)).fetchone():
        raise ValueError('Документ не связан с разделом')
    links = c.execute('DELETE FROM resource_attachments WHERE resource_id=? AND attachment_id=?',
                      (resource_id, attachment_id)).rowcount
    entries = c.execute("""UPDATE workspace_entries SET attachment_id=NULL
        WHERE project_id=? AND kind='incoming' AND resource_id=? AND attachment_id=?""",
        (project_id, resource_id, attachment_id)).rowcount
    log_event(c, 'quality-unlink', entity='resources', entity_id=resource_id)
    return {'ok': True, 'resource_links_removed': links, 'entries_updated': entries}


def build_quality_zip(connection, project_id, attachment_ids, output):
    """ZIP выбранных документов качества раздела; целостность каждого члена."""
    root = connection.execute('SELECT o.name FROM projects p JOIN objects o ON o.id=p.object_id WHERE p.id=?',
                              (project_id,)).fetchone()
    if not root:
        raise ValueError('Раздел не найден')
    prefix = path_component(root[0]) + '/'
    members, names = [], set()

    def add(path, name, sha):
        if not path.is_file() or digest(path) != sha:
            raise ValueError(f'Целостность файла не подтверждена: {name}')
        member = prefix + 'Документы качества/' + path_component(name, preserve_end=True)
        candidate = member
        index = 1
        while candidate.casefold() in names:
            index += 1
            candidate = str(Path(member).with_stem(Path(member).stem + f' ({index})'))
        names.add(candidate.casefold())
        members.append((path, candidate))

    ids = sorted({int(identity) for identity in attachment_ids})
    if not ids:
        raise ValueError('Не выбраны документы')
    archive = Path(connection.execute('PRAGMA database_list').fetchone()[2]).parent / 'archive'
    for identity in ids:
        row = connection.execute('''SELECT a.* FROM attachments a
            JOIN resource_attachments ra ON ra.attachment_id=a.id
            JOIN resources r ON r.id=ra.resource_id
            WHERE r.project_id=? AND a.id=?''', (project_id, identity)).fetchone()
        if row is None:
            raise ValueError('Документ не связан с ресурсами раздела')
        stored = connection.execute('SELECT id,path FROM files WHERE project_id=? AND attachment_id=?',
                                    (project_id, identity)).fetchone()
        source = stored_file(connection, stored) if stored else archived_path(archive, row['storage_path'])
        add(source, row['original_name'], row['sha256'])
    with ZipFile(output, 'x', compression=ZIP_DEFLATED) as result:
        result.writestr(prefix + 'Документы качества/', '')
        for path, member in members:
            result.write(path, member)
    return {'attachments': ids}


def ocr_assistant(accounts):
    with accounts.connect() as c:
        return c.execute('SELECT * FROM assistants WHERE ocr_enabled=1 AND active=1 ORDER BY id LIMIT 1').fetchone()


def _document_bytes(c, ctx, project_id, data):
    file = data.get('file')
    if file is not None:
        if not isinstance(file, dict):
            raise ValueError('Некорректный файл')
        name = file.get('name')
        if not isinstance(name, str) or not name or '/' in name or '\\' in name or name in ('.', '..'):
            raise ValueError('Недопустимое имя файла')
        content = base64.b64decode(file.get('content'), validate=True)
        if not 0 < len(content) <= MAX_BYTES:
            raise ValueError('Размер файла должен быть больше нуля и не превышать 32 МБ')
        return name, content
    attachment_id = data.get('attachment_id')
    if attachment_id is not None:
        if type(attachment_id) is not int:
            raise ValueError('Неверная ссылка на документ')
        row = c.execute('SELECT a.* FROM attachments a JOIN project_attachments pa ON pa.attachment_id=a.id '
                        'WHERE pa.project_id=? AND a.id=?', (project_id, attachment_id)).fetchone()
        if row is None:
            raise ValueError('Документ не связан с разделом')
        stored = c.execute('SELECT id,path FROM files WHERE project_id=? AND attachment_id=?',
                           (project_id, attachment_id)).fetchone()
        archive = Path(c.execute('PRAGMA database_list').fetchone()[2]).parent / 'archive'
        path = stored_file(c, stored) if stored else archived_path(archive, row['storage_path'])
        if not path.is_file() or digest(path) != row['sha256']:
            raise ValueError('Целостность оригинала не подтверждена')
        return row['original_name'], path.read_bytes()
    raise ValueError('Укажите файл или документ')


def _extract_json(raw):
    text = raw.strip()
    if text.startswith('```'):
        text = text.split('\n', 1)[-1] if '\n' in text else text
        if text.rstrip().endswith('```'):
            text = text.rstrip()[:-3]
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end <= start:
        raise ValueError('Модель не вернула реквизиты документа')
    try:
        value = json.loads(text[start:end + 1])
    except ValueError:
        raise ValueError('Модель вернула некорректный ответ распознавания') from None
    if not isinstance(value, dict):
        raise ValueError('Модель вернула некорректный ответ распознавания')
    return value


def _clean_text(value):
    if isinstance(value, str) and value.strip():
        return value.strip()
    return ''


def recognize_document(c, ctx, project_id, data):
    """Одно распознавание качества через единственного ассистента с флагом OCR."""
    from .. import llm
    from ..incoming import DOCUMENT_TYPES
    from ..read_audit import record
    from .providers import config_path

    if not c.execute('SELECT 1 FROM projects WHERE id=?', (project_id,)).fetchone():
        raise ValueError('Раздел не найден')
    assistant = ocr_assistant(Accounts(ctx.database.with_name(ctx.database.name + '.accounts.sqlite3')))
    if assistant is None:
        raise ValueError('Ассистент для распознавания не настроен')
    name, content = _document_bytes(c, ctx, project_id, data)
    suffix = Path(name).suffix.lower()
    images = attachment_images(content, suffix)
    if images:
        user_content = 'Извлеки реквизиты документа качества из приложенных страниц файла.'
    else:
        text = (attachment_text(content, suffix) or '').strip()
        if not text:
            raise ValueError('Не удалось прочитать содержимое файла; прикрепите PDF или изображение')
        user_content = text[:MAX_TEXT]
    profiles = llm.profiles(config_path(Accounts(ctx.database.with_name(ctx.database.name + '.accounts.sqlite3'))))
    profile = profiles.get(assistant['provider'])
    if profile is None:
        raise ValueError('Подключение ассистента распознавания не настроено')
    types = ', '.join(f'{code} — {label}' for code, label in DOCUMENT_TYPES.items())
    system = ('Ты извлекаешь реквизиты документа качества (сертификата, паспорта, декларации и т. п.). '
              'Верни строго один JSON-объект без пояснений и без текста вокруг:\n'
              '{"number": "", "type": "", "name": "", "first_date": "", "second_date": ""}\n'
              f'где type — код типа документа из списка: {types}. '
              'Если тип определить нельзя — укажи "other". '
              'name — наименование документа; заполняй, если тип "other" или наименование отличается от имени файла. '
              'first_date — начальная дата (дата выпуска или начала действия) в формате ГГГГ-ММ-ДД; '
              'обычно присутствует. second_date — конечная дата (окончание действия) в формате ГГГГ-ММ-ДД; '
              'встречается не всегда. Отсутствующие значения — пустые строки. Не выдумывай реквизиты: '
              'чего в документе нет, то оставляй пустым.')

    async def collect():
        parts = []
        async for kind, value in llm.stream(profile, assistant['model'], system,
                                            [{'role': 'user', 'content': user_content, 'images': images}], []):
            if kind == 'delta':
                parts.append(value)
        return ''.join(parts)

    value = _extract_json(asyncio.run(collect()))
    doc_type = value.get('type')
    if doc_type not in DOCUMENT_TYPES:
        doc_type = 'other'
    first = calendar_date(_clean_text(value.get('first_date')) or None)
    second = calendar_date(_clean_text(value.get('second_date')) or None)
    result = {'number': _clean_text(value.get('number')), 'type': doc_type,
              'name': _clean_text(value.get('name')),
              'first_date': first or '', 'second_date': second or ''}
    from .context import current_actor
    actor = current_actor.get()
    record(ctx.database, 'quality-ocr', project_id=project_id, release_ids=[],
           source=actor.source if actor else 'web', user_id=actor.user_id if actor else None)
    return result