"""Файлы рабочего пространства. Единое дерево storage: папки объектов по ID,
разделов по «Обозначению раздела», внутри — привычные папки. Таблица files
остаётся реестром (имя, хеш, связи); физический путь хранится в files.path.
"""
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from .archive import digest
from .paths import database_workspace


def _database(c):
    return Path(c.execute('PRAGMA database_list').fetchone()[2])


def workspace_of(c):
    """Рабочая папка БД; для предпросмотра — с учётом исходной БД."""
    origin = getattr(c, 'preview_origin', None)
    return database_workspace(origin or _database(c))


def directory(c):
    """Устаревший плоский каталог storage (базы до объединения дерева)."""
    return database_workspace(_database(c)) / 'storage'


def stored_file(c, row):
    """Физический путь записи files; без path — прежний плоский storage."""
    rel = row['path'] if 'path' in row.keys() else None
    if rel:
        roots = [database_workspace(_database(c))]
        origin = getattr(c, 'preview_origin', None)
        if origin:
            roots.append(database_workspace(Path(origin)))
        for root in roots:
            candidate = root / rel
            if candidate.is_file():
                return candidate
        return roots[0] / rel
    return directory(c) / row['id']


def store_attachment(c, project_id, item, source):
    """Рабочая копия оригинала в дереве раздела; папка — по типу оригинала."""
    from .archive import publish_project_file
    return publish_project_file(c, attachment_id=item['id'], project_id=project_id,
                                archive_root=_database(c).parent / 'archive', source=source)


def place_signed_file(c, project_id, attachment_id, archive_root):
    """Подписанный документ — единственная копия в папке «Сканы» раздела."""
    from .archive import publish_project_file
    row = c.execute('SELECT path FROM project_files WHERE project_id=? AND attachment_id=?',
                    (project_id, attachment_id)).fetchone()
    relative = publish_project_file(c, attachment_id=attachment_id, project_id=project_id,
                                    archive_root=archive_root, group='03_Акты/Сканы')
    if row and row['path'] != relative:
        # Прежняя копия удаляется только в собственном рабочем пространстве
        # соединения: тень предпросмотра не трогает файлы исходной БД.
        old = database_workspace(_database(c)) / row['path']
        sha = c.execute('SELECT sha256 FROM attachments WHERE id=?', (attachment_id,)).fetchone()[0]
        # Редактированная пользователем копия остаётся для ручной проверки.
        if old.is_file() and digest(old) == sha:
            old.unlink(missing_ok=True)
            c.execute('DELETE FROM project_files WHERE project_id=? AND attachment_id=? AND path=?',
                      (project_id, attachment_id, row['path']))
    return relative


def publish_stored(c, release_id, title, *, selected=True):
    """Публикует выпуск из staging в дерево раздела; черновики — «Черновики»,
    окончательные версии — «Сканы». Прежний путь выпуска заменяется."""
    from .releases import release_row, actual_path, stored_path, select_release, release_folder
    from .layout import project_directory, path_component, check_path
    from .paths import document_root
    r = release_row(c, release_id)
    staging = actual_path(c, r['path'])
    if not staging.is_file():
        raise ValueError('Файл выпуска отсутствует')
    # Публикация пишет в собственное рабочее пространство соединения:
    # тень предпросмотра не трогает файлы исходной БД.
    workspace = database_workspace(_database(c))
    folder = project_directory(c, r['project_id'], document_root(workspace)) / release_folder(c, r)
    folder.mkdir(parents=True, exist_ok=True)
    name = path_component(title) + '.' + r['kind']
    target = folder / name
    # Файлы других выпусков не затираем; коллизию различаем номером выпуска.
    for row in c.execute('SELECT path FROM releases WHERE project_id=? AND id<>?', (r['project_id'], release_id)):
        if actual_path(c, row['path']).name.casefold() == target.name.casefold():
            target = target.with_name(path_component(title + ' — выпуск ' + str(release_id)) + '.' + r['kind'])
            break
    check_path(target)
    created = False
    if target.exists():
        if not target.is_file() or digest(target) != digest(staging):
            raise ValueError('В папке уже есть другой файл с этим именем; он не заменён')
    else:
        handle, temp_name = tempfile.mkstemp(prefix='.itd-publish-', dir=folder)
        os.close(handle)
        temp = Path(temp_name)
        try:
            shutil.copyfile(staging, temp)
            if digest(temp) != digest(staging):
                raise ValueError('Файл изменился при публикации')
            try:
                os.link(temp, target)
            except FileExistsError:
                if target.is_symlink() or not target.is_file() or digest(target) != digest(staging):
                    raise ValueError('Файл с этим именем появился при публикации; он не заменён')
        finally:
            temp.unlink(missing_ok=True)
        created = True
    relative = stored_path(c, target)
    c.execute('UPDATE releases SET path=? WHERE id=?', (relative, release_id))
    if r['generated_id']:
        c.execute('UPDATE generated_documents SET output_path=? WHERE id=?', (str(target), r['generated_id']))
    row = c.execute('SELECT id FROM files WHERE release_id=?', (release_id,)).fetchone()
    if row:
        c.execute('UPDATE files SET path=?,name=?,sha256=? WHERE id=?',
                  (relative, name, digest(target), row[0]))
        identity = row[0]
    else:
        identity = uuid.uuid4().hex
        c.execute('INSERT INTO files(id,project_id,name,sha256,release_id,act_id,path) VALUES(?,?,?,?,?,?,?)',
                  (identity, r['project_id'], name, digest(target), release_id, r['act_id'], relative))
        if created and hasattr(c, 'new_storage_files'):
            c.new_storage_files.append((identity, target))
    if selected:
        select_release(c, release_id)
    c.commit()
    if target != staging:
        staging.unlink(missing_ok=True)
    return {'release_id': release_id, 'output': str(target), 'selected': selected}


def import_existing(c):
    """Перенос сохранённых байтов при обновлении: копии оригиналов в дерево.

    Выпуски не трогаем: их пути уже зарегистрированы в releases.path.
    """
    from .archive import publish_project_file
    archive = _database(c).parent / 'archive'
    for row in c.execute("""SELECT a.id, a.sha256, p.project_id FROM project_attachments p
            JOIN attachments a ON a.id=p.attachment_id
            LEFT JOIN project_files f ON f.attachment_id=a.id AND f.project_id=p.project_id
            WHERE f.project_id IS NULL""").fetchall():
        try:
            publish_project_file(c, attachment_id=row['id'], project_id=row['project_id'],
                                 archive_root=archive)
        except ValueError:
            continue


def cleanup_removed(c):
    from .paths import document_root, previous_itd_roots
    workspace = database_workspace(_database(c))
    roots = (document_root(workspace), workspace/'ИТД', workspace/'storage',
             *previous_itd_roots.get(), _database(c).parent/'archive')
    for row in c.execute('SELECT * FROM removed_storage_files').fetchall():
        rel = row['path'] if 'path' in row.keys() else None
        if rel:
            target = Path(rel)
            if not target.is_absolute():
                target = workspace / target
            if not any(target.is_relative_to(root) for root in roots):
                raise ValueError('Некорректный путь удалённого файла')
        elif re.fullmatch('[0-9a-f]{32}', row['id']):
            target = directory(c) / row['id']
        else:
            raise ValueError('Повреждён идентификатор файла storage')
        if target.parent.is_symlink():
            raise ValueError('Ссылка вместо каталога storage')
        if target.exists():
            if target.is_symlink() or digest(target) != row['sha256']:
                continue
            target.unlink(missing_ok=True)
        c.execute('DELETE FROM removed_storage_files WHERE id=?', (row['id'],))
    c.commit()