#!/usr/bin/env python3
"""
tests/test_app_parity_js.py -- EXECUTABLE Python<->JS parity for the scorer.

This is the real anti-drift check the brief asked for. Instead of hashing the
ported regions, it slices the app template's *actual* scoring functions
(melodyMetrics, syncFromOnsets, chordMetrics, hookMetrics, drumMetrics,
scoreMetric) out of app/hit-lab.template.html and RUNS them in a JS engine
(node in CI, JavaScriptCore/osascript on macOS -- see tests/jsengine.py),
comparing their output to scripts/hitmetrics.py on identical inputs. Change a
Python formula without re-porting the JS and a test here goes red.

One Python<->JS divergence this harness FOUND is pinned below as xfail with
exact root cause -- it is a real bug in the port, not test noise:

  1. IOI / syncopation grid quantization: Python's round() is round-half-to
     -even ("banker's rounding": round(0.5)==0, round(2.5)==2); JS
     Math.round is round-half-up (Math.round(0.5)==1). Onsets landing
     exactly on a half-grid boundary are bucketed differently, shifting
     hook n-grams and syncopation positions.

(A second divergence -- Python's numpy.median averaging the two middle
values of an even-length hi-hat interval array vs. the JS port's
sorted[floor(n/2)] -- was fixed by porting numpy.median semantics into
drumMetrics()'s hihat_regularity calculation; test_hihat_regularity_even_
intervals_parity above is now a plain passing parity assertion.)

If a future commit fixes the remaining port bug, its xfail flips to
XPASS, which pytest surfaces -- delete the xfail marker at that point.
"""
import json
import os
import sys

import numpy as np
import pretty_midi
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import jsengine  # noqa: E402
import hitmetrics as H  # noqa: E402

pytestmark = pytest.mark.skipif(
    not jsengine.has_js_runtime(),
    reason="no JavaScript runtime (node/deno/bun/jsc/osascript) available")


@pytest.fixture(scope="module")
def prelude():
    return jsengine.scoring_prelude()


def _pm_from_notes(notes, tempo=120.0, dur=0.05):
    pm = pretty_midi.PrettyMIDI(initial_tempo=tempo)
    inst = pretty_midi.Instrument(0, name="melody")
    for n in notes:
        start = float(n["start"])
        end = float(n["end"]) if isinstance(n, dict) and "end" in n else start + dur
        inst.notes.append(pretty_midi.Note(100, int(n["pitch"]), start, end))
    pm.instruments.append(inst)
    return pm


# --- structural: the extraction itself must not silently go empty ---------

def test_extraction_finds_all_ported_functions():
    """If a ported function is renamed/deleted, extraction raises rather than
    letting parity pass vacuously."""
    src = jsengine.extract_functions(
        ["slope", "monoReduce", "melodyMetrics", "syncFromOnsets",
         "chordMetrics", "hookMetrics", "drumMetrics", "scoreMetric"])
    assert "function melodyMetrics" in src
    assert len(src) > 500


def test_missing_function_raises():
    with pytest.raises(KeyError):
        jsengine.extract_functions(["this_function_does_not_exist_xyz"])


# --- melodyMetrics parity -------------------------------------------------

MELODIES = {
    "arch": [60, 62, 64, 65, 67, 65, 64, 62],
    "stepwise": [60, 61, 62, 64, 62, 61, 60, 62],
    "leapy": [60, 72, 60, 72, 60, 72, 60, 72],
    "flat": [60] * 8,
    "wide": [48, 60, 55, 67, 50, 72, 53, 65, 59, 61],
}


@pytest.mark.parametrize("name", list(MELODIES))
def test_melody_metrics_parity(prelude, name):
    pitches = MELODIES[name]
    notes = [{"pitch": p, "start": i * 0.25, "end": i * 0.25 + 0.05} for i, p in enumerate(pitches)]
    js = jsengine.run_js("__emit(melodyMetrics(%s).metrics);" % json.dumps(notes), prelude)
    pm = _pm_from_notes(notes)
    py, _ = H.melody_metrics(pm.instruments[0])

    # Compare EVERY key both engines emit, and require the key sets to match.
    #
    # This used to iterate a hardcoded list of eight metric names, which meant a
    # metric added to one engine and not the other passed silently -- the test
    # simply never looked at it. Phase 2.2 added five melody metrics and this
    # test stayed green without checking any of them. Deriving the comparison
    # from the outputs themselves means there is no list to forget to update:
    # adding a metric to Python and not to the template now fails here.
    assert set(js) == set(py), (
        f"{name}: engines emit different melody metrics -- "
        f"JS-only {sorted(set(js) - set(py))}, PY-only {sorted(set(py) - set(js))}")
    for k in sorted(py):
        assert float(js[k]) == pytest.approx(float(py[k]), abs=1e-9), \
            f"{name}.{k}: JS={js[k]} PY={py[k]}"


def test_pct_articulate_notes_parity_mixed_durations(prelude):
    """Duration-aware parity check with a deliberate mix of sustained notes
    (0.3s, clears ARTICULATE_DURATION_FLOOR_S=0.06s) and clicks (0.02s,
    below it), so pct_articulate_notes is neither 0 nor 1 in either engine."""
    pitches = [60, 62, 64, 65, 67, 69]
    durs = [0.3, 0.02, 0.3, 0.02, 0.3, 0.3]
    notes = [{"pitch": p, "start": i * 0.5, "end": i * 0.5 + d}
             for i, (p, d) in enumerate(zip(pitches, durs))]
    js = jsengine.run_js("__emit(melodyMetrics(%s).metrics);" % json.dumps(notes), prelude)
    pm = _pm_from_notes(notes)
    py, _ = H.melody_metrics(pm.instruments[0])
    assert float(js["pct_articulate_notes"]) == pytest.approx(4 / 6)
    assert float(py["pct_articulate_notes"]) == pytest.approx(4 / 6)
    assert float(js["pct_articulate_notes"]) == pytest.approx(float(py["pct_articulate_notes"]))


def test_articulation_metrics_parity_discriminating_durations(prelude):
    """Parity for the Phase 2.2 duration metrics, on notes chosen so each one
    lands strictly between its extremes in BOTH engines.

    The parametrized MELODIES fixtures cannot do this job: every note there is
    0.05s long on a 0.25s grid, so the legato ratio is 0.2 for all of them and
    pct_staccato reads 1.0 whatever the threshold is. Verified by mutation --
    changing the JS STACCATO_LEGATO_RATIO from 0.5 to 0.7 left the whole parity
    suite green. A metric compared only at a saturated value is not tested.

    Durations here give ratios of 0.90/0.20/0.60/0.10 against a 0.5s IOI, so
    pct_staccato is 2/4 -- it moves if either engine's threshold moves -- and
    dur_cv is nonzero because the durations genuinely differ.
    """
    pitches = [60, 62, 64, 65, 67]
    durs = [0.45, 0.10, 0.30, 0.05, 0.20]
    notes = [{"pitch": p, "start": i * 0.5, "end": i * 0.5 + d}
             for i, (p, d) in enumerate(zip(pitches, durs))]
    js = jsengine.run_js("__emit(melodyMetrics(%s).metrics);" % json.dumps(notes), prelude)
    pm = _pm_from_notes(notes)
    py, _ = H.melody_metrics(pm.instruments[0])

    # Neither saturated nor degenerate -- otherwise this test would pass for the
    # same bad reason the parametrized fixtures did.
    assert 0.0 < float(py["pct_staccato"]) < 1.0
    assert 0.0 < float(py["mean_legato_ratio"]) < 1.0
    assert float(py["dur_cv"]) > 0.0
    assert float(py["pct_staccato"]) == pytest.approx(2 / 4)

    for k in ("mean_legato_ratio", "pct_staccato", "dur_cv", "mono_overlap_share"):
        assert float(js[k]) == pytest.approx(float(py[k]), abs=1e-9), \
            f"{k}: JS={js[k]} PY={py[k]}"


def test_mono_overlap_share_parity_when_violated(prelude):
    """mono_overlap_share is 0.0 on all 30 corpus songs, so a fixture of clean
    notes would compare it only at its floor -- the same saturation trap as
    above. These notes deliberately sustain past the next onset."""
    # Every note runs 0.6s on a 0.5s grid, so all 4 transitions overlap by 100ms.
    notes = [{"pitch": p, "start": i * 0.5, "end": i * 0.5 + 0.6}
             for i, p in enumerate([60, 62, 64, 65, 67])]
    js = jsengine.run_js("__emit(melodyMetrics(%s).metrics);" % json.dumps(notes), prelude)
    pm = _pm_from_notes(notes)
    py, _ = H.melody_metrics(pm.instruments[0])
    assert float(py["mono_overlap_share"]) == pytest.approx(1.0)
    assert float(js["mono_overlap_share"]) == pytest.approx(float(py["mono_overlap_share"]))


def test_mono_reduction_parity(prelude):
    """Chorded onsets within MONO_ONSET_CLUSTER_S collapse to the top note in
    both engines."""
    notes = [{"pitch": 60, "start": 0.0}, {"pitch": 64, "start": 0.01},
             {"pitch": 67, "start": 0.02}, {"pitch": 62, "start": 0.5}]
    js = jsengine.run_js("__emit(monoReduce(%s).map(n=>n.pitch));" % json.dumps(notes), prelude)
    pm = _pm_from_notes(notes)
    _, mono = H.melody_metrics(pm.instruments[0])
    assert js == [n.pitch for n in mono] == [67, 62]


# --- scoreMetric parity ---------------------------------------------------

@pytest.mark.parametrize("v,lo,hi", [
    (0.5, 0.0, 1.0), (1.5, 0.0, 1.0), (-0.5, 0.0, 1.0),
    (7, 7, 14), (20, 7, 14), (3, 7, 14), (10.5, 7, 14),
])
def test_score_metric_parity(prelude, v, lo, hi):
    """The app's scoreMetric must match PRODUCTION's band-scoring formula, not a
    hand-copy of it. Before B-13 this asserted against a test-local `_score`
    (`H.score_metric.__wrapped__ if False else _score(...)` -- the `if False`
    made the copy unconditional and score_metric never ran), so a drift in
    hitmetrics.py's real formula would not have been caught. hitmetrics.score_band
    is now that real formula, factored out of score_metric so it can be driven
    with an explicit band the way the JS is."""
    js = jsengine.run_js("__emit(scoreMetric(%r,%r,%r));" % (v, lo, hi), prelude)
    assert float(js) == pytest.approx(H.score_band(v, lo, hi))


# --- chordMetrics parity (shared-prior surprise arithmetic) ---------------

def test_chord_metrics_parity(prelude):
    prior = {"I": 0.5, "V": 0.25, "vi": 0.125, "IV": 0.125, "other": 0.01}
    chords = [{"chord": c} for c in ["I", "V", "vi", "IV", "I", "V"]]
    js = jsengine.run_js(
        "__emit(chordMetrics(%s,%s));" % (json.dumps(chords), json.dumps(prior)), prelude)
    labels = [c["chord"] for c in chords]
    surprises = [-np.log2(prior.get(l, prior["other"])) for l in labels]
    assert float(js["mean_chord_surprise"]) == pytest.approx(float(np.mean(surprises)))
    assert int(js["n_unique_chords"]) == len(set(labels))


# --- syncFromOnsets parity: matches away from the half-grid boundary ------

def test_syncopation_parity_off_boundary(prelude):
    """Onsets that are NOT on an exact half-sixteenth boundary bucket
    identically, so the two engines agree -- isolating the rounding bug to
    the boundary case pinned in xfail below."""
    beat = 0.5
    times = [0.0, 0.13, 0.27, 0.49, 0.62, 0.74, 1.01, 1.26, 1.51, 2.02]
    js = jsengine.run_js("__emit(syncFromOnsets(%s,%r));" % (json.dumps(times), beat), prelude)
    py = H._syncopation_from_onsets(_pm_long(times), times)
    assert float(js) == pytest.approx(float(py), abs=1e-9)


def _pm_long(times):
    # a file long enough that get_beats() returns >= 3 beats
    allt = sorted(set(times) | {i * 0.5 for i in range(16)})
    return _pm_from_notes([{"pitch": 60, "start": t} for t in allt])


# --- the two FOUND divergences, pinned as xfail with exact root cause -----

def test_hihat_regularity_even_intervals_parity(prelude):
    hats = [0.0, 0.25, 0.55, 0.80, 1.30]  # 4 intervals: .25 .30 .25 .50 (even count)
    drums = [{"kind": "hat", "start": t} for t in hats]
    js = jsengine.run_js("__emit(drumMetrics(%s,0.5,4));" % json.dumps(drums), prelude)
    pm = pretty_midi.PrettyMIDI(initial_tempo=120)
    dr = pretty_midi.Instrument(0, is_drum=True, name="drums")
    for t in hats:
        dr.notes.append(pretty_midi.Note(100, 42, t, t + 0.05))
    pm.instruments.append(dr)
    py = H.drum_metrics(pm)
    assert float(js["hihat_regularity"]) == pytest.approx(float(py["hihat_regularity"]))


def test_syncopation_halfgrid_parity(prelude):
    """An onset exactly on a half-sixteenth boundary (0.3125s == 2.5 sixteenths).

    This started as an xfail: the old Python path used int(round(...)) with
    round-half-to-even (round(2.5)==2) while JS Math.round is half-up
    (==3), so the two bucketed the boundary onset to different metrical
    positions. The in-flight syncopation rewrite (hitmetrics._sixteenth_positions,
    now anchored to the real get_beats() grid rather than a single median
    beat length) resolved the divergence for a constant-tempo file, so this
    is now a genuine PASSING parity assertion. If it ever XPASS/XFAILs again,
    the two grids have drifted apart once more.
    """
    beat = 0.5  # 120bpm -> sixteenth = 0.125s
    times = sorted({i * 0.5 for i in range(16)} | {0.3125})  # +one at 2.5 sixteenths
    js = jsengine.run_js("__emit(syncFromOnsets(%s,%r));" % (json.dumps(times), beat), prelude)
    py = H._syncopation_from_onsets(_pm_from_notes([{"pitch": 60, "start": t} for t in times]), times)
    assert float(js) == pytest.approx(float(py), abs=1e-9)
