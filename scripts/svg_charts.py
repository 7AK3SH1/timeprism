"""Standalone embeddable SVG renderers for TimePrism (Focus Scorecard & 7x24 Circadian Heatmap)."""

from __future__ import annotations

import html
import math

from .analyzer import WEEKDAY_NAMES, parse_hhmm
from .models import AuditReport


def _esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def _verdict_color(verdict: str) -> str:
    if verdict == "PASS":
        return "#0F8A5F"
    if verdict == "WARN":
        return "#C8750D"
    return "#C92A3E"


def _heat_color(pct: float, is_after_hours: bool) -> str:
    if pct <= 1.0:
        return "#EEF1F7"
    if is_after_hours:
        if pct < 25:
            return "#F8D2D7"
        if pct < 55:
            return "#EB8A97"
        return "#C92A3E"
    if pct < 20:
        return "#D5E1FC"
    if pct < 45:
        return "#96B4F8"
    if pct < 70:
        return "#4E78EB"
    return "#2447B8"


def render_scorecard_svg(report: AuditReport) -> str:
    """Render a crisp 960x360 standalone SVG Focus Health Scorecard and Time-Split ledger."""
    s = report.summary
    accent = _verdict_color(s.verdict)

    # Circular progress ring geometry
    cx, cy, r = 112, 168, 66
    circumference = 2.0 * math.pi * r
    dash = circumference * (max(0.0, min(100.0, s.composite_score)) / 100.0)

    # Time split bar inside work capacity (exact in-workday budget; empty bar on 0-workday windows)
    if s.work_capacity_hours > 0.0:
        cap = s.work_capacity_hours
        in_work_mtg = s.in_work_meeting_hours
        deep_w = min(1.0, s.deep_work_hours / cap)
        meet_w = min(max(0.0, 1.0 - deep_w), in_work_mtg / cap)
        tax_w = min(max(0.0, 1.0 - deep_w - meet_w), s.switch_tax_hours / cap)
        dead_w = min(max(0.0, 1.0 - deep_w - meet_w - tax_w), s.dead_gap_hours / cap)
        shallow_w = max(0.0, 1.0 - deep_w - meet_w - tax_w - dead_w)
        shallow_h = max(0.0, cap - s.deep_work_hours - in_work_mtg - s.switch_tax_hours - s.dead_gap_hours)
    else:
        in_work_mtg = 0.0
        deep_w = meet_w = tax_w = dead_w = shallow_w = shallow_h = 0.0

    bar_x, bar_y, bar_w, bar_h = 228, 258, 692, 22
    seg_specs = [
        ("Deep Work", deep_w, "#0F8A5F", f"{s.deep_work_hours:.1f}h"),
        ("Core Meetings", meet_w, "#2F5CE0", f"{in_work_mtg:.1f}h"),
        ("Switch Tax", tax_w, "#C8750D", f"{s.switch_tax_hours:.1f}h"),
        ("Dead Gaps", dead_w, "#B85C38", f"{s.dead_gap_hours:.1f}h"),
        ("Shallow Open", shallow_w, "#CBD4E4", f"{shallow_h:.1f}h"),
    ]

    bar_rects: list[str] = []
    cur_x = float(bar_x)
    for label, frac, color, _hrs in seg_specs:
        w = frac * bar_w
        if w >= 1.0:
            bar_rects.append(
                f'<rect x="{cur_x:.1f}" y="{bar_y}" width="{w:.1f}" height="{bar_h}" fill="{color}">'
                f"<title>{_esc(label)}: {frac * 100:.1f}%</title></rect>"
            )
            cur_x += w

    legend_items: list[str] = []
    lx = bar_x
    for label, _frac, color, hrs in seg_specs:
        legend_items.append(
            f'<rect x="{lx}" y="294" width="10" height="10" rx="2" fill="{color}"/>'
            f'<text x="{lx + 15}" y="303" font-size="11.5" font-weight="500" fill="#37435A">'
            f"{_esc(label)} ({_esc(hrs)})</text>"
        )
        lx += 138

    pillars = [
        ("Focus Integrity (45%)", s.focus_score, 228),
        ("Schedule Hygiene (30%)", s.hygiene_score, 466),
        ("Boundary Health (25%)", s.boundary_score, 704),
    ]
    pillar_svg: list[str] = []
    for title, val, px in pillars:
        p_col = "#0F8A5F" if val >= 80 else ("#C8750D" if val >= 60 else "#C92A3E")
        fill_w = max(0.0, min(216.0, (val / 100.0) * 216.0))
        pillar_svg.append(
            f'<text x="{px}" y="112" font-size="12" font-weight="600" fill="#4E5A72">{_esc(title)}</text>'
            f'<text x="{px + 216}" y="112" text-anchor="end" font-size="13" font-weight="700" fill="#141926">{val:.1f}</text>'
            f'<rect x="{px}" y="120" width="216" height="8" rx="4" fill="#E6EBF4"/>'
            f'<rect x="{px}" y="120" width="{fill_w:.1f}" height="8" rx="4" fill="{p_col}"/>'
        )

    kpis = [
        ("Fragmentation Index", f"{s.fragmentation_index:.1f} / 100", 228),
        ("Annual Meeting Burn", f"{s.currency} {s.annualized_meeting_cost:,.0f}", 406),
        ("Marathons / Conflicts", f"{s.marathon_chains} / {s.conflict_pairs}", 584),
        ("After-Hours & Wknd", f"{s.after_hours_hours + s.weekend_hours:.1f}h", 762),
    ]
    kpi_svg: list[str] = []
    for k_lbl, k_val, kx in kpis:
        kpi_svg.append(
            f'<rect x="{kx}" y="154" width="158" height="62" rx="6" fill="#F4F6FA" stroke="#DCE2EE"/>'
            f'<text x="{kx + 12}" y="175" font-size="11" font-weight="600" fill="#52607A">{_esc(k_lbl)}</text>'
            f'<text x="{kx + 12}" y="201" font-size="16" font-weight="700" fill="#141926">{_esc(k_val)}</text>'
        )

    src_label = ", ".join(s.source_files)
    if len(src_label) > 54:
        src_label = src_label[:51] + "..."

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 360" width="960" height="360" role="img" aria-label="TimePrism Focus Health Scorecard">
  <style>
    text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; font-variant-numeric: tabular-nums; }}
  </style>
  <rect x="0.5" y="0.5" width="959" height="359" rx="10" fill="#FFFFFF" stroke="#DCE2EE"/>
  <rect x="0" y="0" width="960" height="62" rx="10" fill="#141926"/>
  <rect x="0" y="50" width="960" height="12" fill="#141926"/>
  <text x="28" y="29" font-size="16" font-weight="700" fill="#FFFFFF">TimePrism Focus Health Scorecard</text>
  <text x="28" y="48" font-size="11.5" font-weight="500" fill="#9BA7C0">{_esc(src_label)} | {_esc(s.window_start)} to {_esc(s.window_end)} ({_esc(s.timezone_name)})</text>
  <rect x="790" y="17" width="142" height="28" rx="5" fill="{accent}"/>
  <text x="861" y="36" text-anchor="middle" font-size="11.5" font-weight="700" fill="#FFFFFF">{_esc(s.verdict)} / {_esc(s.grade)}</text>

  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#E6EBF4" stroke-width="12"/>
  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{accent}" stroke-width="12"
          stroke-dasharray="{dash:.2f} {circumference:.2f}" stroke-linecap="round"
          transform="rotate(-90 {cx} {cy})"/>
  <text x="{cx}" y="{cy + 6}" text-anchor="middle" font-size="30" font-weight="700" fill="#141926">{s.composite_score:.1f}</text>
  <text x="{cx}" y="{cy + 26}" text-anchor="middle" font-size="11" font-weight="600" fill="#52607A">OUT OF 100</text>
  <text x="{cx}" y="274" text-anchor="middle" font-size="12" font-weight="600" fill="#141926">{s.timed_meetings} meetings</text>
  <text x="{cx}" y="292" text-anchor="middle" font-size="11" font-weight="500" fill="#52607A">{s.workdays_count} workdays ({s.work_capacity_hours:.0f}h cap)</text>

  {''.join(pillar_svg)}
  {''.join(kpi_svg)}

  <text x="228" y="246" font-size="12" font-weight="600" fill="#141926">Work-Capacity Time Split ({s.work_capacity_hours:.1f}h total)</text>
  <clipPath id="tpBarClip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="4"/></clipPath>
  <g clip-path="url(#tpBarClip)">
    <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" fill="#EEF1F7"/>
    {''.join(bar_rects)}
  </g>
  {''.join(legend_items)}
  <text x="28" y="340" font-size="10.5" font-weight="500" fill="#6B778F">Generated offline by TimePrism -- zero external dependencies, pure RFC 5545 analysis.</text>
</svg>
"""


def render_heatmap_svg(report: AuditReport) -> str:
    """Render a crisp 960x360 standalone SVG 7x24 Circadian Density Heatmap."""
    s = report.summary
    cfg = report.config
    ws_hr = parse_hhmm(cfg.work_start) // 60
    we_hr = max(ws_hr + 1, (parse_hhmm(cfg.work_end) + 59) // 60)

    left_pad = 78
    top_pad = 96
    cell_w = 34
    cell_h = 26
    gap = 2

    cells: list[str] = []
    # Hour labels
    for hr in range(24):
        x = left_pad + hr * (cell_w + gap) + cell_w / 2
        lbl = f"{hr:02d}"
        is_core = ws_hr <= hr < we_hr
        col = "#141926" if is_core else "#7B879E"
        fw = "700" if is_core else "500"
        cells.append(
            f'<text x="{x:.1f}" y="{top_pad - 12}" text-anchor="middle" font-size="10.5" font-weight="{fw}" fill="{col}">{lbl}</text>'
        )

    # Core work-hours bracket highlight across contiguous runs of configured workdays
    core_x = left_pad + ws_hr * (cell_w + gap) - 2
    core_w = (we_hr - ws_hr) * (cell_w + gap) + 2
    workday_indices = sorted(wd for wd in cfg.workdays if 0 <= wd < 7)
    runs: list[tuple[int, int]] = []
    for wd in workday_indices:
        if runs and wd == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], wd)
        else:
            runs.append((wd, wd))
    for r_start, r_end in runs:
        ry = top_pad + r_start * (cell_h + gap) - 3
        rh = (r_end - r_start + 1) * (cell_h + gap) + 2
        cells.append(
            f'<rect x="{core_x}" y="{ry}" width="{core_w}" height="{rh}" rx="4" '
            f'fill="none" stroke="#2F5CE0" stroke-width="1.5" stroke-dasharray="4 3"/>'
        )

    for wd in range(7):
        y = top_pad + wd * (cell_h + gap)
        is_workday = wd in cfg.workdays
        row_col = "#141926" if is_workday else "#8A3342"
        cells.append(
            f'<text x="{left_pad - 12}" y="{y + 17}" text-anchor="end" font-size="12" font-weight="600" fill="{row_col}">{WEEKDAY_NAMES[wd]}</text>'
        )
        for hr in range(24):
            pct = report.heatmap[wd][hr]
            x = left_pad + hr * (cell_w + gap)
            after_h = (not is_workday) or hr < ws_hr or hr >= we_hr
            fill = _heat_color(pct, after_h)
            cells.append(
                f'<rect x="{x}" y="{y}" width="{cell_w}" height="{cell_h}" rx="3" fill="{fill}">'
                f"<title>{WEEKDAY_NAMES[wd]} {hr:02d}:00--{(hr + 1) % 24:02d}:00 | {pct:.0f}% occupied</title></rect>"
            )
            if pct >= 15.0:
                txt_col = "#FFFFFF" if pct >= 55.0 else "#141926"
                cells.append(
                    f'<text x="{x + cell_w / 2:.1f}" y="{y + 16.5:.1f}" text-anchor="middle" '
                    f'font-size="9.5" font-weight="600" fill="{txt_col}">{pct:.0f}</text>'
                )

    legend_y = top_pad + 7 * (cell_h + gap) + 22
    swatches = [
        ("#EEF1F7", "0% Open"),
        ("#D5E1FC", "1-19%"),
        ("#96B4F8", "20-44%"),
        ("#4E78EB", "45-69%"),
        ("#2447B8", "70%+ Core"),
        ("#EB8A97", "After-Hours"),
        ("#C92A3E", "Heavy Spill"),
    ]
    leg_svg: list[str] = []
    lx = left_pad
    for col, lbl in swatches:
        leg_svg.append(
            f'<rect x="{lx}" y="{legend_y}" width="14" height="12" rx="2" fill="{col}" stroke="#DCE2EE"/>'
            f'<text x="{lx + 19}" y="{legend_y + 10}" font-size="11" font-weight="500" fill="#37435A">{_esc(lbl)}</text>'
        )
        lx += 116

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 360" width="960" height="360" role="img" aria-label="TimePrism 7x24 Circadian Density Heatmap">
  <style>
    text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; font-variant-numeric: tabular-nums; }}
  </style>
  <rect x="0.5" y="0.5" width="959" height="359" rx="10" fill="#FFFFFF" stroke="#DCE2EE"/>
  <rect x="0" y="0" width="960" height="58" rx="10" fill="#141926"/>
  <rect x="0" y="46" width="960" height="12" fill="#141926"/>
  <text x="28" y="28" font-size="16" font-weight="700" fill="#FFFFFF">7x24 Circadian Meeting Density Heatmap (% Hour Occupied)</text>
  <text x="28" y="46" font-size="11.5" font-weight="500" fill="#9BA7C0">Core window dashed: {_esc(cfg.work_start)}--{_esc(cfg.work_end)} ({_esc(cfg.timezone_name)}) | After-hours &amp; weekend spill highlighted in crimson</text>
  <text x="932" y="34" text-anchor="end" font-size="12" font-weight="600" fill="#EDF1F8">Load: {s.meeting_load_pct:.1f}% | Spill: {s.after_hours_hours + s.weekend_hours:.1f}h</text>
  {''.join(cells)}
  {''.join(leg_svg)}
  <text x="28" y="345" font-size="10.5" font-weight="500" fill="#6B778F">Cell numbers indicate mean percentage of that hour booked across the audited window ({_esc(s.window_start)} to {_esc(s.window_end)}).</text>
</svg>
"""
