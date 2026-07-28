#!/usr/bin/env python3
"""
tests/test_compose.py -- acceptance gate for scripts/compose.py, and the place
the ROADMAP Phase 4 exit criteria are actually enforced:

    "generated output shows measurable motivic relation between sections and
     identical hooks across choruses, without hand-authoring"

Both are checked by RE-DERIVING from the output. test_hook_is_identical_across
_choruses reads the notes back and compares them; it does not check that
retime() was called. The difference matters: a test that asserts the code path
passes on a retime() that returns its input unchanged, which is exactly the
shape of the dead voice-leading gate Phase 1.2 found (identity preservation
alone is satisfiable by doing nothing).

test_no_hardcoded_note_tables is the Phase 3 guard extended upward -- the
composer must contain no literal pitch or section table either, or "generated
from corpus models" quietly stops being true one convenience constant at a time.

These tests generate real songs and are the slowest in the suite; attempts are
kept low deliberately, since correctness of the wiring does not depend on how
many rejection-sampling draws each section got.
"""
import ast
import collections
import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import compose  # noqa: E402
import form  # noqa: E402
import melody_gen  # noqa: E402
import motif  # noqa: E402

CORPUS = os.path.join(HERE, "..", "data", "corpus_aligned.json")
MODEL = os.path.join(HERE, "..", "data", "ppm_model.json")
pytestmark = pytest.mark.skipif(
    not (os.path.exists(CORPUS) and os.path.exists(MODEL)),
    reason="corpus_aligned.json or ppm_model.json not present")

ATTEMPTS = 2


@pytest.fixture(scope="module")
def song():
    records, info = compose.compose(seed=0, attempts=ATTEMPTS)
    return records, info, compose.measure(records, info)


# ---------------------------------------------------------------------------
# 1. THE EXIT CRITERIA
# ---------------------------------------------------------------------------
def test_hook_is_identical_across_choruses(song):
    """Exit criterion 1, re-derived from the notes.

    Every literal-repeat slot must be note-identical to its statement at
    section-local time. Compares onset, duration, degree, inflection and
    octave -- not the whole record dict, because chord-context fields
    legitimately differ when the same tune sits over a re-derived chord record.
    """
    _records, info, m = song
    ok, checked = m["literalRepeatsIdentical"]
    assert checked >= 2, "the form must contain at least two literal repeats"
    assert ok == checked, f"only {ok}/{checked} literal repeats were identical"


def test_the_shipped_scorer_finds_the_hook_in_every_chorus(song):
    """Exit criterion 1, independently.

    hitmetrics.hook_metrics() knows nothing about slots, materialIds or
    retiming -- it counts occurrences of the most frequent interval+rhythm
    5-gram in the rendered MIDI. If the choruses really are the same tune, it
    finds at least one occurrence per chorus.
    """
    _records, _info, m = song
    assert m["nHookSlots"] >= 2
    assert m["hookOccurrences"] >= m["nHookSlots"], (
        f"{m['hookOccurrences']} hook occurrences for "
        f"{m['nHookSlots']} literal-repeat slots")


def test_varied_sections_are_related_but_not_identical(song):
    """Exit criterion 2. A' must be a VARIATION: measurably related to A, and
    measurably not a copy of it."""
    _records, _info, m = song
    assert m["varied"], "the form must contain at least one varied repeat"
    for v in m["varied"]:
        assert not v["identical"], (
            f"{v['label']} variant {v['variant']} is note-identical to its "
            f"statement -- that is a literal repeat, not a variation")
        assert v["contourSimilarity"] is not None
        assert 0.0 < v["contourSimilarity"] < 1.0, (
            f"contour similarity {v['contourSimilarity']} is degenerate")


def test_varied_sections_report_a_named_relation(song):
    """'Measurable motivic relation' means motif.relation() can name it from
    the notes alone, not that the generator logged what it did."""
    _records, _info, m = song
    for v in m["varied"]:
        named = sum(c for k, c in v["relations"].items() if k != "unrelated")
        total = sum(v["relations"].values())
        assert named > total / 2, (
            f"{v['label']}: only {named}/{total} cells carry a named relation")


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_exit_criteria_hold_across_seeds(seed):
    """Not a property of one lucky draw."""
    records, info = compose.compose(seed=seed, attempts=ATTEMPTS)
    m = compose.measure(records, info)
    ok, checked = m["literalRepeatsIdentical"]
    assert ok == checked and checked >= 2
    assert m["hookOccurrences"] >= m["nHookSlots"]
    assert all(not v["identical"] for v in m["varied"])


# ---------------------------------------------------------------------------
# 2. No hand-authoring
# ---------------------------------------------------------------------------
def test_no_hardcoded_note_tables():
    """The Phase 3 guard, extended to the composer.

    compose_v9.py was six hardcoded (pitch, beat) tables and a fixed 12-entry
    SECTIONS list. Nothing here may reintroduce either. A list of >= 8 numeric
    literals is the tell for both.
    """
    src = open(os.path.join(HERE, "..", "scripts", "compose.py")).read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.List, ast.Tuple)):
            continue
        nums = [e for e in node.elts
                if isinstance(e, ast.Constant) and isinstance(e.value, (int, float))]
        assert len(nums) < 8, (
            f"line {node.lineno}: a literal table of {len(nums)} numbers looks "
            f"like a hardcoded note or section table")


def test_the_form_comes_from_form_py_not_a_literal():
    """The section sequence must be sampled, not written down here.

    'Bridge' is the one label compose.py may name, and only in the harmony
    choice: the bridge is where the founding thesis's one surprise chord
    belongs, which is a musical decision about a section type rather than a
    piece of the sequence. Every other label naming would mean the composer had
    started to own the form, which is form.py's job.
    """
    src = open(os.path.join(HERE, "..", "scripts", "compose.py")).read()
    assert "form.sample_form" in src
    tree = ast.parse(src)
    named = {n.value for n in ast.walk(tree)
             if isinstance(n, ast.Constant) and isinstance(n.value, str)
             and n.value in {"Verse", "Chorus", "Pre-Chorus", "Intro",
                             "Outro", "Bridge", "Solo", "Instrumental"}}
    assert named <= {"Bridge"}, (
        f"compose.py names section types {sorted(named - {'Bridge'})} "
        f"literally; form.py owns the sequence")


# ---------------------------------------------------------------------------
# 3. Structure of the output
# ---------------------------------------------------------------------------
def test_records_are_sorted_and_inside_the_form(song):
    records, info, _m = song
    t = [r["bar"] * 4 + r["beatInBar"] for r in records]
    assert t == sorted(t)
    assert all(0 <= r["bar"] < info["nBars"] for r in records)


def test_every_slot_receives_notes(song):
    records, info, _m = song
    for s in info["sections"]:
        got = [r for r in records
               if s["startBar"] <= r["bar"] < s["startBar"] + s["bars"]]
        assert got, f"{s['label']} at bar {s['startBar']} is empty"


def test_development_never_changes_the_note_count(song):
    """Every transformation is one record per onset, so a developed section
    must have exactly as many notes as its statement. A mismatch means a cell
    was dropped rather than developed -- which windows()'s default min_notes=3
    would do silently on a sparse section."""
    _records, info, _m = song
    for s in info["sections"]:
        if s["dev"]["kind"] != "developed":
            continue
        base = next(x for x in info["sections"]
                    if x["materialId"] == s["materialId"] and x["variant"] == 0)
        assert s["nNotes"] == base["nNotes"]


def test_sparse_cells_are_passed_through_not_dropped():
    """The latent bug the dense generated rhythms were hiding. A section whose
    cells fall below motif.MIN_CELL_NOTES must keep all its notes."""
    rng = random.Random(0)
    sparse = [{"bar": b, "beatInBar": 0.0, "durBeats": 1.0, "sd": 1,
               "inflection": 0, "octave": 0, "chordRootSd": 1,
               "intervalAboveChordRoot": 0, "isRest": False}
              for b in range(8)]                      # 1 note per bar, 2 per cell
    out, log = compose.develop_section(
        rng, sparse, {"label": "Verse"},
        lambda bar, beat: (1, 5), None, "major", None)
    assert len(out) == len(sparse)
    assert log["sparseCells"] == 4


def test_chords_restart_at_each_section(song):
    """A loop indexed on the ABSOLUTE bar arrives at each chorus rotated,
    because sections are whole 2-bar cells but not whole 4-bar loops. A retimed
    melody would then meet chords it was not written against, and the NCT
    guarantee would be describing a progression that is not playing.

    Asserted on the RENDERED chords, not on the plan: two literal chorus
    repeats must produce the same pitches in the same order at the same
    section-local times. An absolute-bar index breaks this the moment a chorus
    starts at a bar that is not a multiple of LOOP_BARS, which the fixture's
    form does -- checked here as the premise, so the test cannot pass by never
    exercising the case.
    """
    records, info, _m = song
    chorus = [s for s in info["sections"] if s["label"] == "Chorus"]
    assert len({tuple(s["loop"]) for s in chorus}) == 1, \
        "every chorus must use the same loop"
    offset = [s for s in chorus if s["startBar"] % compose.LOOP_BARS != 0]
    assert offset, ("premise: at least one chorus must start off the loop grid "
                    "for this test to discriminate")

    pm = compose.render(records, info)
    chords = pm.instruments[1]
    spb = 60.0 / info["bpm"]

    def local_chords(s):
        lo = s["startBar"] * 4 * spb
        hi = (s["startBar"] + s["bars"]) * 4 * spb
        return sorted((round(n.start - lo, 6), round(n.end - lo, 6), n.pitch)
                      for n in chords.notes if lo - 1e-6 <= n.start < hi - 1e-6)

    first = local_chords(chorus[0])
    assert first, "the chorus has no chords under it"
    for s in chorus[1:]:
        assert local_chords(s) == first, (
            f"chorus at bar {s['startBar']} has different chords from the "
            f"chorus at bar {chorus[0]['startBar']}")


def test_same_material_gets_the_same_harmony(song):
    _records, info, _m = song
    by = collections.defaultdict(set)
    for s in info["sections"]:
        by[s["materialId"]].add(tuple(s["loop"]))
    for mid, loops in by.items():
        assert len(loops) == 1, f"{mid} got {len(loops)} different loops"


# ---------------------------------------------------------------------------
# 4. Cadence targeting is wired, and does something
# ---------------------------------------------------------------------------
def test_cadence_targeting_reaches_the_sampler():
    """The diagnostic counts phrase-final onsets that were re-weighted. Zero
    means the parameter was threaded but never applied -- a wiring failure that
    looks exactly like a working feature from the outside."""
    model = melody_gen.load_model()
    cad = form.cadence_targets("Chorus")
    onsets = [{"bar": 0, "beatInBar": float(b), "durBeats": 1.0}
              for b in range(4)]
    _recs, diag = melody_gen.sample_pitches(
        random.Random(0), onsets, lambda bar, beat: (1, 5), model, cadence=cad)
    assert diag["cadence_onsets"] >= 1


def test_cadence_targeting_changes_what_is_sung():
    """Reaching the sampler is not the same as affecting it. A weight applied
    at the wrong point -- after the sample, or to a copy -- would still tick
    the diagnostic. This forces a degree the corpus never lands on and requires
    the output to move.
    """
    model = melody_gen.load_model()
    onsets = [{"bar": 0, "beatInBar": float(b) / 2, "durBeats": 0.5}
              for b in range(8)]
    chord_at = (lambda bar, beat: (1, 5))
    plain, _ = melody_gen.sample_pitches(random.Random(11), onsets, chord_at,
                                         model)
    skewed, _ = melody_gen.sample_pitches(
        random.Random(11), onsets, chord_at, model,
        cadence={"weights": {d: (1.0 if d == 2 else 0.0) for d in range(1, 8)},
                 "strength": 8.0})
    assert [r["sd"] for r in plain] != [r["sd"] for r in skewed], \
        "a cadence weight concentrated on one degree changed nothing"
    assert skewed[-1]["sd"] == 2, \
        f"the phrase-final note should have been pulled to 2, got {skewed[-1]['sd']}"


def test_cadence_off_leaves_the_sampler_untouched():
    """The default must be byte-identical to pre-4.3 behaviour."""
    model = melody_gen.load_model()
    onsets = [{"bar": 0, "beatInBar": float(b) / 2, "durBeats": 0.5}
              for b in range(8)]
    a, da = melody_gen.sample_pitches(random.Random(5), onsets,
                                      lambda bar, beat: (1, 5), model)
    b, db = melody_gen.sample_pitches(random.Random(5), onsets,
                                      lambda bar, beat: (1, 5), model,
                                      cadence=None)
    assert [r["sd"] for r in a] == [r["sd"] for r in b]
    assert da["cadence_onsets"] == db["cadence_onsets"] == 0


def test_landing_degrees_uses_the_projects_phrase_definition():
    """Measuring generated landings under a different phrase rule than the
    target was derived under compares two different things and looks like a
    result."""
    src = open(os.path.join(HERE, "..", "scripts", "compose.py")).read()
    assert "from ic_profile import phrases_of" in src


# ---------------------------------------------------------------------------
# 5. The prefix seam
# ---------------------------------------------------------------------------
def test_outcome_label_round_trips():
    """A prefix encoded differently from the way it is decoded would feed the
    PPM a context the model never saw, and fail silently as a mild loss of
    accuracy rather than as an error."""
    for o in melody_gen.OUTCOMES:
        _semis, degree, infl = melody_gen._outcome_semitones(o, "major")
        assert melody_gen._outcome_of({"sd": degree, "inflection": infl}) == o


def test_prefix_is_not_echoed_into_the_output():
    """sample_pitches returns only the notes it chose; the caller already holds
    the prefix. Returning it would duplicate the head of every tail variation."""
    model = melody_gen.load_model()
    onsets = [{"bar": 0, "beatInBar": float(b), "durBeats": 1.0}
              for b in range(4)]
    prefix = [{"bar": 0, "beatInBar": 0.0, "durBeats": 1.0, "sd": 1,
               "inflection": 0, "octave": 0, "chordRootSd": 1,
               "intervalAboveChordRoot": 0, "isRest": False}]
    recs, diag = melody_gen.sample_pitches(
        random.Random(0), onsets, lambda bar, beat: (1, 5), model,
        prefix=prefix)
    assert len(recs) == len(onsets)
    assert diag["nPrefix"] == 1


def test_prefix_seeds_the_leap_budget():
    """The prefix must spend the constraints it used. Leaving the budget empty
    would let a resampled tail re-use leap sizes the head already paid for."""
    model = melody_gen.load_model()
    onsets = [{"bar": 0, "beatInBar": float(b), "durBeats": 1.0}
              for b in range(3)]
    prefix = [{"bar": 0, "beatInBar": 0.0, "durBeats": 1.0, "sd": 1,
               "inflection": 0, "octave": 0, "chordRootSd": 1,
               "intervalAboveChordRoot": 0, "isRest": False},
              {"bar": 0, "beatInBar": 1.0, "durBeats": 1.0, "sd": 6,
               "inflection": 0, "octave": 0, "chordRootSd": 1,
               "intervalAboveChordRoot": 5, "isRest": False}]
    _recs, diag = melody_gen.sample_pitches(
        random.Random(0), onsets, lambda bar, beat: (1, 5), model,
        prefix=prefix)
    assert diag["distinctLeapSizes"], \
        "the 1->6 leap in the prefix should be on the budget"


# ---------------------------------------------------------------------------
# 6. Rendering and reporting
# ---------------------------------------------------------------------------
def test_render_produces_melody_and_chords(song):
    records, info, _m = song
    pm = compose.render(records, info)
    assert len(pm.instruments) == 2
    assert pm.instruments[0].notes and pm.instruments[1].notes
    assert pm.get_end_time() > 0


def test_report_states_both_criteria(song):
    records, info, m = song
    text = compose.report(records, info, m)
    assert "EXIT CRITERIA" in text
    assert "literal repeats note-identical" in text
    assert "hook occurrences" in text
