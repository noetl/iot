-- DRAFT — iot schema for the Mount Shasta Ranch control plane (Postgres 15+).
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
  last_state       jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS iot.network_link (
  link_id     bigserial PRIMARY KEY,
  from_node   text NOT NULL,
  to_node     text NOT NULL,
  medium      text NOT NULL,            -- ethernet, wifi, zigbee, zwave, usb, poe
  vlan        text,
  observed_at timestamptz NOT NULL DEFAULT now()
);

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
