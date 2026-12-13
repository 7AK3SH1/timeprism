"""Self-contained offline HTML5 + SVG Calendar X-Ray Studio and Policy Diff Studio.

Security & UI discipline:
- Zero external CDNs, fonts, or outbound network requests.
- Programmatic DOM construction only via document.createElement, textContent, and replaceChildren.
- Zero HTML string injection sinks or inline event handler attributes.
- Coherent single-hue cobalt-slate editorial palette with Light/Dark theme support.
"""

from __future__ import annotations

import html
import json

from . import __version__
from .models import AuditReport, DiffReport, ShieldPlan


def _safe_json(payload: object) -> str:
    return (
        json.dumps(payload, ensure_ascii=True)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


_SHARED_CSS = """
:root {
  --bg: #F6F7FA;
  --surface: #FFFFFF;
  --tint: #EEF1F7;
  --border: #D9E0EC;
  --border-strong: #BAC6DA;
  --ink: #121826;
  --muted: #4C5870;
  --accent: #2753D6;
  --accent-soft: #E8EEFD;
  --emerald: #0E845A;
  --emerald-soft: #E3F5EE;
  --amber: #B96B0A;
  --amber-soft: #FDF2E1;
  --rust: #A85434;
  --rust-soft: #F9EAE4;
  --crimson: #C42539;
  --crimson-soft: #FCE6E9;
  --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
}
[data-theme="dark"] {
  --bg: #0C1018;
  --surface: #121826;
  --tint: #1A2235;
  --border: #253049;
  --border-strong: #374667;
  --ink: #EDF1F8;
  --muted: #9BA8C2;
  --accent: #6891FF;
  --accent-soft: #1B294E;
  --emerald: #34CC95;
  --emerald-soft: #133128;
  --amber: #F0AC46;
  --amber-soft: #352712;
  --rust: #E08A68;
  --rust-soft: #342119;
  --crimson: #F36475;
  --crimson-soft: #3B171D;
}
*, *::before, *::after { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: var(--font-sans);
  font-size: 14px;
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
  overflow-x: hidden;
}
[data-theme="dark"] body { font-weight: 500; }
.mono {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums slashed-zero;
}
.num { font-variant-numeric: tabular-nums; }
.shell {
  max-width: 1320px;
  margin-inline: auto;
  padding: 24px 28px 56px;
}
.topbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 24px;
}
.brand-block h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  text-wrap: balance;
}
.brand-meta {
  margin-top: 4px;
  color: var(--muted);
  font-size: 13px;
}
.top-controls {
  display: flex;
  align-items: center;
  gap: 10px;
}
.verdict-tag {
  display: inline-flex;
  align-items: center;
  padding: 6px 12px;
  border-radius: 5px;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.04em;
  white-space: nowrap;
}
.verdict-PASS { background: var(--emerald-soft); color: var(--emerald); border: 1px solid var(--emerald); }
.verdict-WARN { background: var(--amber-soft); color: var(--amber); border: 1px solid var(--amber); }
.verdict-FAIL { background: var(--crimson-soft); color: var(--crimson); border: 1px solid var(--crimson); }
.btn {
  appearance: none;
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--ink);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 600;
  padding: 7px 13px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
  min-height: 36px;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.btn:hover { background: var(--tint); }
.btn.active {
  background: var(--accent);
  border-color: var(--accent);
  color: #FFFFFF;
}
.btn:focus-visible, input:focus-visible, select:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
.section {
  margin-bottom: 28px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 20px 22px;
}
.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--border);
}
.section-head h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.01em;
}
.section-sub {
  color: var(--muted);
  font-size: 12.5px;
}
.exec-grid {
  display: grid;
  grid-template-columns: 200px minmax(0, 1fr);
  gap: 24px;
  align-items: center;
}
.exec-grid > *, .two-col > * { min-width: 0; }
.ring-wrap {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border-right: 1px solid var(--border);
  padding-right: 20px;
}
.pillar-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 18px;
}
.pillar-item-head {
  display: flex;
  justify-content: space-between;
  font-size: 12.5px;
  font-weight: 600;
  margin-bottom: 6px;
}
.bar-track {
  width: 100%;
  height: 8px;
  border-radius: 4px;
  background: var(--tint);
  overflow: hidden;
}
.bar-fill {
  height: 100%;
  border-radius: 4px;
}
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}
.kpi-cell {
  background: var(--tint);
  border: 1px solid var(--border);
  border-radius: 7px;
  padding: 10px 13px;
  min-width: 0;
}
.kpi-label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--muted);
  margin-bottom: 3px;
}
.kpi-value {
  font-size: 19px;
  font-weight: 700;
  line-height: 1.2;
}
.kpi-note {
  font-size: 11.5px;
  color: var(--muted);
  margin-top: 2px;
}
.split-bar {
  display: flex;
  width: 100%;
  height: 20px;
  border-radius: 5px;
  overflow: hidden;
  background: var(--tint);
  border: 1px solid var(--border);
}
.split-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin-top: 10px;
  font-size: 12px;
  color: var(--muted);
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.swatch {
  width: 10px;
  height: 10px;
  border-radius: 2px;
  display: inline-block;
}
.two-col {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: 20px;
}
.heatmap-wrap {
  overflow-x: auto;
}
.heatmap-grid {
  display: grid;
  grid-template-columns: 44px repeat(24, minmax(22px, 1fr));
  gap: 2px;
  align-items: center;
  min-width: 620px;
}
.hm-hdr {
  text-align: center;
  font-size: 10.5px;
  color: var(--muted);
  padding-bottom: 4px;
}
.hm-day {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--muted);
  padding-right: 6px;
  text-align: right;
}
.hm-cell {
  height: 24px;
  border-radius: 3px;
  border: 1px solid transparent;
  cursor: pointer;
  font-size: 9.5px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  background: var(--tint);
  color: var(--ink);
  transition: border-color 120ms ease, opacity 120ms ease;
}
.hm-cell:hover, .hm-cell.selected {
  border-color: var(--ink);
}
.hm-inspector {
  margin-top: 12px;
  padding: 10px 12px;
  background: var(--tint);
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 12.5px;
  color: var(--muted);
}
.timeline-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.day-row {
  display: grid;
  grid-template-columns: 98px minmax(0, 1fr) 128px;
  gap: 10px;
  align-items: center;
  padding: 5px 6px;
  border-radius: 6px;
  cursor: pointer;
  border: 1px solid transparent;
}
.day-row:hover, .day-row.selected {
  background: var(--tint);
  border-color: var(--border);
}
.day-lbl {
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.day-track {
  display: flex;
  height: 18px;
  border-radius: 4px;
  overflow: hidden;
  background: var(--tint);
  border: 1px solid var(--border);
}
.day-stats {
  font-size: 11.5px;
  color: var(--muted);
  text-align: right;
  white-space: nowrap;
}
.day-drawer {
  margin-top: 12px;
  padding: 12px 14px;
  background: var(--tint);
  border: 1px solid var(--border);
  border-radius: 7px;
  font-size: 12.5px;
}
.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 14px;
}
.search-input {
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--ink);
  border-radius: 6px;
  padding: 7px 11px;
  font-size: 13px;
  min-height: 36px;
  min-width: 220px;
  flex: 1 1 220px;
}
.table-wrap {
  overflow-x: auto;
}
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
th, td {
  text-align: left;
  padding: 9px 10px;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}
th {
  font-size: 11.5px;
  font-weight: 700;
  color: var(--muted);
  background: var(--tint);
  white-space: nowrap;
}
.sev-tag {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  white-space: nowrap;
}
.sev-high, .st-NEW, .st-EXPANDED { background: var(--crimson-soft); color: var(--crimson); }
.sev-medium, .st-WARN { background: var(--amber-soft); color: var(--amber); }
.sev-low, .st-REMOVED, .st-REDUCED { background: var(--emerald-soft); color: var(--emerald); }
.st-UNCHANGED { background: var(--tint); color: var(--muted); }
.finding-examples {
  margin: 6px 0 0;
  padding-left: 16px;
  color: var(--muted);
  font-size: 12px;
}
.finding-rec {
  margin-top: 4px;
  color: var(--ink);
  font-size: 12.5px;
}
.diff-bars {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 10px;
  margin-top: 8px;
}
.diff-day-col {
  background: var(--tint);
  border: 1px solid var(--border);
  border-radius: 7px;
  padding: 10px;
  text-align: center;
}
.diff-val {
  font-size: 16px;
  font-weight: 700;
  margin-top: 4px;
}
.delta-pos-bad { color: var(--crimson); }
.delta-neg-good { color: var(--emerald); }
.delta-flat { color: var(--muted); }
.footer {
  margin-top: 28px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
  color: var(--muted);
  font-size: 12px;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 10px;
}
@media (max-width: 960px) {
  .exec-grid, .two-col { grid-template-columns: 1fr; }
  .ring-wrap { border-right: none; border-bottom: 1px solid var(--border); padding-right: 0; padding-bottom: 16px; }
  .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pillar-row { grid-template-columns: 1fr; }
  .diff-bars { grid-template-columns: repeat(4, minmax(0, 1fr)); }
}
@media (max-width: 600px) {
  .shell { padding: 14px 14px 40px; }
  .kpi-strip { grid-template-columns: 1fr; }
  .day-row { grid-template-columns: 82px minmax(0, 1fr); }
  .day-stats { display: none; }
}
"""


def render_audit_html(report: AuditReport, shield_plan: ShieldPlan | None = None) -> str:
    """Render the complete self-contained offline HTML5 Calendar X-Ray Studio."""
    s = report.summary
    payload = report.to_dict()
    if shield_plan is not None:
        payload["shield_plan"] = shield_plan.to_dict()
    else:
        payload["shield_plan"] = None

    title_text = f"TimePrism X-Ray Studio -- {', '.join(s.source_files)}"
    safe_title = html.escape(title_text, quote=True)
    safe_meta = html.escape(
        f"{', '.join(s.source_files)} | {s.window_start} to {s.window_end} | {s.timezone_name}",
        quote=True,
    )
    safe_verdict = html.escape(f"{s.verdict} / {s.grade}", quote=True)
    verdict_cls = html.escape(f"verdict-{s.verdict}", quote=True)
    data_json = _safe_json(payload)

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<style>{_SHARED_CSS}</style>
</head>
<body>
<main class="shell">
  <header class="topbar">
    <div class="brand-block">
      <h1>TimePrism Calendar Forensics Studio</h1>
      <div class="brand-meta mono">{safe_meta}</div>
    </div>
    <div class="top-controls">
      <span class="verdict-tag {verdict_cls}">{safe_verdict}</span>
      <button type="button" class="btn" id="themeToggle">Dark Theme</button>
    </div>
  </header>

  <section class="section" aria-label="Executive Focus Summary">
    <div class="section-head">
      <h2>Focus Health &amp; Work-Capacity Budget</h2>
      <span class="section-sub mono" id="execWindowSub"></span>
    </div>
    <div class="exec-grid">
      <div class="ring-wrap" id="scoreRingMount"></div>
      <div>
        <div class="pillar-row" id="pillarMount"></div>
        <div class="kpi-strip" id="kpiMount"></div>
        <div class="section-sub" style="margin-bottom:6px;font-weight:600" id="splitHeader"></div>
        <div class="split-bar" id="splitBarMount"></div>
        <div class="split-legend" id="splitLegendMount"></div>
      </div>
    </div>
  </section>

  <section class="section" aria-label="Circadian Heatmap and Daily Timeline">
    <div class="section-head">
      <h2>7x24 Circadian Density &amp; Swiss-Cheese Workweek</h2>
      <span class="section-sub">Click any heatmap hour or workday bar to inspect detailed segments</span>
    </div>
    <div class="two-col">
      <div>
        <div class="heatmap-wrap" id="heatmapMount"></div>
        <div class="hm-inspector" id="hmInspector">Select any cell in the 7x24 matrix to inspect hour occupancy and overlapping meetings.</div>
      </div>
      <div>
        <div class="timeline-list" id="timelineMount"></div>
        <div class="day-drawer" id="dayDrawer">Select any workday row to inspect deep-work blocks, context-switch tax, and shattered micro-gaps.</div>
      </div>
    </div>
  </section>

  <section class="section" aria-label="Schedule Diagnostics">
    <div class="section-head">
      <h2>16-Rule Forensics Diagnostics (TP001--TP016)</h2>
      <span class="section-sub" id="findingsCountSub"></span>
    </div>
    <div class="filter-bar" id="findingFilters"></div>
    <div class="table-wrap" id="findingsTableMount"></div>
  </section>

  <section class="section" aria-label="Recurring Series Cost Audit">
    <div class="section-head">
      <h2>Recurring Series Cost Leaderboard &amp; Zombie Audit</h2>
      <span class="section-sub" id="seriesCountSub"></span>
    </div>
    <div class="table-wrap" id="seriesTableMount"></div>
  </section>

  <section class="section" id="shieldSection" style="display:none" aria-label="Focus Shield Projection">
    <div class="section-head">
      <h2>Synthesized Focus-Shield Plan (Importable .ics)</h2>
      <span class="section-sub" id="shieldSub"></span>
    </div>
    <div class="kpi-strip" id="shieldKpis"></div>
    <div class="table-wrap" id="shieldTableMount"></div>
  </section>

  <section class="section" aria-label="Calendar Occurrences Explorer">
    <div class="section-head">
      <h2>Occurrence Explorer</h2>
      <span class="section-sub" id="occCountSub"></span>
    </div>
    <div class="filter-bar" id="occFilters"></div>
    <div class="table-wrap" id="occTableMount"></div>
  </section>

  <footer class="footer">
    <span>TimePrism v{html.escape(__version__)} -- Offline RFC 5545 Calendar Forensics &amp; Focus-Shield Studio</span>
    <span class="mono">Zero network calls | Zero external assets | Safe DOM rendering</span>
  </footer>
</main>

<script id="tp-data" type="application/json">{data_json}</script>
<script>
(function () {{
  "use strict";
  const DATA = JSON.parse(document.getElementById("tp-data").textContent);
  const S = DATA.summary;
  const CFG = DATA.config;
  const DAYS_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

  function el(tag, props, text) {{
    const node = document.createElement(tag);
    if (props) {{
      for (const [k, v] of Object.entries(props)) {{
        if (v === null || v === undefined) continue;
        if (k === "className") node.className = v;
        else if (k === "style") node.setAttribute("style", v);
        else node.setAttribute(k, String(v));
      }}
    }}
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }}

  function svgEl(tag, attrs, text) {{
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (attrs) {{
      for (const [k, v] of Object.entries(attrs)) {{
        node.setAttribute(k, String(v));
      }}
    }}
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }}

  function fmtMoney(val) {{
    return S.currency + " " + Math.round(val).toLocaleString("en-US");
  }}

  function fmtMin(m) {{
    const hh = String(Math.floor(m / 60)).padStart(2, "0");
    const mm = String(m % 60).padStart(2, "0");
    return hh + ":" + mm;
  }}

  function colorForScore(v) {{
    if (v >= 80) return "var(--emerald)";
    if (v >= 60) return "var(--amber)";
    return "var(--crimson)";
  }}

  // Theme toggle
  const toggleBtn = document.getElementById("themeToggle");
  toggleBtn.addEventListener("click", () => {{
    const root = document.documentElement;
    const isDark = root.getAttribute("data-theme") === "dark";
    root.setAttribute("data-theme", isDark ? "light" : "dark");
    toggleBtn.textContent = isDark ? "Dark Theme" : "Light Theme";
  }});

  // Executive header
  document.getElementById("execWindowSub").textContent =
    S.workdays_count + " workdays | " + S.timed_meetings + " meetings | " + S.work_capacity_hours + "h work capacity";

  // Score Ring SVG
  (function renderRing() {{
    const mount = document.getElementById("scoreRingMount");
    const r = 64, cx = 80, cy = 80;
    const circ = 2 * Math.PI * r;
    const dash = circ * (Math.max(0, Math.min(100, S.composite_score)) / 100);
    const col = colorForScore(S.composite_score);
    const svg = svgEl("svg", {{ viewBox: "0 0 160 160", width: 152, height: 152, role: "img", "aria-label": "Composite Focus Score" }});
    svg.appendChild(svgEl("circle", {{ cx, cy, r, fill: "none", stroke: "var(--tint)", "stroke-width": 12 }}));
    svg.appendChild(svgEl("circle", {{
      cx, cy, r, fill: "none", stroke: col, "stroke-width": 12,
      "stroke-dasharray": dash.toFixed(2) + " " + circ.toFixed(2),
      "stroke-linecap": "round",
      transform: "rotate(-90 " + cx + " " + cy + ")"
    }}));
    svg.appendChild(svgEl("text", {{ x: cx, y: cy + 6, "text-anchor": "middle", "font-size": 30, "font-weight": 700, fill: "var(--ink)" }}, S.composite_score.toFixed(1)));
    svg.appendChild(svgEl("text", {{ x: cx, y: cy + 25, "text-anchor": "middle", "font-size": 11, "font-weight": 600, fill: "var(--muted)" }}, "OUT OF 100"));
    const cap = el("div", {{ className: "brand-meta num", style: "text-align:center;margin-top:6px" }}, S.deep_blocks_per_week.toFixed(1) + " deep blocks / week");
    mount.replaceChildren(svg, cap);
  }})();

  // Pillars
  (function renderPillars() {{
    const mount = document.getElementById("pillarMount");
    const items = [
      ["Focus Integrity (45%)", S.focus_score],
      ["Schedule Hygiene (30%)", S.hygiene_score],
      ["Boundary Health (25%)", S.boundary_score]
    ];
    const nodes = items.map(([label, score]) => {{
      const wrap = el("div");
      const hd = el("div", {{ className: "pillar-item-head" }});
      hd.appendChild(el("span", null, label));
      hd.appendChild(el("span", {{ className: "mono" }}, score.toFixed(1)));
      const track = el("div", {{ className: "bar-track" }});
      track.appendChild(el("div", {{ className: "bar-fill", style: "width:" + Math.max(0, Math.min(100, score)) + "%;background:" + colorForScore(score) }}));
      wrap.appendChild(hd);
      wrap.appendChild(track);
      return wrap;
    }});
    mount.replaceChildren(...nodes);
  }})();

  // KPI strip
  (function renderKpis() {{
    const mount = document.getElementById("kpiMount");
    const cells = [
      ["Fragmentation Index", S.fragmentation_index.toFixed(1) + " / 100", "Lower means cleaner Maker blocks"],
      ["Annualized Meeting Burn", fmtMoney(S.annualized_meeting_cost), S.annualized_meeting_hours.toFixed(0) + "h/yr at " + S.currency + " " + S.hourly_rate + "/h"],
      ["Marathons / Conflicts", S.marathon_chains + " / " + S.conflict_pairs, S.lunch_blocked_days + " lunch-blocked day(s)"],
      ["After-Hours & Weekend", (S.after_hours_hours + S.weekend_hours).toFixed(1) + "h", "Outside " + CFG.work_start + "--" + CFG.work_end]
    ];
    mount.replaceChildren(...cells.map(([lbl, val, note]) => {{
      const c = el("div", {{ className: "kpi-cell" }});
      c.appendChild(el("div", {{ className: "kpi-label" }}, lbl));
      c.appendChild(el("div", {{ className: "kpi-value num" }}, val));
      c.appendChild(el("div", {{ className: "kpi-note" }}, note));
      return c;
    }}));
  }})();

  // Work-capacity stacked split bar
  (function renderSplit() {{
    const cap = S.work_capacity_hours;
    const coreMtg = S.in_work_meeting_hours !== undefined ? S.in_work_meeting_hours : S.meeting_hours;
    const deepF = cap > 0 ? Math.min(1, S.deep_work_hours / cap) : 0;
    const meetF = cap > 0 ? Math.min(Math.max(0, 1 - deepF), coreMtg / cap) : 0;
    const taxF = cap > 0 ? Math.min(Math.max(0, 1 - deepF - meetF), S.switch_tax_hours / cap) : 0;
    const deadF = cap > 0 ? Math.min(Math.max(0, 1 - deepF - meetF - taxF), S.dead_gap_hours / cap) : 0;
    const shalF = cap > 0 ? Math.max(0, 1 - deepF - meetF - taxF - deadF) : 0;
    const shalH = cap > 0 ? Math.max(0, cap - S.deep_work_hours - coreMtg - S.switch_tax_hours - S.dead_gap_hours) : 0;

    document.getElementById("splitHeader").textContent =
      "Work-Capacity Allocation (" + S.work_capacity_hours.toFixed(1) + "h across " + S.workdays_count + " workdays)";

    const segs = [
      ["Deep Work (>=" + CFG.deep_block_min + "m)", deepF, "var(--emerald)", S.deep_work_hours.toFixed(1) + "h"],
      ["Core Meetings", meetF, "var(--accent)", coreMtg.toFixed(1) + "h"],
      ["Switch Tax", taxF, "var(--amber)", S.switch_tax_hours.toFixed(1) + "h"],
      ["Dead Gaps (<" + CFG.dead_gap_max_min + "m)", deadF, "var(--rust)", S.dead_gap_hours.toFixed(1) + "h"],
      ["Shallow Open", shalF, "var(--border-strong)", shalH.toFixed(1) + "h"]
    ];
    const bar = document.getElementById("splitBarMount");
    bar.replaceChildren(...segs.filter(x => x[1] > 0.002).map(([lbl, frac, col, hrs]) =>
      el("div", {{ style: "width:" + (frac * 100).toFixed(2) + "%;background:" + col, title: lbl + ": " + hrs }})
    ));
    const leg = document.getElementById("splitLegendMount");
    leg.replaceChildren(...segs.map(([lbl, frac, col, hrs]) => {{
      const item = el("span", {{ className: "legend-item num" }});
      item.appendChild(el("span", {{ className: "swatch", style: "background:" + col }}));
      item.appendChild(document.createTextNode(lbl + ": " + hrs + " (" + (frac * 100).toFixed(0) + "%)"));
      return item;
    }}));
  }})();

  // 7x24 Circadian Heatmap
  (function renderHeatmap() {{
    const mount = document.getElementById("heatmapMount");
    const inspector = document.getElementById("hmInspector");
    const grid = el("div", {{ className: "heatmap-grid" }});
    const wsHr = parseInt(CFG.work_start.split(":")[0], 10);
    const weParts = CFG.work_end.split(":");
    const weHr = Math.max(wsHr + 1, Math.ceil((parseInt(weParts[0], 10) * 60 + parseInt(weParts[1] || "0", 10)) / 60));
    const workdaysSet = new Set(CFG.workdays);

    // Pre-index meetings onto every local (weekday, hour) they cover, including overnight/multi-day spans
    const cellMeetings = Array.from({{ length: 7 }}, () => Array.from({{ length: 24 }}, () => []));
    function parseLocalParts(iso) {{
      const y = parseInt(iso.slice(0, 4), 10);
      const m = parseInt(iso.slice(5, 7), 10) - 1;
      const d = parseInt(iso.slice(8, 10), 10);
      const hh = parseInt(iso.slice(11, 13), 10);
      const mm = parseInt(iso.slice(14, 16), 10);
      return Date.UTC(y, m, d, hh, mm, 0);
    }}
    for (const o of DATA.occurrences) {{
      if (!o.is_meeting || o.all_day) continue;
      const startMs = parseLocalParts(o.start);
      const endMs = parseLocalParts(o.end);
      if (!(endMs > startMs)) continue;
      // Walk hour buckets from floor(start) to end (capped at 168h for safety)
      let curMs = startMs - (startMs % 3600000);
      let guard = 0;
      while (curMs < endMs && guard < 168) {{
        guard++;
        const dt = new Date(curMs);
        const jsWd = dt.getUTCDay();
        const pyWd = (jsWd + 6) % 7; // Mon=0..Sun=6
        const hr = dt.getUTCHours();
        cellMeetings[pyWd][hr].push(o);
        curMs += 3600000;
      }}
    }}

    grid.appendChild(el("div", {{ className: "hm-hdr" }}, ""));
    for (let h = 0; h < 24; h++) {{
      grid.appendChild(el("div", {{ className: "hm-hdr mono" }}, String(h).padStart(2, "0")));
    }}

    let selectedBtn = null;
    for (let wd = 0; wd < 7; wd++) {{
      grid.appendChild(el("div", {{ className: "hm-day" }}, DAYS_NAMES[wd]));
      const isWorkday = workdaysSet.has(wd);
      for (let h = 0; h < 24; h++) {{
        const pct = DATA.heatmap[wd][h];
        const afterH = !isWorkday || h < wsHr || h >= weHr;
        let bg = "var(--tint)";
        let fg = "var(--muted)";
        if (pct > 1) {{
          if (afterH) {{
            bg = pct >= 50 ? "var(--crimson)" : "var(--crimson-soft)";
            fg = pct >= 50 ? "#FFFFFF" : "var(--crimson)";
          }} else if (pct >= 65) {{
            bg = "var(--accent)";
            fg = "#FFFFFF";
          }} else if (pct >= 30) {{
            bg = "var(--accent-soft)";
            fg = "var(--accent)";
          }} else {{
            bg = "var(--accent-soft)";
            fg = "var(--muted)";
          }}
        }}
        const btn = el("button", {{
          type: "button",
          className: "hm-cell mono",
          style: "background:" + bg + ";color:" + fg,
          title: DAYS_NAMES[wd] + " " + String(h).padStart(2, "0") + ":00 (" + Math.round(pct) + "%)"
        }}, pct >= 15 ? String(Math.round(pct)) : "");
        btn.addEventListener("click", () => {{
          if (selectedBtn) selectedBtn.classList.remove("selected");
          btn.classList.add("selected");
          selectedBtn = btn;
          const matching = cellMeetings[wd][h];
          const heading = el("strong", {{ className: "mono" }}, DAYS_NAMES[wd] + " " + String(h).padStart(2, "0") + ":00--" + String((h + 1) % 24).padStart(2, "0") + ":00 (" + pct.toFixed(0) + "% average density" + (afterH ? ", outside core hours" : "") + ")");
          const body = el("div", {{ style: "margin-top:4px" }},
            matching.length
              ? "Meetings observed in this slot: " + matching.slice(0, 6).map(m => m.summary + " (" + m.date + ")").join("; ")
              : "Open hour across the audited window."
          );
          inspector.replaceChildren(heading, body);
        }});
        grid.appendChild(btn);
      }}
    }}
    mount.replaceChildren(grid);
  }})();

  // Swiss-Cheese Daily Workweek Timeline
  (function renderTimeline() {{
    const mount = document.getElementById("timelineMount");
    const drawer = document.getElementById("dayDrawer");
    const workdays = DATA.days.filter(d => d.is_workday).slice(0, 14);
    const segColors = {{
      DEEP_WORK: "var(--emerald)",
      MEETING: "var(--accent)",
      CONFLICT: "var(--crimson)",
      SWITCH_TAX: "var(--amber)",
      DEAD_GAP: "var(--rust)",
      SHALLOW_OPEN: "var(--border)"
    }};
    let selectedRow = null;
    const rows = workdays.map(day => {{
      const span = Math.max(1, day.work_end_min - day.work_start_min);
      const row = el("div", {{ className: "day-row", tabindex: "0", role: "button" }});
      row.appendChild(el("div", {{ className: "day-lbl mono" }}, day.weekday + " " + day.date.slice(5)));
      const track = el("div", {{ className: "day-track" }});
      for (const seg of day.segments) {{
        const w = (seg.duration_min / span) * 100;
        track.appendChild(el("div", {{
          style: "width:" + w.toFixed(2) + "%;background:" + (segColors[seg.kind] || "var(--border)"),
          title: seg.label + " (" + fmtMin(seg.start_min) + "--" + fmtMin(seg.end_min) + ")"
        }}));
      }}
      row.appendChild(track);
      row.appendChild(el("div", {{ className: "day-stats mono" }}, (day.deep_work_min / 60).toFixed(1) + "h deep / " + (day.meeting_min / 60).toFixed(1) + "h mtg"));

      const showDetail = () => {{
        if (selectedRow) selectedRow.classList.remove("selected");
        row.classList.add("selected");
        selectedRow = row;
        const head = el("strong", {{ className: "mono" }},
          day.weekday + " " + day.date + " | Deep: " + (day.deep_work_min / 60).toFixed(1) + "h (" + day.deep_blocks_count + " block(s)) | " +
          "Meetings: " + (day.meeting_min / 60).toFixed(1) + "h | Tax: " + Math.round(day.switch_tax_min) + "m | Dead Gaps: " + Math.round(day.dead_gap_min) + "m" +
          (day.lunch_blocked ? " | LUNCH BLOCKED" : "")
        );
        const list = el("ul", {{ className: "finding-examples" }});
        for (const seg of day.segments) {{
          list.appendChild(el("li", {{ className: "mono" }}, fmtMin(seg.start_min) + "--" + fmtMin(seg.end_min) + " [" + seg.kind + "] " + seg.label));
        }}
        drawer.replaceChildren(head, list);
      }};
      row.addEventListener("click", showDetail);
      row.addEventListener("keydown", ev => {{ if (ev.key === "Enter" || ev.key === " ") {{ ev.preventDefault(); showDetail(); }} }});
      return row;
    }});
    if (rows.length === 0) {{
      mount.replaceChildren(el("div", {{ className: "brand-meta" }}, "No workdays found in window."));
    }} else {{
      mount.replaceChildren(...rows);
    }}
  }})();

  // Diagnostics Ledger with filters
  (function renderFindings() {{
    const filterMount = document.getElementById("findingFilters");
    const tblMount = document.getElementById("findingsTableMount");
    const sub = document.getElementById("findingsCountSub");
    let activeSev = "all";
    let activePillar = "all";

    function draw() {{
      const rows = DATA.findings.filter(f =>
        (activeSev === "all" || f.severity === activeSev) &&
        (activePillar === "all" || f.pillar === activePillar)
      );
      sub.textContent = rows.length + " of " + DATA.findings.length + " triggered rule(s)";
      if (rows.length === 0) {{
        tblMount.replaceChildren(el("div", {{ className: "brand-meta" }}, "No findings match the current filter."));
        return;
      }}
      const tbl = el("table");
      const thead = el("thead");
      const htr = el("tr");
      for (const h of ["Rule", "Severity", "Pillar", "Diagnosis & Remediation", "Penalty"]) {{
        htr.appendChild(el("th", null, h));
      }}
      thead.appendChild(htr);
      tbl.appendChild(thead);

      const tbody = el("tbody");
      for (const f of rows) {{
        const tr = el("tr");
        tr.appendChild(el("td", {{ className: "mono", style: "font-weight:700" }}, f.rule_id));
        const sevTd = el("td");
        sevTd.appendChild(el("span", {{ className: "sev-tag sev-" + f.severity }}, f.severity));
        tr.appendChild(sevTd);
        tr.appendChild(el("td", {{ style: "text-transform:capitalize" }}, f.pillar));

        const descTd = el("td");
        descTd.appendChild(el("strong", null, f.title));
        descTd.appendChild(el("div", {{ style: "color:var(--muted);margin-top:2px" }}, f.detail));
        descTd.appendChild(el("div", {{ className: "finding-rec" }}, "Action: " + f.recommendation));
        if (f.examples && f.examples.length) {{
          const ul = el("ul", {{ className: "finding-examples" }});
          for (const ex of f.examples) ul.appendChild(el("li", {{ className: "mono" }}, ex));
          descTd.appendChild(ul);
        }}
        tr.appendChild(descTd);
        tr.appendChild(el("td", {{ className: "mono", style: "font-weight:700;color:var(--crimson);white-space:nowrap" }}, "-" + Math.round(f.penalty) + " pts"));
        tbody.appendChild(tr);
      }}
      tbl.appendChild(tbody);
      tblMount.replaceChildren(tbl);
    }}

    const sevSpecs = [["all", "All Severities"], ["high", "High"], ["medium", "Medium"], ["low", "Low"]];
    const pilSpecs = [["all", "All Pillars"], ["focus", "Focus"], ["hygiene", "Hygiene"], ["boundary", "Boundary"]];
    const sevBtns = [];
    const pilBtns = [];

    for (const [k, lbl] of sevSpecs) {{
      const b = el("button", {{ type: "button", className: "btn" + (k === "all" ? " active" : "") }}, lbl);
      b.addEventListener("click", () => {{
        activeSev = k;
        sevBtns.forEach(x => x.classList.remove("active"));
        b.classList.add("active");
        draw();
      }});
      sevBtns.push(b);
    }}
    for (const [k, lbl] of pilSpecs) {{
      const b = el("button", {{ type: "button", className: "btn" + (k === "all" ? " active" : "") }}, lbl);
      b.addEventListener("click", () => {{
        activePillar = k;
        pilBtns.forEach(x => x.classList.remove("active"));
        b.classList.add("active");
        draw();
      }});
      pilBtns.push(b);
    }}
    filterMount.replaceChildren(...sevBtns, el("span", {{ style: "width:10px" }}), ...pilBtns);
    draw();
  }})();

  // Recurring Series Table
  (function renderSeries() {{
    const mount = document.getElementById("seriesTableMount");
    const sub = document.getElementById("seriesCountSub");
    const zombies = DATA.series.filter(x => x.is_zombie).length;
    sub.textContent = DATA.series.length + " recurring series (" + zombies + " flagged as Zombie)";
    if (DATA.series.length === 0) {{
      mount.replaceChildren(el("div", {{ className: "brand-meta" }}, "No recurring meeting series observed in this window."));
      return;
    }}
    const tbl = el("table");
    const thead = el("thead");
    const htr = el("tr");
    for (const h of ["Recurring Series", "Instances", "Avg Dur", "Participants", "Non-Accepted", "Agenda", "Annual Hours", "Annual Cost", "Status"]) {{
      htr.appendChild(el("th", null, h));
    }}
    thead.appendChild(htr);
    tbl.appendChild(thead);
    const tbody = el("tbody");
    for (const sr of DATA.series) {{
      const tr = el("tr");
      tr.appendChild(el("td", {{ style: "font-weight:600" }}, sr.title));
      tr.appendChild(el("td", {{ className: "mono" }}, sr.instances));
      tr.appendChild(el("td", {{ className: "mono" }}, Math.round(sr.avg_duration_min) + "m"));
      tr.appendChild(el("td", {{ className: "mono" }}, sr.avg_attendees.toFixed(1)));
      tr.appendChild(el("td", {{ className: "mono" }}, Math.round(sr.declined_rate_pct + sr.unanswered_rate_pct) + "%"));
      tr.appendChild(el("td", null, sr.has_agenda ? "Present" : "Missing"));
      tr.appendChild(el("td", {{ className: "mono" }}, sr.annualized_hours.toFixed(0) + "h"));
      tr.appendChild(el("td", {{ className: "mono", style: "font-weight:700" }}, fmtMoney(sr.annualized_cost)));
      const stTd = el("td");
      stTd.appendChild(el("span", {{ className: "sev-tag " + (sr.is_zombie ? "sev-high" : "sev-low") }}, sr.is_zombie ? "Zombie" : "Active"));
      tr.appendChild(stTd);
      tbody.appendChild(tr);
    }}
    tbl.appendChild(tbody);
    mount.replaceChildren(tbl);
  }})();

  // Optional Focus Shield section
  (function renderShield() {{
    const plan = DATA.shield_plan;
    if (!plan || !plan.blocks || plan.blocks.length === 0) return;
    document.getElementById("shieldSection").style.display = "block";
    document.getElementById("shieldSub").textContent =
      "Preference: " + plan.preference + " | Target: " + plan.target_deep_hours_per_day + "h/day | Projected score: " + plan.baseline_score + " -> " + plan.projected_score;
    const kpiMount = document.getElementById("shieldKpis");
    const cells = [
      ["Deep-Work Shields", plan.deep_work_blocks_added + " blocks", plan.protected_deep_hours.toFixed(1) + "h defended"],
      ["Lunch Shields", plan.lunch_shields_added + " blocks", plan.protected_lunch_hours.toFixed(1) + "h midday breaks"],
      ["Recovery Buffers", plan.recovery_buffers_added + " blocks", plan.protected_buffer_hours.toFixed(1) + "h post-marathon"],
      ["Projected Focus Score", plan.projected_score.toFixed(1) + " / 100", "From baseline " + plan.baseline_score.toFixed(1)]
    ];
    kpiMount.replaceChildren(...cells.map(([l, v, n]) => {{
      const c = el("div", {{ className: "kpi-cell" }});
      c.appendChild(el("div", {{ className: "kpi-label" }}, l));
      c.appendChild(el("div", {{ className: "kpi-value num" }}, v));
      c.appendChild(el("div", {{ className: "kpi-note" }}, n));
      return c;
    }}));
    const tbl = el("table");
    const thead = el("thead");
    const htr = el("tr");
    for (const h of ["Date", "Day", "Shield Type", "Window", "Duration", "Summary"]) htr.appendChild(el("th", null, h));
    thead.appendChild(htr);
    tbl.appendChild(thead);
    const tbody = el("tbody");
    for (const b of plan.blocks.slice(0, 30)) {{
      const tr = el("tr");
      tr.appendChild(el("td", {{ className: "mono" }}, b.date));
      tr.appendChild(el("td", null, b.weekday));
      tr.appendChild(el("td", {{ className: "mono" }}, b.kind));
      tr.appendChild(el("td", {{ className: "mono" }}, b.start.slice(11, 16) + "--" + b.end.slice(11, 16)));
      tr.appendChild(el("td", {{ className: "mono" }}, b.duration_min + "m"));
      tr.appendChild(el("td", null, b.summary));
      tbody.appendChild(tr);
    }}
    tbl.appendChild(tbody);
    document.getElementById("shieldTableMount").replaceChildren(tbl);
  }})();

  // Occurrence Explorer with live filter
  (function renderOccurrences() {{
    const filterMount = document.getElementById("occFilters");
    const tblMount = document.getElementById("occTableMount");
    const sub = document.getElementById("occCountSub");
    let mode = "all";
    let query = "";

    const search = el("input", {{ type: "search", className: "search-input", placeholder: "Search event title, date, or location..." }});
    search.addEventListener("input", () => {{ query = search.value.trim().toLowerCase(); draw(); }});

    const modes = [["all", "All"], ["meeting", "Meetings"], ["recurring", "Recurring"], ["conflict", "Conflicts"], ["after", "After-Hours"]];
    const btns = [];
    for (const [k, lbl] of modes) {{
      const b = el("button", {{ type: "button", className: "btn" + (k === "all" ? " active" : "") }}, lbl);
      b.addEventListener("click", () => {{
        mode = k;
        btns.forEach(x => x.classList.remove("active"));
        b.classList.add("active");
        draw();
      }});
      btns.push(b);
    }}
    filterMount.replaceChildren(search, ...btns);

    function draw() {{
      const list = DATA.occurrences.filter(o => {{
        if (mode === "meeting" && !o.is_meeting) return false;
        if (mode === "recurring" && !o.is_recurring) return false;
        if (mode === "conflict" && !o.is_conflict) return false;
        if (mode === "after" && !(o.is_after_hours || o.is_weekend)) return false;
        if (query) {{
          const hay = (o.summary + " " + o.date + " " + o.location + " " + o.calendar_source).toLowerCase();
          if (!hay.includes(query)) return false;
        }}
        return true;
      }});
      sub.textContent = "Showing " + Math.min(list.length, 100) + " of " + list.length + " matching event(s)";
      const tbl = el("table");
      const thead = el("thead");
      const htr = el("tr");
      for (const h of ["Date", "Time", "Duration", "Summary", "Flags", "Est. Cost"]) htr.appendChild(el("th", null, h));
      thead.appendChild(htr);
      tbl.appendChild(thead);
      const tbody = el("tbody");
      for (const o of list.slice(0, 100)) {{
        const tr = el("tr");
        tr.appendChild(el("td", {{ className: "mono", style: "white-space:nowrap" }}, o.date + " " + o.weekday));
        tr.appendChild(el("td", {{ className: "mono", style: "white-space:nowrap" }}, o.all_day ? "All Day" : o.start.slice(11, 16) + "--" + o.end.slice(11, 16)));
        tr.appendChild(el("td", {{ className: "mono" }}, o.all_day ? "24h" : Math.round(o.duration_min) + "m"));
        tr.appendChild(el("td", null, o.summary));
        const flags = [];
        if (o.is_conflict) flags.push("CONFLICT");
        if (o.is_after_hours || o.is_weekend) flags.push("AFTER-HOURS");
        if (o.is_recurring) flags.push("RECURRING");
        if (o.is_focus_hold) flags.push("FOCUS HOLD");
        if (o.has_sensitive_data) flags.push("SENSITIVE");
        tr.appendChild(el("td", {{ className: "mono", style: "font-size:11.5px;color:var(--muted)" }}, flags.join(", ") || "Standard"));
        tr.appendChild(el("td", {{ className: "mono" }}, o.estimated_cost > 0 ? fmtMoney(o.estimated_cost) : "--"));
        tbody.appendChild(tr);
      }}
      tbl.appendChild(tbody);
      tblMount.replaceChildren(tbl);
    }}
    draw();
  }})();
}})();
</script>
</body>
</html>
"""


def render_diff_html(diff: DiffReport) -> str:
    """Render the self-contained offline HTML5 Policy-Impact Schedule Diff Studio."""
    safe_title = html.escape(f"TimePrism Diff Studio -- {diff.before_label} vs {diff.after_label}", quote=True)
    safe_meta = html.escape(
        f"{diff.before_label} ({diff.before_summary.window_start}..{diff.before_summary.window_end}) vs "
        f"{diff.after_label} ({diff.after_summary.window_start}..{diff.after_summary.window_end})",
        quote=True,
    )
    verdict_cls = html.escape(f"verdict-{diff.verdict}", quote=True)
    safe_verdict = html.escape(f"GATE {diff.verdict}", quote=True)
    data_json = _safe_json(diff.to_dict())

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<style>{_SHARED_CSS}</style>
</head>
<body>
<main class="shell">
  <header class="topbar">
    <div class="brand-block">
      <h1>TimePrism Policy &amp; Period Diff Studio</h1>
      <div class="brand-meta mono">{safe_meta}</div>
    </div>
    <div class="top-controls">
      <span class="verdict-tag {verdict_cls}">{safe_verdict}</span>
      <button type="button" class="btn" id="themeToggle">Dark Theme</button>
    </div>
  </header>

  <section class="section" aria-label="Diff KPI Summary">
    <div class="section-head">
      <h2>Normalized Weekly Comparison</h2>
      <span class="section-sub">Positive score and deep-work deltas are healthy; lower meeting load and cost are healthy</span>
    </div>
    <div class="kpi-strip" id="diffKpis"></div>
    <div class="two-col" style="margin-top:14px">
      <div id="regBox"></div>
      <div id="impBox"></div>
    </div>
  </section>

  <section class="section" aria-label="Weekday Redistribution">
    <div class="section-head">
      <h2>Weekday Meeting Load Shift (hours / week)</h2>
      <span class="section-sub">Detects whether a focus-day policy genuinely cut meetings or merely compressed them onto adjacent days</span>
    </div>
    <div class="diff-bars" id="weekdayBars"></div>
  </section>

  <section class="section" aria-label="Recurring Series Deltas">
    <div class="section-head">
      <h2>Recurring Series Changes</h2>
      <span class="section-sub" id="seriesDeltaSub"></span>
    </div>
    <div class="filter-bar" id="deltaFilters"></div>
    <div class="table-wrap" id="deltaTableMount"></div>
  </section>

  <footer class="footer">
    <span>TimePrism v{html.escape(__version__)} -- Offline Calendar Policy Diff Studio</span>
    <span class="mono">Zero network calls | Safe DOM rendering</span>
  </footer>
</main>

<script id="tp-diff" type="application/json">{data_json}</script>
<script>
(function () {{
  "use strict";
  const D = JSON.parse(document.getElementById("tp-diff").textContent);
  const B = D.before_summary;
  const A = D.after_summary;

  function el(tag, props, text) {{
    const node = document.createElement(tag);
    if (props) {{
      for (const [k, v] of Object.entries(props)) {{
        if (v === null || v === undefined) continue;
        if (k === "className") node.className = v;
        else if (k === "style") node.setAttribute("style", v);
        else node.setAttribute(k, String(v));
      }}
    }}
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }}

  const toggleBtn = document.getElementById("themeToggle");
  toggleBtn.addEventListener("click", () => {{
    const root = document.documentElement;
    const isDark = root.getAttribute("data-theme") === "dark";
    root.setAttribute("data-theme", isDark ? "light" : "dark");
    toggleBtn.textContent = isDark ? "Dark Theme" : "Light Theme";
  }});

  function fmtSign(v, suffix) {{
    return (v >= 0 ? "+" : "") + v.toFixed(1) + suffix;
  }}

  const kpis = [
    ["Focus Score Delta", fmtSign(D.score_delta, " pts"), B.composite_score + " to " + A.composite_score],
    ["Meeting Load Delta", fmtSign(D.meeting_load_delta_pct, "%"), B.meeting_load_pct + "% to " + A.meeting_load_pct + "%"],
    ["Deep Work Delta", (D.deep_work_delta_hours_week >= 0 ? "+" : "") + D.deep_work_delta_hours_week.toFixed(2) + " h/wk", "Uninterrupted maker blocks"],
    ["Annual Cost Delta", A.currency + " " + (D.annual_cost_delta >= 0 ? "+" : "") + Math.round(D.annual_cost_delta).toLocaleString("en-US"), "Projected yearly run-rate"]
  ];
  document.getElementById("diffKpis").replaceChildren(...kpis.map(([l, v, n]) => {{
    const c = el("div", {{ className: "kpi-cell" }});
    c.appendChild(el("div", {{ className: "kpi-label" }}, l));
    c.appendChild(el("div", {{ className: "kpi-value num" }}, v));
    c.appendChild(el("div", {{ className: "kpi-note" }}, n));
    return c;
  }}));

  function buildListCard(mountId, title, items, emptyMsg, accentVar) {{
    const mount = document.getElementById(mountId);
    const wrap = el("div", {{ style: "background:var(--tint);border:1px solid var(--border);border-radius:8px;padding:12px 14px" }});
    wrap.appendChild(el("strong", {{ style: "color:" + accentVar }}, title));
    if (!items.length) {{
      wrap.appendChild(el("div", {{ className: "brand-meta" }}, emptyMsg));
    }} else {{
      const ul = el("ul", {{ className: "finding-examples", style: "color:var(--ink)" }});
      for (const it of items) ul.appendChild(el("li", null, it));
      wrap.appendChild(ul);
    }}
    mount.replaceChildren(wrap);
  }}

  buildListCard("regBox", "Regressions (" + D.regressions.length + ")", D.regressions, "No threshold regressions detected.", "var(--crimson)");
  buildListCard("impBox", "Improvements (" + D.improvements.length + ")", D.improvements, "No major improvements detected.", "var(--emerald)");

  const wdMount = document.getElementById("weekdayBars");
  const wdOrder = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  wdMount.replaceChildren(...wdOrder.map(day => {{
    const val = D.weekday_meeting_deltas[day] || 0;
    const cls = val > 0.2 ? "delta-pos-bad" : (val < -0.2 ? "delta-neg-good" : "delta-flat");
    const col = el("div", {{ className: "diff-day-col" }});
    col.appendChild(el("div", {{ className: "kpi-label" }}, day));
    col.appendChild(el("div", {{ className: "diff-val mono " + cls }}, (val >= 0 ? "+" : "") + val.toFixed(2) + "h"));
    return col;
  }}));

  let activeStatus = "ALL";
  const fMount = document.getElementById("deltaFilters");
  const tMount = document.getElementById("deltaTableMount");
  const sub = document.getElementById("seriesDeltaSub");
  const statuses = ["ALL", "NEW", "EXPANDED", "REMOVED", "REDUCED", "UNCHANGED"];
  const btns = [];

  function drawTable() {{
    const rows = D.series_deltas.filter(s => activeStatus === "ALL" || s.status === activeStatus);
    sub.textContent = rows.length + " of " + D.series_deltas.length + " recurring series";
    if (!rows.length) {{
      tMount.replaceChildren(el("div", {{ className: "brand-meta" }}, "No recurring series match this filter."));
      return;
    }}
    const tbl = el("table");
    const thead = el("thead");
    const htr = el("tr");
    for (const h of ["Series", "Change", "Before (h/wk)", "After (h/wk)", "Delta (h/wk)", "Annual Cost Delta"]) htr.appendChild(el("th", null, h));
    thead.appendChild(htr);
    tbl.appendChild(thead);
    const tbody = el("tbody");
    for (const s of rows) {{
      const tr = el("tr");
      tr.appendChild(el("td", {{ style: "font-weight:600" }}, s.title));
      const stTd = el("td");
      stTd.appendChild(el("span", {{ className: "sev-tag st-" + s.status }}, s.status));
      tr.appendChild(stTd);
      tr.appendChild(el("td", {{ className: "mono" }}, s.before_hours_week.toFixed(2)));
      tr.appendChild(el("td", {{ className: "mono" }}, s.after_hours_week.toFixed(2)));
      tr.appendChild(el("td", {{ className: "mono" }}, (s.delta_hours_week >= 0 ? "+" : "") + s.delta_hours_week.toFixed(2)));
      tr.appendChild(el("td", {{ className: "mono", style: "font-weight:700" }}, A.currency + " " + (s.delta_annual_cost >= 0 ? "+" : "") + Math.round(s.delta_annual_cost).toLocaleString("en-US")));
      tbody.appendChild(tr);
    }}
    tbl.appendChild(tbody);
    tMount.replaceChildren(tbl);
  }}

  for (const st of statuses) {{
    const b = el("button", {{ type: "button", className: "btn" + (st === "ALL" ? " active" : "") }}, st);
    b.addEventListener("click", () => {{
      activeStatus = st;
      btns.forEach(x => x.classList.remove("active"));
      b.classList.add("active");
      drawTable();
    }});
    btns.push(b);
  }}
  fMount.replaceChildren(...btns);
  drawTable();
}})();
</script>
</body>
</html>
"""
