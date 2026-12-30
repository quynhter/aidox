"""Запуск: python -m itd --db /путь/itd.db <команда>."""

import argparse
import json
import sqlite3
from pathlib import Path

from .paths import default_database, default_templates
from .db import DATE_FIELDS, add_object, add_project, connect, initialize
from .resources import CATEGORIES, add_resource, add_scheme
from .acts import add_act, build_context, generate, register_form, set_resources, set_schemes
from .layout import create_layout
from .archive import DOCUMENT_TYPES, LINKS, import_file, link_file
from .participants import add_organization, add_signatory, assign
from .changes import EDITABLE, log_event, update_record
from .registry import registry_rows
from .readers import read_document
from .specification import import_specification
from .statement import export_statement


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Локальные инструменты ИТД")
    from . import __version__
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--db", type=Path, default=default_database())
    parser.add_argument('--itd-root', type=Path, help='Явная папка ИТД выбранной БД (как в настройках веб-сервиса)')
    parser.add_argument("--agent", action="store_true", help="Отметить вызов из ИИ-агента в журнале")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Применить миграции")
    schema = commands.add_parser('template-schema', help='Объекты и свойства DOCX без открытия рабочей БД')
    schema.add_argument('--type', dest='form_code', help='Код формы для её индивидуальных свойств')
    for name in ('knowledge-status', 'knowledge-validate', 'knowledge-index', 'knowledge-search', 'knowledge-show', 'knowledge-export'):
        from .knowledge import default_root
        knowledge = commands.add_parser(name, help="Локальная база нормативных знаний")
        knowledge.add_argument('--root', type=Path, default=default_root())
        if name == 'knowledge-search':
            knowledge.add_argument('--query', default='')
            for option in ('corpus', 'clause', 'work', 'form', 'node'):
                knowledge.add_argument('--' + option)
            knowledge.add_argument('--kind', choices=('chunk', 'rule'))
            knowledge.add_argument('--limit', type=int, default=10)
        elif name == 'knowledge-show':
            knowledge.add_argument('--id', required=True)
        elif name == 'knowledge-export':
            knowledge.add_argument('--output', type=Path, required=True)
    web = commands.add_parser("web", help="Открыть локальную форму ИТД")
    web.add_argument("--port", type=int, default=None, help="Порт (по умолчанию 8765 или свободный); 0 — свободный")
    web.add_argument("--no-browser", action="store_true")
    web.add_argument('--host', default='127.0.0.1', help='IPv4-адрес сервера; 0.0.0.0 — доступ по сети')
    wizard = commands.add_parser("workspace-save", help="Сохранить JSON локальной формы атомарно")
    wizard.add_argument("--data", type=Path, required=True)
    manual = commands.add_parser('workspace-action', help='Общие ручные операции веб/CLI')
    manual.add_argument('--project-id',type=int,required=True)
    manual.add_argument('--action',required=True)
    manual.add_argument('--data',type=Path,required=True)
    doctor = commands.add_parser("doctor", help="Импорт зависимостей и smoke-проверки")
    doctor.add_argument("--renderer", help="Путь доступного LibreOffice, включая управляемую среду")
    reader = commands.add_parser("read-document", help="Извлечь текст и таблицы PDF/DOCX/XLSX")
    reader.add_argument("--file", type=Path, required=True)
    reader.add_argument("--render-pages", type=Path, help="Изображения всех страниц PDF для модели")
    reader.add_argument("--pages", help="Страницы PDF, например 1,4-7")
    reader.add_argument("--dpi", type=int, default=144)
    reader.add_argument("--overview", action="store_true", help="Обзор состава PDF без полного текста")
    reader.add_argument("--output", type=Path, help="Сохранить JSON вместо вывода содержимого в чат")
    obj = commands.add_parser("object-add", help="Создать объект")
    obj.add_argument("--name", required=True)
    project = commands.add_parser("project-add", help="Создать раздел РД объекта")
    project.add_argument("--object-id", type=int, required=True)
    project.add_argument("--section", required=True)
    project.add_argument("--code", required=True)
    project.add_argument("--name", required=True)
    project.add_argument("--city")
    for field in DATE_FIELDS:
        project.add_argument("--" + field.replace("_", "-"))
    resource = commands.add_parser("resource-add", help="Добавить позицию спецификации")
    resource.add_argument("--project-id", type=int, required=True)
    resource.add_argument("--name", required=True)
    resource.add_argument("--unit", required=True)
    resource.add_argument("--category", required=True, choices=CATEGORIES)
    for field in ("spec_num", "short_name", "type_mark", "manufacturer", "supplier", "note"):
        resource.add_argument("--" + field.replace("_", "-"))
    resource.add_argument("--serial", dest="serial_numbers", action="append")
    for field in ("qty_proj", "qty_fact", "unit_weight"):
        resource.add_argument("--" + field.replace("_", "-"), type=float)
    scheme = commands.add_parser("scheme-add", help="Зарегистрировать исполнительную схему")
    scheme.add_argument("--project-id", type=int, required=True)
    scheme.add_argument("--num", required=True)
    scheme.add_argument("--name", required=True)
    scheme.add_argument("--ref-code")
    scheme.add_argument("--sheets-count", type=int)
    scheme.add_argument("--note")
    form = commands.add_parser("form-register", help="Зарегистрировать тип документа и поля формы")
    form.add_argument("--type", required=True)
    form.add_argument("--name", required=True)
    form.add_argument("--filename-title", help="Краткое имя файла, отдельно от полного названия")
    form.add_argument("--fields", type=Path, required=True)
    form.add_argument("--group", choices=("act", "statement", "registry"), default="act")
    act = commands.add_parser("act-add", help="Создать акт с внутренним номером")
    act.add_argument("--project-id", type=int, required=True)
    act.add_argument("--type", required=True)
    act.add_argument("--date-signed")
    act.add_argument("--fields", type=Path)
    title = commands.add_parser("title-add", help="Создать титульник из БД и настроек TitleGenerator")
    title.add_argument("--project-id", type=int, required=True)
    title.add_argument("--data", type=Path, required=True)
    title_config = commands.add_parser("title-config", help="Сохранить конфигурацию титульника в JSON")
    title_config.add_argument("--act-id", type=int, required=True)
    title_config.add_argument("--output", type=Path, required=True)
    composition = commands.add_parser("act-resources", help="Задать состав ресурсов акта в нужном порядке")
    composition.add_argument("--act-id", type=int, required=True)
    composition.add_argument("--resource-id", type=int, action="append", default=[])
    scheme_composition = commands.add_parser("act-schemes", help="Задать схемы акта в нужном порядке")
    scheme_composition.add_argument("--act-id", type=int, required=True)
    scheme_composition.add_argument("--scheme-id", type=int, action="append", default=[])
    context = commands.add_parser("act-context", help="Собрать поля акта из текущих данных БД")
    context.add_argument("--act-id", type=int, required=True)
    context.add_argument("--final", action="store_true")
    context.add_argument('--objects', action='store_true', help='Показать объектную модель для автора DOCX')
    context.add_argument("--templates", type=Path, default=default_templates())
    review = commands.add_parser("act-review", help="Записать подтверждённую проверку статических утверждений")
    review.add_argument("--act-id", type=int, required=True)
    review.add_argument("--templates", type=Path, default=default_templates())
    review.add_argument("--note", required=True)
    review.add_argument("--confirmed", action="store_true", required=True)
    render = commands.add_parser("generate", help="Сформировать DOCX из БД по шаблону act_type.docx")
    render.add_argument("--act-id", type=int, required=True)
    render.add_argument("--templates", type=Path, default=default_templates())
    render.add_argument("--output", type=Path)
    render.add_argument("--root", type=Path, help="Корень ИТД для автоматического имени")
    render.add_argument("--final", action="store_true")
    layout = commands.add_parser("folders", help="Создать папки раздела внутри корня ИТД")
    layout.add_argument("--project-id", type=int, required=True)
    layout.add_argument("--root", type=Path, required=True)
    for command, help_text in (("organization-add", "Добавить организацию из JSON"),
                               ("signatory-add", "Добавить подписанта из JSON")):
        participant = commands.add_parser(command, help=help_text)
        participant.add_argument("--data", type=Path, required=True)
    assignment = commands.add_parser("assign", help="Назначить участника на объект или раздел")
    assignment.add_argument("--entity", choices=("organization", "signatory"), required=True)
    assignment.add_argument("--entity-id", type=int, required=True)
    assignment.add_argument("--role", required=True)
    scope = assignment.add_mutually_exclusive_group(required=True)
    scope.add_argument("--object-id", type=int)
    scope.add_argument("--project-id", type=int)
    archive = commands.add_parser("file-add", help="Сохранить оригинал в общий архив")
    archive.add_argument("--file", type=Path, required=True)
    archive.add_argument("--archive", type=Path)
    archive.add_argument("--type", choices=DOCUMENT_TYPES, required=True)
    archive.add_argument("--title", required=True)
    archive.add_argument("--num")
    archive.add_argument("--date")
    link = commands.add_parser("file-link", help="Связать архивный файл с записью БД")
    link.add_argument("--attachment-id", type=int, required=True)
    link.add_argument("--entity", choices=tuple(LINKS), required=True)
    link.add_argument("--entity-id", type=int, required=True)
    link.add_argument("--archive", type=Path, help="Архив оригиналов; по умолчанию рядом с БД")
    revision = commands.add_parser("record-update", help="Изменить одну запись по ID с журналом до/после")
    revision.add_argument("--entity", choices=tuple(EDITABLE), required=True)
    revision.add_argument("--id", dest="record_id", type=int, required=True)
    revision.add_argument("--data", type=Path, required=True)
    revision.add_argument("--expected", type=Path)
    specification = commands.add_parser("spec-import", help="Импортировать прочитанные позиции из JSON с источниками")
    specification.add_argument("--project-id", type=int, required=True)
    specification.add_argument("--attachment-id", type=int, required=True)
    specification.add_argument("--data", type=Path, required=True)
    registry = commands.add_parser("registry-data", help="Получить строки реестра раздела")
    registry.add_argument("--project-id", type=int, required=True)
    registry.add_argument("--registry-act-id", type=int)
    statement = commands.add_parser("statement-xlsx", help="Общая ведомость ресурсов раздела")
    statement.add_argument("--project-id", type=int, required=True)
    statement.add_argument("--output", type=Path)
    statement.add_argument("--root", type=Path)
    statement.add_argument("--node")
    statement.add_argument("--node-modules", type=Path)
    statement.add_argument("--preview-dir", type=Path)
    backup = commands.add_parser("backup", help="Согласованная резервная копия SQLite")
    backup.add_argument("--output", type=Path, required=True)
    listing = commands.add_parser("list", help="Вывести объекты или разделы в JSON")
    listing.add_argument("entity", choices=("objects", "projects", "resources", "schemes", "document_types", "acts", "organizations", "signatories", "attachments", "audit_events", "generated_documents", "resource_sources", "organization_assignments", "signatory_assignments", "work_facts", "package_requirements", "quality_reviews", "deliveries", "delivery_events", "remarks", "remark_statuses", "remark_comments", "remark_history", "remark_attachments", "tasks", "task_comments", "task_history", "package_sets", "package_requirement_links"))
    listing.add_argument("--project-id", type=int, help="Отбор записей по разделу")
    for name in ("release-list", "release-verify", "project-context"):
        command = commands.add_parser(name)
        command.add_argument("--project-id", type=int)
    moving = commands.add_parser("release-move", aliases=["release-rename"])
    moving.add_argument("--release-id", type=int, required=True)
    moving.add_argument("--output", type=Path, required=True)
    recovery = commands.add_parser("release-recover")
    recovery.add_argument("--operation-id", type=int, required=True)
    selecting = commands.add_parser("release-select")
    selecting.add_argument("--release-id", type=int, required=True)
    unselecting = commands.add_parser('release-unselect', help='Убрать выпуск из выдачи без удаления файла и истории')
    unselecting.add_argument('--release-id', type=int, required=True)
    publishing = commands.add_parser("release-publish", help="Продолжить публикацию сохранённого выпуска после сбоя")
    publishing.add_argument("--release-id", type=int, required=True)
    publishing.add_argument("--output", type=Path, required=True)
    package = commands.add_parser("package-export")
    package.add_argument('--include-originals', action='store_true', help='Добавить связанные оригиналы с проверкой SHA-256')
    package.add_argument("--project-id", type=int, required=True)
    package.add_argument("--output", type=Path, required=True)
    reconciliation = commands.add_parser("release-reconcile")
    reconciliation.add_argument("--data", type=Path, required=True)
    reconciliation.add_argument("--apply", action="store_true")
    reconciliation.add_argument("--from-relocations", action="store_true", help="Только построить план из original_path/history_path/sha256")
    activate = commands.add_parser("project-activate")
    activate.add_argument("--project-id", type=int, required=True)
    for name in ("fact-add", "requirement-add", "quality-review-add", "delivery-add"):
        command = commands.add_parser(name)
        command.add_argument("--project-id", type=int, required=True)
        command.add_argument("--data", type=Path, required=True)
    for name, key in (("fact-set", "fact-id"), ("requirement-set", "requirement-id"),
                      ("delivery-set", "delivery-id"), ("remark-resolve", "remark-id")):
        command = commands.add_parser(name)
        command.add_argument("--"+key, type=int, required=True)
        command.add_argument("--data", type=Path, required=True)
        command.add_argument("--expected", type=Path, required=True)
    remark = commands.add_parser("remark-add")
    remark.add_argument("--delivery-id", type=int, required=True)
    remark.add_argument("--data", type=Path, required=True)
    facts = commands.add_parser("act-facts")
    facts.add_argument("--act-id", type=int, required=True)
    facts.add_argument("--fact-id", type=int, action="append", default=[])
    for name in ("fact-summary", "package-matrix", "project-check", "workflow-context"):
        command = commands.add_parser(name)
        command.add_argument("--project-id", type=int, required=True)
        command.add_argument("--output", type=Path)
    remark_list = commands.add_parser('remark-list', help='Реестр замечаний с фильтрами')
    remark_list.add_argument('--object-id', type=int)
    remark_list.add_argument('--project-id', type=int)
    remark_list.add_argument('--status')
    remark_list.add_argument('--query')
    remark_list.add_argument('--overdue', action='store_true')
    remark_list.add_argument('--limit', type=int, default=200)
    remark_show = commands.add_parser('remark-show', help='Карточка замечания с историей и вложениями')
    remark_show.add_argument('--remark-id', type=int, required=True)
    task_list = commands.add_parser('task-list', help='Задачи с фильтрами и счётчиками')
    task_list.add_argument('--object-id', type=int)
    task_list.add_argument('--project-id', type=int)
    task_list.add_argument('--status')
    task_list.add_argument('--priority')
    task_list.add_argument('--scope', choices=('all', 'mine', 'created'), default='all')
    task_list.add_argument('--query')
    task_list.add_argument('--sort', choices=('due', 'updated', 'title', 'priority'), default='due')
    task_list.add_argument('--page', type=int, default=1)
    task_list.add_argument('--limit', type=int, default=50)
    task_show = commands.add_parser('task-show', help='Карточка задачи с комментариями и историей')
    task_show.add_argument('--task-id', type=int, required=True)
    package_sets = commands.add_parser('package-set-list', help='Комплекты ИД раздела со статистикой')
    package_sets.add_argument('--project-id', type=int, required=True)
    package_sets.add_argument('--set-id', type=int)
    comparison = commands.add_parser("spec-compare", help="Сравнить JSON двух редакций без импорта")
    comparison.add_argument("--project-id", type=int, required=True)
    comparison.add_argument("--old-attachment-id", type=int, required=True)
    comparison.add_argument("--new-attachment-id", type=int, required=True)
    comparison.add_argument("--old-data", type=Path, required=True)
    comparison.add_argument("--data", type=Path, required=True)
    comparison.add_argument("--complete", action="store_true", help="Новая редакция прочитана полностью")
    comparison.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    agent_run = vars(args).pop('agent')
    from .paths import itd_root
    output_root = vars(args).pop('itd_root')
    root_token = itd_root.set(output_root.resolve()) if output_root else None
    agent_log = None
    try:
        if agent_run:
            import logging
            from .logging_setup import configure
            from .paths import ROOT
            configure(ROOT / 'logs')
            agent_log = logging.getLogger('itd.ai')
            agent_log.info('Агент запустил команду %s', args.command)
        if args.command == 'web':
            from .web import serve
            serve(args.db, args.port, not args.no_browser, host=args.host)
            return
        from .services.context import ServiceContext, local_actor
        from .services.operations import execute_cli
        result = execute_cli(ServiceContext(database=args.db, root=itd_root.get()),
                             local_actor(agent_run), args)
    except (ValueError, sqlite3.Error, OSError, ImportError, RuntimeError) as error:
        if agent_log:
            agent_log.warning('Команда агента %s завершилась ошибкой %s', args.command, type(error).__name__)
        parser.exit(1, f"Ошибка: {error}\n")
    finally:
        if root_token is not None:
            itd_root.reset(root_token)
    if agent_log:
        agent_log.info('Команда агента %s завершена', args.command)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
