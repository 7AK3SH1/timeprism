#!/usr/bin/env python3
"""Generate deterministic synthetic RFC 5545 (.ics) showcase and test fixtures for TimePrism."""

from __future__ import annotations

from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.ics_parser import fold_ics_line


def _wrap_calendar(cal_name: str, tzid: str, vevents: list[list[str]]) -> str:
    lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//TimePrism//Synthetic Fixture Generator 1.0//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{cal_name}",
        f"X-WR-TIMEZONE:{tzid}",
    ]
    for ev in vevents:
        lines.append("BEGIN:VEVENT")
        lines.extend(ev)
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold_ics_line(line) for line in lines) + "\r\n"


def _event(
    uid: str,
    start: str,
    end: str,
    summary: str,
    *,
    tzid: str = "America/New_York",
    description: str = "",
    location: str = "",
    rrule: str = "",
    exdate: str = "",
    status: str = "CONFIRMED",
    transp: str = "OPAQUE",
    organizer: tuple[str, str] | None = None,
    attendees: list[tuple[str, str, str]] | None = None,
    categories: str = "",
    all_day: bool = False,
) -> list[str]:
    lines = [
        f"UID:{uid}",
        "DTSTAMP:20260301T120000Z",
    ]
    if all_day:
        lines.append(f"DTSTART;VALUE=DATE:{start}")
        lines.append(f"DTEND;VALUE=DATE:{end}")
    else:
        lines.append(f"DTSTART;TZID={tzid}:{start}")
        lines.append(f"DTEND;TZID={tzid}:{end}")
    lines.append(f"SUMMARY:{summary}")
    if description:
        lines.append(f"DESCRIPTION:{description}")
    if location:
        lines.append(f"LOCATION:{location}")
    if rrule:
        lines.append(f"RRULE:{rrule}")
    if exdate:
        lines.append(f"EXDATE;TZID={tzid}:{exdate}")
    lines.append(f"STATUS:{status}")
    lines.append(f"TRANSP:{transp}")
    if categories:
        lines.append(f"CATEGORIES:{categories}")
    if organizer:
        lines.append(f'ORGANIZER;CN="{organizer[0]}":mailto:{organizer[1]}')
    if attendees:
        for cn, email, partstat in attendees:
            lines.append(
                f'ATTENDEE;CN="{cn}";ROLE=REQ-PARTICIPANT;PARTSTAT={partstat}:mailto:{email}'
            )
    return lines


def build_healthy_maker_week() -> str:
    """Two-week healthy Maker calendar: protected mornings, batched afternoon syncs, clear agendas."""
    org = ("Maya Lin", "maya.lin@northstar.example")
    team_small = [
        ("Maya Lin", "maya.lin@northstar.example", "ACCEPTED"),
        ("Devon Park", "devon.park@northstar.example", "ACCEPTED"),
        ("Sora Sato", "sora.sato@northstar.example", "ACCEPTED"),
    ]
    pair = [
        ("Maya Lin", "maya.lin@northstar.example", "ACCEPTED"),
        ("Devon Park", "devon.park@northstar.example", "ACCEPTED"),
    ]

    events = [
        # Morning Focus Blocks (Mon/Wed/Fri 09:00-12:00, Tue/Thu 09:00-11:00 to preserve transatlantic sync window)
        _event(
            "healthy-focus-am-mwf@northstar.example",
            "20260302T090000",
            "20260302T120000",
            "Deep Work -- Core Architecture & Coding",
            rrule="FREQ=WEEKLY;BYDAY=MO,WE,FR;COUNT=6",
            description="Protected Maker execution window. Async Slack only.",
            categories="Focus,Deep-Work",
        ),
        _event(
            "healthy-focus-am-tuth@northstar.example",
            "20260303T090000",
            "20260303T110000",
            "Deep Work -- Implementation Sprint",
            rrule="FREQ=WEEKLY;BYDAY=TU,TH;COUNT=4",
            description="Protected morning Maker block with 11:00-12:00 open for EU collaboration.",
            categories="Focus,Deep-Work",
        ),
        # Midday Lunch
        _event(
            "healthy-lunch@northstar.example",
            "20260302T120000",
            "20260302T130000",
            "Lunch Break",
            rrule="FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;COUNT=10",
            categories="Personal,Break",
        ),
        # Compact Monday & Thursday afternoon team sync
        _event(
            "healthy-eng-sync@northstar.example",
            "20260302T140000",
            "20260302T144500",
            "Platform Engineering Sync",
            rrule="FREQ=WEEKLY;BYDAY=MO,TH;COUNT=4",
            description="Agenda: 1) Release readiness review. 2) Latency benchmarks. 3) Blocker escalation.",
            location="Remote",
            organizer=org,
            attendees=team_small,
        ),
        # Tuesday 1:1 batched after lunch
        _event(
            "healthy-1on1-devon@northstar.example",
            "20260303T133000",
            "20260303T140000",
            "1:1 Maya / Devon",
            rrule="FREQ=WEEKLY;BYDAY=TU;COUNT=2",
            description="Agenda: Q2 career goals, RFC review feedback, sprint scope.",
            location="Remote",
            organizer=org,
            attendees=pair,
        ),
        # Tuesday architecture review right beside 1:1 (batched!)
        _event(
            "healthy-rfc-review@northstar.example",
            "20260303T141500",
            "20260303T150000",
            "Storage Engine RFC Design Review",
            rrule="FREQ=WEEKLY;BYDAY=TU;COUNT=2",
            description="Agenda: Walk through RFC-042 benchmark results and finalize shard migration decision.",
            location="Remote",
            organizer=org,
            attendees=team_small,
        ),
        # Friday demo & retro (compact 45m)
        _event(
            "healthy-friday-demo@northstar.example",
            "20260306T150000",
            "20260306T154500",
            "Weekly Ship Demo & Retro",
            rrule="FREQ=WEEKLY;BYDAY=FR;COUNT=2",
            description="Agenda: Live demos of shipped work plus top two process improvements for next sprint.",
            location="Remote",
            organizer=org,
            attendees=team_small,
        ),
        # All-day company milestone FYI
        _event(
            "healthy-fyi-release@northstar.example",
            "20260311",
            "20260312",
            "Q1 Release Freeze Day",
            transp="TRANSPARENT",
            all_day=True,
        ),
    ]
    return _wrap_calendar("Healthy Maker Schedule (Baseline)", "America/New_York", events)


def build_fragmented_burnout_week() -> str:
    """Two-week heavily fragmented schedule demonstrating all 16 TimePrism forensics rules."""
    org = ("Jordan Vance", "jordan.vance@northstar.example")
    zombie_roster = [
        ("Jordan Vance", "jordan.vance@northstar.example", "ACCEPTED"),
        ("Alex Chen", "alex.chen@northstar.example", "DECLINED"),
        ("Priya Nair", "priya.nair@northstar.example", "NEEDS-ACTION"),
        ("Liam Ortiz", "liam.ortiz@northstar.example", "DECLINED"),
        ("Elena Costa", "elena.costa@northstar.example", "NEEDS-ACTION"),
        ("Noah Brooks", "noah.brooks@northstar.example", "ACCEPTED"),
    ]
    mega_roster = zombie_roster + [
        ("Camille Laurent", "camille.laurent@northstar.example", "ACCEPTED"),
        ("Marcus Reed", "marcus.reed@northstar.example", "ACCEPTED"),
        ("Hana Kim", "hana.kim@northstar.example", "ACCEPTED"),
        ("Omar Diallo", "omar.diallo@northstar.example", "TENTATIVE"),
        ("Tessa Grant", "tessa.grant@northstar.example", "ACCEPTED"),
        ("Victor Silva", "victor.silva@northstar.example", "NEEDS-ACTION"),
    ]
    squad = [
        ("Jordan Vance", "jordan.vance@northstar.example", "ACCEPTED"),
        ("Alex Chen", "alex.chen@northstar.example", "ACCEPTED"),
        ("Priya Nair", "priya.nair@northstar.example", "ACCEPTED"),
        ("Liam Ortiz", "liam.ortiz@northstar.example", "ACCEPTED"),
    ]

    events = [
        # Daily standup at 09:30 (leaves useless 30m micro-gap at 09:00-09:30!)
        _event(
            "burn-daily-standup@northstar.example",
            "20260302T093000",
            "20260302T100000",
            "Daily Cross-Team Status Standup",
            rrule="FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;COUNT=10",
            description="Join Zoom Meeting https://zoom.us/j/99012345678?pwd=DEMOPLACEHOLDER01\\nMeeting ID: 990 1234 5678\\nPasscode: 482910",
            location="https://zoom.us/j/99012345678?pwd=DEMOPLACEHOLDER01",
            organizer=org,
            attendees=squad,
        ),
        # Scattered 10:45-11:30 recurring sync -> creates 45m dead gap after standup!
        _event(
            "burn-midmorning-sync@northstar.example",
            "20260302T104500",
            "20260302T113000",
            "Product Alignment Check-In",
            rrule="FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;COUNT=10",
            description="",
            location="Remote",
            organizer=org,
            attendees=zombie_roster,
        ),
        # Lunch erasure! 12:00-13:15 recurring working lunch / triage on Mon/Tue/Thu/Fri
        _event(
            "burn-lunch-triage@northstar.example",
            "20260302T120000",
            "20260302T131500",
            "Incident & Backlog Triage",
            rrule="FREQ=WEEKLY;BYDAY=MO,TU,TH,FR;COUNT=8",
            description="Join Teams Meeting. Dial +1 555-234-5678 for urgent escalation. Contact ops.lead@northstar.example.",
            location="Remote",
            organizer=org,
            attendees=squad,
        ),
        # Back-to-back afternoon marathon chain on Mon & Wed (13:30-14:30, 14:30-15:30, 15:30-16:30, 16:30-17:15)
        _event(
            "burn-marathon-1@northstar.example",
            "20260302T133000",
            "20260302T143000",
            "Q2 Roadmap Steering Committee",
            rrule="FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4",
            description="",
            location="Conference Room 4B -- Midtown HQ",
            organizer=org,
            attendees=mega_roster,
        ),
        _event(
            "burn-marathon-2@northstar.example",
            "20260302T143000",
            "20260302T153000",
            "Customer Escalation War Room",
            rrule="FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4",
            description="Join Zoom https://zoom.us/j/99155501928?pwd=DEMOPLACEHOLDER02\\nPasscode: 774109",
            location="Client Innovation Center -- Brooklyn Navy Yard",
            organizer=org,
            attendees=zombie_roster,
        ),
        _event(
            "burn-marathon-3@northstar.example",
            "20260302T153000",
            "20260302T163000",
            "Architecture & Dependencies Sync",
            rrule="FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4",
            description="",
            location="Remote",
            organizer=org,
            attendees=squad,
        ),
        _event(
            "burn-marathon-4@northstar.example",
            "20260302T163000",
            "20260302T171500",
            "Vendor Integration Follow-Up",
            rrule="FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4",
            description="",
            location="Remote",
            status="TENTATIVE",
            organizer=org,
            attendees=squad,
        ),
        # Double-booked conflict on Mondays & Wednesdays at 14:00-15:00!
        _event(
            "burn-conflict-overlap@northstar.example",
            "20260302T140000",
            "20260302T150000",
            "Executive KPI Review (Overlapping Invite)",
            rrule="FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4",
            description="Review weekly ARR, churn metrics, and hiring funnel updates with leadership.",
            location="Remote",
            organizer=org,
            attendees=squad,
        ),
        # Scattered Tue/Thu afternoon meetings slicing afternoon into Swiss cheese
        _event(
            "burn-tue-thu-1@northstar.example",
            "20260303T140000",
            "20260303T144500",
            "Design Critique & Handoff",
            rrule="FREQ=WEEKLY;BYDAY=TU,TH;COUNT=4",
            description="",
            location="Remote",
            organizer=org,
            attendees=squad,
        ),
        _event(
            "burn-tue-thu-2@northstar.example",
            "20260303T153000",
            "20260303T161500",
            "Analytics Metrics Sync",
            rrule="FREQ=WEEKLY;BYDAY=TU,TH;COUNT=4",
            description="",
            location="Remote",
            status="TENTATIVE",
            organizer=org,
            attendees=zombie_roster,
        ),
        _event(
            "burn-tue-thu-3@northstar.example",
            "20260303T170000",
            "20260303T174500",
            "Growth Experiments Readout",
            rrule="FREQ=WEEKLY;BYDAY=TU,TH;COUNT=4",
            description="",
            location="Remote",
            organizer=org,
            attendees=squad,
        ),
        # Early morning & late evening after-hours intrusion
        _event(
            "burn-early-emea@northstar.example",
            "20260303T073000",
            "20260303T083000",
            "EMEA Partner Pipeline Review",
            rrule="FREQ=WEEKLY;BYDAY=TU,TH;COUNT=4",
            description="Review Q2 EMEA partner commitments and contract handoffs.",
            location="Remote",
            organizer=org,
            attendees=squad,
        ),
        _event(
            "burn-late-apac@northstar.example",
            "20260304T190000",
            "20260304T200000",
            "APAC Release Handoff Sync",
            rrule="FREQ=WEEKLY;BYDAY=WE;COUNT=2",
            description="Coordinate APAC production deployment steps and rollback checklist.",
            location="Remote",
            organizer=org,
            attendees=squad,
        ),
        # Weekend encroachment (Saturday morning)
        _event(
            "burn-saturday-check@northstar.example",
            "20260307T100000",
            "20260307T113000",
            "Weekend Launch Readiness Check-In",
            rrule="FREQ=WEEKLY;BYDAY=SA;COUNT=2",
            description="Verify staging smoke tests ahead of Monday marketing launch.",
            location="Remote",
            organizer=org,
            attendees=squad,
        ),
        # Cancelled meeting (should be cleanly ignored by parser/analyzer!)
        _event(
            "burn-cancelled-noise@northstar.example",
            "20260305T140000",
            "20260305T150000",
            "Cancelled Legacy Budget Sync",
            status="CANCELLED",
            organizer=org,
            attendees=squad,
        ),
    ]
    return _wrap_calendar("Fragmented Burnout Calendar (Audit Demo)", "America/New_York", events)


def build_teammate_paris_week() -> str:
    """Two-week Europe/Paris collaborator calendar for cross-timezone find-slots demos."""
    org = ("Camille Laurent", "camille.laurent@northstar.example")
    pair = [
        ("Camille Laurent", "camille.laurent@northstar.example", "ACCEPTED"),
        ("Maya Lin", "maya.lin@northstar.example", "ACCEPTED"),
    ]
    events = [
        _event(
            "paris-morning-standup@northstar.example",
            "20260302T093000",
            "20260302T100000",
            "EU Core Standup",
            tzid="Europe/Paris",
            rrule="FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;COUNT=10",
            description="Daily Paris engineering sync.",
            organizer=org,
            attendees=pair,
        ),
        _event(
            "paris-lunch@northstar.example",
            "20260302T123000",
            "20260302T133000",
            "Dejeuner / Lunch",
            tzid="Europe/Paris",
            rrule="FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;COUNT=10",
            categories="Break",
        ),
        _event(
            "paris-eu-design@northstar.example",
            "20260302T140000",
            "20260302T153000",
            "EU Architecture Workshop",
            tzid="Europe/Paris",
            rrule="FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4",
            description="Agenda: Event schema alignment and latency budget review.",
            organizer=org,
            attendees=pair,
        ),
        _event(
            "paris-tue-planning@northstar.example",
            "20260303T160000",
            "20260303T170000",
            "Sprint Capacity Review",
            tzid="Europe/Paris",
            rrule="FREQ=WEEKLY;BYDAY=TU,TH;COUNT=4",
            description="Agenda: Confirm velocity targets and on-call rotation.",
            organizer=org,
            attendees=pair,
        ),
    ]
    return _wrap_calendar("Teammate Paris Schedule", "Europe/Paris", events)


def main() -> None:
    out_dir = Path(__file__).resolve().parent
    (out_dir / "healthy_maker_week.ics").write_text(build_healthy_maker_week(), encoding="utf-8", newline="")
    (out_dir / "fragmented_burnout_week.ics").write_text(build_fragmented_burnout_week(), encoding="utf-8", newline="")
    (out_dir / "teammate_paris_week.ics").write_text(build_teammate_paris_week(), encoding="utf-8", newline="")
    print("Generated 3 synthetic RFC 5545 fixtures in", out_dir)


if __name__ == "__main__":
    main()
