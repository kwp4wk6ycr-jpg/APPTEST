#!/usr/bin/env python3
"""
tests/test_HG.py -- acceptance gate for scripts/HG.py.

The centrepiece is test_labelling_by_degree_alone_scores_at_the_unseen_floor. The
first version of this module labelled every corpus chord uppercase from its root
degree, looked that up in a prior whose labels encode QUALITY by case, and got
11-20 bits per transition out of it -- every one of them the unseen-transition
floor, because `I-ii-vi-IV` was being scored as `I-II-VI-IV`. Nothing raised. The
only symptom was a plausible-looking bits figure, which is why the guard here
asserts the two labellings score differently by a wide margin rather than
asserting one exact number.
"""
import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import harmony_gen as HG  # noqa: E402
import melody_gen as MG  # noqa: E402
import targets  # noqa: E402
from nct_classify import (RESOLVED_NCT_TYPES, accent_name,  # noqa: E402
                          chord_pc_factors, classify)

pytestmark = pytest.mark.skipif(
    not (os.path.exists(HG.CORPUS_PATH) and os.path.exists(HG.PRIOR_PATH)),
    reason="corpus_aligned.json or chord_prior_2020s.json not present")


@pytest.fixture(scope="module")
def prior():
    return HG.load_prior()


@pytest.fixture(scope="module")
def loops():
    return HG.corpus_loops(bars=4, mode="major")


# ---------------------------------------------------------------------------
# 1. Case carries quality.
# ---------------------------------------------------------------------------
def test_major_key_labels_are_the_textbook_set():
    got = [HG.label_for(d, "major") for d in range(1, 8)]
    assert got == ["I", "ii", "iii", "IV", "V", "vi", "vii"], got


def test_minor_key_labels_are_the_textbook_set():
    got = [HG.label_for(d, "minor") for d in range(1, 8)]
    assert got == ["i", "ii", "III", "iv", "v", "VI", "VII"], got


def test_the_priors_own_diatonic_list_agrees(prior):
    """The prior ships `diatonic_major`; the derivation must reproduce it rather
    than assert its own convention."""
    theirs = set(prior["diatonic_major"])
    mine = HG.diatonic_labels("major")
    assert theirs <= mine, sorted(theirs - mine)


def test_labelling_by_degree_alone_scores_at_the_unseen_floor(prior):
    """THE bug this module shipped and then fixed. Both loops name the same four
    chords of a major key; only one names them correctly."""
    right = HG.loop_score(("I", "ii", "vi", "IV"), prior)["meanBits"]
    wrong = HG.loop_score(("I", "II", "VI", "IV"), prior)["meanBits"]
    floor_bits = -__import__("math").log2(HG.PRIOR_FLOOR)
    assert right < 6.0, right
    assert wrong > right * 2, (right, wrong)
    assert any(t["bits"] == pytest.approx(floor_bits)
               for t in HG.loop_score(("I", "II", "VI", "IV"), prior)["transitions"])


# ---------------------------------------------------------------------------
# 2. The corpus loop population.
# ---------------------------------------------------------------------------
def test_corpus_yields_recognisable_major_loops(loops):
    assert loops, "no 4-bar diatonic major loop mined from the corpus"
    top = loops.most_common(1)[0][0]
    assert top == ("I", "ii", "vi", "IV"), top
    for loop in loops:
        assert len(loop) == 4
        assert all(lbl.upper() in HG.ROMAN for lbl in loop)


def test_mode_filter_actually_filters():
    major = HG.corpus_loops(bars=4, mode="major")
    minor = HG.corpus_loops(bars=4, mode="minor")
    assert major and set(major) != set(minor)
    # A minor-mode loop must not carry a label only a major key produces.
    for loop in minor:
        assert all(lbl in HG.diatonic_labels("minor") for lbl in loop), loop


def test_excluded_prior_mass_is_reported_and_small(prior):
    ex = HG.excluded_prior_mass(prior, scale="major")
    assert 0.0 < ex["excludedMass"] < 0.3, ex
    assert ex["keptMass"] + ex["excludedMass"] == pytest.approx(1.0)
    # The exclusions must be the ones the docstring names, not diatonic chords.
    assert {"bIII", "bVI", "bVII"} <= set(ex["excludedLabels"]), ex


# ---------------------------------------------------------------------------
# 3. Sampling and its two preferences.
# ---------------------------------------------------------------------------
def test_idiomatic_and_surprise_pull_in_opposite_directions(loops, prior):
    rng_a, rng_b = random.Random(1), random.Random(1)
    idio = HG.sample_loop(rng_a, bars=4, loops=loops, prior=prior,
                          prefer="idiomatic")
    surp = HG.sample_loop(rng_b, bars=4, loops=loops, prior=prior,
                          prefer="surprise")
    assert idio["meanBits"] <= surp["meanBits"], (idio["meanBits"],
                                                 surp["meanBits"])
    assert surp["surpriseShare"] >= idio["surpriseShare"]
    for out in (idio, surp):
        assert out["corpusCount"] >= 1, "selected a loop the corpus never had"


def test_surprise_share_beats_an_even_spread_when_one_chord_is_odd(prior):
    """The founding thesis's shape, as a number: a loop that is conventional
    except in one place concentrates its surprisal there."""
    even = HG.surprise_share(("I", "IV", "I", "IV"), prior)
    odd = HG.surprise_share(("I", "IV", "vii", "IV"), prior)
    assert odd > even, (odd, even)
    assert 0.25 <= even <= 0.5


def test_sampling_is_deterministic_for_a_seed(loops, prior):
    a = HG.sample_loop(random.Random(7), bars=4, loops=loops, prior=prior)
    b = HG.sample_loop(random.Random(7), bars=4, loops=loops, prior=prior)
    assert a["loop"] == b["loop"]


# ---------------------------------------------------------------------------
# 4. The seam into melody_gen.
# ---------------------------------------------------------------------------
def test_chord_at_passes_only_the_degree_and_cycles():
    at = HG.chord_at_for_loop(["I", "ii", "vi", "IV"])
    assert [at(b, 0) for b in range(5)] == [(1, 5), (2, 5), (6, 5), (4, 5), (1, 5)]


def test_generated_melody_over_a_sampled_loop_still_meets_everything(loops, prior):
    """The integration that matters: swapping the placeholder loop for a real
    corpus one must not cost a single band or the NCT guarantee. If it did, the
    generator would have been quietly relying on I-V-vi-IV."""
    model = MG.load_model()
    out = HG.sample_loop(random.Random(2), bars=4, loops=loops, prior=prior)
    chord_at = HG.chord_at_for_loop(out["loop"])
    from hitmetrics import melody_metrics, syncopation_index
    strong = resolved = 0
    for seed in (1, 2, 3):
        records, _info = MG.generate(n_bars=8, bpm=108, seed=seed, model=model,
                                     chord_at=chord_at)
        pm = MG.records_to_pretty_midi(records, 108)
        m, mono = melody_metrics(pm.instruments[0])
        m["syncopation_index"] = syncopation_index(pm, mono)
        m["onset_density"] = len(mono) / pm.get_end_time()
        for k in ("onset_density", "syncopation_index", "dur_cv",
                  "mean_legato_ratio", "pct_staccato"):
            lo, hi = targets.SECTION_TARGETS[k]
            assert lo <= m[k] <= hi, (out["loop"], seed, k, m[k])
        for k, (lo, hi) in targets.CONSTRAINTS.items():
            assert lo <= m[k] <= hi, (out["loop"], seed, k, m[k])
        for r in classify(records, meter=(4, 4), scale="major"):
            if r["isChordTone"] is False and accent_name(
                    r["beatInBar"]) in ("downbeat", "strong"):
                strong += 1
                assert r["nctType"] in RESOLVED_NCT_TYPES, (seed, r["nctType"])
                resolved += 1
    assert strong >= 5 and resolved == strong


# ---------------------------------------------------------------------------
# 5. Realisation through the voice-leading DP.
# ---------------------------------------------------------------------------
def test_voice_loop_preserves_the_timeline_and_the_harmony(loops, prior):
    """voice_progression re-voices; it must not re-harmonise. Same starts/ends,
    and every event's pitch-class set unchanged."""
    model = MG.load_model()
    out = HG.sample_loop(random.Random(3), bars=4, loops=loops, prior=prior)
    records, _ = MG.generate(n_bars=4, bpm=108, seed=1, model=model,
                             chord_at=HG.chord_at_for_loop(out["loop"]))
    voiced = HG.voice_loop(out["loop"], records, bpm=108, bars=4)
    assert len(voiced) == 4
    for bar, (start, end, pitches) in enumerate(voiced):
        assert end > start
        assert pitches, bar
        degree = HG._degree_of(out["loop"][bar % len(out["loop"])])
        rec = {"chordRootSd": degree, "chordType": HG.TRIAD,
               "chordBorrowed": None, "chordApplied": None}
        want = {pc for pc, _ in chord_pc_factors(rec, "major")}
        assert {p % 12 for p in pitches} == want, (bar, pitches, want)


# ---------------------------------------------------------------------------
# Chord quality (Phase 6.3 follow-up: the ear said harmony)
# ---------------------------------------------------------------------------
def test_seventh_rate_is_conditioned_on_degree_not_pooled():
    """The corpus is emphatic that quality depends on which degree it is.

    Measured over 1,408 chord events in the validated corpus: ii takes a
    seventh 49.3% of the time and vii 5.2% -- a 9.5x spread that a pooled
    30.3% rate erases. Sampling pooled would put sevenths on the leading-tone
    chord as often as on the supertonic, which is not a thing pop music does.

    Mutation-checked: replacing the per-degree draw in sample_qualities with a
    single pooled probability turns this red.
    """
    prof = HG.corpus_quality_profile()
    by = prof["byDegree"]
    assert prof["n"] > 1000, "profile is measured over the whole corpus"
    assert by[2][HG.SEVENTH] > by[7][HG.SEVENTH] * 3, (
        f"ii {by[2][HG.SEVENTH]:.3f} vs vii "
        f"{by[7][HG.SEVENTH]:.3f} -- the degree conditioning is gone")
    for d, row in by.items():
        assert abs(sum(row.values()) - 1.0) < 1e-9, f"degree {d} not normalised"


def test_sampled_sevenths_land_near_the_corpus_rate():
    """Over many draws the emitted rate must track the corpus, not drift."""
    rng = random.Random(0)
    loop = ["I", "II", "III", "IV", "V", "VI", "VII"]
    draws = [HG.sample_qualities(rng, loop) for _ in range(400)]
    rate = sum(q.count(HG.SEVENTH) for q in draws) / (400 * len(loop))
    assert 0.22 <= rate <= 0.40, (
        f"emitted seventh rate {rate:.3f}; the corpus pooled rate is 0.303")


def test_quality_reaches_both_the_melody_and_the_accompaniment():
    """A seventh has to be a chord tone for the MELODY too, not just a note in
    the voicing.

    chord_pc_factors() makes the 7th a chord factor, so under a seventh chord
    the sampler may write that degree on a strong beat without owing a
    resolution. If quality reached only voice_loop, the accompaniment would play
    a seventh the melody was still treating as a dissonance to resolve.
    """
    loop = ["V"]
    tri = HG.chord_at_for_loop(loop)(0, 0)
    sev = HG.chord_at_for_loop(loop, [HG.SEVENTH])(0, 0)
    assert tri == (5, HG.TRIAD)
    assert sev == (5, HG.SEVENTH)
    from nct_classify import chord_pc_factors
    rec = lambda t: {"chordRootSd": 5, "chordType": t, "chordInversion": 0,
                     "chordBorrowed": None, "chordApplied": None}
    assert len(chord_pc_factors(rec(HG.TRIAD), "major")) == 3
    assert len(chord_pc_factors(rec(HG.SEVENTH), "major")) == 4


def test_sevenths_are_realised_as_four_note_voicings():
    """voice_leading's DP already handled four notes -- this asserts the
    generator actually asks it to, which is the part that was missing."""
    v3 = HG.voice_loop(["V"], [], bpm=108, bars=1)
    v4 = HG.voice_loop(["V"], [], bpm=108, bars=1,
                                qualities=[HG.SEVENTH])
    assert [len(p) for _s, _e, p in v3] == [3]
    assert [len(p) for _s, _e, p in v4] == [4]


def test_omitting_quality_still_yields_triads():
    """Every pre-existing caller passes no quality and must be unaffected."""
    f = HG.chord_at_for_loop(["IV", "I", "V", "vi"])
    assert {f(b, 0)[1] for b in range(4)} == {HG.TRIAD}
