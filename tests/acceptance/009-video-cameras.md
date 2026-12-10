# Acceptance Tests: 009-video-cameras

**Spec**: [specs/009-video-cameras/spec.md](../../specs/009-video-cameras/spec.md)

| ID | Spec ref | Preconditions | Simulated input | Expected result | Safety-critical |
|----|----------|---------------|-----------------|-----------------|-----------------|
| TC-009-01 | US1-AS1, FR-003, FR-004 | `<CAMERA_DRIVEWAY_ID>` online, armed | Frigate `camera` event, label `person`, on `iot.events.camera.<CAMERA_DRIVEWAY_ID>` | `iot.event` + EHDB row share a correlation id; owner notified with a dashboard clip link ≤ 30 s; no stream URL in the payload | No |
| TC-009-02 | US1-AS2 | Quiet hours active | `camera` event, label `car`, zone `guest_parking` | Event logged; no push sent; included in digest | No |
| TC-009-03 | US2-AS1, FR-001 | Inventory camera with zone type `guest_room` | Inventory validation run | Validation fails with a privacy violation | Yes |
| TC-009-04 | US2-AS2, FR-008 | Camera tagged `faces_guest_windows`, empty masks | Inventory validation run | Validation fails until masks are defined | Yes |
| TC-009-05 | US2-AS3, FR-002 | Any camera config | Config inspection | Audio disabled on all cameras | Yes |
| TC-009-06 | US3-AS1, FR-005 | Clip metadata 31 days old, no hold | Nightly retention sweep | Clip deleted; purge event in EHDB | No |
| TC-009-07 | US3-AS2 | Clip linked to an open `safety_incident` | Retention sweep | Clip retained | No |
| TC-009-08 | US3-AS3, FR-006 | Staff user session | Clip view request | Audit event with user, clip id, timestamp | No |
| TC-009-09 | Edge: NVR offline | Frigate stopped | `heartbeat` missing for the NVR | Device-health alert raised (010) | No |
