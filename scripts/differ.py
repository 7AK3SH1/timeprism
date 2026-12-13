"""Period-over-period calendar differ and multi-calendar non-fragmenting slot finder."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from .analyzer import WEEKDAY_NAMES, _is_focus_hold, _merge_intervals, parse_hhmm
from .ics_parser import (
    ParsedCalendar,
    expand_calendars,
    infer_analysis_window,
    resolve_timezone,
)
from .models import AuditReport, DiffReport, SeriesDelta, SlotRecommendation


def diff_reports(
    before: AuditReport,
    after: AuditReport,
    *,
    before_label: str = "Baseline",
    after_label: str = "Candidate",
    max_meeting_load_delta_pct: float = 5.0,
    min_score_delta: float = -8.0,
    max_deep_loss_hours_week: float = 2.0,
) -> DiffReport:
    """Compare two audited calendar periods on normalized weekly economics and focus metrics."""
    b = before.summary
    a = after.summary

    b_weeks = max(1.0 / 7.0, b.weeks_spanned)
    a_weeks = max(1.0 / 7.0, a.weeks_spanned)

    score_delta = round(a.composite_score - b.composite_score, 1)
    meeting_load_delta_pct = round(a.meeting_load_pct - b.meeting_load_pct, 1)

    b_deep_wk = b.deep_work_hours / b_weeks
    a_deep_wk = a.deep_work_hours / a_weeks
    deep_delta_wk = round(a_deep_wk - b_deep_wk, 2)

    b_tax_wk = b.switch_tax_hours / b_weeks
    a_tax_wk = a.switch_tax_hours / a_weeks
    tax_delta_wk = round(a_tax_wk - b_tax_wk, 2)

    b_ah_wk = (b.after_hours_hours + b.weekend_hours) / b_weeks
    a_ah_wk = (a.after_hours_hours + a.weekend_hours) / a_weeks
    ah_delta_wk = round(a_ah_wk - b_ah_wk, 2)

    annual_cost_delta = round(a.annualized_meeting_cost - b.annualized_meeting_cost, 2)

    weekday_deltas: dict[str, float] = {}
    for wd in WEEKDAY_NAMES:
        bw = before.weekday_meeting_hours.get(wd, 0.0) / b_weeks
        aw = after.weekday_meeting_hours.get(wd, 0.0) / a_weeks
        weekday_deltas[wd] = round(aw - bw, 2)

    # Compare recurring series by normalized title (aggregating distinct UIDs sharing a title)
    b_series: dict[str, tuple[str, float, float]] = {}
    for s in before.series:
        k = s.title.strip().lower()
        prev = b_series.get(k)
        if prev is None:
            b_series[k] = (s.title, s.total_hours_window, s.annualized_cost)
        else:
            b_series[k] = (prev[0], prev[1] + s.total_hours_window, prev[2] + s.annualized_cost)

    a_series: dict[str, tuple[str, float, float]] = {}
    for s in after.series:
        k = s.title.strip().lower()
        prev = a_series.get(k)
        if prev is None:
            a_series[k] = (s.title, s.total_hours_window, s.annualized_cost)
        else:
            a_series[k] = (prev[0], prev[1] + s.total_hours_window, prev[2] + s.annualized_cost)

    all_keys = sorted(set(b_series.keys()) | set(a_series.keys()))

    series_deltas: list[SeriesDelta] = []
    for k in all_keys:
        bs = b_series.get(k)
        as_ = a_series.get(k)
        title = as_[0] if as_ else bs[0]  # type: ignore[index]
        bh = (bs[1] / b_weeks) if bs else 0.0
        ah = (as_[1] / a_weeks) if as_ else 0.0
        bc = bs[2] if bs else 0.0
        ac = as_[2] if as_ else 0.0
        dh = round(ah - bh, 2)
        dc = round(ac - bc, 2)

        if bs is None and as_ is not None:
            status = "NEW"
        elif bs is not None and as_ is None:
            status = "REMOVED"
        elif dh > 0.15:
            status = "EXPANDED"
        elif dh < -0.15:
            status = "REDUCED"
        else:
            status = "UNCHANGED"

        series_deltas.append(
            SeriesDelta(
                title=title,
                status=status,
                before_hours_week=round(bh, 2),
                after_hours_week=round(ah, 2),
                delta_hours_week=dh,
                before_annual_cost=round(bc, 2),
                after_annual_cost=round(ac, 2),
                delta_annual_cost=dc,
            )
        )

    series_deltas.sort(key=lambda s: (-abs(s.delta_annual_cost), -abs(s.delta_hours_week), s.title))

    regressions: list[str] = []
    improvements: list[str] = []

    if score_delta < min_score_delta:
        regressions.append(f"Composite Focus Score dropped by {score_delta:+.1f} pts ({b.composite_score} -> {a.composite_score}).")
    elif score_delta >= 4.0:
        improvements.append(f"Composite Focus Score improved by {score_delta:+.1f} pts ({b.composite_score} -> {a.composite_score}).")

    if meeting_load_delta_pct > max_meeting_load_delta_pct:
        regressions.append(f"Meeting load increased by {meeting_load_delta_pct:+.1f}% ({b.meeting_load_pct}% -> {a.meeting_load_pct}%).")
    elif meeting_load_delta_pct <= -4.0:
        improvements.append(f"Meeting load dropped by {meeting_load_delta_pct:+.1f}% ({b.meeting_load_pct}% -> {a.meeting_load_pct}%).")

    if deep_delta_wk < -max_deep_loss_hours_week:
        regressions.append(f"Deep-work capacity fell by {deep_delta_wk:+.2f}h/week.")
    elif deep_delta_wk >= 1.5:
        improvements.append(f"Deep-work capacity expanded by {deep_delta_wk:+.2f}h/week.")

    if ah_delta_wk >= 1.0:
        regressions.append(f"After-hours & weekend intrusion grew by {ah_delta_wk:+.2f}h/week.")
    elif ah_delta_wk <= -1.0:
        improvements.append(f"After-hours & weekend intrusion declined by {ah_delta_wk:+.2f}h/week.")

    if a.conflict_pairs > b.conflict_pairs + 1:
        regressions.append(f"Double-booked conflicts increased ({b.conflict_pairs} -> {a.conflict_pairs}).")
    elif a.conflict_pairs < b.conflict_pairs:
        improvements.append(f"Double-booked conflicts reduced ({b.conflict_pairs} -> {a.conflict_pairs}).")

    if a.marathon_chains > b.marathon_chains:
        regressions.append(f"Back-to-back marathon chains increased ({b.marathon_chains} -> {a.marathon_chains}).")
    elif a.marathon_chains < b.marathon_chains:
        improvements.append(f"Back-to-back marathon chains decreased ({b.marathon_chains} -> {a.marathon_chains}).")

    if regressions:
        verdict = "FAIL"
    elif score_delta < 0 or meeting_load_delta_pct > 2.0:
        verdict = "WARN"
    else:
        verdict = "PASS"

    return DiffReport(
        before_label=before_label,
        after_label=after_label,
        before_summary=b,
        after_summary=a,
        score_delta=score_delta,
        meeting_load_delta_pct=meeting_load_delta_pct,
        deep_work_delta_hours_week=deep_delta_wk,
        switch_tax_delta_hours_week=tax_delta_wk,
        after_hours_delta_week=ah_delta_wk,
        annual_cost_delta=annual_cost_delta,
        weekday_meeting_deltas=weekday_deltas,
        series_deltas=series_deltas,
        regressions=regressions,
        improvements=improvements,
        verdict=verdict,
    )


def find_non_fragmenting_slots(
    calendars: list[ParsedCalendar],
    *,
    participant_tzs: list[str] | None = None,
    duration_min: int = 45,
    from_date: date | None = None,
    to_date: date | None = None,
    work_start: str = "08:30",
    work_end: str = "18:30",
    top_k: int = 8,
    allow_focus_holds: bool = False,
) -> list[SlotRecommendation]:
    """Find conflict-free cross-timezone slots that minimize Maker-Schedule fragmentation."""
    if not calendars:
        raise ValueError("Provide at least one calendar to search for open slots.")
    if duration_min < 15 or duration_min > 480:
        raise ValueError("duration_min must be between 15 and 480 minutes.")
    if top_k < 1:
        raise ValueError("top_k must be at least 1.")

    ws_min = parse_hhmm(work_start)
    we_min = parse_hhmm(work_end)
    if we_min <= ws_min:
        raise ValueError("work_end must be later than work_start.")

    name_counts: dict[str, int] = {}
    for cal in calendars:
        name_counts[cal.source_name] = name_counts.get(cal.source_name, 0) + 1
    name_seen: dict[str, int] = {}

    tz_list: list[tuple[str, object, str]] = []
    for idx, cal in enumerate(calendars):
        raw_tz = (
            participant_tzs[idx]
            if participant_tzs and idx < len(participant_tzs) and participant_tzs[idx]
            else cal.default_tz_name or "UTC"
        )
        tz_obj, resolved_name = resolve_timezone(raw_tz, cal.vtimezone_offsets)
        if name_counts[cal.source_name] > 1:
            n_idx = name_seen.get(cal.source_name, 0) + 1
            name_seen[cal.source_name] = n_idx
            display_name = f"{cal.source_name} #{n_idx}"
        else:
            display_name = cal.source_name
        tz_list.append((display_name, tz_obj, resolved_name))

    primary_tz = tz_list[0][1]
    win_start, win_end = infer_analysis_window(calendars, primary_tz, from_date=from_date, to_date=to_date)  # type: ignore[arg-type]

    # Expand each calendar into UTC epoch-minute busy intervals (honoring OPAQUE all-day OOO events)
    busy_by_cal: list[list[tuple[int, int]]] = []
    base_utc = datetime.combine(win_start, time(0, 0), tzinfo=timezone.utc) - timedelta(days=1)

    for idx, cal in enumerate(calendars):
        p_tz = tz_list[idx][1]
        occs, _, _ = expand_calendars([cal], p_tz, win_start - timedelta(days=1), win_end + timedelta(days=1))  # type: ignore[arg-type]
        spans: list[tuple[int, int]] = []
        for o in occs:
            if o.transp == "TRANSPARENT" or o.self_partstat == "DECLINED":
                continue
            if o.all_day:
                # All-day OPAQUE event (e.g., Vacation / Out of Office) blocks participant's full local day
                st_m = int((o.start.astimezone(timezone.utc) - base_utc).total_seconds() // 60)
                en_m = int((o.end.astimezone(timezone.utc) - base_utc).total_seconds() // 60)
                if en_m > st_m:
                    spans.append((st_m, en_m))
                continue
            if allow_focus_holds and _is_focus_hold(o):
                continue
            st_m = int((o.start.astimezone(timezone.utc) - base_utc).total_seconds() // 60)
            en_m = int((o.end.astimezone(timezone.utc) - base_utc).total_seconds() // 60)
            if en_m > st_m:
                spans.append((st_m, en_m))
        busy_by_cal.append(_merge_intervals(spans))

    ideal_st = max(ws_min, 9 * 60)
    ideal_en = min(we_min, 17 * 60 + 30)

    # Scan candidate 15-minute slots across [win_start, win_end] in UTC
    scan_start_utc = datetime.combine(win_start, time(0, 0), tzinfo=timezone.utc)
    scan_end_utc = datetime.combine(win_end + timedelta(days=1), time(0, 0), tzinfo=timezone.utc)
    total_scan_min = int((scan_end_utc - scan_start_utc).total_seconds() // 60)

    candidates: list[SlotRecommendation] = []
    step = 15

    for offset_m in range(0, total_scan_min - duration_min + 1, step):
        cand_start_utc = scan_start_utc + timedelta(minutes=offset_m)
        cand_end_utc = cand_start_utc + timedelta(minutes=duration_min)
        st_rel = int((cand_start_utc - base_utc).total_seconds() // 60)
        en_rel = st_rel + duration_min

        # Check all participants: weekday, working hours, and zero conflicts
        feasible = True
        local_times: dict[str, str] = {}
        circadian_pen = 0.0
        frag_pen = 0.0
        adjacent_count = 0
        edge_anchor_count = 0

        for idx, (src_name, p_tz, p_tz_name) in enumerate(tz_list):
            loc_st = cand_start_utc.astimezone(p_tz)  # type: ignore[arg-type]
            loc_en = cand_end_utc.astimezone(p_tz)  # type: ignore[arg-type]
            if loc_st.weekday() >= 5 or loc_en.date() != loc_st.date():
                feasible = False
                break
            sm = loc_st.hour * 60 + loc_st.minute
            em = loc_en.hour * 60 + loc_en.minute
            if sm < ws_min or em > we_min:
                feasible = False
                break

            # Conflict check against this participant's busy intervals
            p_busy = busy_by_cal[idx]
            if any(min(en_rel, be) > max(st_rel, bs) for bs, be in p_busy):
                feasible = False
                break

            # Circadian fairness penalty
            if sm < ideal_st or em > ideal_en:
                circadian_pen += 12.0
            if min(em, 13 * 60) > max(sm, 12 * 60):
                circadian_pen += 10.0  # local lunch overlap

            # Fragmentation math: check surrounding gap in participant's day
            day_ws_rel = st_rel - (sm - ws_min)
            day_we_rel = st_rel + (we_min - sm)
            prev_end = day_ws_rel
            next_start = day_we_rel
            has_left_mtg = False
            has_right_mtg = False
            for bs, be in p_busy:
                if be <= st_rel and be > prev_end:
                    prev_end = be
                    has_left_mtg = True
                if bs >= en_rel and bs < next_start:
                    next_start = bs
                    has_right_mtg = True

            left_gap = st_rel - prev_end
            right_gap = next_start - en_rel
            near_left_mtg = has_left_mtg and left_gap <= 15
            near_right_mtg = has_right_mtg and right_gap <= 15
            near_work_edge = (not has_left_mtg and left_gap <= 15) or (not has_right_mtg and right_gap <= 15)

            if near_left_mtg or near_right_mtg:
                adjacent_count += 1
            elif near_work_edge:
                edge_anchor_count += 1
            else:
                # Penalize slicing the center of a big deep-work block into two awkward chunks
                if 15 < left_gap < 90:
                    frag_pen += 14.0
                if 15 < right_gap < 90:
                    frag_pen += 14.0
                if left_gap >= 90 and right_gap >= 90:
                    frag_pen += 8.0

            local_times[f"{src_name} ({p_tz_name})"] = f"{loc_st.strftime('%H:%M')}--{loc_en.strftime('%H:%M')}"

        if not feasible:
            continue

        avg_circ = circadian_pen / len(tz_list)
        avg_frag = frag_pen / len(tz_list)
        anchor_ratio = (adjacent_count + edge_anchor_count) / len(tz_list)
        adj_bonus = min(6.0, anchor_ratio * 6.0)
        raw_score = 100.0 - avg_circ - max(0.0, avg_frag - adj_bonus)
        score = max(0.0, min(100.0, round(raw_score, 1)))

        p0_st = cand_start_utc.astimezone(primary_tz)  # type: ignore[arg-type]
        p0_en = cand_end_utc.astimezone(primary_tz)  # type: ignore[arg-type]
        if adjacent_count == len(tz_list) and avg_circ == 0:
            reason = "Optimal: clusters cleanly beside existing meetings within core hours for all calendars."
        elif (adjacent_count + edge_anchor_count) == len(tz_list) and avg_circ == 0:
            reason = "Optimal: anchors cleanly at workday boundaries or existing meetings without splitting focus blocks."
        elif avg_frag <= 5.0 and avg_circ == 0:
            reason = "Strong Maker preservation: avoids splitting deep-work blocks and stays in core hours."
        elif avg_circ > 0:
            reason = "Conflict-free slot with mild timezone edge or midday overlap."
        else:
            reason = "Conflict-free open window; moderate impact on surrounding focus stretch."

        candidates.append(
            SlotRecommendation(
                start_iso=p0_st.isoformat(),
                end_iso=p0_en.isoformat(),
                date=p0_st.strftime("%Y-%m-%d"),
                weekday=p0_st.strftime("%a"),
                duration_min=duration_min,
                fairness_score=score,
                fragmentation_penalty=round(avg_frag, 1),
                adjacent_meetings=adjacent_count,
                participant_local_times=local_times,
                reason=reason,
            )
        )

    # Greedily select top_k non-overlapping slots ordered by fairness_score desc, then earliest start
    candidates.sort(key=lambda c: (-c.fairness_score, c.fragmentation_penalty, c.start_iso))
    selected: list[SlotRecommendation] = []
    chosen_spans: list[tuple[datetime, datetime]] = []

    for c in candidates:
        if len(selected) >= top_k:
            break
        st = datetime.fromisoformat(c.start_iso)
        en = datetime.fromisoformat(c.end_iso)
        if any(min(en, ce) > max(st, cs) for cs, ce in chosen_spans):
            continue
        selected.append(c)
        chosen_spans.append((st, en))

    return selected
