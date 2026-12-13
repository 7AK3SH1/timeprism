# TimePrism -- Offline Calendar (.ics) Focus-Fragmentation X-Ray & Focus-Shield Studio

![TimePrism Hero Showcase](docs/showcase/hero_banner.png)

**TimePrism** is a zero-dependency Python 3.9+ utility and AI coding-agent skill that turns standard RFC 5545 `.ics` and `.ics.gz` calendar exports (Google Calendar, Outlook, Apple Calendar, Proton, Fastmail) into an offline schedule forensics audit, privacy sanitizer, and actionable Focus-Shield defense kit:

1. **Maker-Schedule Focus Fragmentation & Swiss-Cheese X-Ray**: Separates true uninterrupted deep-work blocks (`>= 90m`) from shattered sub-60m micro-gaps and post-meeting context-switch cognitive tax, proving exactly where a workweek dissolves.
2. **16-Rule Schedule & Burnout Forensics (`TP001`--`TP016`)**: Scores Focus Integrity (45%), Schedule Hygiene (30%), and Boundary Health (25%) out of 100 to surface Swiss-cheese days, excessive meeting load, double-bookings, zombie recurring series, mega-meetings, agenda-less group invites, back-to-back marathon chains, chronic lunch erasure, after-hours/weekend spill, impossible venue transits, and exposed passcodes.
3. **Importable Focus-Shield Calendar Generator (`reclaim`)**: Synthesizes a conflict-free RFC 5545 `.ics` calendar of protected Deep-Work Holds (`90m`--`180m`), Lunch Shields (`45m`), and post-marathon Recovery Buffers (`15m`) ready to import directly back into Google Calendar, Outlook, or Apple Calendar.
4. **Deterministic Offline Privacy Sanitizer (`sanitize`)**: Pseudonymizes organizer/attendee emails, `CN` names, and corporate `UID` domains with stable SHA-256 hashes while scrubbing Zoom/Meet/Teams join links, passcodes, PINs, meeting IDs, and dial-in numbers before sharing calendars or feeding traces to AI tools.
5. **Policy-Impact Diff & Cross-Timezone Non-Fragmenting Slot Finder (`diff`, `find-slots`)**: Measures whether policies like No-Meeting Wednesday actually reclaimed focus or merely crammed adjacent days (with CI exit code `2` gating), and ranks conflict-free multi-calendar meeting slots across timezones without slicing Maker blocks in half.
6. **Interactive Offline HTML5 + SVG Studio & Embeddable SVGs**: Generates a single-file zero-CDN Light/Dark Calendar X-Ray Studio, Policy Diff Studio, standalone `7x24` Circadian Heatmap SVG, Focus Scorecard SVG, CSV cost ledger, and executive Markdown briefs.

---

## Visual Showcase

| Calendar X-Ray Studio & 7x24 Circadian Heatmap | 16-Rule Forensics & Recurring Cost Audit |
| :---: | :---: |
| ![Calendar X-Ray Studio](docs/showcase/01_xray_studio_overview.png) | ![16-Rule Diagnostics and Cost Audit](docs/showcase/02_diagnostics_cost_audit.png) |

| Policy & Period Diff Studio | Focus-Shield Plan & Dark Theme |
| :---: | :---: |
| ![Policy Diff Studio](docs/showcase/03_policy_diff_studio.png) | ![Focus Shield Reclaim in Dark Theme](docs/showcase/04_focus_shield_reclaim.png) |

| Standalone Embeddable SVG Scorecard & Circadian Heatmap |
| :---: |
| ![Standalone SVG Scorecard and Heatmap](docs/showcase/05_svg_scorecard_heatmap.png) |

---

## Why Individuals, Teams & AI Agents Use TimePrism

- **100% Local Privacy**: Never upload personal or corporate calendars containing coworker emails, confidential meeting titles, or Zoom passcodes to third-party web dashboards.
- **Zero External Dependencies**: Pure Python 3.9+ standard library (`pip install` not required). Handles `VTIMEZONE`, Windows Outlook TZIDs, IANA timezones, DST shifts, `RRULE` recurrences (`BYSETPOS`, `WKST`, `BYDAY`+`BYMONTHDAY`), `RDATE`, `EXDATE`, and `RECURRENCE-ID` overrides out of the box.
- **Tangible Schedule Defense**: Goes beyond passive charts by outputting an importable `focus_shield.ics` that immediately blocks off surviving deep-work windows, midday lunch breaks, and decompression buffers.

---

## Quick Start

### 1. Audit a Calendar & Build the Interactive HTML Studio

```bash
python scripts/timeprism.py audit examples/fragmented_burnout_week.ics \
  --with-shield-preview \
  --html out/xray_studio.html \
  --md out/audit.md \
  --csv out/series_cost.csv \
  --scorecard-svg out/scorecard.svg \
  --heatmap-svg out/heatmap.svg
```

Audit multiple calendars together (for example `work.ics personal.ics`) to surface hidden cross-calendar conflicts automatically.

### 2. Generate an Importable Focus-Shield Calendar

```bash
python scripts/timeprism.py reclaim examples/fragmented_burnout_week.ics \
  -o out/focus_shield.ics \
  --prefer morning \
  --target-deep-hours 3.0 \
  --md out/shield_plan.md
```

Import `out/focus_shield.ics` straight into Google Calendar, Outlook, or Apple Calendar.

### 3. Sanitize a Calendar Before Sharing Externally

```bash
python scripts/timeprism.py sanitize examples/fragmented_burnout_week.ics \
  -o out/clean_calendar.ics \
  --redact-titles \
  --strip-locations
```

### 4. Compare Two Periods or Policies (With Exit-Code Gating)

```bash
python scripts/timeprism.py diff \
  examples/healthy_maker_week.ics \
  examples/fragmented_burnout_week.ics \
  --before-label "Q1 Maker Baseline" \
  --after-label "Q2 Post-Reorg" \
  --html out/policy_diff.html \
  --md out/policy_diff.md \
  --fail-on-regression
```

Exit codes: `0` = PASS/WARN, `1` = input error, `2` = focus or regression gate failed.

### 5. Find Non-Fragmenting Cross-Timezone Meeting Windows

```bash
python scripts/timeprism.py find-slots \
  examples/healthy_maker_week.ics \
  examples/teammate_paris_week.ics \
  --duration 45 \
  --top 5
```

### 6. Export All Artifacts in One Command

```bash
python scripts/timeprism.py export examples/fragmented_burnout_week.ics \
  -o out/bundle \
  --formats all
```

---

## Install as an AI Coding Agent Skill

### Windows (PowerShell)

```powershell
.\install.ps1 -Target antigravity   # or: claude, codex, cursor
```

### macOS / Linux

```bash
./install.sh antigravity            # or: claude, codex, cursor
```

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```

---

## Repository Layout

```text
timeprism/
├── SKILL.md                             # AI agent skill instructions
├── scripts/
│   ├── timeprism.py                     # Unified CLI (audit, sanitize, reclaim, diff, find-slots, export)
│   ├── ics_parser.py                    # Hardened RFC 5545 / .ics.gz parser, RRULE expander & writer
│   ├── sanitizer.py                     # Offline PII, email, UID, passcode & join-URL redactor
│   ├── analyzer.py                      # 16-rule forensics engine (TP001-TP016), fragmentation & cost math
│   ├── reclaim.py                       # Non-overlapping Focus-Shield .ics optimizer
│   ├── differ.py                        # Policy-impact differ & cross-timezone non-fragmenting slot finder
│   ├── html_report.py                   # Self-contained HTML5 + SVG X-Ray & Diff Studios (safe DOM)
│   ├── svg_charts.py                    # Standalone embeddable SVG Focus Scorecard & 7x24 Heatmap
│   ├── exporters.py                     # Executive Markdown briefs & RFC 4180 CSV cost tables
│   └── models.py                        # Typed dataclasses
├── references/
│   └── schedule_forensics_guide.md      # Complete 16-rule catalog, math formulas & redaction specs
├── examples/
│   ├── generate_fixtures.py             # Deterministic synthetic fixture generator
│   ├── healthy_maker_week.ics           # Healthy Maker baseline calendar (PASS)
│   ├── fragmented_burnout_week.ics      # Fragmented burnout calendar triggering TP001-TP016 (FAIL)
│   └── teammate_paris_week.ics          # Cross-timezone Europe/Paris collaborator calendar
└── tests/
    └── test_timeprism.py                # Comprehensive unittest, edge-case & security suite
```

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
