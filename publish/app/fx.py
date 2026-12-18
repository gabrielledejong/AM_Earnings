"""FX rates from the European Central Bank (official euro reference rates).

USD per 1 EUR. Period-end rate = last published reference rate on or
before the period end date. Average rate = mean of daily reference rates
from the start of the fiscal year to period end (matching the cumulative
period of the flow being converted).
"""
import csv
import datetime as dt
import io

from .http import fetch

ECB = ("https://data-api.ecb.europa.eu/service/data/EXR/D.USD.{ccy}.SP00.A"
       "?startPeriod=2021-12-01&format=csvdata")


def series(ccy="EUR", live=False):
    try:
        text, meta = fetch(ECB.format(ccy=ccy), use_cache=True, max_age_hours=(12 if live else None))
    except Exception:  # noqa: BLE001 - fall back to the last cached copy if the ECB service is slow
        text, meta = fetch(ECB.format(ccy=ccy), use_cache=True, max_age_hours=None)
        meta = {**meta, "stale": True}
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        try:
            rows.append((dt.date.fromisoformat(r["TIME_PERIOD"]), float(r["OBS_VALUE"])))
        except (ValueError, KeyError):
            continue
    rows.sort()
    return rows, meta


def rates_for(ccy, periods, live=False):
    if ccy == "USD":
        return {}
    data, meta = series(ccy, live=live)
    out = {}
    for p in periods:
        start, end = p.start(), p.end()
        upto = [r for r in data if r[0] <= end]
        win = [v for d, v in data if start <= d <= end]
        if not upto or not win:
            continue
        out[p.id] = {"end": upto[-1][1], "end_date": upto[-1][0].isoformat(), "avg": sum(win) / len(win),
                     "window": f"{start.isoformat()} to {end.isoformat()}", "n": len(win),
                     "source": "European Central Bank euro reference rates (EXR.D.USD.EUR.SP00.A)",
                     "retrieved_at": meta["retrieved_at"]}
    return out
