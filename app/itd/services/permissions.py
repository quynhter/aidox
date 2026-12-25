"""A closed operation catalogue and a single role check for all entry points."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    role: str
    write: bool


RANK = {'viewer': 0, 'editor': 1, 'admin': 2}

LIST_ENTITIES = ('objects', 'projects', 'resources', 'schemes', 'document_types', 'acts',
                 'organizations', 'signatories', 'attachments', 'audit_events',
                 'generated_documents', 'resource_sources', 'organization_assignments',
                 'signatory_assignments', 'work_facts', 'package_requirements', 'quality_reviews',
                 'deliveries', 'delivery_events', 'remarks', 'remark_statuses',
                 'remark_comments', 'remark_history', 'remark_attachments',
                 'tasks', 'task_comments', 'task_history', 'package_sets',
                 'package_requirement_links')


def require(actor, role):
    if actor is None or actor.role not in RANK or RANK[actor.role] < RANK[role]:
        raise PermissionError('Требуется роль администратора' if role == 'admin'
                              else 'Наблюдателю доступен просмотр сведений')


ACTION_READS = {'context', 'delete-preview', 'delete-preview-many', 'resource-import-preview'}


WORKSPACE_ACTIONS = [
    'act-composition',
    'act-entries',
    'act-signatories',
    'act-status',
    'allocate',
    'assign',
    'context',
    'delete-apply',
    'delete-apply-many',
    'delete-preview',
    'delete-preview-many',
    'delivery-add',
    'delivery-set',
    'designer-add',
    'document-version-ensure',
    'document-version-save',
    'entry-save',
    'fact-add',
    'fact-set',
    'form-connect',
    'journal-add',
    'package-delivery-add',
    'package-delivery-delete',
    'package-delivery-set',
    'package-set-activate',
    'package-set-add',
    'package-set-delete',
    'package-set-update',
    'period-set',
    'quality-review-add',
    'remark-add',
    'remark-comment',
    'remark-create',
    'remark-delete',
    'remark-file',
    'remark-resolve',
    'remark-status',
    'remark-status-add',
    'remark-update',
    'requirement-add',
    'requirement-delete',
    'requirement-link-add',
    'requirement-link-remove',
    'requirement-set',
    'resource-add',
    'resource-card-save',
    'resource-import-commit',
    'resource-import-preview',
    'resource-import-stage',
    'scheme-add',
    'sources-review',
    'special-journal-save',
    'supply-add',
    'supply-set',
    'task-comment',
    'task-create',
    'task-transition',
    'task-update',
    'unit-add',
    'update',
]


ADMIN_ACTIONS = {'remark-delete', 'remark-status-add', 'package-set-delete'}


def action_policy(action):
    if action not in WORKSPACE_ACTIONS:
        raise ValueError('Неизвестная ручная операция')
    if action in ADMIN_ACTIONS:
        return Policy('admin', True)
    return Policy('viewer', False) if action in ACTION_READS else Policy('editor', True)

CLI_COMMANDS = {
    'act-add',
    'act-context',
    'act-facts',
    'act-resources',
    'act-review',
    'act-schemes',
    'assign',
    'backup',
    'delivery-add',
    'delivery-set',
    'doctor',
    'fact-add',
    'fact-set',
    'fact-summary',
    'file-add',
    'file-link',
    'folders',
    'form-register',
    'generate',
    'init',
    'knowledge-export',
    'knowledge-index',
    'knowledge-search',
    'knowledge-show',
    'knowledge-status',
    'knowledge-validate',
    'list',
    'object-add',
    'organization-add',
    'package-export',
    'package-matrix',
    'package-set-list',
    'project-activate',
    'project-add',
    'project-check',
    'project-context',
    'quality-review-add',
    'read-document',
    'record-update',
    'registry-data',
    'release-list',
    'release-move',
    'release-publish',
    'release-reconcile',
    'release-recover',
    'release-rename',
    'release-select',
    'release-unselect',
    'release-verify',
    'remark-add',
    'remark-list',
    'remark-resolve',
    'remark-show',
    'requirement-add',
    'requirement-set',
    'resource-add',
    'scheme-add',
    'signatory-add',
    'spec-compare',
    'spec-import',
    'statement-xlsx',
    'task-list',
    'task-show',
    'template-schema',
    'title-add',
    'title-config',
    'web',
    'workflow-context',
    'workspace-action',
    'workspace-save',
}

CLI_READS = {
    'list', 'act-context', 'registry-data', 'backup', 'fact-summary',
    'package-matrix', 'project-check', 'workflow-context', 'spec-compare',
    'release-list', 'release-verify', 'project-context', 'title-config', 'package-export',
    'doctor', 'read-document', 'template-schema', 'knowledge-status', 'knowledge-search',
    'knowledge-show', 'knowledge-validate', 'knowledge-index', 'knowledge-export',
    'remark-list', 'remark-show', 'task-list', 'task-show', 'package-set-list',
}


def cli_policy(args):
    if args.command not in CLI_COMMANDS:
        raise ValueError('Неизвестная команда')
    if args.command == 'workspace-action':
        return action_policy(args.action)
    read = args.command in CLI_READS or (args.command == 'release-reconcile' and not args.apply)
    role = 'viewer' if read else 'editor'
    if args.command in ('backup', 'package-export'):
        role = 'editor'
    if args.command in ('init', 'web'):
        role = 'admin'
    if args.command == 'list' and getattr(args, 'entity', None) == 'audit_events':
        role = 'admin'
    return Policy(role, not read)


WEB_READS = {
    '/api/status': 'viewer', '/api/bootstrap': 'viewer', '/api/workspace': 'viewer',
    '/api/change-epoch': 'viewer',
    '/api/project': 'viewer', '/api/context': 'viewer', '/api/knowledge': 'viewer',
    '/api/configuration': 'editor', '/api/download': 'editor', '/api/original': 'editor',
    '/api/preview': 'editor', '/api/preview/status': 'viewer',
    '/api/package': 'editor',
    '/api/quality-package': 'editor',
    '/api/journal-docx': 'viewer', '/api/journal-forms': 'viewer',
    '/api/remarks': 'viewer', '/api/remark': 'viewer', '/api/remark-csv': 'viewer',
    '/api/remark-statuses': 'viewer', '/api/remark-file': 'viewer', '/api/notifications': 'viewer',
    '/api/assignees': 'editor',
    '/api/tasks': 'viewer', '/api/task': 'viewer', '/api/task-csv': 'viewer',
    '/api/binding-options': 'viewer', '/api/binding-package-sets': 'viewer',
    '/api/package-sets': 'viewer', '/api/package-set': 'viewer',
    '/api/package-set-targets': 'viewer', '/api/package-set/csv': 'viewer',
    '/api/overview': 'viewer',
    '/api/statistics': 'viewer',
}

ACCOUNT_POLICIES = {
    'token-list': Policy('viewer', False), 'token-create': Policy('viewer', True),
    'token-revoke': Policy('viewer', True), 'token-list-all': Policy('admin', False),
    'token-revoke-any': Policy('admin', True),
    'list': Policy('admin', False), 'profile': Policy('viewer', True),
    'assignees': Policy('editor', False),
    'rotate-self': Policy('viewer', True), 'create': Policy('admin', True),
    'role': Policy('admin', True), 'delete': Policy('admin', True),
    'rotate-user': Policy('admin', True),
}
WEB_POSTS = {
    '/api/configuration/preview', '/api/save', '/api/activate', '/api/upload',
    '/api/incoming-day', '/api/entry', '/api/action', '/api/review', '/api/fact',
    '/api/quality-unlink', '/api/quality-ocr',
    '/api/work-fact', '/api/fact-status', '/api/quality', '/api/act', '/api/generate',
    '/api/registry/export', '/api/statement', '/api/ojr-title', '/api/files/plan',
    '/api/templates/inspect', '/api/templates/save', '/api/templates/delete', '/api/templates/download', '/api/scheme-save', '/api/files/apply', '/api/files/recover', '/api/versions/list', '/api/versions/ensure',
    '/api/versions/create', '/api/versions/save', '/api/versions/delete',
    '/api/versions/regenerate', '/api/resource-import/stage',
    '/api/resource-import/preview', '/api/resource-import/commit',
    '/api/notification-read',
}


def web_policy(route, data=None, *, read=False):
    if read:
        if route not in WEB_READS:
            raise ValueError('Страница не найдена')
        return Policy(WEB_READS[route], False)
    if route not in WEB_POSTS:
        raise ValueError('Неизвестная операция')
    data = data or {}
    if route == '/api/templates/download':
        return Policy('viewer',False)
    if route == '/api/action':
        policy = action_policy(data.get('action'))
        # Preserve the existing HTTP viewer contract (only context is exposed).
        return Policy('viewer' if data.get('action') == 'context' else 'editor', policy.write)
    if route == '/api/notification-read':
        return Policy('viewer', True)
    return Policy('editor', route not in {
        '/api/versions/list', '/api/templates/inspect', '/api/resource-import/preview', '/api/configuration/preview',
        '/api/files/plan',
    })
