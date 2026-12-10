"""DOCX → HTML с сохранением отступов, выравнивания и структуры таблиц.

Это не полиграфический рендерер: точные поля, колонтитулы и нумерация
страниц остаются приблизительными. Но абзацные отступы, выравнивание,
ширины колонок, объединение ячеек и границы сохраняются.
"""
from __future__ import annotations

import base64
import html
import io
import re

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

ALIGN = {'left': 'left', 'start': 'left', 'center': 'center', 'right': 'right',
         'end': 'right', 'both': 'justify', 'distribute': 'justify'}
BORDER = {'single': 'solid', 'thick': 'solid', 'double': 'double', 'dotted': 'dotted',
          'dashed': 'dashed', 'dotDash': 'dashed', 'dotDotDash': 'dashed', 'wave': 'solid'}
HIGHLIGHT = {'yellow': '#ffff00', 'green': '#00ff00', 'cyan': '#00ffff', 'magenta': '#ff00ff',
             'blue': '#0000ff', 'red': '#ff0000', 'darkBlue': '#000080', 'darkCyan': '#008080',
             'darkGreen': '#008000', 'darkMagenta': '#800080', 'darkRed': '#800000',
             'darkYellow': '#808000', 'gray': '#808080', 'lightGray': '#c0c0c0',
             'black': '#000000', 'white': '#ffffff'}
DEFAULT_PAGE_WIDTH = 595.3


def render_docx(content):
    document = Document(io.BytesIO(content))
    styles = _styles(document)
    section = document.sections[0] if document.sections else None
    page_width = _length_pt(section.page_width) if section is not None else DEFAULT_PAGE_WIDTH
    if not page_width:
        page_width = DEFAULT_PAGE_WIDTH
    top = _length_pt(section.top_margin) if section is not None else 0
    right = _length_pt(section.right_margin) if section is not None else 0
    bottom = _length_pt(section.bottom_margin) if section is not None else 0
    left = _length_pt(section.left_margin) if section is not None else 0
    page_style = _css([
        ('width', f'{page_width:.2f}pt'),
        ('padding', f'{top:.2f}pt {right:.2f}pt {bottom:.2f}pt {left:.2f}pt'),
    ])
    body = _body(document, styles)
    return f'<div class="docx-page" style="{page_style}">{body}</div>'


def _styles(document):
    paragraphs, tables = {}, {}
    root = document.styles.element
    for style in root.findall(qn('w:style')):
        identity = style.get(qn('w:styleId'))
        name_el = style.find(qn('w:name'))
        name = name_el.get(qn('w:val')) if name_el is not None else identity
        ppr = style.find(qn('w:pPr'))
        tblpr = style.find(qn('w:tblPr'))
        if ppr is not None:
            paragraphs[identity] = {'pPr': ppr, 'name': name or ''}
        if tblpr is not None:
            tables[identity] = tblpr
    return {'paragraphs': paragraphs, 'tables': tables}


def _body(document, styles):
    parts = []
    count = 0
    for child in document.element.body.iterchildren():
        if count >= 5000:
            parts.append('<p>Показаны не все элементы документа.</p>')
            break
        if child.tag == qn('w:p'):
            parts.append(_paragraph(Paragraph(child, document), document, styles))
            count += 1
        elif child.tag == qn('w:tbl'):
            parts.append(_table(Table(child, document), document, styles))
            count += 1
        elif child.tag == qn('w:sdt'):
            content = child.find(qn('w:sdtContent'))
            if content is not None:
                for item in content.iterchildren():
                    if item.tag == qn('w:p'):
                        parts.append(_paragraph(Paragraph(item, document), document, styles))
                    elif item.tag == qn('w:tbl'):
                        parts.append(_table(Table(item, document), document, styles))
    return ''.join(parts)


def _paragraph(paragraph, document, styles, *, in_table=False):
    ppr = paragraph._p.pPr
    style_id = _val(_find(ppr, 'pStyle'))
    style = styles['paragraphs'].get(style_id, {})
    style_ppr = style.get('pPr')
    name = (style.get('name') or '').lower()
    runs = _runs(paragraph._p, document)
    if not runs:
        return ''
    tag = ('h1' if 'heading 1' in name or 'заголовок 1' in name or name == 'title' else
           'h2' if 'heading 2' in name or 'заголовок 2' in name else
           'h3' if 'heading 3' in name or 'заголовок 3' in name else 'p')
    alignment = _prop(ppr, style_ppr, 'jc')
    indent = _prop(ppr, style_ppr, 'ind')
    spacing = _prop(ppr, style_ppr, 'spacing')
    numbering = _prop(ppr, style_ppr, 'numPr')
    css = [('margin', '0')] if tag == 'p' else []
    if tag != 'p':
        css.append(('font-weight', '700'))
        if spacing is None:
            css.append(('margin', '8pt 0 4pt'))
    align = ALIGN.get(_val(alignment)) if alignment is not None else None
    if align:
        css.append(('text-align', align))
    if indent is not None:
        left = _twips(_val(indent, 'w:left') or _val(indent, 'w:start'))
        right = _twips(_val(indent, 'w:right') or _val(indent, 'w:end'))
        first = _twips(_val(indent, 'w:firstLine'))
        hanging = _twips(_val(indent, 'w:hanging'))
        if left:
            css.append(('margin-left', f'{left:.2f}pt'))
        if right:
            css.append(('margin-right', f'{right:.2f}pt'))
        if first:
            css.append(('text-indent', f'{first:.2f}pt'))
        if hanging:
            css.append(('text-indent', f'{-hanging:.2f}pt'))
            css.append(('margin-left', f'{left + hanging:.2f}pt'))
    if numbering is not None:
        level = _val(_find(numbering, 'ilvl'))
        try:
            level = int(level or 0)
        except ValueError:
            level = 0
        if indent is None:
            css.append(('margin-left', f'{18 + level * 18:.2f}pt'))
            css.append(('text-indent', '-10pt'))
        runs = '<span class="docx-list-marker">\u2022 </span>' + runs
    if spacing is not None:
        before = _twips(_val(spacing, 'w:before'))
        after = _twips(_val(spacing, 'w:after'))
        line = _val(spacing, 'w:line')
        rule = _val(spacing, 'w:lineRule')
        if before:
            css.append(('margin-top', f'{before:.2f}pt'))
        if after:
            css.append(('margin-bottom', f'{after:.2f}pt'))
        if line:
            try:
                line = int(line)
            except ValueError:
                line = 0
            if line:
                if rule == 'auto':
                    css.append(('line-height', f'{line / 240:.2f}'))
                else:
                    css.append(('line-height', f'{line / 20:.2f}pt'))
    return f'<{tag} style="{_css(css)}">{runs}</{tag}>'


def _runs(paragraph_element, document):
    parts = []
    for child in paragraph_element.iterchildren():
        if child.tag == qn('w:r'):
            parts.append(_run(child, document))
        elif child.tag in (qn('w:hyperlink'), qn('w:ins')):
            for run in child.iter(qn('w:r')):
                parts.append(_run(run, document))
    return ''.join(parts)


def _run(run_element, document):
    rpr = run_element.find(qn('w:rPr'))
    text, breaks = [], []
    for node in run_element.iterchildren():
        if node.tag == qn('w:t'):
            text.append(node.text or '')
        elif node.tag == qn('w:tab'):
            text.append('\t')
        elif node.tag in (qn('w:br'), qn('w:cr')):
            if node.tag == qn('w:br') and node.get(qn('w:type')) == 'page':
                breaks.append('<span class="docx-page-break"></span>')
            else:
                text.append('\n')
    value = html.escape(''.join(text))
    images = _images(run_element, document)
    if not value and not images and not breaks:
        return ''
    css = []
    if _on(rpr, 'b'):
        css.append(('font-weight', '700'))
    if _on(rpr, 'i'):
        css.append(('font-style', 'italic'))
    if _on(rpr, 'strike'):
        css.append(('text-decoration', 'line-through'))
    underline = _find(rpr, 'u')
    if underline is not None and _val(underline) not in (None, 'none'):
        css.append(('text-decoration', 'underline'))
    color = _color(_val(_find(rpr, 'color')))
    if color:
        css.append(('color', color))
    size = _find(rpr, 'sz')
    if size is not None and _val(size):
        try:
            css.append(('font-size', f'{int(_val(size)) / 2:.2f}pt'))
        except ValueError:
            pass
    shading = _find(rpr, 'shd')
    fill = _color(_val(shading, 'w:fill')) if shading is not None else None
    if fill:
        css.append(('background-color', fill))
    highlight = _find(rpr, 'highlight')
    if highlight is not None:
        fill = HIGHLIGHT.get(_val(highlight))
        if fill:
            css.append(('background-color', fill))
    vertical = _val(_find(rpr, 'vertAlign'))
    if vertical in ('superscript', 'subscript'):
        css.append(('vertical-align', vertical))
    fonts = _find(rpr, 'rFonts')
    if fonts is not None:
        family = _val(fonts, 'w:ascii') or _val(fonts, 'w:hAnsi')
        if family:
            family = re.sub(r'[^0-9A-Za-z\u0400-\u04ff _.-]', '', family)[:60]
            if family:
                css.append(('font-family', f"'{family}'"))
    content = images
    if value:
        content += f'<span style="{_css(css)}">{value}</span>' if css else value
    content += ''.join(breaks)
    return content


def _images(run_element, document):
    parts = []
    for blip in run_element.findall('.//' + qn('a:blip')):
        relationship = blip.get(qn('r:embed'))
        part = document.part.related_parts.get(relationship) if relationship else None
        if part is None or not part.content_type.startswith('image/'):
            continue
        blob = part.blob
        if len(blob) > 8 * 1024 * 1024:
            continue
        extent = run_element.find('.//' + qn('wp:extent'))
        width = _length_pt(extent.get('cx')) if extent is not None else 0
        style = 'max-width:100%;height:auto'
        if width:
            style = f'width:{width:.2f}pt;max-width:100%;height:auto'
        data = base64.b64encode(blob).decode('ascii')
        parts.append(f'<img src="data:{part.content_type};base64,{data}" style="{style}" alt="">')
    return ''.join(parts)


def _table(table, document, styles):
    tbl = table._tbl
    tblpr = tbl.tblPr
    style_id = _val(_find(tblpr, 'tblStyle'))
    style_tblpr = styles['tables'].get(style_id)
    borders = _borders(style_tblpr)
    borders.update(_borders(tblpr))
    grid = []
    grid_element = tbl.find(qn('w:tblGrid'))
    if grid_element is not None:
        grid = [_twips(col.get(qn('w:w'))) for col in grid_element.findall(qn('w:gridCol'))]
    width = _table_width(tblpr, grid)
    css = [('border-collapse', 'collapse'),
           ('table-layout', 'fixed' if grid else 'auto'),
           ('width', width), ('max-width', '100%')]
    align = ALIGN.get(_val(_find(tblpr, 'jc')))
    if align == 'center':
        css.extend([('margin-left', 'auto'), ('margin-right', 'auto')])
    elif align == 'right':
        css.append(('margin-left', 'auto'))
    else:
        css.append(('margin', '0'))
    rows = _table_rows(tbl)
    rowspan_map = _rowspans(rows)
    table_margins = _table_margins(tblpr)
    output = []
    for row_index, row in enumerate(rows):
        cells = []
        for _ in range(row['before']):
            cells.append('<td></td>')
        for cell in row['cells']:
            if cell.get('skip') or cell['vmerge'] == 'continue':
                continue
            cells.append(_cell(cell, row_index, len(rows), grid, borders,
                               styles, document, rowspan_map.get(id(cell), 1),
                               table_margins))
        output.append('<tr>' + ''.join(cells) + '</tr>')
    return f'<table style="{_css(css)}"><tbody>{"".join(output)}</tbody></table>'


def _table_rows(tbl):
    rows = []
    for tr in tbl.tr_lst[:1000]:
        trpr = tr.trPr
        before = _val(_find(trpr, 'gridBefore'))
        try:
            before = int(before or 0)
        except ValueError:
            before = 0
        cells = []
        column = before
        for tc in tr.tc_lst:
            tcpr = tc.tcPr
            span = _val(_find(tcpr, 'gridSpan'))
            try:
                span = max(1, int(span or 1))
            except ValueError:
                span = 1
            merge = _find(tcpr, 'vMerge')
            if merge is None:
                state = None
            elif _val(merge) == 'restart':
                state = 'restart'
            else:
                state = 'continue'
            cells.append({'tc': tc, 'col': column, 'span': span, 'vmerge': state})
            column += span
        rows.append({'cells': cells, 'before': before})
    return rows


def _rowspans(rows):
    result = {}
    for index, row in enumerate(rows):
        for cell in row['cells']:
            if cell['vmerge'] != 'restart':
                continue
            span = 1
            for other in rows[index + 1:]:
                continuation = next((item for item in other['cells']
                                     if item['col'] == cell['col'] and item['vmerge'] == 'continue'), None)
                if continuation is None:
                    break
                continuation['skip'] = True
                span += 1
            result[id(cell)] = span
    return result


def _cell(cell, row_index, row_count, grid, borders, styles, document, rowspan,
          table_margins):
    tc, tcpr = cell['tc'], cell['tc'].tcPr
    span = cell['span']
    width = _cell_width(tcpr, grid, cell['col'], span)
    css = [('width', width)] if width else []
    cell_borders = _borders(tcpr)
    for side, fallback in (
            ('top', borders.get('top') if row_index == 0 else borders.get('insideH')),
            ('bottom', borders.get('bottom') if row_index == row_count - 1 else borders.get('insideH')),
            ('left', borders.get('left') if cell['col'] == 0 else borders.get('insideV')),
            ('right', borders.get('right') if cell['col'] + span >= len(grid) else borders.get('insideV'))):
        value = cell_borders.get(side) or fallback
        if value:
            css.append((f'border-{side}', value))
    shading = _find(tcpr, 'shd')
    fill = _color(_val(shading, 'w:fill')) if shading is not None else None
    if fill:
        css.append(('background-color', fill))
    valign = _val(_find(tcpr, 'vAlign'))
    if valign in ('top', 'center', 'bottom'):
        css.append(('vertical-align', valign))
    margins = _cell_margins(tcpr, table_margins)
    if margins:
        css.append(('padding', ' '.join(margins)))
    content = []
    for child in tc.iterchildren():
        if child.tag == qn('w:p'):
            content.append(_paragraph(Paragraph(child, document), document, styles, in_table=True))
        elif child.tag == qn('w:tbl'):
            content.append(_table(Table(child, document), document, styles))
    attrs = ''
    if span > 1:
        attrs += f' colspan="{span}"'
    if rowspan > 1:
        attrs += f' rowspan="{rowspan}"'
    return f'<td{attrs} style="{_css(css)}">{"".join(content)}</td>'


def _table_width(tblpr, grid):
    element = _find(tblpr, 'tblW')
    if element is None:
        total = sum(grid)
        return f'{total:.2f}pt' if total else '100%'
    kind, value = _val(element, 'w:type'), _val(element)
    try:
        value = float(value or 0)
    except ValueError:
        value = 0
    if kind == 'pct' and value:
        return f'{value / 50:.2f}%'
    if kind == 'dxa' and value:
        return f'{value / 20:.2f}pt'
    total = sum(grid)
    return f'{total:.2f}pt' if total else '100%'


def _cell_width(tcpr, grid, column, span):
    element = _find(tcpr, 'tcW')
    if element is not None:
        kind, value = _val(element, 'w:type'), _val(element)
        try:
            value = float(value or 0)
        except ValueError:
            value = 0
        if kind == 'pct' and value:
            return f'{value / 50:.2f}%'
        if kind == 'dxa' and value:
            return f'{value / 20:.2f}pt'
    total = sum(grid[column:column + span])
    return f'{total:.2f}pt' if total else ''


def _table_margins(tblpr):
    element = _find(tblpr, 'tblCellMar')
    if element is None:
        return None
    margins = {}
    for side in ('top', 'left', 'bottom', 'right'):
        side_element = _find(element, side)
        margins[side] = _twips(_val(side_element, 'w:w')) if side_element is not None else 0
    return margins


def _cell_margins(tcpr, table_margins):
    margins = {}
    cell_element = _find(tcpr, 'tcMar')
    for side in ('top', 'left', 'bottom', 'right'):
        value = None
        if cell_element is not None:
            side_element = _find(cell_element, side)
            if side_element is not None:
                value = _twips(_val(side_element, 'w:w'))
        if value is None and table_margins is not None:
            value = table_margins.get(side)
        if value is None:
            value = 5.4 if side in ('left', 'right') else 0
        margins[side] = f'{value:.2f}pt'
    return [margins['top'], margins['right'], margins['bottom'], margins['left']]


def _borders(container):
    result = {}
    if container is None:
        return result
    element = _find(container, 'tcBorders' if container.tag == qn('w:tcPr') else 'tblBorders')
    if element is None:
        return result
    for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        border = _find(element, side)
        value = _border(border)
        if value:
            result[side] = value
    return result


def _border(element):
    if element is None:
        return None
    kind = _val(element, 'w:val')
    if kind in (None, 'nil', 'none'):
        return None
    style = BORDER.get(kind, 'solid')
    size = _val(element, 'w:sz')
    try:
        width = max(1.0, int(size) / 8) if size else 1.0
    except ValueError:
        width = 1.0
    color = _color(_val(element, 'w:color')) or '#000000'
    return f'{width:.2f}pt {style} {color}'


def _find(parent, tag):
    return parent.find(qn('w:' + tag)) if parent is not None else None


def _val(element, name='w:val'):
    return element.get(qn(name)) if element is not None else None


def _prop(ppr, style_ppr, tag):
    direct = _find(ppr, tag)
    return direct if direct is not None else _find(style_ppr, tag)


def _on(rpr, tag):
    element = _find(rpr, tag)
    return element is not None and _val(element) not in ('0', 'false', 'none', 'off')


def _color(value):
    value = (value or '').strip().lower()
    return '#' + value if re.fullmatch(r'[0-9a-f]{6}', value) else None


def _twips(value):
    try:
        return int(value) / 20
    except (TypeError, ValueError):
        return 0.0


def _length_pt(value):
    try:
        return float(value) / 12700
    except (TypeError, ValueError):
        return 0.0


def _css(parts):
    return ';'.join(f'{name}:{value}' for name, value in parts if value not in (None, ''))
