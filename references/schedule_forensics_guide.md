# TimePrism Schedule Forensics & Focus-Reclaim Reference Guide

Complete deterministic specification for TimePrism v1.0.0: 16 forensics rules (`TP001`--`TP016`), Maker-Schedule fragmentation math, 3-pillar scoring model, privacy sanitization guarantees, and Focus-Shield synthesis.

---

## 1. Composite Focus Health Score (0--100)

TimePrism scores every audited calendar window across three weighted pillars:

| Pillar | Weight | Starting Score | Rules |
| :--- | :---: | :---: | :--- |
| **Focus Integrity** | 45% | 100 | `TP001`--`TP005` |
| **Schedule Hygiene** | 30% | 100 | `TP006`--`TP011` |
| **Boundary Health** | 25% | 100 | `TP012`--`TP016` |

```text
composite_score = 0.45 * focus_score + 0.30 * hygiene_score + 0.25 * boundary_score
```

- **`PASS` / `HEALTHY`**: `composite_score >= 80.0`
- **`WARN` / `STRAINED`**: `60.0 <= composite_score < 80.0`
- **`FAIL` / `FRAGMENTED`**: `composite_score < 60.0`

---

## 2. Work-Capacity Segmentation & Fragmentation Math

For every configured workday across `[work_start, work_end]` (default `09:00`--`18:00`):

1. Blocking timed meetings (`OPAQUE`, non-cancelled, non-declined, non-focus-hold) are merged into exact busy intervals; overlapping spans are marked `CONFLICT`.
2. Every open gap immediately following a meeting allocates up to `switch_tax_min` (default `15m`) as **Context-Switch Cognitive Tax** (`SWITCH_TAX`).
3. Remaining usable gap duration `u`:
   - `u >= deep_block_min` (default `90m`): **Surviving Deep Work** (`DEEP_WORK`).
   - `0 < u < dead_gap_max_min` (default `60m`): **Shattered Dead Gap** (`DEAD_GAP`).
   - `dead_gap_max_min <= u < deep_block_min`: **Shallow Open** (`SHALLOW_OPEN`).
4. **Conservation Invariant**:
   `deep_work_hours + in_work_meeting_hours + switch_tax_hours + dead_gap_hours + shallow_open_hours == work_capacity_hours`.
5. **Fragmentation Index (0--100)**:
   ```text
   shattered_share = min(1.0, (dead_gap_hours + switch_tax_hours) / max(0.01, work_capacity_hours - in_work_meeting_hours))
   fragmentation_index = (0.60 * shattered_share + 0.40 * (meeting_load_pct / 100.0)) * 100.0
   ```

---

## 3. Complete 16-Rule Diagnostics Catalog (`TP001`--`TP016`)

### Focus Integrity (`TP001`--`TP005`)

| Rule | Name | Trigger Threshold | Severity & Penalty |
| :--- | :--- | :--- | :--- |
| `TP001` | Swiss-Cheese Workday Fragmentation | `>= 40%` of workdays lack two `>= 90m` deep-work blocks while carrying dead gaps (`>= 45m`) or heavy meetings (`>= 4h`) | Medium (`-14`) / High at `>= 65%` (`-24`) |
| `TP002` | Excessive Meeting Load | Total meeting hours `>= 45%` of work capacity | Medium (`-14`) / High at `>= 60%` (`-24`) |
| `TP003` | High Context-Switch Cognitive Tax | Post-meeting recovery tax `>= 10%` of work capacity | Medium (`-10`) / High at `>= 16%` (`-18`) |
| `TP004` | No Uninterrupted Half-Day Focus Window | Zero workdays in a 5+ workday window preserve a `>= 180m` continuous deep-work stretch | High (`-18`) |
| `TP005` | Recurring Meeting Structural Lock-In | Repeating series pre-commit `>= 30%` of total work capacity | Medium (`-10`) / High at `>= 45%` (`-16`) |

### Schedule Hygiene (`TP006`--`TP011`)

| Rule | Name | Trigger Threshold | Severity & Penalty |
| :--- | :--- | :--- | :--- |
| `TP006` | Double-Booked Schedule Conflicts | Any two active `OPAQUE` timed meetings overlap (single or merged calendars) | Medium (`-14`..`-18`) / High at `>= 3` pairs (up to `-28`) |
| `TP007` | Zombie Recurring Series | Recurring series (`>= 3` instances, `>= 4` participants) with `>= 35%` declined/unanswered RSVPs or missing agenda | Medium (`-16`) / High at `>= 2` series (up to `-24`) |
| `TP008` | Over-Invited Mega-Meetings | Any meeting occurrence with `>= 8` active participants | Medium (`-9`) / High at `>= 12` (`-16`) |
| `TP009` | Agenda-Less Group Meetings | Group meetings (`>= 3` participants) with `< 25` non-boilerplate characters in `DESCRIPTION` | Low (`-7`) / Medium at `>= 40%` ratio (`-14`) |
| `TP010` | Unanswered or Tentative Invites | Active meetings in `TENTATIVE` or `NEEDS-ACTION` state | Low (`-5`) / Medium at `>= 4` (`-10`) |
| `TP011` | Impossible Physical Transit | Two consecutive physical-venue meetings (`<= 15m` gap) at distinct non-virtual locations | Medium (`-12`) |

### Boundary & Burnout Health (`TP012`--`TP016`)

| Rule | Name | Trigger Threshold | Severity & Penalty |
| :--- | :--- | :--- | :--- |
| `TP012` | Back-to-Back Marathon Chains | `>= 3` consecutive meetings (`<= 5m` gap) totaling `>= 120m` without a bio-break | Medium (`-18`) / High at `>= 3` chains (up to `-28`) |
| `TP013` | After-Hours & Early-Morning Intrusion | `>= 1.0h` of workday meetings outside `[work_start, work_end]` | Medium (`-12`) / High at `>= 3.0h` (`-22`) |
| `TP014` | Weekend Work Encroachment | Any timed meeting scheduled on non-workdays | Medium (`-11`) / High at `>= 2.0h` (`-20`) |
| `TP015` | Chronic Lunch-Hour Erasure | `< 30m` continuous free break inside `[lunch_start, lunch_end]` on `>= 2` workdays (scaled by weeks) | Medium (`-10`) / High (`-18`) |
| `TP016` | Sensitive Passcodes, Join Links & PII | Raw conference join URLs, passcodes, PINs, meeting IDs, dial-in phones, or inline emails present | Low (`-6`) / Medium at `>= 3` events (`-12`) |

---

## 4. Sanitization Guarantees (`sanitize`)

`scripts/sanitizer.py` preserves valid RFC 5545 syntax (`VTIMEZONE`, `RRULE`, `EXDATE`, `DTSTART`, `DTEND`, `STATUS`, `TRANSP`, `PARTSTAT`, 75-octet folding) while deterministically scrubbing:

- `ATTENDEE`, `ORGANIZER`, and `X-MS-OLK-SENDER` addresses (plus `CN`, `EMAIL`, `SENT-BY`, `DELEGATED-TO`, `DELEGATED-FROM`, `DIR` parameters and `VALARM` recipients) -> `person-<8-char-sha256>@redacted.invalid` and `CN=Person-<hash>` (preserving recurring participant graphs without exposing real identities).
- Video conference join URLs (Zoom, ZoomGov, Google Meet, Jitsi, Microsoft Teams, Webex, Whereby, GoToMeeting, BlueJeans, Chime, Slack Huddles, RingCentral) and Outlook/Teams properties (`X-MICROSOFT-SKYPETEAMSMEETINGURL`, `X-MICROSOFT-ONLINE-MEETING-INFO`, `X-GOOGLE-CONFERENCE`, `CONFERENCE`, `ATTACH`) -> `[MEETING_LINK_REDACTED:<hash>]` / `[ATTACHMENT_REDACTED:<hash>]`.
- Query secret parameters (`pwd`, `passcode`, `pin`, `token`, `auth`, `sig`, `secret`), passcode lines (including Outlook HTML `X-ALT-DESC`), meeting IDs, international/US dial-in phone numbers, and inline emails inside `SUMMARY`, `DESCRIPTION`, `X-ALT-DESC`, `COMMENT`, `CONTACT`, `LOCATION`, `X-WR-CALDESC`, and `VALARM`.
- Optional `--strip-locations` redacts `LOCATION`, `GEO`, and Apple `X-APPLE-STRUCTURED-LOCATION` (`X-ADDRESS`, `X-TITLE`, coordinates).
- Optional `--redact-titles` replaces every `SUMMARY` with a deterministic work category (`Focus Block`, `1:1 Sync`, `Standup / Ceremony`, `Review / Planning`, `External / Client`, `Interview / Recruiting`, `All-Hands / Org`, `General Meeting`) and strips `DESCRIPTION`, `X-ALT-DESC`, `COMMENT`, `CONTACT`, and `X-WR-CALDESC` to `[STRIPPED_BY_TIMEPRISM]`.

---

## 5. Focus-Shield Synthesis (`reclaim`)

For every workday in the audited window, `scripts/reclaim.py` synthesizes a non-overlapping RFC 5545 `.ics` calendar containing:

1. **Lunch Shields (45m)**: Placed inside `[lunch_start, lunch_end]` whenever lunch is still salvageable.
2. **Deep-Work Shields (90m--180m)**: Placed on 15-minute boundaries inside surviving `DEEP_WORK` windows according to `--prefer morning | afternoon | balanced`, up to `--target-deep-hours` per day.
3. **Recovery Buffers (15m)**: Placed immediately after any continuous meeting block of `>= 90m` when open space permits.

Generated shield blocks never overlap existing meetings, existing focus/lunch holds, all-day `OPAQUE` out-of-office days, or each other, emit `X-MICROSOFT-CDO-BUSYSTATUS:BUSY`, and import directly into Google Calendar, Outlook, and Apple Calendar.
