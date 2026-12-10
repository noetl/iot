# Spec-Kit Workflow

Requirements are tracked with [github/spec-kit](https://github.com/github/spec-kit); development in GitHub Issues.

1. `/speckit-constitution` — principles (amend only with owner approval for safety/privacy/secrets)
2. `/speckit-specify` — `specs/NNN-short-name/spec.md`
3. `/speckit-clarify` — resolve `[NEEDS CLARIFICATION]`
4. `/speckit-plan` — `plan.md` + Constitution Check
5. `/speckit-tasks` — `tasks.md` (tests first)
6. `/speckit-analyze` — consistency across spec/plan/tasks
7. `/speckit-implement` — playbooks, schema, tests

Then: one GitHub issue per user story → branch `NNN-short-name` → PR linking issue + spec →
`tests/check_repo.py` green → Claude Code review → owner approval if `safety-critical` → merge.
