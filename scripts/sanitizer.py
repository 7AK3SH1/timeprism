"""Offline deterministic PII, credential, and join-link sanitizer for RFC 5545 (.ics)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from .ics_parser import (
    escape_ics_text,
    fold_ics_line,
    parse_content_line,
    unescape_ics_text,
    unfold_ics_lines,
)

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
VIDEO_URL_RE = re.compile(
    r"https?://[^\s<>\"']*?(?:zoom\.us|zoomgov\.com|meet\.google\.com|meet\.jit\.si|teams\.microsoft\.com|teams\.microsoft\.us|teams\.live\.com|webex\.com|whereby\.com|gotomeeting\.com|bluejeans\.com|chime\.aws|app\.slack\.com/huddle|ringcentral\.com/j/)[^\s<>\"']*",
    re.IGNORECASE,
)
QUERY_SECRET_RE = re.compile(
    r"([?&](?:pwd|passcode|pin|tk|token|auth|key|sig|secret|access_code)=)([^&\s<>\"']+)",
    re.IGNORECASE,
)
PASSCODE_LINE_RE = re.compile(
    r"(?i)\b(passcode|pass\s*code|password|meeting\s*pin|access\s*code|security\s*code|pin)\s*(?:</?[a-z][^>]*>\s*)*[:=#-]\s*(?:&nbsp;|</?[a-z][^>]*>|\s)*([A-Za-z0-9*#_-]{3,32})"
)
MEETING_ID_RE = re.compile(
    r"(?i)\b(meeting\s*id|conference\s*id|webinar\s*id)\s*(?:</?[a-z][^>]*>\s*)*[:=#-]\s*(?:&nbsp;|</?[a-z][^>]*>|\s)*([0-9][0-9\s-]{6,18}[0-9])"
)
PHONE_RE = re.compile(
    r"(?<!\d)(?:"
    r"\+\d{1,3}(?:[\s.-]?\(?\d{1,4}\)?){2,5}"
    r"|(?:1[\s.-])?\(\d{2,4}\)[\s.-]?\d{3,4}[\s.-]\d{3,4}"
    r"|(?:1[\s.-])?\d{3}[\s.-]\d{3}[\s.-]\d{4}"
    r")(?!\d)"
)

TOPIC_BUCKETS: list[tuple[str, tuple[str, ...]]] = [
    ("Focus Block", ("focus", "deep work", "maker", "heads down", "no meeting", "shield", "writing", "coding")),
    ("Break / Personal", ("lunch", "break", "gym", "doctor", "dentist", "commute", "pto", "ooo", "vacation")),
    ("1:1 Sync", ("1:1", "1-1", "1 on 1", "one-on-one", "check-in", "checkin", "coaching", "mentoring")),
    ("Standup / Ceremony", ("standup", "stand-up", "daily", "scrum", "retro", "retrospective", "sprint", "triage")),
    ("Review / Planning", ("review", "planning", "roadmap", "architecture", "design", "rfc", "postmortem", "sync")),
    ("External / Client", ("client", "customer", "vendor", "partner", "demo", "sales", "pitch", "discovery")),
    ("Interview / Recruiting", ("interview", "debrief", "candidate", "recruiting", "hiring", "panel")),
    ("All-Hands / Org", ("all-hands", "all hands", "town hall", "company", "org", "quarterly", "qbr", "board")),
]


def _short_hash(value: str, salt: str = "timeprism-v1") -> str:
    digest = hashlib.sha256(f"{salt}:{value.lower().strip()}".encode("utf-8")).hexdigest()
    return digest[:8]


def classify_title_bucket(summary: str) -> str:
    """Map an arbitrary event title to a safe, deterministic generic topic bucket."""
    low = summary.lower()
    for bucket, keywords in TOPIC_BUCKETS:
        if any(kw in low for kw in keywords):
            return bucket
    return "General Meeting"


def detect_sensitive_patterns(text: str) -> list[str]:
    """Return categories of sensitive join/PII patterns found in free-form calendar text."""
    if not text:
        return []
    hits: list[str] = []
    if PASSCODE_LINE_RE.search(text):
        hits.append("passcode_or_pin")
    if QUERY_SECRET_RE.search(text):
        hits.append("join_url_secret_param")
    if VIDEO_URL_RE.search(text):
        hits.append("video_join_url")
    if MEETING_ID_RE.search(text):
        hits.append("meeting_id")
    if PHONE_RE.search(text):
        hits.append("dial_in_phone")
    if EMAIL_RE.search(text):
        hits.append("inline_email")
    return hits


def _redact_free_text(text: str, counts: dict[str, int], *, salt: str = "timeprism-v1") -> str:
    """Redact join URLs, passcodes, meeting IDs, dial-in phones, and inline emails."""
    if not text:
        return text

    def _sub_video(m: re.Match[str]) -> str:
        counts["video_join_urls"] += 1
        return f"[MEETING_LINK_REDACTED:{_short_hash(m.group(0), salt=salt)}]"

    def _sub_qsecret(m: re.Match[str]) -> str:
        counts["query_secrets"] += 1
        return f"{m.group(1)}[REDACTED]"

    def _sub_passcode(m: re.Match[str]) -> str:
        counts["passcodes_and_pins"] += 1
        return f"{m.group(1)}: [REDACTED]"

    def _sub_meeting_id(m: re.Match[str]) -> str:
        counts["meeting_ids"] += 1
        return f"{m.group(1)}: [REDACTED]"

    def _sub_email(m: re.Match[str]) -> str:
        counts["inline_emails"] += 1
        return f"contact-{_short_hash(m.group(0), salt=salt)}@redacted.invalid"

    def _sub_phone(m: re.Match[str]) -> str:
        counts["dial_in_phones"] += 1
        return "[PHONE_REDACTED]"

    out = VIDEO_URL_RE.sub(_sub_video, text)
    out = QUERY_SECRET_RE.sub(_sub_qsecret, out)
    out = PASSCODE_LINE_RE.sub(_sub_passcode, out)
    out = MEETING_ID_RE.sub(_sub_meeting_id, out)
    out = EMAIL_RE.sub(_sub_email, out)
    out = PHONE_RE.sub(_sub_phone, out)
    return out


def _scrub_person_property(
    prop_name: str,
    params: dict[str, list[str]],
    raw_value: str,
    *,
    salt: str,
    unique_people: set[str],
    counts: dict[str, int],
) -> str:
    raw_val = raw_value.strip()
    has_mailto = raw_val.lower().startswith("mailto:")
    email = raw_val[7:].strip() if has_mailto else raw_val
    h = _short_hash(email or raw_val, salt=salt)
    unique_people.add(h)
    if prop_name == "ATTENDEE":
        counts["attendee_emails"] += 1
    else:
        counts["organizer_emails"] += 1

    new_params = dict(params)
    if "CN" in new_params:
        new_params["CN"] = [f"Person-{h}"]
    if "X-CN" in new_params:
        new_params["X-CN"] = [f"Person-{h}"]
    if "EMAIL" in new_params:
        new_params["EMAIL"] = [f"person-{h}@redacted.invalid"]
    if "X-ADDRESS" in new_params:
        new_params["X-ADDRESS"] = [f"person-{h}@redacted.invalid"]
    for delegate_key in ("SENT-BY", "DELEGATED-TO", "DELEGATED-FROM"):
        if delegate_key in new_params:
            scrubbed_delegates: list[str] = []
            for dval in new_params[delegate_key]:
                dh = _short_hash(dval, salt=salt)
                unique_people.add(dh)
                scrubbed_delegates.append(f"mailto:delegate-{dh}@redacted.invalid")
            new_params[delegate_key] = scrubbed_delegates
    if "DIR" in new_params:
        new_params["DIR"] = [f"https://directory.redacted.invalid/person-{h}"]

    prefix = "mailto:" if has_mailto else ""
    return f"{prop_name}{_format_params(new_params)}:{prefix}person-{h}@redacted.invalid"


def _format_params(params: dict[str, list[str]]) -> str:
    if not params:
        return ""
    chunks: list[str] = []
    for key, vals in params.items():
        formatted_vals: list[str] = []
        for v in vals:
            if any(ch in v for ch in (":", ";", ",")):
                formatted_vals.append(f'"{v}"')
            else:
                formatted_vals.append(v)
        chunks.append(f"{key}={','.join(formatted_vals)}")
    return ";" + ";".join(chunks)


def sanitize_ics_text(
    text: str,
    *,
    redact_titles: bool = False,
    strip_locations: bool = False,
    salt: str = "timeprism-v1",
) -> tuple[str, dict[str, Any]]:
    """Sanitize raw RFC 5545 .ics content while preserving schedule structure and RRULEs."""
    lines = unfold_ics_lines(text)
    if not any(line.strip().upper() == "BEGIN:VCALENDAR" for line in lines):
        raise ValueError("Input does not contain a valid BEGIN:VCALENDAR block.")

    counts: dict[str, int] = {
        "attendee_emails": 0,
        "organizer_emails": 0,
        "uids_pseudonymized": 0,
        "video_join_urls": 0,
        "query_secrets": 0,
        "passcodes_and_pins": 0,
        "meeting_ids": 0,
        "dial_in_phones": 0,
        "inline_emails": 0,
        "titles_bucketed": 0,
        "descriptions_stripped": 0,
        "locations_redacted": 0,
        "vendor_and_attachments_redacted": 0,
    }
    unique_people: set[str] = set()
    output_lines: list[str] = []

    in_vevent = False
    in_valarm = False

    for raw_line in lines:
        upper = raw_line.strip().upper()
        if upper == "BEGIN:VEVENT":
            in_vevent = True
            in_valarm = False
            output_lines.append(raw_line)
            continue
        if upper == "END:VEVENT":
            in_vevent = False
            in_valarm = False
            output_lines.append(raw_line)
            continue
        if in_vevent and upper == "BEGIN:VALARM":
            in_valarm = True
            output_lines.append(raw_line)
            continue
        if in_vevent and upper == "END:VALARM":
            in_valarm = False
            output_lines.append(raw_line)
            continue

        prop = parse_content_line(raw_line)
        if prop is None:
            output_lines.append(raw_line)
            continue

        # Scrub PII inside VALARM blocks (EMAIL alarms embed ATTENDEE, SUMMARY, DESCRIPTION)
        if in_valarm:
            if prop.name in ("ATTENDEE", "ORGANIZER"):
                output_lines.append(
                    _scrub_person_property(
                        prop.name,
                        prop.params,
                        prop.value,
                        salt=salt,
                        unique_people=unique_people,
                        counts=counts,
                    )
                )
            elif prop.name == "SUMMARY":
                plain = unescape_ics_text(prop.value)
                if redact_titles:
                    counts["titles_bucketed"] += 1
                    output_lines.append(f"{prop.name}{_format_params(prop.params)}:Alarm Reminder")
                else:
                    cleaned = _redact_free_text(plain, counts, salt=salt)
                    output_lines.append(f"{prop.name}{_format_params(prop.params)}:{escape_ics_text(cleaned)}")
            elif prop.name == "DESCRIPTION":
                if redact_titles:
                    counts["descriptions_stripped"] += 1
                    output_lines.append(f"{prop.name}{_format_params(prop.params)}:[STRIPPED_BY_TIMEPRISM]")
                else:
                    plain = unescape_ics_text(prop.value)
                    cleaned = _redact_free_text(plain, counts, salt=salt)
                    output_lines.append(f"{prop.name}{_format_params(prop.params)}:{escape_ics_text(cleaned)}")
            else:
                output_lines.append(raw_line)
            continue

        if not in_vevent:
            if prop.name == "X-WR-CALNAME":
                if redact_titles:
                    output_lines.append("X-WR-CALNAME:Sanitized Calendar")
                else:
                    plain = unescape_ics_text(prop.value)
                    cleaned = _redact_free_text(plain, counts, salt=salt)
                    output_lines.append(f"X-WR-CALNAME:{escape_ics_text(cleaned)}")
            elif prop.name == "X-WR-CALDESC":
                if redact_titles:
                    counts["descriptions_stripped"] += 1
                    output_lines.append("X-WR-CALDESC:[STRIPPED_BY_TIMEPRISM]")
                else:
                    plain = unescape_ics_text(prop.value)
                    cleaned = _redact_free_text(plain, counts, salt=salt)
                    output_lines.append(f"X-WR-CALDESC:{escape_ics_text(cleaned)}")
            else:
                output_lines.append(raw_line)
            continue

        if prop.name in ("UID", "RELATED-TO"):
            uid_h = hashlib.sha256(f"{salt}:uid:{prop.value.strip()}".encode("utf-8")).hexdigest()[:12]
            counts["uids_pseudonymized"] += 1
            output_lines.append(f"{prop.name}{_format_params(prop.params)}:event-{uid_h}@redacted.invalid")
            continue

        if prop.name in ("ATTENDEE", "ORGANIZER", "X-MS-OLK-SENDER"):
            output_lines.append(
                _scrub_person_property(
                    prop.name,
                    prop.params,
                    prop.value,
                    salt=salt,
                    unique_people=unique_people,
                    counts=counts,
                )
            )
            continue

        if prop.name == "SUMMARY":
            plain = unescape_ics_text(prop.value)
            if redact_titles:
                bucket = classify_title_bucket(plain)
                counts["titles_bucketed"] += 1
                new_val = escape_ics_text(bucket)
            else:
                cleaned = _redact_free_text(plain, counts, salt=salt)
                new_val = escape_ics_text(cleaned)
            output_lines.append(f"{prop.name}{_format_params(prop.params)}:{new_val}")
            continue

        if prop.name in ("DESCRIPTION", "X-ALT-DESC", "COMMENT", "CONTACT"):
            if redact_titles:
                counts["descriptions_stripped"] += 1
                new_params = dict(prop.params)
                if prop.name == "X-ALT-DESC" and "FMTTYPE" in new_params:
                    new_params["FMTTYPE"] = ["text/plain"]
                output_lines.append(f"{prop.name}{_format_params(new_params)}:[STRIPPED_BY_TIMEPRISM]")
            else:
                plain = unescape_ics_text(prop.value)
                cleaned = _redact_free_text(plain, counts, salt=salt)
                output_lines.append(f"{prop.name}{_format_params(prop.params)}:{escape_ics_text(cleaned)}")
            continue

        if prop.name == "LOCATION":
            plain = unescape_ics_text(prop.value)
            if strip_locations:
                counts["locations_redacted"] += 1
                output_lines.append(f"{prop.name}{_format_params(prop.params)}:[LOCATION_REDACTED]")
            else:
                cleaned = _redact_free_text(plain, counts, salt=salt)
                if cleaned != plain:
                    counts["locations_redacted"] += 1
                output_lines.append(f"{prop.name}{_format_params(prop.params)}:{escape_ics_text(cleaned)}")
            continue

        if prop.name == "GEO":
            if strip_locations:
                counts["locations_redacted"] += 1
                output_lines.append("GEO:0.0;0.0")
            else:
                output_lines.append(raw_line)
            continue

        if prop.name == "X-APPLE-STRUCTURED-LOCATION":
            new_params = dict(prop.params)
            if strip_locations:
                counts["locations_redacted"] += 1
                if "X-ADDRESS" in new_params:
                    new_params["X-ADDRESS"] = ["[LOCATION_REDACTED]"]
                if "X-TITLE" in new_params:
                    new_params["X-TITLE"] = ["[LOCATION_REDACTED]"]
                output_lines.append(f"{prop.name}{_format_params(new_params)}:geo:0.0,0.0")
            else:
                for pkey in ("X-ADDRESS", "X-TITLE"):
                    if pkey in new_params:
                        new_params[pkey] = [_redact_free_text(v, counts, salt=salt) for v in new_params[pkey]]
                cleaned_val = _redact_free_text(prop.value, counts, salt=salt)
                output_lines.append(f"{prop.name}{_format_params(new_params)}:{cleaned_val}")
            continue

        if prop.name in (
            "URL",
            "X-GOOGLE-CONFERENCE",
            "CONFERENCE",
            "X-MICROSOFT-SKYPETEAMSMEETINGURL",
            "X-MICROSOFT-ONLINE-MEETING-INFO",
            "X-MICROSOFT-SKYPETEAMSPROPERTIES",
        ):
            counts["video_join_urls"] += 1
            h = _short_hash(prop.value, salt=salt)
            output_lines.append(f"{prop.name}{_format_params(prop.params)}:[MEETING_LINK_REDACTED:{h}]")
            continue

        if prop.name == "ATTACH":
            counts["vendor_and_attachments_redacted"] += 1
            h = _short_hash(prop.value, salt=salt)
            new_params = dict(prop.params)
            for fname_key in ("FILENAME", "X-FILENAME"):
                if fname_key in new_params:
                    new_params[fname_key] = [f"attachment-{h}.redacted"]
            output_lines.append(f"{prop.name}{_format_params(new_params)}:[ATTACHMENT_REDACTED:{h}]")
            continue

        output_lines.append(raw_line)

    folded = [fold_ics_line(line) for line in output_lines]
    sanitized_text = "\r\n".join(folded) + "\r\n"

    total_redactions = sum(counts.values())
    manifest = {
        "input_sha256": hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()[:16],
        "output_sha256": hashlib.sha256(sanitized_text.encode("utf-8")).hexdigest()[:16],
        "redact_titles": redact_titles,
        "strip_locations": strip_locations,
        "unique_people_pseudonymized": len(unique_people),
        "total_redactions": total_redactions,
        "counts": counts,
    }
    return sanitized_text, manifest
