# Architecture — Mount Shasta Ranch IoT Control Plane

Status: DRAFT. Device models and some NoETL integration details are still to be decided. All addresses below are placeholders.

## Overview

The control plane is **local-first**. An on-prem edge box runs everything that safety and guest access depend on. Cloud services are an optional mirror. NoETL is the orchestration, audit and notification layer. Safety shutoffs are also implemented in hardware interlocks and Home Assistant local automations, so they keep working without NoETL (defense in depth).

```mermaid
flowchart TB
  subgraph DEV["Devices"]
    Z["Zigbee/Z-Wave sensors: leak, propane, motion, contact, temp"]
    W["WiFi devices: MRCOOL mini-splits, smart locks, energy monitor"]
    ACT["Actuators: water valve, gas valve, window chain actuators"]
    CAM["PoE cameras: common/exterior only"]
  end

  subgraph NET["Network VLANs"]
    MGMT["mgmt VLAN 10.0.X.Y/24"]
    IOTV["iot VLAN 10.0.X.Y/24 - no internet except allow-listed vendor clouds"]
    CAMV["cameras VLAN 10.0.X.Y/24 - no internet"]
    GUEST["guest VLAN - internet only, isolated"]
  end

  subgraph EDGE["Edge box - on UPS"]
    HA["Home Assistant + local safety automations"]
    Z2M["Zigbee2MQTT / Z-Wave JS"]
    NATS[("NATS JetStream + MQTT gateway<br/>stream IOT_EVENTS")]
    SUB["noetl subscribe"]
    WRK["noetl worker / noetl run"]
    SERVE["noetl serve: MCP + agents"]
    PG[("Postgres schema iot")]
    EHDB[("EHDB event log")]
    FRIG["Frigate NVR"]
  end

  subgraph UI["Operators and guests"]
    GW["NoETL gateway - authenticated API edge"]
    GUI["NoETL gui dashboard"]
    TAB["Guest tablet / QR check-in"]
    BOT["Concierge robot"]
  end

  CLOUD[("Optional cloud mirror: noetl server, Postgres replica, SMS/push")]

  Z --> Z2M --> NATS
  Z --> HA
  W --> HA
  HA -->|"MQTT"| NATS
  HA --> ACT
  CAM --> FRIG
  FRIG -->|"MQTT events"| NATS
  NATS --> SUB --> WRK
  WRK --> PG
  WRK --> EHDB
  WRK -->|"REST/WebSocket/MQTT cmds"| HA
  WRK -->|"iot.cmd.*"| NATS
  SERVE --> WRK
  GW --> SERVE
  GW --> PG
  GUI --> GW
  TAB --> GW
  BOT --> GW
  PG -.->|"replicate"| CLOUD
  EHDB -.->|"mirror"| CLOUD
  WRK -.->|"notify"| CLOUD

  DEV --- IOTV
  CAM --- CAMV
  EDGE --- MGMT
  TAB --- GUEST
```

## Data flow: water leak → valve shutoff → alert

```mermaid
sequenceDiagram
  autonumber
  participant S as Leak sensor (Zigbee)
  participant Z as Zigbee2MQTT
  participant HA as Home Assistant
  participant V as Main water valve
  participant N as NATS IOT_EVENTS
  participant SUB as noetl subscribe (leak_safety)
  participant P as water_leak_response.yaml
  participant DB as Postgres + EHDB
  participant O as Owner / staff

  S->>Z: water_leak=true
  Z->>HA: state change
  Note over HA,V: Path A - HA-local automation (no NoETL/internet needed)
  HA->>V: close_valve
  V-->>HA: state=closed
  Z->>N: MQTT → iot.events.leak.DEVICE_ID
  Note over N,P: Path B - NoETL orchestration + audit
  N->>SUB: pull (batch, ack)
  SUB->>P: dispatch, payload merged into workload
  P->>DB: INSERT safety_incident + event (correlation_id)
  P->>HA: GET valve state (close again if still open)
  alt valve closed
    P->>O: SMS/push: room, sensor, runbook link
  else not closed in 60 s
    P->>O: VALVE STUCK — close manual main shutoff
  end
  O->>P: acknowledge (dashboard via gateway)
  P->>DB: audit ack
```

## Components

| Component | Role | Notes |
|-----------|------|-------|
| Home Assistant | Device integration hub; local safety automations; actuation API | Safety automations exported to `config/ha/` (DRAFT) |
| Zigbee2MQTT / Z-Wave JS | Radio bridges | Publish to MQTT |
| NATS JetStream (+ MQTT gateway) | Event bus; stream `IOT_EVENTS`, subjects `iot.events.<kind>.<device_id>`, commands `iot.cmd.<kind>.<device_id>` | Auth alias `nats_iot` |
| `noetl subscribe` | Durable pull consumers → playbooks | `subscriptions/*.yaml` |
| NoETL worker / `noetl run` | Executes playbooks (ingest, rules, actions) | `playbooks/**` |
| `noetl serve` | Exposes playbooks as MCP / agents for tablet check-in and concierge | `metadata.expose` |
| Postgres (`iot` schema) | Current state: devices, rooms, readings, incidents, stays | `db/schema.sql`, alias `pg_iot` |
| EHDB | Append-only event log, audit, correlation ids | Constitution V |
| NoETL gateway + gui | Authenticated API edge and owner dashboard | Feature 014 |
| Frigate NVR | Camera motion clips, common/exterior only | Feature 009, alias `frigate_api` |
| Cloud mirror | Optional replica + outbound notifications | Not required for safety |

## Network segmentation (placeholders)

| VLAN | Purpose | Egress |
|------|---------|--------|
| mgmt | Edge box, switches, APs, NVR admin | Restricted |
| iot | Sensors, locks, HVAC, energy monitor | Allow-list vendor clouds only [NEEDS CLARIFICATION: MRCOOL/lock cloud requirements] |
| cameras | PoE cameras | None (NVR only) |
| guest | Guest WiFi | Internet only; no access to other VLANs |

## Defense in depth

1. **Hardware**: detector → valve interlocks where supported; valves with defined fail modes; manual shutoffs labelled.
2. **HA-local automations**: close valves on leak/propane without NoETL, NATS, or internet.
3. **NoETL playbooks**: verify actuation, escalate stuck valves, notify humans, audit to EHDB, enforce human-ack rules (gas never auto-reopens).
4. **Humans**: runbook first step — evacuate and call 911 / propane supplier for gas.

Secrets are never stored in the repo; credential aliases resolve via `gsm://<GCP_PROJECT>/iot-*` (see `config/credentials.example.md`).
