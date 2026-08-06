#!/usr/bin/env bash
# check.sh -- the gate. Nothing advances on a red suite.
#
# Run from the repo root, before every commit:
#     scripts/check.sh
#
# These are the same steps .github/workflows/tests.yml runs, in the same order,
# so a green local gate means a green CI -- except that CI only triggers on
# `main` and pull requests. On a feature branch THIS SCRIPT IS THE ONLY
# GUARDRAIL.
#
# Takes ~4 minutes, most of it the suite.

set -uo pipefail

cd "$(dirname "$0")/.." || exit 1

# Prefer the repo venv; fall back to whatever python3 is on PATH. A venv stores
# absolute paths and does not survive being copied between machines, so this
# check is not paranoia -- it has already happened once.
if [ -x .venv/bin/python ]; then
    PY=.venv/bin/python
else
    PY=$(command -v python3)
    echo "WARNING: .venv/bin/python not found -- falling back to $PY"
    echo "         If this repo was copied from another machine, rebuild it:"
    echo "           python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt"
    echo
fi

if ! "$PY" -c "import pretty_midi, mido, numpy" 2>/dev/null; then
    echo "FAIL: $PY cannot import pretty_midi/mido/numpy. Rebuild the venv:"
    echo "  python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt"
    exit 1
fi

echo "Using: $("$PY" -V) at $PY"
echo

FAILED=()

step () {
    local name="$1"; shift
    echo "───────────────────────────────────────────────────────────"
    echo "▶ $name"
    echo "───────────────────────────────────────────────────────────"
    if "$@"; then
        echo "✓ $name"
    else
        echo "✗ $name"
        FAILED+=("$name")
    fi
    echo
}

# 1. The suite.
step "test suite" "$PY" -m pytest tests/ -q

# 2. targets.py is generated -- regenerating it must be a no-op.
step "targets.py freshness" "$PY" scripts/derive_targets.py --check

# 3. app/hit-lab.html is generated from the template + Python constants, and
#    BOTH are committed. Hand-editing the generated file is a silent-drift bug:
#    tests/jsengine.py always reads the TEMPLATE, never the built file.
check_app_fresh () {
    "$PY" scripts/build_app.py --no-install || return 1
    if ! git diff --exit-code -- app/hit-lab.html; then
        echo "app/hit-lab.html is stale or hand-edited. Run: $PY scripts/build_app.py"
        return 1
    fi
}
step "generated app freshness" check_app_fresh

# 4. Compose end to end -- the Phase 4 exit criteria, in human-readable form.
#    Matches on PASS rather than on counts: the form sampler chooses how many
#    repeats a song has, so pinning "2/2" would couple the gate to a sampling
#    decision and fail on a legitimate template change.
check_compose () {
    local out
    out=$("$PY" scripts/compose.py --seed 0 --attempts 4) || return 1
    echo "$out" | tail -20
    echo "$out" | grep -qE "literal repeats note-identical .* PASS" || {
        echo "hook identity criterion failed"; return 1; }
    echo "$out" | grep -qE "hook occurrences .* PASS" || {
        echo "hook occurrence criterion failed"; return 1; }
}
step "compose end to end" check_compose

# 5. The app's JS scorer must agree with the Python one. Skips loudly rather
#    than silently if no JS runtime is present -- a silent skip here is how a
#    parity break would reach main unnoticed.
if "$PY" -c "import sys; sys.path.insert(0,'tests'); import jsengine; \
        sys.exit(0 if jsengine.has_js_runtime() else 1)" 2>/dev/null; then
    step "app scorer parity" "$PY" scripts/verify_app_parity.py \
        tests/fixtures/app_export_track_v8.json --targets targets
    step "theory-analysis parity" "$PY" scripts/verify_theory_parity.py \
        tests/fixtures/app_export_track_v8.json --riff data/track_v8.mid
else
    echo "───────────────────────────────────────────────────────────"
    echo "⚠ SKIPPED both parity checks -- no JS runtime (node/deno/bun) found."
    echo "  These are NOT covered by the suite alone. Install node, or rely on"
    echo "  CI (which asserts a runtime is present) before trusting a green gate."
    echo "───────────────────────────────────────────────────────────"
    echo
fi

echo "═══════════════════════════════════════════════════════════"
if [ ${#FAILED[@]} -eq 0 ]; then
    echo "GATE GREEN — safe to commit."
    exit 0
else
    echo "GATE RED — ${#FAILED[@]} step(s) failed:"
    for f in "${FAILED[@]}"; do echo "  ✗ $f"; done
    echo
    echo "Do not commit. Do not stack another change on top of this."
    exit 1
fi
