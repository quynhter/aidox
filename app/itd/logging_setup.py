"""Журналы событий приложения: файловые журналы и расширенный вывод в консоль.

Файловые журналы ``logs/db.log`` и ``logs/ai.log`` сохраняют исторический формат
``время Уровень сообщение``: его проверяет контрактный тест
``test_agent_contract.test_08_agent_log_format``, и разбор журналов внешними
инструментами опирается на этот же формат.

Консольный вывод шире и одинаков для всех журналов:

    2026-12-10 14:05:12.104 | INFO     | web.py:serve:312      | a1b2c3d4 | База ИТД подготовлена

Столбцы: время с миллисекундами, уровень, место вызова (файл:функция:строка),
идентификатор запроса или фоновой задачи («-», если запись не привязана к запросу)
и сообщение. Цвет уровня включается только для интерактивного терминала без NO_COLOR;
в Docker и при перенаправлении вывод остаётся обычным текстом.

Настройка: ``configure(kаталог, level=..., console=...)``. Уровень по умолчанию берётся
из переменной окружения ITD_LOG_LEVEL (DEBUG/INFO/WARNING), иначе INFO. Консоль можно
отключить переменной ITD_LOG_CONSOLE=0. Каталог файловых журналов выбирает
``log_directory(database)``: ITD_LOG_DIR переопределяет его полностью, иначе журналы
лежат рядом с выбранной БД (<каталог БД>/logs), а дефолтная БД проекта сохраняет
ROOT/logs — так тестовые копии и внешние БД не записывают в журнал проекта.
Идентификатор запроса хранится в contextvars и переносится в пул потоков Starlette,
поэтому все записи одного запроса связываются одним ID; для фоновых задач (ходы
ассистента) создаётся отдельный ID.
"""
from contextlib import contextmanager
import contextvars
import logging
from logging.handlers import RotatingFileHandler
import os
import secrets
import sys
from pathlib import Path


REQUEST_ID = contextvars.ContextVar('itd_request_id', default=None)
LEVEL_NAMES = {'DEBUG': logging.DEBUG, 'INFO': logging.INFO,
               'WARNING': logging.WARNING, 'ERROR': logging.ERROR}
LOCATION_WIDTH = 34
DISABLED = ('0', 'false', 'off', 'no')

_console_handler = None

# Журналы приложения принадлежат ему: до configure() записи гасятся NullHandler
# и не печатаются через lastResort в stderr процесса (шум в тестах и CLI).
_itd_logger = logging.getLogger('itd')
_itd_logger.addHandler(logging.NullHandler())
_itd_logger.propagate = False


def new_request_id():
    """Короткий идентификатор для связывания записей одного запроса или задачи."""
    return secrets.token_hex(4)


@contextmanager
def request_scope():
    """Устанавливает ID текущего запроса; вложенные вызовы видят то же значение."""
    identifier = new_request_id()
    token = REQUEST_ID.set(identifier)
    try:
        yield identifier
    finally:
        REQUEST_ID.reset(token)


def log_directory(database):
    """Каталог файловых журналов для выбранной БД.

    ITD_LOG_DIR переопределяет каталог полностью (например, контейнер: /data/logs).
    Без него журналы лежат рядом с БД — <каталог БД>/logs, чтобы тестовые копии
    и внешние БД не писали в журнал проекта; дефолтная БД проекта сохраняет ROOT/logs.
    """
    override = os.environ.get('ITD_LOG_DIR', '').strip()
    if override:
        return Path(override)
    from .paths import ROOT, default_database
    path = Path(database).resolve()
    if path == default_database():
        return ROOT / 'logs'
    return path.parent / 'logs'


def supports_color(stream):
    """Цвет нужен только интерактивному терминалу; NO_COLOR и TERM=dumb отключают его."""
    if os.environ.get('NO_COLOR') or os.environ.get('TERM') == 'dumb':
        return False
    try:
        if not stream.isatty():
            return False
        if sys.platform == 'win32':
            # Старые окна cmd не понимают ANSI без включения виртуального терминала.
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-12)  # STD_ERROR_HANDLE
            mode = ctypes.c_ulong()
            if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                return False
            if not kernel32.SetConsoleMode(handle, mode.value | 0x0004):
                return False
        return True
    except Exception:
        return False


class AppFormatter(logging.Formatter):
    """Консольная строка журнала: время | уровень | место | ID запроса | сообщение."""

    def __init__(self, *, color=False):
        super().__init__()
        self.color = color

    def format(self, record):
        moment = self.formatTime(record, '%Y-%m-%d %H:%M:%S') + '.%03d' % record.msecs
        level = record.levelname
        location = f'{record.filename}:{record.funcName}:{record.lineno}'
        if len(location) > LOCATION_WIDTH:
            location = location[:LOCATION_WIDTH - 1] + '…'
        message = record.getMessage()
        if record.exc_info:
            message += '\n' + self.formatException(record.exc_info)
        if record.stack_info:
            message += '\n' + self.formatStack(record.stack_info)
        paint = _level_color.get(record.levelno, '') if self.color else ''
        reset = '\x1b[0m' if paint else ''
        return (f'{moment} | {paint}{level:<8}{reset} | {location:<{LOCATION_WIDTH}} '
                f'| {REQUEST_ID.get() or "-":<8} | {message}')


_level_color = {logging.DEBUG: '\x1b[90m', logging.INFO: '\x1b[32m',
                logging.WARNING: '\x1b[33m', logging.ERROR: '\x1b[31m',
                logging.CRITICAL: '\x1b[1;31m'}


def _console(stream=None):
    """Общий обработчик консоли; создаётся один раз и переиспользуется журналами."""
    global _console_handler
    if _console_handler is None:
        _console_handler = logging.StreamHandler(stream or sys.stderr)
        _console_handler.setFormatter(AppFormatter(color=supports_color(stream or sys.stderr)))
        _console_handler.itd_console = True
    return _console_handler


def configure(directory, *, level=None, console=True):
    """Готовит файловые журналы itd.db/itd.ai и общий вывод в консоль; повторные вызовы безопасны."""
    directory.mkdir(parents=True, exist_ok=True)
    if level is None:
        level = LEVEL_NAMES.get(os.environ.get('ITD_LOG_LEVEL', '').upper(), logging.INFO)
    root = logging.getLogger('itd')
    root.setLevel(level)
    use_console = console and os.environ.get('ITD_LOG_CONSOLE', '1').strip().lower() not in DISABLED
    handler = _console() if use_console else None
    if handler is not None and not any(getattr(item, 'itd_console', False) for item in root.handlers):
        root.addHandler(handler)
    root.propagate = False
    for name in ('db', 'ai'):
        logger = logging.getLogger(f'itd.{name}')
        # Как и раньше: чужой обработчик (например, перехват assertLogs в тестах)
        # означает, что журнал уже настроен, и повторная настройка ничего не меняет.
        if logger.handlers:
            continue
        file_handler = RotatingFileHandler(directory / f'{name}.log', maxBytes=2_000_000,
                                            backupCount=2, encoding='utf-8')
        # Исторический формат файла закреплён контрактным тестом test_08_agent_log_format.
        file_handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
        file_handler.itd_journal = name
        logger.addHandler(file_handler)
        logger.propagate = False
        if handler is not None:
            logger.addHandler(handler)


def uvicorn_logging(level=logging.WARNING):
    """Подключает служебные сообщения uvicorn к тому же формату журнала.

    Вызывается после configure(); в uvicorn.Config передаётся log_config=None,
    чтобы стандартная конфигурация uvicorn не заменяла наши обработчики.
    """
    logger = logging.getLogger('uvicorn')
    if _console_handler is not None and not any(getattr(item, 'itd_console', False)
                                                for item in logger.handlers):
        logger.addHandler(_console_handler)
    logger.propagate = False
    for name in ('uvicorn', 'uvicorn.error', 'uvicorn.access', 'uvicorn.asgi'):
        logging.getLogger(name).setLevel(level)