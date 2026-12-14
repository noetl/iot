#!/usr/bin/env bash
# Spec 001 local test runner — bash + noetl only (no Python, no database, no network).
#   bash tests/run_local.sh
# Needs the noetl CLI >= 9.19 (local runtime with kind: rhai / playbook / shell) and mikefarah yq v4.
# Set NOETL=/path/to/noetl to use a specific binary; defaults to `noetl` on PATH.
# 1. `noetl dsl validate --strict` on every spec 001 playbook and the suite
# 2. `noetl run tests/playbooks/spec001_suite.yaml --runtime local`, then PASS/FAIL per case from its report
# Exit code: 0 only if every lint and every case passed.
set -u
cd "$(dirname "$0")/.." || exit 2
NOETL_BIN="${NOETL:-noetl}"
fail=0

if ! command -v "$NOETL_BIN" >/dev/null 2>&1; then echo "FAIL noetl CLI not found ($NOETL_BIN)"; exit 2; fi
if ! command -v yq >/dev/null 2>&1; then echo "FAIL yq (mikefarah v4) not found"; exit 2; fi
ver="$("$NOETL_BIN" --version 2>/dev/null | awk '{print $2}')"
major="${ver%%.*}"; rest="${ver#*.}"; minor="${rest%%.*}"
if [ -z "$major" ] || [ "$major" -lt 9 ] 2>/dev/null || { [ "$major" -eq 9 ] && [ "$minor" -lt 19 ]; }; then
  echo "FAIL noetl $ver is too old: spec 001 playbooks need noetl CLI >= 9.19"; exit 2
fi
echo "noetl $ver ($NOETL_BIN)"

playbooks=(
  playbooks/inventory/inventory_validate.yaml
  playbooks/inventory/topology_check.yaml
  playbooks/inventory/health_evaluate.yaml
  playbooks/inventory/inventory_load.yaml
  playbooks/inventory/device_health_sweep.yaml
  playbooks/inventory/path_guard.yaml
  playbooks/ingest/device_event_ingest.yaml
  playbooks/ingest/device_event_ingest_subscribe.yaml
  tests/playbooks/spec001_suite.yaml
)
for pb in "${playbooks[@]}"; do
  if out="$("$NOETL_BIN" dsl validate --strict "$pb" 2>&1)"; then
    echo "PASS dsl-validate $pb"
  else
    echo "FAIL dsl-validate $pb"; echo "$out" | sed 's/^/     /' | tail -8; fail=1
  fi
done

report=.noetl/test/report.json
rm -f "$report"
log="$(mktemp -t spec001.XXXXXX)"
"$NOETL_BIN" run tests/playbooks/spec001_suite.yaml --runtime local >"$log" 2>&1
rc=$?
if [ -s "$report" ]; then
  yq -p=json -oy '.report[]' "$report"
  passed="$(yq -p=json -oy '.passed' "$report")"; failed="$(yq -p=json -oy '.failed' "$report")"
  echo "suite: $passed passed, $failed failed (noetl exit $rc)"
  [ "$failed" = "0" ] || fail=1
else
  echo "FAIL suite produced no report (noetl exit $rc):"; tail -15 "$log" | sed 's/^/     /'; fail=1
fi
[ $rc -eq 0 ] || fail=1
rm -f "$log"

if [ $fail -eq 0 ]; then echo "ALL PASS"; else echo "FAILED"; fi
exit $fail
