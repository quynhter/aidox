"""Transport-independent, role-checked catalogue of reads, proposals and verified writes."""
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .. import knowledge
from ..assistant_files import AttachmentError
from ..read_audit import audit_transaction, record
from ..services.context import scope
from ..services.previews import PreviewConflict
from ..services.knowledge import execute as knowledge_execute
from ..services.operations import execute_cli
from ..services.permissions import RANK, require
from ..services.queries import query_web
from ..services.versions import skills_version
from .preview_schemas import DEFINITIONS


class EmptyInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class ProjectInput(EmptyInput):
    project_id: int = Field(gt=0)


RECORD_TABLES = ('act_facts', 'act_originals', 'act_resources', 'act_schemes', 'act_signatories',
                 'act_statuses', 'acts', 'attachments', 'available_forms', 'binding_sources',
                 'catalog', 'check', 'date_groups', 'delivery_events', 'form_bindings', 'form_roots',
                 'forms', 'inventory', 'journals', 'manual', 'package_set', 'participant_choices',
                 'participants', 'pending', 'project', 'project_attachment_ids', 'quality_documents',
                 'quality_reviews', 'registry', 'releases', 'resource_attachments', 'resources',
                 'scheme_files', 'schemes', 'source_files', 'template_schema', 'templates',
                 'work_materials', 'workflow', 'workspace_entries')


class ProjectRecordsInput(ProjectInput):
    tables: list[str] | None = Field(default=None, description=(
        'Необязательный список блоков представления раздела: передаются только они, '
        'без параметра возвращается полное представление. Доступные блоки: ' + ', '.join(RECORD_TABLES)))


class SearchInput(EmptyInput):
    query: str = Field(default='', max_length=500)
    corpus: str | None = None
    kind: Literal['chunk', 'rule'] | None = None
    clause: str | None = None
    work: str | None = None
    form: str | None = None
    node: str | None = None
    limit: int = Field(default=10, ge=1, le=100)


class ShowInput(EmptyInput):
    id: str = Field(min_length=1, max_length=2048)


class ApplyInput(EmptyInput):
    project_id: int = Field(ge=0, le=2**63-1)
    preview_id: str = Field(pattern=r'^[0-9a-f]{32}$')


class DocumentGenerate(EmptyInput):
    project_id: int = Field(gt=0, le=2**63-1)
    act_id: int = Field(gt=0, le=2**63-1)
    id: int = Field(gt=0, le=2**63-1)
    revision: int = Field(ge=0, le=2**63-1)


class PackageExport(EmptyInput):
    project_id: int = Field(gt=0, le=2**63-1)
    include_originals: bool = False


def versions(ctx):
    state = knowledge_execute(ctx, 'knowledge-status', SimpleNamespace(root=knowledge.default_root()))
    return {'knowledge_version': state['fingerprint'], 'skills_version': skills_version(),
            'index_status': state['index_status']}


def cli(command, **fixed):
    def run(ctx, actor, data):
        return execute_cli(ctx, actor, SimpleNamespace(command=command, output=None,
                                                       **fixed, **data.model_dump()))
    return run


def knowledge_tool(command):
    def run(ctx, actor, data):
        return execute_cli(ctx, actor, SimpleNamespace(command=command, root=knowledge.default_root(),
                                                       **data.model_dump()))
    return run


def project_records(ctx, actor, data):
    view = query_web(ctx, actor, '/api/project', {'project_id': [str(data.project_id)]})
    if data.tables is None:
        return view
    if not data.tables:
        raise ValueError('Укажите хотя бы один блок или не передавайте tables')
    missing = [name for name in data.tables if name not in view]
    if missing:
        raise ValueError('В представлении раздела нет блоков: ' + ', '.join(missing))
    return {name: view[name] for name in dict.fromkeys(data.tables)}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input: type[BaseModel]
    role: Literal['viewer', 'editor', 'admin']
    access: Literal['read', 'write']
    service: Callable
    mode: Literal['read', 'preview', 'direct'] = 'read'

    def schema(self):
        return self.input.model_json_schema()


def preview_tool(definition):
    def run(ctx, actor, data, **trusted):
        from ..services.previews import prepare
        return prepare(ctx, actor, definition.name, definition.label, data, **trusted)
    return Tool(definition.name, f'{definition.label}. Подготовить предпросмотр изменений.',
                definition.model, 'editor', 'write', run, mode='preview')


def apply_preview(ctx, actor, data):
    from ..services import previews
    return previews.apply_owned(ctx, actor, data.model_dump())


def generate_document(ctx, actor, data):
    from ..changes import log_event
    from ..db import connect
    from ..document_versions import regenerate, versions as list_versions
    with connect(ctx.database) as c, scope(ctx, actor):
        selected = next((item for item in list_versions(c, data.project_id, data.act_id)
                         if item['id'] == data.id and item['revision'] == data.revision), None)
        if selected is None:
            raise ValueError('Версия изменена. Обновите карточку')
        status = c.execute('SELECT state FROM act_execution_status WHERE act_id=?',
                           (data.act_id,)).fetchone()
        if status and status['state'] == 'signed':
            raise ValueError('Не выпускайте черновик по подписанному документу')
        if selected['release_id']:
            mode = c.execute('SELECT mode FROM releases WHERE id=?',
                             (selected['release_id'],)).fetchone()
            if mode and mode[0] == 'final':
                raise ValueError('Выпуск уже окончательный. Создайте новую версию карточки')
        result = regenerate(c, data.project_id, {'act_id': data.act_id, 'id': data.id,
                                                 'revision': data.revision}, ctx.templates)
        log_event(c, 'document-generate', entity='acts', entity_id=data.act_id)
    return result


def export_project_package(ctx, actor, data):
    from uuid import uuid4
    from ..db import connect
    from ..releases import export_package
    folder = ctx.database.parent / 'work' / 'exports'
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / f'itd-{data.project_id}-{uuid4().hex[:12]}.zip'
    with connect(ctx.database) as c, scope(ctx, actor):
        return export_package(c, data.project_id, output, include_originals=data.include_originals,
                              source=actor.source, user_id=actor.user_id)


TOOLS = (
    Tool('objects-list', 'Список объектов.', EmptyInput, 'viewer', 'read',
         cli('list', entity='objects', project_id=None)),
    Tool('projects-list', 'Список разделов РД.', EmptyInput, 'viewer', 'read',
         cli('list', entity='projects', project_id=None)),
    Tool('project-context', 'Сведения о разделе и текущем состоянии.', ProjectInput, 'viewer', 'read',
         cli('project-context')),
    Tool('project-records', 'Ведомости, журналы, ресурсы и документы раздела. '
         'По умолчанию — полное представление; tables — только нужные блоки.',
         ProjectRecordsInput, 'viewer', 'read', project_records),
    Tool('knowledge-search', 'Поиск FTS5; вывод совпадает с CLI.', SearchInput, 'viewer', 'read',
         knowledge_tool('knowledge-search')),
    Tool('knowledge-show', 'Полный фрагмент знаний по ID из поиска; вывод CLI.', ShowInput, 'viewer', 'read',
         knowledge_tool('knowledge-show')),
    Tool('knowledge-status', 'Состояние общего индекса и исходных знаний.', EmptyInput, 'viewer', 'read',
         knowledge_tool('knowledge-status')),
    Tool('release-list', 'Статус зарегистрированных выпусков раздела.', ProjectInput, 'viewer', 'read',
         cli('release-list')),
    Tool('project-check', 'Отчёт связей и готовности раздела без исправлений.', ProjectInput, 'viewer', 'read',
         cli('project-check')),
    Tool('preview-apply', 'Применить подготовленный предпросмотр. Требует editor; '
         'владелец, раздел, срок и состояние БД проверяются повторно. Повторное применение отклоняется.',
         ApplyInput, 'editor', 'write', apply_preview, mode='direct'),
    Tool('document-generate', 'Выпустить черновой документ по выбранной версии карточки.',
         DocumentGenerate, 'editor', 'write', generate_document, mode='direct'),
    Tool('package-export', 'Собрать ZIP выбранных выпусков раздела; аудит выдачи обязателен.',
         PackageExport, 'editor', 'write', export_project_package, mode='direct'),
    *(preview_tool(definition) for definition in DEFINITIONS),
)


def available(actor, *, allowed=None):
    require(actor, 'viewer')
    return tuple(tool for tool in TOOLS if RANK[actor.role] >= RANK[tool.role]
                 and (tool.access != 'write' or RANK[actor.role] >= RANK['editor'])
                 and (allowed is None or tool.name in allowed))


def documentation():
    """The Markdown table is generated from the same definitions as MCP schemas."""
    lines = ['| Инструмент | Описание | Вход | Роль | Класс |',
             '|---|---|---|---|---|']
    for tool in TOOLS:
        fields = ', '.join(tool.schema()['properties']) or '—'
        lines.append(f'| `{tool.name}` | {tool.description} | {fields} | {tool.role} | {tool.access} |')
    return '\n'.join(lines)


def invoke(ctx, actor, name, arguments, *, allowed=None, knowledge_bases=None, attachments=None):
    """Validate before dispatch. No output is returned without a successful sidecar audit."""
    meta = {'knowledge_version': 'unavailable', 'skills_version': skills_version(), 'index_status': 'unavailable'}
    tool = next((item for item in TOOLS if item.name == name), None)
    project_id = 0
    outcome = 'error'
    prepared = None
    value = None
    preview_id = None
    try:
        require(actor, 'viewer')
        meta = versions(ctx)
        if tool is None:
            raise ValueError('Unknown tool')
        if tool not in available(actor, allowed=allowed):
            raise PermissionError('Unavailable tool')
        data = tool.input.model_validate(arguments)
        if knowledge_bases is not None and name.startswith('knowledge-'):
            if not knowledge_bases:
                raise PermissionError('Knowledge disabled')
            wildcard = '*' in knowledge_bases
            if name == 'knowledge-search' and not wildcard and data.corpus not in knowledge_bases:
                raise PermissionError('Choose an allowed corpus')
            if name == 'knowledge-show' and not wildcard and data.id.split('/')[0] not in knowledge_bases:
                raise PermissionError('Corpus unavailable')
        project_id = getattr(data, 'project_id', 0)
        if name == 'preview-apply':
            preview_id = data.preview_id
        if not ctx.database.is_file():
            raise ValueError('Business database missing')
        if tool.mode == 'preview':
            prepared = tool.service(ctx, actor, data, versions=meta, attachments=attachments)
            value = prepared.view
            preview_id = prepared.view['preview_id']
        elif tool.mode == 'direct':
            value = tool.service(ctx, actor, data)
            if name == 'preview-apply' and isinstance(value, dict):
                preview_id = value.get('preview_id')
        else:
            value = tool.service(ctx, actor, data)
        if name == 'knowledge-status' and knowledge_bases is not None and '*' not in knowledge_bases:
            value['corpora'] = {k:v for k,v in value['corpora'].items() if k in knowledge_bases}
            value['entries'] = sum(v.get('chunks',0)+v.get('rules',0) for v in value['corpora'].values())
        # Search/show may have built the shared derived index.
        if tool.name in ('knowledge-search', 'knowledge-show'):
            meta['index_status'] = 'ready'
        response = {'data': value, **meta}
        outcome = ('rejected' if prepared and any(check['status'] == 'error' for check in value['checks'])
                   else 'success')
    except PermissionError:
        outcome = 'denied'
        response = {'error': {'code': 'forbidden', 'message': 'Инструмент недоступен.'}, **meta}
    except AttachmentError as error:
        response = {'error': {'code': 'invalid_attachment', 'message': str(error)}, **meta}
    except PreviewConflict as error:
        response = {'error': {'code': 'preview_conflict', 'message': str(error)}, **meta}
    except (ValidationError, ValueError, KeyError, TypeError):
        response = {'error': {'code': 'invalid_input', 'message': 'Проверьте параметры и целостность знаний.'}, **meta}
    except Exception:
        response = {'error': {'code': 'operation_failed', 'message': 'Операция не завершена.'}, **meta}
    with scope(ctx, actor):
        operation = tool.name if tool else 'unknown-tool'
        audit = dict(project_id=project_id, release_ids=[], source=actor.source, user_id=actor.user_id,
                     result=outcome, versions=meta)
        if prepared:
            from ..services.previews import persist
            with audit_transaction(ctx.database) as connection:
                persist(ctx.database, prepared, connection)
                record(ctx.database, operation, connection=connection,
                       preview_id=preview_id, **audit)
        else:
            record(ctx.database, operation, preview_id=preview_id, **audit)
    return response
