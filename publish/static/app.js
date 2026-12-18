/* Asset Management Earnings Intelligence – front end (vanilla JS, no build step). */
(function () {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const state = { meta: null, selected: new Set(["BX", "KKR", "APO"]), target: "latest", job: null, view: null, mode: null,
    dashView: 0, dashCcy: "local", modelTk: null, modelShow: "after", t0: 0, timer: null };

  // ------------------------------------------------------------------ formatting
  function fmt(v, f) {
    if (v === null || v === undefined || v === "") return "";
    if (v === "n/m") return "n/m";
    if (f === "pct") return (v < 0 ? "(" : "") + Math.abs(v * 100).toFixed(1) + "%" + (v < 0 ? ")" : "");
    const d = f === "ps" ? 2 : 1;
    const s = Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
    return v < 0 ? "(" + s + ")" : s;
  }
  const STATUS_TXT = { missing: "–", na: "n/a" };
  const STATUS_LABEL = { reported: "Directly extracted", ai_validated: "AI-assisted and independently validated", calculated: "Calculated",
    formula: "Calculated (formula)", missing: "Unavailable", na: "Not applicable" };
  function statusLabel(c) { return (STATUS_LABEL[c.s] || c.s) + (c.flag ? " · Flagged for review" : ""); }
  const LEGEND = `<div class="legend"><span class="l-rep">Directly extracted</span><span class="l-ai">AI-assisted and independently validated</span><span class="l-calc">Calculated</span>` +
    `<span class="l-miss">Unavailable (blank, never zero)</span><span class="l-flag">Flagged for review</span><span class="muted small">Hover any figure for its source.</span></div>`;

  // ------------------------------------------------------------------ tooltip (hover sources)
  const tip = $("#tooltip");
  document.addEventListener("mouseover", (e) => {
    const t = e.target.closest("[data-note]");
    if (!t) { tip.classList.add("hidden"); return; }
    tip.textContent = t.getAttribute("data-note");
    tip.classList.remove("hidden");
  });
  document.addEventListener("mousemove", (e) => {
    if (tip.classList.contains("hidden")) return;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let x = e.clientX + 14, y = e.clientY + 14;
    if (x + w > window.innerWidth - 8) x = e.clientX - w - 14;
    if (y + h > window.innerHeight - 8) y = Math.max(8, e.clientY - h - 14);
    tip.style.left = x + "px"; tip.style.top = y + "px";
  });

  // ------------------------------------------------------------------ navigation
  function show(view) {
    ["home", "update", "results", "about"].forEach((v) => $("#view-" + v).classList.toggle("hidden", v !== view));
    window.scrollTo(0, 0);
  }
  $$("[data-go]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); show(a.dataset.go); }));

  // ------------------------------------------------------------------ load metadata
  async function loadMeta() {
    try {
      const r = await fetch("/api/companies");
      state.meta = await r.json();
    } catch (e) { $("#coverage").innerHTML = `<div class="msg msg-bad">The server could not be reached. Please refresh the page.</div>`; return; }
    const eb = state.meta.example_built;
    if (eb && eb.built_at) $("#example-meta").textContent = `Completed example · prepared ${fmtDate(eb.built_at)} from public filings`;
    renderCoverage();
    renderCards();
  }
  function fmtDate(s) {
    const d = new Date(String(s).replace(" UTC", "Z").replace(" ", "T"));
    return isNaN(d) ? String(s).slice(0, 10) : d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  }
  function card(c) { return state.meta.companies.find((x) => x.ticker === c); }
  const plab = (p) => (p || "").replace("-", " ");

  function renderCoverage() {
    const m = state.meta;
    const rows = m.companies.map((c) => `<tr><td><strong>${esc(c.name)}</strong> <span class="muted">${esc(c.ticker)}</span></td>
      <td>${esc(c.exchange)} · ${esc(c.currency)}</td><td>${c.frequency === "semiannual" ? "Half-yearly" : "Quarterly"}</td>
      <td>${esc(plab(c.periods[0]))} – ${esc(plab(c.latest_full_period || c.latest_period))}</td></tr>`).join("");
    $("#coverage").innerHTML = `<h3>Companies covered</h3><div class="tbl-scroll"><table class="cov-table"><thead><tr><th>Company</th><th>Listing</th>
      <th>Reports</th><th>Periods in the model</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function renderCards() {
    const m = state.meta;
    $("#company-cards").innerHTML = m.companies.map((c) => {
      const on = state.selected.has(c.ticker);
      return `<label class="co${on ? " sel" : ""}"><input type="checkbox" data-tk="${c.ticker}" ${on ? "checked" : ""}>
        <span><span class="nm">${esc(c.name)}</span><span class="lg">${esc(c.ticker)} · ${esc(c.currency)} · ${c.frequency === "semiannual" ? "half-yearly" : "quarterly"} · model to ${esc(plab(c.latest_full_period || c.latest_period))}</span></span></label>`;
    }).join("");
    $$("#company-cards input").forEach((el) => el.addEventListener("change", () => {
      if (el.checked) state.selected.add(el.dataset.tk); else state.selected.delete(el.dataset.tk);
      renderCards();
    }));
    $("#sel-count").textContent = state.selected.size ? `${state.selected.size} of ${m.companies.length} companies selected` : "Select at least one company";
    $("#run-btn").disabled = state.selected.size === 0;
    renderPeriods();
  }
  $("#sel-all").onclick = () => { state.meta.companies.forEach((c) => state.selected.add(c.ticker)); renderCards(); };
  $("#sel-none").onclick = () => { state.selected.clear(); renderCards(); };

  const porder = (p) => { const [k, y] = p.split("-"); return +y * 10 + ["Q1", "H1", "9M", "FY"].indexOf(k); };
  function renderPeriods() {
    const prev = $("#period-select").value || "latest";
    const all = new Set();
    [...state.selected].forEach((t) => card(t).selectable.forEach((p) => all.add(p)));
    const list = [...all].sort((a, b) => porder(b) - porder(a));
    $("#period-select").innerHTML = `<option value="latest">Latest available earnings release (recommended)</option>` +
      list.map((p) => `<option value="${p}">${plab(p)}</option>`).join("");
    $("#period-select").value = [...$("#period-select").options].some((o) => o.value === prev) ? prev : "latest";
    updatePeriodNote();
  }
  function updatePeriodNote() {
    const p = $("#period-select").value;
    const sel = [...state.selected].map(card);
    let note;
    if (p === "latest") note = "The tool checks each company's sources for its most recent results, including any released after the model was last updated.";
    else {
      const parts = [];
      const semi = sel.filter((c) => c.frequency === "semiannual" && /^(Q1|9M)/.test(p));
      if (semi.length) parts.push(`${semi.map((c) => c.name).join(", ")} report half-yearly, so the ${p.split("-")[0]} column stays blank.`);
      const inModel = sel.filter((c) => c.periods.includes(p)).length;
      parts.push(inModel === sel.length ? `${plab(p)} is already in the model${sel.length > 1 ? "s" : ""}; it will be retrieved again and refreshed in place (no duplicate column).`
        : `${plab(p)} will be retrieved live and added as a new column where it is not yet in the model.`);
      note = parts.join(" ");
    }
    $("#period-note").textContent = note;
  }
  $("#period-select").addEventListener("change", updatePeriodNote);

  // ------------------------------------------------------------------ processing (server-sent events)
  const STEPS = ["Find the documents", "Retrieve the documents", "Extract and check figures", "Update the model", "AI commentary"];
  const STEP_OF = { "Locating financial disclosures": 0, "Retrieving source documents": 1, "Identifying financial statements": 1,
    "Matching financial metrics": 2, "Calculating cumulative reporting periods": 2, "AI-assisted extraction (validated)": 2, "Validating extracted figures": 2,
    "Updating financial model": 3, "Generating source notes": 3, "AI earnings analysis": 4 };
  const STEP_LAST = { 0: "Locating financial disclosures", 1: "Identifying financial statements", 2: "Validating extracted figures", 3: "Generating source notes" };

  function openUpdate() {
    show("update");
    $("#update-form").classList.remove("hidden");
    $("#processing").classList.add("hidden");
    $("#run-btn").disabled = state.selected.size === 0;
  }
  $("#btn-live").onclick = openUpdate;
  $("#new-run").onclick = openUpdate;

  $("#run-btn").onclick = async () => {
    const tickers = state.meta.companies.map((c) => c.ticker).filter((t) => state.selected.has(t));
    if (!tickers.length) return;
    state.target = $("#period-select").value;
    $("#run-btn").disabled = true;
    $("#update-form").classList.add("hidden");
    $("#processing").classList.remove("hidden");
    $("#proc-title").textContent = `Updating ${tickers.length === 1 ? card(tickers[0]).name : tickers.length + " companies"} · ${state.target === "latest" ? "latest available period" : plab(state.target)}`;
    $("#progress-bar").style.width = "3%";
    $("#proc-elapsed").textContent = "";
    $("#proc-grid").innerHTML = tickers.map((t) => `<div class="proc-card" id="pc-${t}"><h4><span>${esc(card(t).name)}</span><span class="muted small" id="pt-${t}">waiting</span></h4>
      ${STEPS.map((s, i) => `<div class="stage" id="st-${t}-${i}"><div class="dot"></div><div>${esc(s)}<div class="det"></div></div></div>`).join("")}</div>`).join("");
    $("#proc-all").innerHTML = `<div class="proc-card"><h4>All selected companies</h4>
      <div class="stage" id="st-ALL-dash"><div class="dot"></div><div>Dashboard and peer comparison<div class="det"></div></div></div>
      <div class="stage" id="st-ALL-xlsx"><div class="dot"></div><div>Excel workbook<div class="det"></div></div></div></div>`;
    state.t0 = Date.now();
    clearInterval(state.timer);
    state.timer = setInterval(() => { $("#proc-elapsed").textContent = ((Date.now() - state.t0) / 1000).toFixed(0) + " s"; }, 500);
    let jobId;
    try {
      const res = await fetch("/api/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tickers, target: state.target, mode: "live" }) });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(body.detail || "The server could not start the update.");
      jobId = body.job_id;
    } catch (err) { procError(err.message || String(err)); return; }
    state.job = jobId;
    const done = new Set();
    const es = new EventSource(`/api/run/${jobId}/events`);
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data);
      if (ev.company === "ALL") {
        if (ev.stage.startsWith("Creating")) setStage($("#st-ALL-dash"), ev);
        else if (ev.stage.startsWith("Preparing")) setStage($("#st-ALL-xlsx"), ev);
        else if (ev.status === "error") procError(ev.detail);
        else if (ev.stage.startsWith("Waiting")) $("#proc-all").insertAdjacentHTML("afterbegin", `<p class="muted">${esc(ev.detail)}</p>`);
        return;
      }
      const pt = $("#pt-" + ev.company);
      if (!pt) return;
      if (ev.stage === "Processing failed") {
        pt.textContent = "not updated"; pt.className = "small bad";
        $$(`#pc-${ev.company} .stage.running`).forEach((el) => el.classList.remove("running"));
        $("#pc-" + ev.company).insertAdjacentHTML("beforeend", `<div class="stage error"><div class="dot"></div><div>Not updated<div class="det">${esc(ev.detail)}</div></div></div>`);
        done.add(ev.company);
      } else {
        const idx = STEP_OF[ev.stage];
        if (idx === undefined) return;
        pt.textContent = "in progress";
        const st = ev.status === "done" && idx < 4 && ev.stage !== STEP_LAST[idx] ? "running" : ev.status;
        setStage($(`#st-${ev.company}-${idx}`), { ...ev, status: st });
        for (let i = 0; i < idx; i++) { const el = $(`#st-${ev.company}-${i}`); el.classList.remove("running"); el.classList.add("done"); }
        if (idx === 4 && (ev.status === "done" || ev.status === "skipped")) { done.add(ev.company); pt.textContent = "updated"; }
      }
      $("#progress-bar").style.width = Math.max(3, Math.round((done.size / tickers.length) * 90)) + "%";
    };
    es.addEventListener("end", async (m) => {
      es.close(); clearInterval(state.timer);
      if (!JSON.parse(m.data).ok) return;
      $("#progress-bar").style.width = "100%";
      const r = await fetch(`/api/run/${jobId}/result`);
      if (!r.ok) { procError((await r.json().catch(() => ({}))).detail || "The results could not be loaded."); return; }
      openResults(await r.json(), "live");
    });
    es.onerror = () => { /* the browser reconnects automatically; the end event closes the stream */ };
  };
  function setStage(el, ev) {
    if (!el) return;
    el.classList.remove("running", "done", "error", "skipped");
    el.classList.add(ev.status === "error" ? "error" : ev.status);
    if (ev.detail) $(".det", el).textContent = ev.detail;
  }
  function procError(msg) {
    clearInterval(state.timer);
    $("#proc-all").insertAdjacentHTML("beforeend", `<div class="msg msg-bad"><strong>The update could not be completed.</strong> ${esc(msg)}
      <div style="margin-top:8px"><button class="btn btn-ghost" id="retry-btn">Change selection and try again</button></div></div>`);
    $("#retry-btn").onclick = openUpdate;
    $("#run-btn").disabled = false;
  }

  // ------------------------------------------------------------------ downloads (never navigate to a raw error page)
  async function download(url, fallbackName) {
    const msg = $("#dl-msg");
    msg.className = "msg"; msg.textContent = "Preparing the workbook…";
    try {
      const r = await fetch(url);
      if (!r.ok) {
        const b = await r.json().catch(() => ({}));
        throw new Error(b.detail || `The workbook could not be downloaded (error ${r.status}).`);
      }
      const blob = await r.blob();
      const cd = r.headers.get("Content-Disposition") || "";
      const name = (cd.match(/filename="([^"]+)"/) || [])[1] || fallbackName;
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
      msg.className = "msg msg-ok"; msg.textContent = `Downloaded ${name}.`;
    } catch (e) {
      msg.className = "msg msg-bad"; msg.textContent = e.message + (state.mode === "live" ? " You can also run the update again." : "");
    }
  }
  function dlUrl() { return state.mode === "example" ? "/api/example/workbook" : `/api/run/${state.job}/workbook`; }
  $("#dl-top").onclick = () => download(dlUrl(), "AM_Earnings_Model.xlsx");
  document.addEventListener("click", (e) => { if (e.target.closest("[data-dl]")) { e.preventDefault(); download(dlUrl(), "AM_Earnings_Model.xlsx"); } });

  // ------------------------------------------------------------------ results
  $("#btn-example").onclick = async () => {
    $("#btn-example").disabled = true;
    try {
      const r = await fetch("/api/example");
      if (!r.ok) throw new Error("unavailable");
      openResults(await r.json(), "example");
    } catch (e) { alert("The completed example could not be loaded. Please refresh the page."); }
    $("#btn-example").disabled = false;
  };

  const CAT_GROUP = { "Not disclosed": "nd", "Not applicable": "nd", "Unavailable quarterly reporting": "nd", "Inconsistent metric definition": "nd",
    "Awaiting filing": "await", "Missing source document": "err" };
  function groupOf(e) { return CAT_GROUP[e.category] || "review"; }

  function openResults(view, mode) {
    state.view = view; state.mode = mode; state.dashView = 0;
    state.dashCcy = view.companies.some((c) => c.currency !== "USD") ? "usd" : "local";
    state.modelTk = view.companies.length ? view.companies[0].ticker : null;
    show("results");
    $("#dl-msg").className = "msg hidden";
    const s = view.summary;
    const built = view.companies.map((c) => c.history_built).filter(Boolean)[0];
    if (mode === "example") {
      $("#res-badge").textContent = "Completed example";
      $("#res-title").textContent = "Completed analysis: six asset managers";
      $("#res-sub").textContent = `${s.periods_text} · prepared ${fmtDate(built || view.generated_at)} from the companies' public filings`;
    } else {
      $("#res-badge").textContent = "Live update";
      $("#res-title").textContent = `Updated ${s.companies_ok} of ${s.companies_total} ${s.companies_total === 1 ? "model" : "models"}`;
      $("#res-sub").textContent = `${s.periods_text} · documents retrieved ${view.generated_at} · ${s.duration_s} s`;
    }
    $("#res-badge").className = "badge " + (mode === "example" ? "b-example" : "b-live");
    const ban = $("#res-banner"), parts = [];
    if (mode === "example") parts.push(`This example was prepared earlier from the companies' filings and opens without retrieving anything. Choose <a href="#" id="ban-live">Update financial models</a> to retrieve filings live.`);
    else {
      const upd = view.companies.some((c) => Object.values(c.origin || {}).includes("update"));
      parts.push(`Figures in the highlighted column were retrieved live from the original sources in this update. Earlier columns come from the existing model${upd ? ", including periods saved by previous updates" : ""}.`);
    }
    const aw = view.companies.filter((c) => (c.awaiting || []).length);
    if (aw.length) parts.push(`<strong>Awaiting filing:</strong> ${aw.map((c) => `${esc(c.name)} (${c.awaiting.length} statement items)`).join(", ")}. The earnings release is out but the 10-Q / 10-K is not filed yet; run this period again once it is.`);
    if (view.failed && view.failed.length) parts.push(view.failed.map((f) => `<strong>${esc(f.name)} was not updated:</strong> ${esc(f.error)}`).join("<br>"));
    ban.innerHTML = parts.join("<br>");
    ban.className = "banner" + (view.failed && view.failed.length ? " banner-warn" : "");
    const bl = $("#ban-live"); if (bl) bl.onclick = (e) => { e.preventDefault(); openUpdate(); };
    const n = { review: 0, nd: 0, await: 0, err: (view.failed || []).length };
    view.exceptions.forEach((e) => { const g = groupOf(e); if (g !== "err") n[g]++; });
    n.err += view.companies.reduce((a, c) => a + c.checks.filter((k) => k.status === "fail").length, 0);
    const kp = [
      [`${s.companies_ok} of ${s.companies_total}`, "Companies updated", ""],
      [`${s.populated}`, "Figures populated", `${s.reported} extracted · ${s.calculated} calculated${s.ai ? ` · ${s.ai} AI-assisted` : ""}`],
      [`${s.checks_pass} of ${s.checks_total}`, "Automated checks passed", "The rest are listed for review"],
      [`${n.review}`, "Flagged for review", "Unusual changes or items to confirm"],
      [`${n.nd}`, "Not disclosed", "Blank by design: not reported by the company"],
      n.await ? [`${n.await}`, "Awaiting filing", "Re-run after the 10-Q / 10-K is filed"] : [`${n.err}`, "Errors", n.err ? "See the message above" : "No retrieval or identity failures"],
    ];
    $("#kpis").innerHTML = kp.map(([v, l, d], i) => `<div class="kpi${i === 5 && n.err ? " kpi-bad" : ""}"><div class="v">${esc(v)}</div><div class="l">${esc(l)}</div>${d ? `<div class="d">${esc(d)}</div>` : ""}</div>`).join("");
    $('#tabs [data-tab="peer"]').classList.toggle("hidden", view.companies.length < 2);
    renderDashboard(); renderModels(); renderAI(); renderPeer(); renderSources(); renderReview();
    tab("dash");
  }
  $$("#tabs button").forEach((b) => b.addEventListener("click", () => tab(b.dataset.tab)));
  function tab(t) {
    $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === t));
    $$(".tab-pane").forEach((p) => p.classList.toggle("hidden", p.id !== "tab-" + t));
  }

  // ---- FX helpers (USD view): period-end rate for balances / AUM, average rate for flows
  function fxFor(c, pid, f, kind) {
    if (c.currency === "USD") return { r: 1 };
    const fx = c.fx && c.fx[pid];
    if (!fx) return null;
    const point = kind === "point";
    return { r: point ? fx.end : fx.avg, how: point ? `period-end rate ${fx.end.toFixed(4)} (${fx.end_date})` : `average rate ${fx.avg.toFixed(4)} (${fx.window}, ${fx.n} ECB daily fixings)` };
  }
  const KIND = {};
  function metaKinds() { if (state.meta) state.meta.metrics.forEach((m) => { KIND[m.id] = m.kind; }); }

  function renderDashboard() {
    metaKinds();
    const d = state.view.dashboard;
    if (!d || !d.views) { $("#tab-dash").innerHTML = "<p>No companies processed.</p>"; return; }
    const v = d.views[Math.min(state.dashView, d.views.length - 1)];
    const comps = Object.fromEntries(state.view.companies.map((c) => [c.ticker, c]));
    const tks = d.tickers;
    const anyFx = tks.some((t) => comps[t].currency !== "USD");
    const usd = state.dashCcy === "usd";
    let html = `<div class="toolbar"><div class="seg">${d.views.map((x, i) => `<button data-dv="${i}" class="${i === state.dashView ? "on" : ""}">${esc(x.title)}</button>`).join("")}</div>`;
    if (anyFx) html += `<div class="seg"><button data-cc="local" class="${!usd ? "on" : ""}">Reporting currency</button><button data-cc="usd" class="${usd ? "on" : ""}">USD view</button></div>`;
    html += `</div><p class="muted small">${esc(v.sub)}${usd ? " USD view: balances and AUM converted at the period-end ECB reference rate, flows at the average rate for the cumulative period. Ratios are unaffected." : ""}</p>`;
    html += `<div class="tbl-wrap"><table class="fin"><thead><tr><th class="lbl">Metric</th>${tks.map((t) => `<th>${esc(t)}</th>`).join("")}<th>Peer median</th></tr>
      <tr class="r2"><th class="lbl">Period · currency</th>${tks.map((t) => `<th>${esc(v.periods[t])} · ${usd ? "USD" : esc(v.currencies[t])}</th>`).join("")}<th></th></tr></thead><tbody>`;
    const chartData = {};
    v.groups.forEach((g) => {
      html += `<tr class="sec"><td class="lbl">${esc(g.name)}</td>${tks.map(() => "<td></td>").join("")}<td></td></tr>`;
      g.rows.forEach((r) => {
        const unitTxt = r.fmt === "pct" ? "%" : r.fmt === "bn" ? "bn" : r.fmt === "ps" ? "per share" : "m";
        html += `<tr><td class="lbl">${esc(r.label)} <span class="muted small">(${unitTxt})</span></td>`;
        chartData[r.id] = [];
        tks.forEach((t) => {
          const c = r.cells[t] || { s: "missing" };
          let val = c.v, note = c.note || "";
          if (usd && r.fmt !== "pct" && typeof val === "number" && comps[t].currency !== "USD") {
            const pid = Object.keys(comps[t].period_labels).find((k) => comps[t].period_labels[k] === v.periods[t]);
            const fx = fxFor(comps[t], pid, r.fmt, KIND[r.id]);
            if (fx) { note = `USD conversion: ${fmt(val, r.fmt)} ${comps[t].currency} × ${fx.how} = ${fmt(val * fx.r, r.fmt)} USD\n\n` + note; val = val * fx.r; }
            else { val = null; note = "No FX rate available for this period; USD value left blank.\n\n" + note; }
          }
          const txt = typeof val === "number" || val === "n/m" ? fmt(val, r.fmt) : (STATUS_TXT[c.s] || "");
          html += `<td class="num s-${c.s}${c.flag ? " flag" : ""}" data-note="${esc(statusLabel(c) + "\n\n" + note)}">${esc(txt)}</td>`;
          if (typeof val === "number") chartData[r.id].push([t, val]);
        });
        if (r.stats) html += `<td class="num peer" data-note="Median of ${r.stats.n} companies with a value. Shown only for growth rates and AUM mix on the same period basis.">${fmt(r.stats.median, r.fmt)}</td>`;
        else html += `<td class="num peer" data-note="No peer statistic: absolute amounts, GAAP margins and company-defined measures are not comparable across companies.">–</td>`;
        html += `</tr>`;
      });
    });
    html += `</tbody></table></div>`;
    html += LEGEND;
    const charts = [["aum_total", "Total AUM", "bn"], ["aum_yoy", "Total AUM growth, YoY", "pct"], ["aum_fee_pct", "Fee-paying AUM, % of total", "pct"],
      ["alt_mgmt_yoy", "Management fee growth, YoY", "pct"], ["alt_fre_yoy", "FRE growth, YoY", "pct"], ["alt_fre_margin", "FRE margin (company-reported, definitions differ)", "pct"]];
    const empty = charts.filter(([id]) => !(chartData[id] || []).length).map(([, title]) => title);
    const chartHtml = `<div class="charts">` + charts.filter(([id]) => (chartData[id] || []).length).map(([id, title, f]) => {
      const data = chartData[id] || [];
      const missing = tks.filter((t) => !data.some((d) => d[0] === t));
      const sameCcy = f === "pct" || usd || new Set(tks.map((t) => v.currencies[t])).size === 1;
      const ccy = f === "pct" ? "" : usd ? "USD " : (sameCcy ? v.currencies[tks[0]] + " " : "reporting currency, ");
      const sub = `${f === "pct" ? "%" : ccy + (f === "bn" ? "bn" : "m")}` + (!sameCcy ? " · switch to USD view for a common currency" : "");
      return `<div class="chart"><h4>${esc(title)}</h4><div class="cs">${esc(sub)}</div>${barChart(data, f)}${missing.length ? `<div class="cs">Not available (not plotted, not zero): ${esc(missing.join(", "))}</div>` : ""}</div>`;
    }).join("") + `</div>` + (empty.length ? `<p class="muted small">Not charted because no selected company discloses a comparable figure for this period: ${esc(empty.join("; "))}. See the table below and the Review Items tab.</p>` : "");
    const head = html.indexOf('<div class="tbl-wrap">');
    html = html.slice(0, head) + chartHtml + html.slice(head);
    html += `<div class="dl-box"><div><button class="btn btn-primary" data-dl>Download Excel workbook</button></div><div class="muted small">
      The workbook contains this dashboard with charts, one model sheet per company (four years of Q1 / H1 / 9M / FY columns, the new period highlighted,
      a source note on every extracted figure), the peer and AI analysis sheets, the exception report, a source register, metric definitions and the cumulative calculations.
      Blue figures are source inputs, black are formulas, blank cells are not zero.</div></div>`;
    $("#tab-dash").innerHTML = html;
    $$("[data-dv]").forEach((b) => b.onclick = () => { state.dashView = +b.dataset.dv; renderDashboard(); });
    $$("[data-cc]").forEach((b) => b.onclick = () => { state.dashCcy = b.dataset.cc; renderDashboard(); });
  }

  function barChart(data, f) {
    if (!data.length) return `<p class="muted small">No comparable values for this view.</p>`;
    const max = Math.max(...data.map((d) => d[1]), 0), min = Math.min(...data.map((d) => d[1]), 0);
    const W = 520, H = 190, padL = 8, padB = min < 0 ? 38 : 22, padT = 18;
    const span = max - min || 1;
    const bw = Math.min(46, (W - padL * 2) / data.length * 0.55);
    const step = (W - padL * 2) / data.length;
    const y = (val) => padT + (max - val) / span * (H - padT - padB);
    let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img">`;
    s += `<line x1="${padL}" x2="${W - padL}" y1="${y(0)}" y2="${y(0)}" stroke="#C9D1DC"/>`;
    data.forEach(([t, val], i) => {
      const x = padL + step * i + (step - bw) / 2, y0 = y(0), y1 = y(val);
      const top = Math.min(y0, y1), h = Math.max(1, Math.abs(y1 - y0));
      s += `<g data-note="${esc(t)}: ${esc(fmt(val, f))}"><rect x="${x - 6}" y="${padT - 4}" width="${bw + 12}" height="${H - padT}" fill="transparent"/>`;
      s += `<path class="bar" d="${roundedBar(x, top, bw, h, val >= 0)}"/></g>`;
      s += `<text x="${x + bw / 2}" y="${(val >= 0 ? top - 4 : top + h + 11)}" text-anchor="middle">${esc(fmt(val, f))}</text>`;
      s += `<text x="${x + bw / 2}" y="${H - 6}" text-anchor="middle">${esc(t)}</text>`;
    });
    return s + `</svg>`;
  }
  function roundedBar(x, y, w, h, up) {
    const r = Math.min(4, h, w / 2);
    if (up) return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
    return `M${x},${y}V${y + h - r}Q${x},${y + h} ${x + r},${y + h}H${x + w - r}Q${x + w},${y + h} ${x + w},${y + h - r}V${y}Z`;
  }

  function renderModels() {
    const comps = state.view.companies;
    if (!comps.length) { $("#tab-models").innerHTML = "<p>No companies processed.</p>"; return; }
    const c = comps.find((x) => x.ticker === state.modelTk) || comps[0];
    const before = state.modelShow === "before";
    const periods = before ? c.periods.filter((p) => p !== c.new_period) : c.periods;
    const nNew = c.rows.filter((r) => r.type === "metric" && r.kind !== "formula").filter((r) => ["reported", "calculated", "ai_validated"].includes((r.cells[c.new_period] || {}).s)).length;
    let html = `<div class="toolbar"><div class="seg">${comps.map((x) => `<button data-tk="${x.ticker}" class="${x.ticker === c.ticker ? "on" : ""}">${esc(x.ticker)}</button>`).join("")}</div>
      <div class="seg"><button data-show="before" class="${before ? "on" : ""}">Before update</button><button data-show="after" class="${!before ? "on" : ""}">After update</button></div></div>`;
    html += `<div class="cmp-note"><strong>${esc(c.legal_name)}</strong> · ${esc(c.currency)} · ${c.frequency === "semiannual" ? "semiannual reporter (Q1 and 9M columns are blank, never interpolated)" : "quarterly reporter"}.
      ${before ? `Model before the update: ${periods.length} historical columns, ending ${esc(c.period_labels[periods[periods.length - 1]] || "")}.` :
      `After the update: <strong>${esc(c.new_label)}</strong> added as the highlighted column (${nNew} data values populated). ${periods.length - 1} historical columns preserved, with no duplicate periods.`}
      ${state.mode === "example" ? "Prepared earlier from the filings (completed example)." : "The highlighted column was retrieved live in this update."}</div>`;
    html += `<div class="tbl-wrap"><table class="fin"><thead><tr><th class="lbl">${esc(c.name)} (${esc(c.ticker)})</th><th style="text-align:left">Unit</th>${periods.map((p) => `<th class="${p === c.new_period && !before ? "newcol" : ""}">${esc(c.period_labels[p])}</th>`).join("")}</tr>
      <tr class="r2"><th class="lbl">Results published</th><th></th>${periods.map((p) => `<th class="${p === c.new_period && !before ? "newcol" : ""}">${esc(c.release_dates[p] || "")}</th>`).join("")}</tr>
      <tr class="r2"><th class="lbl">Column source</th><th></th>${periods.map((p) => `<th class="${p === c.new_period && !before ? "newcol" : ""}">${esc(originLabel(c, p))}</th>`).join("")}</tr></thead><tbody>`;
    c.rows.forEach((r) => {
      if (r.type === "section") { html += `<tr class="sec"><td class="lbl">${esc(r.label)}</td><td class="unit"></td>${periods.map(() => "<td></td>").join("")}</tr>`; return; }
      html += `<tr><td class="lbl">${esc(r.label)}</td><td class="unit">${esc(r.unit)}</td>`;
      periods.forEach((p) => {
        const cell = r.cells[p] || { s: "missing" };
        const txt = (cell.v !== undefined && cell.v !== null) ? fmt(cell.v, r.fmt) : (STATUS_TXT[cell.s] || "");
        html += `<td class="num s-${cell.s}${cell.flag ? " flag" : ""}${p === c.new_period && !before ? " newcol" : ""}" data-note="${esc(statusLabel(cell) + "\n\n" + (cell.note || ""))}">${esc(txt)}</td>`;
      });
      html += `</tr>`;
    });
    html += `</tbody></table></div>`;
    html += LEGEND.replace(/<\/div>$/, `<span class="l-new">New period</span></div>`);
    html += `<h3>Company-specific metric mapping</h3><table class="plain"><thead><tr><th>Standard metric</th><th>Company's reported metric</th><th>Comparability notes</th></tr></thead><tbody>` +
      c.mapping.filter((m) => m.company_name || m.comparability).map((m) => `<tr><td>${esc(m.metric)}</td><td>${esc(m.company_name)}</td><td>${esc(m.comparability)}</td></tr>`).join("") + `</tbody></table>`;
    if (c.notes && c.notes.length) html += `<ul class="how">${c.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>`;
    $("#tab-models").innerHTML = html;
    $$("#tab-models [data-tk]").forEach((b) => b.onclick = () => { state.modelTk = b.dataset.tk; renderModels(); });
    $$("#tab-models [data-show]").forEach((b) => b.onclick = () => { state.modelShow = b.dataset.show; renderModels(); });
  }

  function originLabel(c, p) {
    const o = (c.origin || {})[p];
    if (state.mode === "example") return p === c.new_period ? "Latest period" : "History";
    return o === "new" ? "Retrieved now" : o === "update" ? "Earlier update" : "History";
  }

  function renderSources() {
    const docs = state.view.documents;
    let html = `<p class="muted small">Documents used for the period added. Every figure's exact location (page or section, label, column and raw value) is in its cell note.</p>
      <table class="plain"><thead><tr><th>Company</th><th>Period</th><th>Document</th><th>Type</th><th>Published / filed</th><th>Retrieved</th><th>Link</th></tr></thead><tbody>`;
    html += docs.map((d) => `<tr><td>${esc(d.company)}</td><td>${esc(d.period)}</td><td>${esc(d.title || d.role)}<div class="muted small">${esc(d.role || "")}${d.accession ? " · accession " + esc(d.accession) : ""}</div></td>
      <td>${esc(d.form || "")}</td><td>${esc(d.filing_date || "")}</td><td>${esc((d.retrieved_at || "").replace("T", " ").slice(0, 16))}<div class="muted small">${state.mode === "example" ? "when the example was prepared" : d.from_cache ? "previously downloaded copy" : "downloaded in this update"}</div></td>
      <td><a href="${esc(d.url)}" target="_blank" rel="noopener">Open</a></td></tr>`).join("");
    $("#tab-sources").innerHTML = html + `</tbody></table>`;
  }

  function renderReview() {
    const ex = state.view.exceptions;
    const checks = [];
    state.view.companies.forEach((c) => c.checks.forEach((k) => checks.push(k)));
    const names = {};
    if (state.meta) state.meta.metrics.forEach((m) => { names[m.id] = m.name; });
    const groups = [
      ["err", "Errors", "Retrieval or identity failures. These companies were not updated."],
      ["review", "Flagged for review", "Unusual changes, differences between sources or figures that could not be verified. Not necessarily wrong; an analyst should confirm them."],
      ["await", "Awaiting filing", "Statement items that appear only in the 10-Q / 10-K, which has not been filed yet. Re-run the same period later."],
      ["nd", "Not disclosed (expected blanks)", "The company does not report a comparable figure for this period. Left blank by design, never estimated."],
    ];
    let html = `<p class="muted small">Every blank or flagged figure for the period added, grouped by what it means. Hover a figure in the model for its source.</p>`;
    const by = {};
    checks.forEach((k) => { by[k.check] = by[k.check] || { pass: 0, other: 0 }; if (k.status === "pass") by[k.check].pass++; else by[k.check].other++; });
    groups.forEach(([g, title, desc]) => {
      const rows = ex.filter((e) => groupOf(e) === g);
      if (!rows.length) return;
      const open = g !== "nd";
      html += `<details class="rgroup g-${g}" ${open ? "open" : ""}><summary><strong>${esc(title)}</strong> <span class="cnt">${rows.length}</span> <span class="muted small">${esc(desc)}</span></summary>
        <div class="tbl-scroll"><table class="plain"><thead><tr><th>Company</th><th>Period</th><th>Metric</th><th>Explanation</th><th>Next step</th></tr></thead><tbody>` +
        rows.map((e) => `<tr><td>${esc(e.company)}</td><td>${esc(e.period)}</td><td>${esc(e.metric)}</td><td>${esc(e.explanation)}${e.ai ? aiInv(e.ai) : ""}</td><td>${esc(e.action)}</td></tr>`).join("") +
        `</tbody></table></div></details>`;
    });
    html += `<details class="rgroup"><summary><strong>Automated checks</strong> <span class="cnt">${checks.length}</span> <span class="muted small">${checks.filter((k) => k.status === "pass").length} passed</span></summary>
      <table class="plain"><thead><tr><th>Check</th><th>Passed</th><th>Listed for review</th></tr></thead><tbody>` +
      Object.entries(by).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v.pass}</td><td>${v.other}</td></tr>`).join("") + `</tbody></table>
      <div class="tbl-scroll"><table class="plain" style="margin-top:12px"><thead><tr><th>Company</th><th>Period</th><th>Check</th><th>Metric</th><th>Result</th><th>Detail</th></tr></thead><tbody>` +
      checks.map((k) => `<tr><td>${esc(k.company)}</td><td>${esc(plab(k.period))}</td><td>${esc(k.check)}</td><td>${esc(names[k.metric] || "")}</td>
        <td><span class="pill ${k.status === "pass" ? "pass" : k.status === "fail" ? "fail" : "review"}">${k.status === "pass" ? "Pass" : k.status === "fail" ? "Fail" : "Review"}</span></td><td>${esc(k.detail)}</td></tr>`).join("") +
      `</tbody></table></div></details>`;
    $("#tab-review").innerHTML = html;
    bindCites($("#tab-review"));
  }

  // ------------------------------------------------------------------ AI and peer tabs
  const BASIS = { model: "Model calculation", source: "Company disclosure", management: "Management explanation", interpretation: "AI interpretation – verify" };
  function metricName(id) { const m = state.meta && state.meta.metrics.find((x) => x.id === id); return m ? m.name : id; }
  function citeHtml(cits) {
    return (cits || []).map((c) => {
      if (c.type === "model") {
        const calc = { yoy: " (YoY)", change: " (vs prior year)", prior: " (prior year)" }[c.calc] || "";
        return `<button class="cite" data-cite-tk="${esc(c.company)}" data-note="Model figure: ${esc(c.company)} · ${esc(metricName(c.metric))} · ${esc(plab(c.period))}${esc(calc)}. Click to open the model.">${esc(c.company)} · ${esc(metricName(c.metric))} · ${esc(plab(c.period))}${esc(calc)}</button>`;
      }
      return `<a class="cite src" href="${esc(c.url)}" target="_blank" rel="noopener" data-note="Verbatim quote found in the source document:\n“${esc(c.quote)}”">Source quote ↗</a>`;
    }).join(" ");
  }
  function claimsHtml(sections, withheld) {
    let h = "";
    sections.forEach((sec) => {
      if (!sec.claims.length) return;
      h += `<h4 class="ai-sec">${esc(sec.title)}</h4><ul class="claims">` + sec.claims.map((cl) =>
        `<li><span class="basis b-${esc(cl.basis)}">${esc(BASIS[cl.basis] || cl.basis)}</span> ${esc(cl.text)}<div class="cites">${citeHtml(cl.citations)}</div></li>`).join("") + `</ul>`;
    });
    if (withheld && withheld.length) h += `<details class="withheld"><summary>${withheld.length} statement(s) withheld because they failed the citation check</summary><ul>` +
      withheld.map((w) => `<li>${esc(w.text)}<div class="muted small">${esc((w.validation_issues || []).join("; "))}</div></li>`).join("") + `</ul></details>`;
    return h;
  }
  function aiMeta(meta, stats) {
    return `<div class="ai-meta"><span class="pill ai">AI-generated · ${esc(meta.model_name || "Claude")}</span>
      Prepared ${esc(fmtDate(meta.generated_at || ""))} · ${stats.verified} of ${stats.claims} statements passed the citation check on this run</div>`;
  }
  function bindCites(root) {
    $$("[data-cite-tk]", root).forEach((b) => { b.onclick = () => { state.modelTk = b.dataset.citeTk; renderModels(); tab("models"); }; });
  }
  function renderAI() {
    const ai = state.view.ai;
    const el = $("#tab-ai");
    if (!ai || !Object.keys(ai.companies || {}).length) { el.innerHTML = "<p class=\"muted\">No AI commentary for this selection.</p>"; return; }
    const tks = Object.keys(ai.companies);
    state.aiTk = tks.includes(state.aiTk) ? state.aiTk : tks[0];
    let html = `<div class="ai-intro"><strong>Written by Claude, checked by code.</strong> Each statement cites a model figure or a verbatim quote from the filing.
      Before anything is shown, code confirms every quote is in the cited document and every number matches the model or the quote. Statements that fail are withheld.
      Company explanations and AI interpretation are labelled separately.</div>`;
    html += `<div class="toolbar"><div class="seg">${tks.map((t) => `<button data-aitk="${t}" class="${t === state.aiTk ? "on" : ""}">${esc(t)}</button>`).join("")}</div></div>`;
    const a = ai.companies[state.aiTk];
    if (!a || !a.available) html += `<div class="msg">${esc((a && a.reason) || "Not available.")}</div>`;
    else html += `<h3>${esc(a.name)} – ${esc(a.period_label)}</h3>` + aiMeta(a.meta, a.stats) + claimsHtml(a.sections, a.withheld);
    el.innerHTML = html;
    $$("[data-aitk]", el).forEach((b) => { b.onclick = () => { state.aiTk = b.dataset.aitk; renderAI(); }; });
    bindCites(el);
  }
  function renderPeer() {
    const el = $("#tab-peer"), pv = state.view.peer, ai = state.view.ai, p = ai && ai.peer;
    if (!pv) { el.innerHTML = `<p class="muted">Select at least two companies to compare them.</p>`; return; }
    if (!pv.period) { el.innerHTML = `<div class="msg">${esc(pv.reason)}</div>`; return; }
    const tks = pv.tickers;
    let html = `<h3 style="margin-top:0">Side-by-side comparison – ${esc(pv.period_label)}</h3>
      <p class="muted small">${esc(pv.period_text)}: the latest period reported by every selected company. Amounts in USD; growth rates in each company's reporting currency.
      Company-defined measures (FRE margin, dry powder) are shown but not ranked or averaged.</p>
      <div class="tbl-wrap"><table class="fin"><thead><tr><th class="lbl">Metric</th>${tks.map((t) => `<th>${esc(t)}</th>`).join("")}<th>Median</th></tr></thead><tbody>`;
    pv.rows.forEach((r) => {
      html += `<tr><td class="lbl">${esc(r.label)}</td>` + tks.map((t) => {
        const c = r.cells[t] || {};
        return `<td class="num${c.v == null ? " s-missing" : ""}" ${c.note ? `data-note="${esc(c.note)}"` : (c.v == null ? `data-note="Not disclosed for this period; left blank, not zero."` : "")}>${c.v == null ? "–" : esc(fmt(c.v, r.fmt))}</td>`;
      }).join("") + `<td class="num peer">${r.median != null ? esc(fmt(r.median, r.fmt)) : ""}</td></tr>`;
    });
    html += `</tbody></table></div><p class="muted small">Median shown for growth rates and fee-paying share only, when at least three companies report a value.</p>`;
    if (pv.observations.length) html += `<h3>Calculated observations</h3><p class="muted small">Calculated by code from the table above. Not AI-generated.</p><ul class="how">${pv.observations.map((o) => `<li>${esc(o)}</li>`).join("")}</ul>`;
    if (p && p.available) html += `<h3>AI peer commentary – ${esc(p.period_label)}</h3>` + aiMeta(p.meta, p.stats) + claimsHtml(p.sections, p.withheld);
    else if (p && p.reason) html += `<p class="muted small">${esc(p.reason)}</p>`;
    el.innerHTML = html;
    bindCites(el);
  }
  function aiInv(a) {
    return `<div class="ai-inv"><span class="pill ai">AI investigation · checked</span> <strong>${esc(a.classification)}.</strong> ${esc(a.explanation)}
      <div class="cites">${citeHtml(a.citations)}</div><div class="muted small">Suggested next step: ${esc(a.next_step)} The item stays open for analyst review.</div></div>`;
  }

  loadMeta();
})();
