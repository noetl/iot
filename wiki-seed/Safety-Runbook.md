# Safety Runbook

> **FIRST STEP, ALWAYS: get people out and call 911.**
> For gas: from a safe distance, also call the propane supplier: `<PROPANE_SUPPLIER_EMERGENCY_NUMBER>`.
> The automation system is a helper. Never wait for it, and never rely on it instead of emergency services.

## Propane leak (smell of gas, detector alarm, or "PROPANE" alert)

1. **Evacuate** everyone from the building. Do not switch lights or appliances on/off, do not use phones,
   lighters or anything that can spark inside the area.
2. From a safe distance **call 911**, then the **propane supplier** (`<PROPANE_SUPPLIER_EMERGENCY_NUMBER>`).
3. If it is safe and you are trained, close the **tank service valve**: `<TANK_VALVE_LOCATION_PLACEHOLDER>`.
4. Account for all guests at the muster point: `<MUSTER_POINT_PLACEHOLDER>`.
5. Do **not** re-enter until emergency services / the supplier declare it safe.
6. The motorized gas valve stays closed. Re-opening is a **manual, on-site** step after a supplier/technician check;
   acknowledge the incident in the dashboard (`<ACK_PROCEDURE_PLACEHOLDER>`).

## Water leak / burst pipe ("Water leak" alert)

1. If water is near electrical outlets or panels, keep away and **call 911**. Otherwise continue.
2. Confirm the main water valve is closed (dashboard shows `closed`). If it shows `open` or `unverified`, close
   the **manual main shutoff**: `<WATER_MAIN_MANUAL_VALVE_LOCATION>`.
3. Move guests away from the affected room; offer an alternative room if needed.
4. Call the on-call plumber: `<PLUMBER_CONTACT_PLACEHOLDER>`.
5. After the repair, re-open the valve on site and acknowledge the incident (`<ACK_PROCEDURE_PLACEHOLDER>`).

## Freeze risk (winter)

1. On a "freeze risk" alert, check heat in the affected area and open cabinet doors on exterior walls.
2. If the building will be unoccupied, follow `<WINTERIZATION_CHECKLIST_PLACEHOLDER>`.

## After any incident

- Record what happened in the incident (correlation id in the alert). File a GitHub **safety** issue for follow-up.
- Re-run the related safety drill before re-enabling any automation that was disabled.
