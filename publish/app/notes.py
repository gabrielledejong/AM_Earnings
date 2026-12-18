"""Cell-level source citation text, shared by the Excel notes and the web UI."""
from .sources import clean_title
from .metrics import BY_ID

UNIT_LABEL = {"m": "million", "bn": "billion", "ps": "per share"}


def fmt_value(metric, v, ccy="USD"):
    sym = "$" if ccy == "USD" else "€"
    if metric.unit == "ps":
        return f"{sym}{v:,.2f} per share"
    if metric.unit == "pct":
        return f"{v:.1%}"
    neg = v < 0
    s = f"{sym}{abs(v):,.1f} {UNIT_LABEL[metric.unit]}"
    return f"({s})" if neg else s


def source_lines(src, metric):
    if not src:
        return []
    lines = [f"Source: {clean_title(src.get('title'))}"]
    if src.get("form"):
        lines.append(f"Filing: SEC Form {src['form']}, filed {src.get('filed')} (accession {src.get('accession')})"
                     if src.get("accession") else f"Document type: {src['form']}")
    if src.get("page"):
        lines.append(f"Page: {src['page']}")
    elif src.get("section"):
        lines.append(f"Section: {src['section']}")
    label = src.get("label") or src.get("mapped_name")
    lines.append(f'Metric: "{label}"')
    if src.get("xbrl"):
        lines.append(f"XBRL element: {src['xbrl']}")
    raw = src.get("raw")
    if raw:
        lines.append(f"Reported value: {raw}" + (f" ({src['unit']})" if src.get("unit") else ""))
    if src.get("column") and src.get("type") in ("release", "pdf"):
        lines.append(f"Column used: {src['column']}")
    lines.append(f"Period: {src.get('period_text')}")
    if src.get("note"):
        lines.append(f"Note: {src['note']}")
    lines.append(f"URL: {src.get('url')}")
    return lines


def note_text(cell, metric, ccy="USD"):
    if cell["status"] == "reported":
        head = ["Directly reported figure", ""]
        return "\n".join(head + source_lines(cell.get("source"), metric))
    if cell["status"] == "ai_validated":
        s = cell.get("source") or {}
        lines = ["AI-assisted extraction – independently validated", f"Model: {s.get('ai_model')} (proposal), validated by deterministic checks", ""]
        lines.append(f"Source: {clean_title(s.get('title'))}")
        if s.get("page"):
            lines.append(f"Location: {s['page']}")
        lines.append(f'Original metric name: "{s.get("label")}"')
        lines.append(f'Evidence: "{(s.get("raw") or "")[:300]}"')
        lines.append(f"Period: {s.get('period_text')}")
        if s.get("mapping"):
            lines.append(f"Mapping: {s['mapping']}")
        lines.append(f"URL: {s.get('url')}")
        return "\n".join(lines)
    if cell["status"] == "calculated":
        a, b = cell["inputs"]
        lines = ["Method: Calculated cumulative amount", f"Calculation: {cell['method']}",
                 f"= {fmt_value(metric, a['value'], ccy)} + {fmt_value(metric, b['value'], ccy)} = {fmt_value(metric, cell['value'], ccy)}", ""]
        lines.append(f"Input 1 – {a['period']} ({a['status']}):")
        if a["status"] == "calculated":
            lines.append(f"  {a.get('method')} (see that cell's note)")
        else:
            lines += ["  " + x for x in source_lines(a.get("source"), metric)]
        lines.append("")
        lines.append(f"Input 2 – {b['period']}:")
        lines += ["  " + x for x in source_lines(b.get("source"), metric)]
        return "\n".join(lines)
    return f"Not populated – {cell.get('category', '')}\n{cell.get('reason', '')}\nSee Exception Report."
