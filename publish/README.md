---
title: Asset Management Earnings Intelligence
colorFrom: blue
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
short_description: Earnings model updates for listed asset managers
---

# Asset Management Earnings Intelligence

Updates sourced Excel earnings models for listed alternative asset managers from their newly published filings.

Select companies and a reporting period (or "latest available"). The app finds the earnings release and the 10-Q / 10-K
on SEC EDGAR (or EQT AB's half-year / year-end report on eqtgroup.com), extracts about 25 standard metrics, derives
cumulative Q1 / H1 / 9M / FY figures where appropriate, appends the period to a four-year model without changing history,
runs validation checks, and produces a dashboard, a peer comparison and an Excel workbook with a source note on every
extracted figure. A completed example of all six companies opens instantly.

Coverage: Blackstone, KKR, Apollo, Ares, Brookfield Asset Management and EQT AB.

## How recurring updates work

- **Discovery.** New periods come from the calendar and each company's filing list, so future quarters need no code change.
- **Retrieval.** Documents are downloaded from the original public sources at run time.
- **Release before the filing.** Release figures are populated immediately; statement items that only appear in the
  10-Q / 10-K are marked "awaiting filing". Running the same period again later fills them in.
- **Model store.** The seeded history (`data/history`) is the existing model. Periods added by live updates are saved in
  `$DATA_DIR/store` and become part of the model for the next update. A period already in the model is refreshed in place,
  never duplicated. If the saved periods are lost (for example on a host with temporary storage), missing periods between
  the model and the requested period are retrieved live again automatically.
- **AI.** Earnings commentary, peer commentary and exception investigations were written by Claude Opus 5.5 for each
  company's latest period and are re-checked against the source documents and the model on every run. Extraction,
  calculations, checks and the workbook are rule-based and work for any new period. No API key is needed.

## Running locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000
```

Environment variables (all optional):

| Variable | Purpose |
|---|---|
| `SEC_USER_AGENT` | User-Agent sent to SEC EDGAR, which asks automated clients to include a contact e-mail |
| `MAX_LIVE_RUNS` | Live updates processed at once (default 2; use 1 on a 512 MB host) |
| `DATA_DIR` | Where saved updates and downloadable results are kept (default `data/`) |
| `PORT` | Port the container listens on (default 7860) |

## Tests

Run from the project folder (they need internet access):

- `tools/newperiod_test.py` – removes each company's latest period and empties the document cache in an isolated folder,
  then runs a real live update and compares the results with the verified data; also simulates a release published before the 10-Q.
- `tools/e2e_api.py` – live runs through the running server: company combinations, historical and half-yearly periods,
  two users at once, downloads and error messages.
- `tools/failure_test.py` – proxy errors, all companies failing, partial failure, downloads after a restart, unpublished periods.
- `tools/acceptance.py` – the original acceptance suite. `tools/verify_xlsx.py` recalculates every workbook formula independently.

## Deploying

The repository includes a `Dockerfile` that works on Render and on Hugging Face Spaces. Do not upload `.venv`,
`data/cache`, `data/store`, `data/runs`, `backups` or `output` (they are listed in `.gitignore`).

Independent project using public information only. Not affiliated with or endorsed by any company shown. Not investment advice.
