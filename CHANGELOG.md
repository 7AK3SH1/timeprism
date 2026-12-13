# Changelog

## [1.0.0] - 2026-12-13

### Added
- Hardened offline RFC 5545 `.ics` and `.ics.gz` parser with `VTIMEZONE` offset extraction, automatic Outlook/Apple TZID inference, Windows/IANA TZID resolution, full `RRULE` recurrence expansion (`DAILY`, `WEEKLY`, `MONTHLY`, `YEARLY`, ordinal `BYDAY`, `BYMONTHDAY`, `BYMONTH`, `BYSETPOS`, `WKST`, `COUNT`, `UNTIL`), `RDATE`, `EXDATE`, and `RECURRENCE-ID` override handling.
- 16-rule deterministic schedule and burnout forensics engine (`TP001`--`TP016`) scoring Focus Integrity (45%), Schedule Hygiene (30%), and Boundary Health (25%) out of 100.
- Maker-Schedule Swiss-Cheese fragmentation engine quantifying uninterrupted deep-work blocks (`>= 90m`), shattered micro-gaps (`< 60m`), context-switch cognitive tax, and annualized recurring meeting burn.
- Privacy-preserving `.ics` sanitizer stripping attendee/organizer addresses, delegate parameters, `VALARM` PII, Outlook `X-ALT-DESC` / Teams URLs, Apple `X-APPLE-STRUCTURED-LOCATION` / `GEO`, attachments, meeting passcodes, PINs, international dial-in numbers, and join URLs with salted deterministic SHA-256 pseudonyms and optional topic bucketing.
- Automated Focus-Shield `.ics` generator (`reclaim`) synthesizing importable deep-work holds, lunch shields, and post-marathon recovery buffers respecting existing holds, all-day `OPAQUE` out-of-office days, and custom `VTIMEZONE` offsets.
- Period-over-period policy-impact differ (`diff`) with workweek-normalized weekly economics and CI exit-code gating (`0` PASS / `2` FAIL), plus multi-calendar non-fragmenting slot recommender (`find-slots`).
- Self-contained offline HTML5 + SVG Calendar X-Ray Studio and Policy Diff Studio with safe DOM construction, Light/Dark editorial theme, 360px mobile responsiveness, CSV formula-injection protection, and standalone embeddable SVG Circadian Heatmap and Focus Scorecard charts.
