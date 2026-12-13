"""Comprehensive unit, integration, edge-case, and security test suite for TimePrism."""

from __future__ import annotations

import contextlib
from datetime import date, datetime, timezone
import gzip
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.analyzer import analyze_calendars
from scripts.differ import diff_reports, find_non_fragmenting_slots
from scripts.exporters import export_csv_series, export_markdown_audit, export_markdown_diff
from scripts.html_report import render_audit_html, render_diff_html
from scripts.ics_parser import (
    expand_calendars,
    fold_ics_line,
    parse_content_line,
    parse_ics_content,
    parse_ics_duration,
    read_ics_text,
    resolve_timezone,
    unfold_ics_lines,
)
from scripts.models import AuditConfig
from scripts.reclaim import build_focus_shield_plan, serialize_shield_ics
from scripts.sanitizer import sanitize_ics_text
from scripts.svg_charts import render_heatmap_svg, render_scorecard_svg
from scripts.timeprism import main as cli_main

EXAMPLES_DIR = ROOT / "examples"


class TestIcsParserAndRecurrence(unittest.TestCase):
    def test_line_unfolding_and_quoted_params(self) -> None:
        raw = (
            "BEGIN:VCALENDAR\r\n"
            "SUMMARY;ALTREP=\"http://example.invalid:8080/doc;v=1\":Long \r\n"
            " folded title\\, with\\; escapes\\nline2\r\n"
            "END:VCALENDAR\r\n"
        )
        lines = unfold_ics_lines(raw)
        self.assertEqual(len(lines), 3)
        prop = parse_content_line(lines[1])
        self.assertIsNotNone(prop)
        assert prop is not None
        self.assertEqual(prop.name, "SUMMARY")
        self.assertEqual(prop.params["ALTREP"][0], "http://example.invalid:8080/doc;v=1")
        self.assertIn("folded title", prop.value)

    def test_fold_ics_line_respects_75_octet_limit(self) -> None:
        long_line = "DESCRIPTION:" + ("A" * 160) + " -- unicode cafe\u00e9 " * 5
        folded = fold_ics_line(long_line)
        for chunk in folded.split("\r\n"):
            self.assertLessEqual(len(chunk.encode("utf-8")), 75)
        self.assertEqual(unfold_ics_lines(folded)[0], long_line)

    def test_vtimezone_windows_tz_and_duration_parsing(self) -> None:
        self.assertEqual(parse_ics_duration("PT45M").total_seconds(), 2700)
        self.assertEqual(parse_ics_duration("P1DT2H30M").total_seconds(), 86400 + 9000)
        tz, name = resolve_timezone("Romance Standard Time")
        self.assertEqual(name, "Europe/Paris")
        self.assertIsNotNone(tz)

        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "BEGIN:VTIMEZONE",
                "TZID:Custom/OffsetPlus4",
                "BEGIN:STANDARD",
                "TZOFFSETFROM:+0400",
                "TZOFFSETTO:+0400",
                "END:STANDARD",
                "END:VTIMEZONE",
                "BEGIN:VEVENT",
                "UID:vtz-1@example.invalid",
                "DTSTART;TZID=Custom/OffsetPlus4:20260401T100000",
                "DURATION:PT90M",
                "SUMMARY:Custom TZ Review",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal = parse_ics_content(ics, "custom.ics")
        self.assertEqual(len(cal.raw_events), 1)
        ev = cal.raw_events[0]
        self.assertEqual(ev.start.astimezone(timezone.utc).hour, 6)
        self.assertEqual((ev.end - ev.start).total_seconds(), 5400)

    def test_rrule_monthly_ordinal_exdate_and_recurrence_override(self) -> None:
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:series-monthly@example.invalid",
                "DTSTART:20260101T100000Z",
                "DTEND:20260101T110000Z",
                "RRULE:FREQ=MONTHLY;BYDAY=2MO;COUNT=4",
                "EXDATE:20260209T100000Z",
                "SUMMARY:Second Monday Architecture Council",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:series-monthly@example.invalid",
                "RECURRENCE-ID:20260309T100000Z",
                "DTSTART:20260309T140000Z",
                "DTEND:20260309T150000Z",
                "SUMMARY:Second Monday Architecture Council (Moved PM)",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:series-lastday@example.invalid",
                "DTSTART:20260131T090000Z",
                "DTEND:20260131T093000Z",
                "RRULE:FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=3",
                "SUMMARY:Month-End Close Check",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal = parse_ics_content(ics, "recur.ics")
        occs, _, _ = expand_calendars([cal], timezone.utc, date(2026, 1, 1), date(2026, 4, 30))
        mon_occs = [o for o in occs if o.uid == "series-monthly@example.invalid"]
        # 2026-01-12 (kept), 2026-02-09 (excluded via EXDATE), 2026-03-09 (overridden to 14:00), 2026-04-13 (kept)
        self.assertEqual([o.start.strftime("%Y-%m-%d %H:%M") for o in mon_occs], [
            "2026-01-12 10:00",
            "2026-03-09 14:00",
            "2026-04-13 10:00",
        ])
        self.assertIn("Moved PM", mon_occs[1].summary)

        lastday_occs = [o for o in occs if o.uid == "series-lastday@example.invalid"]
        self.assertEqual([o.start.strftime("%Y-%m-%d") for o in lastday_occs], [
            "2026-01-31",
            "2026-02-28",
            "2026-03-31",
        ])

    def test_infinite_rrule_and_yearly_ordinal_expansion_capped_safely(self) -> None:
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:inf-daily@example.invalid",
                "DTSTART:20250101T090000Z",
                "DTEND:20250101T093000Z",
                "RRULE:FREQ=DAILY",
                "SUMMARY:Open-Ended Daily Pulse",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:yearly-last-fri@example.invalid",
                "DTSTART:20250301T150000Z",
                "DTEND:20250301T160000Z",
                "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1FR",
                "SUMMARY:Annual March Last-Friday Review",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal = parse_ics_content(ics, "inf.ics")
        occs, _, _ = expand_calendars([cal], timezone.utc, date(2026, 3, 1), date(2026, 3, 31))
        daily = [o for o in occs if o.uid == "inf-daily@example.invalid"]
        yearly = [o for o in occs if o.uid == "yearly-last-fri@example.invalid"]
        self.assertEqual(len(daily), 31)
        self.assertEqual([o.start.strftime("%Y-%m-%d") for o in yearly], ["2026-03-27"])

    def test_gzip_calendar_and_invalid_input_errors(self) -> None:
        src = (EXAMPLES_DIR / "healthy_maker_week.ics").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as td:
            gz_path = Path(td) / "cal.ics.gz"
            with gzip.open(gz_path, "wb") as fh:
                fh.write(src.encode("utf-8"))
            loaded = read_ics_text(gz_path)
            self.assertIn("BEGIN:VCALENDAR", loaded)

            bad_path = Path(td) / "not_a_calendar.txt"
            bad_path.write_text("hello world", encoding="utf-8")
            with self.assertRaises(ValueError):
                parse_ics_content(read_ics_text(bad_path), "bad.txt")

            with self.assertRaises(FileNotFoundError):
                read_ics_text(Path(td) / "does_not_exist.ics")

            corrupt_gz = Path(td) / "corrupt.ics.gz"
            corrupt_gz.write_bytes(b"\x1f\x8b\x08\x00not_valid_gzip_data")
            with self.assertRaises(ValueError):
                read_ics_text(corrupt_gz)

    def test_rrule_bysetpos_wkst_rdate_and_byday_bymonthday_intersection(self) -> None:
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:bysetpos-last-wd@example.invalid",
                "DTSTART:20260130T150000Z",
                "DTEND:20260130T160000Z",
                "RRULE:FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;COUNT=3",
                "SUMMARY:Month-End Last Weekday Close",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:fri-13@example.invalid",
                "DTSTART:20260101T100000Z",
                "DTEND:20260101T110000Z",
                "RRULE:FREQ=MONTHLY;BYDAY=FR;BYMONTHDAY=13",
                "SUMMARY:Friday The 13th Check",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:wkst-su@example.invalid",
                "DTSTART:20260301T090000Z",
                "DTEND:20260301T100000Z",
                "RRULE:FREQ=WEEKLY;INTERVAL=2;WKST=SU;BYDAY=SU,MO;COUNT=4",
                "SUMMARY:Biweekly Sun-Mon Ops",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:rdate-series@example.invalid",
                "DTSTART:20260302T110000Z",
                "DTEND:20260302T120000Z",
                "RDATE:20260304T110000Z,20260306T110000Z",
                "SUMMARY:Board Prep RDATE",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal = parse_ics_content(ics, "rfc_full.ics")
        occs, _, _ = expand_calendars([cal], timezone.utc, date(2026, 1, 1), date(2026, 4, 30))

        self.assertEqual(
            [o.start.strftime("%Y-%m-%d") for o in occs if o.uid == "bysetpos-last-wd@example.invalid"],
            ["2026-01-30", "2026-02-27", "2026-03-31"],
        )
        self.assertEqual(
            [o.start.strftime("%Y-%m-%d") for o in occs if o.uid == "fri-13@example.invalid"],
            ["2026-02-13", "2026-03-13"],
        )
        self.assertEqual(
            [o.start.strftime("%Y-%m-%d") for o in occs if o.uid == "wkst-su@example.invalid"],
            ["2026-03-01", "2026-03-02", "2026-03-15", "2026-03-16"],
        )
        rdate_occs = [o for o in occs if o.uid == "rdate-series@example.invalid"]
        self.assertEqual(
            [o.start.strftime("%Y-%m-%d") for o in rdate_occs],
            ["2026-03-02", "2026-03-04", "2026-03-06"],
        )
        self.assertTrue(all(o.is_recurring for o in rdate_occs))

    def test_outlook_vtimezone_without_x_wr_timezone_auto_infers_tz(self) -> None:
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "PRODID:-//Microsoft Corporation//Outlook 16.0 MIMEDIR//EN",
                "BEGIN:VTIMEZONE",
                "TZID:Eastern Standard Time",
                "BEGIN:STANDARD",
                "DTSTART:16011104T020000",
                "TZOFFSETFROM:-0400",
                "TZOFFSETTO:-0500",
                "END:STANDARD",
                "END:VTIMEZONE",
                "BEGIN:VEVENT",
                "UID:outlook-no-xwr@example.invalid",
                'DTSTART;TZID="Eastern Standard Time":20260302T140000',
                'DTEND;TZID="Eastern Standard Time":20260302T153000',
                "SUMMARY:Afternoon Sprint Planning",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal = parse_ics_content(ics, "outlook.ics")
        rep = analyze_calendars([cal], AuditConfig(timezone_name="AUTO"))
        self.assertEqual(rep.summary.timezone_name, "America/New_York")
        self.assertEqual(rep.summary.after_hours_hours, 0.0)
        self.assertNotIn("TP013", {f.rule_id for f in rep.findings})


class TestAnalyzerForensicsAndBudgetMath(unittest.TestCase):
    def test_healthy_vs_fragmented_fixtures_and_all_rules(self) -> None:
        healthy_cal = parse_ics_content(read_ics_text(EXAMPLES_DIR / "healthy_maker_week.ics"), "healthy.ics")
        frag_cal = parse_ics_content(read_ics_text(EXAMPLES_DIR / "fragmented_burnout_week.ics"), "fragmented.ics")

        h_rep = analyze_calendars([healthy_cal], AuditConfig(timezone_name="AUTO"))
        f_rep = analyze_calendars([frag_cal], AuditConfig(timezone_name="AUTO"))

        self.assertEqual(h_rep.summary.verdict, "PASS")
        self.assertGreaterEqual(h_rep.summary.composite_score, 90.0)
        self.assertEqual(h_rep.summary.conflict_pairs, 0)
        self.assertEqual(h_rep.summary.marathon_chains, 0)

        self.assertEqual(f_rep.summary.verdict, "FAIL")
        self.assertLess(f_rep.summary.composite_score, 40.0)
        self.assertEqual(f_rep.summary.cancelled_ignored, 1)

        triggered = {f.rule_id for f in f_rep.findings}
        for expected_rule in (
            "TP001", "TP002", "TP003", "TP005", "TP006", "TP007", "TP008",
            "TP009", "TP010", "TP011", "TP012", "TP013", "TP014", "TP015", "TP016",
        ):
            self.assertIn(expected_rule, triggered, f"Expected {expected_rule} to trigger on burnout fixture")

    def test_tp004_no_three_hour_focus_day_triggers(self) -> None:
        # Every workday has a meeting at 11:00-11:30 and 14:30-15:00 so max deep stretch is 150m (< 180m)
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:split-am@example.invalid",
                "DTSTART:20260302T110000Z",
                "DTEND:20260302T113000Z",
                "RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;COUNT=5",
                "SUMMARY:Mid-Morning Split",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:split-pm@example.invalid",
                "DTSTART:20260302T143000Z",
                "DTEND:20260302T150000Z",
                "RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;COUNT=5",
                "SUMMARY:Mid-Afternoon Split",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal = parse_ics_content(ics, "split.ics")
        rep = analyze_calendars([cal], AuditConfig(timezone_name="UTC"))
        self.assertIn("TP004", {f.rule_id for f in rep.findings})

    def test_work_capacity_conservation_invariant(self) -> None:
        frag_cal = parse_ics_content(read_ics_text(EXAMPLES_DIR / "fragmented_burnout_week.ics"), "frag.ics")
        rep = analyze_calendars([frag_cal], AuditConfig(timezone_name="AUTO"))
        s = rep.summary
        shallow_min = sum(
            seg.duration_min
            for d in rep.days
            if d.is_workday
            for seg in d.segments
            if seg.kind == "SHALLOW_OPEN"
        )
        total_accounted = (
            s.deep_work_hours
            + s.in_work_meeting_hours
            + s.switch_tax_hours
            + s.dead_gap_hours
            + (shallow_min / 60.0)
        )
        self.assertAlmostEqual(total_accounted, s.work_capacity_hours, places=1)

    def test_empty_calendar_handles_gracefully(self) -> None:
        empty_ics = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n"
        cal = parse_ics_content(empty_ics, "empty.ics")
        rep = analyze_calendars([cal], AuditConfig(timezone_name="UTC"), from_date=date(2026, 3, 2), to_date=date(2026, 3, 6))
        self.assertEqual(rep.summary.timed_meetings, 0)
        self.assertEqual(rep.summary.composite_score, 100.0)
        self.assertEqual(rep.summary.verdict, "PASS")

    def test_multi_calendar_cross_calendar_conflict_detection(self) -> None:
        cal_a = parse_ics_content(
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:a1\r\nDTSTART:20260302T140000Z\r\nDTEND:20260302T150000Z\r\nSUMMARY:Work Sync\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
            "work.ics",
        )
        cal_b = parse_ics_content(
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:b1\r\nDTSTART:20260302T143000Z\r\nDTEND:20260302T153000Z\r\nSUMMARY:Dentist Appointment\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
            "personal.ics",
        )
        rep = analyze_calendars([cal_a, cal_b], AuditConfig(timezone_name="UTC"))
        self.assertEqual(rep.summary.conflict_pairs, 1)
        self.assertIn("TP006", {f.rule_id for f in rep.findings})

    def test_focus_hold_boundaries_overlap_dedup_weekend_window_and_frag_index(self) -> None:
        # 1) 2-person organizer+attendee meetings & substring words ("Laptop", "Breakdown") must NOT be focus holds
        ics_sub = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:laptop-1on1@example.invalid",
                "DTSTART:20260302T100000Z",
                "DTEND:20260302T110000Z",
                "SUMMARY:Laptop Fleet Refresh 1:1",
                "ORGANIZER:mailto:alice@example.invalid",
                "ATTENDEE;PARTSTAT=ACCEPTED:mailto:bob@example.invalid",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:focus-vp@example.invalid",
                "DTSTART:20260302T140000Z",
                "DTEND:20260302T150000Z",
                "SUMMARY:Q2 Focus Review with VP",
                "ORGANIZER:mailto:alice@example.invalid",
                "ATTENDEE;PARTSTAT=ACCEPTED:mailto:vp@example.invalid",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:cost-breakdown@example.invalid",
                "DTSTART:20260302T160000Z",
                "DTEND:20260302T163000Z",
                "SUMMARY:Cost Breakdown Walkthrough",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        rep_sub = analyze_calendars([parse_ics_content(ics_sub, "sub.ics")], AuditConfig(timezone_name="UTC"))
        self.assertEqual(rep_sub.summary.timed_meetings, 3)
        self.assertEqual(rep_sub.summary.focus_holds, 0)

        # 2) Overlapping after-hours meetings must merge (never exceed total meeting_hours or inflate heatmap)
        ics_ah = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:ah1@example.invalid",
                "DTSTART:20260302T190000Z",
                "DTEND:20260302T193000Z",
                "SUMMARY:Late Sync A",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:ah2@example.invalid",
                "DTSTART:20260302T190000Z",
                "DTEND:20260302T193000Z",
                "SUMMARY:Late Sync B",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        rep_ah = analyze_calendars(
            [parse_ics_content(ics_ah, "ah.ics")],
            AuditConfig(timezone_name="UTC"),
            from_date=date(2026, 3, 2),
            to_date=date(2026, 3, 2),
        )
        self.assertEqual(rep_ah.summary.meeting_hours, 0.5)
        self.assertEqual(rep_ah.summary.after_hours_hours, 0.5)
        self.assertEqual(rep_ah.heatmap[0][19], 50.0)

        # 3) Heavy after-hours outside a mostly pristine workday must NOT clamp fragmentation_index to 100
        ics_frag = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:wk1@example.invalid",
                "DTSTART:20260302T090000Z",
                "DTEND:20260302T100000Z",
                "SUMMARY:Morning Standup",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:cutover@example.invalid",
                "DTSTART:20260302T180000Z",
                "DTEND:20260302T235900Z",
                "SUMMARY:Evening Cutover",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:prep@example.invalid",
                "DTSTART:20260302T060000Z",
                "DTEND:20260302T090000Z",
                "SUMMARY:Early Prep",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        rep_frag = analyze_calendars(
            [parse_ics_content(ics_frag, "frag.ics")],
            AuditConfig(timezone_name="UTC"),
            from_date=date(2026, 3, 2),
            to_date=date(2026, 3, 2),
        )
        self.assertLess(rep_frag.summary.fragmentation_index, 50.0)

        # 4) Weekend-only window has 0.0 work_capacity_hours and skips TP002 while firing TP014
        ics_wknd = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:sat@example.invalid",
                "DTSTART:20260307T100000Z",
                "DTEND:20260307T120000Z",
                "SUMMARY:Weekend Deploy",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        rep_wknd = analyze_calendars(
            [parse_ics_content(ics_wknd, "wknd.ics")],
            AuditConfig(timezone_name="UTC"),
            from_date=date(2026, 3, 7),
            to_date=date(2026, 3, 8),
        )
        self.assertEqual(rep_wknd.summary.work_capacity_hours, 0.0)
        self.assertNotIn("TP002", {f.rule_id for f in rep_wknd.findings})
        self.assertIn("TP014", {f.rule_id for f in rep_wknd.findings})
        self.assertIn("<svg", render_scorecard_svg(rep_wknd))

        # 5) Invalid config bounds raise ValueError cleanly
        with self.assertRaises(ValueError):
            analyze_calendars([parse_ics_content(ics_wknd, "w.ics")], AuditConfig(lunch_start="14:00", lunch_end="13:00"))
        with self.assertRaises(ValueError):
            analyze_calendars([parse_ics_content(ics_wknd, "w.ics")], AuditConfig(hourly_rate=-10.0))


class TestSanitizerReclaimDiffAndSlots(unittest.TestCase):
    def test_sanitizer_strips_all_pii_and_roundtrips(self) -> None:
        raw = read_ics_text(EXAMPLES_DIR / "fragmented_burnout_week.ics")
        clean, manifest = sanitize_ics_text(raw, redact_titles=True, strip_locations=True)

        self.assertGreater(manifest["total_redactions"], 80)
        self.assertNotIn("northstar.example", clean)
        self.assertNotIn("zoom.us", clean)
        self.assertNotIn("482910", clean)
        self.assertNotIn("774109", clean)
        self.assertNotIn("555-234-5678", clean)
        self.assertNotIn("Midtown HQ", clean)
        self.assertIn("@redacted.invalid", clean)
        self.assertIn("[STRIPPED_BY_TIMEPRISM]", clean)
        self.assertIn("[LOCATION_REDACTED]", clean)

        # Round-trip parse must preserve identical meeting count
        orig_rep = analyze_calendars([parse_ics_content(raw, "orig.ics")], AuditConfig(timezone_name="AUTO"))
        clean_rep = analyze_calendars([parse_ics_content(clean, "clean.ics")], AuditConfig(timezone_name="AUTO"))
        self.assertEqual(orig_rep.summary.timed_meetings, clean_rep.summary.timed_meetings)
        self.assertAlmostEqual(orig_rep.summary.meeting_hours, clean_rep.summary.meeting_hours, places=1)
        # Sensitive data rule TP016 must no longer fire on sanitized calendar
        self.assertNotIn("TP016", {f.rule_id for f in clean_rep.findings})

    def test_focus_shield_non_overlapping_and_roundtrip_ics(self) -> None:
        raw = read_ics_text(EXAMPLES_DIR / "fragmented_burnout_week.ics")
        cal = parse_ics_content(raw, "frag.ics")
        rep = analyze_calendars([cal], AuditConfig(timezone_name="AUTO"))
        plan = build_focus_shield_plan(rep, target_deep_hours_per_day=3.0, prefer="morning")

        self.assertGreater(len(plan.blocks), 0)
        self.assertGreater(plan.deep_work_blocks_added, 0)
        self.assertGreater(plan.lunch_shields_added, 0)
        self.assertGreater(plan.recovery_buffers_added, 0)

        # Verify zero overlap between shield blocks themselves
        sorted_blocks = sorted(plan.blocks, key=lambda b: (b.start, b.end))
        for i in range(len(sorted_blocks) - 1):
            self.assertLessEqual(sorted_blocks[i].end, sorted_blocks[i + 1].start)

        # Verify zero overlap with any active timed meeting
        meetings = [o for o in rep.occurrences if o.is_meeting]
        for blk in sorted_blocks:
            for mtg in meetings:
                overlaps = min(blk.end, mtg.end) > max(blk.start, mtg.start)
                self.assertFalse(overlaps, f"Shield block {blk.summary} overlapped meeting {mtg.summary}")

        # Verify serialized ICS round-trips cleanly
        shield_ics = serialize_shield_ics(plan)
        parsed_shield = parse_ics_content(shield_ics, "shield.ics")
        self.assertEqual(len(parsed_shield.raw_events), len(plan.blocks))

        # Verify afternoon & balanced preference modes also produce valid non-overlapping plans
        for pref in ("afternoon", "balanced"):
            alt_plan = build_focus_shield_plan(rep, target_deep_hours_per_day=2.5, prefer=pref)
            self.assertGreater(len(alt_plan.blocks), 0)
            alt_sorted = sorted(alt_plan.blocks, key=lambda b: (b.start, b.end))
            for i in range(len(alt_sorted) - 1):
                self.assertLessEqual(alt_sorted[i].end, alt_sorted[i + 1].start)

    def test_diff_regression_and_improvement_directions(self) -> None:
        h_cal = parse_ics_content(read_ics_text(EXAMPLES_DIR / "healthy_maker_week.ics"), "healthy.ics")
        f_cal = parse_ics_content(read_ics_text(EXAMPLES_DIR / "fragmented_burnout_week.ics"), "frag.ics")
        h_rep = analyze_calendars([h_cal], AuditConfig(timezone_name="AUTO"))
        f_rep = analyze_calendars([f_cal], AuditConfig(timezone_name="AUTO"))

        reg_diff = diff_reports(h_rep, f_rep, before_label="Healthy", after_label="Burnout")
        self.assertEqual(reg_diff.verdict, "FAIL")
        self.assertLess(reg_diff.score_delta, -40.0)
        self.assertGreater(len(reg_diff.regressions), 0)

        imp_diff = diff_reports(f_rep, h_rep, before_label="Burnout", after_label="Healthy")
        self.assertEqual(imp_diff.verdict, "PASS")
        self.assertGreater(imp_diff.score_delta, 40.0)
        self.assertGreater(len(imp_diff.improvements), 0)

    def test_cross_timezone_find_slots_and_allow_focus_holds(self) -> None:
        ny_cal = parse_ics_content(read_ics_text(EXAMPLES_DIR / "healthy_maker_week.ics"), "ny.ics")
        paris_cal = parse_ics_content(read_ics_text(EXAMPLES_DIR / "teammate_paris_week.ics"), "paris.ics")

        strict_slots = find_non_fragmenting_slots([ny_cal, paris_cal], duration_min=45, top_k=5)
        self.assertGreaterEqual(len(strict_slots), 2)
        for sl in strict_slots:
            self.assertGreaterEqual(sl.fairness_score, 85.0)
            self.assertEqual(len(sl.participant_local_times), 2)

        relaxed_slots = find_non_fragmenting_slots([ny_cal, paris_cal], duration_min=45, top_k=8, allow_focus_holds=True)
        self.assertGreater(len(relaxed_slots), len(strict_slots))

    def test_sanitizer_outlook_apple_valarm_salt_and_international_phone(self) -> None:
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-CALDESC:CEO private schedule ceo@secretcorp.example +1 415-555-0199",
                "BEGIN:VEVENT",
                "UID:teams-1@secretcorp.example",
                "RELATED-TO:parent-1@secretcorp.example",
                "DTSTART:20260302T100000Z",
                "DTEND:20260302T110000Z",
                "SUMMARY:Board Sync",
                "DESCRIPTION:Join https://teams.microsoft.com/l/meetup-join/secret123\\nPasscode: 998877\\nDial: +33 1 42 68 50 00\\nDate: 2026-03-02",
                'X-ALT-DESC;FMTTYPE=text/html:<html><body><a href="https://teams.microsoft.com/l/meetup-join/secret123">Join</a> <b>Passcode:</b>&nbsp;998877 alice@secretcorp.example</body></html>',
                "X-MICROSOFT-SKYPETEAMSMEETINGURL:https://teams.microsoft.com/l/meetup-join/secret123",
                'X-MS-OLK-SENDER;CN="Jane CEO":mailto:ceo@secretcorp.example',
                'X-APPLE-STRUCTURED-LOCATION;VALUE=URI;X-ADDRESS="742 Evergreen Terrace";X-TITLE="Home":geo:40.7128,-74.0060',
                "GEO:40.7128;-74.0060",
                "CONTACT:Alice\\, alice@secretcorp.example\\, +1 415-555-0199",
                "COMMENT:Salary note bob@secretcorp.example",
                'ATTACH;FILENAME="merger.pdf":https://docs.google.com/document/d/secret-merger/edit?token=tok999',
                'ATTENDEE;CN="Alice";EMAIL="alice@secretcorp.example";DELEGATED-TO="mailto:bob@secretcorp.example";PARTSTAT=ACCEPTED:mailto:alice@secretcorp.example',
                "BEGIN:VALARM",
                "ACTION:EMAIL",
                "SUMMARY:Secret merger alert",
                "DESCRIPTION:Notify ceo@secretcorp.example",
                "ATTENDEE:mailto:ceo@secretcorp.example",
                "TRIGGER:-PT15M",
                "END:VALARM",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        strict_clean, _ = sanitize_ics_text(ics, redact_titles=True, strip_locations=True, salt="salt-1")
        for leaked in (
            "secretcorp.example",
            "secret123",
            "998877",
            "Evergreen Terrace",
            "40.7128",
            "secret-merger",
            "tok999",
            "merger.pdf",
            "Jane CEO",
            "Secret merger alert",
            "Salary note",
            "415-555-0199",
        ):
            self.assertNotIn(leaked, strict_clean, f"Leaked {leaked!r} in strict sanitized ICS")

        soft_a, _ = sanitize_ics_text(ics, redact_titles=False, strip_locations=False, salt="salt-A")
        soft_b, _ = sanitize_ics_text(ics, redact_titles=False, strip_locations=False, salt="salt-B")
        self.assertNotIn("+33 1 42 68 50 00", soft_a)
        self.assertNotIn("secret123", soft_a)
        self.assertNotIn("998877", soft_a)
        self.assertIn("2026-03-02", soft_a)
        self.assertNotEqual(soft_a, soft_b)

    def test_reclaim_respects_existing_holds_opaque_all_day_and_custom_vtimezone(self) -> None:
        # 1) Never overlaps existing focus/lunch holds on healthy calendar
        healthy = parse_ics_content(read_ics_text(EXAMPLES_DIR / "healthy_maker_week.ics"), "healthy.ics")
        h_rep = analyze_calendars([healthy], AuditConfig(timezone_name="AUTO"))
        h_plan = build_focus_shield_plan(h_rep)
        existing_holds = [o for o in h_rep.occurrences if o.is_focus_hold]
        for blk in h_plan.blocks:
            for hold in existing_holds:
                self.assertFalse(min(blk.end, hold.end) > max(blk.start, hold.start))

        # 2) All-day OPAQUE vacation blocks both reclaim and find-slots
        ics_vac = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:ooo-vac@example.invalid",
                "DTSTART;VALUE=DATE:20260302",
                "DTEND;VALUE=DATE:20260303",
                "TRANSP:OPAQUE",
                "SUMMARY:Out of Office - Vacation",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal_vac = parse_ics_content(ics_vac, "vac.ics")
        self.assertEqual(find_non_fragmenting_slots([cal_vac], duration_min=45, from_date=date(2026, 3, 2), to_date=date(2026, 3, 2)), [])
        rep_vac = analyze_calendars([cal_vac], AuditConfig(timezone_name="UTC"), from_date=date(2026, 3, 2), to_date=date(2026, 3, 2))
        self.assertEqual(build_focus_shield_plan(rep_vac).blocks, [])

        # 3) Custom VTIMEZONE preserved in reclaim without colliding with meetings
        ics_vtz = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "BEGIN:VTIMEZONE",
                "TZID:Custom/OffsetPlus4",
                "BEGIN:STANDARD",
                "TZOFFSETFROM:+0400",
                "TZOFFSETTO:+0400",
                "END:STANDARD",
                "END:VTIMEZONE",
                "X-WR-TIMEZONE:Custom/OffsetPlus4",
                "BEGIN:VEVENT",
                "UID:vtz-pm@example.invalid",
                "DTSTART;TZID=Custom/OffsetPlus4:20260302T140000",
                "DTEND;TZID=Custom/OffsetPlus4:20260302T160000",
                "SUMMARY:Afternoon Workshop",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal_vtz = parse_ics_content(ics_vtz, "vtz.ics")
        rep_vtz = analyze_calendars([cal_vtz], AuditConfig(timezone_name="AUTO"), from_date=date(2026, 3, 2), to_date=date(2026, 3, 2))
        plan_vtz = build_focus_shield_plan(rep_vtz)
        mtg = [o for o in rep_vtz.occurrences if o.is_meeting][0]
        self.assertGreater(len(plan_vtz.blocks), 0)
        for blk in plan_vtz.blocks:
            self.assertFalse(min(blk.end, mtg.end) > max(blk.start, mtg.start))
            self.assertEqual(blk.start.utcoffset().total_seconds(), 14400)  # type: ignore[union-attr]

    def test_diff_5day_vs_7day_normalization_duplicate_series_and_same_filenames(self) -> None:
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:s1@example.invalid",
                "DTSTART:20260302T100000Z",
                "DTEND:20260302T103000Z",
                "RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;COUNT=5",
                "SUMMARY:1:1 Sync",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:s2@example.invalid",
                "DTSTART:20260302T140000Z",
                "DTEND:20260302T143000Z",
                "RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;COUNT=5",
                "SUMMARY:1:1 Sync",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal = parse_ics_content(ics, "calendar.ics")
        r5 = analyze_calendars([cal], AuditConfig(timezone_name="UTC"), from_date=date(2026, 3, 2), to_date=date(2026, 3, 6))
        r7 = analyze_calendars([cal], AuditConfig(timezone_name="UTC"), from_date=date(2026, 3, 2), to_date=date(2026, 3, 8))
        d = diff_reports(r5, r7)
        self.assertEqual(d.verdict, "PASS")
        self.assertEqual(d.deep_work_delta_hours_week, 0.0)
        self.assertEqual(len(d.series_deltas), 1)
        self.assertEqual(d.series_deltas[0].before_hours_week, 5.0)

        # Same filenames across two calendars remain distinct in participant_local_times
        cal_b = parse_ics_content(ics, "calendar.ics")
        slots = find_non_fragmenting_slots([cal, cal_b], duration_min=45, from_date=date(2026, 3, 2), to_date=date(2026, 3, 2))
        self.assertGreater(len(slots), 0)
        self.assertEqual(len(slots[0].participant_local_times), 2)


class TestRenderingSecurityAndCli(unittest.TestCase):
    def test_hostile_xss_summary_safely_escaped_in_html_and_svg(self) -> None:
        hostile = "</script><img src=x onerror=alert(1)>&<script>alert(2)</script>"
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                "UID:xss-1@example.invalid",
                "DTSTART:20260302T100000Z",
                "DTEND:20260302T110000Z",
                f"SUMMARY:{hostile}",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal = parse_ics_content(ics, "xss.ics")
        rep = analyze_calendars([cal], AuditConfig(timezone_name="UTC"))
        html_doc = render_audit_html(rep)
        svg_score = render_scorecard_svg(rep)
        svg_heat = render_heatmap_svg(rep)

        self.assertNotIn("<script>alert(2)</script>", html_doc)
        self.assertNotIn("<img src=x onerror=alert(1)>", html_doc)
        self.assertNotIn("innerHTML", html_doc)
        self.assertNotIn("outerHTML", html_doc)
        self.assertNotIn("document.write", html_doc)
        self.assertNotIn("<script>", svg_score)
        self.assertNotIn("<script>", svg_heat)

        # Also test diff HTML + CSV + Markdown exporters
        diff = diff_reports(rep, rep)
        diff_html = render_diff_html(diff)
        self.assertNotIn("innerHTML", diff_html)
        self.assertIn("TimePrism", export_markdown_audit(rep))
        self.assertIn("TimePrism", export_markdown_diff(diff))
        self.assertIn("uid,title", export_csv_series(rep))

    def test_csv_formula_injection_markdown_pipe_and_custom_workdays_svg(self) -> None:
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "X-WR-TIMEZONE:UTC",
                "BEGIN:VEVENT",
                'UID:=HYPERLINK("http://evil.invalid")',
                "DTSTART:20260302T100000Z",
                "DTEND:20260302T110000Z",
                "RRULE:FREQ=DAILY;COUNT=2",
                "SUMMARY:=CMD|' /C calc'!A0 | PipeTest",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        cal = parse_ics_content(ics, "inj.ics")
        rep = analyze_calendars([cal], AuditConfig(timezone_name="UTC", workdays=(6, 0, 1, 2, 3)))
        csv_lines = export_csv_series(rep).splitlines()
        self.assertEqual(len(csv_lines), 2)
        self.assertTrue(csv_lines[1].startswith("\"'=HYPERLINK"))
        self.assertIn(",'=CMD", csv_lines[1])

        md_out = export_markdown_audit(rep)
        series_row = [line for line in md_out.splitlines() if "PipeTest" in line]
        self.assertTrue(series_row)
        self.assertIn("\\|", series_row[0])

        svg_heat = render_heatmap_svg(rep)
        self.assertEqual(svg_heat.count('stroke-dasharray="4 3"'), 2)

    def test_cli_subcommands_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            buf_out = io.StringIO()
            buf_err = io.StringIO()
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                # PASS gate -> 0
                rc_pass = cli_main(["audit", str(EXAMPLES_DIR / "healthy_maker_week.ics"), "--fail-on-gate"])
                self.assertEqual(rc_pass, 0)

                # FAIL gate -> 2
                rc_fail = cli_main(["audit", str(EXAMPLES_DIR / "fragmented_burnout_week.ics"), "--fail-on-gate"])
                self.assertEqual(rc_fail, 2)

                # Diff regression -> 2
                rc_diff = cli_main([
                    "diff",
                    str(EXAMPLES_DIR / "healthy_maker_week.ics"),
                    str(EXAMPLES_DIR / "fragmented_burnout_week.ics"),
                    "--fail-on-regression",
                ])
                self.assertEqual(rc_diff, 2)

                # Sanitize CLI -> 0
                san_path = out_dir / "sanitized.ics"
                rc_san = cli_main(["sanitize", str(EXAMPLES_DIR / "fragmented_burnout_week.ics"), "-o", str(san_path), "--redact-titles"])
                self.assertEqual(rc_san, 0)
                self.assertTrue(san_path.exists())

                # Reclaim dry-run -> 0 without creating output file
                dry_path = out_dir / "should_not_exist.ics"
                rc_dry = cli_main(["reclaim", str(EXAMPLES_DIR / "fragmented_burnout_week.ics"), "-o", str(dry_path), "--dry-run"])
                self.assertEqual(rc_dry, 0)
                self.assertFalse(dry_path.exists())

                # Export all -> 0 and writes all expected files
                rc_exp = cli_main([
                    "export",
                    str(EXAMPLES_DIR / "fragmented_burnout_week.ics"),
                    "-o",
                    str(out_dir / "bundle"),
                    "--formats",
                    "all",
                ])
                self.assertEqual(rc_exp, 0)

                # Missing file -> exit 1
                rc_missing = cli_main(["audit", str(out_dir / "nonexistent.ics")])
                self.assertEqual(rc_missing, 1)

                # Corrupt gzip -> exit 1 (no unhandled traceback)
                corrupt_gz = out_dir / "bad.ics.gz"
                corrupt_gz.write_bytes(b"\x1f\x8b\x08\x00invalid_gzip")
                rc_corrupt = cli_main(["audit", str(corrupt_gz)])
                self.assertEqual(rc_corrupt, 1)

            bundle = out_dir / "bundle"
            self.assertTrue((bundle / "fragmented_burnout_week_xray_studio.html").exists())
            self.assertTrue((bundle / "fragmented_burnout_week_scorecard.svg").exists())
            self.assertTrue((bundle / "fragmented_burnout_week_heatmap.svg").exists())
            self.assertTrue((bundle / "fragmented_burnout_week_sanitized.ics").exists())
            self.assertTrue((bundle / "fragmented_burnout_week_focus_shield.ics").exists())

        # Also check README.md has zero emojis
        readme = ROOT / "README.md"
        if readme.exists():
            emoji_re = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF]")
            self.assertIsNone(emoji_re.search(readme.read_text(encoding="utf-8")))

    def test_security_and_zero_emoji_static_invariants(self) -> None:
        forbidden_dom = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write")
        forbidden_net = ("urllib.request", "http.client", "import socket", "import requests")
        emoji_re = re.compile(
            "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF]"
        )

        for py_file in (ROOT / "scripts").glob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            for bad in forbidden_net:
                self.assertNotIn(bad, content, f"Forbidden network import {bad} in {py_file.name}")
            if py_file.name == "html_report.py":
                for bad in forbidden_dom:
                    self.assertNotIn(bad, content, f"Forbidden DOM sink {bad} in {py_file.name}")
            self.assertIsNone(emoji_re.search(content), f"Emoji found in {py_file.name}")

        for doc_file in (ROOT / "SKILL.md", ROOT / "references" / "schedule_forensics_guide.md"):
            if doc_file.exists():
                self.assertIsNone(emoji_re.search(doc_file.read_text(encoding="utf-8")), f"Emoji found in {doc_file.name}")

    def test_direct_cli_subprocess_from_external_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as external_cwd:
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "timeprism.py"), "audit", str(EXAMPLES_DIR / "healthy_maker_week.ics")],
                cwd=external_cwd,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            parsed = json.loads(proc.stdout)
            self.assertEqual(parsed["summary"]["verdict"], "PASS")


if __name__ == "__main__":
    unittest.main()
