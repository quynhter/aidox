"""Одноразовый перенос деловых данных в единое дерево storage/.

Старое: дерево `<проект>/ИТД/<объект~хеш>/<раздел>/…` и плоский
`storage/<uuid>` (таблица files). Новое: `<проект>/storage/<ID объекта>/
<обозначение раздела>/…` — папки объектов по ID, разделов по обозначению,
внутри привычные папки; «Выдача» переименовывается в «Сканы», документы
качества раскладываются по «05_Сертификаты и паспорта», приказы — по
«02_Приказы»; имена файлов восстанавливаются из original_name (без вставок
~хеш~).

Запуск только при остановленном веб-сервере этой БД:

    PYTHONPATH=app development/.venv/bin/python \
        development/scripts/migrate_storage_unification.py --db db/itd.db --apply

Без --apply печатается план и ничего не меняется. С --apply сначала создаётся
бэкап БД в db/backups/, затем перенос файлов и обновление путей в БД, затем
проверка целостности; старая папка ИТД удаляется, только если в ней не
осталось файлов. Пути в БД записываются относительно рабочей папки БД.
Скрипт повторный запуск переносит без изменений (идемпотентен).
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'app'))

from itd.db import connect, initialize  # noqa: E402
from itd.layout import project_directory, path_component, type_folder, check_path  # noqa: E402
from itd.paths import database_workspace  # noqa: E402
from itd.archive import digest, file_type  # noqa: E402
from itd.releases import release_folder  # noqa: E402

OLD_ROOT_NAME = 'ИТД'
KEEP_FOLDERS = ('01_Реестр', '02_Приказы', '03_Акты', '04_Ведомости',
                '05_Сертификаты и паспорта', '06_РД', '07_Схемы')
RENAME_FOLDERS = {'Выдача': 'Сканы', 'Рабочая документация': '06_РД'}


def clean_name(attachment, folder):
    """Имя файла из original_name в пределах переносимой длины пути."""
    budget = min(180, 239 - len(str(folder).encode('utf-16-le')) // 2)
    if budget < 24:
        raise ValueError('Слишком длинный путь: ' + str(folder))
    return path_component(attachment['original_name'], preserve_end=True, max_bytes=budget)


def unique_target(folder, name, sha):
    """Цель без коллизий: чужое содержимое под тем же именем получает хеш."""
    target = folder / name
    if target.exists() and (not target.is_file() or digest(target) != sha):
        stem, suffix = os.path.splitext(name)
        target = folder / path_component(stem + ' [' + sha[:12] + ']' + suffix, preserve_end=True)
    return target


def main():
    parser = argparse.ArgumentParser(description='Перенос в единое дерево storage')
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--accounts', type=Path, help='БД аккаунтов (document_roots)')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    database = args.db.resolve()
    workspace = database_workspace(database)
    old_root = workspace / OLD_ROOT_NAME
    storage = workspace / 'storage'
    moves, renames, db_updates, notes = [], [], [], []

    initialize(database)
    with connect(database, transaction=False) as c:
        projects = {row['id']: dict(row) for row in
                    c.execute('SELECT p.id, p.section_code, p.object_id FROM projects p')}
        attachments = {row['id']: dict(row) for row in c.execute('SELECT * FROM attachments')}
        project_files = [dict(row) for row in c.execute('SELECT * FROM project_files')]
        files_rows = [dict(row) for row in c.execute('SELECT * FROM files')]
        releases = {row['id']: dict(row) for row in c.execute('SELECT * FROM releases')}

    def section_plan(project_id):
        project = projects[project_id]
        return storage / str(project['object_id']) / path_component(project['section_code'])

    # 1. Старое дерево: каталоги разделов по служебным маркерам.
    old_sections = {}
    if old_root.is_dir():
        for object_dir in sorted(p for p in old_root.iterdir() if p.is_dir()):
            marker = object_dir / '.itd-object.json'
            if not marker.is_file():
                notes.append(f'Без маркера объекта пропущен: {object_dir.name}')
                continue
            object_id = json.loads(marker.read_text(encoding='utf-8'))['object_id']
            for section_dir in sorted(p for p in object_dir.iterdir() if p.is_dir()):
                marker = section_dir / '.itd-project.json'
                if not marker.is_file():
                    notes.append(f'Без маркера раздела пропущен: {section_dir}')
                    continue
                project_id = json.loads(marker.read_text(encoding='utf-8'))['project_id']
                if project_id not in projects:
                    notes.append(f'Раздел БД не найден, пропущен: {section_dir}')
                    continue
                old_sections[project_id] = (object_dir, section_dir, object_id)

    def add_move(source, target):
        if str(source) == str(target):
            return
        moves.append((source, target))

    # 2. Групповые папки разделов целиком (кроме «Исходных файлов»: их
    #    файлы раскладываются по типу отдельно). «Выдача» → «Сканы»,
    #    «Рабочая документация» сливается в «06_РД».
    for project_id, (object_dir, section_dir, _object_id) in sorted(old_sections.items()):
        target_root = section_plan(project_id)
        for child in sorted(section_dir.iterdir()):
            if child.name.startswith('.') or child.name == 'Исходные файлы':
                continue
            if child.name == 'Рабочая документация':
                rd = target_root / '06_РД'
                for item in sorted(child.iterdir()):
                    add_move(item, rd / item.name)
                notes.append(f'Раздел {project_id}: «Рабочая документация» сливается в «06_РД»')
                continue
            add_move(child, target_root / child.name)
        if (section_dir / '03_Акты' / 'Выдача').is_dir():
            # Переименование после переноса всей папки «03_Акты».
            renames.append((target_root / '03_Акты' / 'Выдача', target_root / '03_Акты' / 'Сканы'))
            notes.append(f'Раздел {project_id}: «Выдача» переносится как «Сканы»')

    # 3. project_files: чистое имя и папка по типу; папки выпусков/сканов
    #    («03_Акты…», уже расставленные группы) сохраняются.
    for row in project_files:
        project_id = row['project_id']
        attachment = attachments.get(row['attachment_id'])
        if attachment is None:
            notes.append(f'Вложение {row["attachment_id"]} не найдено: {row["path"]}')
            continue
        old = Path(row['path'])
        source = workspace / old
        if project_id in old_sections and old.parts[0] == OLD_ROOT_NAME:
            # Путь старого дерева: ИТД/<объект>/<раздел>/<остальное>.
            rest = old.parts[3:]
        else:
            rest = old.parts
        if not rest:
            notes.append(f'Некорректный путь: {row["path"]}')
            continue
        folder_name = rest[0]
        if folder_name == 'Исходные файлы' or folder_name == 'Рабочая документация':
            folder_name = type_folder(file_type(attachment))
        elif folder_name not in KEEP_FOLDERS:
            folder_name = type_folder(file_type(attachment))
        folder = section_plan(project_id) / folder_name
        name = clean_name(attachment, folder)
        if len(rest) > 1 and rest[0] in KEEP_FOLDERS and rest[0] != 'Исходные файлы':
            # Внутри групповых папок имена тоже чистим.
            tail = Path(*rest[1:-1])
            folder = section_plan(project_id) / folder_name / tail
        target = unique_target(folder, name, attachment['sha256'])
        add_move(source, target)
        relative = str(target.relative_to(workspace))
        if relative != row['path']:
            db_updates.append(('UPDATE project_files SET path=? WHERE project_id=? AND path=?',
                               (relative, project_id, row['path'])))

    # 4. Плоский storage/<uuid>: выпуски и вложения читаемыми именами.
    with connect(database, transaction=False) as c:
        for row in files_rows:
            if row.get('path'):
                continue
            source = storage / row['id']
            if not source.is_file():
                notes.append(f'Файл storage отсутствует: {row["id"]}')
                continue
            if row['release_id'] and row['release_id'] in releases:
                release = releases[row['release_id']]
                folder = section_plan(release['project_id']) / release_folder(c, release)
                target = unique_target(folder, row['name'], row['sha256'])
                add_move(source, target)
                relative = str(target.relative_to(workspace))
                db_updates.append(('UPDATE files SET path=? WHERE id=?', (relative, row['id'])))
                db_updates.append(('UPDATE releases SET path=? WHERE id=?', (relative, row['release_id'])))
                if release.get('generated_id'):
                    db_updates.append(('UPDATE generated_documents SET output_path=? WHERE id=?',
                                       (str(target), release['generated_id'])))
            elif row['attachment_id'] and row['attachment_id'] in attachments:
                attachment = attachments[row['attachment_id']]
                folder = section_plan(row['project_id']) / type_folder(file_type(attachment))
                target = unique_target(folder, row['name'], row['sha256'])
                add_move(source, target)
                relative = str(target.relative_to(workspace))
                db_updates.append(('UPDATE files SET path=? WHERE id=?', (relative, row['id'])))
                exists = c.execute('SELECT path FROM project_files WHERE project_id=? AND attachment_id=?',
                                   (row['project_id'], row['attachment_id'])).fetchone()
                if exists:
                    if exists['path'] != relative:
                        db_updates.append(('UPDATE project_files SET path=? WHERE project_id=? AND attachment_id=?',
                                           (relative, row['project_id'], row['attachment_id'])))
                else:
                    db_updates.append(('INSERT INTO project_files(project_id,attachment_id,path) VALUES(?,?,?)',
                                       (row['project_id'], row['attachment_id'], relative)))
            else:
                notes.append(f'Файл без связи: {row["id"]}')

    # 5. Выпуски с путями в старом дереве — только обновление путей.
    for release in releases.values():
        old = release['path']
        if old.startswith(OLD_ROOT_NAME + '/'):
            project_id = release['project_id']
            parts = old.split('/')
            # ИТД/<объект>/<раздел>/… → storage/<ID объекта>/<раздел>/…
            new = 'storage/' + str(projects[project_id]['object_id']) + '/' + '/'.join(parts[2:])
            new = new.replace('/Выдача/', '/Сканы/')
            db_updates.append(('UPDATE releases SET path=? WHERE id=?', (new, release['id'])))
            if release.get('generated_id'):
                db_updates.append(('UPDATE generated_documents SET output_path=? WHERE id=?',
                                   (new, release['generated_id'])))
            notes.append(f'Выпуск {release["id"]}: {old} → {new}')

    # 6. План.
    print(f'Переносов файлов: {len(moves)}; переименований: {len(renames)}; обновлений БД: {len(db_updates)}')
    for source, target in moves:
        shown = lambda p: p.relative_to(workspace) if p.is_relative_to(workspace) else p
        print(f'  {shown(source)} → {shown(target)}')
    for source, target in renames:
        shown = lambda p: p.relative_to(workspace) if p.is_relative_to(workspace) else p
        print(f'  переименование: {shown(source)} → {shown(target)}')
    for note in notes:
        print('Заметка:', note)
    if not args.apply:
        print('Это план; повторите с --apply для выполнения.')
        return
    if not moves and not renames and not db_updates:
        print('Нечего переносить — данные уже в новом дереве.')
        return

    # 7. Бэкап, перенос файлов, обновление БД.
    backup_dir = database.parent / 'backups'
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f'before-storage-unification-{datetime.now():%Y%m%d-%H%M%S}.db'
    with sqlite3.connect(database) as src, sqlite3.connect(backup) as dst:
        src.backup(dst)
    for source, target in moves:
        if not source.exists():
            raise ValueError(f'Источник пропал перед переносом: {source}')
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if not target.is_file() or digest(target) != digest(source):
                raise ValueError(f'Назначение занято другим содержимым: {target}')
            source.unlink()
            continue
        os.replace(source, target)
    for source, target in renames:
        if source.is_dir() and not target.exists():
            os.rename(source, target)
        elif target.exists():
            raise ValueError(f'Переименование занято: {target}')
    with connect(database, transaction=False) as c:
        for statement, params in db_updates:
            c.execute(statement, params)
        c.commit()

    # 8. Проверка целостности.
    with connect(database, transaction=False) as c:
        for row in c.execute('SELECT pf.path, a.sha256 FROM project_files pf JOIN attachments a ON a.id=pf.attachment_id'):
            path = workspace / row['path']
            if not path.is_file() or digest(path) != row['sha256']:
                raise ValueError(f'Проверка не пройдена: {row["path"]}')
        for row in c.execute('SELECT id, path, sha256 FROM files WHERE path IS NOT NULL'):
            path = workspace / row['path']
            if not path.is_file() or digest(path) != row['sha256']:
                raise ValueError(f'Проверка files не пройдена: {row["id"]} → {row["path"]}')
        for row in c.execute('SELECT id, path FROM releases'):
            if not (workspace / row['path']).is_file():
                notes.append(f'Файл выпуска {row["id"]} отсутствует (путь сохранён): {row["path"]}')
    print('Проверка целостности пройдена.')

    # 9. Пустые остатки старого дерева и его удаление.
    if old_root.is_dir():
        for project_id, (_object_dir, section_dir, _oid) in old_sections.items():
            incoming = section_dir / 'Исходные файлы'
            if incoming.is_dir() and not any(incoming.iterdir()):
                incoming.rmdir()
        # Служебные маркеры не мешают удалению: новые создаёт layout.project_directory.
        leftovers = [p for p in old_root.rglob('*') if p.is_file() and not p.name.startswith('.')]
        if leftovers:
            print('В старой папке ИТД остались файлы — удаление отложено:')
            for path in leftovers[:20]:
                print('  ' + str(path))
        else:
            shutil.rmtree(old_root)
            print('Старая папка ИТД удалена (без деловых файлов).')

    # 10. Корень в настройках аккаунтов.
    if args.accounts:
        accounts = args.accounts.resolve()
        if accounts.is_file():
            with sqlite3.connect(accounts) as a:
                a.execute('UPDATE document_roots SET path=? WHERE database_path=?', (str(storage), str(database)))
            print('document_roots обновлён на', storage)

    for note in notes:
        print('Заметка:', note)
    print('Готово. Бэкап:', backup)


if __name__ == '__main__':
    main()