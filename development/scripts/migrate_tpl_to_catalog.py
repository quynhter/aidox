"""Переносит регистрации TPL_* в шифры каталога templates.json.

Берёт активные регистрации `document_templates` с кодом `TPL_*`, находит
соответствующий шаблон каталога по правилу имён книги «Формы ИД»
(см. `migrate_db_templates.excel_code`), переводит ссылки актов на шифр
каталога, помечает старые регистрации удалёнными и переносит файлы
`TPL_*.docx` в архив `development/archive/old-tpl`. Идентичные копии, уже
имеющиеся в архиве, удаляются из каталога шаблонов без дублирования.

БД меняется только явно указанным `--db`; перед изменением создаётся
резервная копия по образцу `db/itd.db.before-catalog-*`. Скрипт идемпотентен:
повторный запуск ничего не меняет.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'development' / 'scripts'))
from migrate_db_templates import excel_code  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def replace_code_in_json(value: str, old: str, new: str) -> str | None:
    """Заменяет шифр шаблона в _template_context.document.code."""
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        return None
    context = data.get('_template_context') if isinstance(data, dict) else None
    document = context.get('document') if isinstance(context, dict) else None
    if isinstance(document, dict) and document.get('code') == old:
        document['code'] = new
        return json.dumps(data, ensure_ascii=False)
    return None


def migrate(database: Path, templates: Path, archive: Path, *, apply: bool) -> int:
    catalog = json.loads((templates / 'templates.json').read_text(encoding='utf-8'))
    library = {entry['code']: entry for entry in catalog['templates']}
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            '''SELECT t.code, t.original_name, t.form_set, d.name
            FROM document_templates t JOIN document_types d USING(code)
            WHERE t.code LIKE 'TPL_%' AND t.deleted=0''').fetchall()
        if not rows:
            print('Активных регистраций TPL_* нет — миграция не требуется.')
            return 0
        mapping = {}
        for row in rows:
            target = excel_code(row['original_name'], row['form_set'])
            entry = library.get(target)
            if entry is None:
                raise SystemExit(f'Шаблон каталога не найден для {row["code"]} ({row["original_name"]}): {target}')
            if not (templates / entry['filename']).is_file():
                raise SystemExit(f'Файл каталога отсутствует: {entry["filename"]}')
            if not connection.execute('SELECT 1 FROM document_types WHERE code=?', (target,)).fetchone():
                raise SystemExit(f'Шифр каталога не зарегистрирован в БД: {target}. Сначала синхронизируйте каталог.')
            mapping[row['code']] = target
        print(f'Регистраций TPL_* к переносу: {len(mapping)}')
        for old, new in sorted(mapping.items()):
            print(f'  {old} -> {new}')

        acts = connection.execute(
            'SELECT count(*) FROM acts WHERE act_type IN (%s)' %
            ','.join('?' * len(mapping)), list(mapping)).fetchone()[0]
        print(f'Ссылок в acts.act_type: {acts}')
        requirements = connection.execute(
            'SELECT count(*) FROM package_requirements WHERE act_type IN (%s)' %
            ','.join('?' * len(mapping)), list(mapping)).fetchone()[0]
        print(f'Ссылок в package_requirements.act_type: {requirements}')

        # Файлы: перенос в архив либо удаление идентичной копии.
        archive.mkdir(parents=True, exist_ok=True)
        moved = removed = 0
        for path in sorted(templates.glob('TPL_*.docx')):
            stored = archive / path.name
            if stored.exists():
                if sha256(stored) != sha256(path):
                    raise SystemExit(f'В архиве уже есть отличный файл {path.name}; остановитесь и разберитесь вручную.')
                removed += 1
                if apply:
                    path.unlink()
            else:
                moved += 1
                if apply:
                    shutil.move(str(path), str(stored))
        print(f'Файлы TPL_*: перенесено в архив {moved}, удалено идентичных копий {removed}')

        if not apply:
            print('Режим предпросмотра (--apply не задан): БД и файлы не изменены.')
            return 0

        backup = database.with_name(database.name + '.before-tpl-migration-' +
                                  datetime.now().strftime('%Y%m%d-%H%M%S'))
        shutil.copy2(database, backup)
        print(f'Резервная копия БД: {backup}')
        connection.execute('BEGIN IMMEDIATE')
        for old, new in mapping.items():
            connection.execute('UPDATE acts SET act_type=? WHERE act_type=?', (new, old))
            connection.execute('UPDATE package_requirements SET act_type=? WHERE act_type=?', (new, old))
            connection.execute('UPDATE document_templates SET deleted=1 WHERE code=?', (old,))
            for table, column in (('document_versions', 'snapshot_json'),
                                  ('generated_documents', 'context_json')):
                for (value,) in connection.execute(
                        f'SELECT {column} FROM {table} WHERE instr({column}, ?) > 0', ('TPL_',)):
                    updated = replace_code_in_json(value, old, new)
                    if updated is not None:
                        connection.execute(f'UPDATE {table} SET {column}=? WHERE {column}=?',
                                           (updated, value))
        connection.commit()
        left = connection.execute(
            "SELECT count(*) FROM document_templates WHERE code LIKE 'TPL_%' AND deleted=0").fetchone()[0]
        act_types = connection.execute(
            "SELECT count(*) FROM acts WHERE act_type LIKE 'TPL_%'").fetchone()[0]
        print(f'Готово: активных TPL-регистраций осталось {left}, актов с TPL-шифром {act_types}.')
        if left or act_types:
            raise SystemExit('Миграция завершилась с остаточными ссылками; проверьте БД.')
        return 0
    finally:
        connection.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--db', required=True, help='путь к деловой БД (меняется только она)')
    parser.add_argument('--templates', default=str(ROOT / 'app' / 'templates'),
                        help='каталог шаблонов (по умолчанию app/templates)')
    parser.add_argument('--archive', default=str(ROOT / 'development' / 'archive' / 'old-tpl'),
                        help='архив старых файлов (по умолчанию development/archive/old-tpl)')
    parser.add_argument('--apply', action='store_true', help='выполнить миграцию (иначе только предпросмотр)')
    args = parser.parse_args()
    return migrate(Path(args.db).resolve(), Path(args.templates).resolve(),
                   Path(args.archive).resolve(), apply=args.apply)


if __name__ == '__main__':
    raise SystemExit(main())