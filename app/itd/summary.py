"""Сводка обзора: показатели замечаний, задач и комплектов одним чтением.

Общая статистика (`statistics`) строит карточку готовности каждого объекта:
раздел даёт среднее процентов готовности своих комплектов, объект — среднее
процентов готовности своих разделов.
"""
from . import package_sets, tasks


def _remarks(connection, object_id):
    row = connection.execute(
        '''SELECT COUNT(*) AS total,
                  COALESCE(SUM(CASE WHEN s.closing=0 THEN 1 ELSE 0 END),0) AS open,
                  COALESCE(SUM(CASE WHEN s.closing=0 AND r.due_date IS NOT NULL
                       AND r.due_date < date('now','localtime') THEN 1 ELSE 0 END),0) AS overdue
           FROM remarks r JOIN remark_statuses s ON s.name=r.status
           WHERE r.object_id=?''', (object_id,)).fetchone()
    return {'open': row['open'], 'overdue': row['overdue']}


def _sets(connection, object_id):
    totals = {'total': 0, 'not_ready': 0, 'missing': 0}
    for row in connection.execute('SELECT id FROM projects WHERE object_id=?', (object_id,)):
        data = package_sets.matrix(connection, row['id'])
        if data['set'] is None:
            totals['missing'] += 1
            totals['not_ready'] += 1
            continue
        totals['total'] += 1
        # Готовность считается по единицам: обязательные требования и акты
        # вне перечня. Пустой перечень при наличии подписанного документа
        # даёт 100 %, а без документов — 0 %.
        if data['stats']['percent'] < 100:
            totals['not_ready'] += 1
    return totals


def overview(connection, object_id, user_id=None):
    if type(object_id) is not int or object_id <= 0:
        raise ValueError('Укажите объект для сводки')
    if not connection.execute('SELECT 1 FROM objects WHERE id=?', (object_id,)).fetchone():
        raise ValueError('Объект не найден')
    tasks_all = tasks.summary(connection, {'object_id': object_id})
    mine = tasks.summary(connection, {'object_id': object_id, 'scope': 'mine',
                                      'user_id': user_id})
    return {
        'object_id': object_id,
        'remarks': _remarks(connection, object_id),
        'tasks': {'active': tasks_all['active'], 'overdue': tasks_all['overdue'],
                  'review': tasks_all['review'], 'mine_active': mine['active'],
                  'mine_overdue': mine['overdue']},
        'sets': _sets(connection, object_id),
        'limitations': ['Сроки документов в модели не ведутся: карточка акта хранит дату '
                        'подписания, а не плановый срок сдачи.'],
    }


def statistics(connection):
    """Общая статистика обзора: готовность каждого объекта по его разделам.

    Готовность раздела — среднее арифметическое процентов готовности его
    комплектов; готовность объекта — среднее арифметическое процентов
    готовности его разделов. Раздел без комплектов и объект без разделов
    дают 0 %: считать нечего. Проценты возвращаются точными дробями,
    округление — на отображении.
    """
    objects = []
    for obj in connection.execute(
            'SELECT id, name, display_name FROM objects ORDER BY id').fetchall():
        sections = []
        for project in connection.execute(
                '''SELECT id, section_code, name FROM projects WHERE object_id=?
                   ORDER BY section_code COLLATE NOCASE, id''', (obj['id'],)).fetchall():
            sets = package_sets.list_sets(connection, project['id'])['sets']
            percents = [item['stats']['percent'] for item in sets]
            sections.append({'project_id': project['id'],
                             'section_code': project['section_code'],
                             'name': project['name'],
                             'sets_count': len(sets),
                             'percent': sum(percents) / len(percents) if percents else 0})
        objects.append({'object_id': obj['id'], 'name': obj['name'],
                        'display_name': obj['display_name'], 'sections': sections,
                        'percent': sum(item['percent'] for item in sections) / len(sections)
                        if sections else 0})
    return {'objects': objects}
