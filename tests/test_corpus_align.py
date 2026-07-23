"""
Tests for scripts/corpus_align.py.

Re-derives the pinned ground-truth totals (reports/theory_analysis_design.md
section 2 — independently measured from data/theorytab_raw) from the cached
data/corpus_aligned.json and fails loudly on any mismatch:

  1. 6,724 total note events, 142 rests -> 6,582 sounded records.
  2. Chromatic inflection tally over sounded notes.
  3. Borrowed-chord, applied-chord, and chord-type tallies.

Plus contract checks: every record carries exactly the pinned schema keys,
isChordTone/chordFactor are still null placeholders (nct_classify.py owns
them), and a hand-verified spot check of the alex-warren__ordinary__Verse
join against the raw Theorytab JSON.

Run scripts/corpus_align.py first if data/corpus_aligned.json is missing.
"""
import json
import os
from collections import Counter

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_PATH = os.path.join(ROOT, "data", "corpus_aligned.json")

# Pinned ground truth — see reports/theory_analysis_design.md section 2.
EXPECTED_TOTAL_EVENTS = 6724
EXPECTED_RESTS = 142
EXPECTED_SOUNDED = 6582
EXPECTED_CHROMATIC = {
    "b6": 31, "#7": 8, "#5": 6, "b3": 6, "#3": 6,
    "#1": 3, "b5": 3, "b1": 2, "#4": 1, "#2": 1,
}
EXPECTED_BORROWED = {
    "major": 33, "minor": 14, "dorian": 9,
    "harmonicMinor": 3, "phrygianDominant": 1,
}
EXPECTED_APPLIED5 = 30
EXPECTED_CHORD_TYPES = {5: 926, 7: 429, 11: 39, 9: 35, 13: 1}

SCHEMA_KEYS = {
    "sd", "inflection", "pc", "octave", "bar", "beatInBar", "durBeats",
    "isRest", "chordRootSd", "chordType", "chordInversion", "chordBorrowed",
    "chordApplied", "intervalAboveChordRoot", "isChordTone", "chordFactor",
}


@pytest.fixture(scope="module")
def corpus():
    if not os.path.exists(CACHE_PATH):
        pytest.fail(
            f"{CACHE_PATH} missing — run `python3 scripts/corpus_align.py` first"
        )
    with open(CACHE_PATH) as fh:
        return json.load(fh)


def all_records(corpus):
    for sec in corpus["sections"].values():
        for rec in sec["records"]:
            yield rec


def test_event_totals(corpus):
    total = sum(1 for _ in all_records(corpus))
    rests = sum(1 for r in all_records(corpus) if r["isRest"])
    assert total == EXPECTED_TOTAL_EVENTS, (
        f"total note events {total} != pinned {EXPECTED_TOTAL_EVENTS}")
    assert rests == EXPECTED_RESTS, (
        f"rests {rests} != pinned {EXPECTED_RESTS}")
    assert total - rests == EXPECTED_SOUNDED


def test_chromatic_inflection_tally(corpus):
    tally = Counter()
    for r in all_records(corpus):
        if not r["isRest"] and r["inflection"]:
            label = ("#" if r["inflection"] > 0 else "b") * abs(r["inflection"])
            tally[f"{label}{r['sd']}"] += 1
    assert dict(tally) == EXPECTED_CHROMATIC, (
        f"chromatic tally {dict(tally)} != pinned {EXPECTED_CHROMATIC}")


def test_chord_tallies(corpus):
    borrowed, types = Counter(), Counter()
    applied5 = 0
    for sec in corpus["sections"].values():
        for c in sec["chords"]:
            types[c["type"]] += 1
            if c["borrowed"]:
                borrowed[c["borrowed"]] += 1
            if c["applied"] == 5:
                applied5 += 1
    assert dict(borrowed) == EXPECTED_BORROWED
    assert applied5 == EXPECTED_APPLIED5
    assert {int(k): v for k, v in types.items()} == EXPECTED_CHORD_TYPES


def test_pinned_schema_and_placeholders(corpus):
    for r in all_records(corpus):
        assert set(r.keys()) == SCHEMA_KEYS
        assert r["isChordTone"] is None and r["chordFactor"] is None
        if r["isRest"]:
            assert r["sd"] is None and r["pc"] is None
            assert r["chordRootSd"] is None
        elif r["chordRootSd"] is not None:
            assert 1 <= r["chordRootSd"] <= 7
            assert r["intervalAboveChordRoot"] == (r["sd"] - r["chordRootSd"]) % 7
            assert 0 <= r["intervalAboveChordRoot"] <= 6
        if not r["isRest"]:
            assert 1 <= r["sd"] <= 7
            assert 0 <= r["pc"] <= 11
        assert r["bar"] >= 1
        assert 1 <= r["beatInBar"]


def test_qc_flag_covers_22_songs(corpus):
    assert len(corpus["qcPassedSongs"]) == 22
    passed_sections = [s for s in corpus["sections"].values() if s["qcPassed"]]
    assert {s["songKey"] for s in passed_sections} == set(corpus["qcPassedSongs"])


def test_spot_check_ordinary_verse(corpus):
    """Hand-verified against data/theorytab_raw/alex-warren__ordinary__Verse
    __RzojMM-lAxD.json: D major, 12/8 (numBeats=12), first chord ii (root 2)
    spans beats 1-24; first note sd '6' at beat 1 for 2 beats, octave -2."""
    sec = corpus["sections"]["alex-warren__ordinary__Verse__RzojMM-lAxD"]
    assert sec["qcPassed"] is False  # Ordinary failed QC (melody-density gate)
    r0 = sec["records"][0]
    assert r0["sd"] == 6 and r0["inflection"] == 0
    assert r0["pc"] == 11  # 6th degree of D major = B
    assert r0["bar"] == 1 and r0["beatInBar"] == 1 and r0["durBeats"] == 2
    assert r0["chordRootSd"] == 2 and r0["chordType"] == 5
    assert r0["intervalAboveChordRoot"] == 4  # 6̂ over ii root = a fifth above
    # Note at beat 4 (sd '1', octave -1) still under the same ii chord.
    r2 = sec["records"][2]
    assert r2["sd"] == 1 and r2["octave"] == -1 and r2["beatInBar"] == 4
    assert r2["chordRootSd"] == 2 and r2["intervalAboveChordRoot"] == 6
