#!/usr/bin/env python3
"""
verify_theory_parity.py -- prove the app's JS theory-analysis engine
(window.analyzeRiffTheory, T11 of reports/theory_analysis_design.md's Wave 5)
agrees with the Python ground truth (scripts/quirk_profile.py's
analyze_midi_file), the same way scripts/verify_app_parity.py proves the
scoring engine agrees with hitmetrics.py. Sibling tool, not an extension of
verify_app_parity.py: the export shape is different (a quirk PROFILE, not a
scalar metric dict) and the thing under test is a different pair of engines,
so this keeps its own file rather than overloading the existing one -- but it
follows the exact same conventions (PASS/FAIL, real mismatch detail, a
documented tolerance).

WHAT IT CHECKS
    Given an app export JSON (Hit Lab's "export analysis" button, `dlJson`)
    that contains a non-null `imported_riff_theory_profile`, this script:

      1. Recomputes the Python quirk profile for the SAME riff MIDI file
         (passed explicitly via --riff -- the app export does not embed the
         raw MIDI, so the harness is told where the source riff lives; see
         "why --riff is required" below).
      2. Restricts the Python profile to the 3 dimensions the app ports
         (melody_harmony, rhythm, schema) -- expectancy/PPM is Python-CLI-only
         (out of app scope, its corpus model is never injected into the app;
         design doc section 5 / T11 handoff), so those quirks are computed
         (the pipeline needs them for ranking) but dropped before comparison.
      3. Diffs the two quirk sets, keyed by (dimension, name, cell) -- NOT by
         rank, because rank is assigned by sorting ALL quirks including
         expectancy in the Python profile, so a raw rank comparison would
         fail on ranking-order artifacts that have nothing to do with the
         ported dimensions actually matching.
      4. For every quirk present in both: evidence counts must be exactly
         equal (they are integers -- no tolerance is meaningful), effectSize
         must match within EFFECT_SIZE_TOL, and significant /
         structuralOrSurface must match exactly (booleans / enums -- no
         tolerance concept applies).

WHY --riff IS REQUIRED
    The app's export includes `imported_riff_fingerprint.source_meta`
    (track/melody-track name, note counts, pitch range) but not the raw MIDI
    bytes -- there's no round-trip back to a MIDI file from the export alone.
    The simplest robust design is to just tell the harness where the riff
    file is; --riff defaults to data/track_v8.mid, the project's canonical
    theory-analysis test riff (the one T11's hand-verification and this
    wave's fresh browser-driven export both use), so the common case is a
    bare invocation with no --riff flag needed.

WHY THE SCHEMA TABLE MUST BE PATCHED
    quirk_profile.analyze_midi_file (like the CLI) reads the FULL corpus
    schema-frame cache (schema_mine.load_table() -> data/schema_frames.json,
    ~17k frames) by default. The app is DEFINED to use the INJECTED top-400
    table build_app.py's load_schema_frames() computes at build time (see
    that function's own docstring: "Top-K corpus schemata by spread-weighted
    salience... K chosen so the injected table is ~90 KB"). A riff can share
    or avoid a frame that's in the full 17k-frame table but outside the
    top-400 the app actually has access to, so scoring the Python side
    against the full table is not an apples-to-apples comparison -- it must
    be patched to the SAME slim table the app was built with. This script
    monkeypatches quirk_profile's cached schema-table loader to call
    build_app.load_schema_frames() directly (not re-derive an equivalent
    table -- the actual function the app's build step runs), so both engines
    are provably looking at identical corpus schema data.

INVOCATION
    .venv/bin/python scripts/verify_theory_parity.py path/to/export.json
    .venv/bin/python scripts/verify_theory_parity.py path/to/export.json --riff data/track_v8.mid
    .venv/bin/python scripts/verify_theory_parity.py path/to/export.json --tol 1e-9

The export JSON must contain a non-null `imported_riff_theory_profile` (Hit
Lab's dlJson handler in app/hit-lab.template.html writes this whenever a MIDI
riff has been imported this session -- see window.LAST_THEORY_PROFILE).
"""

import argparse
import functools
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_app          # noqa: E402 -- source of the injected top-400 schema table
import quirk_profile as qp  # noqa: E402 -- Python ground truth
import schema_mine        # noqa: E402 -- module whose load_table() we patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RIFF = os.path.join(ROOT, "data", "track_v8.mid")

# The 3 dimensions the app ports (design doc section 5 / T11 handoff);
# expectancy/PPM is Python-CLI-only (its corpus model, ppm_model.json, is
# never injected into the app -- see build_app.py, which injects
# norm_model.json, schema_frames.json and rhythm_norms but has no
# load_ppm_model()/PPM injection at all).
PORTED_DIMENSIONS = {"melody_harmony", "rhythm", "schema"}

# effectSize tolerance: both engines run the EXACT SAME arithmetic (the same
# Haldane-Anscombe-corrected Woolf log-odds / Wald-z formulas, same corpus
# tables) over the same riff, so in principle results are byte-identical up
# to floating-point summation-order noise between JS (float64) and Python
# (float64) -- the T11 hand-verification found deltas ~1e-15. 1e-9 is a
# documented, generous margin above that observed noise floor (9 orders of
# magnitude), tight enough to still catch a genuinely different computation.
EFFECT_SIZE_TOL = 1e-9


def _patch_schema_table():
    """Force quirk_profile's cached schema-table loader to return the SAME
    injected top-400 table build_app.py builds into the app, instead of the
    full ~17k-frame data/schema_frames.json cache (see module docstring,
    "WHY THE SCHEMA TABLE MUST BE PATCHED"). Patches schema_mine.load_table
    (looked up by attribute at call time inside quirk_profile._load_schema_table,
    so this is visible without touching quirk_profile's own source) and
    clears quirk_profile's lru_cache so a prior full-table load in this
    process isn't served stale."""
    schema_mine.load_table = lambda path=None: build_app.load_schema_frames()
    qp._load_schema_table.cache_clear()


def _quirk_key(q):
    return (q["dimension"], q["name"], q["cell"])


def _evidence_match(a, b):
    return (a.get("riffCount") == b.get("riffCount")
            and a.get("riffN") == b.get("riffN")
            and a.get("corpusCount") == b.get("corpusCount")
            and a.get("corpusN") == b.get("corpusN"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidate", help="JSON exported from the app (dlJson)")
    ap.add_argument("--riff", default=DEFAULT_RIFF,
                     help=f"source riff MIDI (default {DEFAULT_RIFF})")
    ap.add_argument("--tol", type=float, default=EFFECT_SIZE_TOL,
                     help="absolute tolerance for effectSize (default 1e-9)")
    args = ap.parse_args()

    with open(args.candidate) as fh:
        d = json.load(fh)
    js_profile = d.get("imported_riff_theory_profile")
    if not js_profile:
        raise SystemExit(
            "candidate JSON has no 'imported_riff_theory_profile' -- export "
            "from the app AFTER importing a MIDI riff (dlJson includes this "
            "field only when window.LAST_THEORY_PROFILE is set)")
    if not os.path.exists(args.riff):
        raise SystemExit(f"--riff not found: {args.riff}")

    _patch_schema_table()
    py_profile = qp.analyze_midi_file(args.riff)

    py_quirks = {_quirk_key(q): q for q in py_profile["quirks"]
                 if q["dimension"] in PORTED_DIMENSIONS}
    js_quirks = {_quirk_key(q): q for q in js_profile["quirks"]}

    print(f"riff: {args.riff}")
    print(f"Python quirks (3 ported dims): {len(py_quirks)}   "
          f"App (JS) quirks: {len(js_quirks)}")

    # --- summary sanity (key/meter/note-count/chord-tone-rate agree) -------
    ps, js = py_profile["summary"], js_profile["summary"]
    print("\n=== summary ===")
    summary_ok = True
    for field, py_val, js_val, cmp_fn in [
        ("key.tonicPc", ps["key"]["tonicPc"], js["key"]["tonicPc"], lambda a, b: a == b),
        ("key.mode", ps["key"]["mode"], js["key"]["mode"], lambda a, b: a == b),
        ("meter", ps["meter"], js["meter"], lambda a, b: list(a) == list(b)),
        ("nNotes", ps["nNotes"], js["nNotes"], lambda a, b: a == b),
        ("chordToneRate", ps["chordToneRate"], js["chordToneRate"],
         lambda a, b: abs(a - b) <= args.tol),
    ]:
        ok = cmp_fn(py_val, js_val)
        summary_ok = summary_ok and ok
        print(f"  {field:20}{str(py_val):>12} (py)  {str(js_val):>12} (js)   "
              f"{'match' if ok else 'MISMATCH'}")

    # --- quirk-set diff ------------------------------------------------
    py_keys, js_keys = set(py_quirks), set(js_quirks)
    missing_in_js = sorted(py_keys - js_keys)
    missing_in_py = sorted(js_keys - py_keys)
    shared = sorted(py_keys & js_keys)

    print(f"\n=== quirk set diff (keyed by dimension, name, cell) ===")
    print(f"  shared: {len(shared)}   only-in-python: {len(missing_in_js)}   "
          f"only-in-app: {len(missing_in_py)}")
    for k in missing_in_js[:20]:
        print(f"    only-in-python: {k}")
    for k in missing_in_py[:20]:
        print(f"    only-in-app:    {k}")

    # --- field-level diff on the shared quirks --------------------------
    field_mismatches = []
    for k in shared:
        py_q, js_q = py_quirks[k], js_quirks[k]
        if not _evidence_match(py_q["evidence"], js_q["evidence"]):
            field_mismatches.append((k, "evidence", py_q["evidence"], js_q["evidence"]))
        d_eff = abs(float(py_q["effectSize"]) - float(js_q["effectSize"]))
        if d_eff > args.tol:
            field_mismatches.append((k, "effectSize", py_q["effectSize"], js_q["effectSize"]))
        if bool(py_q["significant"]) != bool(js_q["significant"]):
            field_mismatches.append((k, "significant", py_q["significant"], js_q["significant"]))
        if py_q["structuralOrSurface"] != js_q["structuralOrSurface"]:
            field_mismatches.append((k, "structuralOrSurface",
                                      py_q["structuralOrSurface"], js_q["structuralOrSurface"]))

    print(f"\n=== field-level diff on {len(shared)} shared quirks (tol={args.tol:g}) ===")
    if field_mismatches:
        for k, field, py_v, js_v in field_mismatches[:40]:
            print(f"    MISMATCH {k} .{field}: py={py_v!r}  js={js_v!r}")
    else:
        print("  all fields match on every shared quirk.")

    print()
    ok = (summary_ok and not missing_in_js and not missing_in_py
          and not field_mismatches)
    if ok:
        print(f"PASS -- {len(shared)}/{len(shared)} quirks matched across "
              f"{len(PORTED_DIMENSIONS)} ported dimensions "
              f"(melody_harmony, rhythm, schema), evidence counts exact, "
              f"effectSize within {args.tol:g}, significance + "
              f"structural/surface tags exact.")
        return 0

    print("FAIL -- see mismatches above.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
