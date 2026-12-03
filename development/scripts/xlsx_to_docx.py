"""Простое преобразование XLSX-бланка в DOCX-таблицу (резервный путь)."""
from __future__ import annotations
import sys
from pathlib import Path
from docx import Document
from docx.shared import Cm
from openpyxl import load_workbook


def convert(source: Path, target: Path):
    book = load_workbook(source, data_only=True)
    sheet = book.worksheets[0]
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(1.5)
    section.top_margin = section.bottom_margin = Cm(1.0)
    rows = list(sheet.iter_rows())
    columns = max((len(r) for r in rows), default=1)
    table = document.add_table(rows=len(rows), cols=columns)
    table.style = 'Table Grid'
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            value = cell.value
            if value is not None:
                table.cell(r, c).text = str(value)
    document.save(target)


if __name__ == '__main__':
    convert(Path(sys.argv[1]), Path(sys.argv[2]))
