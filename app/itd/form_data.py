"""Единый JSON форм: каталог, определения полей, контракты и связи.

`app/templates/templates.json` объединяет каталог форм, контракты DOCX, связи,
группы дат и названия шаблонов поставки.
Модуль только читает поставляемые данные и не открывает деловую БД.
"""
import json
from copy import deepcopy
from functools import lru_cache

from .paths import default_templates


def forms_path():
    return default_templates() / 'templates.json'


@lru_cache(maxsize=1)
def _data():
    return json.loads(forms_path().read_text(encoding='utf-8'))


SPECIAL_CODES = {'СП_48_И', 'РЕЕСТР_ИТД', 'ОЖР'}


def catalog():
    """Служебные формы в прежнем виде для реестра, ОЖР и журнала входного контроля."""
    from .template_library import render_fields
    result = [deepcopy(item) for item in _data().get('catalog', [])]
    for entry in _data()['templates']:
        code = entry.get('code')
        if code not in SPECIAL_CODES:
            continue
        fields = render_fields(entry['filename'])
        contract = entry.get('contract', {})
        for field in fields:
            if field['key'] in contract:
                field['template_path'] = contract[field['key']]['path']
        result.append({'code': code, 'name': entry['title'], 'group': entry.get('form_group', 'act'),
                       'template': str(default_templates() / entry['filename']),
                       'form_set': entry['group'], 'fields': fields})
    return deepcopy(result)


def catalog_fields(item):
    """Определения полей записи каталога; копия защищает кэш от правок."""
    return deepcopy(item.get('fields') or [])


def contracts():
    entries = _data()['templates'] + _data().get('catalog', [])
    return deepcopy({entry['code']: entry['contract'] for entry in entries
                     if entry.get('contract')})


def field_bindings():
    entries = _data()['templates'] + _data().get('catalog', [])
    return deepcopy({entry['code']: entry['bindings'] for entry in entries
                     if entry.get('bindings')})


def date_groups():
    entries = _data()['templates'] + _data().get('catalog', [])
    return deepcopy({entry['code']: entry['date_groups'] for entry in entries
                     if entry.get('date_groups')})


def bundled_title(form_set, original_name):
    """Полное название штатного шаблона по имени файла в архиве поставки."""
    stem = original_name[:-5] if original_name.lower().endswith('.docx') else original_name
    return (_data().get('bundled_titles', {}).get(form_set, {}).get(stem))
