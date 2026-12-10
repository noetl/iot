# Architecture

Full version with diagrams: [docs/architecture.md](https://github.com/noetl/iot/blob/main/docs/architecture.md).

**Flow**: devices → Zigbee / Z-Wave / Wi-Fi → Home Assistant + Zigbee2MQTT (+ vendor APIs) → MQTT → NATS
(built-in MQTT gateway) JetStream `IOT_EVENTS` → `noetl subscribe` → playbooks (ingest, rules, actions) →
Postgres (state) + EHDB (event log) → NoETL gateway / gui dashboard. Actuation goes back via the HA REST/WebSocket
API or MQTT command topics (`iot.cmd.<kind>.<device_id>`).

**Edge box** (on UPS): NATS, Home Assistant, Zigbee2MQTT, Frigate, NoETL cli/worker, Postgres, EHDB.
Cloud mirror is optional.

**VLANs**: `mgmt` (edge box, switches, APs) · `iot` (sensors, HVAC, locks, energy) · `cameras` (PoE cameras, NVR,
no internet) · `guest` (client isolation, no route to other VLANs).

**Defense in depth**: water/propane shutoffs work through hardware interlocks and HA-local automations even if
NoETL, NATS or the internet are down. NoETL adds orchestration, audit and notification.

```mermaid
flowchart LR
  D["Devices"] --> HA["Home Assistant"] -->|MQTT| N["NATS IOT_EVENTS"] --> S["noetl subscribe"] --> P["Playbooks"]
  P --> PG[("Postgres")]
  P --> E[("EHDB")]
  P --> HA
  PG --> G["Gateway / GUI"]
```
