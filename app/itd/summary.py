"""Сводка обзора: показатели замечаний, задач и комплектов одним чтением."""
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
        requirements = data['requirements']
        if not requirements:
            totals['not_ready'] += 1
            continue
        required = [item for item in requirements if item['is_required']]
        ready = all(item['state_value'] in ('complete', 'not_applicable') for item in required)
        if not ready:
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
