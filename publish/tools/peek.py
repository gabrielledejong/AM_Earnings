import sys
sys.path.insert(0, '.')
from app.http import fetch_json

cik, acc = sys.argv[1], sys.argv[2]
idx, _ = fetch_json(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/index.json")
for it in idx['directory']['item']:
    if it['name'].endswith(('.htm', '.html', '.pdf')):
        print(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{it['name']}", it.get('size'))
