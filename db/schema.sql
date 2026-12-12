-- DRAFT — iot schema for the Mount Shasta Ranch control plane (PostgreSQL 16; 15+ compatible).
-- State lives here; the append-only event log is mirrored to EHDB (Constitution V).
-- Guest data is minimal and purged after checkout (Constitution III, retention [NEEDS CLARIFICATION]).

CREATE SCHEMA IF NOT EXISTS iot;

CREATE TABLE IF NOT EXISTS iot.zone (
  zone_id     text PRIMARY KEY,
  name        text NOT NULL
);

CREATE TABLE IF NOT EXISTS iot.room (
  room_id     text PRIMARY KEY,
  zone_id     text NOT NULL REFERENCES iot.zone(zone_id),
  kind        text NOT NULL CHECK (kind IN ('guest_room','common','utility','exterior','staff')),
  camera_allowed boolean GENERATED ALWAYS AS (kind IN ('common','exterior')) STORED
);

CREATE TABLE IF NOT EXISTS iot.device (
  device_id        text PRIMARY KEY,
  device_type      text NOT NULL,
  vendor           text,
  model            text,
  room_id          text REFERENCES iot.room(room_id),
  protocol         text,
  vlan             text CHECK (vlan IN ('mgmt','iot','cameras','guest')),
  ip               inet,
  mac              macaddr,
  ha_entity_id     text,
  credential_alias text,                -- alias only, never a secret value
  safety_critical  boolean NOT NULL DEFAULT false,
  tags             text[] NOT NULL DEFAULT '{}',   -- e.g. ignition_risk, faces_guest_windows
  active          boolean NOT NULL DEFAULT true,
  last_seen_at     timestamptz,
  last_state       jsonb NOT NULL DEFAULT '{}'::jsonb,
  -- spec 001 (FR-001/FR-004/FR-006); written by playbooks/inventory/inventory_load.yaml
  trunk_vlans      text[] NOT NULL DEFAULT '{}',   -- tagged VLANs carried (switches, APs, edge box)
  install_date     date,
  cloud_dependency text,                -- vendor cloud service id; health becomes cloud-unreachable without it
  monitored        boolean NOT NULL DEFAULT true,  -- false: no heartbeat source yet (health = unmonitored)
  heartbeat_window_minutes integer CHECK (heartbeat_window_minutes > 0),  -- per-device override (FR-007)
  power_source     text CHECK (power_source IN ('battery','mains','poe','usb')),
  attributes       jsonb NOT NULL DEFAULT '{}'::jsonb  -- vendor-specific, non-secret fields from the inventory
);

CREATE TABLE IF NOT EXISTS iot.network_link (
  link_id     bigserial PRIMARY KEY,
  from_node   text NOT NULL,            -- child (device id or cloud service id)
  to_node     text NOT NULL,            -- parent, towards the edge box
  medium      text NOT NULL,            -- ethernet, poe, wifi, zigbee, zwave, usb, wired, wan
  vlan        text,                     -- access VLAN
  vlans       text[] NOT NULL DEFAULT '{}',  -- tagged VLANs on a trunk
  source      text NOT NULL DEFAULT 'inventory' CHECK (source IN ('inventory','discovered')),
  observed_at timestamptz NOT NULL DEFAULT now()
);

-- Spec 001 upgrade path: a database created from the earlier draft already has iot.device / iot.network_link, so
-- CREATE TABLE IF NOT EXISTS above is a no-op there. Add the spec 001 columns idempotently (safe on fresh DBs too).
ALTER TABLE iot.device ADD COLUMN IF NOT EXISTS trunk_vlans text[] NOT NULL DEFAULT '{}';
ALTER TABLE iot.device ADD COLUMN IF NOT EXISTS install_date date;
ALTER TABLE iot.device ADD COLUMN IF NOT EXISTS cloud_dependency text;
ALTER TABLE iot.device ADD COLUMN IF NOT EXISTS monitored boolean NOT NULL DEFAULT true;
ALTER TABLE iot.device ADD COLUMN IF NOT EXISTS heartbeat_window_minutes integer
  CHECK (heartbeat_window_minutes > 0);
ALTER TABLE iot.device ADD COLUMN IF NOT EXISTS power_source text
  CHECK (power_source IN ('battery','mains','poe','usb'));
ALTER TABLE iot.device ADD COLUMN IF NOT EXISTS attributes jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE iot.network_link ADD COLUMN IF NOT EXISTS vlans text[] NOT NULL DEFAULT '{}';
ALTER TABLE iot.network_link ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'inventory'
  CHECK (source IN ('inventory','discovered'));
CREATE INDEX IF NOT EXISTS network_link_source_idx ON iot.network_link (source);

-- Spec 001 FR-003: room assignment history (one open row per device: valid_to IS NULL).
CREATE TABLE IF NOT EXISTS iot.device_room_history (
  history_id     bigserial PRIMARY KEY,
  device_id      text NOT NULL REFERENCES iot.device(device_id),
  room_id        text NOT NULL REFERENCES iot.room(room_id),
  valid_from     timestamptz NOT NULL DEFAULT now(),
  valid_to       timestamptz,
  correlation_id text NOT NULL,
  CHECK (valid_to IS NULL OR valid_to >= valid_from)
);
CREATE UNIQUE INDEX IF NOT EXISTS device_room_history_open_uniq
  ON iot.device_room_history (device_id) WHERE valid_to IS NULL;

-- Spec 001 FR-006: current health per device (transitions are iot.event rows, kind = 'health_transition').
CREATE TABLE IF NOT EXISTS iot.device_health (
  device_id      text PRIMARY KEY REFERENCES iot.device(device_id),
  status         text NOT NULL CHECK (status IN ('online','degraded','offline','cloud-unreachable',
                                                 'unreachable-via-parent','unmonitored')),
  since          timestamptz NOT NULL,  -- when the current status began
  reasons        jsonb NOT NULL DEFAULT '[]'::jsonb,
  via_device_id  text,                  -- offline upstream node for 'unreachable-via-parent'
  battery_pct    double precision,
  last_seen_at   timestamptz,
  evaluated_at   timestamptz NOT NULL,
  correlation_id text NOT NULL
);

-- Spec 001 FR-007 / spec 010: staff alerts with acknowledgement and auto-resolve. One open alert per
-- device + kind + alert_key (review r4: several segmentation violations of one node must not collapse into one alert).
CREATE TABLE IF NOT EXISTS iot.alert (
  alert_id        bigserial PRIMARY KEY,
  device_id       text NOT NULL,
  kind            text NOT NULL,        -- device_offline, ...
  alert_key       text NOT NULL DEFAULT '',  -- '' for device_offline; violation code (+ ':<vlan>') for segmentation
  severity        text NOT NULL CHECK (severity IN ('info','warning','critical')),
  status          text NOT NULL DEFAULT 'open' CHECK (status IN ('open','acknowledged','resolved')),
  correlation_id  text NOT NULL,
  opened_at       timestamptz NOT NULL DEFAULT now(),
  acknowledged_by text,                 -- staff handle, not guest PII
  acknowledged_at timestamptz,
  resolved_at     timestamptz,
  resolution      text,                 -- e.g. 'auto: heartbeat received'
  message         text NOT NULL,
  details         jsonb NOT NULL DEFAULT '{}'::jsonb
);
ALTER TABLE iot.alert ADD COLUMN IF NOT EXISTS alert_key text NOT NULL DEFAULT '';
DROP INDEX IF EXISTS iot.alert_open_uniq;
CREATE UNIQUE INDEX IF NOT EXISTS alert_open_key_uniq ON iot.alert (device_id, kind, alert_key) WHERE status <> 'resolved';

-- Spec 001 US3-AS2: maintenance tasks (e.g. replace battery). One open task per device+kind.
CREATE TABLE IF NOT EXISTS iot.maintenance_task (
  task_id        bigserial PRIMARY KEY,
  device_id      text NOT NULL,
  kind           text NOT NULL,         -- replace_battery, ...
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open','done','auto_closed','cancelled')),
  correlation_id text NOT NULL,
  opened_at      timestamptz NOT NULL DEFAULT now(),
  closed_at      timestamptz,
  resolution     text,
  details        jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE UNIQUE INDEX IF NOT EXISTS maintenance_task_open_uniq ON iot.maintenance_task (device_id, kind)
  WHERE status = 'open';

CREATE TABLE IF NOT EXISTS iot.reading (
  device_id   text NOT NULL REFERENCES iot.device(device_id),
  metric      text NOT NULL,            -- temp_f, humidity, ppm, watts, kwh, battery, rssi
  value       double precision NOT NULL,
  ts          timestamptz NOT NULL,
  PRIMARY KEY (device_id, metric, ts)
);

CREATE TABLE IF NOT EXISTS iot.event (
  event_id       bigserial PRIMARY KEY,
  device_id      text NOT NULL,
  kind           text NOT NULL,
  severity       text NOT NULL CHECK (severity IN ('info','warning','critical')),
  correlation_id text NOT NULL,
  occurred_at    timestamptz NOT NULL,
  recorded_at    timestamptz NOT NULL DEFAULT now(),
  payload        jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS event_corr_idx ON iot.event (correlation_id);
-- Spec 001 health sweep (read_state, review r5): first `device_added` time per device = registration time for the
-- new-device grace period, without scanning the whole event log.
CREATE INDEX IF NOT EXISTS event_device_added_idx ON iot.event (device_id, occurred_at) WHERE kind = 'device_added';

CREATE TABLE IF NOT EXISTS iot.safety_incident (
  incident_id       bigserial PRIMARY KEY,
  incident_type     text NOT NULL CHECK (incident_type IN ('water_leak','propane_leak','freeze_risk','smoke','intrusion','lock_fault')),
  trigger_device_id text NOT NULL,
  correlation_id    text NOT NULL,
  status            text NOT NULL,      -- open, contained, valve_unverified, acknowledged, resolved
  opened_at         timestamptz NOT NULL DEFAULT now(),
  acknowledged_by   text,               -- staff handle, not guest PII
  acknowledged_at   timestamptz,
  resolved_at       timestamptz,
  details           jsonb NOT NULL DEFAULT '{}'::jsonb
);

-- Minimal PII: no names/ID images here; contact handle is purged with the row after checkout + N days.
CREATE TABLE IF NOT EXISTS iot.guest_stay (
  stay_id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  reservation_ref    text NOT NULL UNIQUE,
  room_id            text NOT NULL REFERENCES iot.room(room_id),
  checkin_at         timestamptz NOT NULL,
  checkout_at        timestamptz NOT NULL,
  status             text NOT NULL DEFAULT 'booked' CHECK (status IN ('booked','checked_in','checked_out','cancelled')),
  contact_handle     text,              -- for stay messages only
  consent_data_use   boolean NOT NULL DEFAULT false,
  house_rules_ack_at timestamptz,
  purge_after        timestamptz GENERATED ALWAYS AS (checkout_at + interval '30 days') STORED  -- [NEEDS CLARIFICATION: N]
);

CREATE TABLE IF NOT EXISTS iot.access_code (
  code_id        bigserial PRIMARY KEY,
  stay_id        uuid REFERENCES iot.guest_stay(stay_id) ON DELETE CASCADE,
  lock_device_id text NOT NULL,
  code_hash      text NOT NULL,         -- hash only; plain code never stored
  valid_from     timestamptz NOT NULL,
  valid_until    timestamptz NOT NULL,
  revoked_at     timestamptz,
  CHECK (valid_until > valid_from)
);

CREATE TABLE IF NOT EXISTS iot.preference (
  preference_id bigserial PRIMARY KEY,
  room_id       text NOT NULL REFERENCES iot.room(room_id),
  stay_id       uuid REFERENCES iot.guest_stay(stay_id) ON DELETE CASCADE,
  target_temp_f numeric(4,1) CHECK (target_temp_f BETWEEN 55 AND 85),
  hvac_mode     text,
  quiet_hours   text,
  lighting      text,
  active        boolean NOT NULL DEFAULT true
);
