---
name: Feature / user story
about: Track implementation of a spec user story
title: "[NNN] <user story title>"
labels: ["use-case/<short>"]
---

**Spec**: `specs/NNN-short-name/spec.md` — User Story N (Priority Pn)
**Milestone**: M0–M5

## Goal
<!-- One sentence from the user story. -->

## Acceptance
- [ ] Test cases in `tests/acceptance/NNN-*.md` (TC-NNN-xx) written first
- [ ] Fixtures in `tests/fixtures/events/` (placeholders only)
- [ ] Playbook(s) / schema changes
- [ ] `python3 tests/check_repo.py` passes

## Constitution check
- [ ] Safety-first impact considered (if yes → also label `safety-critical`)
- [ ] Works locally with internet down (or degraded mode documented)
- [ ] Guest privacy / minimal PII
- [ ] Secrets via `gsm://` aliases only
- [ ] Events + actions logged with correlation id
