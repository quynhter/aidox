"""Единый JSON форм: каталог, определения полей, контракты и связи.

`app/templates/forms.json` заменил отдельные `catalog.json`, `bindings.json`,
`date_groups.json` и `template_contracts.json` из удалённого `app/forms`.
Модуль только читает поставляемые данные и не открывает деловую БД.
"""
import json
from copy import deepcopy
from functools import lru_cache

from .paths import default_templates


def forms_path():
    return default_templates() / 'forms.json'


@lru_cache(maxsize=1)
def _data():
    return json.loads(forms_path().read_text(encoding='utf-8'))


def catalog():
    """Каталог форм с встроенными определениями полей."""
    return deepcopy(_data()['catalog'])


def catalog_fields(item):
    """Определения полей записи каталога; копия защищает кэш от правок."""
    return deepcopy(item.get('fields') or [])


def contracts():
    return deepcopy(_data().get('template_contracts', {}))


def field_bindings():
    return deepcopy(_data().get('bindings', {}))


def date_groups():
    return deepcopy(_data().get('date_groups', {}))


def bundled_title(form_set, original_name):
    """Полное название штатного шаблона по имени файла в архиве поставки."""
    stem = original_name[:-5] if original_name.lower().endswith('.docx') else original_name
    return (_data().get('bundled_titles', {}).get(form_set, {}).get(stem))
