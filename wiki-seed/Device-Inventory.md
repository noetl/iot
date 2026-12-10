# Device Inventory

The real inventory lives only on the edge box (`config/devices.yaml`, git-ignored). The template is
[config/devices.example.yaml](https://github.com/noetl/iot/blob/main/config/devices.example.yaml). Spec:
[001](https://github.com/noetl/iot/blob/main/specs/001-device-inventory-topology/spec.md).

**Never** put real IPs, MACs, serials, SSIDs, codes or credentials on this page.

| device_id | Type | Room / zone | Protocol | VLAN | HA entity | Safety-critical | Credential alias | Notes |
|-----------|------|-------------|----------|------|-----------|-----------------|------------------|-------|
| `hvac_room1_01` | MRCOOL mini-split | room-1 / guest-wing | Wi-Fi | iot | `climate.room1_minisplit` | No | `mrcool_api` | DRAFT control path |
| `lock_room1_01` | Smart lock | room-1 | Wi-Fi | iot | `<LOCK_ROOM_DOOR_ID>` | Yes | `lock_api` | Vendor TBD |
| `leak_kitchen_01` | Water leak sensor | kitchen | Zigbee | — | `binary_sensor.leak_kitchen_sink` | Yes | — | |
| `valve_water_main_01` | Water main valve | utility | Z-Wave | — | `valve.<WATER_MAIN_VALVE_ID>` | Yes | — | |
| `propane_utility_01` | Propane detector | utility | Wired relay | — | `sensor.propane_utility_ppm` | Yes | — | Hard-wired to gas valve |
| `valve_propane_01` | Gas shutoff valve | utility | Wired relay | — | `valve.<PROPANE_SHUTOFF_VALVE_ID>` | Yes | — | Manual reset only |
| `<DEVICE_ID>` | | | | | | | | |

Naming: `<type>_<room>_<nn>`. Addresses in examples: `192.0.2.x`; MACs `aa:bb:cc:xx:xx:xx`.
