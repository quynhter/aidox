"""FastAPI transport over the shared workspace and role-checked services."""
import asyncio
from contextlib import asynccontextmanager
import binascii
import json
import logging
import mimetypes
from pathlib import Path
import sqlite3
import threading
import time
from urllib.parse import parse_qs, quote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from .accounts import SessionExpired
from .http_origin import request_origin
from .logging_setup import request_scope
from .paths import default_templates, itd_root, previous_itd_roots
from .services.context import Actor, ServiceContext, WorkspaceActionInput, accounts_namespace, actor_name
from .services.operations import execute_web
from .services.permissions import WEB_POSTS, WEB_READS, require
from .services.queries import FileResult, query_web
from .services.accounts import execute as account_operation

LOG = logging.getLogger('itd.db')
ASSETS = Path(__file__).parent / 'web_assets'
MAX_BODY = 48 * 1024 * 1024
ASSET_NAMES = {'index.html', 'design.js', 'design.css', 'design-LICENSE.txt', 'logo.svg',
               'favicon.svg', 'deletion.js', 'tables.js', 'account.js', 'configuration.js',
               'document-versions.js', 'field-functions.js', 'act-fields.js', 'journals.js',
               'resources.js', 'ojr-ui.js', 'dialogs.js', 'app.js', 'knowledge.js',
               'knowledge-markdown.js', 'templates.js', 'manual.js', 'preview.js', 'preview.css', 'jszip.min.js', 'docx-preview.min.js', 'xlsx-viewer.js', 'xlsx-viewer-glue.js', 'xlsx-viewer.css', 'papaparse.min.js', 'ui.js', 'style.css',
               'open-sans-regular.ttf', 'open-sans-semibold.ttf', 'open-sans-bold.ttf',
               'open-sans-LICENSE.txt', 'write-previews.js', 'bindings.js', 'remarks.js', 'notifications.js', 'tasks.js',
               'package-sets.js'}
SECURITY_HEADERS = {
    'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer',
    'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data: blob:; connect-src 'self'; frame-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
}


# Повторяющийся отказ (поллинг /api/status с истёкшей сессией, опрос форм) не должен
# заполнять журнал: один отказ в окне — одна запись. Ключи ограничены маршрутами
# и кодами ошибок, словарь нерастёт.
REJECTION_WINDOW = 60.0
_rejections = {}
_rejection_lock = threading.Lock()


def rejection_logged(method, path, code, now=None):
    """True, если такой отказ уже журналелся в текущем окне и повтор скрывать."""
    key = (method, path, code)
    moment = time.monotonic() if now is None else now
    with _rejection_lock:
        last = _rejections.get(key)
        if last is not None and moment - last < REJECTION_WINDOW:
            return True
        _rejections[key] = moment
        return False


def check_site(request):
    address = request.scope.get('server')
    if not address:
        raise PermissionError('Недопустимый адрес сервера')
    host = f'{address[0]}:{address[1]}'
    expected = request_origin(request.headers.getlist('host'), host, request.url.scheme,
                              getattr(request.app.state.workspace, 'public_origin', None))
    origin = request.headers.get('origin')
    if origin and origin != expected:
        raise PermissionError('Запрос с другого сайта отклонён')


def error_response(request, message, status, code, **details):
    error = {'code': code, 'message': message} if request.url.path.startswith('/api/v1/') else message
    return JSONResponse({'error': error, **details}, status_code=status, headers=SECURITY_HEADERS)


def failure(request, error):
    from .errors import ConflictError, NotFoundError
    from .services.previews import PreviewConflict
    if isinstance(error, PreviewConflict):
        status, code = 400, 'preview_conflict'
        details = {}
    elif isinstance(error, PermissionError):
        expired = isinstance(error, SessionExpired)
        status, code = 403, 'session_expired' if expired else 'forbidden'
        details = {'session_expired': expired}
    elif isinstance(error, ConflictError):
        status, code, details = 409, 'conflict', {}
    elif isinstance(error, NotFoundError):
        status, code, details = 404, 'not_found', {}
    elif isinstance(error, (ValueError, KeyError, TypeError, sqlite3.Error, OSError, binascii.Error)):
        status, code = 400, 'invalid_input'
        details = {key: getattr(error, key) for key in ('fields', 'journal_dates') if hasattr(error, key)}
    else:
        # Текст исключения может содержать данные документов; в журнал идёт только его тип.
        # Трассировка — только в консоль (корневой журнал itd имеет консольный обработчик),
        # файловые записи itd.db/itd.ai остаются однострочными по контрактному формату.
        logging.getLogger('itd').error('Необработанная ошибка HTTP API: %s',
                                       type(error).__name__, exc_info=error)
        LOG.error('Необработанная ошибка HTTP API: %s', type(error).__name__)
        return error_response(request, 'Операция не завершена. Проверьте данные и доступность файлов.',
                              500, 'internal_error')
    if not rejection_logged(request.method, request.url.path, code):
        LOG.warning('Запрос %s %s отклонён: %s (%s, %d)', request.method, request.url.path,
                    type(error).__name__, code, status)
    return error_response(request, str(error), status, code, **details)


def request_credentials(request):
    authorization = request.headers.getlist('authorization')
    if authorization:
        parts = authorization[0].split()
        if len(authorization) != 1 or len(parts) != 2 or parts[0].lower() != 'bearer':
            raise SessionExpired('Токен недействителен или отозван')
        return parts[1], True
    return request.headers.get('x-itd-token', ''), False


def authenticate(state, token, *, touch=True, bearer=False):
    method = state.accounts.authenticate_token if bearer else state.accounts.authenticate
    user = method(token, touch=touch)
    return {**user, 'workspace_id': state.workspace_id}


def context(state, database):
    return ServiceContext(database=database, root=itd_root.get(),
                          previous_roots=tuple(previous_itd_roots.get()),
                          templates=getattr(state, 'templates', None) or default_templates(),
                          accounts_namespace=accounts_namespace(state.accounts.path),
                          settings={'plan_secret': state.plan_secret})


def dispatch(state, route, query, data, token, bearer=False):
    write = data is not None
    with state.workspace_scope(write=write) as database:
        if route == '/api/login' and write:
            result = state.accounts.login(data.get('code'))
            result['user']['workspace_id'] = state.workspace_id
            state.accounts.discard_session(token)
            return result
        user = authenticate(state, token, touch=route != '/api/status' and 'poll' not in query, bearer=bearer)
        actor = Actor(user_id=user['id'], role=user['role'], source='web', name=actor_name(user),
                      position=user.get('position'), first_name=user.get('first_name'),
                      last_name=user.get('last_name'))
        ctx = context(state, database)
        if route in ('/api/write-previews', '/api/write-previews/apply'):
            from .services import previews
            if bearer:
                raise PermissionError('Войдите в веб-интерфейс для работы с предпросмотром.')
            try:
                if write:
                    return previews.apply(ctx, actor, data)
                project, = query.get('project_id', ['0'])
                identity, = query.get('preview_id', [None])
                if int(project) < 1:
                    raise ValueError('Выберите раздел РД.')
                return previews.get(ctx, actor, int(project), identity)
            except PermissionError as error:
                raise PermissionError('Предпросмотр недоступен для текущего пользователя.') from error
            except (OSError, sqlite3.Error) as error:
                raise ValueError('Операция с предпросмотром не завершена. Проверьте БД и аудит.') from error
        if not write:
            if route == '/api/account':
                return user
            if route == '/api/assignees':
                return account_operation(state.accounts, actor, 'assignees', {})
            if route in ('/api/account/tokens', '/api/admin/tokens'):
                return account_operation(state.accounts, actor,
                                         'token-list-all' if route == '/api/admin/tokens' else 'token-list', {})
            if route == '/api/admin':
                return {'settings': state.settings(), 'users': account_operation(state.accounts, actor, 'list', {})}
            return query_web(ctx, actor, route, query,
                             revision=state.revision(database) if route == '/api/project' else None)
        if route == '/api/logout':
            state.accounts.discard_session(token)
            return {'ok': True}
        if route == '/api/account/profile':
            return account_operation(state.accounts, actor, 'profile', data)
        if route in ('/api/account/tokens/create', '/api/account/tokens/revoke', '/api/admin/tokens/revoke'):
            operation = ('token-create' if route.endswith('/create') else
                         'token-revoke-any' if route.startswith('/api/admin/') else 'token-revoke')
            return account_operation(state.accounts, actor, operation, data)
        if route == '/api/account/rotate':
            return account_operation(state.accounts, actor, 'rotate-self', data)
        if route.startswith('/api/admin/'):
            require(actor, 'admin')
            operation = route.rsplit('/', 1)[-1]
            if operation in ('create', 'role', 'delete', 'rotate'):
                return account_operation(state.accounts, actor, 'rotate-user' if operation == 'rotate' else operation, data)
            raise ValueError('Неизвестная операция с пользователями')
        return execute_web(ctx, actor, route, data)


async def workspace_events(state, token, *, interval=1, bearer=False):
    """No transaction or workspace lock is held while waiting for a client."""
    previous = None
    while True:
        try:
            await run_in_threadpool(authenticate, state, token, touch=False, bearer=bearer)
        except PermissionError:
            yield 'event: session-expired\ndata: {"code":"session_expired"}\n\n'
            return
        with state.state_lock:
            value = {'revision': state.revision(state.database), 'workspace_id': state.workspace_id}
        if value != previous:
            yield 'event: workspace\ndata: ' + json.dumps(value) + '\n\n'
            previous = value
        else:
            yield ': heartbeat\n\n'
        await asyncio.sleep(interval)


def create_app(state):
    """Accept a prepared shared workspace; importing/factory calls do not migrate DBs."""
    @asynccontextmanager
    async def lifespan(app):
        yield
        await app.state.assistant_runtime.close()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.workspace = state
    from .assistant_http import install
    install(app,state)

    @app.exception_handler(HTTPException)
    async def http_error(request, error):
        return error_response(request, 'Страница не найдена' if error.status_code == 404 else str(error.detail),
                              error.status_code, 'not_found' if error.status_code == 404 else 'http_error')

    def endpoint(route, post=False):
        async def process(request: Request):
            try:
                check_site(request)
                data = None
                if post:
                    if request.headers.get('content-type', '').split(';')[0] != 'application/json':
                        raise ValueError('Требуется application/json')
                    size = 0
                    chunks = []
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > MAX_BODY:
                            return error_response(request, 'Допустимый размер запроса — до 48 МБ', 413, 'body_too_large')
                        chunks.append(chunk)
                    data = json.loads(b''.join(chunks))
                    if not isinstance(data, dict):
                        raise ValueError('Требуется объект JSON')
                token, bearer = request_credentials(request)
                result = await run_in_threadpool(dispatch, state, route,
                                                parse_qs(request.url.query, keep_blank_values=True),
                                                data, token, bearer)
                if isinstance(result, FileResult):
                    headers = {**SECURITY_HEADERS,
                               'Content-Disposition': ("inline" if result.inline else "attachment")
                               + "; filename*=UTF-8''" + quote(result.filename)}
                    if result.inline:
                        headers['Content-Security-Policy'] = SECURITY_HEADERS[
                            'Content-Security-Policy'].replace(
                                "frame-ancestors 'none'", "frame-ancestors 'self'")
                    return Response(result.content, media_type=result.mime, headers=headers)
                return JSONResponse(result, headers=SECURITY_HEADERS)
            except Exception as error:
                return failure(request, error)

        async def handle(request: Request):
            # ID запроса связывает все записи журнала, включая выполненные в пуле потоков.
            with request_scope() as request_id:
                started = time.perf_counter()
                response = await process(request)
                LOG.debug('Запрос %s %s — %d за %.0f мс', request.method, request.url.path,
                          response.status_code, (time.perf_counter() - started) * 1000)
                response.headers['X-Request-Id'] = request_id
                return response
        return handle

    reads = set(WEB_READS) | {'/api/account', '/api/admin', '/api/account/tokens', '/api/admin/tokens',
                             '/api/write-previews'}
    posts = set(WEB_POSTS) | {'/api/login', '/api/logout', '/api/account/profile', '/api/account/rotate',
                            '/api/account/tokens/create', '/api/account/tokens/revoke', '/api/admin/tokens/revoke',
                            '/api/admin/settings', '/api/admin/create', '/api/admin/role', '/api/admin/delete', '/api/admin/rotate',
                            '/api/write-previews/apply'}
    for post, routes in ((False, reads), (True, posts)):
        for route in sorted(routes):
            for prefix in ('/api/', '/api/v1/'):
                if route.startswith('/api/write-previews') and prefix == '/api/':
                    continue
                path = route.replace('/api/', prefix, 1)
                schema = WorkspaceActionInput.model_json_schema() if route == '/api/action' else {'type': 'object', 'additionalProperties': True}
                extra = {'requestBody': {'required': True, 'content': {'application/json': {'schema': schema}}}} if post else None
                app.add_api_route(path, endpoint(route, post), methods=['POST' if post else 'GET'],
                                  name=('post_' if post else 'get_') + path.replace('/', '_'),
                                  include_in_schema=prefix == '/api/v1/', openapi_extra=extra)

    @app.get('/api/v1/events')
    async def events(request: Request):
        try:
            check_site(request)
            token, bearer = request_credentials(request)
            await run_in_threadpool(authenticate, state, token, touch=False, bearer=bearer)
            return StreamingResponse(workspace_events(state, token, bearer=bearer), media_type='text/event-stream',
                                     headers={**SECURITY_HEADERS, 'X-Accel-Buffering': 'no'})
        except Exception as error:
            return failure(request, error)

    @app.get('/api/v1/openapi.json', include_in_schema=False)
    async def api_schema(request: Request):
        try:
            check_site(request)
            token, bearer = request_credentials(request)
            await run_in_threadpool(authenticate, state, token, touch=False, bearer=bearer)
            return JSONResponse(app.openapi(), headers=SECURITY_HEADERS)
        except Exception as error:
            return failure(request, error)

    @app.get('/{asset:path}', include_in_schema=False)
    def static(request: Request, asset: str):
        try:
            check_site(request)
            name = asset or 'index.html'
            if name not in ASSET_NAMES:
                return error_response(request, 'Страница не найдена', 404, 'not_found')
            return Response((ASSETS / name).read_bytes(), media_type=mimetypes.guess_type(name)[0] or 'application/octet-stream',
                            headers=SECURITY_HEADERS)
        except Exception as error:
            return failure(request, error)

    return app
