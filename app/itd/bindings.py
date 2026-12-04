"""Общая привязка задач и замечаний: объект, раздел, комплект и выбранные записи.

Привязка хранится в ``task_links``/``remark_links`` парами «вид — запись»;
объект, раздел и комплект лежат в самой карточке. Свободная форма не имеет
объекта и связей. Формат подписи записи задан в одном месте, чтобы карточка,
API выбора и предпросмотр показывали одно и то же.
"""

KINDS = (
    ('work', 'Работы'),
    ('document', 'Основные документы'),
    ('scheme', 'Исполнительные схемы'),
    ('specification', 'Спецификация'),
    ('incoming', 'Входной контроль'),
    ('fact', 'Факт монтажа'),
)
KIND_LABELS = dict(KINDS)
PACKAGE_KINDS = frozenset(('document', 'scheme'))
LINK_TABLES = {'task': 'task_links', 'remark': 'remark_links'}
OWNER_COLUMNS = {'task': 'task_id', 'remark': 'remark_id'}
# Таблица, колонка проекта и колонка комплекта для каждого вида записи.
KIND_SOURCES = {
    'work': ('workspace_entries', 'project_id', None),
    'document': ('acts', 'project_id', 'package_set_id'),
    'scheme': ('schemes', 'project_id', 'package_set_id'),
    'specification': ('resources', 'project_id', None),
    'incoming': ('supplies', 'project_id', None),
    'fact': ('work_facts', 'project_id', None),
}


def _optional_id(value, label):
    if value in (None, '', 0, '0'):
        return None
    if type(value) is not int or value <= 0:
        raise ValueError(f'{label}: требуется положительный целый идентификатор')
    return value


def _date(value):
    text = str(value or '').strip()
    return text.replace('-', '.') if text else ''


def _quantity(value):
    if value is None:
        return ''
    number = float(value)
    return str(int(number)) if number.is_integer() else f'{number:g}'


def _person(position, short_fio):
    return ' '.join(part for part in (position, short_fio) if part)


def _label(kind, row):
    if kind == 'work':
        responsible = _person(row['position'], row['short_fio']) or (row['responsible'] or '')
        tail = f' ({responsible})' if responsible else ''
        date = _date(row['entry_date'])
        return f'{date} - {row["title"]}{tail}'.lstrip(' -')
    if kind == 'document':
        return f'{row["act_num"]} «{row["form_name"] or row["act_type"]}»'
    if kind == 'scheme':
        return f'{row["num"]} «{row["name"]}»'
    if kind == 'specification':
        quantity = _quantity(row['qty_proj'])
        tail = f'{quantity} {row["unit"]}'.strip()
        return f'{row["name"]} - {tail}' if tail else row['name']
    if kind in ('incoming', 'fact'):
        date = _date(row['fact_date'])
        resource = row['resource_name'] or ''
        return f'{date} - {resource}'.strip(' -')
    raise ValueError('Неизвестный вид привязки')


def _query(connection, kind, *, project_id=None, package_set_id=None, ids=None):
    alias = {'work': 'e', 'document': 'a', 'scheme': 's', 'specification': 'r',
             'incoming': 's', 'fact': 'f'}[kind]
    if kind == 'work':
        sql = '''SELECT e.id, e.entry_date, e.title, e.responsible, e.project_id,
                        s.position, s.short_fio
                 FROM workspace_entries e
                 LEFT JOIN signatories s ON s.id=e.responsible_id
                 WHERE e.kind='work' '''
        params = []
    elif kind == 'document':
        sql = '''SELECT a.id, a.project_id, a.package_set_id, a.act_num, a.act_type,
                        dt.name AS form_name
                 FROM acts a LEFT JOIN document_types dt ON dt.code=a.act_type
                 WHERE 1=1 '''
        params = []
    elif kind == 'scheme':
        sql = '''SELECT s.id, s.project_id, s.package_set_id, s.num, s.name
                 FROM schemes s WHERE 1=1 '''
        params = []
    elif kind == 'specification':
        sql = '''SELECT r.id, r.project_id, r.name, r.qty_proj, r.unit
                 FROM resources r WHERE 1=1 '''
        params = []
    elif kind == 'incoming':
        sql = '''SELECT s.id, s.project_id, COALESCE(s.supply_date,'') AS fact_date,
                        COALESCE(r.name,'') AS resource_name
                 FROM supplies s JOIN resources r ON r.id=s.resource_id WHERE 1=1 '''
        params = []
    elif kind == 'fact':
        sql = '''SELECT f.id, f.project_id, COALESCE(f.start_date,f.end_date,'') AS fact_date,
                        COALESCE(r.name,'') AS resource_name
                 FROM work_facts f JOIN resources r ON r.id=f.resource_id WHERE 1=1 '''
        params = []
    else:
        raise ValueError('Неизвестный вид привязки')
    table, project_column, package_column = KIND_SOURCES[kind]
    if project_id is not None:
        sql += f' AND {alias}.{project_column}=?'
        params.append(project_id)
    if package_set_id is not None and package_column:
        if package_set_id == 0:
            sql += f' AND {alias}.{package_column} IS NULL'
        else:
            sql += f' AND {alias}.{package_column}=?'
            params.append(package_set_id)
    if ids is not None:
        if not ids:
            return []
        sql += f' AND {alias}.id IN ({",".join("?" for _ in ids)})'
        params.extend(ids)
    sql += f' ORDER BY {alias}.id'
    return [(row['id'], _label(kind, row)) for row in connection.execute(sql, params)]


def options(connection, kind, project_id, package_set_id=None):
    """Строки выбора вида с готовой подписью."""
    if kind not in KIND_LABELS:
        raise ValueError('Неизвестный вид привязки')
    return [{'id': record_id, 'label': label}
            for record_id, label in _query(connection, kind, project_id=project_id,
                                           package_set_id=package_set_id)]


def package_sets(connection, project_id):
    return [dict(row) for row in connection.execute(
        'SELECT id, name, is_active FROM package_sets WHERE project_id=? ORDER BY is_active DESC, id',
        (project_id,))]


def _record_scope(connection, kind, record_id):
    table, project_column, package_column = KIND_SOURCES[kind]
    columns = f'{project_column}, {package_column}' if package_column else f'{project_column}, NULL'
    row = connection.execute(f'SELECT {columns} FROM {table} WHERE id=?', (record_id,)).fetchone()
    if row is None:
        raise ValueError('Выбранная запись не найдена')
    return row[0], row[1]


def resolve_scope(connection, values):
    """Проверяет объект, раздел, комплект и связи; выводит недостающие уровни."""
    object_id = _optional_id(values.get('object_id'), 'Объект')
    project_id = _optional_id(values.get('project_id'), 'Раздел')
    package_set_id = _optional_id(values.get('package_set_id'), 'Комплект')
    links = values.get('links') or []
    if not isinstance(links, list) or len(links) > 500:
        raise ValueError('Связи: ожидается список до 500 записей')
    if object_id is not None and not connection.execute('SELECT 1 FROM objects WHERE id=?', (object_id,)).fetchone():
        raise ValueError('Объект не найден')
    if project_id is not None:
        project = connection.execute('SELECT object_id FROM projects WHERE id=?', (project_id,)).fetchone()
        if project is None:
            raise ValueError('Раздел не найден')
        if object_id is not None and project[0] != object_id:
            raise ValueError('Раздел относится к другому объекту')
        object_id = project[0]
    if package_set_id is not None:
        row = connection.execute('SELECT project_id FROM package_sets WHERE id=?', (package_set_id,)).fetchone()
        if row is None:
            raise ValueError('Комплект не найден')
        if project_id is not None and row[0] != project_id:
            raise ValueError('Комплект относится к другому разделу')
        if project_id is None:
            project_id = row[0]
            project = connection.execute('SELECT object_id FROM projects WHERE id=?', (project_id,)).fetchone()
            object_id = project[0]
    normalized = []
    for item in links:
        if not isinstance(item, dict):
            raise ValueError('Связи: ожидается объект с видом и записью')
        kind = item.get('kind')
        if kind not in KIND_LABELS:
            raise ValueError('Неизвестный вид привязки')
        record_id = _optional_id(item.get('record_id'), 'Запись')
        if record_id is None:
            raise ValueError('Запись: требуется идентификатор')
        if project_id is None:
            raise ValueError('Для привязки выберите раздел')
        record_project, record_package = _record_scope(connection, kind, record_id)
        if record_project != project_id:
            raise ValueError('Выбранная запись относится к другому разделу')
        if kind in PACKAGE_KINDS and package_set_id is not None and record_package != package_set_id:
            raise ValueError('Выбранная запись относится к другому комплекту')
        normalized.append({'kind': kind, 'record_id': record_id})
    if links and object_id is None:
        raise ValueError('Для привязки выберите объект')
    return {'object_id': object_id, 'project_id': project_id,
            'package_set_id': package_set_id, 'links': normalized}


def stored_links(connection, owner, owner_id):
    table, column = LINK_TABLES[owner], OWNER_COLUMNS[owner]
    rows = list(connection.execute(
        f'SELECT kind, record_id FROM {table} WHERE {column}=? ORDER BY kind, record_id', (owner_id,)))
    if not rows:
        return []
    result = []
    for kind, record_id in rows:
        labels = _query(connection, kind, ids=[record_id])
        result.append({'kind': kind, 'kind_label': KIND_LABELS[kind], 'record_id': record_id,
                       'label': labels[0][1] if labels else 'Запись удалена'})
    return result


def links_map(connection, owner, owner_ids):
    """Подписи связей для списка карточек без запроса на каждую строку."""
    identifiers = [int(value) for value in owner_ids if type(value) is int]
    if not identifiers:
        return {}
    table, column = LINK_TABLES[owner], OWNER_COLUMNS[owner]
    placeholders = ','.join('?' for _ in identifiers)
    rows = list(connection.execute(
        f'SELECT {column} AS owner_id, kind, record_id FROM {table} '
        f'WHERE {column} IN ({placeholders}) ORDER BY kind, record_id', identifiers))
    by_kind = {}
    for row in rows:
        by_kind.setdefault(row['kind'], []).append(row['record_id'])
    labels = {}
    for kind, ids in by_kind.items():
        for record_id, label in _query(connection, kind, ids=ids):
            labels[(kind, record_id)] = label
    result = {}
    for row in rows:
        result.setdefault(row['owner_id'], []).append({
            'kind': row['kind'], 'kind_label': KIND_LABELS[row['kind']],
            'record_id': row['record_id'],
            'label': labels.get((row['kind'], row['record_id']), 'Запись удалена'),
        })
    return result


def replace_links(connection, owner, owner_id, links):
    table, column = LINK_TABLES[owner], OWNER_COLUMNS[owner]
    connection.execute(f'DELETE FROM {table} WHERE {column}=?', (owner_id,))
    for item in links:
        connection.execute(f'INSERT INTO {table} ({column}, kind, record_id) VALUES (?, ?, ?)',
                           (owner_id, item['kind'], item['record_id']))
