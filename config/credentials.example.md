# Credential aliases (no values here — ever)

Secrets live in Google Secret Manager and are referenced by NoETL credential aliases (Constitution IV).
Register locally with `noetl credential set <alias> ...` or env `NOETL_CREDENTIAL_<ALIAS>=gsm://...`.

| Alias | Reference | Used by | Scope / notes |
|-------|-----------|---------|---------------|
| `pg_iot` | `gsm://<GCP_PROJECT>/iot-pg-iot` | all playbooks | Postgres role limited to schema `iot` |
| `ha_token` | `gsm://<GCP_PROJECT>/iot-ha-token` | safety, hvac, health, concierge escalate | HA long-lived token of a dedicated non-admin user |
| `nats_iot` | `gsm://<GCP_PROJECT>/iot-nats-iot` | subscriptions | NATS user scoped to `iot.events.>` / `iot.cmd.>` |
| `mrcool_api` | `gsm://<GCP_PROJECT>/iot-mrcool-api` | spec 002 | DRAFT: only if cloud path is used |
| `lock_api` | `gsm://<GCP_PROJECT>/iot-lock-api` | spec 003, 011 | Code create/revoke only; no remote-unlock scope if avoidable |
| `frigate_api` | `gsm://<GCP_PROJECT>/iot-frigate-api` | spec 009 | Read events/clips |
| `notify_sms` | `gsm://<GCP_PROJECT>/iot-notify-sms` | spec 005, 006, 010 | DRAFT: SMS/voice provider TBD |
| `llm_api` | `gsm://<GCP_PROJECT>/iot-llm-api` | spec 013 | Optional; concierge falls back to canned FAQ offline |

Rotation: [NEEDS CLARIFICATION: rotation cadence, proposed 90 days; immediately on staff change].
