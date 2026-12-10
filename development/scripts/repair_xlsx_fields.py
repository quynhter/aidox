"""Исправление XLSX-шаблонов: поле — на строке заполнения, подсказка — под ней.

Черновая разметка 0.11.0 заменяла подсказку в скобках на {{ field_N }} прямо
в ячейке подсказки. В результате значение печаталось мелким шрифтом под
линией, а сама линия оставалась пустой. Скрипт переносит метку на линию
заполнения (ячейка с нижней границей над подсказкой), возвращает подсказку,
дописывает пропущенные короткие подсказки и уточняет названия полей.

Запуск из корня проекта:
    python3 development/scripts/repair_xlsx_fields.py --dry-run
    python3 development/scripts/repair_xlsx_fields.py --apply
"""
from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / 'app' / 'templates'
CATALOG = TEMPLATES / 'templates.json'
SOURCES = ROOT / 'development' / 'downloads' / 'id-prosto' / 'xlsx'
FALLBACK = SOURCES / 'test.xlsx'

PLACEHOLDER = re.compile(r'^\s*\{\{\s*([A-Za-z_][A-Za-z_0-9]*)\s*\}\}\s*$')
HINT = re.compile(r'^\s*\(')
FOOTNOTE = re.compile(r'\s*<[^>]*>|\s*[¹²³⁴⁵⁶⁷⁸⁹⁰]+\s*$')
UNDERSCORE = re.compile(r'_{3,}')
GENERIC = re.compile(
    r'^(подпис[ьи]\b.*|личная подпись\b.*|ф\.?\s*и\.?\s*о\.?\b.*|фно\b.*|'
    r'фамилия\b.*|инициалы\b.*|должность\b.*|дата\b.*|организация\b.*|'
    r'наименование организации\b.*|наименование, ФИО представителя, должность\b.*)$', re.I)
ROLE_WORDS = re.compile(
    r'(представител|заказчик|застройщик|подрядчик|исполнител|проектировщик|'
    r'организаци|служб|контрол|надзор|комисси|лицо, осуществляющее|'
    r'монтажн|строительн|эксплуатирующ|генеральн|главн|ответственн|'
    r'производител|мастер|начальник|инженер|специалист|председател)', re.I)
BAD_CAPTION = re.compile(
    r'(наименование|фамили|подпис|должност|дата|номер|проведен|составлен|'
    r'установлен|имеется|соответств|предъявлен|рассмотрел|настоящ|согласно|'
    r'направлен|письмом|описи|участки|скрытые|технические условия)', re.I)
OVERRIDES = {
    ('ВСН_478-86_10', 'field_14'): ('move', 56, 7),
    ('ВСН_478-86_10', 'field_18'): ('move', 83, 17),
    ('РД_45.156-2000_vols_rd_10', 'field_3'): ('remove',),
    ('СП_129.13330.2019_Д', 'field_8'): ('remove',),
    ('СП_129.13330.2019_Д', 'field_9'): ('remove',),
    ('СП_129.13330.2019_Е', 'field_1'): ('remove',),
    ('СП_129.13330.2019_Е', 'field_6'): ('remove',),
    ('СП_129.13330.2019_Е', 'field_13'): ('remove',),
    ('СП_336.1325800.2017_Б', 'field_3'): ('move', 39, 3),
    ('СП_336.1325800.2017_В', 'field_3'): ('move', 33, 3),
    ('СП_336.1325800.2017_Г', 'field_3'): ('move', 38, 3),
    ('СП_365.1325800.2017_2', 'field_11'): ('remove',),
    ('СП_365.1325800.2017_3', 'field_8'): ('remove',),
    ('ГОСТ_32569-2013_8', 'field_6'): ('move', 22, 27),
    ('ГОСТ_32569-2013_8', 'field_7'): ('move', 24, 7),
    ('СП_399.1325800.2018_Е', 'field_2'): ('remove',),
    ('СП_399.1325800.2018_Л', 'field_1'): ('remove',),
}
LABEL_OVERRIDES = {
    ('ВСН_478-86_10', 'field_14'): 'Дополнительные испытания оборудования',
    ('ВСН_478-86_10', 'field_18'): 'Представитель заказчика (застройщика)',
    ('СП_336.1325800.2017_Б', 'field_3'): 'Подписи представителей',
    ('СП_336.1325800.2017_В', 'field_3'): 'Подписи представителей',
    ('СП_336.1325800.2017_Г', 'field_3'): 'Подписи представителей',
}
SKIP_HINTS = {
    '(', '(с №', '(ненужное зачеркнуть)', '(кроме испытаний, зафиксированных в исполнительной документации, предъявленной',
}


@dataclass
class Move:
    key: str
    sheet: object
    source: tuple[int, int]
    target: tuple[int, int]
    hint: str | None
    kind: str
    label: str = ''


def anchor(sheet, row, col):
    """Верхняя левая ячейка объединённого диапазона и сам диапазон."""
    for rng in sheet.merged_cells.ranges:
        if rng.min_row <= row <= rng.max_row and rng.min_col <= col <= rng.max_col:
            return (rng.min_row, rng.min_col), rng
    return (row, col), None


def cell(sheet, row, col):
    (r, c), _ = anchor(sheet, row, col)
    return sheet.cell(r, c)


def text(value) -> str:
    return '' if value is None else str(value)


def is_empty(value) -> bool:
    return not text(value).strip()


def find_fill(sheet, row, col):
    """Линия заполнения: над подсказкой, справа в той же строке или рядом сверху."""
    # 1. Непосредственно над подсказкой; первая непустая ячейка останавливает поиск.
    for distance in (1, 2):
        r = row - distance
        if r < 1:
            break
        (ar, ac), _ = anchor(sheet, r, col)
        target = sheet.cell(ar, ac)
        if not is_empty(target.value):
            break
        if target.border.bottom and target.border.bottom.style:
            return (ar, ac)
    # 1b. Пустая широкая строка без границы (бланк без подчёркивания).
    for distance in (1, 2):
        r = row - distance
        if r < 1:
            break
        (ar, ac), rng = anchor(sheet, r, col)
        target = sheet.cell(ar, ac)
        if not is_empty(target.value):
            break
        if rng is not None and (rng.max_col - rng.min_col) >= 1:
            return (ar, ac)
    # 2. Справа в той же строке: подпись слева, линия справа.
    for step in range(1, 13):
        (ar, ac), rng = anchor(sheet, row, col + step)
        if ar != row:
            continue
        target = sheet.cell(ar, ac)
        if not is_empty(target.value):
            continue
        if target.border.bottom and target.border.bottom.style:
            return (ar, ac)
    # 3. Ближайшая линия в строке выше (подсказка смещена влево от линии).
    r = row - 1
    if r >= 1:
        best, distance = None, 99
        for rng in sheet.merged_cells.ranges:
            if rng.min_row == r == rng.max_row:
                candidate = sheet.cell(r, rng.min_col)
                if is_empty(candidate.value) and candidate.border.bottom.style:
                    delta = abs(rng.min_col - col)
                    if delta <= 4 and delta < distance:
                        best, distance = (r, rng.min_col), delta
        for c in range(max(1, col - 4), col + 5):
            (ar, ac), _ = anchor(sheet, r, c)
            if (ar, ac) != (r, c):
                continue
            candidate = sheet.cell(r, c)
            if is_empty(candidate.value) and candidate.border.bottom.style:
                delta = abs(c - col)
                if delta < distance:
                    best, distance = (r, c), delta
        if best:
            return best
    return None


def find_number_fill(sheet, row, col):
    """Место для номера справа от знака №: пустая ячейка с границей."""
    for step in range(1, 7):
        c = col + step
        (ar, ac), rng = anchor(sheet, row, c)
        target = sheet.cell(ar, ac)
        if not is_empty(target.value):
            continue
        if target.border.bottom and target.border.bottom.style:
            return (ar, ac)
    return None


def clean_hint(value) -> str:
    s = text(value).strip()
    s = re.sub(r'^[\s(]+', '', s)
    s = re.sub(r'[\s)]+$', '', s)
    s = re.sub(r'[¹²³⁴⁵⁶⁷⁸⁹⁰]', '', s)
    s = FOOTNOTE.sub(' ', s)
    s = UNDERSCORE.sub(' ', s)
    s = re.sub(r'\s+([,.;:])', r'\1', s)
    s = re.sub(r'\s+', ' ', s).strip(' .,;:-')
    if not s:
        return ''
    if s.upper() in {'ФИО', 'Ф.И.О', 'Ф.И.О.'}:
        return 'Ф.И.О.'
    if len(s) > 1 and s[0].islower():
        s = s[0].upper() + s[1:]
    return s


def context_text(sheet, row, col, above=2):
    """Ближайшая подпись слева в строке и в 1–2 строках выше."""
    parts = []
    for r in range(row, max(0, row - above - 2), -1):
        values = {}
        for c in range(1, col + 1):
            (ar, ac), _ = anchor(sheet, r, c)
            if ar != r or ac > col or (ar, ac) in values:
                continue
            value = sheet.cell(ar, ac).value
            text_value = text(value).strip()
            if not text_value or HINT.match(text_value) or PLACEHOLDER.match(text_value):
                continue
            values[(ar, ac)] = text_value
        if values:
            combined = ' '.join(v for _, v in sorted(values.items(), key=lambda item: item[0][1]))
            combined = re.sub(r'\s+', ' ', combined).strip()
            if not parts or parts[-1] != combined:
                parts.insert(0, combined)
            if len(parts) >= 2:
                break
        elif parts:
            break
    caption = re.sub(r'\s+', ' ', ' '.join(parts)).strip()
    # Схлопываем повтор одинаковой подписи (объединённые ячейки, две строки).
    words = caption.split()
    if len(words) % 2 == 0 and words[:len(words)//2] == words[len(words)//2:]:
        caption = ' '.join(words[:len(words)//2])
    return caption.strip(' .,;:"«»')


def role_caption(sheet, row, col) -> str:
    caption = context_text(sheet, row, col)
    if not caption or len(caption) > 100 or re.search(r'\d|["»]', caption):
        return ''
    caption = caption.strip(' .,;:"«»')
    low = caption.lower()
    if low.startswith(('лицо,', 'лица,', 'руководител', 'руководители', 'члены',
                       'председател', 'ответственн', 'начальник', 'главн',
                       'директор', 'инженер', 'мастер', 'производител', 'специалист')):
        pass
    elif 'представител' in low:
        start = low.find('представител')
        caption = caption[start:]
        caption = re.sub(r'^представител[а-я]*[:\s]*', 'Представитель ', caption, flags=re.I)
    elif ROLE_WORDS.search(low):
        caption = 'Представитель ' + caption[0].lower() + caption[1:]
    else:
        return ''
    caption = re.sub(r'\s+', ' ', caption).strip(' .,;:-:"«»')
    if len(caption) < 3:
        return ''
    return caption[0].upper() + caption[1:]


def tidy(label: str) -> str:
    label = re.sub(r'^[\s(]+', '', label or '')
    label = re.sub(r'[\s)]+$', '', label)
    return re.sub(r'\s+', ' ', label).strip(' .,;:-')


def shorten(label: str, limit: int = 90) -> str:
    label = tidy(label)
    if len(label) <= limit:
        return label
    parts = re.split(r'(?<=[,;])\s+', label)
    result = ''
    for part in parts:
        candidate = part if not result else result + ' ' + part
        if len(candidate) > limit:
            break
        result = candidate
    if not result:
        result = label[:limit].rsplit(' ', 1)[0]
    return result.rstrip(' ,;:') + '…'


GENERIC_LABEL = re.compile(r'^(Поле|Таблица|Колонка|Table|Column)\s*\d+$', re.I)
HINT_LABEL = re.compile(r'^(Должность|Фамилия|Инициалы|Ф\.?\s*И\.?\s*О|ФИО|Организация|Подпись)\b', re.I)


def is_hint_label(label: str) -> bool:
    """Старая подпись — сырая подсказка, а не готовое название поля."""
    value = (label or '').strip()
    if not value:
        return True
    if value[0].islower() or value.startswith('('):
        return True
    if GENERIC_LABEL.fullmatch(value):
        return True
    match = HINT_LABEL.match(value)
    if match:
        rest = value[match.end():]
        return not rest.strip() or rest.lstrip().startswith((',', ';', ':'))
    return False


def propose_label(hint: str, sheet, row, col, fallback: str) -> str:
    hint = clean_hint(hint)
    if not hint:
        return tidy(fallback)
    if hint in {'№', 'N', 'No'}:
        return 'Номер документа'
    if GENERIC.match(hint):
        role = role_caption(sheet, row, col)
        if role and role.lower() not in hint.lower():
            if len(hint) > 60:
                return shorten(role)
            first = hint if (hint[:2].isupper() or hint[:1].isdigit()) else hint[0].lower() + hint[1:]
            return shorten(f'{role}: {first}')
    return shorten(hint)


def collect(book, original):
    found = []
    for sheet in book.worksheets:
        source = original.worksheets[book.worksheets.index(sheet)]
        for row in sheet.iter_rows():
            for c in row:
                match = PLACEHOLDER.match(text(c.value))
                if not match:
                    continue
                (ar, ac), _ = anchor(source, c.row, c.column)
                found.append(Move(match.group(1), sheet, (c.row, c.column),
                                  (c.row, c.column), text(source.cell(ar, ac).value), ''))
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--only', default='')
    parser.add_argument('--report', default='')
    args = parser.parse_args()
    apply = args.apply and not args.dry_run

    data = json.loads(CATALOG.read_text(encoding='utf-8'))
    entries = [t for t in data['templates'] if t['filename'].endswith('.xlsx')]
    if args.only:
        entries = [t for t in entries if t['code'] in set(args.only.split(','))]

    stats = {'templates': 0, 'moved': 0, 'numbers': 0, 'added': 0,
             'unresolved': 0, 'labels': 0}
    changes = []
    problems = []
    report = []

    for entry in entries:
        path = TEMPLATES / entry['filename']
        source_path = SOURCES / entry['filename']
        if not source_path.is_file():
            source_path = FALLBACK
        book = load_workbook(path)
        original = load_workbook(source_path)
        stats['templates'] += 1
        moves = collect(book, original)
        used_hints = set()
        field_cells = {}
        max_number = max((int(k.split('_')[1]) for k in entry['fields']
                          if re.fullmatch(r'field_\d+', k)), default=0)
        max_number = max(max_number, max((int(m.group(1)) for m in
                          (re.fullmatch(r'field_(\d+)', k) for k in entry['fields']) if m), default=0))

        removed_hints = set()
        for item in moves:
            src = item.source
            original_sheet = original.worksheets[book.worksheets.index(item.sheet)]
            (ar, ac), _ = anchor(original_sheet, *src)
            value = original_sheet.cell(ar, ac).value
            override = OVERRIDES.get((entry['code'], item.key))
            if override and override[0] == 'remove':
                removed_hints.add(tuple(src))
                item.kind = 'remove'
                item.hint = item.hint
                changes.append(item)
                entry['fields'].pop(item.key, None)
                stats['removed'] = stats.get('removed', 0) + 1
                report.append({'code': entry['code'], 'key': item.key, 'action': 'remove',
                               'old': entry['fields'].get(item.key, {}).get('label') if item.key in entry['fields'] else '',
                               'hint': text(value), 'target': item.target})
                continue
            if override and override[0] == 'move':
                item.target = (override[1], override[2])
                item.hint = text(value)
                item.kind = 'hint'
                field_cells[item.key] = (item.sheet, item.target, item.hint)
                changes.append(item)
                stats['moved'] += 1
                continue
            guess = None
            kind = ''
            if isinstance(value, str) and HINT.match(value) and value.strip() not in SKIP_HINTS:
                guess = find_fill(item.sheet, src[0], src[1])
                kind = 'hint'
                used_hints.add((ar, ac))
            elif isinstance(value, str) and '№' in value:
                guess = find_number_fill(item.sheet, src[0], src[1])
                kind = 'number'
            elif is_empty(value):
                field_cells[item.key] = (item.sheet, src, None)
                continue
            if guess:
                item.target = guess
                item.hint = value if kind == 'hint' else '№'
                item.kind = kind
                field_cells[item.key] = (item.sheet, guess, value)
                changes.append(item)
                stats['moved' if kind == 'hint' else 'numbers'] += 1
            elif kind == 'number':
                # «№» в шапке таблицы — не номер документа, а обозначение столбца.
                item.kind = 'remove'
                changes.append(item)
                entry['fields'].pop(item.key, None)
                stats['removed'] = stats.get('removed', 0) + 1
                report.append({'code': entry['code'], 'key': item.key, 'action': 'remove',
                               'old': '', 'hint': '№', 'target': src})
            else:
                stats['unresolved'] += 1
                problems.append((entry['code'], item.key, src, kind, text(value)[:60]))
                field_cells[item.key] = (item.sheet, src, value)

        # Пропущенные короткие подсказки: (дата), (Ф.И.О.), (индекс), (марка)…
        # Многолистовые бланки (разделы журнала) дополняются отдельно.
        for sheet in (book.worksheets if len(book.worksheets) == 1 else []):
            original_sheet = original.worksheets[book.worksheets.index(sheet)]
            for row in sheet.iter_rows():
                for c in row:
                    value = c.value
                    if not isinstance(value, str) or not HINT.match(value):
                        continue
                    (ar, ac), _ = anchor(original_sheet, c.row, c.column)
                    if (ar, ac) in used_hints or tuple((c.row, c.column)) in removed_hints or c.value.strip() in SKIP_HINTS:
                        continue
                    hint = clean_hint(value)
                    if not hint or len(hint) > 90:
                        continue
                    if re.search(r'зачеркнуть|подчеркнуть|отметить|указать|'
                                 r'при необходимости|в случае|при наличии|кроме испытаний',
                                 hint, re.I):
                        continue
                    target = find_fill(sheet, c.row, c.column)
                    if not target:
                        continue
                    (tr, tc), _ = anchor(sheet, target[0], target[1])
                    existing = sheet.cell(tr, tc).value
                    if not is_empty(existing):
                        continue
                    max_number += 1
                    key = f'field_{max_number}'
                    sheet.cell(tr, tc).value = '{{ ' + key + ' }}'
                    label = propose_label(hint, sheet, tr, tc, hint)
                    entry['fields'][key] = {'key': key, 'label': label, 'kind': 'literal',
                                            'format': 'date_ru' if 'дат' in hint.lower() else None,
                                            'default': ''}
                    field_cells[key] = (sheet, (tr, tc), value)
                    stats['added'] += 1
                    report.append({'code': entry['code'], 'key': key, 'action': 'add',
                                   'new': label, 'hint': text(value), 'target': target})
                    stats.setdefault('added_codes', {})
                    stats['added_codes'][entry['code']] = stats['added_codes'].get(entry['code'], 0) + 1
                    changes.append(Move(key, sheet, (c.row, c.column), (tr, tc), value, 'added'))

        # Переносим метки и возвращаем подсказки.
        for item in changes:
            if item.kind == 'remove':
                (sr, sc), _ = anchor(item.sheet, *item.source)
                original_sheet = original.worksheets[book.worksheets.index(item.sheet)]
                (orow, ocol), _ = anchor(original_sheet, *item.source)
                item.sheet.cell(sr, sc).value = original_sheet.cell(orow, ocol).value
                continue
            elif item.kind == 'number':
                src_cell = cell(item.sheet, *item.source)
                src_cell.value = '№'
            elif item.kind == 'hint':
                src_cell = cell(item.sheet, *item.source)
                src_cell.value = item.hint
            (tr, tc), _ = anchor(item.sheet, *item.target)
            item.sheet.cell(tr, tc).value = '{{ ' + item.key + ' }}'

        # Названия: подсказка + роль из ближайшей подписи.
        for key, field in entry['fields'].items():
            if field.get('kind') == 'table':
                continue
            target_sheet, target, hint = field_cells.get(key, (None, None, None))
            old = field.get('label') or ''
            if (entry['code'], key) in LABEL_OVERRIDES:
                field['label'] = LABEL_OVERRIDES[(entry['code'], key)]
                stats['labels'] += 1
                report.append({'code': entry['code'], 'key': key, 'old': old,
                               'new': field['label'], 'hint': text(hint), 'target': target})
                continue
            if target and hint and (not old or is_hint_label(old)):
                label = propose_label(hint, target_sheet or book.worksheets[0], target[0], target[1], old)
            else:
                label = old
            label = shorten(label) if label else label
            if label and label != old:
                field['label'] = label
                stats['labels'] += 1
            report.append({'code': entry['code'], 'key': key, 'old': old, 'new': label,
                           'hint': text(hint), 'target': target})
        changes = []

        if apply:
            book.save(path)
        book.close()
        original.close()

    if apply:
        CATALOG.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    if problems:
        print('Не удалось определить линию заполнения:')
        for problem in problems[:20]:
            print(' ', problem)
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if args.dry_run:
        print('Режим проверки: файлы не изменены.')


if __name__ == '__main__':
    main()
