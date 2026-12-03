"""Подстановка полей в XLSX-шаблон без потери оформления книги."""
from __future__ import annotations

import re
from pathlib import Path

MARKER = re.compile(r'{{\s*([A-Za-z_][A-Za-z_0-9.]*)\s*}}')
ROW = re.compile(r'{%\s*row\s+for\s+(\w+)\s+in\s+([A-Za-z_][A-Za-z_0-9.]*)\s*%}')


def _value(path: str, context: dict):
    current = context
    for part in path.split('.'):
        if not isinstance(current, dict) or part not in current:
            return ''
        current = current[part]
    return '' if current is None else str(current)


def _expand_rows(sheet, context):
    from copy import copy
    for row in list(sheet.iter_rows()):
        marker = next((cell for cell in row
                       if isinstance(cell.value, str) and ROW.fullmatch(cell.value.strip())), None)
        if marker is None:
            continue
        variable, path = ROW.fullmatch(marker.value.strip()).groups()
        items = _lookup(path, context)
        items = items if isinstance(items, list) else []
        index = row[0].row
        values = [cell.value for cell in row]
        styles = [copy(cell._style) for cell in row]
        height = sheet.row_dimensions[index].height
        if not items:
            sheet.delete_rows(index)
            continue
        if len(items) > 1:
            sheet.insert_rows(index + 1, len(items) - 1)
        for offset, item in enumerate(items):
            for column, (value, style) in enumerate(zip(values, styles), 1):
                target = sheet.cell(index + offset, column)
                target._style = style
                if isinstance(value, str) and ROW.fullmatch(value.strip()):
                    target.value = None
                elif isinstance(value, str) and '{{' in value:
                    local = {**context, variable: item}
                    target.value = MARKER.sub(lambda m: _value(m.group(1), local), value)
                elif offset:
                    target.value = None
            if height:
                sheet.row_dimensions[index + offset].height = height


def _lookup(path: str, context):
    current = context
    for part in path.split('.'):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def render_xlsx(template: str | Path, context: dict, output: str | Path) -> Path:
    from openpyxl import load_workbook

    template = Path(template).resolve()
    output = Path(output).resolve()
    if template == output:
        raise ValueError('Результат не может перезаписать шаблон')
    if output.exists():
        raise FileExistsError(f'Результат уже существует: {output}')
    book = load_workbook(template)
    for sheet in book.worksheets:
        _expand_rows(sheet, context)
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and '{{' in cell.value:
                    cell.value = MARKER.sub(lambda match: _value(match.group(1), context), cell.value)
    output.parent.mkdir(parents=True, exist_ok=True)
    book.save(output)
    book.close()
    return output
