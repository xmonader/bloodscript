#!/usr/bin/env bash
# Whole local gate plus independent hardening checks. Independent jobs run in parallel.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v blood >/dev/null 2>&1; then
    BLOOD_DIR="${BLOOD_HOME:-$HOME/.local/blood}"
    if [ -x "$BLOOD_DIR/blood" ]; then
        export PATH="$BLOOD_DIR:$PATH"
    fi
fi

if ! command -v blood >/dev/null 2>&1; then
    echo "make check: 'blood' not found on PATH (set PATH or BLOOD_HOME)" >&2
    exit 2
fi

LOG="$ROOT/.work/check-logs"
mkdir -p "$LOG"
rm -f "$LOG"/*.rc "$LOG"/*.log

run_job() {
    local name="$1"
    shift
    "$@" >"$LOG/$name.log" 2>&1
    local rc=$?
    echo "$rc" >"$LOG/$name.rc"
    return 0
}

# Build the shared CLI binary once before parallel wave 1 jobs so hostile timing and Python checks
# do not contend on three duplicate Blood builds at the same time.
SHARED_BIN="$ROOT/.work/bs-check"
if ! blood build bloodscript_cli.main -o "$SHARED_BIN"; then
    echo "make check: failed to build CLI binary" >&2
    exit 1
fi

echo "== wave 1: parallel check, lint, tests, fuzz and seed sweeps, hostile smoke, CLI integration, 35 golden examples =="
# `blood check` and `blood lint` claim the same source, and a newer claim ends the older one: run them in turn.
{ run_job check blood check; run_job lint blood lint; } &
P1=$!
run_job test blood test &
P3=$!
run_job fuzz blood test --fuzz "${FUZZ_CANDIDATES:-200}" -k "tape fuzz" &
P4=$!
run_job seeds bash -c "blood test --seeds 100 -k 'compiler and VM fuzz' && blood test --seeds 100 -k 'random pause and resume' && blood test --seeds 100 -k 'displayed containers parse back'" &
P5=$!
run_job hostile python3 scripts/hostile_smoke.py "$SHARED_BIN" &
P6=$!
run_job cli_it python3 scripts/cli_integration.py "$SHARED_BIN" &
P7=$!
run_job examples python3 scripts/verify_examples.py "$SHARED_BIN" &
P8=$!

FAIL=0
wait $P1 $P3 $P4 $P5 $P6 $P7 $P8 2>/dev/null || true

for job in check lint test fuzz seeds hostile cli_it examples; do
    rc=1
    if [ -f "$LOG/$job.rc" ]; then rc="$(cat "$LOG/$job.rc")"; fi
    echo "-- $job (exit $rc) --"
    cat "$LOG/$job.log"
    if [ "$rc" != "0" ]; then FAIL=1; fi
done

echo "== wave 2: serial doc code-block check (temporarily registers .work/doccheck member) =="
if python3 scripts/check_docs.py; then
    echo "docs: ok"
else
    echo "docs: FAILED"
    FAIL=1
fi

if [ "$FAIL" != "0" ]; then
    echo "make check: FAILED"
    exit 1
fi
echo "make check: all gates passed"
