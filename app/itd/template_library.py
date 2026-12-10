"""Единый каталог шаблонов ИД: app/templates/templates.json.

Модуль только читает поставляемый каталог и не открывает деловую БД.
Кэш учитывает время изменения файла, поэтому правка templates.json видна
следующему чтению без перезапуска процесса.
"""
from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path

from .paths import default_templates

FORMAT_VERSION = 1
KEY = re.compile(r'[A-Za-z_][A-Za-z_0-9]*\Z')
KINDS = {'literal', 'reference', 'table', 'signatory'}
DB_EXPRESSION = re.compile(r'^\s*\{\{\s*\$?db\.([A-Za-z_][A-Za-z_0-9.]*)\s*\}\}\s*$')
EXPRESSION = re.compile(r'^\s*\{\{\s*([A-Za-z_][A-Za-z_0-9.]*)\s*\}\}\s*$')

_cache: dict = {'key': None, 'data': None}


def templates_path() -> Path:
    return default_templates() / 'templates.json'


def _read(path: Path) -> dict:
    data = json.loads(path.read_text(encoding='utf-8'))
    validate(data, path)
    return data


def load(path: Path | None = None) -> dict:
    """Читает каталог; для стандартного пути действует кэш по mtime."""
    path = Path(path or templates_path())
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if path == templates_path() and _cache['key'] == key:
        return deepcopy(_cache['data'])
    data = _read(path)
    if path == templates_path():
        _cache.update(key=key, data=data)
    return deepcopy(data)


def reload() -> dict:
    """Сбрасывает кэш; следующий load перечитает файл."""
    _cache.update(key=None, data=None)
    return load()


def validate(data: dict, path: Path | None = None) -> None:
    where = f' в {path}' if path else ''
    if data.get('format') != FORMAT_VERSION:
        raise ValueError(f'Неизвестный формат каталога шаблонов{where}')
    templates = data.get('templates')
    if not isinstance(templates, list):
        raise ValueError(f'templates должен быть массивом{where}')
    names = set()
    codes = set()
    for entry in templates:
        if not isinstance(entry, dict):
            raise ValueError(f'Шаблон должен быть объектом{where}')
        filename = entry.get('filename')
        if not isinstance(filename, str) or not filename or '/' in filename or '\\' in filename:
            raise ValueError(f'Недопустимое имя файла шаблона{where}: {filename!r}')
        if not filename.lower().endswith(('.docx', '.xlsx')):
            raise ValueError(f'Шаблон должен быть DOCX или XLSX{where}: {filename}')
        if filename in names:
            raise ValueError(f'Повтор файла шаблона{where}: {filename}')
        names.add(filename)
        code = entry.get('code')
        if code is not None:
            if not isinstance(code, str) or code in codes:
                raise ValueError(f'Недопустимый или повторный шифр шаблона{where}: {code!r}')
            codes.add(code)
        if not isinstance(entry.get('group'), str) or not entry['group'].strip():
            raise ValueError(f'Не указан комплект шаблона{where}: {filename}')
        fields = entry.get('fields')
        if not isinstance(fields, dict):
            raise ValueError(f'fields должен быть объектом{where}: {filename}')
        _validate_fields(fields, where)


def _validate_fields(fields: dict, where: str) -> None:
    for key, field in fields.items():
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise ValueError(f'Недопустимый ключ поля{where}: {key!r}')
        if not isinstance(field, dict):
            raise ValueError(f'Поле {key} должно быть объектом{where}')
        if field.get('key') not in (None, key):
            raise ValueError(f'key поля не совпадает с именем{where}: {key}')
        if field.get('kind') not in KINDS:
            raise ValueError(f'Неизвестный kind поля {key}{where}: {field.get("kind")!r}')
        if field.get('format') is not None and not isinstance(field['format'], str):
            raise ValueError(f'format поля {key} должен быть строкой{where}')
        if field.get('default') is not None and not isinstance(field['default'], str):
            raise ValueError(f'default поля {key} должен быть строкой{where}')
        if field.get('kind') == 'table':
            nested = field.get('fields')
            if not isinstance(nested, dict):
                raise ValueError(f'Таблица {key} должна содержать fields{where}')
            _validate_fields(nested, where)
        if field.get('kind') == 'signatory' and not field.get('role'):
            raise ValueError(f'Для подписи {key} укажите role{where}')


def templates(*, available_only: bool = False) -> list[dict]:
    """Записи каталога; available_only отбрасывает отсутствующие файлы."""
    directory = default_templates()
    items = load()['templates']
    if available_only:
        items = [item for item in items if (directory / item['filename']).is_file()]
    return items


def get(filename: str) -> dict | None:
    return next((item for item in load()['templates'] if item['filename'] == filename), None)


def by_code(code: str) -> dict | None:
    return next((item for item in load()['templates'] if item.get('code') == code), None)


_BUNDLE_MILESTONE = {
    'МИНСТРОЙ_344_АОГРО': '344_пр_1',
    'МИНСТРОЙ_344_АРООКС': '344_пр_2',
    'МИНСТРОЙ_344_АОСР': '344_пр_3',
    'МИНСТРОЙ_344_АООК': '344_пр_4',
    'МИНСТРОЙ_344_АОУСИТО': '344_пр_5',
}


def bundle_catalog_code(form_set: str, original_name: str) -> str | None:
    """Шифр каталога для штатного имени файла из архива поставки; иначе None.

    Правило имён книги «Формы ИД»: старые имена МИНСТРОЙ_344_*, И_1_13_07_*
    и СП_77_А_* соответствуют шифрам 344_пр_*, И_1.13-07_* и
    СП_77.13330.2016_А.* каталога templates.json.
    """
    stem = original_name.removesuffix('.docx').removesuffix('.xlsx')
    if stem in _BUNDLE_MILESTONE:
        return _BUNDLE_MILESTONE[stem]
    if stem.startswith('И_1_13_07_'):
        return 'И_1.13-07_' + stem.rsplit('_', 1)[-1].lstrip('0')
    if stem.startswith('СП_77_А_'):
        return 'СП_77.13330.2016_А.' + stem.rsplit('_', 1)[-1]
    return None


def covered_by_catalog(form_set: str, original_name: str, directory) -> bool:
    """True, если штатный шаблон уже покрывается записью каталога с файлом."""
    code = bundle_catalog_code(form_set, original_name)
    if code is None:
        return False
    entry = by_code(code)
    if entry is None:
        return False
    if entry['group'].replace('/', '_') != form_set.replace('/', '_'):
        return False
    return Path(directory, entry['filename']).is_file()


def fields(filename: str) -> dict:
    entry = get(filename)
    return deepcopy(entry['fields']) if entry else {}


def groups() -> list[dict]:
    """Комплекты в порядке первого появления с числом шаблонов."""
    result = []
    for entry in load()['templates']:
        group = next((item for item in result if item['group'] == entry['group']), None)
        if group is None:
            result.append({'group': entry['group'], 'count': 1})
        else:
            group['count'] += 1
    return result


def _fields_from_list(fields: list[dict]) -> dict:
    result = {}
    for field in fields:
        key = field['key']
        item = {'key': key, 'label': field.get('label') or key, 'kind': field['kind'],
                'format': field.get('format'), 'default': ''}
        kind = field['kind']
        if kind == 'reference':
            source = field.get('source') or ''
            item['default'] = f'{{{{ $db.{source} }}}}' if source else ''
        elif kind == 'literal':
            item['default'] = '' if field.get('value') in (None, '') else str(field['value'])
        elif kind == 'signatory':
            item['role'] = field.get('role')
            item['presentation'] = field.get('presentation') or 'fio'
            item['default'] = None
        elif kind == 'table':
            item['fields'] = _fields_from_list(field.get('fields', []))
        result[key] = item
    return result


def sync_from_db(connection, code: str, directory=None) -> bool:
    """Обновляет запись каталога после сохранения шаблона пользователем."""
    row = connection.execute('''SELECT t.form_set,t.original_name,d.name,d.fields
        FROM document_templates t JOIN document_types d USING(code) WHERE t.code=?''',
                             (code,)).fetchone()
    path = Path(directory) / 'templates.json' if directory else templates_path()
    if not path.is_file():
        return False
    if row is None:
        return remove(code, directory)
    data = load(path)
    entry = {'filename': row['original_name'], 'code': code, 'title': row['name'],
             'group': row['form_set'], 'status': 'active', 'valid_from': None,
             'priority': 0, 'fields': _fields_from_list(json.loads(row['fields']))}
    data['templates'] = [item for item in data['templates'] if item.get('code') != code]
    data['templates'].append(entry)
    _write(data, path)
    return True


def remove(code: str, directory=None) -> bool:
    path = Path(directory) / 'templates.json' if directory else templates_path()
    if not path.is_file():
        return False
    data = load(path)
    kept = [item for item in data['templates'] if item.get('code') != code]
    if len(kept) == len(data['templates']):
        return False
    data['templates'] = kept
    _write(data, path)
    return True


def _write(data: dict, path: Path) -> None:
    temp = path.with_suffix('.json.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)
    reload()


def is_catalog_template(filename: str) -> bool:
    """True для файла из templates.json; используется подготовкой строк DOCX."""
    try:
        return get(Path(filename).name) is not None
    except (OSError, ValueError):
        return False


def preferred(items: list[dict]) -> list[dict]:
    """По одному шаблону на название: действующий, затем приоритет и дата."""
    order = sorted(items, key=lambda item: (
        item.get('status') != 'active',
        -int(item.get('priority') or 0),
        str(item.get('valid_from') or ''),
        item['filename'],
    ))
    result = {}
    for item in order:
        result.setdefault(item['title'], item)
    return list(result.values())


def missing_files() -> list[str]:
    directory = default_templates()
    return [item['filename'] for item in load()['templates']
            if not (directory / item['filename']).is_file()]


def source_from_default(default: str | None) -> str | None:
    """Путь данных из выражения {{ $db.objects.name }} или {{ objects.name }}."""
    if not isinstance(default, str):
        return None
    match = DB_EXPRESSION.fullmatch(default) or EXPRESSION.fullmatch(default)
    return match.group(1) if match else None


def render_fields(filename: str) -> list[dict]:
    """Переводит поля каталога в формат существующего механизма печати."""
    entry = get(filename)
    if entry is None:
        raise ValueError(f'Шаблон отсутствует в каталоге: {filename}')
    return [_render_field(field) for field in entry['fields'].values()]


def _render_field(field: dict) -> dict:
    kind = field['kind']
    result = {'key': field['key'], 'label': field.get('label') or field['key'], 'kind': kind}
    if field.get('required'):
        result['required'] = True
    if field.get('format'):
        formats = {'dd.MM.yyyy': 'date_ru'}
        result['format'] = formats.get(field['format'], field['format'])
    default = field.get('default') or ''
    if kind == 'reference':
        source = source_from_default(default)
        if source:
            result['source'] = source
        else:
            result['kind'] = 'literal'
            result['value'] = '' if '{{' in default else default
    elif kind == 'literal':
        result['value'] = default
    elif kind == 'signatory':
        result['role'] = field['role']
        result['presentation'] = field.get('presentation') or 'fio'
    elif kind == 'table':
        result['fields'] = [_render_field(item) for item in field['fields'].values()]
        if default:
            result['source'] = source_from_default(default) or default
        else:
            result['value'] = [{}]
    return result
