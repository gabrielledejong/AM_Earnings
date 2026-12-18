import sys
sys.path.insert(0, '.')
from app import edgar
from app.periods import FIRST, Period, period_range

cik = int(sys.argv[1])
filings, _ = edgar.submissions(cik)
for p in period_range(FIRST, Period(2026, 2)):
    e = p.end()
    ks = edgar.find_earnings_8k(filings, e)
    rep = edgar.find_periodic_report(filings, e)
    line = f"{p.id:8s} rep={rep['form'] + ' ' + rep['filingDate'] if rep else None}"
    for k in ks:
        files = [f['name'] + ':' + str(f['size']) for f in edgar.filing_files(cik, k['accessionNumber'])
                 if f['name'].lower().endswith(('.htm', '.pdf')) and 'index' not in f['name'] and not f['name'].startswith('R')]
        line += f"\n     {k['form']} {k['filingDate']} {k['items']} {k['accessionNumber']} {files}"
    print(line)
