# Contributing

## Spec-kit flow (every feature)

1. `/speckit-constitution` — only when amending principles (owner approval for I, III, IV).
2. `/speckit-specify` — create `specs/NNN-short-name/spec.md` (user stories, FRs, SCs).
3. `/speckit-clarify` — resolve `[NEEDS CLARIFICATION]` items with the owner.
4. `/speckit-plan` — `plan.md` with Technical Context and Constitution Check (all 7 principles).
5. `/speckit-tasks` — `tasks.md`, test tasks first.
6. `/speckit-analyze` — cross-artifact consistency check.
7. `/speckit-implement` — playbooks, schema, tests.

## Rules

- Branch name `NNN-short-name` (matches the spec directory).
- Every PR links a GitHub issue **and** a spec (`specs/NNN-.../spec.md`). Use the PR template.
- Tests first: add/extend `tests/acceptance/NNN-*.md` and fixtures before the playbook change.
- `python3 tests/check_repo.py` must pass locally and in CI.
- Claude Code review is required on every PR.
- PRs labelled `safety-critical` (locks, propane, water, windows, any valve/actuator) need explicit owner approval
  and recorded safety-drill results.
- No secrets or real network/guest data — placeholders and `gsm://` aliases only (see `config/credentials.example.md`).
- Never force-push shared branches. Keep CI lightweight (no heavy/multi-arch build jobs).

## Issues & wiki

- Issues: one per user story (`use-case/<short>`, `mvp`, `safety-critical`, milestone M0–M5). Templates in
  `.github/ISSUE_TEMPLATE/`.
- Wiki: [github.com/noetl/iot/wiki](https://github.com/noetl/iot/wiki). `wiki-seed/` in this repo is the source copy; edit it via PR, and it is pushed to `noetl/iot.wiki.git` separately. Until the wiki's first page is created in the web UI ([wiki/_new](https://github.com/noetl/iot/wiki/_new)), the wiki git repo does not exist.
