"""Скачивание бланков с id-prosto.ru в локальную папку.

Скрипт не меняет app/templates и рабочую БД: он складывает DOCX и manifest.json
в development/downloads/id-prosto. Использует публичные страницы сайта и
_next/data JSON; перед массовой загрузкой проверьте условия сайта.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path

from openpyxl import load_workbook

BASE = 'https://id-prosto.ru'
HEADERS = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}


def fetch(url: str, *, binary: bool = False):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read()
    return data if binary else data.decode('utf-8', 'replace')


def norm(value: str) -> str:
    return re.sub(r'[^а-яёa-z0-9]+', ' ', value.lower()).strip()


def load_excel(path: Path):
    book = load_workbook(path, data_only=True)
    documents = []
    for row in book['Документы'].iter_rows(min_row=2, values_only=True):
        if not row or not row[0]:
            continue
        documents.append({'form': str(row[0]).strip(), 'title': str(row[1]).strip(),
                          'number': str(row[2]).strip() if row[2] else '',
                          'code': str(row[3]).strip()})
    return documents


def form_slugs(html: str) -> list[str]:
    return sorted(set(re.findall(r'href="(/forms/[a-z0-9-]+)"', html)))


def document_slugs(html: str, form: str) -> list[str]:
    pattern = re.escape(form.rstrip('/') + '/') + r'([a-z0-9-]+)'
    return sorted(set(re.findall(pattern, html)))


def match_code(documents, form_name, title):
    forms = {d['form'] for d in documents}
    best_form = max(forms, key=lambda item: SequenceMatcher(None, norm(form_name), norm(item)).ratio())
    candidates = [d for d in documents if d['form'] == best_form]
    if not candidates:
        return None
    best, score = None, 0.0
    for document in candidates:
        ratio = SequenceMatcher(None, norm(title), norm(document['title'])).ratio()
        if ratio > score:
            best, score = document, ratio
    return best if score >= 0.75 else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--excel', required=True, type=Path)
    parser.add_argument('--out', type=Path, default=Path('development/downloads/id-prosto'))
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--delay', type=float, default=0.2)
    parser.add_argument('--only-missing', action='store_true')
    args = parser.parse_args()
    documents = load_excel(args.excel)
    listing = fetch(BASE + '/forms')
    build = re.search(r'"buildId":"([^"]+)"', listing)
    if not build:
        raise SystemExit('Не найден buildId сайта')
    build_id = build.group(1)
    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {}
    slugs = form_slugs(listing)
    if args.limit:
        slugs = slugs[:args.limit]
    downloaded = skipped = failed = 0
    for form in slugs:
        form_page = fetch(BASE + form)
        title = re.search(r'<h1[^>]*>(.*?)</h1>', form_page, re.S)
        form_name = re.sub(r'<[^>]+>', '', title.group(1)).strip() if title else form
        form_name = form_name.split(' - ')[0].strip()
        for doc_slug in document_slugs(form_page, form):
            key = f'{form}/{doc_slug}'
            if key in manifest:
                skipped += 1
                continue
            form_path = form.removeprefix('/forms')
            url = (f'{BASE}/_next/data/{build_id}/forms{form_path}/{doc_slug}.json'
                   f'?doc={form.split("/")[-1]}&form={doc_slug}')
            try:
                data = json.loads(fetch(url))
                params = data['pageProps']['form']['params']
                docx = params.get('downloadDocx')
                if not docx:
                    continue
                match = match_code(documents, form_name, params.get('name', ''))
                code = match['code'] if match else doc_slug
                target = args.out / form.strip('/') / (code + '.docx')
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists() and args.only_missing:
                    skipped += 1
                    continue
                content = fetch(BASE + docx, binary=True)
                if not content.startswith(b'PK'):
                    raise ValueError('ответ не DOCX')
                target.write_bytes(content)
                manifest[key] = {'url': docx, 'code': code, 'title': params.get('name'),
                                 'form': form_name, 'sha256': hashlib.sha256(content).hexdigest()}
                downloaded += 1
                print('OK', code, target)
            except Exception as error:  # noqa: BLE001 - отчёт важнее остановки
                failed += 1
                print('FAIL', key, error)
            time.sleep(args.delay)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'downloaded': downloaded, 'skipped': skipped, 'failed': failed,
                      'total': len(manifest)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
