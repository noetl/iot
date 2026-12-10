# Agent instructions (noetl/iot)

- **Spec first.** Read `.specify/memory/constitution.md` and the relevant `specs/NNN-*/spec.md` before changing
  anything. No implementation without a spec and acceptance tests (`tests/acceptance/`).
- **No secrets or real network data.** No passwords, tokens, lock codes, Wi-Fi keys, camera URLs, real IPs/MACs/
  SSIDs, addresses or guest PII. Use placeholders (`<LOCK_FRONT_DOOR_ID>`, `192.0.2.x`, `10.0.X.Y`,
  `aa:bb:cc:00:00:01`) and `gsm://<GCP_PROJECT>/<secret>` credential aliases.
- **Safety rules.** Never write automation that re-opens gas or water after a safety shutoff, disables a safety
  interlock, unlocks doors from the concierge, or places cameras/audio in guest rooms. Safety shutoffs must also
  work without NoETL (HA-local / hardware). Mark unverified vendor/NoETL details DRAFT or `[NEEDS CLARIFICATION]`.
- **Check before you finish:** `python3 tests/check_repo.py` must print `OK`.
- **Git:** branch `NNN-short-name`; never force-push; PRs link an issue + spec.
- **CI stays lightweight** (lint/schema checks only). No heavy, multi-arch or release builds in Actions.
