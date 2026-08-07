"""
tests/test_pipeline_smoke.py -- end-to-end SMOKE/REGRESSION tests for three
scripts that previously had no test coverage:

  - scripts/corpus_stats.py   (derives empirical target ranges from a corpus)
  - scripts/qc_theorytab.py   (QC gate pipeline for the Theorytab corpus)
  - scripts/compose_v8.py     (end-to-end deterministic composition + scoring)

These are deliberately SMOKE tests, not pinned-value regression tests: other
agents are concurrently (a) adding bootstrap confidence intervals to
corpus_stats.py, (b) de-biasing qc_theorytab.py's gate thresholds, and (c)
changing note durations / chord register / bass / drum humanization in the
composers. Asserting exact numbers, exact dict shapes, or exact pass/fail
rates here would make this file spuriously fail the moment any of that
in-flight work lands. Instead every assertion below targets an INVARIANT
that is documented in each script's own docstrings/comments and that should
hold regardless of threshold retuning: percentile conventions, "dropped if
too few samples", "skip don't crash on a bad file", "a degenerate record
never passes a gate", "the output MIDI is loadable and has real notes/score
in range", etc.

All output is written under pytest's `tmp_path` fixture -- nothing here
touches the repo's data/ directory.
"""
import os
import subprocess
import sys

import numpy as np
import pretty_midi
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import corpus_stats  # noqa: E402
import qc_theorytab  # noqa: E402
import hitmetrics  # noqa: E402


# ---------------------------------------------------------------------------
# Shared synthetic-MIDI helper (self-contained -- does not depend on
# tests/midi_helpers.py so this file has no cross-file coupling).
# ---------------------------------------------------------------------------
def _make_synthetic_song_midi(path, pitch_offset=0, n_notes=16, tempo=110.0):
    """A tiny synthetic 'song': a non-drum track literally named 'melody'
    with >= 8 notes (so hitmetrics.pick_melody_track() finds it via its
    "trust the name" rule), plus a 'chords' track so chord_metrics() has
    something to look at instead of silently degenerating to all-zeros."""
    pm = pretty_midi.PrettyMIDI(initial_tempo=tempo)
    mel = pretty_midi.Instrument(program=80, name="melody")
    scale = [0, 2, 4, 5, 7, 9, 11, 12]
    t = 0.0
    for i in range(n_notes):
        pitch = 60 + pitch_offset + scale[i % len(scale)]
        mel.notes.append(pretty_midi.Note(velocity=100, pitch=pitch, start=t, end=t + 0.35))
        t += 0.4
    chords = pretty_midi.Instrument(program=0, name="chords")
    for p in (60, 64, 67):
        chords.notes.append(pretty_midi.Note(velocity=70, pitch=p, start=0.0, end=t))
    pm.instruments += [mel, chords]
    pm.write(path)


# ===========================================================================
# A) corpus_stats.py
# ===========================================================================
def test_summarize_targets_match_numpy_p20_p80():
    """Documented convention: target range = [p20, p80] of the corpus
    distribution (module docstring / summarize()'s own docstring:
    "point_targets[metric] = (p20, p80) -- nominal 60% band"). Feed
    summarize() a hand-built {metric: [values]} dict and check the derived
    range against our own numpy.percentile call on the exact same input.

    min_n=3 and bootstrap=False are passed explicitly (both are real,
    documented parameters of summarize()) so this test exercises the point-
    estimate contract directly, independent of whatever MIN_N default /
    bootstrap machinery the in-flight CI work lands on.
    """
    values_by_metric = {
        "smoke_metric_a": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        "smoke_metric_b": [10.0, 20.0, 30.0, 40.0, 50.0],
    }
    rows, point_targets, ci_targets = corpus_stats.summarize(
        values_by_metric, min_n=3, bootstrap=False
    )

    for k, raw_vals in values_by_metric.items():
        arr = np.array(raw_vals, dtype=float)
        expected_p20 = round(float(np.percentile(arr, 20)), 2)
        expected_p80 = round(float(np.percentile(arr, 80)), 2)

        assert k in point_targets
        # index rather than unpack/equate the whole tuple, so an added field
        # appended to the tuple wouldn't break this assertion.
        lo, hi = point_targets[k][0], point_targets[k][1]
        assert lo == expected_p20
        assert hi == expected_p80

        assert k in rows
        assert rows[k]["n"] == len(raw_vals)
        assert rows[k]["p20"] == expected_p20
        assert rows[k]["p80"] == expected_p80


def test_summarize_drops_metrics_below_the_minimum_sample_floor():
    """A metric with too few samples is dropped entirely rather than
    reported with a shaky range -- `min_n` is the documented, explicit knob
    for that floor (module currently defaults it to MIN_N, but the floor
    itself -- and the drop-not-guess behavior -- is the documented contract
    this test checks, independent of exactly where MIN_N is tuned)."""
    values_by_metric = {
        "too_few": [1.0, 2.0],
        "just_enough": [1.0, 2.0, 3.0],
        "plenty": [1.0, 2.0, 3.0, 4.0, 5.0],
    }
    rows, point_targets, ci_targets = corpus_stats.summarize(
        values_by_metric, min_n=3, bootstrap=False
    )

    assert "too_few" not in rows
    assert "too_few" not in point_targets
    assert "just_enough" in rows
    assert "just_enough" in point_targets
    assert "plenty" in rows
    assert "plenty" in point_targets


def test_summarize_none_values_filtered_before_the_length_check():
    """None entries are filtered out of `vals` BEFORE the minimum-sample
    check -- so they must not count towards the floor."""
    values_by_metric = {"has_nones": [1.0, None, 2.0, None, None]}
    rows, point_targets, ci_targets = corpus_stats.summarize(
        values_by_metric, min_n=3, bootstrap=False
    )
    # only 2 real values survive filtering -> dropped (< 3)
    assert "has_nones" not in rows
    assert "has_nones" not in point_targets


def test_summarize_degenerate_constant_metric_is_dropped():
    """A metric where every value is identical (e.g. the drum metrics on a
    corpus with no drum tracks) carries no calibration signal and must be
    dropped, not reported as a zero-width band."""
    values_by_metric = {
        "constant": [5.0, 5.0, 5.0, 5.0, 5.0],
        "varied": [1.0, 2.0, 3.0, 4.0, 5.0],
    }
    rows, point_targets, ci_targets = corpus_stats.summarize(
        values_by_metric, min_n=3, bootstrap=False
    )
    assert "constant" not in point_targets
    assert "varied" in point_targets


def test_summarize_empty_input_returns_empty_not_crash():
    rows, point_targets, ci_targets = corpus_stats.summarize({}, min_n=3, bootstrap=False)
    assert rows == {}
    assert point_targets == {}
    assert ci_targets == {}


def test_run_midi_mode_end_to_end(tmp_path):
    """Generate several tiny synthetic MIDI files with a proper 'melody'
    track, run run_midi_mode() end to end, and check it returns per-song
    results plus a derived target range for real metrics without raising."""
    n_songs = 4
    for i in range(n_songs):
        _make_synthetic_song_midi(
            str(tmp_path / f"song{i}.mid"), pitch_offset=i, tempo=100 + i * 5
        )

    vals, per_song, tiers = corpus_stats.run_midi_mode(str(tmp_path))

    assert len(per_song) == n_songs
    for res in per_song:
        assert "composite_score" in res
        assert "metrics" in res

    # min_n=3 explicitly overrides whatever the module's default sample-size
    # floor currently is, so this stays runnable with just a handful of
    # synthetic songs regardless of that default being retuned.
    rows, point_targets, ci_targets = corpus_stats.summarize(vals, min_n=3, bootstrap=False)
    assert len(rows) > 0
    assert len(point_targets) > 0

    # at least one metric's derived range must be a properly ordered [lo, hi]
    some_key = next(iter(point_targets))
    lo, hi = point_targets[some_key][0], point_targets[some_key][1]
    assert lo <= hi

    # spot-check that at least one genuinely melody-derived metric survived
    # summarization (i.e. this isn't just an empty/degenerate result)
    assert any(k in point_targets for k in ("pitch_range_semitones", "tempo_bpm", "onset_density"))


def test_run_midi_mode_skips_unreadable_file_and_completes(tmp_path, capsys):
    """Documented resilience: run_midi_mode() catches per-file exceptions
    and prints "[skip] <file>: <error>", then keeps going -- a single
    corrupt/unreadable .mid must not abort the whole corpus run."""
    n_good = 3
    for i in range(n_good):
        _make_synthetic_song_midi(str(tmp_path / f"song{i}.mid"), pitch_offset=i)

    corrupt_path = tmp_path / "corrupt.mid"
    corrupt_path.write_bytes(b"this is not a valid midi file at all")

    vals, per_song, tiers = corpus_stats.run_midi_mode(str(tmp_path))

    captured = capsys.readouterr()
    assert "[skip]" in captured.out
    assert len(per_song) == n_good  # corrupt file excluded, good ones kept

    # the run must still be able to summarize what it did get, without raising
    rows, point_targets, ci_targets = corpus_stats.summarize(vals, min_n=3, bootstrap=False)
    assert isinstance(rows, dict)
    assert isinstance(point_targets, dict)


# ===========================================================================
# B) qc_theorytab.py -- pure gate/validation functions
# ===========================================================================
def test_bpm_gate_match_mismatch_and_missing_metadata():
    """bpm_gate is an ADVISORY cross-check taking an ITERABLE of per-section
    tab BPMs (every section's tempo, not just the first) and returning
    (status, reason, meta_bpm) with status in {"match","skip","mismatch"}.

    Assertions here are structural + obvious-by-construction only: the gate is
    being actively de-biased, so no exact BPM_TOL threshold or pass-rate is
    pinned. An exact tempo match must always "match" and a tempo unrelated to
    the metadata at any octave/tempo fold must always "mismatch", under any
    sane tolerance.
    """
    # exact match -> "match", regardless of BPM_TOL's tuned value
    status, reason, meta_val = qc_theorytab.bpm_gate([120.0], "120")
    assert status == "match"
    assert meta_val == 120.0

    # multi-tempo transcription: ANY section matching is enough (this is the
    # documented reason the gate was demoted from hard to soft).
    status, _, _ = qc_theorytab.bpm_gate([140.0, 70.0], "140")
    assert status == "match"

    # octave/half-time folds are explicitly allowed
    assert qc_theorytab.bpm_gate([60.0], "120")[0] == "match"
    assert qc_theorytab.bpm_gate([240.0], "120")[0] == "match"

    # obviously unrelated: 120 vs 37 (and its x2/x3, /2, /3 folds) -> mismatch
    status, reason, meta_val = qc_theorytab.bpm_gate([120.0], "37")
    assert status == "mismatch"
    assert meta_val == 37.0

    # missing / unparseable metadata -- must not crash, and must be reported
    # distinctly from match/mismatch per the documented
    # ("skip", "no-metadata-bpm", None) return.
    for bad in ("", None, "not-a-number"):
        status, reason, meta_val = qc_theorytab.bpm_gate([120.0], bad)
        assert status == "skip"
        assert reason == "no-metadata-bpm"
        assert meta_val is None

    # structural invariant: always a 3-tuple with a known status vocabulary
    for args in [([120.0], "120"), ([120.0], "37"), ([120.0], ""), ([], "120")]:
        result = qc_theorytab.bpm_gate(*args)
        assert len(result) == 3
        assert result[0] in ("match", "mismatch", "skip")


def test_section_coverage_gate_requires_notes_in_both_verse_and_chorus():
    rows = [{"section_name": "Verse"}, {"section_name": "Chorus"}]
    sections_meta = [
        {"start_beat_global_s": 0.0, "end_beat_global_s": 2.0},
        {"start_beat_global_s": 2.0, "end_beat_global_s": 4.0},
    ]

    # obviously valid: a note actually falls inside each of the two sections
    covered_inst = pretty_midi.Instrument(program=0, name="melody")
    covered_inst.notes.append(pretty_midi.Note(100, 60, 0.5, 0.9))   # inside Verse
    covered_inst.notes.append(pretty_midi.Note(100, 60, 2.5, 2.9))   # inside Chorus
    status, reason = qc_theorytab.section_coverage_gate(rows, sections_meta, covered_inst)
    assert status == "pass"

    # obviously invalid / degenerate: no notes at all -> can never cover
    # either section, regardless of how the gate's internals are retuned.
    empty_inst = pretty_midi.Instrument(program=0, name="melody")
    status, reason = qc_theorytab.section_coverage_gate(rows, sections_meta, empty_inst)
    assert status == "fail"

    # empty section lists -> must not crash, degrades to "fail" (nothing to cover)
    status, reason = qc_theorytab.section_coverage_gate([], [], covered_inst)
    assert status == "fail"


def test_melody_sanity_gate_degenerate_record_never_passes():
    # a melody track with literally zero notes is the textbook degenerate
    # record -- must always fail, with the documented reason and an empty
    # detail dict, independent of the density/n_notes/range thresholds that
    # are currently being de-biased.
    empty_inst = pretty_midi.Instrument(program=0, name="melody")
    status, reason, detail = qc_theorytab.melody_sanity_gate(empty_inst, 120.0, [])
    assert status == "fail"
    assert reason == "no melody notes"
    assert detail == {}

    # structural invariant: always a 3-tuple (status, reason, detail-dict)
    assert isinstance(reason, str)
    assert isinstance(detail, dict)


def test_voice_plausibility_gate_structural_extremes():
    # no notes at all -> degenerate, must be flagged (frac 0.0 is below any
    # sane bulk-fraction threshold, so this holds regardless of retuning)
    empty_inst = pretty_midi.Instrument(program=0, name="melody")
    flagged, frac = qc_theorytab.voice_plausibility_gate(empty_inst)
    assert flagged is True
    assert frac == 0.0

    # every note squarely in-band -> frac must be exactly 1.0 by construction,
    # and a bulk-fraction gate can never reasonably flag a perfect 100% score
    inst = pretty_midi.Instrument(program=0, name="melody")
    for i in range(10):
        inst.notes.append(pretty_midi.Note(100, 60 + (i % 5), float(i), float(i) + 0.4))
    flagged, frac = qc_theorytab.voice_plausibility_gate(inst)
    assert frac == 1.0
    assert flagged is False


def test_cross_validation_gate_no_pagestats_is_a_documented_noop():
    """Signature is cross_validation_gate(melody_inst, json_paths, page_stat)
    returning (flagged, msg, detail). With no published page statistics there
    is nothing to cross-check, so the soft gate must no-op rather than flag --
    and must say so distinctly, not silently return a default."""
    inst = pretty_midi.Instrument(program=0, name="melody")
    inst.notes.append(pretty_midi.Note(100, 60, 0.0, 0.4))
    flagged, msg, detail = qc_theorytab.cross_validation_gate(inst, [], None)
    assert flagged is False
    assert msg == "no pagestats entry"
    assert detail == {}

    # a melody with no notes is likewise a documented no-op, not a crash
    empty = pretty_midi.Instrument(program=0, name="melody")
    flagged, msg, detail = qc_theorytab.cross_validation_gate(
        empty, [], {"melody_range": "C4 - C5"})
    assert flagged is False
    assert msg == "no notes to compare"

    # structural invariant: always a 3-tuple of (bool, str, dict)
    assert isinstance(flagged, bool)
    assert isinstance(msg, str)
    assert isinstance(detail, dict)


def test_range_plausibility_gate_structural_extremes():
    # No page_stat: falls back to a wide gross-artifact cap. A grotesquely
    # large computed range (10 octaves) must fail this fallback regardless
    # of exactly where that cap is currently tuned.
    ok, reason = qc_theorytab.range_plausibility_gate(120, None)
    assert ok is False

    # Exact agreement with a published Hooktheory range (0% off) must always
    # pass, regardless of what CROSS_VAL_TOL is currently set to.
    ok, reason = qc_theorytab.range_plausibility_gate(12, {"melody_range": "C4 - C5"})
    assert ok is True


# ===========================================================================
# C) compose_v8.py -- end-to-end composition run
# ===========================================================================
def test_compose_v8_end_to_end(tmp_path):
    """legacy/compose_v8.py is a deterministic, hand-authored composer (no search
    loop / iteration budget -- build() just emits one fixed arrangement), so
    there is no "smallest search budget" flag to reduce; running it once IS
    the smallest unit of work, and it completes in well under a second. Relocated
    to legacy/ by B-15 as a non-shipped fork; still smoke-run so it cannot rot."""
    out_path = tmp_path / "track_v8_smoke.mid"

    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "legacy", "compose_v8.py"), str(out_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, (
        f"compose_v8.py exited non-zero.\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    )
    assert out_path.exists()

    pm = pretty_midi.PrettyMIDI(str(out_path))
    melody_tracks = [i for i in pm.instruments if i.name == "melody" and not i.is_drum]
    assert len(melody_tracks) == 1
    assert len(melody_tracks[0].notes) > 0

    res = hitmetrics.analyze(str(out_path))
    assert isinstance(res["composite_score"], float)
    assert 0.0 <= res["composite_score"] <= 1.0
    assert res["melody_track"] == "melody"
