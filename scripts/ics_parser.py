"""Hardened offline RFC 5545 (.ics / .ics.gz) parser, RRULE expander, and writer."""

from __future__ import annotations

import calendar
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
import gzip
from pathlib import Path
import re
from typing import Any
import zlib
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .models import Attendee, EventOccurrence, RawEvent, RawProperty

MAX_ICS_BYTES = 32 * 1024 * 1024  # 32 MiB decompressed cap
MAX_INSTANCES_PER_EVENT = 2000
MAX_TOTAL_OCCURRENCES = 25000

WINDOWS_TO_IANA: dict[str, str] = {
    "utc": "UTC",
    "gmt": "UTC",
    "greenwich standard time": "UTC",
    "gmt standard time": "Europe/London",
    "romance standard time": "Europe/Paris",
    "w. europe standard time": "Europe/Berlin",
    "central europe standard time": "Europe/Budapest",
    "central european standard time": "Europe/Warsaw",
    "e. europe standard time": "Europe/Bucharest",
    "eastern standard time": "America/New_York",
    "eastern daylight time": "America/New_York",
    "(utc-05:00) eastern time (us & canada)": "America/New_York",
    "est": "America/New_York",
    "edt": "America/New_York",
    "us eastern standard time": "America/Indiana/Indianapolis",
    "central standard time": "America/Chicago",
    "central daylight time": "America/Chicago",
    "(utc-06:00) central time (us & canada)": "America/Chicago",
    "cst": "America/Chicago",
    "cdt": "America/Chicago",
    "mountain standard time": "America/Denver",
    "mountain daylight time": "America/Denver",
    "(utc-07:00) mountain time (us & canada)": "America/Denver",
    "mst": "America/Denver",
    "mdt": "America/Denver",
    "us mountain standard time": "America/Phoenix",
    "pacific standard time": "America/Los_Angeles",
    "pacific daylight time": "America/Los_Angeles",
    "(utc-08:00) pacific time (us & canada)": "America/Los_Angeles",
    "pst": "America/Los_Angeles",
    "pdt": "America/Los_Angeles",
    "cet": "Europe/Paris",
    "cest": "Europe/Paris",
    "bst": "Europe/London",
    "ist": "Asia/Kolkata",
    "jst": "Asia/Tokyo",
    "aest": "Australia/Sydney",
    "alaskan standard time": "America/Anchorage",
    "hawaiian standard time": "Pacific/Honolulu",
    "atlantic standard time": "America/Halifax",
    "e. south america standard time": "America/Sao_Paulo",
    "argentina standard time": "America/Argentina/Buenos_Aires",
    "india standard time": "Asia/Kolkata",
    "china standard time": "Asia/Shanghai",
    "singapore standard time": "Asia/Singapore",
    "tokyo standard time": "Asia/Tokyo",
    "korea standard time": "Asia/Seoul",
    "aus eastern standard time": "Australia/Sydney",
    "new zealand standard time": "Pacific/Auckland",
    "arabian standard time": "Asia/Dubai",
    "south africa standard time": "Africa/Johannesburg",
    "w. central africa standard time": "Africa/Lagos",
}

FALLBACK_OFFSETS_MIN: dict[str, int] = {
    "UTC": 0,
    "Etc/UTC": 0,
    "Europe/London": 0,
    "Europe/Paris": 60,
    "Europe/Berlin": 60,
    "Europe/Warsaw": 60,
    "America/New_York": -300,
    "America/Chicago": -360,
    "America/Denver": -420,
    "America/Los_Angeles": -480,
    "America/Sao_Paulo": -180,
    "Asia/Dubai": 240,
    "Asia/Kolkata": 330,
    "Asia/Singapore": 480,
    "Asia/Shanghai": 480,
    "Asia/Tokyo": 540,
    "Australia/Sydney": 600,
}

WEEKDAY_MAP: dict[str, int] = {
    "MO": 0,
    "TU": 1,
    "WE": 2,
    "TH": 3,
    "FR": 4,
    "SA": 5,
    "SU": 6,
}

DURATION_RE = re.compile(
    r"^(?P<sign>[+-])?P(?:(?P<weeks>\d+)W|(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?)$"
)
BYDAY_TOKEN_RE = re.compile(r"^(?P<ord>[+-]?\d+)?(?P<day>MO|TU|WE|TH|FR|SA|SU)$")
TZOFFSET_RE = re.compile(r"^(?P<sign>[+-])(?P<hh>\d{2})(?P<mm>\d{2})(?P<ss>\d{2})?$")


@dataclass
class ParsedCalendar:
    source_name: str
    default_tz_name: str
    raw_events: list[RawEvent]
    vtimezone_offsets: dict[str, tzinfo]
    warnings: list[str]


def read_ics_text(path: str | Path) -> str:
    """Safely read plain .ics or gzipped .ics.gz text with upfront size and decompression caps."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Calendar file not found: {p}")
    if p.is_dir():
        raise ValueError(f"Expected a calendar file, got directory: {p}")

    file_size = p.stat().st_size
    try:
        with p.open("rb") as fh:
            magic = fh.read(2)
            fh.seek(0)
            if magic == b"\x1f\x8b":
                if file_size > MAX_ICS_BYTES:
                    raise ValueError(
                        f"Compressed calendar file exceeds {MAX_ICS_BYTES // (1024 * 1024)} MiB safety limit."
                    )
                try:
                    with gzip.GzipFile(fileobj=fh, mode="rb") as gz:
                        data = gz.read(MAX_ICS_BYTES + 1)
                except (gzip.BadGzipFile, EOFError, zlib.error, OSError) as exc:
                    raise ValueError(f"Corrupt or unreadable gzip calendar '{p.name}': {exc}") from exc
                if len(data) > MAX_ICS_BYTES:
                    raise ValueError(
                        f"Decompressed calendar exceeds {MAX_ICS_BYTES // (1024 * 1024)} MiB safety limit."
                    )
            else:
                if file_size > MAX_ICS_BYTES:
                    raise ValueError(f"Calendar file exceeds {MAX_ICS_BYTES // (1024 * 1024)} MiB safety limit.")
                data = fh.read(MAX_ICS_BYTES + 1)
                if len(data) > MAX_ICS_BYTES:
                    raise ValueError(f"Calendar file exceeds {MAX_ICS_BYTES // (1024 * 1024)} MiB safety limit.")
    except PermissionError as exc:
        raise ValueError(f"Permission denied reading calendar '{p}': {exc}") from exc

    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="replace")


def unfold_ics_lines(text: str) -> list[str]:
    """RFC 5545 Section 3.1 line unfolding (CRLF/LF followed by space or tab)."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = normalized.split("\n")
    unfolded: list[str] = []
    for line in raw_lines:
        if not line:
            continue
        if line[0] in (" ", "\t") and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return unfolded


def parse_content_line(line: str) -> RawProperty | None:
    """Parse one unfolded RFC 5545 content line into name, params, and value."""
    in_quotes = False
    colon_idx = -1
    for i, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == ":" and not in_quotes:
            colon_idx = i
            break
    if colon_idx <= 0:
        return None

    head = line[:colon_idx]
    value = line[colon_idx + 1 :]

    parts: list[str] = []
    buf: list[str] = []
    in_quotes = False
    for ch in head:
        if ch == '"':
            in_quotes = not in_quotes
            buf.append(ch)
        elif ch == ";" and not in_quotes:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))

    name = parts[0].strip().upper()
    if not name:
        return None

    params: dict[str, list[str]] = {}
    for raw_param in parts[1:]:
        if "=" not in raw_param:
            continue
        k, v = raw_param.split("=", 1)
        key = k.strip().upper()
        # Split comma-separated param values outside quotes
        vals: list[str] = []
        vbuf: list[str] = []
        vq = False
        for ch in v:
            if ch == '"':
                vq = not vq
            elif ch == "," and not vq:
                vals.append("".join(vbuf).strip())
                vbuf = []
            else:
                vbuf.append(ch)
        vals.append("".join(vbuf).strip())
        params.setdefault(key, []).extend(vals)

    return RawProperty(name=name, params=params, value=value)


def unescape_ics_text(value: str) -> str:
    """Unescape RFC 5545 text escapes while preserving literal backslashes."""
    out: list[str] = []
    i = 0
    n = len(value)
    while i < n:
        ch = value[i]
        if ch == "\\" and i + 1 < n:
            nxt = value[i + 1]
            if nxt in ("n", "N"):
                out.append("\n")
            elif nxt in (",", ";", "\\"):
                out.append(nxt)
            else:
                out.append(nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def escape_ics_text(value: str) -> str:
    """Escape text for RFC 5545 property values."""
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def fold_ics_line(line: str, max_octets: int = 75) -> str:
    """Fold an RFC 5545 content line cleanly to <= 75 UTF-8 octets per line."""
    encoded = line.encode("utf-8")
    if len(encoded) <= max_octets:
        return line

    chunks: list[str] = []
    current: list[str] = []
    cur_bytes = 0
    limit = max_octets

    for ch in line:
        ch_bytes = len(ch.encode("utf-8"))
        if cur_bytes + ch_bytes > limit and current:
            chunks.append("".join(current))
            current = [ch]
            cur_bytes = ch_bytes
            limit = max_octets - 1  # account for leading space on continuation lines
        else:
            current.append(ch)
            cur_bytes += ch_bytes
    if current:
        chunks.append("".join(current))

    return "\r\n ".join(chunks)


def _parse_tz_offset(raw: str) -> tzinfo | None:
    m = TZOFFSET_RE.match(raw.strip())
    if not m:
        return None
    sign = 1 if m.group("sign") == "+" else -1
    hh = int(m.group("hh"))
    mm = int(m.group("mm"))
    ss = int(m.group("ss") or "0")
    delta = timedelta(hours=hh, minutes=mm, seconds=ss) * sign
    return timezone(delta)


def resolve_timezone(
    tz_name: str | None,
    vtimezone_offsets: dict[str, tzinfo] | None = None,
) -> tuple[tzinfo, str]:
    """Resolve IANA, Windows, or VTIMEZONE TZID cleanly without external dependencies."""
    if not tz_name:
        return timezone.utc, "UTC"

    cleaned = tz_name.strip().strip('"')
    if not cleaned:
        return timezone.utc, "UTC"

    if cleaned.upper() in ("UTC", "Z", "GMT", "ETC/UTC"):
        return timezone.utc, "UTC"

    mapped = WINDOWS_TO_IANA.get(cleaned.lower(), cleaned)
    try:
        return ZoneInfo(mapped), mapped
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        pass

    if vtimezone_offsets and cleaned in vtimezone_offsets:
        return vtimezone_offsets[cleaned], cleaned

    if mapped in FALLBACK_OFFSETS_MIN:
        return timezone(timedelta(minutes=FALLBACK_OFFSETS_MIN[mapped])), mapped

    # Try stripping slash prefix like "/mozilla.org/20050126_1/America/New_York"
    if "/" in mapped:
        parts = mapped.split("/")
        if len(parts) >= 2:
            tail = "/".join(parts[-2:])
            try:
                return ZoneInfo(tail), tail
            except (ZoneInfoNotFoundError, KeyError, ValueError):
                if tail in FALLBACK_OFFSETS_MIN:
                    return timezone(timedelta(minutes=FALLBACK_OFFSETS_MIN[tail])), tail

    return timezone.utc, "UTC"


def parse_ics_duration(raw: str) -> timedelta:
    """Parse an RFC 5545 DURATION value like PT45M, P1DT2H, P1W."""
    m = DURATION_RE.match(raw.strip().upper())
    if not m:
        return timedelta(hours=1)
    sign = -1 if m.group("sign") == "-" else 1
    weeks = int(m.group("weeks") or 0)
    days = int(m.group("days") or 0)
    hours = int(m.group("hours") or 0)
    minutes = int(m.group("minutes") or 0)
    seconds = int(m.group("seconds") or 0)
    return timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds) * sign


def parse_ics_datetime(
    raw_value: str,
    params: dict[str, list[str]],
    default_tz: tzinfo,
    vtimezone_offsets: dict[str, tzinfo],
) -> tuple[datetime, bool]:
    """Parse DATE or DATE-TIME property into a timezone-aware datetime and all_day flag."""
    val = raw_value.strip()
    value_type = (params.get("VALUE", [""])[0] or "").upper()
    tzid_param = params.get("TZID", [""])[0]

    # Pure DATE (YYYYMMDD)
    if value_type == "DATE" or (len(val) == 8 and val.isdigit()):
        dt_date = datetime.strptime(val[:8], "%Y%m%d").date()
        return datetime.combine(dt_date, time(0, 0), tzinfo=default_tz), True

    # DATE-TIME UTC (YYYYMMDDTHHMMSSZ or YYYYMMDDTHHMMZ)
    if val.endswith("Z"):
        core = val[:-1]
        if len(core) >= 15:
            naive = datetime.strptime(core[:15], "%Y%m%dT%H%M%S")
        else:
            naive = datetime.strptime(core[:13], "%Y%m%dT%H%M")
        return naive.replace(tzinfo=timezone.utc), False

    # DATE-TIME with TZID or floating
    if len(val) >= 15:
        naive = datetime.strptime(val[:15], "%Y%m%dT%H%M%S")
    else:
        naive = datetime.strptime(val[:13], "%Y%m%dT%H%M")
    if tzid_param:
        tz, _ = resolve_timezone(tzid_param, vtimezone_offsets)
        return naive.replace(tzinfo=tz), False
    return naive.replace(tzinfo=default_tz), False


def _extract_mailto(value: str) -> str:
    v = value.strip()
    if v.lower().startswith("mailto:"):
        return v[7:].strip().lower()
    return v.lower()


def parse_ics_content(text: str, source_name: str = "calendar.ics", owner_email: str = "") -> ParsedCalendar:
    """Parse RFC 5545 text into structured RawEvents with VTIMEZONE extraction."""
    lines = unfold_ics_lines(text)
    if not any(line.strip().upper() == "BEGIN:VCALENDAR" for line in lines):
        raise ValueError(f"Input '{source_name}' does not contain a valid BEGIN:VCALENDAR block.")

    warnings: list[str] = []
    vtimezone_offsets: dict[str, tzinfo] = {}
    vtz_order: list[str] = []
    dtstart_tzids: Counter[str] = Counter()
    default_tz_name = ""

    # First pass: collect X-WR-TIMEZONE, VTIMEZONE offsets, and event DTSTART TZIDs
    in_vtz = False
    cur_tzid = ""
    cur_offset: tzinfo | None = None
    in_std = False
    for line in lines:
        upper = line.strip().upper()
        if upper == "BEGIN:VTIMEZONE":
            in_vtz = True
            cur_tzid = ""
            cur_offset = None
            continue
        if upper == "END:VTIMEZONE":
            if cur_tzid:
                if cur_tzid not in vtz_order:
                    vtz_order.append(cur_tzid)
                if cur_offset is not None:
                    vtimezone_offsets[cur_tzid] = cur_offset
            in_vtz = False
            in_std = False
            continue
        if in_vtz:
            if upper == "BEGIN:STANDARD":
                in_std = True
                continue
            if upper == "END:STANDARD":
                in_std = False
                continue
            prop = parse_content_line(line)
            if not prop:
                continue
            if prop.name == "TZID":
                cur_tzid = prop.value.strip().strip('"')
            elif prop.name == "TZOFFSETTO" and (in_std or cur_offset is None):
                parsed_off = _parse_tz_offset(prop.value)
                if parsed_off is not None:
                    cur_offset = parsed_off
        else:
            prop = parse_content_line(line)
            if prop:
                if prop.name == "X-WR-TIMEZONE" and prop.value.strip():
                    default_tz_name = prop.value.strip()
                elif prop.name == "DTSTART":
                    tzp = (prop.params.get("TZID", [""])[0] or "").strip().strip('"')
                    if tzp:
                        dtstart_tzids[tzp] += 1

    # Fall back to dominant DTSTART TZID or first non-UTC VTIMEZONE when X-WR-TIMEZONE is omitted (Outlook/Apple)
    if not default_tz_name:
        if dtstart_tzids:
            default_tz_name = dtstart_tzids.most_common(1)[0][0]
        elif vtz_order:
            default_tz_name = next((t for t in vtz_order if t.upper() not in ("UTC", "GMT", "ETC/UTC")), vtz_order[0])

    default_tz, resolved_default_tz_name = resolve_timezone(default_tz_name or "UTC", vtimezone_offsets)

    # Second pass: collect VEVENT blocks (ignoring nested VALARM)
    raw_events: list[RawEvent] = []
    in_vevent = False
    in_valarm = False
    event_props: list[RawProperty] = []
    event_idx = 0

    for line in lines:
        upper = line.strip().upper()
        if upper == "BEGIN:VEVENT":
            in_vevent = True
            in_valarm = False
            event_props = []
            continue
        if upper == "END:VEVENT":
            if in_vevent:
                event_idx += 1
                ev, warn = _build_raw_event(
                    event_props,
                    event_idx,
                    source_name,
                    default_tz,
                    vtimezone_offsets,
                    owner_email=owner_email.lower().strip(),
                )
                if warn:
                    warnings.append(warn)
                if ev is not None:
                    raw_events.append(ev)
            in_vevent = False
            in_valarm = False
            event_props = []
            continue
        if in_vevent:
            if upper == "BEGIN:VALARM":
                in_valarm = True
                continue
            if upper == "END:VALARM":
                in_valarm = False
                continue
            if not in_valarm:
                prop = parse_content_line(line)
                if prop is not None:
                    event_props.append(prop)

    return ParsedCalendar(
        source_name=source_name,
        default_tz_name=resolved_default_tz_name,
        raw_events=raw_events,
        vtimezone_offsets=vtimezone_offsets,
        warnings=warnings,
    )


def _build_raw_event(
    props: list[RawProperty],
    event_idx: int,
    source_name: str,
    default_tz: tzinfo,
    vtimezone_offsets: dict[str, tzinfo],
    owner_email: str,
) -> tuple[RawEvent | None, str | None]:
    uid = f"{source_name}#event-{event_idx}"
    summary = "(Untitled event)"
    description = ""
    location = ""
    status = "CONFIRMED"
    transp = "OPAQUE"
    organizer_email = ""
    organizer_name = ""
    rrule = ""
    categories: list[str] = []
    attendees: list[Attendee] = []
    rdates: list[datetime] = []
    exdates: list[datetime] = []
    recurrence_id: datetime | None = None

    start_dt: datetime | None = None
    end_dt: datetime | None = None
    duration_td: timedelta | None = None
    all_day = False
    self_partstat = "ACCEPTED"

    for p in props:
        try:
            if p.name == "UID" and p.value.strip():
                uid = p.value.strip()
            elif p.name == "SUMMARY":
                summary = unescape_ics_text(p.value).strip() or "(Untitled event)"
            elif p.name == "DESCRIPTION":
                description = unescape_ics_text(p.value)
            elif p.name == "LOCATION":
                location = unescape_ics_text(p.value).strip()
            elif p.name == "STATUS":
                status = p.value.strip().upper() or "CONFIRMED"
            elif p.name == "TRANSP":
                transp = p.value.strip().upper() or "OPAQUE"
            elif p.name == "RRULE":
                rrule = p.value.strip().upper()
            elif p.name == "CATEGORIES":
                for c in p.value.split(","):
                    cleaned = unescape_ics_text(c).strip()
                    if cleaned:
                        categories.append(cleaned)
            elif p.name == "DTSTART":
                start_dt, all_day = parse_ics_datetime(p.value, p.params, default_tz, vtimezone_offsets)
            elif p.name == "DTEND":
                end_dt, _ = parse_ics_datetime(p.value, p.params, default_tz, vtimezone_offsets)
            elif p.name == "DURATION":
                duration_td = parse_ics_duration(p.value)
            elif p.name == "RECURRENCE-ID":
                recurrence_id, _ = parse_ics_datetime(p.value, p.params, default_tz, vtimezone_offsets)
            elif p.name == "RDATE":
                for token in p.value.split(","):
                    tok = token.strip()
                    if tok:
                        # VALUE=PERIOD entries look like START/END or START/DURATION; take start timestamp
                        if "/" in tok:
                            tok = tok.split("/", 1)[0].strip()
                        r_dt, _ = parse_ics_datetime(tok, p.params, default_tz, vtimezone_offsets)
                        rdates.append(r_dt)
            elif p.name == "EXDATE":
                for token in p.value.split(","):
                    tok = token.strip()
                    if tok:
                        ex_dt, _ = parse_ics_datetime(tok, p.params, default_tz, vtimezone_offsets)
                        exdates.append(ex_dt)
            elif p.name == "ORGANIZER":
                organizer_email = _extract_mailto(p.value)
                organizer_name = (p.params.get("CN", [""])[0] or "").strip()
            elif p.name == "ATTENDEE":
                email = _extract_mailto(p.value)
                cn = (p.params.get("CN", [""])[0] or "").strip()
                partstat = (p.params.get("PARTSTAT", ["NEEDS-ACTION"])[0] or "NEEDS-ACTION").upper()
                role = (p.params.get("ROLE", ["REQ-PARTICIPANT"])[0] or "REQ-PARTICIPANT").upper()
                rsvp = (p.params.get("RSVP", ["FALSE"])[0] or "FALSE").upper() == "TRUE"
                attendees.append(Attendee(email=email, name=cn, partstat=partstat, role=role, rsvp=rsvp))
                if owner_email and email == owner_email:
                    self_partstat = partstat
        except ValueError as exc:
            return None, f"Skipped malformed VEVENT #{event_idx} ({uid}): {exc}"

    if start_dt is None:
        return None, f"Skipped VEVENT #{event_idx} ({uid}) missing DTSTART."

    if end_dt is None:
        if duration_td is not None:
            end_dt = start_dt + duration_td
        elif all_day:
            end_dt = start_dt + timedelta(days=1)
        else:
            end_dt = start_dt + timedelta(minutes=30)

    if end_dt <= start_dt:
        end_dt = start_dt + (timedelta(days=1) if all_day else timedelta(minutes=30))

    # If owner_email wasn't specified and there is a single non-organizer attendee or status=TENTATIVE
    if not owner_email and status == "TENTATIVE":
        self_partstat = "TENTATIVE"

    return (
        RawEvent(
            uid=uid,
            summary=summary,
            description=description,
            location=location,
            start=start_dt,
            end=end_dt,
            all_day=all_day,
            status=status,
            transp=transp,
            organizer_email=organizer_email,
            organizer_name=organizer_name,
            attendees=attendees,
            rrule=rrule,
            rdates=rdates,
            exdates=exdates,
            recurrence_id=recurrence_id,
            calendar_source=source_name,
            categories=categories,
            self_partstat=self_partstat,
        ),
        None,
    )


def infer_analysis_window(
    calendars: list[ParsedCalendar],
    target_tz: tzinfo,
    from_date: date | None = None,
    to_date: date | None = None,
) -> tuple[date, date]:
    """Infer a deterministic, bounded analysis date range from parsed events."""
    if from_date and to_date:
        if to_date < from_date:
            raise ValueError("--to date must be on or after --from date.")
        return from_date, to_date

    starts: list[date] = []
    ends: list[date] = []
    for cal in calendars:
        for ev in cal.raw_events:
            if ev.status == "CANCELLED":
                continue
            s_local = ev.start.astimezone(target_tz).date()
            e_local = ev.end.astimezone(target_tz).date()
            starts.append(s_local)
            ends.append(e_local)

    if not starts:
        today = datetime.now(tz=target_tz).date()
        monday = today - timedelta(days=today.weekday())
        return from_date or monday, to_date or (monday + timedelta(days=13))

    min_d = min(starts)
    max_d = max(ends)

    # Check if there are recurring events with UNTIL or open-ended
    has_rrule = any(ev.rrule for cal in calendars for ev in cal.raw_events if ev.status != "CANCELLED")
    inferred_start = from_date or min_d
    if to_date:
        inferred_end = to_date
    else:
        span = (max_d - inferred_start).days
        if span < 4:
            # Ensure at least one full workweek (Mon..Sun or 7 days)
            inferred_end = inferred_start + timedelta(days=6)
        elif has_rrule and span < 13:
            inferred_end = inferred_start + timedelta(days=13)
        elif span > 90:
            # Cap auto-inferred window to the most recent 90 days of observed events
            inferred_start = from_date or (max_d - timedelta(days=89))
            inferred_end = max_d
        else:
            inferred_end = max_d

    if inferred_end < inferred_start:
        inferred_end = inferred_start + timedelta(days=6)
    return inferred_start, inferred_end


def _parse_rrule_dict(rrule: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in rrule.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip().upper()] = v.strip().upper()
    return out


def _nth_weekday_of_month(year: int, month: int, weekday: int, ordinal: int) -> int | None:
    days_in_month = calendar.monthrange(year, month)[1]
    matching = [d for d in range(1, days_in_month + 1) if date(year, month, d).weekday() == weekday]
    if not matching:
        return None
    if ordinal > 0:
        idx = ordinal - 1
        return matching[idx] if idx < len(matching) else None
    idx = len(matching) + ordinal
    return matching[idx] if 0 <= idx < len(matching) else None


def _parse_until(raw_until: str, start_tz: tzinfo) -> datetime | None:
    val = raw_until.strip()
    try:
        if len(val) == 8 and val.isdigit():
            d = datetime.strptime(val, "%Y%m%d").date()
            return datetime.combine(d, time(23, 59, 59), tzinfo=start_tz)
        if val.endswith("Z"):
            core = val[:-1]
            fmt = "%Y%m%dT%H%M%S" if len(core) >= 15 else "%Y%m%dT%H%M"
            return datetime.strptime(core, fmt).replace(tzinfo=timezone.utc)
        fmt = "%Y%m%dT%H%M%S" if len(val) >= 15 else "%Y%m%dT%H%M"
        return datetime.strptime(val, fmt).replace(tzinfo=start_tz)
    except ValueError:
        return None


def _apply_bysetpos(candidates: list[date], bysetpos: list[int]) -> list[date]:
    """Filter sorted period candidate dates by RFC 5545 BYSETPOS (1-based positive/negative)."""
    if not bysetpos or not candidates:
        return candidates
    n = len(candidates)
    selected: set[date] = set()
    for pos in bysetpos:
        if pos > 0:
            idx = pos - 1
            if 0 <= idx < n:
                selected.add(candidates[idx])
        elif pos < 0:
            idx = n + pos
            if 0 <= idx < n:
                selected.add(candidates[idx])
    return sorted(selected)


def _resolve_month_days(
    year: int,
    month: int,
    start_day: int,
    byday_parsed: list[tuple[int | None, int]],
    bymonthday: list[int],
) -> list[int]:
    """Resolve matching day numbers in a month, intersecting BYDAY and BYMONTHDAY per RFC 5545."""
    days_in_m = calendar.monthrange(year, month)[1]
    day_set: set[int] | None = None
    md_set: set[int] | None = None

    if byday_parsed:
        day_set = set()
        for ord_val, wd in byday_parsed:
            if ord_val is not None:
                d = _nth_weekday_of_month(year, month, wd, ord_val)
                if d is not None:
                    day_set.add(d)
            else:
                for d in range(1, days_in_m + 1):
                    if date(year, month, d).weekday() == wd:
                        day_set.add(d)

    if bymonthday:
        md_set = set()
        for md in bymonthday:
            d = md if md > 0 else days_in_m + 1 + md
            if 1 <= d <= days_in_m:
                md_set.add(d)

    if day_set is not None and md_set is not None:
        return sorted(day_set & md_set)
    if day_set is not None:
        return sorted(day_set)
    if md_set is not None:
        return sorted(md_set)
    return [start_day] if start_day <= days_in_m else []


def _nth_weekday_of_year(year: int, weekday: int, ordinal: int) -> date | None:
    d = date(year, 1, 1)
    end_d = date(year, 12, 31)
    matching: list[date] = []
    offset = (weekday - d.weekday()) % 7
    cur = d + timedelta(days=offset)
    while cur <= end_d:
        matching.append(cur)
        cur += timedelta(days=7)
    if not matching:
        return None
    if ordinal > 0:
        idx = ordinal - 1
        return matching[idx] if idx < len(matching) else None
    idx = len(matching) + ordinal
    return matching[idx] if 0 <= idx < len(matching) else None


def expand_rrule(
    ev: RawEvent,
    window_start_dt: datetime,
    window_end_dt: datetime,
) -> list[datetime]:
    """Expand an RFC 5545 RRULE within [window_start_dt, window_end_dt] with strict caps."""
    if not ev.rrule:
        return [ev.start]

    rules = _parse_rrule_dict(ev.rrule)
    freq = rules.get("FREQ", "")
    if freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
        return [ev.start]

    try:
        interval = max(1, int(rules.get("INTERVAL", "1")))
    except ValueError:
        interval = 1

    count_limit: int | None = None
    if "COUNT" in rules:
        try:
            count_limit = max(1, min(MAX_INSTANCES_PER_EVENT, int(rules["COUNT"])))
        except ValueError:
            count_limit = None

    until_dt: datetime | None = None
    if "UNTIL" in rules:
        until_dt = _parse_until(rules["UNTIL"], ev.start.tzinfo or timezone.utc)

    effective_end = window_end_dt
    if until_dt is not None:
        until_cmp = until_dt.astimezone(window_end_dt.tzinfo)
        if until_cmp < effective_end:
            effective_end = until_cmp

    if ev.start.astimezone(window_end_dt.tzinfo) > effective_end:
        return []

    byday_raw = [t.strip() for t in rules.get("BYDAY", "").split(",") if t.strip()]
    byday_parsed: list[tuple[int | None, int]] = []
    for tok in byday_raw:
        m = BYDAY_TOKEN_RE.match(tok)
        if m:
            ord_val = int(m.group("ord")) if m.group("ord") else None
            byday_parsed.append((ord_val, WEEKDAY_MAP[m.group("day")]))

    bymonthday: list[int] = []
    for tok in rules.get("BYMONTHDAY", "").split(","):
        tok = tok.strip()
        if tok and re.match(r"^[+-]?\d+$", tok):
            val = int(tok)
            if val != 0:
                bymonthday.append(val)

    bymonth: list[int] = []
    for tok in rules.get("BYMONTH", "").split(","):
        tok = tok.strip()
        if tok.isdigit() and 1 <= int(tok) <= 12:
            bymonth.append(int(tok))

    bysetpos: list[int] = []
    for tok in rules.get("BYSETPOS", "").split(","):
        tok = tok.strip()
        if tok and re.match(r"^[+-]?\d+$", tok):
            val = int(tok)
            if val != 0:
                bysetpos.append(val)

    wkst = WEEKDAY_MAP.get(rules.get("WKST", "MO"), 0)

    base_tz = ev.start.tzinfo or timezone.utc
    start_time = ev.start.timetz().replace(tzinfo=None)
    start_date = ev.start.date()

    generated: list[datetime] = []
    total_count = 0

    def _emit(cand_date: date) -> bool:
        """Record candidate if >= ev.start and <= effective_end. Return False to stop."""
        nonlocal total_count
        cand_dt = datetime.combine(cand_date, start_time, tzinfo=base_tz)
        if cand_dt < ev.start:
            return True
        if cand_dt.astimezone(window_end_dt.tzinfo) > effective_end:
            return False
        total_count += 1
        if cand_dt.astimezone(window_start_dt.tzinfo) + (ev.end - ev.start) >= window_start_dt:
            generated.append(cand_dt)
        if count_limit is not None and total_count >= count_limit:
            return False
        if len(generated) >= MAX_INSTANCES_PER_EVENT:
            return False
        return True

    max_date = effective_end.astimezone(base_tz).date()
    safety_steps = 0

    if freq == "DAILY":
        cur = start_date
        allowed_wd = {wd for _, wd in byday_parsed} if byday_parsed else None
        while cur <= max_date and safety_steps < 50000:
            safety_steps += 1
            days_in_m = calendar.monthrange(cur.year, cur.month)[1]
            md_ok = True
            if bymonthday:
                valid_mds = {md if md > 0 else days_in_m + 1 + md for md in bymonthday}
                md_ok = cur.day in valid_mds
            if (not bymonth or cur.month in bymonth) and md_ok and (allowed_wd is None or cur.weekday() in allowed_wd):
                for d in _apply_bysetpos([cur], bysetpos):
                    if not _emit(d):
                        safety_steps = 50000
                        break
            cur += timedelta(days=interval)

    elif freq == "WEEKLY":
        target_wds = sorted({wd for _, wd in byday_parsed}, key=lambda w: (w - wkst) % 7) if byday_parsed else [start_date.weekday()]
        week_start = start_date - timedelta(days=(start_date.weekday() - wkst) % 7)
        while week_start <= max_date and safety_steps < 10000:
            safety_steps += 1
            week_cands: list[date] = []
            for wd in target_wds:
                cand = week_start + timedelta(days=(wd - wkst) % 7)
                if bymonth and cand.month not in bymonth:
                    continue
                if bymonthday:
                    days_in_m = calendar.monthrange(cand.year, cand.month)[1]
                    valid_mds = {md if md > 0 else days_in_m + 1 + md for md in bymonthday}
                    if cand.day not in valid_mds:
                        continue
                week_cands.append(cand)
            week_cands = _apply_bysetpos(sorted(set(week_cands)), bysetpos)
            stop = False
            for cand in week_cands:
                if cand < start_date:
                    continue
                if not _emit(cand):
                    stop = True
                    break
            if stop:
                break
            week_start += timedelta(days=7 * interval)

    elif freq == "MONTHLY":
        year, month = start_date.year, start_date.month
        while date(year, month, 1) <= max_date and safety_steps < 2400:
            safety_steps += 1
            if not bymonth or month in bymonth:
                cand_days = _resolve_month_days(year, month, start_date.day, byday_parsed, bymonthday)
                month_cands = _apply_bysetpos([date(year, month, d) for d in cand_days], bysetpos)
                stop = False
                for cand in month_cands:
                    if not _emit(cand):
                        stop = True
                        break
                if stop:
                    break

            total_months = (year * 12 + (month - 1)) + interval
            year, month = divmod(total_months, 12)
            month += 1

    elif freq == "YEARLY":
        year = start_date.year
        while date(year, 1, 1) <= max_date and safety_steps < 200:
            safety_steps += 1
            year_cands: set[date] = set()
            if not bymonth and byday_parsed and not bymonthday:
                # RFC 5545: BYDAY without BYMONTH in YEARLY applies across the entire year
                for ord_val, wd in byday_parsed:
                    if ord_val is not None:
                        d_hit = _nth_weekday_of_year(year, wd, ord_val)
                        if d_hit is not None:
                            year_cands.add(d_hit)
                    else:
                        d0 = date(year, 1, 1)
                        cur = d0 + timedelta(days=(wd - d0.weekday()) % 7)
                        end_y = date(year, 12, 31)
                        while cur <= end_y:
                            year_cands.add(cur)
                            cur += timedelta(days=7)
            else:
                months = sorted(bymonth) if bymonth else ([start_date.month] if not byday_parsed else list(range(1, 13)))
                for month in months:
                    for d in _resolve_month_days(year, month, start_date.day, byday_parsed, bymonthday):
                        year_cands.add(date(year, month, d))

            ordered_cands = _apply_bysetpos(sorted(year_cands), bysetpos)
            stop = False
            for cand in ordered_cands:
                if not _emit(cand):
                    stop = True
                    break
            if stop:
                break
            year += interval

    return generated


def expand_calendars(
    calendars: list[ParsedCalendar],
    target_tz: tzinfo,
    window_start: date,
    window_end: date,
) -> tuple[list[EventOccurrence], int, list[str]]:
    """Expand all calendars into sorted, timezone-normalized EventOccurrences within window."""
    warnings: list[str] = []
    for cal in calendars:
        warnings.extend(cal.warnings)

    win_start_dt = datetime.combine(window_start, time(0, 0), tzinfo=target_tz)
    win_end_dt = datetime.combine(window_end, time(23, 59, 59), tzinfo=target_tz)

    # Track RECURRENCE-ID overrides per (calendar_source, uid)
    overrides: dict[tuple[str, str], set[tuple[int, int, int, int, int]]] = {}
    for cal in calendars:
        for ev in cal.raw_events:
            if ev.recurrence_id is not None:
                rid_utc = ev.recurrence_id.astimezone(timezone.utc)
                key = (ev.calendar_source, ev.uid)
                overrides.setdefault(key, set()).add(
                    (rid_utc.year, rid_utc.month, rid_utc.day, rid_utc.hour, rid_utc.minute)
                )

    occurrences: list[EventOccurrence] = []
    cancelled_count = 0

    for cal in calendars:
        for ev in cal.raw_events:
            if ev.status == "CANCELLED":
                cancelled_count += 1
                continue

            dur = ev.end - ev.start
            ex_utc_keys = {
                (ex.astimezone(timezone.utc).year, ex.astimezone(timezone.utc).month, ex.astimezone(timezone.utc).day, ex.astimezone(timezone.utc).hour, ex.astimezone(timezone.utc).minute)
                for ex in ev.exdates
            }
            ex_dates_only = {ex.astimezone(target_tz).date() for ex in ev.exdates}
            ov_keys = overrides.get((ev.calendar_source, ev.uid), set()) if ev.recurrence_id is None else set()

            starts_raw = expand_rrule(ev, win_start_dt, win_end_dt) if ev.rrule else [ev.start]
            if ev.rdates:
                seen_utc: dict[tuple[int, int, int, int, int, int], datetime] = {}
                for dt_cand in starts_raw + list(ev.rdates):
                    u = dt_cand.astimezone(timezone.utc)
                    seen_utc.setdefault((u.year, u.month, u.day, u.hour, u.minute, u.second), dt_cand)
                starts = sorted(seen_utc.values(), key=lambda x: x.astimezone(timezone.utc))
            else:
                starts = starts_raw
            is_recurring = bool(ev.rrule or ev.rdates or ev.recurrence_id is not None)

            for idx, st in enumerate(starts):
                if len(occurrences) >= MAX_TOTAL_OCCURRENCES:
                    warnings.append(f"Reached safety cap of {MAX_TOTAL_OCCURRENCES} expanded occurrences.")
                    break

                st_utc = st.astimezone(timezone.utc)
                key_tuple = (st_utc.year, st_utc.month, st_utc.day, st_utc.hour, st_utc.minute)
                if key_tuple in ex_utc_keys:
                    continue
                if ev.all_day and st.astimezone(target_tz).date() in ex_dates_only:
                    continue
                if key_tuple in ov_keys:
                    continue

                en = st + dur
                st_local = st.astimezone(target_tz)
                en_local = en.astimezone(target_tz)

                # Keep occurrences intersecting the window
                if en_local <= win_start_dt or st_local > win_end_dt:
                    continue

                elapsed_sec = (en_local.astimezone(timezone.utc) - st_local.astimezone(timezone.utc)).total_seconds()
                duration_min = max(1.0, elapsed_sec / 60.0)
                occ_id = f"{ev.uid}@{st_local.strftime('%Y%m%dT%H%M')}"
                occurrences.append(
                    EventOccurrence(
                        occurrence_id=occ_id,
                        uid=ev.uid,
                        summary=ev.summary,
                        description=ev.description,
                        location=ev.location,
                        start=st_local,
                        end=en_local,
                        duration_min=duration_min,
                        all_day=ev.all_day,
                        status=ev.status,
                        transp=ev.transp,
                        is_recurring=is_recurring,
                        organizer_email=ev.organizer_email,
                        organizer_name=ev.organizer_name,
                        attendees=list(ev.attendees),
                        calendar_source=ev.calendar_source,
                        categories=list(ev.categories),
                        self_partstat=ev.self_partstat,
                    )
                )

    occurrences.sort(key=lambda o: (o.start, o.end, o.summary))
    return occurrences, cancelled_count, warnings


def build_ics_document(
    events: list[dict[str, Any]],
    *,
    cal_name: str = "TimePrism Focus Shield",
    tz_name: str = "UTC",
    prodid: str = "-//TimePrism//Calendar Forensics & Focus Shield 1.0//EN",
) -> str:
    """Serialize a clean, RFC 5545 compliant VCALENDAR document with 75-octet folding."""
    dtstamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{prodid}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape_ics_text(cal_name)}",
        f"X-WR-TIMEZONE:{tz_name}",
    ]

    for ev in events:
        lines.append("BEGIN:VEVENT")
        lines.append(f"UID:{ev['uid']}")
        lines.append(f"DTSTAMP:{dtstamp}")
        start_dt: datetime = ev["start"]
        end_dt: datetime = ev["end"]
        start_utc = start_dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        end_utc = end_dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        lines.append(f"DTSTART:{start_utc}")
        lines.append(f"DTEND:{end_utc}")
        lines.append(f"SUMMARY:{escape_ics_text(ev['summary'])}")
        if ev.get("description"):
            lines.append(f"DESCRIPTION:{escape_ics_text(ev['description'])}")
        if ev.get("location"):
            lines.append(f"LOCATION:{escape_ics_text(ev['location'])}")
        lines.append(f"STATUS:{ev.get('status', 'CONFIRMED')}")
        lines.append(f"TRANSP:{ev.get('transp', 'OPAQUE')}")
        if ev.get("busy_status"):
            lines.append(f"X-MICROSOFT-CDO-BUSYSTATUS:{ev['busy_status']}")
        if ev.get("categories"):
            cats = ",".join(escape_ics_text(c) for c in ev["categories"])
            lines.append(f"CATEGORIES:{cats}")
        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")
    folded = [fold_ics_line(line) for line in lines]
    return "\r\n".join(folded) + "\r\n"
