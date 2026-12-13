---
name: timeprism
description: >-
  Offline RFC 5545 calendar (.ics / .ics.gz) focus-fragmentation X-ray, meeting-cost auditor,
  privacy sanitizer, policy-impact differ, cross-timezone non-fragmenting slot finder, and
  importable Focus-Shield .ics generator. Use whenever a user provides one or more .ics calendar
  exports (Google Calendar, Outlook, Apple Calendar, Proton) to diagnose deep-work fragmentation,
  back-to-back marathons, burnout/after-hours spill, zombie recurring meetings, annualized meeting
  costs, cross-calendar conflicts, strip PII/passcodes before sharing, or generate protected
  deep-work/lunch/recovery calendar holds. Pure Python 3.9+ stdlib, zero pip installs.
---

# TimePrism -- Offline Calendar (.ics) Focus-Fragmentation X-Ray & Focus-Shield Studio

Diagnose what a calendar is actually doing to deep work, cognitive bandwidth, and team budget locally -- without uploading private schedules, attendee rosters, or meeting passcodes to cloud SaaS tools or flooding LLM context with raw `.ics` files. Every command runs 100% offline using only the Python 3.9+ standard library.

## Core Privacy Rule (Read First)

NEVER paste raw `.ics` files, attendee email lists, or meeting passcodes directly into summaries or external chats. Raw exports from Google Calendar, Outlook, and Apple Calendar embed coworker emails, dial-in PINs, and private conference join URLs. Always run `scripts/timeprism.py` locally first (or run `sanitize` before sharing any `.ics` file).

## When To Use Each Command

| Goal | Command |
| :--- | :--- |
| Audit deep-work fragmentation, switch tax, burnout boundaries, meeting burn & build interactive HTML X-Ray Studio | `python scripts/timeprism.py audit <cal.ics> [cal2.ics ...] --html studio.html --md audit.md --scorecard-svg score.svg --heatmap-svg heat.svg` |
| Strip attendee emails, join links, passcodes, PINs, phones & optionally bucket titles before sharing | `python scripts/timeprism.py sanitize <cal.ics> -o clean.ics [--redact-titles] [--strip-locations]` |
| Synthesize an importable `.ics` Focus-Shield calendar (deep-work holds, lunch shields, post-marathon buffers) | `python scripts/timeprism.py reclaim <cal.ics> -o focus_shield.ics --prefer morning --target-deep-hours 3.0` |
| Compare two periods or policies (e.g., before vs after No-Meeting Wednesday) with exit-code gating (`0` PASS / `2` FAIL) | `python scripts/timeprism.py diff <before.ics> <after.ics> --html diff.html --md diff.md --fail-on-regression` |
| Find conflict-free cross-timezone meeting slots that avoid slicing deep-work blocks in half | `python scripts/timeprism.py find-slots <cal1.ics> <cal2.ics> --duration 45 --top 5` |
| Export full bundle (HTML Studio, JSON, Markdown, CSV cost table, SVGs, sanitized `.ics`, Focus-Shield `.ics`) | `python scripts/timeprism.py export <cal.ics> -o out_dir --formats all` |

## Standard Agent Workflow

1. **Audit offline first**: Run `audit` with `--html`, `--md`, and optional `--scorecard-svg` / `--heatmap-svg` (add `--with-shield-preview` to include Focus-Shield projections inside the HTML Studio). Inspect only the concise JSON printed to stdout or the generated Markdown brief, never the raw `.ics`.
2. **Cite concrete diagnostics**: Reference exact rule IDs (`TP001`--`TP016`), the `0--100` composite Focus Health Score (`PASS` / `WARN` / `FAIL`), pillar scores (Focus 45%, Hygiene 30%, Boundary 25%), Fragmentation Index, surviving deep-work hours vs shattered micro-gaps and switch tax, and top recurring series by annualized cost.
3. **Deliver an actionable schedule defense**: Offer `reclaim` to generate an importable `focus_shield.ics` defending deep-work stretches, lunch breaks, and post-marathon recovery buffers; offer `sanitize` before sharing any `.ics` externally.
4. **Measure policy changes & schedule fairly**: Use `diff --fail-on-regression` to verify whether schedule policies actually reclaimed focus or merely compressed meetings onto adjacent days; use `find-slots` when coordinating across calendars or timezones.

## Key CLI Flags & Exit Codes

- Shared audit options: `--tz <IANA|Windows|AUTO>`, `--from YYYY-MM-DD`, `--to YYYY-MM-DD`, `--work-start 09:00`, `--work-end 18:00`, `--lunch-start 12:00`, `--lunch-end 13:30`, `--workdays Mon,Tue,Wed,Thu,Fri`, `--hourly-rate 85`, `--currency USD`, `--owner-email <email>`.
- `audit`: `--html`, `--json`, `--md`, `--csv`, `--scorecard-svg`, `--heatmap-svg`, `--with-shield-preview`, `--fail-on-gate` (exit `2` on `FAIL`; add `--strict` to also exit `2` on `WARN`).
- `sanitize`: `-o <clean.ics>`, `--redact-titles`, `--strip-locations`, `--salt <str>`.
- `reclaim`: `-o <shield.ics>`, `--prefer morning|afternoon|balanced`, `--target-deep-hours <float>`, `--no-lunch`, `--no-buffers`, `--dry-run`, `--html`, `--md`, `--json`.
- `diff`: `--before-label`, `--after-label`, `--max-meeting-load-delta <pct>`, `--min-score-delta <pts>`, `--max-deep-loss <hrs>`, `--fail-on-regression`.
- `find-slots`: `--tzs <tz1,tz2,...>`, `--duration <min>`, `--top <k>`, `--allow-focus-holds`, `--json`.
- **Exit codes**: `0` = success/pass, `1` = invalid input/file error, `2` = focus or regression policy gate failed.

## Reference Documentation

See `references/schedule_forensics_guide.md` for the complete 16-rule catalog (`TP001`--`TP016`), Maker-Schedule fragmentation math, scoring formula, redaction guarantees, and Focus-Shield synthesis rules.
