#!/usr/bin/env python3
"""TimePrism CLI -- Offline Calendar (.ics) Focus-Fragmentation X-Ray & Focus-Shield Studio."""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys
from typing import Any

# Ensure package imports work from any working directory or via python -m scripts.timeprism
_ROOT_DIR = Path(__file__).resolve().parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from scripts import __version__
from scripts.analyzer import analyze_calendars
from scripts.differ import diff_reports, find_non_fragmenting_slots
from scripts.exporters import (
    export_csv_series,
    export_markdown_audit,
    export_markdown_diff,
    export_markdown_shield,
)
from scripts.html_report import render_audit_html, render_diff_html
from scripts.ics_parser import ParsedCalendar, parse_ics_content, read_ics_text
from scripts.models import AuditConfig
from scripts.reclaim import build_focus_shield_plan, serialize_shield_ics
from scripts.sanitizer import sanitize_ics_text
from scripts.svg_charts import render_heatmap_svg, render_scorecard_svg

WEEKDAY_TOKENS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _parse_date_opt(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Expected ISO date YYYY-MM-DD, got: {raw!r}") from exc


def _parse_workdays(raw: str) -> tuple[int, ...]:
    days: list[int] = []
    for tok in raw.split(","):
        k = tok.strip().lower()[:3]
        if k not in WEEKDAY_TOKENS:
            raise ValueError(f"Unknown weekday token {tok!r}. Use comma-separated Mon,Tue,Wed,Thu,Fri,Sat,Sun.")
        if WEEKDAY_TOKENS[k] not in days:
            days.append(WEEKDAY_TOKENS[k])
    if not days:
        raise ValueError("At least one workday must be specified.")
    return tuple(sorted(days))


def _load_calendars(paths: list[str], owner_email: str = "") -> list[ParsedCalendar]:
    cals: list[ParsedCalendar] = []
    for raw_path in paths:
        p = Path(raw_path)
        text = read_ics_text(p)
        cals.append(parse_ics_content(text, source_name=p.name, owner_email=owner_email))
    return cals


def _config_from_args(args: argparse.Namespace) -> AuditConfig:
    return AuditConfig(
        timezone_name=getattr(args, "tz", "AUTO") or "AUTO",
        work_start=getattr(args, "work_start", "09:00"),
        work_end=getattr(args, "work_end", "18:00"),
        lunch_start=getattr(args, "lunch_start", "12:00"),
        lunch_end=getattr(args, "lunch_end", "13:30"),
        workdays=_parse_workdays(getattr(args, "workdays", "Mon,Tue,Wed,Thu,Fri")),
        deep_block_min=getattr(args, "deep_block_min", 90),
        dead_gap_max_min=getattr(args, "dead_gap_max_min", 60),
        switch_tax_min=getattr(args, "switch_tax_min", 15),
        hourly_rate=getattr(args, "hourly_rate", 85.0),
        currency=getattr(args, "currency", "USD"),
        owner_email=getattr(args, "owner_email", ""),
    )


def _add_common_audit_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--tz", default="AUTO", help="Target timezone (IANA or Windows name, default: AUTO from ICS).")
    p.add_argument("--from", dest="from_date", default=None, help="Analysis window start date (YYYY-MM-DD).")
    p.add_argument("--to", dest="to_date", default=None, help="Analysis window end date (YYYY-MM-DD).")
    p.add_argument("--work-start", default="09:00", help="Workday start HH:MM (default: 09:00).")
    p.add_argument("--work-end", default="18:00", help="Workday end HH:MM (default: 18:00).")
    p.add_argument("--lunch-start", default="12:00", help="Lunch window start HH:MM (default: 12:00).")
    p.add_argument("--lunch-end", default="13:30", help="Lunch window end HH:MM (default: 13:30).")
    p.add_argument("--workdays", default="Mon,Tue,Wed,Thu,Fri", help="Workdays list (default: Mon,Tue,Wed,Thu,Fri).")
    p.add_argument("--deep-block-min", type=int, default=90, help="Minimum minutes for a deep-work block (default: 90).")
    p.add_argument("--dead-gap-max-min", type=int, default=60, help="Maximum minutes for a shattered dead gap (default: 60).")
    p.add_argument("--switch-tax-min", type=int, default=15, help="Context-switch recovery minutes after meetings (default: 15).")
    p.add_argument("--hourly-rate", type=float, default=85.0, help="Blended hourly rate for meeting burn (default: 85.0).")
    p.add_argument("--currency", default="USD", help="3-letter currency code for cost audit (default: USD).")
    p.add_argument("--owner-email", default="", help="Optional owner email to read personal PARTSTAT accurately.")


def _cmd_audit(args: argparse.Namespace) -> int:
    cfg = _config_from_args(args)
    cals = _load_calendars(args.calendars, owner_email=cfg.owner_email)
    report = analyze_calendars(
        cals,
        cfg,
        from_date=_parse_date_opt(args.from_date),
        to_date=_parse_date_opt(args.to_date),
    )

    shield_plan = None
    if args.with_shield_preview:
        shield_plan = build_focus_shield_plan(report)

    written: dict[str, str] = {}
    if args.html:
        out = Path(args.html)
        _write_text(out, render_audit_html(report, shield_plan=shield_plan))
        written["html"] = str(out)
    if args.json:
        out = Path(args.json)
        _write_text(out, json.dumps(report.to_dict(), indent=2))
        written["json"] = str(out)
    if args.md:
        out = Path(args.md)
        _write_text(out, export_markdown_audit(report))
        written["md"] = str(out)
    if args.csv:
        out = Path(args.csv)
        _write_text(out, export_csv_series(report))
        written["csv"] = str(out)
    if args.scorecard_svg:
        out = Path(args.scorecard_svg)
        _write_text(out, render_scorecard_svg(report))
        written["scorecard_svg"] = str(out)
    if args.heatmap_svg:
        out = Path(args.heatmap_svg)
        _write_text(out, render_heatmap_svg(report))
        written["heatmap_svg"] = str(out)

    compact: dict[str, Any] = {
        "command": "audit",
        "summary": report.summary.to_dict(),
        "triggered_rules": [
            {"rule_id": f.rule_id, "severity": f.severity, "pillar": f.pillar, "title": f.title, "penalty": f.penalty}
            for f in report.findings
        ],
        "top_cost_series": [s.to_dict() for s in report.series[:5]],
        "artifacts": written,
    }
    print(json.dumps(compact, indent=2))

    if args.fail_on_gate:
        if report.summary.verdict == "FAIL":
            return 2
        if args.strict and report.summary.verdict == "WARN":
            return 2
    return 0


def _cmd_sanitize(args: argparse.Namespace) -> int:
    raw_text = read_ics_text(args.calendar)
    clean_text, manifest = sanitize_ics_text(
        raw_text,
        redact_titles=args.redact_titles,
        strip_locations=args.strip_locations,
        salt=args.salt,
    )
    out = Path(args.output)
    _write_text(out, clean_text)
    payload = {
        "command": "sanitize",
        "source": str(args.calendar),
        "output": str(out),
        "manifest": manifest,
    }
    print(json.dumps(payload, indent=2))
    return 0


def _cmd_reclaim(args: argparse.Namespace) -> int:
    cfg = _config_from_args(args)
    cals = _load_calendars(args.calendars, owner_email=cfg.owner_email)
    report = analyze_calendars(
        cals,
        cfg,
        from_date=_parse_date_opt(args.from_date),
        to_date=_parse_date_opt(args.to_date),
    )
    plan = build_focus_shield_plan(
        report,
        target_deep_hours_per_day=args.target_deep_hours,
        prefer=args.prefer,
        include_lunch=not args.no_lunch,
        include_buffers=not args.no_buffers,
    )

    written: dict[str, str] = {}
    if args.output and not args.dry_run:
        out = Path(args.output)
        _write_text(out, serialize_shield_ics(plan))
        written["ics"] = str(out)
    if args.md:
        out = Path(args.md)
        _write_text(out, export_markdown_shield(plan))
        written["md"] = str(out)
    if args.html:
        out = Path(args.html)
        _write_text(out, render_audit_html(report, shield_plan=plan))
        written["html"] = str(out)
    if args.json:
        out = Path(args.json)
        _write_text(out, json.dumps(plan.to_dict(), indent=2))
        written["json"] = str(out)

    compact = {
        "command": "reclaim",
        "dry_run": args.dry_run,
        "deep_work_blocks_added": plan.deep_work_blocks_added,
        "lunch_shields_added": plan.lunch_shields_added,
        "recovery_buffers_added": plan.recovery_buffers_added,
        "protected_deep_hours": round(plan.protected_deep_hours, 2),
        "protected_lunch_hours": round(plan.protected_lunch_hours, 2),
        "protected_buffer_hours": round(plan.protected_buffer_hours, 2),
        "baseline_score": plan.baseline_score,
        "projected_score": plan.projected_score,
        "artifacts": written,
    }
    print(json.dumps(compact, indent=2))
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    cfg = _config_from_args(args)
    before_cals = _load_calendars([args.before], owner_email=cfg.owner_email)
    after_cals = _load_calendars([args.after], owner_email=cfg.owner_email)

    before_rep = analyze_calendars(before_cals, cfg)
    after_rep = analyze_calendars(after_cals, cfg)
    diff = diff_reports(
        before_rep,
        after_rep,
        before_label=args.before_label or Path(args.before).stem,
        after_label=args.after_label or Path(args.after).stem,
        max_meeting_load_delta_pct=args.max_meeting_load_delta,
        min_score_delta=args.min_score_delta,
        max_deep_loss_hours_week=args.max_deep_loss,
    )

    written: dict[str, str] = {}
    if args.html:
        out = Path(args.html)
        _write_text(out, render_diff_html(diff))
        written["html"] = str(out)
    if args.md:
        out = Path(args.md)
        _write_text(out, export_markdown_diff(diff))
        written["md"] = str(out)
    if args.json:
        out = Path(args.json)
        _write_text(out, json.dumps(diff.to_dict(), indent=2))
        written["json"] = str(out)

    compact = {
        "command": "diff",
        "verdict": diff.verdict,
        "score_delta": diff.score_delta,
        "meeting_load_delta_pct": diff.meeting_load_delta_pct,
        "deep_work_delta_hours_week": diff.deep_work_delta_hours_week,
        "annual_cost_delta": diff.annual_cost_delta,
        "regressions": diff.regressions,
        "improvements": diff.improvements,
        "artifacts": written,
    }
    print(json.dumps(compact, indent=2))

    if args.fail_on_regression and diff.verdict == "FAIL":
        return 2
    return 0


def _cmd_find_slots(args: argparse.Namespace) -> int:
    cals = _load_calendars(args.calendars)
    tz_overrides = [t.strip() for t in args.tzs.split(",")] if args.tzs else None
    slots = find_non_fragmenting_slots(
        cals,
        participant_tzs=tz_overrides,
        duration_min=args.duration,
        from_date=_parse_date_opt(args.from_date),
        to_date=_parse_date_opt(args.to_date),
        work_start=args.work_start,
        work_end=args.work_end,
        top_k=args.top,
        allow_focus_holds=args.allow_focus_holds,
    )
    payload = {
        "command": "find-slots",
        "calendars": [c.source_name for c in cals],
        "duration_min": args.duration,
        "slots_found": len(slots),
        "recommendations": [s.to_dict() for s in slots],
    }
    if args.json:
        _write_text(Path(args.json), json.dumps(payload, indent=2))
    print(json.dumps(payload, indent=2))
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    cfg = _config_from_args(args)
    cals = _load_calendars([args.calendar], owner_email=cfg.owner_email)
    report = analyze_calendars(
        cals,
        cfg,
        from_date=_parse_date_opt(args.from_date),
        to_date=_parse_date_opt(args.to_date),
    )
    plan = build_focus_shield_plan(report, prefer=args.prefer, target_deep_hours_per_day=args.target_deep_hours)

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(args.calendar).stem
    if stem.endswith(".ics"):
        stem = stem[:-4]

    req = set(args.formats)
    if "all" in req:
        req = {"html", "json", "md", "csv", "svg", "sanitized", "shield"}

    written: dict[str, str] = {}
    if "html" in req:
        p = out_dir / f"{stem}_xray_studio.html"
        _write_text(p, render_audit_html(report, shield_plan=plan))
        written["html"] = str(p)
    if "json" in req:
        p = out_dir / f"{stem}_audit.json"
        _write_text(p, json.dumps(report.to_dict(), indent=2))
        written["json"] = str(p)
    if "md" in req:
        p = out_dir / f"{stem}_audit.md"
        _write_text(p, export_markdown_audit(report))
        written["md"] = str(p)
    if "csv" in req:
        p = out_dir / f"{stem}_series_cost.csv"
        _write_text(p, export_csv_series(report))
        written["csv"] = str(p)
    if "svg" in req:
        p1 = out_dir / f"{stem}_scorecard.svg"
        p2 = out_dir / f"{stem}_heatmap.svg"
        _write_text(p1, render_scorecard_svg(report))
        _write_text(p2, render_heatmap_svg(report))
        written["scorecard_svg"] = str(p1)
        written["heatmap_svg"] = str(p2)
    if "sanitized" in req:
        raw_text = read_ics_text(args.calendar)
        clean_text, manifest = sanitize_ics_text(raw_text, redact_titles=args.redact_titles)
        p = out_dir / f"{stem}_sanitized.ics"
        _write_text(p, clean_text)
        pm = out_dir / f"{stem}_sanitized_manifest.json"
        _write_text(pm, json.dumps(manifest, indent=2))
        written["sanitized_ics"] = str(p)
        written["sanitized_manifest"] = str(pm)
    if "shield" in req:
        p = out_dir / f"{stem}_focus_shield.ics"
        _write_text(p, serialize_shield_ics(plan))
        pm = out_dir / f"{stem}_focus_shield.md"
        _write_text(pm, export_markdown_shield(plan))
        written["focus_shield_ics"] = str(p)
        written["focus_shield_md"] = str(pm)

    print(
        json.dumps(
            {
                "command": "export",
                "summary": {
                    "composite_score": report.summary.composite_score,
                    "verdict": report.summary.verdict,
                    "grade": report.summary.grade,
                    "shield_blocks": len(plan.blocks),
                },
                "artifacts": written,
            },
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="timeprism",
        description="TimePrism -- Offline RFC 5545 Calendar (.ics) Forensics, Sanitizer & Focus-Shield Studio.",
    )
    parser.add_argument("--version", action="version", version=f"timeprism {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # audit
    p_audit = sub.add_parser("audit", help="Audit one or more .ics/.ics.gz calendars and build X-Ray reports.")
    p_audit.add_argument("calendars", nargs="+", help="One or more .ics or .ics.gz calendar files.")
    _add_common_audit_flags(p_audit)
    p_audit.add_argument("--html", default=None, help="Output interactive HTML5 X-Ray Studio path.")
    p_audit.add_argument("--json", default=None, help="Output full structured JSON audit path.")
    p_audit.add_argument("--md", default=None, help="Output executive Markdown brief path.")
    p_audit.add_argument("--csv", default=None, help="Output recurring series cost CSV path.")
    p_audit.add_argument("--scorecard-svg", default=None, help="Output standalone SVG Focus Scorecard path.")
    p_audit.add_argument("--heatmap-svg", default=None, help="Output standalone SVG 7x24 Circadian Heatmap path.")
    p_audit.add_argument("--with-shield-preview", action="store_true", help="Embed Focus-Shield preview in HTML Studio.")
    p_audit.add_argument("--fail-on-gate", action="store_true", help="Exit 2 on FAIL verdict.")
    p_audit.add_argument("--strict", action="store_true", help="With --fail-on-gate, also exit 2 on WARN.")
    p_audit.set_defaults(func=_cmd_audit)

    # sanitize
    p_san = sub.add_parser("sanitize", help="Strip PII, emails, passcodes, and join links from a .ics file.")
    p_san.add_argument("calendar", help="Input .ics or .ics.gz file.")
    p_san.add_argument("-o", "--output", required=True, help="Output sanitized .ics file.")
    p_san.add_argument("--redact-titles", action="store_true", help="Replace event titles with generic topic buckets and strip descriptions.")
    p_san.add_argument("--strip-locations", action="store_true", help="Redact all physical location fields.")
    p_san.add_argument("--salt", default="timeprism-v1", help="Salt for deterministic SHA-256 pseudonyms.")
    p_san.set_defaults(func=_cmd_sanitize)

    # reclaim
    p_rec = sub.add_parser("reclaim", help="Generate an importable Focus-Shield .ics with deep-work, lunch, and recovery holds.")
    p_rec.add_argument("calendars", nargs="+", help="One or more .ics or .ics.gz calendar files.")
    p_rec.add_argument("-o", "--output", default=None, help="Output Focus-Shield .ics file path.")
    _add_common_audit_flags(p_rec)
    p_rec.add_argument("--target-deep-hours", type=float, default=3.0, help="Target deep-work hours/day (default: 3.0).")
    p_rec.add_argument("--prefer", choices=("morning", "afternoon", "balanced"), default="morning", help="Preferred deep-work placement.")
    p_rec.add_argument("--no-lunch", action="store_true", help="Skip generating Lunch Shield blocks.")
    p_rec.add_argument("--no-buffers", action="store_true", help="Skip generating post-marathon recovery buffers.")
    p_rec.add_argument("--dry-run", action="store_true", help="Compute shield plan without writing .ics output.")
    p_rec.add_argument("--html", default=None, help="Optional HTML Studio output including Focus-Shield preview.")
    p_rec.add_argument("--md", default=None, help="Optional Markdown plan output.")
    p_rec.add_argument("--json", default=None, help="Optional JSON plan output.")
    p_rec.set_defaults(func=_cmd_reclaim)

    # diff
    p_diff = sub.add_parser("diff", help="Compare two calendar periods or policy states with regression gating.")
    p_diff.add_argument("before", help="Baseline .ics or .ics.gz calendar.")
    p_diff.add_argument("after", help="Candidate/after-policy .ics or .ics.gz calendar.")
    _add_common_audit_flags(p_diff)
    p_diff.add_argument("--before-label", default=None, help="Display label for baseline calendar.")
    p_diff.add_argument("--after-label", default=None, help="Display label for candidate calendar.")
    p_diff.add_argument("--max-meeting-load-delta", type=float, default=5.0, help="Max allowed meeting load percent increase (default: 5.0).")
    p_diff.add_argument("--min-score-delta", type=float, default=-8.0, help="Min allowed Focus Score delta (default: -8.0).")
    p_diff.add_argument("--max-deep-loss", type=float, default=2.0, help="Max allowed deep-work loss in h/week (default: 2.0).")
    p_diff.add_argument("--html", default=None, help="Output interactive HTML5 Policy Diff Studio path.")
    p_diff.add_argument("--md", default=None, help="Output Markdown diff summary path.")
    p_diff.add_argument("--json", default=None, help="Output JSON diff report path.")
    p_diff.add_argument("--fail-on-regression", action="store_true", help="Exit 2 if gate verdict is FAIL.")
    p_diff.set_defaults(func=_cmd_diff)

    # find-slots
    p_slots = sub.add_parser("find-slots", help="Find conflict-free cross-timezone windows minimizing Maker fragmentation.")
    p_slots.add_argument("calendars", nargs="+", help="Two or more participant .ics files.")
    p_slots.add_argument("--tzs", default=None, help="Optional comma-separated timezone list matching each calendar.")
    p_slots.add_argument("--duration", type=int, default=45, help="Desired meeting duration in minutes (default: 45).")
    p_slots.add_argument("--from", dest="from_date", default=None, help="Search start date YYYY-MM-DD.")
    p_slots.add_argument("--to", dest="to_date", default=None, help="Search end date YYYY-MM-DD.")
    p_slots.add_argument("--work-start", default="08:30", help="Participant workday start HH:MM (default: 08:30).")
    p_slots.add_argument("--work-end", default="18:30", help="Participant workday end HH:MM (default: 18:30).")
    p_slots.add_argument("--top", type=int, default=8, help="Number of ranked non-overlapping slots to return (default: 8).")
    p_slots.add_argument("--allow-focus-holds", action="store_true", help="Allow scheduling over self-scheduled focus holds.")
    p_slots.add_argument("--json", default=None, help="Optional JSON output path.")
    p_slots.set_defaults(func=_cmd_find_slots)

    # export
    p_exp = sub.add_parser("export", help="Generate a full developer & focus artifact bundle from one .ics calendar.")
    p_exp.add_argument("calendar", help="Input .ics or .ics.gz file.")
    p_exp.add_argument("-o", "--output-dir", required=True, help="Output directory for generated artifacts.")
    p_exp.add_argument(
        "--formats",
        nargs="+",
        default=["all"],
        choices=("all", "html", "json", "md", "csv", "svg", "sanitized", "shield"),
        help="Formats to generate (default: all).",
    )
    _add_common_audit_flags(p_exp)
    p_exp.add_argument("--prefer", choices=("morning", "afternoon", "balanced"), default="morning", help="Focus-Shield placement preference.")
    p_exp.add_argument("--target-deep-hours", type=float, default=3.0, help="Target deep-work hours/day for Focus Shield.")
    p_exp.add_argument("--redact-titles", action="store_true", help="Bucket event titles in sanitized .ics export.")
    p_exp.set_defaults(func=_cmd_export)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FileNotFoundError, PermissionError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
