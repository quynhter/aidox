"""Read operations and verified file delivery, independent of HTTP response IO."""
from dataclasses import dataclass
from pathlib import Path
import tempfile
from types import SimpleNamespace

from ..db import connect
from .operations import operation
from .permissions import web_policy
from .projections import bootstrap, project_data


@dataclass(frozen=True)
class FileResult:
    content: bytes
    mime: str
    filename: str
    inline: bool = False


def download(connection, project_id, release_id):
    from ..archive import digest
    from ..releases import workspace
    release = connection.execute('SELECT * FROM releases WHERE id=? AND project_id=?',
                                 (release_id, project_id)).fetchone()
    if release is None:
        raise ValueError('Опубликованный выпуск не найден')
    path = Path(release['path'])
    if not path.is_absolute():
        path = workspace(connection) / path
    if not path.is_file() or digest(path) != release['sha256']:
        raise ValueError('Проверка целостности выпуска не пройдена')
    title = (release['title'] or 'Документ').strip()
    suffix = path.suffix or '.docx'
    safe = ''.join(ch for ch in title if ch not in '\\/:*?"<>|').strip() or 'Документ'
    return FileResult(path.read_bytes(), 'application/octet-stream', safe + suffix)


def remark_filters(query):
    def first(key):
        return query.get(key, [None])[0]
    def number(key):
        value = first(key)
        if value in (None, ''):
            return None
        return int(value)
    return {'object_id': number('object_id'), 'project_id': number('project_id'),
            'status': first('status'), 'q': first('q'), 'overdue': first('overdue'),
            'limit': number('limit') or 200}


def required_id(query, key, label):
    value = query.get(key, [None])[0]
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f'Не указан идентификатор: {label}') from None
    if number <= 0:
        raise ValueError(f'Не указан идентификатор: {label}')
    return number


def csv_cell(value):
    text = '' if value is None else str(value)
    if text.startswith(('=', '+', '-', '@', '\t', '\r')):
        text = "'" + text
    return '"' + text.replace('"', '""') + '"'


def csv_text(headers, rows):
    lines = [';'.join(csv_cell(value) for value in headers)]
    lines.extend(';'.join(csv_cell(value) for value in row) for row in rows)
    return '\r\n'.join(lines) + '\r\n'


def remark_csv(rows):
    headers = ('Номер', 'Дата', 'Объект', 'Раздел', 'Связанные записи', 'Описание', 'Ответственный',
               'Срок устранения', 'Просрочено', 'Статус', 'Дата закрытия', 'Автор')
    return csv_text(headers, [(
        item['number'], item['remark_date'], item['object_name'], item['project_label'],
        item['target_label'], item['description'], item['responsible_name'], item['due_date'],
        'Да' if item['overdue'] else 'Нет', item['status'], item['closed_at'], item['author_name'],
    ) for item in rows])


def task_filters(query, actor):
    filters = remark_filters(query)
    def integer(key, default):
        try:
            return int(query.get(key, [default])[0] or default)
        except (TypeError, ValueError):
            raise ValueError(f'Неверное значение параметра {key}') from None
    filters['priority'] = query.get('priority', [None])[0]
    filters['scope'] = query.get('scope', ['all'])[0]
    filters['overdue'] = query.get('overdue', [None])[0]
    filters['sort'] = query.get('sort', ['due'])[0]
    filters['page'] = integer('page', 1)
    filters['limit'] = integer('limit', 50)
    filters['user_id'] = actor.user_id if type(actor.user_id) is int else None
    return filters


def task_csv(rows):
    headers = ('№', 'Задача', 'Объект', 'Раздел', 'Исполнитель', 'Срок', 'Приоритет',
               'Состояние', 'Просрочено', 'Создал', 'Связанные записи')
    return csv_text(headers, [(
        item['id'], item['title'], item['object_name'], item['project_label'], item['assignee_name'],
        item['due_date'], item['priority'], item['status'], 'Да' if item['overdue'] else 'Нет',
        item['creator_name'], item['target_label'],
    ) for item in rows])


def query_web(ctx, actor, route, query, *, revision=None):
    policy = web_policy(route, read=True)
    with operation(ctx, actor, route, policy):
        if route == '/api/knowledge':
            from ..knowledge import default_root
            from .knowledge import execute
            first = lambda key: query.get(key, [None])[0]
            args = SimpleNamespace(root=default_root(), id=first('id'), query=first('query'),
                                   corpus=first('corpus'), kind=first('kind'), limit=20,
                                   clause=None, work=None, form=None)
            command = 'knowledge-show' if 'id' in query else (
                'knowledge-search' if 'query' in query else 'knowledge-status')
            return execute(ctx, command, args)
        with connect(ctx.database) as c:
            c.execute('PRAGMA query_only = ON')
            if route == '/api/status':
                c.execute('SELECT id FROM objects LIMIT 1').fetchone()
                return {'database': 'ready', 'agent': {'mode': 'external_chat', 'activity': 'unknown'}}
            if route == '/api/change-epoch':
                # Эпоха внешних изменений: успешные записи агентов (ассистент/MCP/CLI).
                # Открытые вкладки сравнивают её и обновляют данные раздела сами.
                row = c.execute("SELECT COALESCE(MAX(id), 0) AS epoch FROM audit_events "
                                "WHERE result='success' AND source IN ('assistant','mcp','cli-agent')").fetchone()
                return {'epoch': row['epoch']}
            if route == '/api/preview/status':
                from ..preview import capabilities
                return {'preview': capabilities()}
            if route == '/api/bootstrap':
                return bootstrap(c)
            if route == '/api/configuration':
                from ..configuration import export_configuration
                return export_configuration(c, int(query['object_id'][0]), query['scope'][0])
            if route == '/api/workspace':
                from ..workspace import snapshot
                return snapshot(c, int(query['object_id'][0])) if 'object_id' in query else snapshot(c)
            if route == '/api/project':
                pid = int(query['project_id'][0])
                if not c.execute('SELECT 1 FROM projects WHERE id=?', (pid,)).fetchone():
                    raise ValueError('Раздел не найден')
                if revision is not None and query.get('revision', [None])[0] == revision:
                    return {'unchanged': True, '_revision': revision}
                return {**project_data(c, pid), '_revision': revision}
            if route == '/api/journal-forms':
                from ..journal_export import journal_forms
                return {'forms': journal_forms(query['kind'][0])}
            if route == '/api/journal-docx':
                from ..journal_export import export
                code = query.get('template', [None])[0]
                with tempfile.TemporaryDirectory(prefix='itd-journal-') as folder:
                    output = Path(folder)/'journal.docx'
                    filename = export(c,int(query['project_id'][0]),query['kind'][0],ctx.templates,output,code=code)
                    return FileResult(output.read_bytes(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',filename)
            if route == '/api/download':
                return download(c, int(query['project_id'][0]), int(query['release_id'][0]))
            if route == '/api/context':
                from ..acts import build_context, find_template, template_claims, context_digest
                from ..workflow import same_project
                from ..document_preview import preview_fields
                from ..manual import source_issues
                from ..field_ui import table_headers
                from ..archive import digest
                aid, pid = int(query['act_id'][0]), int(query['project_id'][0])
                same_project(c, 'acts', aid, pid)
                result = build_context(c, aid, draft=True)
                result['form_name'], result['preview_fields'] = preview_fields(c, aid)
                result['source_issues'] = source_issues(c, aid)
                try:
                    template = find_template(ctx.templates, result['act_type'])
                    result['table_headers'] = table_headers(template)
                    result['static_claims'] = template_claims(template)
                    review = c.execute('SELECT * FROM final_reviews WHERE act_id=?', (aid,)).fetchone()
                    result['review_current'] = bool(review and review['template_sha256'] == digest(template)
                                                   and review['context_sha256'] == context_digest(result['context']))
                except ValueError as error:
                    result['template_error'] = str(error)
                return result
            if route == '/api/preview':
                from ..preview import preview_attachment, preview_remark_file, preview_release
                raw = bool(query.get('raw'))
                if query.get('remark_attachment_id'):
                    return preview_remark_file(
                        c, ctx, required_id(query, 'remark_attachment_id', 'вложение'),
                        raw=raw)
                pid = required_id(query, 'project_id', 'раздел')
                if query.get('attachment_id'):
                    return preview_attachment(c, ctx, pid,
                                              required_id(query, 'attachment_id', 'документ'),
                                              raw=raw)
                if query.get('release_id'):
                    return preview_release(c, pid, required_id(query, 'release_id', 'выпуск'),
                                           raw=raw)
                raise ValueError('Не указан документ для просмотра')
            if route == '/api/original':
                from ..archive import archived_path, digest
                pid, aid = int(query['project_id'][0]), int(query['attachment_id'][0])
                originals = project_data(c, pid)['attachments']
                item = next((a for a in originals if a['id'] == aid), None)
                if item is None:
                    raise ValueError('Оригинал не связан с разделом')
                from ..storage import stored_file
                stored = c.execute('SELECT id,path FROM files WHERE project_id=? AND attachment_id=?',(pid,aid)).fetchone()
                path = stored_file(c, stored) if stored else archived_path(ctx.database.parent / 'archive', item['storage_path'])
                if not path.is_file() or digest(path) != item['sha256']:
                    raise ValueError('Целостность оригинала не подтверждена')
                return FileResult(path.read_bytes(), 'application/octet-stream', item['original_name'])
            if route == '/api/package':
                from ..releases import build_package, build_project_zip
                from ..read_audit import record
                pid = int(query['project_id'][0])
                with tempfile.TemporaryDirectory(prefix='itd-package-') as folder:
                    target = Path(folder) / 'ИТД.zip'
                    result = (build_project_zip(c, pid, target) if query.get('layout')==['project']
                              else build_package(c, pid, target, include_originals=True))
                    record(ctx.database, 'package-download', project_id=pid,
                           release_ids=[item['release_id'] for item in result['releases']],
                           source=actor.source, user_id=actor.user_id)
                    return FileResult(target.read_bytes(), 'application/zip', 'ИТД.zip')
            if route == '/api/quality-package':
                from ..read_audit import record
                from .quality import build_quality_zip
                pid = int(query['project_id'][0])
                ids = [int(value) for value in query.get('attachment_ids', [])]
                with tempfile.TemporaryDirectory(prefix='itd-quality-') as folder:
                    target = Path(folder) / 'Документы качества.zip'
                    result = build_quality_zip(c, pid, ids, target)
                    record(ctx.database, 'quality-package-download', project_id=pid,
                           release_ids=[], source=actor.source, user_id=actor.user_id)
                    return FileResult(target.read_bytes(), 'application/zip', 'Документы качества.zip')
            if route == '/api/remark-statuses':
                from ..remarks import statuses
                return {'statuses': statuses(c)}
            if route == '/api/remarks':
                from ..remarks import list_rows
                return list_rows(c, remark_filters(query))
            if route == '/api/remark':
                from ..remarks import detail
                return detail(c, required_id(query, 'id', 'замечание'))
            if route == '/api/remark-file':
                from ..archive import archived_path, digest
                from ..storage import stored_file
                aid = required_id(query, 'attachment_id', 'вложение замечания')
                item = c.execute(
                    'SELECT a.* FROM attachments a JOIN remark_attachments ra ON ra.attachment_id=a.id WHERE a.id=?',
                    (aid,)).fetchone()
                if item is None:
                    raise ValueError('Файл не приложен к замечанию')
                stored = c.execute('SELECT id,path FROM files WHERE attachment_id=?', (aid,)).fetchone()
                path = stored_file(c, stored) if stored else archived_path(
                    ctx.database.parent / 'archive', item['storage_path'])
                if not path.is_file() or digest(path) != item['sha256']:
                    raise ValueError('Целостность вложения не подтверждена')
                return FileResult(path.read_bytes(), 'application/octet-stream', item['original_name'])
            if route == '/api/remark-csv':
                from ..remarks import list_rows
                from ..read_audit import record
                filters = remark_filters(query)
                rows = list_rows(c, filters)['remarks']
                record(ctx.database, 'remark-csv', project_id=filters['project_id'] or 0,
                       release_ids=[], source=actor.source,
                       user_id=actor.user_id if type(actor.user_id) is int else None)
                return FileResult(remark_csv(rows).encode('utf-8-sig'), 'text/csv; charset=utf-8',
                                  'Замечания.csv')
            if route == '/api/tasks':
                from ..tasks import list_rows
                return list_rows(c, task_filters(query, actor))
            if route == '/api/task':
                from ..tasks import detail
                return detail(c, required_id(query, 'id', 'задача'))
            if route == '/api/binding-options':
                from ..bindings import KIND_LABELS, options
                kind = query.get('kind', [''])[0]
                if kind not in KIND_LABELS:
                    raise ValueError('Неизвестный вид привязки')
                raw = query.get('package_set_id', [''])[0]
                package_set_id = int(raw) if raw not in ('', None) else None
                return {'kind': kind, 'kind_label': KIND_LABELS[kind],
                        'rows': options(c, kind, required_id(query, 'project_id', 'раздел'),
                                        package_set_id)}
            if route == '/api/binding-package-sets':
                from ..bindings import package_sets
                return {'sets': package_sets(c, required_id(query, 'project_id', 'раздел'))}
            if route == '/api/task-csv':
                from ..tasks import list_rows
                from ..read_audit import record
                filters = task_filters(query, actor)
                filters.update(limit=100, page=1)
                rows = list_rows(c, filters)['tasks']
                record(ctx.database, 'task-csv', project_id=filters['project_id'] or 0,
                       release_ids=[], source=actor.source,
                       user_id=actor.user_id if type(actor.user_id) is int else None)
                return FileResult(task_csv(rows).encode('utf-8-sig'), 'text/csv; charset=utf-8',
                                  'Задачи.csv')
            if route == '/api/overview':
                from ..summary import overview
                return overview(c, required_id(query, 'object_id', 'объект'),
                                actor.user_id if type(actor.user_id) is int else None)
            if route == '/api/statistics':
                from ..summary import statistics
                return statistics(c)
            if route == '/api/package-sets':
                from ..package_sets import list_sets
                return list_sets(c, required_id(query, 'project_id', 'раздел'))
            if route == '/api/package-set':
                from ..package_sets import detail
                return detail(c, required_id(query, 'id', 'комплект'))
            if route == '/api/package-set-targets':
                from ..package_sets import targets
                set_id = required_id(query, 'set_id', 'комплект') if query.get('set_id', [''])[0] else None
                return targets(c, required_id(query, 'project_id', 'раздел'), set_id)
            if route == '/api/package-set/csv':
                from ..package_sets import missing_rows
                from ..read_audit import record
                pid = required_id(query, 'project_id', 'раздел')
                set_id = required_id(query, 'set_id', 'комплект') if query.get('set_id', [''])[0] else None
                data = missing_rows(c, pid, set_id)
                record(ctx.database, 'package-set-csv', project_id=pid, release_ids=[],
                       source=actor.source, user_id=actor.user_id if type(actor.user_id) is int else None)
                headers = ('№', 'Требование', 'Вид', 'Обязательность', 'Состояние', 'Причина')
                return FileResult(csv_text(headers, data['rows']).encode('utf-8-sig'),
                                  'text/csv; charset=utf-8', 'Недостающие документы.csv')
            if route == '/api/notifications':
                from ..notifications import list_for_user
                user_id = actor.user_id if type(actor.user_id) is int else None
                return list_for_user(c, user_id, limit=int(query.get('limit', ['50'])[0]))
            raise ValueError('Страница не найдена')
