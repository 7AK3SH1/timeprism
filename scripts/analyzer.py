"""16-rule calendar forensics, Swiss-Cheese fragmentation, switch-tax, and meeting cost engine."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
import re

from .ics_parser import (
    ParsedCalendar,
    expand_calendars,
    infer_analysis_window,
    resolve_timezone,
)
from .models import (
    AuditConfig,
    AuditReport,
    AuditSummary,
    DayBreakdown,
    DaySegment,
    EventOccurrence,
    Finding,
    SeriesSummary,
)
from .sanitizer import VIDEO_URL_RE, detect_sensitive_patterns

WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

FOCUS_HOLD_RE = re.compile(
    r"(?i)(?:"
    r"\bfocus\s+(?:block|time|shield|hold|session|hours?)\b"
    r"|^\s*focus\s*$"
    r"|\bdeep[\s-]+work\b"
    r"|\bmaker\s+(?:block|time|hours?)\b"
    r"|\bno[\s-]+meetings?\b"
    r"|\bheads[\s-]+down\b"
    r"|\b(?:coding|writing|study|reading)\s+block\b"
    r"|\blunch(?:\s+(?:break|shield|hold))?\b"
    r"|\bdejeuner\b"
    r"|\brecovery\s+buffer\b"
    r"|\bdecompression\b"
    r"|\bfocus[\s-]+shield\b"
    r"|\b(?:personal|coffee|tea)\s+break\b"
    r"|^\s*break(?:\s*/\s*personal)?\s*$"
    r"|\bgym\b"
    r"|\bworkout\b"
    r"|\bcommute\b"
    r"|\bout\s+of\s+office\b"
    r"|\booo\b"
    r"|\bpto\b"
    r"|\bvacation\b"
    r"|\bdo\s+not\s+book\b"
    r"|\bhold\s*[-:]\s*focus\b"
    r")"
)
FOCUS_HOLD_CATEGORIES = frozenset(
    {
        "timeprism",
        "focus-shield",
        "focus",
        "deep-work",
        "deep work",
        "maker",
        "lunch",
        "break",
        "personal",
        "ooo",
        "pto",
        "vacation",
    }
)

VIRTUAL_LOCATION_TOKENS = (
    "zoom",
    "meet.google",
    "google meet",
    "teams",
    "microsoft teams",
    "webex",
    "whereby",
    "slack huddle",
    "huddle",
    "virtual",
    "remote",
    "online",
    "phone",
    "call",
    "dial-in",
    "discord",
    "http://",
    "https://",
    "[meeting_link_redacted",
)

BOILERPLATE_STRIP_RE = re.compile(
    r"(?i)(join\s+(?:zoom|teams|google\s+meet|webex)\s+meeting|https?://\S+|meeting\s*id\s*[:#-]?\s*[\d\s-]+|passcode\s*[:#-]?\s*\S+|dial\s+by\s+your\s+location|one\s+tap\s+mobile|\+\d[\d\s().-]{7,}|microsoft\s+teams\s+need\s+help\?)"
)


def parse_hhmm(value: str) -> int:
    """Parse HH:MM into minutes from midnight."""
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Expected HH:MM time format, got: {value!r}")
    hh, mm = int(parts[0]), int(parts[1])
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError(f"Invalid HH:MM time value: {value!r}")
    return hh * 60 + mm


def _is_focus_hold(occ: EventOccurrence) -> bool:
    """Identify self-scheduled focus blocks, lunch holds, or personal recovery buffers."""
    if occ.all_day:
        return False
    cat_tokens = {c.strip().lower() for c in occ.categories if c.strip()}
    if "timeprism" in cat_tokens or "focus-shield" in cat_tokens:
        return True
    # Multi-person meetings (>= 2 distinct participants including organizer) are meetings, not solo focus holds
    if _participant_count(occ) >= 2:
        return False
    if cat_tokens & FOCUS_HOLD_CATEGORIES:
        return True
    return bool(FOCUS_HOLD_RE.search(occ.summary))


def _is_virtual_location(location: str) -> bool:
    if not location.strip():
        return True
    low = location.lower().strip()
    return any(tok in low for tok in VIRTUAL_LOCATION_TOKENS)


def _meaningful_agenda_chars(description: str) -> int:
    if not description:
        return 0
    stripped = BOILERPLATE_STRIP_RE.sub(" ", description)
    stripped = re.sub(r"[\s_=*#~-]{2,}", " ", stripped).strip()
    return len(stripped)


def _participant_count(occ: EventOccurrence) -> int:
    emails: set[str] = set()
    if occ.organizer_email:
        emails.add(occ.organizer_email)
    for a in occ.attendees:
        if a.partstat != "DECLINED":
            if a.email:
                emails.add(a.email)
            else:
                emails.add(f"anon-{a.name}")
    return max(1, len(emails))


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged = [ordered[0]]
    for st, en in ordered[1:]:
        prev_st, prev_en = merged[-1]
        if st <= prev_en:
            merged[-1] = (prev_st, max(prev_en, en))
        else:
            merged.append((st, en))
    return merged


def _overlap_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Return merged sub-intervals where >= 2 intervals overlap simultaneously."""
    if len(intervals) < 2:
        return []
    events: list[tuple[int, int]] = []
    for st, en in intervals:
        if en > st:
            events.append((st, 1))
            events.append((en, -1))
    events.sort(key=lambda x: (x[0], x[1]))
    active = 0
    ov_start: int | None = None
    overlaps: list[tuple[int, int]] = []
    for t, delta in events:
        prev = active
        active += delta
        if prev < 2 and active >= 2:
            ov_start = t
        elif prev >= 2 and active < 2 and ov_start is not None:
            if t > ov_start:
                overlaps.append((ov_start, t))
            ov_start = None
    return overlaps


def analyze_calendars(
    calendars: list[ParsedCalendar],
    config: AuditConfig | None = None,
    *,
    from_date: date | None = None,
    to_date: date | None = None,
) -> AuditReport:
    """Run complete calendar forensics, Swiss-Cheese analysis, and 16-rule scoring."""
    cfg = config or AuditConfig()
    vtz_combined: dict[str, object] = {}
    for c in calendars:
        vtz_combined.update(c.vtimezone_offsets)

    tz_name_in = cfg.timezone_name
    if not tz_name_in or tz_name_in == "AUTO":
        tz_name_in = next((c.default_tz_name for c in calendars if c.default_tz_name and c.default_tz_name != "UTC"), "UTC")

    target_tz, resolved_tz_name = resolve_timezone(tz_name_in, vtz_combined)  # type: ignore[arg-type]
    cfg = AuditConfig(
        timezone_name=resolved_tz_name,
        work_start=cfg.work_start,
        work_end=cfg.work_end,
        lunch_start=cfg.lunch_start,
        lunch_end=cfg.lunch_end,
        workdays=cfg.workdays,
        deep_block_min=cfg.deep_block_min,
        dead_gap_max_min=cfg.dead_gap_max_min,
        switch_tax_min=cfg.switch_tax_min,
        hourly_rate=cfg.hourly_rate,
        currency=cfg.currency.upper(),
        owner_email=cfg.owner_email,
    )

    work_start_min = parse_hhmm(cfg.work_start)
    work_end_min = parse_hhmm(cfg.work_end)
    if work_end_min <= work_start_min:
        raise ValueError("work_end must be later than work_start.")
    lunch_start_min = parse_hhmm(cfg.lunch_start)
    lunch_end_min = parse_hhmm(cfg.lunch_end)
    if lunch_end_min <= lunch_start_min:
        raise ValueError("lunch_end must be later than lunch_start.")
    if cfg.deep_block_min < 15:
        raise ValueError("deep_block_min must be at least 15 minutes.")
    if cfg.dead_gap_max_min < 5:
        raise ValueError("dead_gap_max_min must be at least 5 minutes.")
    if cfg.switch_tax_min < 0:
        raise ValueError("switch_tax_min must be >= 0.")
    if cfg.hourly_rate < 0:
        raise ValueError("hourly_rate must be >= 0.")

    win_start, win_end = infer_analysis_window(calendars, target_tz, from_date=from_date, to_date=to_date)
    occurrences, cancelled_count, parse_warnings = expand_calendars(calendars, target_tz, win_start, win_end)

    # Enrich occurrences with classifications, agenda density, sensitive data, and economics
    timed_meetings: list[EventOccurrence] = []
    focus_holds: list[EventOccurrence] = []
    all_day_events: list[EventOccurrence] = []

    for occ in occurrences:
        occ.attendee_count = len(occ.attendees)
        occ.declined_count = sum(1 for a in occ.attendees if a.partstat == "DECLINED")
        occ.unanswered_count = sum(1 for a in occ.attendees if a.partstat == "NEEDS-ACTION")
        occ.has_virtual_link = bool(
            VIDEO_URL_RE.search(occ.description)
            or VIDEO_URL_RE.search(occ.location)
            or _is_virtual_location(occ.location) and bool(occ.location)
        )
        sens = detect_sensitive_patterns(f"{occ.description}\n{occ.location}")
        occ.has_sensitive_data = bool(sens)
        occ.meaningful_agenda_chars = _meaningful_agenda_chars(occ.description)

        if occ.all_day:
            all_day_events.append(occ)
            continue

        if occ.transp == "TRANSPARENT" or occ.self_partstat == "DECLINED":
            continue

        if _is_focus_hold(occ):
            occ.is_focus_hold = True
            focus_holds.append(occ)
            continue

        occ.is_meeting = True
        participants = _participant_count(occ)
        occ.estimated_cost = (occ.duration_min / 60.0) * participants * cfg.hourly_rate
        timed_meetings.append(occ)

    # Detect exact pairwise conflicts across all blocking timed meetings
    conflict_pairs: list[tuple[EventOccurrence, EventOccurrence]] = []
    sorted_m = sorted(timed_meetings, key=lambda o: (o.start, o.end))
    for i, a in enumerate(sorted_m):
        for j in range(i + 1, len(sorted_m)):
            b = sorted_m[j]
            if b.start >= a.end:
                break
            a.is_conflict = True
            b.is_conflict = True
            conflict_pairs.append((a, b))

    # Build day-by-day calendar map
    total_days = (win_end - win_start).days + 1
    weeks_spanned = max(1.0 / 7.0, total_days / 7.0)
    workdays_count = 0

    meetings_by_date: dict[date, list[EventOccurrence]] = defaultdict(list)
    holds_by_date: dict[date, list[EventOccurrence]] = defaultdict(list)

    for occ in timed_meetings:
        cur_d = max(win_start, occ.start.date())
        end_d = min(win_end, (occ.end - timedelta(seconds=1)).date())
        while cur_d <= end_d:
            meetings_by_date[cur_d].append(occ)
            cur_d += timedelta(days=1)

    for occ in focus_holds:
        cur_d = max(win_start, occ.start.date())
        end_d = min(win_end, (occ.end - timedelta(seconds=1)).date())
        while cur_d <= end_d:
            holds_by_date[cur_d].append(occ)
            cur_d += timedelta(days=1)

    # 7x24 circadian heatmap accumulation (minutes occupied / number of occurrences of that weekday)
    weekday_day_counts = [0] * 7
    heatmap_minutes = [[0.0] * 24 for _ in range(7)]
    weekday_meeting_min = [0.0] * 7
    weekday_deep_min = [0.0] * 7

    days_breakdown: list[DayBreakdown] = []
    total_meeting_min = 0.0
    total_in_work_meeting_min = 0.0
    total_deep_work_min = 0.0
    total_dead_gap_min = 0.0
    total_switch_tax_min = 0.0
    total_after_hours_min = 0.0
    total_weekend_min = 0.0
    total_marathon_chains = 0
    lunch_blocked_days = 0
    total_deep_blocks = 0
    marathon_examples: list[str] = []
    after_hours_examples: list[str] = []
    weekend_examples: list[str] = []
    teleport_examples: list[str] = []

    workday_span_min = work_end_min - work_start_min

    for offset in range(total_days):
        d = win_start + timedelta(days=offset)
        wd = d.weekday()
        weekday_day_counts[wd] += 1
        is_workday = wd in cfg.workdays
        if is_workday:
            workdays_count += 1

        day_start_dt = datetime.combine(d, time(0, 0), tzinfo=target_tz)
        day_end_dt = day_start_dt + timedelta(days=1)

        day_meetings = meetings_by_date.get(d, [])
        day_holds = holds_by_date.get(d, [])

        raw_intervals_full: list[tuple[int, int, EventOccurrence]] = []
        work_intervals: list[tuple[int, int]] = []
        after_hours_intervals: list[tuple[int, int]] = []

        for m in day_meetings:
            st_dt = max(m.start, day_start_dt)
            en_dt = min(m.end, day_end_dt)
            st_m = int((st_dt - day_start_dt).total_seconds() // 60)
            en_m = int((en_dt - day_start_dt).total_seconds() // 60)
            if en_m <= st_m:
                continue
            raw_intervals_full.append((st_m, en_m, m))

            if is_workday:
                # Portion inside work hours vs outside
                in_st = max(st_m, work_start_min)
                in_en = min(en_m, work_end_min)
                if in_en > in_st:
                    work_intervals.append((in_st, in_en))
                has_ah = False
                if st_m < work_start_min:
                    ah_end = min(en_m, work_start_min)
                    if ah_end > st_m:
                        after_hours_intervals.append((st_m, ah_end))
                        has_ah = True
                if en_m > work_end_min:
                    ah_start = max(st_m, work_end_min)
                    if en_m > ah_start:
                        after_hours_intervals.append((ah_start, en_m))
                        has_ah = True
                if has_ah:
                    m.is_after_hours = True
                    if len(after_hours_examples) < 8:
                        after_hours_examples.append(
                            f"{d.isoformat()} {m.start.strftime('%H:%M')}-{m.end.strftime('%H:%M')} {m.summary}"
                        )
            else:
                m.is_weekend = True
                m.is_after_hours = True
                if len(weekend_examples) < 8:
                    weekend_examples.append(
                        f"{d.isoformat()} ({WEEKDAY_NAMES[wd]}) {m.start.strftime('%H:%M')} {m.summary}"
                    )

        # Unique occupied minutes across full day (merged so overlaps never double-count meeting time or heatmap)
        merged_full = _merge_intervals([(s, e) for s, e, _ in raw_intervals_full])
        for ms, me in merged_full:
            for hr in range(24):
                h_st = hr * 60
                h_en = h_st + 60
                ov = max(0, min(me, h_en) - max(ms, h_st))
                if ov > 0:
                    heatmap_minutes[wd][hr] += ov

        day_total_meeting_min = sum(e - s for s, e in merged_full)
        day_after_hours_min = float(sum(e - s for s, e in _merge_intervals(after_hours_intervals)))
        weekday_meeting_min[wd] += day_total_meeting_min
        total_meeting_min += day_total_meeting_min
        if not is_workday:
            total_weekend_min += day_total_meeting_min
        else:
            total_after_hours_min += day_after_hours_min

        # Check physical location teleports on same day (filter physical venues first so remote overlaps never mask transit)
        physical_intervals = [
            (s, e, m)
            for s, e, m in sorted(raw_intervals_full, key=lambda x: (x[0], x[1]))
            if m.location and not _is_virtual_location(m.location)
        ]
        for idx in range(len(physical_intervals) - 1):
            s1, e1, m1 = physical_intervals[idx]
            s2, e2, m2 = physical_intervals[idx + 1]
            gap_m = s2 - e1
            if 0 <= gap_m <= 15 and m1.location.strip().lower() != m2.location.strip().lower():
                teleport_examples.append(
                    f"{d.isoformat()} {m1.summary} ({m1.location}) -> {m2.summary} ({m2.location}) [{gap_m}m gap]"
                )
        raw_intervals_full.sort(key=lambda x: (x[0], x[1]))

        # Marathon chains (consecutive meetings with <= 5m gap, >= 3 meetings and >= 120m total)
        day_marathons = 0
        if raw_intervals_full:
            chain_count = 1
            chain_start = raw_intervals_full[0][0]
            chain_end = raw_intervals_full[0][1]
            chain_titles = [raw_intervals_full[0][2].summary]
            for s, e, m in raw_intervals_full[1:]:
                if s - chain_end <= 5:
                    chain_count += 1
                    chain_end = max(chain_end, e)
                    chain_titles.append(m.summary)
                else:
                    if chain_count >= 3 and (chain_end - chain_start) >= 120:
                        day_marathons += 1
                        if len(marathon_examples) < 8:
                            marathon_examples.append(
                                f"{d.isoformat()} {chain_count} back-to-back meetings ({chain_end - chain_start}m): {chain_titles[0]} ..."
                            )
                    chain_count = 1
                    chain_start = s
                    chain_end = e
                    chain_titles = [m.summary]
            if chain_count >= 3 and (chain_end - chain_start) >= 120:
                day_marathons += 1
                if len(marathon_examples) < 8:
                    marathon_examples.append(
                        f"{d.isoformat()} {chain_count} back-to-back meetings ({chain_end - chain_start}m): {chain_titles[0]} ..."
                    )
        total_marathon_chains += day_marathons

        # Focus holds inside workday
        hold_intervals: list[tuple[int, int]] = []
        for h in day_holds:
            st_dt = max(h.start, day_start_dt)
            en_dt = min(h.end, day_end_dt)
            st_m = max(work_start_min, int((st_dt - day_start_dt).total_seconds() // 60))
            en_m = min(work_end_min, int((en_dt - day_start_dt).total_seconds() // 60))
            if en_m > st_m:
                hold_intervals.append((st_m, en_m))
        merged_holds = _merge_intervals(hold_intervals)
        day_focus_hold_min = sum(e - s for s, e in merged_holds)

        # Workday Swiss-Cheese segmentation
        segments: list[DaySegment] = []
        day_deep_min = 0.0
        day_dead_min = 0.0
        day_tax_min = 0.0
        day_conflict_min = 0.0
        day_deep_blocks = 0
        day_longest_deep = 0.0
        lunch_blocked = False

        if is_workday:
            merged_work = _merge_intervals(work_intervals)
            total_in_work_meeting_min += sum(e - s for s, e in merged_work)
            conflict_work = _overlap_intervals(work_intervals)
            day_conflict_min = sum(e - s for s, e in conflict_work)

            # Check lunch window for at least 30m continuous meeting-free break
            lunch_busy = _merge_intervals(
                [
                    (max(s, lunch_start_min), min(e, lunch_end_min))
                    for s, e in merged_work
                    if min(e, lunch_end_min) > max(s, lunch_start_min)
                ]
            )
            cur_l = lunch_start_min
            max_lunch_free = 0
            for ls, le in lunch_busy:
                max_lunch_free = max(max_lunch_free, ls - cur_l)
                cur_l = max(cur_l, le)
            max_lunch_free = max(max_lunch_free, lunch_end_min - cur_l)
            if max_lunch_free < 30:
                lunch_blocked = True
                lunch_blocked_days += 1

            # Walk across [work_start_min, work_end_min] to build exact non-overlapping segments
            cursor = work_start_min
            prev_was_meeting = False

            def _emit_gap(gap_start: int, gap_end: int, after_meeting: bool) -> None:
                nonlocal day_tax_min, day_deep_min, day_dead_min, day_deep_blocks, day_longest_deep
                gap_len = gap_end - gap_start
                if gap_len <= 0:
                    return
                usable_start = gap_start
                if after_meeting and cfg.switch_tax_min > 0:
                    tax = min(gap_len, cfg.switch_tax_min)
                    segments.append(DaySegment("SWITCH_TAX", gap_start, gap_start + tax, "Context switch recovery"))
                    day_tax_min += tax
                    usable_start += tax

                usable_len = gap_end - usable_start
                if usable_len <= 0:
                    return
                if usable_len >= cfg.deep_block_min:
                    segments.append(DaySegment("DEEP_WORK", usable_start, gap_end, f"Deep work ({usable_len}m)"))
                    day_deep_min += usable_len
                    day_deep_blocks += 1
                    day_longest_deep = max(day_longest_deep, float(usable_len))
                elif usable_len < cfg.dead_gap_max_min:
                    segments.append(DaySegment("DEAD_GAP", usable_start, gap_end, f"Shattered gap ({usable_len}m)"))
                    day_dead_min += usable_len
                else:
                    segments.append(DaySegment("SHALLOW_OPEN", usable_start, gap_end, f"Shallow open ({usable_len}m)"))

            for ms, me in merged_work:
                if ms > cursor:
                    _emit_gap(cursor, ms, prev_was_meeting)
                # Split meeting block around any conflict intervals for clear rendering
                sub_conflicts = [(max(cs, ms), min(ce, me)) for cs, ce in conflict_work if min(ce, me) > max(cs, ms)]
                mc = ms
                for cs, ce in sub_conflicts:
                    if cs > mc:
                        segments.append(DaySegment("MEETING", mc, cs, "Scheduled meeting"))
                    segments.append(DaySegment("CONFLICT", cs, ce, "Double-booked conflict"))
                    mc = ce
                if mc < me:
                    segments.append(DaySegment("MEETING", mc, me, "Scheduled meeting"))
                cursor = me
                prev_was_meeting = True

            if cursor < work_end_min:
                _emit_gap(cursor, work_end_min, prev_was_meeting)

            weekday_deep_min[wd] += day_deep_min
            total_deep_work_min += day_deep_min
            total_dead_gap_min += day_dead_min
            total_switch_tax_min += day_tax_min
            total_deep_blocks += day_deep_blocks

        days_breakdown.append(
            DayBreakdown(
                date=d.isoformat(),
                weekday=WEEKDAY_NAMES[wd],
                is_workday=is_workday,
                work_start_min=work_start_min,
                work_end_min=work_end_min,
                meeting_min=day_total_meeting_min,
                focus_hold_min=day_focus_hold_min,
                deep_work_min=day_deep_min,
                dead_gap_min=day_dead_min,
                switch_tax_min=day_tax_min,
                conflict_min=day_conflict_min,
                deep_blocks_count=day_deep_blocks,
                longest_deep_block_min=day_longest_deep,
                marathon_chains=day_marathons,
                lunch_blocked=lunch_blocked,
                after_hours_min=day_after_hours_min,
                segments=segments,
            )
        )

    # Normalize 7x24 heatmap to average % occupancy per weekday/hour (0..100)
    heatmap_pct: list[list[float]] = []
    for wd in range(7):
        denom = max(1, weekday_day_counts[wd]) * 60.0
        heatmap_pct.append([min(100.0, (heatmap_minutes[wd][hr] / denom) * 100.0) for hr in range(24)])

    # Effective weeks spanned: normalize by configured workweeks when workdays exist so a 5-day Mon-Fri export
    # and a 7-day Mon-Sun export of identical workweek schedules share identical weekly rates.
    if workdays_count > 0:
        weeks_spanned = max(total_days / 7.0, workdays_count / max(1, len(cfg.workdays)))
    else:
        weeks_spanned = max(1.0 / 7.0, total_days / 7.0)

    # Group recurring series summaries & zombie detection
    series_groups: dict[str, list[EventOccurrence]] = defaultdict(list)
    for m in timed_meetings:
        if m.is_recurring:
            series_groups[m.uid].append(m)

    annual_multiplier = 52.0 / max(1.0, weeks_spanned)
    series_summaries: list[SeriesSummary] = []
    recurring_meeting_hours = 0.0

    for uid, group in series_groups.items():
        inst = len(group)
        total_h = sum(o.duration_min for o in group) / 60.0
        recurring_meeting_hours += total_h
        avg_dur = (total_h * 60.0) / inst
        avg_att = sum(_participant_count(o) for o in group) / inst
        total_att_slots = sum(o.attendee_count for o in group)
        declined_rate = (sum(o.declined_count for o in group) / total_att_slots * 100.0) if total_att_slots else 0.0
        unanswered_rate = (sum(o.unanswered_count for o in group) / total_att_slots * 100.0) if total_att_slots else 0.0
        has_agenda = any(o.meaningful_agenda_chars >= 25 for o in group)
        ann_hours = total_h * annual_multiplier
        ann_cost = sum(o.estimated_cost for o in group) * annual_multiplier
        is_zombie = (
            inst >= 3
            and avg_att >= 4
            and ((declined_rate + unanswered_rate) >= 35.0 or not has_agenda)
        )
        series_summaries.append(
            SeriesSummary(
                uid=uid,
                title=group[0].summary,
                instances=inst,
                avg_duration_min=avg_dur,
                total_hours_window=total_h,
                annualized_hours=ann_hours,
                avg_attendees=avg_att,
                declined_rate_pct=declined_rate,
                unanswered_rate_pct=unanswered_rate,
                has_agenda=has_agenda,
                annualized_cost=ann_cost,
                is_zombie=is_zombie,
                calendar_source=group[0].calendar_source,
            )
        )

    series_summaries.sort(key=lambda s: (-s.annualized_cost, -s.annualized_hours, s.title))

    # Aggregate core ratios
    work_capacity_hours = (workdays_count * workday_span_min) / 60.0 if workdays_count > 0 else 0.0
    meeting_hours = total_meeting_min / 60.0
    in_work_meeting_hours = total_in_work_meeting_min / 60.0
    deep_work_hours = total_deep_work_min / 60.0
    dead_gap_hours = total_dead_gap_min / 60.0
    switch_tax_hours = total_switch_tax_min / 60.0
    after_hours_hours = total_after_hours_min / 60.0
    weekend_hours = total_weekend_min / 60.0

    if work_capacity_hours > 0.0:
        meeting_load_pct = min(100.0, (meeting_hours / work_capacity_hours) * 100.0)
        deep_work_pct = min(100.0, (deep_work_hours / work_capacity_hours) * 100.0)
        switch_tax_pct = min(100.0, (switch_tax_hours / work_capacity_hours) * 100.0)
        # Fragmentation index (0 = pristine unbroken maker schedule, 100 = completely shattered)
        free_work_hours = max(0.01, work_capacity_hours - min(work_capacity_hours, in_work_meeting_hours))
        shattered_share = min(1.0, (dead_gap_hours + switch_tax_hours) / free_work_hours)
        fragmentation_index = min(100.0, round((0.60 * shattered_share + 0.40 * (meeting_load_pct / 100.0)) * 100.0, 1))
    else:
        meeting_load_pct = 0.0
        deep_work_pct = 0.0
        switch_tax_pct = 0.0
        fragmentation_index = 0.0
    deep_blocks_per_week = total_deep_blocks / max(1.0, weeks_spanned)

    annualized_meeting_hours = meeting_hours * annual_multiplier
    annualized_meeting_cost = sum(m.estimated_cost for m in timed_meetings) * annual_multiplier

    # Evaluate 16 Deterministic Forensics Rules (TP001 - TP016)
    findings: list[Finding] = []
    focus_pen = 0.0
    hygiene_pen = 0.0
    boundary_pen = 0.0

    workday_list = [d for d in days_breakdown if d.is_workday]
    shattered_days = [d for d in workday_list if d.deep_blocks_count < 2 and (d.dead_gap_min >= 45 or d.meeting_min >= 240)]

    # TP001: Swiss-Cheese Fragmentation
    if workdays_count > 0 and (len(shattered_days) / workdays_count) >= 0.4:
        sev = "high" if (len(shattered_days) / workdays_count) >= 0.65 else "medium"
        pen = 24.0 if sev == "high" else 14.0
        focus_pen += pen
        findings.append(
            Finding(
                rule_id="TP001",
                pillar="focus",
                severity=sev,
                title="Swiss-Cheese Workday Fragmentation",
                detail=(
                    f"{len(shattered_days)} of {workdays_count} workdays lack two {cfg.deep_block_min}m+ "
                    f"deep-work blocks, leaving {dead_gap_hours:.1f}h stranded in sub-{cfg.dead_gap_max_min}m micro-gaps."
                ),
                recommendation="Cluster recurring meetings into adjacent afternoon blocks and run `timeprism reclaim` to lock morning deep-work shields.",
                penalty=pen,
                affected_count=len(shattered_days),
                examples=[f"{d.date} ({d.weekday}): {d.deep_blocks_count} deep blocks, {int(d.dead_gap_min)}m dead gaps" for d in shattered_days[:5]],
            )
        )

    # TP002: Heavy Meeting Load
    if work_capacity_hours > 0.0 and meeting_load_pct >= 45.0:
        sev = "high" if meeting_load_pct >= 60.0 else "medium"
        pen = 24.0 if sev == "high" else 14.0
        focus_pen += pen
        findings.append(
            Finding(
                rule_id="TP002",
                pillar="focus",
                severity=sev,
                title="Excessive Meeting Load",
                detail=(
                    f"Scheduled meetings consume {meeting_hours:.1f}h ({meeting_load_pct:.1f}% of {work_capacity_hours:.1f}h "
                    f"work capacity), crowding out execution capacity."
                ),
                recommendation="Audit top cost series, convert status readouts to async memos, and cap recurring meeting load below 35%.",
                penalty=pen,
                affected_count=len(timed_meetings),
                examples=[f"{s.title}: {s.annualized_hours:.0f}h/yr" for s in series_summaries[:4]],
            )
        )

    # TP003: Context-Switch Cognitive Tax
    if work_capacity_hours > 0.0 and switch_tax_pct >= 10.0:
        sev = "high" if switch_tax_pct >= 16.0 else "medium"
        pen = 18.0 if sev == "high" else 10.0
        focus_pen += pen
        findings.append(
            Finding(
                rule_id="TP003",
                pillar="focus",
                severity=sev,
                title="High Context-Switch Cognitive Tax",
                detail=(
                    f"Estimated post-meeting cognitive recovery consumes {switch_tax_hours:.1f}h "
                    f"({switch_tax_pct:.1f}% of work capacity) at {cfg.switch_tax_min}m per isolated meeting boundary."
                ),
                recommendation="Batch 1:1s and syncs back-to-back with intentional buffers rather than scattering standalone 30m meetings across the day.",
                penalty=pen,
                affected_count=sum(1 for d in workday_list if d.switch_tax_min >= 45),
                examples=[f"{d.date} ({d.weekday}): {int(d.switch_tax_min)}m switch tax" for d in sorted(workday_list, key=lambda x: -x.switch_tax_min)[:4] if d.switch_tax_min > 0],
            )
        )

    # TP004: Zero Deep-Focus Days (>= 180m uninterrupted block)
    days_with_3h_block = [d for d in workday_list if d.longest_deep_block_min >= 180]
    if workdays_count >= 5 and len(days_with_3h_block) == 0:
        pen = 18.0
        focus_pen += pen
        findings.append(
            Finding(
                rule_id="TP004",
                pillar="focus",
                severity="high",
                title="No Uninterrupted Half-Day Focus Window",
                detail=f"Zero of {workdays_count} workdays preserve a single 3-hour (180m+) continuous deep-work stretch.",
                recommendation="Establish at least one protected half-day Maker block per week (e.g., Tuesday/Wednesday morning).",
                penalty=pen,
                affected_count=workdays_count,
                examples=[f"Best workday stretch: {int(max((d.longest_deep_block_min for d in workday_list), default=0))}m"],
            )
        )

    # TP005: Recurring Series Structural Lock-In
    recurring_share_pct = (recurring_meeting_hours / work_capacity_hours) * 100.0 if work_capacity_hours > 0.0 else 0.0
    if work_capacity_hours > 0.0 and recurring_share_pct >= 30.0:
        sev = "high" if recurring_share_pct >= 45.0 else "medium"
        pen = 16.0 if sev == "high" else 10.0
        focus_pen += pen
        findings.append(
            Finding(
                rule_id="TP005",
                pillar="focus",
                severity=sev,
                title="Recurring Meeting Structural Lock-In",
                detail=(
                    f"Repeating series pre-commit {recurring_meeting_hours:.1f}h ({recurring_share_pct:.1f}% of total work hours) "
                    f"before ad-hoc work even begins."
                ),
                recommendation="Move bi-weekly candidates from weekly cadence and add quarterly expiry dates to all recurring invites.",
                penalty=pen,
                affected_count=len(series_summaries),
                examples=[f"{s.title} ({s.instances}x, {s.total_hours_window:.1f}h)" for s in series_summaries[:4]],
            )
        )

    # TP006: Double-Bookings / Overlapping Conflicts
    if conflict_pairs:
        sev = "high" if len(conflict_pairs) >= 3 else "medium"
        pen = min(28.0, 10.0 + 4.0 * len(conflict_pairs))
        hygiene_pen += pen
        findings.append(
            Finding(
                rule_id="TP006",
                pillar="hygiene",
                severity=sev,
                title="Double-Booked Schedule Conflicts",
                detail=f"Detected {len(conflict_pairs)} overlapping meeting conflict pair(s) with competing OPAQUE attendance.",
                recommendation="Decline or reschedule lower-priority conflicting invites so calendar free/busy reflects actual availability.",
                penalty=pen,
                affected_count=len(conflict_pairs),
                examples=[
                    f"{a.start.strftime('%Y-%m-%d %H:%M')} '{a.summary}' overlaps '{b.summary}'"
                    for a, b in conflict_pairs[:5]
                ],
            )
        )

    # TP007: Zombie Recurring Series
    zombies = [s for s in series_summaries if s.is_zombie]
    if zombies:
        sev = "high" if len(zombies) >= 2 else "medium"
        pen = min(24.0, 10.0 + 6.0 * len(zombies))
        hygiene_pen += pen
        findings.append(
            Finding(
                rule_id="TP007",
                pillar="hygiene",
                severity=sev,
                title="Zombie Recurring Series Detected",
                detail=(
                    f"{len(zombies)} recurring series with 4+ attendees exhibit high decline/non-response rates "
                    f"or persistently blank agendas."
                ),
                recommendation="Cancel zombie series or restart with explicit goals, owner, and reduced attendee roster.",
                penalty=pen,
                affected_count=len(zombies),
                examples=[
                    f"{z.title} ({z.avg_attendees:.0f} ppl, {z.declined_rate_pct + z.unanswered_rate_pct:.0f}% non-accepted, ~{cfg.currency} {z.annualized_cost:,.0f}/yr)"
                    for z in zombies[:5]
                ],
            )
        )

    # TP008: Mega-Meetings (8+ attendees)
    mega_meetings = [m for m in timed_meetings if _participant_count(m) >= 8]
    if mega_meetings:
        sev = "high" if any(_participant_count(m) >= 12 for m in mega_meetings) else "medium"
        pen = 16.0 if sev == "high" else 9.0
        hygiene_pen += pen
        findings.append(
            Finding(
                rule_id="TP008",
                pillar="hygiene",
                severity=sev,
                title="Over-Invited Mega-Meetings",
                detail=(
                    f"{len(mega_meetings)} meeting occurrence(s) involve 8+ participants, driving high person-hour burn."
                ),
                recommendation="Split decision-makers (<= 6) from optional observers who can read recorded summaries asynchronously.",
                penalty=pen,
                affected_count=len(mega_meetings),
                examples=[f"{m.start.strftime('%Y-%m-%d')} {m.summary} ({_participant_count(m)} participants)" for m in mega_meetings[:5]],
            )
        )

    # TP009: Agenda-Less Group Meetings (>= 3 participants, < 25 meaningful chars)
    no_agenda = [m for m in timed_meetings if _participant_count(m) >= 3 and m.meaningful_agenda_chars < 25]
    if no_agenda:
        ratio = len(no_agenda) / max(1, sum(1 for m in timed_meetings if _participant_count(m) >= 3))
        sev = "medium" if ratio >= 0.4 else "low"
        pen = 14.0 if sev == "medium" else 7.0
        hygiene_pen += pen
        findings.append(
            Finding(
                rule_id="TP009",
                pillar="hygiene",
                severity=sev,
                title="Agenda-Less Group Meetings",
                detail=(
                    f"{len(no_agenda)} group meeting(s) (3+ participants) have empty or boilerplate-only descriptions."
                ),
                recommendation="Require a 3-bullet agenda and expected decision in DESCRIPTION at least 12 hours before start.",
                penalty=pen,
                affected_count=len(no_agenda),
                examples=[f"{m.start.strftime('%Y-%m-%d %H:%M')} {m.summary}" for m in no_agenda[:5]],
            )
        )

    # TP010: Ghost / Unanswered or Tentative Invites
    ghosts = [m for m in timed_meetings if m.self_partstat in ("NEEDS-ACTION", "TENTATIVE") or m.status == "TENTATIVE"]
    if ghosts:
        sev = "medium" if len(ghosts) >= 4 else "low"
        pen = 10.0 if sev == "medium" else 5.0
        hygiene_pen += pen
        findings.append(
            Finding(
                rule_id="TP010",
                pillar="hygiene",
                severity=sev,
                title="Unanswered or Tentative Calendar Invites",
                detail=f"{len(ghosts)} active event(s) remain TENTATIVE or NEEDS-ACTION, creating scheduling ambiguity.",
                recommendation="Triage pending RSVPs daily: accept deliberately or decline with an async note.",
                penalty=pen,
                affected_count=len(ghosts),
                examples=[f"{m.start.strftime('%Y-%m-%d %H:%M')} {m.summary} ({m.self_partstat})" for m in ghosts[:5]],
            )
        )

    # TP011: Impossible Physical Location Teleport
    if teleport_examples:
        pen = 12.0
        hygiene_pen += pen
        findings.append(
            Finding(
                rule_id="TP011",
                pillar="hygiene",
                severity="medium",
                title="Impossible Physical Transit Between Venues",
                detail=f"{len(teleport_examples)} back-to-back pair(s) require moving between distinct physical venues in <= 15 minutes.",
                recommendation="Insert explicit travel buffers or switch one of the adjacent meetings to remote attendance.",
                penalty=pen,
                affected_count=len(teleport_examples),
                examples=teleport_examples[:5],
            )
        )

    # TP012: Back-to-Back Marathon Chains
    if total_marathon_chains > 0:
        sev = "high" if total_marathon_chains >= 3 else "medium"
        pen = min(28.0, 12.0 + 6.0 * total_marathon_chains)
        boundary_pen += pen
        findings.append(
            Finding(
                rule_id="TP012",
                pillar="boundary",
                severity=sev,
                title="Back-to-Back Meeting Marathon Chains",
                detail=(
                    f"Detected {total_marathon_chains} marathon chain(s) of 3+ consecutive meetings totaling >= 120m "
                    f"with <= 5m gaps."
                ),
                recommendation="Enable speedy meetings (25m/50m defaults) and use `timeprism reclaim` to attach post-marathon recovery buffers.",
                penalty=pen,
                affected_count=total_marathon_chains,
                examples=marathon_examples[:5],
            )
        )

    # TP013: After-Hours / Early-Morning Intrusion
    if after_hours_hours >= 1.0:
        sev = "high" if after_hours_hours >= 3.0 else "medium"
        pen = 22.0 if sev == "high" else 12.0
        boundary_pen += pen
        findings.append(
            Finding(
                rule_id="TP013",
                pillar="boundary",
                severity=sev,
                title="After-Hours & Early-Morning Schedule Intrusion",
                detail=(
                    f"{after_hours_hours:.1f}h of meetings spill outside configured working hours "
                    f"({cfg.work_start}--{cfg.work_end} {resolved_tz_name})."
                ),
                recommendation="Set explicit Working Hours blocks and use `timeprism find-slots` for cross-timezone fairness.",
                penalty=pen,
                affected_count=len(after_hours_examples),
                examples=after_hours_examples[:5],
            )
        )

    # TP014: Weekend Work Encroachment
    if weekend_hours > 0.0:
        sev = "high" if weekend_hours >= 2.0 else "medium"
        pen = 20.0 if sev == "high" else 11.0
        boundary_pen += pen
        findings.append(
            Finding(
                rule_id="TP014",
                pillar="boundary",
                severity=sev,
                title="Weekend Work Encroachment",
                detail=f"{weekend_hours:.1f}h of scheduled meetings occur on non-workdays.",
                recommendation="Protect weekend rest days and move non-urgent syncs back into core weekday hours.",
                penalty=pen,
                affected_count=len(weekend_examples),
                examples=weekend_examples[:5],
            )
        )

    # TP015: Chronic Lunch-Hour Erasure
    lunch_threshold = max(2, int(round(weeks_spanned * 1.5)))
    if lunch_blocked_days >= lunch_threshold:
        sev = "high" if lunch_blocked_days >= max(3, int(round(weeks_spanned * 2.5))) else "medium"
        pen = 18.0 if sev == "high" else 10.0
        boundary_pen += pen
        findings.append(
            Finding(
                rule_id="TP015",
                pillar="boundary",
                severity=sev,
                title="Chronic Lunch-Hour Erasure",
                detail=(
                    f"{lunch_blocked_days} of {workdays_count} workdays leave less than 30 continuous minutes open "
                    f"during {cfg.lunch_start}--{cfg.lunch_end}."
                ),
                recommendation="Import the Lunch Shield holds generated by `timeprism reclaim` to protect midday recovery.",
                penalty=pen,
                affected_count=lunch_blocked_days,
                examples=[f"{d.date} ({d.weekday}) lunch blocked" for d in workday_list if d.lunch_blocked][:5],
            )
        )

    # TP016: Sensitive Passcodes / Join Tokens / Emails Embedded in Calendar
    sensitive_events = [o for o in occurrences if o.has_sensitive_data or o.attendee_count > 0]
    sensitive_secret_events = [o for o in occurrences if o.has_sensitive_data]
    if sensitive_secret_events:
        pen = 12.0 if len(sensitive_secret_events) >= 3 else 6.0
        boundary_pen += pen
        findings.append(
            Finding(
                rule_id="TP016",
                pillar="boundary",
                severity="medium" if len(sensitive_secret_events) >= 3 else "low",
                title="Meeting Passcodes, Join Links & PII Present in Export",
                detail=(
                    f"{len(sensitive_secret_events)} event(s) embed conference join URLs, passcodes, PINs, or dial-in data "
                    f"(plus {len(sensitive_events)} total events with attendee metadata)."
                ),
                recommendation="Run `timeprism sanitize` before sharing `.ics` exports externally or attaching them to tickets.",
                penalty=pen,
                affected_count=len(sensitive_secret_events),
                examples=[f"{o.start.strftime('%Y-%m-%d')} {o.summary}" for o in sensitive_secret_events[:5]],
            )
        )

    findings.sort(key=lambda f: ({"high": 0, "medium": 1, "low": 2}.get(f.severity, 3), -f.penalty, f.rule_id))

    focus_score = max(0.0, round(100.0 - focus_pen, 1))
    hygiene_score = max(0.0, round(100.0 - hygiene_pen, 1))
    boundary_score = max(0.0, round(100.0 - boundary_pen, 1))
    composite_score = round(0.45 * focus_score + 0.30 * hygiene_score + 0.25 * boundary_score, 1)

    if composite_score >= 80.0:
        verdict, grade = "PASS", "HEALTHY"
    elif composite_score >= 60.0:
        verdict, grade = "WARN", "STRAINED"
    else:
        verdict, grade = "FAIL", "FRAGMENTED"

    summary = AuditSummary(
        source_files=[c.source_name for c in calendars],
        timezone_name=resolved_tz_name,
        window_start=win_start.isoformat(),
        window_end=win_end.isoformat(),
        total_days=total_days,
        workdays_count=workdays_count,
        weeks_spanned=round(weeks_spanned, 2),
        total_events=len(occurrences),
        timed_meetings=len(timed_meetings),
        recurring_meetings=sum(1 for m in timed_meetings if m.is_recurring),
        focus_holds=len(focus_holds),
        all_day_events=len(all_day_events),
        cancelled_ignored=cancelled_count,
        work_capacity_hours=round(work_capacity_hours, 2),
        meeting_hours=round(meeting_hours, 2),
        in_work_meeting_hours=round(in_work_meeting_hours, 2),
        meeting_load_pct=round(meeting_load_pct, 1),
        deep_work_hours=round(deep_work_hours, 2),
        deep_work_pct=round(deep_work_pct, 1),
        dead_gap_hours=round(dead_gap_hours, 2),
        switch_tax_hours=round(switch_tax_hours, 2),
        switch_tax_pct=round(switch_tax_pct, 1),
        after_hours_hours=round(after_hours_hours, 2),
        weekend_hours=round(weekend_hours, 2),
        conflict_pairs=len(conflict_pairs),
        marathon_chains=total_marathon_chains,
        lunch_blocked_days=lunch_blocked_days,
        deep_blocks_per_week=round(deep_blocks_per_week, 2),
        fragmentation_index=fragmentation_index,
        annualized_meeting_hours=round(annualized_meeting_hours, 1),
        annualized_meeting_cost=round(annualized_meeting_cost, 2),
        currency=cfg.currency,
        hourly_rate=cfg.hourly_rate,
        focus_score=focus_score,
        hygiene_score=hygiene_score,
        boundary_score=boundary_score,
        composite_score=composite_score,
        verdict=verdict,
        grade=grade,
    )

    wd_meeting_dict = {WEEKDAY_NAMES[i]: round(weekday_meeting_min[i] / 60.0, 2) for i in range(7)}
    wd_deep_dict = {WEEKDAY_NAMES[i]: round(weekday_deep_min[i] / 60.0, 2) for i in range(7)}

    return AuditReport(
        summary=summary,
        config=cfg,
        findings=findings,
        days=days_breakdown,
        series=series_summaries,
        occurrences=occurrences,
        heatmap=heatmap_pct,
        weekday_meeting_hours=wd_meeting_dict,
        weekday_deep_hours=wd_deep_dict,
        parse_warnings=parse_warnings,
        tzinfo_obj=target_tz,
    )
