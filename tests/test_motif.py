#!/usr/bin/env python3
"""
tests/test_motif.py -- acceptance gate for scripts/motif.py, the ROADMAP 4.2
transformation algebra.

Two things here are worth more than the rest.

test_relation_prefers_tail_varied_over_rhythm_kept guards a defect that shipped
and was caught by running the composer rather than by reading the code: every
transformation in this module preserves the onsets, so a tail variation always
satisfies "same rhythm" too, and an ordering that tested the coarser relation
first reported three applied tail variations as five rhythm_kepts. The
transformation had been applied correctly; only the re-derivation was wrong,
which is the failure mode that makes a measurement agree with a bug.

test_every_transformation_preserves_onsets pins the property the above depends
on, and that Phase 3.2's five structural metrics depend on: a developed section
inherits its parent's in-band rhythm by construction. If a future
transformation breaks it, that guarantee is void everywhere downstream and this
is the test that says so.
"""
import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import motif  # noqa: E402

CORPUS = os.path.join(HERE, "..", "data", "corpus_aligned.json")
needs_corpus = pytest.mark.skipif(not os.path.exists(CORPUS),
                                  reason="corpus_aligned.json not present")


def rec(bar, beat, sd, dur=0.5, octave=0, infl=0):
    return {"bar": bar, "beatInBar": beat, "durBeats": dur, "sd": sd,
            "inflection": infl, "octave": octave, "chordRootSd": 1,
            "intervalAboveChordRoot": (sd - 1) % 7, "isRest": False}


def cell(degrees, start_bar=0, step=0.5):
    """A cell of `degrees` at a fixed step, inside `start_bar`."""
    out = []
    t = 0.0
    for d in degrees:
        out.append(rec(start_bar + int(t // 4), t % 4, d, dur=step))
        t += step
    return out


# ---------------------------------------------------------------------------
# 1. Features
# ---------------------------------------------------------------------------
def test_degree_position_spans_octaves():
    assert motif.degree_position({"sd": 1, "octave": 0}) == 0
    assert motif.degree_position({"sd": 1, "octave": 1}) == 7
    assert motif.degree_position({"sd": 3, "octave": -1}) == -5


def test_cell_features_are_relative_to_the_cells_own_first_note():
    """Two cells at different points in the song must compare as SHAPES."""
    a = motif.cell_features(cell([1, 2, 3], start_bar=0))
    b = motif.cell_features(cell([1, 2, 3], start_bar=6))
    assert a["steps"] == b["steps"] == [1, 1]
    assert a["iois"] == b["iois"]
    assert a["onsets"] == b["onsets"] == [0, 2, 4]


def test_lcs_similarity_tolerates_an_inserted_passing_note():
    """The reason _seq_sim is LCS and not positional: one extra note shifts
    every later element, and a positional comparison scores an obvious variant
    near zero."""
    a = motif.cell_features(cell([1, 3, 5, 6]))
    b = motif.cell_features(cell([1, 2, 3, 5, 6]))
    assert motif._seq_sim(a["steps"], b["steps"]) >= 0.5


def test_similarity_is_symmetric_and_bounded():
    a = motif.cell_features(cell([1, 2, 3, 4]))
    b = motif.cell_features(cell([5, 4, 3, 1]))
    s = motif.similarity(a, b)
    assert 0.0 <= s <= 1.0
    assert s == pytest.approx(motif.similarity(b, a))


def test_identical_cells_score_one():
    a = motif.cell_features(cell([1, 2, 3, 4]))
    assert motif.similarity(a, a) == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# 2. The transformations
# ---------------------------------------------------------------------------
def test_retime_moves_bars_and_changes_nothing_else():
    c = cell([1, 2, 3, 4])
    moved = motif.retime(c, 8)
    assert [r["bar"] for r in moved] == [r["bar"] + 8 for r in c]
    for a, b in zip(c, moved):
        assert {k: v for k, v in a.items() if k != "bar"} == \
               {k: v for k, v in b.items() if k != "bar"}


def test_transpose_diatonic_keeps_the_step_sequence():
    c = cell([1, 2, 3, 5])
    t = motif.transpose_diatonic(c, 2)
    assert motif.cell_features(c)["steps"] == motif.cell_features(t)["steps"]
    assert motif.cell_features(t)["startDegree"] == \
        motif.cell_features(c)["startDegree"] + 2


def test_transpose_diatonic_drops_inflection():
    """A diatonic transposition is defined by scale membership: a b6 does not
    transpose to a b7, it transposes to whatever the scale puts there. The loss
    is real and deliberate -- see transpose_diatonic's docstring."""
    c = [rec(0, 0.0, 6, infl=-1)]
    assert motif.transpose_diatonic(c, 1)[0]["inflection"] == 0


def test_transpose_diatonic_recomputes_the_chord_interval():
    c = [rec(0, 0.0, 1)]
    t = motif.transpose_diatonic(c, 2)
    assert t[0]["intervalAboveChordRoot"] == (t[0]["sd"] - 1) % 7


@pytest.mark.parametrize("kind", motif.TRANSFORMS)
def test_every_transformation_preserves_onsets(kind):
    """The property Phase 3.2's five structural metrics rest on.

    onset_density, syncopation_index, dur_cv, mean_legato_ratio and
    pct_staccato are functions of onset times alone, and melody_gen guarantees
    them by keeping only a rhythm already in band. A developed section inherits
    that guarantee ONLY because every transformation here reuses the onsets. A
    new transformation that resampled rhythm would void it silently for every
    section after the first.
    """
    c = cell([1, 2, 3, 5, 4])
    dev = motif.develop(c, kind, steps=1,
                        resample=lambda onsets, prefix: [
                            rec(o["bar"], o["beatInBar"], 2, o["durBeats"])
                            for o in onsets])
    got = [(r["bar"], r["beatInBar"], r["durBeats"]) for r in dev]
    want = [(r["bar"], r["beatInBar"], r["durBeats"]) for r in c]
    assert got == want


def test_rhythm_kept_asks_the_resampler_for_every_onset():
    c = cell([1, 2, 3, 5])
    seen = {}

    def resample(onsets, prefix):
        seen["n"], seen["prefix"] = len(onsets), len(prefix)
        return [rec(o["bar"], o["beatInBar"], 7, o["durBeats"]) for o in onsets]

    out = motif.develop(c, "rhythm_kept", resample=resample)
    assert seen == {"n": 4, "prefix": 0}
    assert [r["sd"] for r in out] == [7, 7, 7, 7]


def test_tail_varied_holds_the_head_and_passes_it_as_the_prefix():
    """The prefix is what lets the resampler keep its PPM context and its NCT
    obligations continuous instead of restarting mid-cell."""
    c = cell([1, 2, 3, 5, 4])
    seen = {}

    def resample(onsets, prefix):
        seen["onsets"], seen["prefix"] = len(onsets), [r["sd"] for r in prefix]
        return [rec(o["bar"], o["beatInBar"], 7, o["durBeats"]) for o in onsets]

    out = motif.develop(c, "tail_varied", resample=resample)
    k = max(1, int(round(5 * motif.TAIL_KEEP_FRACTION)))
    assert seen["prefix"] == [1, 2, 3][:k]
    assert seen["onsets"] == 5 - k
    assert [r["sd"] for r in out][:k] == [1, 2, 3][:k]
    assert [r["sd"] for r in out][k:] == [7] * (5 - k)


def test_transformations_needing_a_resampler_say_so():
    c = cell([1, 2, 3, 5])
    for kind in ("rhythm_kept", "tail_varied"):
        with pytest.raises(ValueError, match="resample"):
            motif.develop(c, kind)


def test_unknown_transformation_names_the_supported_set():
    with pytest.raises(ValueError, match="corpus-supported"):
        motif.develop(cell([1, 2, 3]), "inversion", resample=lambda o, p: [])


def test_the_absent_devices_are_absent_on_purpose():
    """Inversion / retrograde / augmentation / diminution are 0.0% in the
    corpus. Implementing one and never selecting it reads as capability and
    measures as nothing, so they must not appear in TRANSFORMS."""
    for absent in ("inversion", "retrograde", "augmentation", "diminution"):
        assert absent not in motif.TRANSFORMS


# ---------------------------------------------------------------------------
# 3. relation() -- the re-derivation
# ---------------------------------------------------------------------------
def test_relation_names_a_literal_repeat():
    c = cell([1, 3, 5, 6])
    assert motif.relation(c, motif.retime(c, 4)) == "literal"


def test_relation_names_a_transposition():
    c = cell([1, 3, 5, 6])
    assert motif.relation(c, motif.transpose_diatonic(c, 2)) == "transposed"


def test_relation_names_rhythm_kept_when_the_contour_is_unrelated():
    a = cell([1, 3, 5, 6])
    b = cell([6, 2, 7, 1])
    assert motif.relation(a, b) == "rhythm_kept"


def test_relation_prefers_tail_varied_over_rhythm_kept():
    """THE REGRESSION. Both relations hold for a generated tail variation --
    the head matches AND the rhythm matches, because the algebra preserves
    onsets. Reporting the coarser one loses the fact that the head matched, and
    it did: a compose.py run showed three applied tail variations coming back
    as five rhythm_kepts. The more specific relation must win.
    """
    a = cell([1, 2, 3, 4, 5, 6])
    b = cell([1, 2, 3, 4, 2, 7])          # first four steps shared, tail differs
    fa, fb = motif.cell_features(a), motif.cell_features(b)
    assert fa["iois"] == fb["iois"], "premise: the rhythm is identical"
    assert fa["steps"] != fb["steps"], "premise: the contour is not"
    assert motif.relation(a, b) == "tail_varied"


def test_relation_says_unrelated_when_nothing_holds():
    a = cell([1, 3, 5, 6], step=0.5)
    b = cell([6, 2, 7, 1], step=0.75)
    assert motif.relation(a, b) == "unrelated"


def test_label_pair_stays_multi_label():
    """relation() is exclusive and ordered; _label_pair() is neither, because
    the corpus measurement counts every relation that holds. They are not
    duplicates and must not be collapsed."""
    a = motif.cell_features(cell([1, 2, 3, 4, 5, 6]))
    b = motif.cell_features(cell([1, 2, 3, 4, 2, 7]))
    labels = motif._label_pair(a, b, adjacent=True)
    assert "tail_varied" in labels and "rhythm_kept" in labels


# ---------------------------------------------------------------------------
# 4. Windows and the section statistic
# ---------------------------------------------------------------------------
def test_windows_drops_sparse_cells_by_default():
    """Correct for measuring -- a two-note cell's similarity carries no
    information. compose.develop_section must therefore NOT use the default,
    or it silently drops those notes from its output."""
    sparse = [rec(0, 0.0, 1), rec(0, 2.0, 3)]
    assert motif.windows(sparse) == []
    assert len(motif.windows(sparse, min_notes=1)) == 1


def test_section_repetition_is_one_for_a_looped_cell():
    c = cell([1, 3, 5, 6])
    looped = c + motif.retime(c, 2) + motif.retime(c, 4)
    rep = motif.section_repetition(looped)
    assert rep["max"] == pytest.approx(1.0)
    assert rep["mean"] == pytest.approx(1.0)


def test_section_repetition_is_unscorable_below_two_windows():
    """None rather than 0.0: a section with one cell has no repetition
    STATISTIC, which must not sort as perfect repetition."""
    rep = motif.section_repetition(cell([1, 3, 5, 6]))
    assert rep["max"] is None and rep["nPairs"] == 0


def test_repetition_cost_is_none_when_unscorable():
    out = motif.repetition_cost(cell([1, 3, 5, 6]),
                                profile={"maxBand": (0.7, 1.0),
                                         "meanBand": (0.4, 0.7)})
    assert out["cost"] is None


def test_repetition_cost_is_two_sided():
    """A section whose MAX is low has no hook; one whose MEAN is high is one
    cell looped eight times. Bounding only the max is the Goodhart hole."""
    profile = {"maxBand": (0.7, 0.9), "meanBand": (0.4, 0.6)}
    c = cell([1, 3, 5, 6])
    looped = c + motif.retime(c, 2) + motif.retime(c, 4)
    over = motif.repetition_cost(looped, profile=profile)
    assert over["maxCost"] > 0 and over["meanCost"] > 0, \
        "an all-identical section must be penalised at BOTH ends"


def test_hinge_is_flat_inside_the_band():
    assert motif._hinge(0.5, (0.4, 0.6)) == 0.0
    assert motif._hinge(0.4, (0.4, 0.6)) == 0.0
    assert motif._hinge(0.3, (0.4, 0.6)) == pytest.approx(0.5)
    assert motif._hinge(0.8, (0.4, 0.6)) == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# 5. Against the corpus
# ---------------------------------------------------------------------------
@needs_corpus
def test_corpus_repetition_profile_is_a_real_band():
    p = motif.corpus_repetition_profile()
    assert p["n"] >= 50
    assert 0.0 <= p["maxBand"][0] < p["maxBand"][1] <= 1.0
    assert 0.0 <= p["meanBand"][0] < p["meanBand"][1] <= 1.0
    assert p["maxBand"][0] > p["meanBand"][0], \
        "the max band must sit above the mean band or the two say the same thing"


@needs_corpus
def test_corpus_transform_weights_match_the_measurement():
    """The table is P(relation | related), and it must stay that. An earlier
    version held section-PRESENCE rates and described them in the comment as
    pair rates -- two wrong labels for numbers that happened to land close to
    the right ones. This recomputes the conditional and pins it.
    """
    m = motif.measure_transform_rates()
    total = sum(m["counts"][k] for k in motif.TRANSFORMS)
    for k in motif.TRANSFORMS:
        assert motif.CORPUS_TRANSFORM_WEIGHTS[k] == \
            pytest.approx(m["counts"][k] / total, abs=0.005), \
            f"{k}: table says {motif.CORPUS_TRANSFORM_WEIGHTS[k]}, corpus says "
    assert sum(motif.CORPUS_TRANSFORM_WEIGHTS.values()) == pytest.approx(1.0,
                                                                         abs=0.01)


@needs_corpus
def test_the_devices_the_module_omits_really_are_near_zero():
    """The evidence for leaving them out has to stay re-runnable, or the
    omission becomes folklore."""
    m = motif.measure_transform_rates()
    for absent in ("inversion", "augmentation", "diminution"):
        assert m["counts"][absent] == 0, \
            f"{absent} now occurs in the corpus; reconsider TRANSFORMS"


@needs_corpus
def test_literal_repetition_is_the_corpus_dominant_device():
    m = motif.measure_transform_rates()
    ranked = sorted(motif.TRANSFORMS, key=lambda k: -m["counts"][k])
    assert ranked[0] == "literal"
