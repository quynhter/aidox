"""Журналы приложения: формат строки, идентификатор запроса и настройка обработчиков."""
import io
import logging
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from logging.handlers import RotatingFileHandler
from unittest.mock import patch

from itd import logging_setup
from itd.logging_setup import (AppFormatter, REQUEST_ID, configure, log_directory,
                               new_request_id, request_scope, supports_color, uvicorn_logging)

LINE = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}) \| (\w+)\s*\|'
                  r' ([^|]+?)\s*\| (\S{1,8})\s*\| (.*)$')


def make_record(message='Сообщение журнала', level=logging.INFO, name='itd.db'):
    return logging.LogRecord(name, level, '/app/web.py', 42, message, None, None, func='serve')


class TtyStub:
    def isatty(self):
        return True


class FormatterTests(unittest.TestCase):
    def test_columns_and_padding(self):
        line = AppFormatter(color=False).format(make_record())
        match = LINE.match(line)
        self.assertIsNotNone(match, line)
        moment, level, location, request_id, message = match.groups()
        self.assertRegex(moment, r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}$')
        self.assertEqual(level, 'INFO')
        self.assertEqual(location, 'web.py:serve:42')
        self.assertEqual(request_id, '-')
        self.assertEqual(message, 'Сообщение журнала')

    def test_request_id_column(self):
        token = REQUEST_ID.set('a1b2c3d4')
        try:
            line = AppFormatter(color=False).format(make_record())
        finally:
            REQUEST_ID.reset(token)
        self.assertIn('| a1b2c3d4 | Сообщение журнала', line)

    def test_level_names_are_padded(self):
        formatter = AppFormatter(color=False)
        for level, name in ((logging.WARNING, 'WARNING'), (logging.ERROR, 'ERROR'),
                            (logging.DEBUG, 'DEBUG')):
            line = formatter.format(make_record('Запись', level))
            self.assertIn(f'| {name.ljust(8)} |', line)

    def test_no_color_environment_disables_colors(self):
        with patch.dict(os.environ, {'NO_COLOR': '1'}):
            self.assertFalse(supports_color(TtyStub()))
        with patch.dict(os.environ, {'TERM': 'dumb'}):
            self.assertFalse(supports_color(TtyStub()))


class RequestIdTests(unittest.TestCase):
    def test_new_request_id_is_short_hex_and_unique(self):
        identifiers = {new_request_id() for _ in range(500)}
        self.assertEqual(len(identifiers), 500)
        for identifier in identifiers:
            self.assertRegex(identifier, r'^[0-9a-f]{8}$')

    def test_request_scope_sets_resets_and_nests(self):
        self.assertIsNone(REQUEST_ID.get())
        with request_scope() as outer:
            self.assertEqual(REQUEST_ID.get(), outer)
            with request_scope() as inner:
                self.assertNotEqual(outer, inner)
                self.assertEqual(REQUEST_ID.get(), inner)
            self.assertEqual(REQUEST_ID.get(), outer)
        self.assertIsNone(REQUEST_ID.get())


class ConfigureTests(unittest.TestCase):
    LOGGERS = ('itd', 'itd.db', 'itd.ai', 'uvicorn', 'uvicorn.error')

    def setUp(self):
        self.saved = {name: (list(logging.getLogger(name).handlers),
                             logging.getLogger(name).level,
                             logging.getLogger(name).propagate) for name in self.LOGGERS}
        self.saved_console = logging_setup._console_handler
        logging_setup._console_handler = None

    def tearDown(self):
        for name in self.LOGGERS:
            logger = logging.getLogger(name)
            handlers, level, propagate = self.saved[name]
            kept = {id(handler) for handler in handlers}
            for handler in list(logger.handlers):
                if id(handler) not in kept:
                    handler.close()
            logger.handlers[:] = handlers
            logger.setLevel(level)
            logger.propagate = propagate
        logging_setup._console_handler = self.saved_console

    def journal_text(self, folder, name):
        return (Path(folder) / f'{name}.log').read_text(encoding='utf-8')

    def test_file_journals_keep_historical_format_and_are_created_once(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(os.environ, {'ITD_LOG_CONSOLE': '0', 'ITD_LOG_LEVEL': ''}):
            configure(Path(folder))
            configure(Path(folder))  # повторная настройка не дублирует обработчики
            for name in ('db', 'ai'):
                logger = logging.getLogger('itd.' + name)
                journals = [item for item in logger.handlers
                            if getattr(item, 'itd_journal', None) == name]
                self.assertEqual(len(journals), 1)
                self.assertIsInstance(journals[0], RotatingFileHandler)
            logging.getLogger('itd.db').info('Проверка журнала %s', 'db')
            text = self.journal_text(folder, 'db')
            # Формат файла закреплён контрактным тестом test_08_agent_log_format.
            self.assertRegex(text, r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}'
                                   r' INFO Проверка журнала db')
            logging.getLogger('itd.db').debug('Скрытая отладочная запись')
            self.assertNotIn('Скрытая отладочная запись', self.journal_text(folder, 'db'))

    def test_debug_level_from_environment_reaches_files(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(os.environ, {'ITD_LOG_CONSOLE': '0', 'ITD_LOG_LEVEL': 'DEBUG'}):
            configure(Path(folder))
            self.assertEqual(logging.getLogger('itd').level, logging.DEBUG)
            logging.getLogger('itd.ai').debug('Отладочная запись')
            self.assertIn('Отладочная запись', self.journal_text(folder, 'ai'))

    def test_console_handler_and_uvicorn_integration(self):
        stream = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(os.environ, {'ITD_LOG_CONSOLE': '1', 'ITD_LOG_LEVEL': ''}), \
                patch.object(sys, 'stderr', stream):
            configure(Path(folder))
            logging.getLogger('itd.db').warning('Консольная запись %s', 'проверка')
            output = stream.getvalue()
            self.assertIn('Консольная запись проверка', output)
            self.assertNotIn('\x1b[', output)  # перенаправленный поток не окрашивается
            uvicorn_logging()
            uvicorn_logging()  # повторный вызов не дублирует обработчик
            handlers = [item for item in logging.getLogger('uvicorn').handlers
                        if getattr(item, 'itd_console', False)]
            self.assertEqual(len(handlers), 1)
            logging.getLogger('uvicorn.error').error('Служебная ошибка uvicorn')
            self.assertIn('Служебная ошибка uvicorn', stream.getvalue())


class LogDirectoryTests(unittest.TestCase):
    """Каталог журналов: ITD_LOG_DIR, иначе рядом с БД; дефолтная БД — корень проекта."""

    def test_environment_override_wins(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(os.environ, {'ITD_LOG_DIR': folder}):
            self.assertEqual(log_directory(Path('/игнорируется/копия/itd.db')), Path(folder))

    def test_default_database_keeps_project_root(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch('itd.paths.ROOT', Path(folder)), patch.dict(os.environ):
            os.environ.pop('ITD_LOG_DIR', None)
            self.assertEqual(log_directory(Path(folder) / 'db' / 'itd.db'),
                             Path(folder) / 'logs')

    def test_other_database_logs_next_to_it(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch('itd.paths.ROOT', Path(folder) / 'проект'), patch.dict(os.environ):
            os.environ.pop('ITD_LOG_DIR', None)
            copy = Path(folder) / 'копия' / 'itd.db'
            copy.parent.mkdir()
            self.assertEqual(log_directory(copy), copy.parent / 'logs')


class RejectionThrottleTests(unittest.TestCase):
    """Повторяющийся отказ в окне — одна запись журнала."""

    def test_first_logged_repeats_suppressed_window_expires(self):
        from itd import http_api
        start = 1_000.0
        self.assertFalse(http_api.rejection_logged('GET', '/api/status', 'session_expired', now=start))
        self.assertTrue(http_api.rejection_logged('GET', '/api/status', 'session_expired', now=start + 1))
        self.assertTrue(http_api.rejection_logged('GET', '/api/status', 'session_expired',
                                                  now=start + http_api.REJECTION_WINDOW - 1))
        # Другой код или маршрут — отдельная запись; окно истекло — снова пишется.
        self.assertFalse(http_api.rejection_logged('GET', '/api/status', 'forbidden', now=start + 2))
        self.assertFalse(http_api.rejection_logged('GET', '/api/status', 'session_expired',
                                                   now=start + http_api.REJECTION_WINDOW))

    def test_window_is_bounded_by_routes_and_codes(self):
        from itd import http_api
        start = 50_000.0
        for path in ('/api/status', '/api/project', '/api/overview'):
            self.assertFalse(http_api.rejection_logged('GET', path, 'session_expired', now=start))


class TracebackTests(unittest.TestCase):
    def test_formatter_appends_exception(self):
        try:
            raise ValueError('проверка трейсбека')
        except ValueError:
            record = make_record('Сбой', level=logging.ERROR)
            record.exc_info = sys.exc_info()
            line = AppFormatter(color=False).format(record)
        self.assertIn('ValueError: проверка трейсбека', line)
        self.assertIn('| ERROR ', line)


if __name__ == '__main__':
    unittest.main()