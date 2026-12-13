"""Focus-Shield optimizer: synthesizes importable RFC 5545 deep-work, lunch, and recovery holds."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
import hashlib

from .analyzer import _merge_intervals, parse_hhmm
from .ics_parser import build_ics_document, resolve_timezone
from .models import AuditReport, ShieldBlock, ShieldPlan


def _ceil_15(minute: int) -> int:
    rem = minute % 15
    return minute if rem == 0 else minute + (15 - rem)


def _floor_15(minute: int) -> int:
    return minute - (minute % 15)


def _overlaps_any(start_m: int, end_m: int, taken: list[tuple[int, int]]) -> bool:
    return any(min(end_m, te) > max(start_m, ts) for ts, te in taken)


def _uid_for_block(kind: str, dt: datetime, end_dt: datetime) -> str:
    raw = f"{kind}:{dt.isoformat()}:{end_dt.isoformat()}"
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return f"timeprism-{kind.lower()}-{h}@timeprism.local"


def build_focus_shield_plan(
    report: AuditReport,
    *,
    target_deep_hours_per_day: float = 3.0,
    prefer: str = "morning",
    include_lunch: bool = True,
    include_buffers: bool = True,
) -> ShieldPlan:
    """Compute non-overlapping Focus-Shield blocks across all workdays in the audited window."""
    if prefer not in ("morning", "afternoon", "balanced"):
        raise ValueError("prefer must be one of: morning, afternoon, balanced")
    if target_deep_hours_per_day <= 0:
        raise ValueError("target_deep_hours_per_day must be greater than 0.")

    cfg = report.config
    tz = report.tzinfo_obj if report.tzinfo_obj is not None else resolve_timezone(cfg.timezone_name)[0]
    lunch_st = parse_hhmm(cfg.lunch_start)
    lunch_en = parse_hhmm(cfg.lunch_end)
    target_deep_min = max(cfg.deep_block_min, int(round(target_deep_hours_per_day * 60)))

    # Collect all-day OPAQUE OOO/vacation dates and existing solo focus/personal holds so shields never overlap them
    all_day_opaque_dates: set[date] = set()
    existing_holds_by_date: dict[date, list[tuple[int, int]]] = defaultdict(list)

    for occ in report.occurrences:
        if occ.self_partstat == "DECLINED" or occ.transp == "TRANSPARENT":
            continue
        occ_st = occ.start.astimezone(tz)
        occ_en = occ.end.astimezone(tz)
        if occ.all_day:
            cur_d = occ_st.date()
            end_d = (occ_en - timedelta(seconds=1)).date()
            while cur_d <= end_d:
                all_day_opaque_dates.add(cur_d)
                cur_d += timedelta(days=1)
        elif occ.is_focus_hold:
            cur_d = occ_st.date()
            end_d = (occ_en - timedelta(seconds=1)).date()
            while cur_d <= end_d:
                d_mid = datetime.combine(cur_d, time(0, 0), tzinfo=tz)
                d_end = d_mid + timedelta(days=1)
                s_dt = max(occ_st, d_mid)
                e_dt = min(occ_en, d_end)
                sm = int((s_dt - d_mid).total_seconds() // 60)
                em = int((e_dt - d_mid).total_seconds() // 60)
                if em > sm:
                    existing_holds_by_date[cur_d].append((sm, em))
                cur_d += timedelta(days=1)

    blocks: list[ShieldBlock] = []
    deep_count = 0
    lunch_count = 0
    buf_count = 0
    deep_min_total = 0
    lunch_min_total = 0
    buf_min_total = 0

    for day in report.days:
        if not day.is_workday:
            continue

        d = date.fromisoformat(day.date)
        if d in all_day_opaque_dates:
            continue

        day_midnight = datetime.combine(d, time(0, 0), tzinfo=tz)

        # Busy meeting intervals inside workday
        meeting_spans: list[tuple[int, int]] = []
        for seg in day.segments:
            if seg.kind in ("MEETING", "CONFLICT"):
                meeting_spans.append((seg.start_min, seg.end_min))

        # Clip existing holds to workday so new shields never double-book user's existing holds or breaks
        existing_holds = _merge_intervals(
            [
                (max(day.work_start_min, hs), min(day.work_end_min, he))
                for hs, he in existing_holds_by_date.get(d, [])
                if min(day.work_end_min, he) > max(day.work_start_min, hs)
            ]
        )

        taken: list[tuple[int, int]] = list(meeting_spans) + list(existing_holds)

        # Check if lunch window already has a dedicated break/hold (>= 30m)
        existing_lunch_hold_min = sum(
            max(0, min(he, lunch_en) - max(hs, lunch_st)) for hs, he in existing_holds
        )

        # 1. Protected Lunch Shield (45m inside lunch window if salvageable and not already held)
        if include_lunch and not day.lunch_blocked and existing_lunch_hold_min < 30:
            # Find open windows inside [lunch_st, lunch_en] avoiding both meetings and existing holds
            lunch_candidates: list[tuple[int, int]] = []
            cur = lunch_st
            for ms, me in _merge_intervals(taken):
                if me <= lunch_st or ms >= lunch_en:
                    continue
                if ms > cur:
                    lunch_candidates.append((cur, min(ms, lunch_en)))
                cur = max(cur, min(me, lunch_en))
            if cur < lunch_en:
                lunch_candidates.append((cur, lunch_en))

            for cs, ce in lunch_candidates:
                s_al = _ceil_15(cs)
                e_al = _floor_15(ce)
                if e_al - s_al >= 45:
                    ls = s_al
                    le = ls + 45
                    if not _overlaps_any(ls, le, taken):
                        st_dt = day_midnight + timedelta(minutes=ls)
                        en_dt = day_midnight + timedelta(minutes=le)
                        blocks.append(
                            ShieldBlock(
                                uid=_uid_for_block("LUNCH_SHIELD", st_dt, en_dt),
                                kind="LUNCH_SHIELD",
                                summary="Lunch Shield -- Protected Break",
                                description="Generated by TimePrism Focus Shield to preserve midday cognitive recovery.",
                                start=st_dt,
                                end=en_dt,
                                duration_min=45,
                            )
                        )
                        taken.append((ls, le))
                        lunch_count += 1
                        lunch_min_total += 45
                        break

        # Credit existing deep-work holds (>= deep_block_min outside lunch) toward the daily target
        existing_deep_credit = 0
        for hs, he in existing_holds:
            if (he - hs) >= cfg.deep_block_min:
                existing_deep_credit += he - hs

        # 2. Protected Deep-Work Blocks from surviving DEEP_WORK segments
        deep_candidates: list[tuple[int, int]] = []
        for seg in day.segments:
            if seg.kind != "DEEP_WORK":
                continue
            # Split around any placed lunch shield or existing holds so deep work never overlaps them
            sub_spans = [(seg.start_min, seg.end_min)]
            for ts, te in _merge_intervals(taken):
                next_spans: list[tuple[int, int]] = []
                for ss, se in sub_spans:
                    if te <= ss or ts >= se:
                        next_spans.append((ss, se))
                    else:
                        if ts > ss:
                            next_spans.append((ss, ts))
                        if te < se:
                            next_spans.append((te, se))
                sub_spans = next_spans
            for ss, se in sub_spans:
                s_al = _ceil_15(ss)
                e_al = _floor_15(se)
                if e_al - s_al >= cfg.deep_block_min:
                    deep_candidates.append((s_al, e_al))

        if prefer == "morning":
            deep_candidates.sort(key=lambda sp: sp[0])
        elif prefer == "afternoon":
            deep_candidates.sort(key=lambda sp: -sp[0])
        else:
            # balanced: prioritize longest stretches first
            deep_candidates.sort(key=lambda sp: -(sp[1] - sp[0]))

        day_deep_added = existing_deep_credit
        for cs, ce in deep_candidates:
            if day_deep_added >= target_deep_min:
                break
            remaining_need = target_deep_min - day_deep_added
            avail = ce - cs
            if avail < cfg.deep_block_min:
                continue
            # Cap single hold at 180m for realistic sustainability
            dur = min(avail, 180, max(cfg.deep_block_min, remaining_need))
            dur = _floor_15(dur)
            if dur < cfg.deep_block_min:
                continue
            bs = cs if prefer != "afternoon" else (ce - dur)
            be = bs + dur
            if _overlaps_any(bs, be, taken):
                continue
            st_dt = day_midnight + timedelta(minutes=bs)
            en_dt = day_midnight + timedelta(minutes=be)
            blocks.append(
                ShieldBlock(
                    uid=_uid_for_block("DEEP_WORK", st_dt, en_dt),
                    kind="DEEP_WORK",
                    summary=f"Deep Work Shield ({dur}m)",
                    description=(
                        "Generated by TimePrism Focus Shield to defend uninterrupted Maker execution. "
                        "Decline non-urgent invites overlapping this hold."
                    ),
                    start=st_dt,
                    end=en_dt,
                    duration_min=dur,
                )
            )
            taken.append((bs, be))
            deep_count += 1
            day_deep_added += dur
            deep_min_total += dur

        # 3. Post-Marathon / Dense-Cluster Recovery Buffers (15m right after >= 90m meeting block)
        if include_buffers:
            for ms, me in sorted(meeting_spans):
                if (me - ms) < 90:
                    continue
                bs = me
                be = min(day.work_end_min, me + 15)
                if be - bs == 15 and not _overlaps_any(bs, be, taken):
                    st_dt = day_midnight + timedelta(minutes=bs)
                    en_dt = day_midnight + timedelta(minutes=be)
                    blocks.append(
                        ShieldBlock(
                            uid=_uid_for_block("RECOVERY_BUFFER", st_dt, en_dt),
                            kind="RECOVERY_BUFFER",
                            summary="Recovery Buffer -- Context Reset",
                            description=(
                                "Generated by TimePrism Focus Shield for post-meeting notes, hydration, "
                                "and cognitive reset after an extended meeting block."
                            ),
                            start=st_dt,
                            end=en_dt,
                            duration_min=15,
                        )
                    )
                    taken.append((bs, be))
                    buf_count += 1
                    buf_min_total += 15

    blocks.sort(key=lambda b: (b.start, b.end, b.kind))

    protected_deep_h = deep_min_total / 60.0
    protected_lunch_h = lunch_min_total / 60.0
    protected_buf_h = buf_min_total / 60.0

    # Conservative projected score improvement from defending existing deep work + lunch + buffers
    score_lift = min(
        22.0,
        (4.0 if lunch_count > 0 else 0.0)
        + (4.0 if buf_count > 0 else 0.0)
        + min(14.0, deep_count * 1.5),
    )
    projected_score = min(100.0, round(report.summary.composite_score + score_lift, 1))

    return ShieldPlan(
        source_files=list(report.summary.source_files),
        timezone_name=cfg.timezone_name,
        window_start=report.summary.window_start,
        window_end=report.summary.window_end,
        preference=prefer,
        target_deep_hours_per_day=target_deep_hours_per_day,
        blocks=blocks,
        deep_work_blocks_added=deep_count,
        lunch_shields_added=lunch_count,
        recovery_buffers_added=buf_count,
        protected_deep_hours=protected_deep_h,
        protected_lunch_hours=protected_lunch_h,
        protected_buffer_hours=protected_buf_h,
        baseline_deep_hours=report.summary.deep_work_hours,
        projected_deep_hours=round(max(report.summary.deep_work_hours, protected_deep_h), 2),
        baseline_score=report.summary.composite_score,
        projected_score=projected_score,
    )


def serialize_shield_ics(plan: ShieldPlan) -> str:
    """Render a ShieldPlan into an RFC 5545 .ics calendar ready for Google/Outlook/Apple import."""
    events = []
    for b in plan.blocks:
        events.append(
            {
                "uid": b.uid,
                "start": b.start,
                "end": b.end,
                "summary": b.summary,
                "description": b.description,
                "status": "CONFIRMED",
                "transp": "OPAQUE",
                "busy_status": "BUSY",
                "categories": ["TimePrism", "Focus-Shield", b.kind],
            }
        )
    return build_ics_document(
        events,
        cal_name="TimePrism Focus Shield",
        tz_name=plan.timezone_name,
    )
