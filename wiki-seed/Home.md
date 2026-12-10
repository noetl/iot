# Mount Shasta Ranch IoT Control Plane

Documentation for [noetl/iot](https://github.com/noetl/iot): a local-first control plane for the Mount Shasta
Ranch bed & breakfast, built on NoETL playbooks, NATS, Home Assistant, Postgres and EHDB.

> **Emergency?** Leave the area and **call 911**. Gas smell: also call the propane supplier. See
> [[Safety Runbook|Safety-Runbook]].

- [[Architecture]] — edge box, VLANs, data flow
- [[Device Inventory|Device-Inventory]] — device template and conventions
- [[Use Cases|Use-Cases]] — the 14 feature specs
- [[Testing]] — test levels and safety drills
- [[Spec-Kit Workflow|Spec-Kit-Workflow]] — how features move from idea to playbook
- [[Safety Runbook|Safety-Runbook]] — propane & water emergency steps

Source of truth for requirements is the repo (`specs/`); the wiki is the operator/owner-facing guide.
This wiki is seeded from `wiki-seed/` in the repo — edit there via PR.
