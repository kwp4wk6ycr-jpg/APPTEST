"""Tests for scripts/schema_mine.py (design doc 3.E schema mining).

Mirrors the module's --verify acceptance checks under pytest and adds unit
tests for the frame-key components, salience, mining/serialization, and the
riff-vs-corpus report.  The corpus tests run against the real
data/corpus_aligned.json QC subset (22 songs / 84 sections / 5,154 sounded
notes -- the pinned numbers from corpus_align.py's own verification).
"""

import json
import math
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import schema_mine as sm  # noqa: E402


def rec(sd, bar, beat, dur, chord_root=None, infl=0, octave=4):
    return sm._hand_rec(sd, bar, beat, dur, chord_root=chord_root,
                        infl=infl, octave=octave)


# ---------------------------------------------------------------------------
# Acceptance 1: transposition merge
# ---------------------------------------------------------------------------
def test_transposition_merge():
    k1, k2 = sm.verify_transposition_merge()
    assert k1 == k2


def test_transposition_merge_needs_matching_harmony():
    # Same melodic shift WITHOUT shifting the chord -> ctx differs -> split.
    seq1 = [rec(5, 0, 0, 1, 1), rec(3, 0, 1, 1, 1)]
    seq2 = [rec(6, 0, 0, 1, 1), rec(4, 0, 1, 1, 1)]  # chord stays I
    assert (sm.frame_key_from_records(seq1)
            != sm.frame_key_from_records(seq2))


# ---------------------------------------------------------------------------
# Acceptance 2: harmony split
# ---------------------------------------------------------------------------
def test_harmony_split():
    k1, k2 = sm.verify_harmony_split()
    assert k1 != k2


def test_inflection_split():
    # b7 vs natural 7 (same diatonic step from 1) must be distinct frames.
    nat = [rec(1, 0, 0, 1, 1), rec(7, 0, 1, 1, 1, octave=3)]
    flat = [rec(1, 0, 0, 1, 1), rec(7, 0, 1, 1, 1, infl=-1, octave=3)]
    assert (sm.frame_key_from_records(nat)
            != sm.frame_key_from_records(flat))


def test_nochord_context():
    k = sm.frame_key_from_records([rec(1, 0, 0, 1), rec(2, 0, 1, 1)])
    assert "|c:x,x|" in k


# ---------------------------------------------------------------------------
# Frame-key components
# ---------------------------------------------------------------------------
def test_sd_step_uses_octave():
    # 5 (oct 4) down to 6 (oct 3) is a real -6 step, not a folded +1.
    k = sm.frame_key_from_records(
        [rec(5, 0, 0, 1, octave=4), rec(6, 0, 1, 1, octave=3)])
    assert "|s:-6|" in k


def test_sd_step_octave_fold_without_octave():
    # Octave-less records fold to the nearest representative in [-3, +3]:
    # 5 -> 1 becomes +3 (up a fourth), not -4.
    k = sm.frame_key_from_records(
        [rec(5, 0, 0, 1, octave=None), rec(1, 0, 1, 1, octave=None)])
    assert "|s:+3|" in k


def test_metrical_classes_in_key():
    k = sm.frame_key_from_records(
        [rec(1, 0, 0, 0.5), rec(1, 0, 1, 0.5), rec(1, 0, 1.5, 0.5)])
    assert "|m:dso|" in k  # downbeat, strong (beat 1), offbeat (beat 1.5)


def test_rhythm_ratios_app_convention():
    # IOIs 0.5, 1.0, 0.5 -> ratios to first IOI: 1, 2, 1.
    k = sm.frame_key_from_records(
        [rec(1, 0, 0.0, 0.4), rec(1, 0, 0.5, 0.4),
         rec(1, 0, 1.5, 0.4), rec(1, 0, 2.0, 0.4)])
    assert k.endswith("|r:1,2,1")


def test_ioi_quantization_absorbs_jitter():
    # 1e-4-beat onset jitter (far below the 1/24-beat quantization bin)
    # must not split frames.
    clean = [rec(1, 0, 0.0, 0.4), rec(2, 0, 0.5, 0.4), rec(3, 0, 1.0, 0.4)]
    jitter = [rec(1, 0, 0.0001, 0.4), rec(2, 0, 0.4999, 0.4),
              rec(3, 0, 1.0001, 0.4)]
    assert (sm.frame_key_from_records(clean)
            == sm.frame_key_from_records(jitter))


def test_corpus_one_indexed_downbeat():
    # Corpus convention: beatInBar 1.0 IS the downbeat (1-indexed).
    r = rec(1, 1, 1.0, 1, 1)
    k = sm.frame_key_from_records([r, rec(1, 1, 2.0, 1, 1)],
                                  one_indexed=True)
    assert "|m:ds|" in k


# ---------------------------------------------------------------------------
# Phrase segmentation
# ---------------------------------------------------------------------------
def test_windows_do_not_cross_phrase_gap():
    # Two 2-note groups separated by a >= 1-beat silence: no 3- or 4-note
    # windows may exist.
    recs = [rec(1, 0, 0, 0.5), rec(2, 0, 0.5, 0.5),
            rec(3, 0, 2.5, 0.5), rec(4, 0, 3.0, 0.5)]
    occ, wins = sm.extract_frames(recs, min_len=2, max_len=4)
    assert wins[2] == 2 and wins[3] == 0 and wins[4] == 0


def test_rest_record_breaks_chain():
    recs = [rec(1, 0, 0, 0.5), rec(2, 0, 0.5, 0.4),
            sm._hand_rec(None, 0, 0.9, 0.1, is_rest=True),
            rec(3, 0, 1.0, 0.5)]
    occ, wins = sm.extract_frames(recs, min_len=2, max_len=3)
    assert wins[3] == 0 and wins[2] == 1


# ---------------------------------------------------------------------------
# Salience
# ---------------------------------------------------------------------------
def test_salience_formula():
    assert sm.salience(3, 7, 5) == pytest.approx(9 * 5 * math.log2(8))


def test_salience_spread_beats_single_song_repetition():
    # 20x in one song vs 5x in each of 10 songs (50 total), same length:
    # the cross-song frame must dominate.
    assert sm.salience(3, 50, 10) > sm.salience(3, 20, 1)


# ---------------------------------------------------------------------------
# Acceptance 3: track_v8 hook
# ---------------------------------------------------------------------------
def test_track_v8_hook():
    counts, expected_key = sm.verify_track_v8()
    assert counts[expected_key] == sm.TRACK_V8_EXPECTED_HOOK_COUNT == 6


# ---------------------------------------------------------------------------
# Acceptance 4: corpus mining
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def corpus_table():
    return sm.mine_frames(sm._load_qc_sections())


def test_corpus_totals(corpus_table):
    # QC subset pinned by corpus_align.py: 22 songs, 84 sections.
    assert corpus_table["nSongs"] == 22
    assert corpus_table["nSections"] == 84
    # Every window length must have been scanned, monotonically fewer
    # windows as n grows.
    wins = [corpus_table["totalWindowsByLen"][str(n)] for n in range(2, 9)]
    assert all(w > 0 for w in wins)
    assert wins == sorted(wins, reverse=True)


def test_corpus_top10_are_genre_schemata(corpus_table):
    top = sm.top_frames(corpus_table, 10)
    assert len(top) == 10
    for key, f in top:
        # A genre schema by definition spans multiple songs.
        assert f["spread"] >= 2
        assert f["count"] >= f["spread"]
        assert f["salience"] == pytest.approx(
            sm.salience(f["len"], f["count"], f["spread"]), abs=1e-3)
        met = f["metStarts"]
        assert sum(met.values()) == f["count"]


def test_frame_counts_consistent(corpus_table):
    # Sum of per-frame counts at each length == total windows at that length
    # (every window lands in exactly one frame).
    by_len = {}
    for f in corpus_table["frames"].values():
        by_len[f["len"]] = by_len.get(f["len"], 0) + f["count"]
    for n in range(2, 9):
        assert by_len[n] == corpus_table["totalWindowsByLen"][str(n)]


def test_serialization_roundtrip(tmp_path, corpus_table):
    path = str(tmp_path / "schema_frames.json")
    sm.save_table(corpus_table, path)
    loaded = sm.load_table(path)
    assert loaded["frames"] == json.loads(
        json.dumps(corpus_table["frames"]))
    assert loaded["totalWindowsByLen"] == corpus_table["totalWindowsByLen"]


def test_built_artifact_matches_live_mine(corpus_table):
    # data/schema_frames.json (the --build output) must agree with a fresh
    # mining run.
    if not os.path.exists(sm.TABLE_PATH):
        pytest.skip("run scripts/schema_mine.py --build first")
    built = sm.load_table()
    assert built["totalWindowsByLen"] == corpus_table["totalWindowsByLen"]
    assert len(built["frames"]) == len(corpus_table["frames"])


# ---------------------------------------------------------------------------
# Acceptance 5: conspicuous avoidance
# ---------------------------------------------------------------------------
def test_avoidance_synthetic():
    rep = sm.verify_avoidance()
    a = rep["avoided"][0]
    # Hand-checked math from the fixture docstring.
    assert a["corpusRate"] == 0.5
    assert a["riffWindows"] == 20
    assert a["expected"] == 10.0
    assert a["observed"] == 0
    assert a["flagged"] is True
    assert a["pZero"] == pytest.approx(0.5 ** 20, abs=1e-6)


def test_avoidance_not_flagged_when_underpowered():
    # Same corpus, riff with only 4 windows: expected = 0.5*4 = 2 < 3 ->
    # reported but NOT flagged.
    sections, _ = sm._synthetic_corpus_and_riff()
    table = sm.mine_frames(sections, min_len=3, max_len=3,
                           one_indexed=False)
    riff = []
    for i in range(4):
        riff += [rec(1, i, b, 0.5, 1) for b, sd in enumerate((1, 5, 2))
                 for _ in [0]][:0] or [
            rec(sd, i, b, 0.5, 1) for b, sd in enumerate((1, 5, 2))]
    rep = sm.riff_frames(riff, table, top_n_avoid=1)
    a = rep["avoided"][0]
    assert a["expected"] == pytest.approx(2.0)
    assert a["flagged"] is False


def test_riff_frames_shared_and_novel():
    sections, riff = sm._synthetic_corpus_and_riff()
    table = sm.mine_frames(sections, min_len=3, max_len=3,
                           one_indexed=False)
    # A riff that USES schema A twice plus one novel chain.
    using = ([rec(sd, 0, b, 0.5, 1) for b, sd in enumerate((3, 2, 1))]
             + [rec(sd, 1, b, 0.5, 1) for b, sd in enumerate((3, 2, 1))]
             + [rec(sd, 2, b, 0.5, 1) for b, sd in enumerate((7, 3, 6))])
    rep = sm.riff_frames(using, table, top_n_avoid=1)
    shared_keys = {d["key"] for d in rep["shared"]}
    schema_a = sm.frame_key_from_records(
        [rec(sd, 0, b, 0.5, 1) for b, sd in enumerate((3, 2, 1))])
    assert schema_a in shared_keys
    assert rep["riffFrameCounts"][schema_a] == 2
    assert len(rep["novel"]) == 1 and rep["novel"][0]["riffCount"] == 1
    # Schema A is used, so it cannot appear in the avoided list.
    assert all(d["key"] != schema_a for d in rep["avoided"])
