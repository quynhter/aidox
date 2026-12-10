"""Создание объекта, разделов и участников одним проверяемым предложением.

Операция доступна ассистенту и MCP через `preview-object-bootstrap` и
применяется только после повторной проверки снимка БД. Все ключи строк
(`key`, `org_key`, `section_key`) — временные идентификаторы внутри одного
предложения; в результат применения возвращаются фактические ID.
"""
from ..changes import log_event
from ..db import add_object, add_project, atomic_operation, calendar_date, required_text
from ..package_sets import ensure_default_set
from ..participants import add_organization, add_signatory, assign
from ..workspace import DOC_ROLES
from .context import actor_responsible


def _key(value, label):
    value = required_text(value, label)
    if len(value) > 100:
        raise ValueError(f'{label}: слишком длинный ключ')
    return value


def _unique(values, label):
    if len(values) != len(set(values)):
        raise ValueError(f'{label}: ключи строк должны быть уникальны')


def _role(value, label):
    value = required_text(value, label)
    if value not in DOC_ROLES:
        raise ValueError(f'{label}: неизвестная роль «{value}»')
    return value


@atomic_operation
def apply(c, ctx, actor, data):
    object_id = data.get('object_id')
    object_name = data.get('object_name')
    if (object_id is None) == (object_name is None):
        raise ValueError('Укажите либо object_id, либо object_name')
    if object_id is not None:
        if type(object_id) is not int or object_id < 1:
            raise ValueError('object_id: требуется положительный идентификатор')
        if not c.execute('SELECT 1 FROM objects WHERE id=?', (object_id,)).fetchone():
            raise ValueError('Объект не найден')
    else:
        object_name = required_text(object_name, 'наименование объекта')
        existing = c.execute('SELECT id FROM objects WHERE name=?', (object_name,)).fetchone()
        if existing:
            raise ValueError(f'Объект с таким наименованием уже существует: id {existing[0]}. '
                             'Передайте object_id, чтобы дополнить его.')
        object_id = add_object(c, object_name)

    sections = data.get('sections') or []
    organizations = data.get('organizations') or []
    signatories = data.get('signatories') or []
    assignments = data.get('assignments') or []
    if not any((sections, organizations, signatories, assignments)) and data.get('object_name') is None:
        raise ValueError('Нет изменений: добавьте разделы, участников или назначения')
    _unique([_key(item.get('key'), 'ключ раздела') for item in sections], 'Разделы')
    _unique([_key(item.get('key'), 'ключ организации') for item in organizations], 'Организации')
    _unique([_key(item.get('key'), 'ключ подписанта') for item in signatories], 'Подписанты')

    project_ids = {}
    used_codes = {row[0] for row in c.execute(
        'SELECT section_code FROM projects WHERE object_id=?', (object_id,))}
    for item in sections:
        key = _key(item.get('key'), 'ключ раздела')
        section_code = required_text(item.get('section_code'), 'обозначение раздела').upper()
        if section_code in used_codes:
            raise ValueError(f'Раздел {section_code} уже существует у объекта. '
                             'Используйте существующий раздел или другое обозначение.')
        used_codes.add(section_code)
        for field in ('smr_start', 'smr_end', 'pnr_start', 'pnr_end'):
            calendar_date(item.get(field))
        project_id = add_project(
            c, object_id=object_id, section_code=section_code,
            code=required_text(item.get('code'), 'шифр РД'),
            name=required_text(item.get('name'), 'наименование раздела'),
            city=item.get('city'), smr_start=item.get('smr_start'), smr_end=item.get('smr_end'),
            pnr_start=item.get('pnr_start'), pnr_end=item.get('pnr_end'),
        )
        ensure_default_set(c, project_id, actor_responsible(actor))
        project_ids[key] = project_id

    org_keys = {_key(item.get('key'), 'ключ организации'): item for item in organizations}
    org_ids = {}
    org_roles = set()
    for key, item in org_keys.items():
        full_name = required_text(item.get('full_name'), 'наименование организации')
        org_id = add_organization(
            c, full_name=full_name, short_name=item.get('short_name'), inn=item.get('inn'),
            ogrn=item.get('ogrn'), address=item.get('address'), phone=item.get('phone'),
            sro_info=item.get('sro_info'),
        )
        org_ids[key] = org_id
        for role in item.get('roles') or []:
            role = _role(role, 'роль организации')
            if role in org_roles:
                raise ValueError(f'Роль «{role}» назначена двум организациям. Оставьте одну.')
            org_roles.add(role)
            participant = c.execute('SELECT org_id FROM object_participants '
                                    'WHERE object_id=? AND role_key=?', (object_id, role)).fetchone()
            assigned = c.execute('SELECT org_id FROM organization_assignments '
                                 'WHERE object_id=? AND role_key=?', (object_id, role)).fetchone()
            for existing in (participant, assigned):
                if existing and existing[0] != org_id:
                    raise ValueError(f'Роль «{role}» уже назначена другой организации объекта')
            c.execute('INSERT OR IGNORE INTO object_participants(object_id,org_id,role_key) '
                      'VALUES(?,?,?)', (object_id, org_id, role))
            assign(c, entity='organization', entity_id=org_id, role_key=role, object_id=object_id)

    signer_keys = {_key(item.get('key'), 'ключ подписанта'): item for item in signatories}
    signer_ids = {}
    for key, item in signer_keys.items():
        org_key = item.get('org_key')
        org_id = item.get('org_id')
        if (org_key is None) == (org_id is None):
            raise ValueError('Подписант: укажите org_key или org_id, но не оба')
        if org_key is not None:
            org_id = org_ids.get(org_key)
            if org_id is None:
                raise ValueError(f'Подписант {key}: организация {org_key} отсутствует в предложении')
        elif type(org_id) is not int or not c.execute(
                'SELECT 1 FROM organizations WHERE id=?', (org_id,)).fetchone():
            raise ValueError(f'Подписант {key}: организация не найдена')
        signer_id = add_signatory(
            c, org_id=org_id, fio=required_text(item.get('fio'), 'ФИО подписанта'),
            position=required_text(item.get('position'), 'должность подписанта'),
            nrs_id=item.get('nrs_id'), order_doc=item.get('order_doc'),
            order_attachment_id=item.get('order_attachment_id'),
        )
        signer_ids[key] = signer_id
        for role in item.get('roles') or []:
            assign(c, entity='signatory', entity_id=signer_id, role_key=_role(role, 'роль подписанта'),
                   object_id=object_id, multiple=True)

    for item in assignments:
        entity = item.get('entity')
        key = item.get('key')
        role = _role(item.get('role'), 'роль назначения')
        scope = item.get('scope')
        if entity == 'organization':
            entity_id = org_ids.get(key)
        elif entity == 'signatory':
            entity_id = signer_ids.get(key)
        else:
            raise ValueError('Назначение: entity должен быть organization или signatory')
        if entity_id is None:
            raise ValueError(f'Назначение: строка {key} отсутствует в предложении')
        if scope == 'object':
            if item.get('section_key') is not None:
                raise ValueError('Назначение на объект не принимает section_key')
            assign(c, entity=entity, entity_id=entity_id, role_key=role, object_id=object_id,
                   multiple=entity == 'signatory')
        elif scope == 'project':
            project_id = project_ids.get(item.get('section_key'))
            if project_id is None:
                raise ValueError('Назначение на раздел: укажите section_key нового раздела')
            assign(c, entity=entity, entity_id=entity_id, role_key=role, project_id=project_id,
                   multiple=entity == 'signatory')
        else:
            raise ValueError('Назначение: scope должен быть object или project')

    log_event(c, 'object-bootstrap', entity='objects', entity_id=object_id,
              after={'sections': len(project_ids), 'organizations': len(org_ids),
                     'signatories': len(signer_ids), 'assignments': len(assignments)})
    return {'object_id': object_id,
            'projects': [{'key': key, 'id': value} for key, value in project_ids.items()],
            'organizations': [{'key': key, 'id': value} for key, value in org_ids.items()],
            'signatories': [{'key': key, 'id': value} for key, value in signer_ids.items()]}
