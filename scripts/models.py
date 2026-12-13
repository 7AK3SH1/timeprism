"""Typed data models for TimePrism calendar forensics and schedule optimization."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, tzinfo
from typing import Any


@dataclass(frozen=True)
class Attendee:
    email: str
    name: str = ""
    partstat: str = "NEEDS-ACTION"  # ACCEPTED, DECLINED, TENTATIVE, NEEDS-ACTION
    role: str = "REQ-PARTICIPANT"
    rsvp: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RawProperty:
    name: str
    params: dict[str, list[str]]
    value: str


@dataclass
class RawEvent:
    uid: str
    summary: str
    description: str
    location: str
    start: datetime
    end: datetime
    all_day: bool
    status: str  # CONFIRMED, TENTATIVE, CANCELLED
    transp: str  # OPAQUE, TRANSPARENT
    organizer_email: str
    organizer_name: str
    attendees: list[Attendee] = field(default_factory=list)
    rrule: str = ""
    rdates: list[datetime] = field(default_factory=list)
    exdates: list[datetime] = field(default_factory=list)
    recurrence_id: datetime | None = None
    calendar_source: str = ""
    categories: list[str] = field(default_factory=list)
    self_partstat: str = "ACCEPTED"


@dataclass
class EventOccurrence:
    occurrence_id: str
    uid: str
    summary: str
    description: str
    location: str
    start: datetime
    end: datetime
    duration_min: float
    all_day: bool
    status: str
    transp: str
    is_recurring: bool
    organizer_email: str
    organizer_name: str
    attendees: list[Attendee] = field(default_factory=list)
    calendar_source: str = ""
    categories: list[str] = field(default_factory=list)
    self_partstat: str = "ACCEPTED"
    is_meeting: bool = False
    is_focus_hold: bool = False
    is_after_hours: bool = False
    is_weekend: bool = False
    is_conflict: bool = False
    attendee_count: int = 0
    declined_count: int = 0
    unanswered_count: int = 0
    has_virtual_link: bool = False
    has_sensitive_data: bool = False
    meaningful_agenda_chars: int = 0
    estimated_cost: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "occurrence_id": self.occurrence_id,
            "uid": self.uid,
            "summary": self.summary,
            "location": self.location,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "weekday": self.start.strftime("%a"),
            "date": self.start.strftime("%Y-%m-%d"),
            "duration_min": round(self.duration_min, 1),
            "all_day": self.all_day,
            "status": self.status,
            "transp": self.transp,
            "is_recurring": self.is_recurring,
            "calendar_source": self.calendar_source,
            "self_partstat": self.self_partstat,
            "is_meeting": self.is_meeting,
            "is_focus_hold": self.is_focus_hold,
            "is_after_hours": self.is_after_hours,
            "is_weekend": self.is_weekend,
            "is_conflict": self.is_conflict,
            "attendee_count": self.attendee_count,
            "declined_count": self.declined_count,
            "unanswered_count": self.unanswered_count,
            "has_virtual_link": self.has_virtual_link,
            "has_sensitive_data": self.has_sensitive_data,
            "meaningful_agenda_chars": self.meaningful_agenda_chars,
            "estimated_cost": round(self.estimated_cost, 2),
        }


@dataclass
class DaySegment:
    kind: str  # MEETING, CONFLICT, SWITCH_TAX, DEAD_GAP, DEEP_WORK, FOCUS_HOLD, LUNCH_OPEN
    start_min: int  # minutes from midnight
    end_min: int
    label: str = ""

    @property
    def duration_min(self) -> int:
        return max(0, self.end_min - self.start_min)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "start_min": self.start_min,
            "end_min": self.end_min,
            "duration_min": self.duration_min,
            "label": self.label,
        }


@dataclass
class DayBreakdown:
    date: str
    weekday: str
    is_workday: bool
    work_start_min: int
    work_end_min: int
    meeting_min: float
    focus_hold_min: float
    deep_work_min: float
    dead_gap_min: float
    switch_tax_min: float
    conflict_min: float
    deep_blocks_count: int
    longest_deep_block_min: float
    marathon_chains: int
    lunch_blocked: bool
    after_hours_min: float
    segments: list[DaySegment] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "weekday": self.weekday,
            "is_workday": self.is_workday,
            "work_start_min": self.work_start_min,
            "work_end_min": self.work_end_min,
            "meeting_min": round(self.meeting_min, 1),
            "focus_hold_min": round(self.focus_hold_min, 1),
            "deep_work_min": round(self.deep_work_min, 1),
            "dead_gap_min": round(self.dead_gap_min, 1),
            "switch_tax_min": round(self.switch_tax_min, 1),
            "conflict_min": round(self.conflict_min, 1),
            "deep_blocks_count": self.deep_blocks_count,
            "longest_deep_block_min": round(self.longest_deep_block_min, 1),
            "marathon_chains": self.marathon_chains,
            "lunch_blocked": self.lunch_blocked,
            "after_hours_min": round(self.after_hours_min, 1),
            "segments": [s.to_dict() for s in self.segments],
        }


@dataclass
class SeriesSummary:
    uid: str
    title: str
    instances: int
    avg_duration_min: float
    total_hours_window: float
    annualized_hours: float
    avg_attendees: float
    declined_rate_pct: float
    unanswered_rate_pct: float
    has_agenda: bool
    annualized_cost: float
    is_zombie: bool
    calendar_source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "title": self.title,
            "instances": self.instances,
            "avg_duration_min": round(self.avg_duration_min, 1),
            "total_hours_window": round(self.total_hours_window, 2),
            "annualized_hours": round(self.annualized_hours, 1),
            "avg_attendees": round(self.avg_attendees, 1),
            "declined_rate_pct": round(self.declined_rate_pct, 1),
            "unanswered_rate_pct": round(self.unanswered_rate_pct, 1),
            "has_agenda": self.has_agenda,
            "annualized_cost": round(self.annualized_cost, 2),
            "is_zombie": self.is_zombie,
            "calendar_source": self.calendar_source,
        }


@dataclass
class Finding:
    rule_id: str
    pillar: str  # focus, hygiene, boundary
    severity: str  # high, medium, low
    title: str
    detail: str
    recommendation: str
    penalty: float
    affected_count: int = 1
    examples: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AuditConfig:
    timezone_name: str = "UTC"
    work_start: str = "09:00"
    work_end: str = "18:00"
    lunch_start: str = "12:00"
    lunch_end: str = "13:30"
    workdays: tuple[int, ...] = (0, 1, 2, 3, 4)  # Mon=0 .. Sun=6
    deep_block_min: int = 90
    dead_gap_max_min: int = 60
    switch_tax_min: int = 15
    hourly_rate: float = 85.0
    currency: str = "USD"
    owner_email: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["workdays"] = list(self.workdays)
        return d


@dataclass
class AuditSummary:
    source_files: list[str]
    timezone_name: str
    window_start: str
    window_end: str
    total_days: int
    workdays_count: int
    weeks_spanned: float
    total_events: int
    timed_meetings: int
    recurring_meetings: int
    focus_holds: int
    all_day_events: int
    cancelled_ignored: int
    work_capacity_hours: float
    meeting_hours: float
    in_work_meeting_hours: float
    meeting_load_pct: float
    deep_work_hours: float
    deep_work_pct: float
    dead_gap_hours: float
    switch_tax_hours: float
    switch_tax_pct: float
    after_hours_hours: float
    weekend_hours: float
    conflict_pairs: int
    marathon_chains: int
    lunch_blocked_days: int
    deep_blocks_per_week: float
    fragmentation_index: float  # 0 (pristine) .. 100 (totally shattered)
    annualized_meeting_hours: float
    annualized_meeting_cost: float
    currency: str
    hourly_rate: float
    focus_score: float
    hygiene_score: float
    boundary_score: float
    composite_score: float
    verdict: str  # PASS, WARN, FAIL
    grade: str  # HEALTHY, STRAINED, FRAGMENTED

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AuditReport:
    summary: AuditSummary
    config: AuditConfig
    findings: list[Finding]
    days: list[DayBreakdown]
    series: list[SeriesSummary]
    occurrences: list[EventOccurrence]
    heatmap: list[list[float]]  # 7 (Mon..Sun) x 24 (0..23) occupancy hours or %
    weekday_meeting_hours: dict[str, float]
    weekday_deep_hours: dict[str, float]
    parse_warnings: list[str] = field(default_factory=list)
    tzinfo_obj: tzinfo | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary.to_dict(),
            "config": self.config.to_dict(),
            "findings": [f.to_dict() for f in self.findings],
            "days": [d.to_dict() for d in self.days],
            "series": [s.to_dict() for s in self.series],
            "occurrences": [o.to_dict() for o in self.occurrences],
            "heatmap": [[round(v, 2) for v in row] for row in self.heatmap],
            "weekday_meeting_hours": {k: round(v, 2) for k, v in self.weekday_meeting_hours.items()},
            "weekday_deep_hours": {k: round(v, 2) for k, v in self.weekday_deep_hours.items()},
            "parse_warnings": list(self.parse_warnings),
        }


@dataclass
class ShieldBlock:
    uid: str
    kind: str  # DEEP_WORK, LUNCH_SHIELD, RECOVERY_BUFFER
    summary: str
    description: str
    start: datetime
    end: datetime
    duration_min: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "kind": self.kind,
            "summary": self.summary,
            "description": self.description,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "date": self.start.strftime("%Y-%m-%d"),
            "weekday": self.start.strftime("%a"),
            "duration_min": self.duration_min,
        }


@dataclass
class ShieldPlan:
    source_files: list[str]
    timezone_name: str
    window_start: str
    window_end: str
    preference: str
    target_deep_hours_per_day: float
    blocks: list[ShieldBlock]
    deep_work_blocks_added: int
    lunch_shields_added: int
    recovery_buffers_added: int
    protected_deep_hours: float
    protected_lunch_hours: float
    protected_buffer_hours: float
    baseline_deep_hours: float
    projected_deep_hours: float
    baseline_score: float
    projected_score: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_files": self.source_files,
            "timezone_name": self.timezone_name,
            "window_start": self.window_start,
            "window_end": self.window_end,
            "preference": self.preference,
            "target_deep_hours_per_day": self.target_deep_hours_per_day,
            "blocks": [b.to_dict() for b in self.blocks],
            "deep_work_blocks_added": self.deep_work_blocks_added,
            "lunch_shields_added": self.lunch_shields_added,
            "recovery_buffers_added": self.recovery_buffers_added,
            "protected_deep_hours": round(self.protected_deep_hours, 2),
            "protected_lunch_hours": round(self.protected_lunch_hours, 2),
            "protected_buffer_hours": round(self.protected_buffer_hours, 2),
            "baseline_deep_hours": round(self.baseline_deep_hours, 2),
            "projected_deep_hours": round(self.projected_deep_hours, 2),
            "baseline_score": round(self.baseline_score, 1),
            "projected_score": round(self.projected_score, 1),
        }


@dataclass
class SeriesDelta:
    title: str
    status: str  # NEW, REMOVED, EXPANDED, REDUCED, UNCHANGED
    before_hours_week: float
    after_hours_week: float
    delta_hours_week: float
    before_annual_cost: float
    after_annual_cost: float
    delta_annual_cost: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "status": self.status,
            "before_hours_week": round(self.before_hours_week, 2),
            "after_hours_week": round(self.after_hours_week, 2),
            "delta_hours_week": round(self.delta_hours_week, 2),
            "before_annual_cost": round(self.before_annual_cost, 2),
            "after_annual_cost": round(self.after_annual_cost, 2),
            "delta_annual_cost": round(self.delta_annual_cost, 2),
        }


@dataclass
class DiffReport:
    before_label: str
    after_label: str
    before_summary: AuditSummary
    after_summary: AuditSummary
    score_delta: float
    meeting_load_delta_pct: float
    deep_work_delta_hours_week: float
    switch_tax_delta_hours_week: float
    after_hours_delta_week: float
    annual_cost_delta: float
    weekday_meeting_deltas: dict[str, float]
    series_deltas: list[SeriesDelta]
    regressions: list[str]
    improvements: list[str]
    verdict: str  # PASS, WARN, FAIL

    def to_dict(self) -> dict[str, Any]:
        return {
            "before_label": self.before_label,
            "after_label": self.after_label,
            "before_summary": self.before_summary.to_dict(),
            "after_summary": self.after_summary.to_dict(),
            "score_delta": round(self.score_delta, 1),
            "meeting_load_delta_pct": round(self.meeting_load_delta_pct, 1),
            "deep_work_delta_hours_week": round(self.deep_work_delta_hours_week, 2),
            "switch_tax_delta_hours_week": round(self.switch_tax_delta_hours_week, 2),
            "after_hours_delta_week": round(self.after_hours_delta_week, 2),
            "annual_cost_delta": round(self.annual_cost_delta, 2),
            "weekday_meeting_deltas": {k: round(v, 2) for k, v in self.weekday_meeting_deltas.items()},
            "series_deltas": [s.to_dict() for s in self.series_deltas],
            "regressions": list(self.regressions),
            "improvements": list(self.improvements),
            "verdict": self.verdict,
        }


@dataclass
class SlotRecommendation:
    start_iso: str
    end_iso: str
    date: str
    weekday: str
    duration_min: int
    fairness_score: float
    fragmentation_penalty: float
    adjacent_meetings: int
    participant_local_times: dict[str, str]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
