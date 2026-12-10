# Testing

Strategy: [tests/README.md](https://github.com/noetl/iot/blob/main/tests/README.md).

| Level | Purpose |
|-------|---------|
| L0 `tests/check_repo.py` | YAML/playbook shape, spec sections, secret & real-data scan (CI) |
| L1 Playbook unit | `noetl run <playbook> --runtime local --set ...` with fixtures from `tests/fixtures/events/` |
| L2 Integration | NATS + HA test instance + Postgres on a staging edge box |
| L3 Acceptance | `tests/acceptance/NNN-*.md` (TC-NNN-xx ↔ spec scenario/FR) |
| L4 Safety drills | Sensor offline, internet down, NATS down, false positive, valve stuck, power loss |

Safety-critical features (003, 005, 006, 007) cannot be enabled until their drills are recorded with a pass.
On-site drills involving real gas or water valves are run only with the owner present.
