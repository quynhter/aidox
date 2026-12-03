"""Каталог для явного выбора формы; регистрация только при создании документа."""
import json

from .acts import register_form
from .field_ui import describe_fields
from .form_data import catalog, catalog_fields
from .form_defaults import apply_form_defaults
from .template_library import by_code, get as catalog_template, render_fields, templates as library_templates


def sync_catalog_templates(c):
    '''Регистрирует все шаблоны каталога в document_types/document_templates.'''
    from .template_library import render_fields, templates as library_templates
    added = 0
    for entry in library_templates():
        code = entry['code']
        if c.execute('SELECT 1 FROM document_types WHERE code=?', (code,)).fetchone():
            continue
        register_form(c, code=code, name=entry['title'],
                      fields=render_fields(entry['filename']),
                      form_group=entry.get('form_group', 'act'))
        c.execute('''INSERT INTO document_templates(code,form_set,original_name)
            VALUES(?,?,?) ON CONFLICT(code) DO UPDATE SET
            form_set=excluded.form_set,original_name=excluded.original_name''',
                  (code, entry['group'], entry['filename']))
        added += 1
    return added


def connect_template(c, filename):
    '''Регистрирует форму из templates.json в document_types/document_templates.'''
    entry = catalog_template(filename)
    if entry is None:
        raise ValueError('Шаблон отсутствует в каталоге')
    code = entry['code']
    if c.execute('SELECT 1 FROM document_types WHERE code=?', (code,)).fetchone():
        raise ValueError('Форма уже зарегистрирована; существующие настройки сохранены')
    register_form(c, code=code, name=entry['title'],
                  fields=render_fields(filename), form_group=entry.get('form_group', 'act'))
    c.execute('''INSERT INTO document_templates(code,form_set,original_name)
        VALUES(?,?,?) ON CONFLICT(code) DO UPDATE SET
        form_set=excluded.form_set,original_name=excluded.original_name''',
              (code, entry['group'], filename))
    return {'code': code}


def connect_form(c, code):
    if c.execute('SELECT 1 FROM document_types WHERE code=?', (code,)).fetchone():
        raise ValueError('Форма уже зарегистрирована; существующие настройки сохранены')
    item = next((f for f in catalog() if f['code'] == code), None)
    if item is None:
        entry = by_code(code)
        if entry is None:
            raise ValueError('Форма отсутствует в каталоге')
        return connect_template(c, entry['filename'])
    register_form(c, code=code, name=item['name'], form_group=item['group'], fields=catalog_fields(item))
    return {'code': code}


def available_forms(c, project_id):
    from .document_guidance import guidance_for
    project = c.execute('SELECT form_set FROM projects WHERE id=?', (project_id,)).fetchone()
    if project is None:
        raise ValueError('Раздел не найден')
    registered = {r['code']: dict(r) for r in c.execute('SELECT * FROM document_types ORDER BY name')}
    result = []
    for item in catalog():
        if item['code'] == 'И_1_13_07_18' and by_code('И_1.13-07_18'):
            continue
        form_set = item.get('form_set', '')
        selected = bool(project['form_set'] and form_set == project['form_set'])
        additional = form_set == 'Приказ Минстроя №344_пр'
        existing = registered.pop(item['code'], None)
        form = {**existing, 'fields': json.loads(existing['fields'])} if existing else {
            'code': item['code'], 'name': item['name'], 'form_group': item['group'], 'fields': catalog_fields(item)}
        result.append({**form, 'registered': bool(existing), 'form_set': form_set,
                       'guidance': guidance_for(item['code']),
                       'choice_group': 'Комплект раздела' if selected else 'Дополнительные акты Минстроя' if additional else 'Ранее подключённые формы' if existing else 'Другие комплекты форм'})
    custom = {r['code']:r for r in c.execute('SELECT * FROM document_templates')}
    result.extend({**r, 'form_set':custom[r['code']]['form_set'] if r['code'] in custom else '', 'fields': json.loads(r['fields']), 'registered': True,
                   'choice_group': ('Комплект раздела' if r['code'] in custom and custom[r['code']]['form_set']==project['form_set']
                                    else 'Ранее подключённые формы')} for r in registered.values() if r['code'] not in custom or not custom[r['code']]['deleted'])
    known = {form['code'] for form in result}
    for entry in library_templates():
        if entry['code'] in known:
            continue
        form_set = entry['group']
        selected = bool(project['form_set'] and
                        form_set.replace('/', '_') == project['form_set'].replace('/', '_'))
        form = {'code': entry['code'], 'name': entry['title'], 'form_group': entry.get('form_group', 'act'),
                'fields': render_fields(entry['filename']), 'registered': False, 'form_set': form_set,
                'guidance': guidance_for(entry['code']),
                'choice_group': 'Комплект раздела' if selected else 'Другие комплекты форм'}
        result.append(form)
    for form in result:
        if form.get('registered'):
            form['fields']=apply_form_defaults(form['code'],form['fields'])
        form['ui_fields'] = describe_fields(form['fields'])
    return result


def ensure_act_form(c, project_id, code):
    if c.execute('SELECT 1 FROM document_templates WHERE code=? AND deleted=1',(code,)).fetchone():
        raise ValueError('Шаблон удалён из каталога')
    # Наличие регистрации означает, что индивидуальные настройки уже согласованы.
    if c.execute('SELECT 1 FROM document_types WHERE code=?', (code,)).fetchone():
        return
    if not any(f['code'] == code for f in available_forms(c, project_id)):
        raise ValueError('Выберите форму из каталога документов')
    connect_form(c, code)
