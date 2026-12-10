"""Исправляет разметку бланков журналов под печать из карточек ОЖР/ЖВК/ЖПК.

Автоимпорт каталога оставил в бланках журналов циклы там, где нужны были
прямые метки, и встретил одинаковые метки в разных фразах. Скрипт:
- СП 48.13330.2019_И / СП 543.1325800.2024_Г: в статичные ячейки «Наименование
  объекта», «Адрес объекта», «Наименование строительной организации» и ячеек
  дат «Начат/Окончен» ставит прямые метки и убирает бесполезные циклы;
- 1026_пр_1: добавляет метки дат начала/окончания строительства в таблицы
  титульного листа и разводит повтор {{ text_3 }} на {{ text_3 }}/{{ text_4 }};
- РД-11-05-2007_1: разводит повтор {{ text_4 }} во фразе периода на
  {{ text_9 }}/{{ text_10 }} ({{ text_4 }} остаётся числом страниц).

Без --apply только показывает, что требуется; повторный запуск с --apply
ничего не меняет (проверяет текущее состояние).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from docx import Document

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / 'app' / 'templates'
sys.path.insert(0, str(ROOT / 'development' / 'scripts'))
from import_templates import set_run_font  # noqa: E402


def set_cell(cell, text):
    paragraph = cell.paragraphs[0] if cell.paragraphs else cell.add_paragraph()
    for run in list(paragraph.runs):
        run.text = ''
    if not paragraph.runs:
        set_run_font(paragraph.add_run(text))
    else:
        paragraph.runs[0].text = text
        set_run_font(paragraph.runs[0])


def normalize_fonts(document, apply: bool) -> int:
    """Явный Times New Roman у run-ов без шрифта (требование каталога)."""
    runs = [run for paragraph in document.paragraphs for run in paragraph.runs]
    runs += [run for table in document.tables for row in table.rows
             for cell in row.cells for paragraph in cell.paragraphs for run in paragraph.runs]
    fixed = 0
    for run in runs:
        if run.font.name is None:
            fixed += 1
            if apply:
                set_run_font(run)
    return fixed


def remove_rows(table, indexes):
    for index in sorted(indexes, reverse=True):
        row = table.rows[index]._element
        row.getparent().remove(row)


def find_row(table, phrase):
    for row in table.rows:
        if phrase in row.cells[0].text:
            return row
    return None


def fix_incoming_journal(path: Path, apply: bool) -> list[str]:
    notes = []
    document = Document(path)
    header, dates = document.tables[0], document.tables[1]
    changed = False
    for marker, label in (('{{ object_name }}', 'Наименование объекта'),
                          ('{{ object_address }}', 'Адрес объекта'),
                          ('{{ builder_org }}', 'Наименование строительной организации')):
        row = find_row(header, label)
        if row is None:
            notes.append(f'таблица 1: не найдена строка «{label}»')
            continue
        cell = row.cells[1]
        if marker not in cell.text:
            notes.append(f'таблица 1: в «{label}» нужна метка {marker}')
            changed = True
            if apply:
                set_cell(cell, marker)
    loop_rows = [i for i, row in enumerate(header.rows)
                 if '{%' in row.cells[0].text or '{{ item' in row.cells[0].text]
    spacer_rows = [i for i, row in enumerate(header.rows)
                   if not row.cells[0].text.strip() and not row.cells[1].text.strip()
                   and i not in loop_rows]
    if loop_rows or spacer_rows:
        notes.append('таблица 1: убрать цикл table_1 и пустую строку-разделитель')
        changed = True
        if apply:
            remove_rows(header, loop_rows + spacer_rows)
    for phrase, parts in (('Начат «', ('start_day', 'start_month', 'start_year')),
                          ('Окончен «', ('end_day', 'end_month', 'end_year'))):
        row = find_row(dates, phrase)
        if row is None:
            notes.append(f'таблица 2: не найдена строка «{phrase}»')
            continue
        markers = ['{{ ' + part + ' }}' for part in parts]
        if any(marker not in row.cells[index].text
               for index, marker in ((1, markers[0]), (3, markers[1]), (5, markers[2]))):
            notes.append(f'таблица 2: «{phrase}…» нужны метки {markers[0]}…{markers[2]}')
            changed = True
            if apply:
                for index, marker in ((1, markers[0]), (3, markers[1]), (5, markers[2])):
                    set_cell(row.cells[index], marker)
    loop_rows = [i for i, row in enumerate(dates.rows)
                 if '{%' in row.cells[0].text or '{{ item' in row.cells[0].text]
    if loop_rows:
        notes.append('таблица 2: убрать цикл table_2')
        changed = True
        if apply:
            remove_rows(dates, loop_rows)
    entries = document.tables[2]
    filler = [i for i, row in enumerate(entries.rows)
              if 0 < i < len(entries.rows) - 1
              and all(not cell.text.strip() for cell in row.cells)
              and any('{{ item' in cell.text for cell in entries.rows[i - 1].cells)
              and '{%tr endfor %}' in entries.rows[i + 1].cells[0].text]
    if filler:
        notes.append(f'таблица 3: убрать пустые строки-заполнители внутри цикла ({len(filler)})')
        changed = True
        if apply:
            remove_rows(entries, filler)
    fonts = normalize_fonts(document, apply)
    if fonts:
        notes.append(f'шрифт: Times New Roman у {fonts} run-ов без шрифта')
        changed = True
    if apply and changed:
        document.save(path)
    return notes


def fix_period_markers(document, pairs, apply: bool, notes: list[str]) -> bool:
    """pairs: список (старая пара меток, новая пара, фраза-контекст)."""
    changed = False
    for paragraph in document.paragraphs:
        for old_pair, new_pair, phrase in pairs:
            for run in paragraph.runs:
                if phrase in run.text and old_pair in run.text:
                    if not apply:
                        notes.append(f'нужна замена: {old_pair} → {new_pair}')
                    else:
                        run.text = run.text.replace(old_pair, new_pair, 1)
                        notes.append(f'заменено: {old_pair} → {new_pair}')
                    changed = True
    return changed


def fix_1026_journal(path: Path, apply: bool) -> list[str]:
    notes = []
    document = Document(path)
    changed = False
    for label, marker in (('Начало строительства', '{{ work_start }}'),
                          ('Окончание строительства', '{{ work_end }}')):
        table = next((table for table in document.tables
                      if label in table.rows[0].cells[0].text), None)
        if table is None:
            notes.append(f'не найдена таблица «{label}»')
            continue
        cell = table.rows[0].cells[1]
        if marker not in cell.text:
            notes.append(f'«{label}»: нужна метка {marker}')
            changed = True
            if apply:
                set_cell(cell, marker)
    changed |= fix_period_markers(document, [('по {{ text_3 }}', 'по {{ text_4 }}',
                                             'В журнале содержится учет выполнения работ в период с')],
                                  apply, notes)
    fonts = normalize_fonts(document, apply)
    if fonts:
        notes.append(f'шрифт: Times New Roman у {fonts} run-ов без шрифта')
        changed = True
    if apply and changed:
        document.save(path)
    return notes


def fix_rd1105_journal(path: Path, apply: bool) -> list[str]:
    notes = []
    document = Document(path)
    changed = fix_period_markers(document, [('с {{ text_4 }} по {{ text_4 }}',
                                             'с {{ text_9 }} по {{ text_10 }}',
                                             'В журнале содержится учет выполнения работ в период с')],
                                 apply, notes)
    fonts = normalize_fonts(document, apply)
    if fonts:
        notes.append(f'шрифт: Times New Roman у {fonts} run-ов без шрифта')
        changed = True
    if apply and changed:
        document.save(path)
    return notes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--apply', action='store_true', help='изменить файлы (иначе только проверка)')
    args = parser.parse_args()
    failures = 0
    for name, fix in (('СП_48.13330.2019_И.docx', fix_incoming_journal),
                      ('СП_543.1325800.2024_Г.docx', fix_incoming_journal),
                      ('1026_пр_1.docx', fix_1026_journal),
                      ('РД-11-05-2007_1.docx', fix_rd1105_journal)):
        notes = fix(TEMPLATES / name, args.apply)
        print(f'{name}: ' + ('требует правок' if notes else 'разметка в порядке'))
        for note in notes:
            print('  -', note)
        if any('не найдена' in note for note in notes):
            failures += 1
    if failures:
        print('Есть проблемы, требующие внимания.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())