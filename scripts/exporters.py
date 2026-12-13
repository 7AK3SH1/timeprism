"""Markdown and CSV artifact exporters for TimePrism."""

from __future__ import annotations

import csv
import io

from .models import AuditReport, DiffReport, ShieldPlan

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value: str) -> str:
    """Neutralize spreadsheet CSV formula injection (DDE/Excel/Sheets) on text cells."""
    s = str(value)
    stripped = s.lstrip(" ")
    if s[:1] in _CSV_FORMULA_PREFIXES or stripped[:1] in _CSV_FORMULA_PREFIXES:
        return "'" + s
    return s


def _md_cell(value: str) -> str:
    """Escape Markdown table pipes and collapse newlines so untrusted titles never break layout."""
    return str(value).replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()


def export_markdown_audit(report: AuditReport) -> str:
    """Generate a concise PR/Notion/Slack-ready Markdown audit brief."""
    s = report.summary
    lines: list[str] = [
        "# TimePrism Calendar Forensics Audit",
        "",
        f"- **Sources**: {', '.join(s.source_files)}",
        f"- **Window**: `{s.window_start}` to `{s.window_end}` (`{s.workdays_count}` workdays, `{s.timezone_name}`)",
        f"- **Composite Focus Health Score**: **{s.composite_score:.1f} / 100** (`{s.verdict}` / `{s.grade}`)",
        f"  - Focus Integrity (45%): `{s.focus_score:.1f}`",
        f"  - Schedule Hygiene (30%): `{s.hygiene_score:.1f}`",
        f"  - Boundary Health (25%): `{s.boundary_score:.1f}`",
        "",
        "## Time Budget & Burn Economics",
        "",
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| Work Capacity | {s.work_capacity_hours:.1f} h |",
        f"| Meeting Time | {s.meeting_hours:.1f} h ({s.meeting_load_pct:.1f}%) |",
        f"| Surviving Deep Work (>= {report.config.deep_block_min}m blocks) | {s.deep_work_hours:.1f} h ({s.deep_work_pct:.1f}%) |",
        f"| Context-Switch Cognitive Tax | {s.switch_tax_hours:.1f} h ({s.switch_tax_pct:.1f}%) |",
        f"| Shattered Dead Gaps (< {report.config.dead_gap_max_min}m) | {s.dead_gap_hours:.1f} h |",
        f"| After-Hours + Weekend Spill | {s.after_hours_hours + s.weekend_hours:.1f} h |",
        f"| Fragmentation Index | {s.fragmentation_index:.1f} / 100 |",
        f"| Double-Booked Conflicts | {s.conflict_pairs} |",
        f"| Back-to-Back Marathon Chains | {s.marathon_chains} |",
        f"| Annualized Meeting Burn | {s.annualized_meeting_hours:.0f} h/yr ({s.currency} {s.annualized_meeting_cost:,.0f}/yr at {s.currency} {s.hourly_rate:.0f}/h) |",
        "",
        "## Diagnostics Findings",
        "",
    ]

    if not report.findings:
        lines.append("No schedule fragmentation, hygiene, or boundary risks triggered across rules TP001--TP016.")
    else:
        lines.append("| Rule | Severity | Pillar | Finding | Impact |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for f in report.findings:
            lines.append(
                f"| `{f.rule_id}` | {f.severity.upper()} | {f.pillar} | **{_md_cell(f.title)}**: {_md_cell(f.detail)} | -{f.penalty:.0f} pts |"
            )
        lines.append("")
        lines.append("### Concrete Remediation Steps")
        lines.append("")
        for f in report.findings:
            lines.append(f"- **`{f.rule_id}` ({_md_cell(f.title)})**: {_md_cell(f.recommendation)}")

    if report.series:
        lines.extend(
            [
                "",
                "## Top Recurring Series by Annualized Cost",
                "",
                "| Series | Instances | Avg Participants | Non-Accepted % | Agenda | Annualized Cost | Flag |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for sr in report.series[:12]:
            flag = "ZOMBIE" if sr.is_zombie else "Active"
            agenda = "Yes" if sr.has_agenda else "Missing"
            lines.append(
                f"| {_md_cell(sr.title)} | {sr.instances} | {sr.avg_attendees:.1f} | "
                f"{sr.declined_rate_pct + sr.unanswered_rate_pct:.0f}% | {agenda} | "
                f"{s.currency} {sr.annualized_cost:,.0f} | {flag} |"
            )

    return "\n".join(lines) + "\n"


def export_markdown_diff(diff: DiffReport) -> str:
    """Generate a Markdown summary comparing two calendar periods."""
    b = diff.before_summary
    a = diff.after_summary
    lines: list[str] = [
        f"# TimePrism Schedule Diff: {diff.before_label} vs {diff.after_label}",
        "",
        f"- **Gate Verdict**: **{diff.verdict}**",
        f"- **Focus Score Delta**: `{diff.score_delta:+.1f}` pts (`{b.composite_score:.1f}` -> `{a.composite_score:.1f}`)",
        f"- **Meeting Load Delta**: `{diff.meeting_load_delta_pct:+.1f}%` (`{b.meeting_load_pct:.1f}%` -> `{a.meeting_load_pct:.1f}%`)",
        f"- **Deep-Work Delta**: `{diff.deep_work_delta_hours_week:+.2f} h/week`",
        f"- **Switch-Tax Delta**: `{diff.switch_tax_delta_hours_week:+.2f} h/week`",
        f"- **After-Hours/Weekend Delta**: `{diff.after_hours_delta_week:+.2f} h/week`",
        f"- **Annualized Meeting Cost Delta**: `{a.currency} {diff.annual_cost_delta:+,.0f}/yr`",
        "",
        "## Regressions & Improvements",
        "",
    ]

    if diff.regressions:
        lines.append("### Regressions")
        for r in diff.regressions:
            lines.append(f"- {r}")
        lines.append("")
    if diff.improvements:
        lines.append("### Improvements")
        for imp in diff.improvements:
            lines.append(f"- {imp}")
        lines.append("")
    if not diff.regressions and not diff.improvements:
        lines.append("No significant regressions or improvements detected across policy thresholds.")
        lines.append("")

    lines.extend(
        [
            "## Weekday Meeting Redistribution (h/week)",
            "",
            "| Day | Delta (h/week) |",
            "| :--- | :---: |",
        ]
    )
    for wd, delta in diff.weekday_meeting_deltas.items():
        lines.append(f"| {wd} | {delta:+.2f} |")

    if diff.series_deltas:
        lines.extend(
            [
                "",
                "## Recurring Series Changes",
                "",
                "| Series | Status | Before (h/wk) | After (h/wk) | Annual Cost Delta |",
                "| :--- | :---: | :---: | :---: | :---: |",
            ]
        )
        for sd in diff.series_deltas[:15]:
            lines.append(
                f"| {_md_cell(sd.title)} | {sd.status} | {sd.before_hours_week:.2f} | "
                f"{sd.after_hours_week:.2f} | {a.currency} {sd.delta_annual_cost:+,.0f} |"
            )

    return "\n".join(lines) + "\n"


def export_markdown_shield(plan: ShieldPlan) -> str:
    """Generate a Markdown summary of synthesized Focus-Shield holds."""
    lines: list[str] = [
        "# TimePrism Focus-Shield Plan",
        "",
        f"- **Sources**: {', '.join(plan.source_files)}",
        f"- **Window**: `{plan.window_start}` to `{plan.window_end}` (`{plan.timezone_name}`)",
        f"- **Preference**: `{plan.preference}` (target `{plan.target_deep_hours_per_day:.1f} h/day` deep work)",
        f"- **Deep-Work Shields Added**: `{plan.deep_work_blocks_added}` ({plan.protected_deep_hours:.1f} h)",
        f"- **Lunch Shields Added**: `{plan.lunch_shields_added}` ({plan.protected_lunch_hours:.1f} h)",
        f"- **Recovery Buffers Added**: `{plan.recovery_buffers_added}` ({plan.protected_buffer_hours:.1f} h)",
        f"- **Projected Focus Score**: `{plan.baseline_score:.1f}` -> `{plan.projected_score:.1f}`",
        "",
        "| Date | Day | Kind | Window | Duration | Summary |",
        "| :--- | :---: | :--- | :--- | :---: | :--- |",
    ]
    for b in plan.blocks:
        lines.append(
            f"| {b.start.strftime('%Y-%m-%d')} | {b.start.strftime('%a')} | {b.kind} | "
            f"{b.start.strftime('%H:%M')}--{b.end.strftime('%H:%M')} | {b.duration_min}m | {_md_cell(b.summary)} |"
        )
    return "\n".join(lines) + "\n"


def export_csv_series(report: AuditReport) -> str:
    """Export recurring series cost and attendance audit as RFC 4180 CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "uid",
            "title",
            "calendar_source",
            "instances",
            "avg_duration_min",
            "total_hours_window",
            "annualized_hours",
            "avg_participants",
            "declined_rate_pct",
            "unanswered_rate_pct",
            "has_agenda",
            f"annualized_cost_{report.summary.currency}",
            "is_zombie",
        ]
    )
    for sr in report.series:
        writer.writerow(
            [
                _csv_safe(sr.uid),
                _csv_safe(sr.title),
                _csv_safe(sr.calendar_source),
                sr.instances,
                f"{sr.avg_duration_min:.1f}",
                f"{sr.total_hours_window:.2f}",
                f"{sr.annualized_hours:.1f}",
                f"{sr.avg_attendees:.1f}",
                f"{sr.declined_rate_pct:.1f}",
                f"{sr.unanswered_rate_pct:.1f}",
                "yes" if sr.has_agenda else "no",
                f"{sr.annualized_cost:.2f}",
                "yes" if sr.is_zombie else "no",
            ]
        )
    return buf.getvalue()
