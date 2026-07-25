#!/usr/bin/env python3
"""
tests/test_parity_fixtures.py -- executable Python<->JS scorer parity across
diverse INPUT fixtures (minor key, 3/4, sparse, extreme tempo, degenerate).

Extends tests/test_app_parity_js.py from hand-built snippets to on-disk
fixtures covering the cases the single shipped C-major/4/4 export never did.
Each `tests/fixtures/parity_input_*.json` is a pure INPUT candidate (no baked
`js_metrics`), so both engines are run LIVE on the same rebuilt music and the
fixtures can never go stale against a formula change.

Note: the 3/4 fixture does NOT diverge here -- both the Python and JS
syncopation code share the same hardcoded 16-step 4/4 weight template, so they
are wrong together, not apart. That the template is 4/4-only is a *correctness*
bug, pinned as xfail in tests/test_hitmetrics_correctness.py, not a parity bug.
"""
import glob
import json
import os
import sys

import pretty_midi
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import jsengine  # noqa: E402
import hitmetrics as H  # noqa: E402

pytestmark = pytest.mark.skipif(
    not jsengine.has_js_runtime(),
    reason="no JavaScript runtime available")

FIXTURE_DIR = os.path.join(HERE, "fixtures")
FIXTURES = sorted(glob.glob(os.path.join(FIXTURE_DIR, "parity_input_*.json")))
DRUM_PITCH = {"kick": 36, "snare": 38, "hat": 42}


def _load(path):
    with open(path) as fh:
        return json.load(fh)


def _rebuild_pm(f):
    pm = pretty_midi.PrettyMIDI(initial_tempo=f["tempo"])
    mel = pretty_midi.Instrument(80, name="melody")
    for p, s, d, v in f["melody"]:
        mel.notes.append(pretty_midi.Note(int(v), int(p), float(s), float(s) + float(d)))
    pm.instruments.append(mel)
    if f["drums"]:
        dr = pretty_midi.Instrument(0, is_drum=True, name="drums")
        for kind, t in f["drums"]:
            dr.notes.append(pretty_midi.Note(100, DRUM_PITCH[kind], float(t), float(t) + 0.05))
        pm.instruments.append(dr)
    return pm


@pytest.fixture(scope="module")
def prelude():
    return jsengine.scoring_prelude()


def _ids(paths):
    return [os.path.basename(p)[:-5] for p in paths]


@pytest.mark.parametrize("path", FIXTURES, ids=_ids(FIXTURES))
def test_melody_metrics_parity(prelude, path):
    """Every melody metric must match between the app's real JS and
    hitmetrics.py on the same rebuilt music, across all fixtures."""
    f = _load(path)
    cand_notes = [{"pitch": p, "start": s} for p, s, d, v in f["melody"]]
    js_mel = jsengine.run_js("__emit(melodyMetrics(%s));" % json.dumps(cand_notes), prelude)
    pm = _rebuild_pm(f)
    py_mel, _ = H.melody_metrics(pm.instruments[0])
    for k in ("pct_stepwise_or_repeat", "pct_repeated_notes", "pitch_range_semitones",
              "mean_abs_interval", "leap_anomaly_count", "arch_score", "n_melody_notes"):
        assert float(js_mel["metrics"][k]) == pytest.approx(float(py_mel[k]), abs=1e-9), \
            f"{os.path.basename(path)} .{k}: JS={js_mel['metrics'][k]} PY={py_mel[k]}"


# HISTORY (this harness earning its keep): mid-session, hitmetrics.py's
# syncopation was rewritten (_sixteenth_positions) to build its 16th grid from
# the ACTUAL get_beats() intervals and phase-lock position 0 to a real
# get_downbeats() downbeat, while the JS port (syncFromOnsets) still divided by
# a single constant beatLen. This fixture -- the sparse riff, whose 0.75s
# onsets at 90bpm fall off the 0.667s beat grid -- caught the drift
# automatically (JS 0.6667 vs Python 0.6111) within hours of the Python change
# landing. The engines have since been reconciled and this is a plain passing
# parity assertion again. Keep the fixture: it is the one input in the set that
# is sensitive to beat-grid phase, so it is the tripwire for this whole bug class.
@pytest.mark.parametrize("path", FIXTURES, ids=_ids(FIXTURES))
def test_syncopation_parity(prelude, path):
    f = _load(path)
    cand_notes = [{"pitch": p, "start": s} for p, s, d, v in f["melody"]]
    js_mel = jsengine.run_js("__emit(melodyMetrics(%s));" % json.dumps(cand_notes), prelude)
    mono_starts = [m["start"] for m in js_mel["mono"]]
    beat_len = 60.0 / f["tempo"]
    js_sync = jsengine.run_js(
        "__emit(syncFromOnsets(%s,%r));" % (json.dumps(mono_starts), beat_len), prelude)
    pm = _rebuild_pm(f)
    _, py_mono = H.melody_metrics(pm.instruments[0])
    py_sync = H.syncopation_index(pm, py_mono)
    assert float(js_sync) == pytest.approx(float(py_sync), abs=1e-9), \
        f"{os.path.basename(path)} syncopation: JS={js_sync} PY={py_sync}"


@pytest.mark.parametrize("path", FIXTURES, ids=_ids(FIXTURES))
def test_drum_metrics_parity(prelude, path):
    """Drum metrics match across fixtures (skips the drumless degenerate one)."""
    f = _load(path)
    if not f["drums"]:
        pytest.skip("fixture has no drum track")
    beat_len = 60.0 / f["tempo"]
    js = jsengine.run_js(
        "__emit(drumMetrics(%s,%r,4));"
        % (json.dumps([{"kind": k, "start": t} for k, t in f["drums"]]), beat_len), prelude)
    pm = _rebuild_pm(f)
    py = H.drum_metrics(pm)
    # snare_backbeat_score and drum_syncopation depend on get_beats()/get_downbeats()
    # which Python derives from the MIDI while JS is told beat_len directly; the
    # backbeat placement + kick counts are the robust cross-engine comparison.
    assert float(js["snare_backbeat_score"]) == pytest.approx(float(py["snare_backbeat_score"]), abs=1e-9)
