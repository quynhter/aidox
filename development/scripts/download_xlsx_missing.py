"""Скачать XLSX для документов, у которых нет DOCX/каталога."""
from __future__ import annotations
import json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from download_forms import BASE, fetch, form_slugs, document_slugs, match_code, load_excel

def main():
    excel = Path(sys.argv[1]); out = Path('development/downloads/id-prosto/xlsx'); out.mkdir(parents=True, exist_ok=True)
    documents = load_excel(excel)
    catalog = {t['code'] for t in json.loads(Path('app/templates/templates.json').read_text())['templates']}
    have = {p.stem for p in out.glob('*.xlsx')} | {p.stem for p in Path('development/downloads/id-prosto/prepared').glob('*.docx')}
    listing = fetch(BASE + '/forms')
    build = re.search(r'"buildId":"([^"]+)"', listing).group(1)
    downloaded = []
    for form in form_slugs(listing):
        page = fetch(BASE + form)
        title = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)
        form_name = re.sub(r'<[^>]+>', '', title.group(1)).strip().split(' - ')[0].strip() if title else form
        for doc in document_slugs(page, form):
            url = (f'{BASE}/_next/data/{build}/forms{form.removeprefix("/forms")}/{doc}.json'
                   f'?doc={form.split("/")[-1]}&form={doc}')
            try:
                params = json.loads(fetch(url))['pageProps']['form']['params']
            except Exception:
                continue
            xlsx = params.get('downloadXlsx')
            if not xlsx: continue
            match = match_code(documents, form_name, params.get('name', ''))
            if not match or match['code'] in catalog or match['code'] in have: continue
            target = out / (match['code'] + '.xlsx')
            try:
                target.write_bytes(fetch(BASE + xlsx, binary=True))
                downloaded.append(match['code'])
                print('OK', match['code'])
            except Exception as e: print('FAIL', match['code'], e)
            time.sleep(0.1)
    print(json.dumps({'downloaded': downloaded, 'count': len(downloaded)}, ensure_ascii=False))

if __name__ == '__main__': main()
