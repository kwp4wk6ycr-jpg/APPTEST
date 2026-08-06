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
    """The mined loops must be ordinary pop progressions.

    This used to pin the single most common loop to ("I","ii","vi","IV"). That
    is a fragile thing to assert -- recovering the edge-rest sections moved the
    top to IV-V-I-vi on a margin of two windows -- and a brittle assertion
    invites being 'fixed' by updating the expected value, which would let a real
    corruption of the mining through. What matters is that the top loop is a
    rotation of one of the progressions pop actually uses.
    """
    assert loops, "no 4-bar diatonic major loop mined from the corpus"
    top = loops.most_common(1)[0][0]

    def rotations(seq):
        return {tuple(seq[i:] + seq[:i]) for i in range(len(seq))}

    known = set()
    for base in (["I", "V", "vi", "IV"], ["I", "ii", "vi", "IV"],
                 ["I", "iii", "vi", "IV"], ["vi", "IV", "I", "V"],
                 ["I", "vi", "IV", "V"]):
        known |= rotations(base)
    assert top in known, top
    for loop in loops:
        assert len(loop) == 4
        assert all(lbl.upper() in HG.ROMAN for lbl in loop)


def test_the_loop_vocabulary_rests_on_a_handful_of_songs(loops):
    """A limitation worth failing on if it silently worsens.

    9 songs contribute a 4-bar window and the most-represented supplies 28% of
    them. Every generated song's harmony is drawn from that -- still narrow
    enough to be a plausible part of why a listener reported a recognisable
    'style' in round 1 of the blind A/B, independent of chord quality or rhythm.

    Asserting the population is at least as diverse as it is today, so a change
    that narrows it further has to be deliberate. THE FLOORS ARE A RATCHET AND
    HAVE TO MOVE WITH THE POPULATION: they were 54 windows and 17 loops, from 6
    songs at 44%, and recovering the held-chord windows (§13.15) nearly doubled
    both. Left at the old values this test would have gone on passing against a
    vocabulary that had silently reverted to the filtered one, which is the
    exact regression it exists to catch.
    """
    total = sum(loops.values())
    assert total >= 86, total
    assert len(loops) >= 32, len(loops)
    share = loops.most_common(1)[0][1] / total
    assert share < 0.35, (
        f"the single most common loop is {share:.1%} of the population; "
        f"the vocabulary has narrowed")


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
    # (degree, quality, borrowed) -- the third element carries mode mixture,
    # which is None for every diatonic loop.
    assert [at(b, 0) for b in range(5)] == [(1, 5, None), (2, 5, None),
                                            (6, 5, None), (4, 5, None),
                                            (1, 5, None)]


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

    This test only exercises corpus_quality_profile() -- it never calls
    sample_qualities. The sampler itself is guarded separately by
    test_sample_qualities_conditions_on_degree_not_pooled below, which is the
    one a pooled-probability mutation in sample_qualities actually turns red.
    """
    prof = HG.corpus_quality_profile()
    by = prof["byDegree"]
    assert prof["n"] > 1000, "profile is measured over the whole corpus"
    assert by[2][HG.SEVENTH] > by[7][HG.SEVENTH] * 3, (
        f"ii {by[2][HG.SEVENTH]:.3f} vs vii "
        f"{by[7][HG.SEVENTH]:.3f} -- the degree conditioning is gone")
    for d, row in by.items():
        assert abs(sum(row.values()) - 1.0) < 1e-9, f"degree {d} not normalised"


def test_sample_qualities_conditions_on_degree_not_pooled():
    """sample_qualities must draw per-degree, not from a pooled rate.

    The profile test above only calls corpus_quality_profile() and never
    touches sample_qualities, so it cannot catch a pooled draw in the sampler
    itself. This test drives sample_qualities directly on a loop that
    alternates the corpus's two extreme degrees, ii and vii, with a fixed
    seed over thousands of draws, and checks the empirical seventh rates
    land near the corpus's own per-degree numbers rather than collapsing to
    one shared rate. If sample_qualities were replaced with a single pooled
    probability (e.g. ~0.303 for every degree), both empirical rates would
    land near that same pooled number and this assertion would fail.

    ASSERTED ON THE SPREAD, NOT ON A MIDPOINT, AND THAT IS MEASURED. The first
    version of this test asked whether each empirical rate sat on its own side
    of the ii/vii midpoint. It fired against a pooled sampler by 0.0014 --
    0.30275 against a midpoint of 0.30416 -- while one draw's standard error at
    n=4000 is 0.0073. It was a coin flip dressed as a guard, because a pooled
    rate lands ON the midpoint by construction. The gap between the two rates
    does not: pooling drives it to 0 +/- 0.010, and the corpus spread is 0.472,
    so half the spread is a ~24 sigma margin in both directions.
    """
    prof = HG.corpus_quality_profile()
    by = prof["byDegree"]
    ii_true, vii_true = by[2][HG.SEVENTH], by[7][HG.SEVENTH]
    rng = random.Random(12345)
    n = 4000
    loop = ["II", "VII"] * n
    draws = HG.sample_qualities(rng, loop)
    ii_rate = draws[0::2].count(HG.SEVENTH) / n
    vii_rate = draws[1::2].count(HG.SEVENTH) / n
    spread = ii_true - vii_true
    assert spread > 0.3, f"premise: the corpus separates ii from vii ({spread:.3f})"
    assert ii_rate - vii_rate > 0.5 * spread, (
        f"sampled ii {ii_rate:.3f} vs vii {vii_rate:.3f} -- gap "
        f"{ii_rate - vii_rate:.3f} is under half the corpus spread "
        f"{spread:.3f}, which is what pooling looks like")
    assert abs(ii_rate - ii_true) < 0.05 and abs(vii_rate - vii_true) < 0.05, (
        f"sampled rates {ii_rate:.3f}/{vii_rate:.3f} drifted from the corpus's "
        f"{ii_true:.3f}/{vii_true:.3f}")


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
    assert tri == (5, HG.TRIAD, None)
    assert sev == (5, HG.SEVENTH, None)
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


# ---------------------------------------------------------------------------
# Harmonic rhythm
# ---------------------------------------------------------------------------
def test_harmonic_rhythm_is_two_level_not_a_pooled_coin():
    """The pooled 12.7% per-bar rate is REJECTED by the corpus at p=0.0001.

    20 of 30 sections carry no split bar at all where an independent-bar model
    predicts 10.1, so the profile must expose a section-level rate distinct from
    the bar-level one. A single pooled number would give every song a little
    syncopation and no song a lot -- the one shape the corpus never takes.
    """
    p = HG.corpus_harmonic_rhythm()
    assert p["nSplitSections"] == 10 and p["nSections"] == 30
    assert p["nSplitBars"] == 33 and p["nBars"] == 260
    # The conditional bar rate must be well above the pooled rate, or the two
    # levels have collapsed back into one and the clustering is gone.
    pooled = p["nSplitBars"] / p["nBars"]
    assert p["barSplitRate"] > pooled * 2.3, (
        f"barSplitRate {p['barSplitRate']:.3f} is not meaningfully above the "
        f"pooled {pooled:.3f} -- the section level has stopped doing anything")


def test_non_splitting_sections_are_byte_identical_to_one_chord_per_bar():
    """The majority outcome (20 of 30 corpus sections) must not change at all."""
    rng = random.Random(0)
    rhythm = HG.sample_harmonic_rhythm(rng, 4, section_splits=False)
    assert rhythm == [HG.WHOLE_BAR] * 4
    loop = ["IV", "I", "V", "vi"]
    sched = HG.chord_schedule(loop, rhythm=rhythm)
    assert len(sched) == 4
    assert [e["beat"] for e in sched] == [0.0] * 4
    assert [e["durBeats"] for e in sched] == [4.0] * 4
    assert [e["label"] for e in sched] == loop


def test_a_split_bar_actually_produces_two_sounding_chords():
    """Guard against the schedule existing but never reaching the voicing."""
    loop = ["IV", "I", "V", "vi"]
    rhythm = [(0.0, 2.0), HG.WHOLE_BAR, HG.WHOLE_BAR, HG.WHOLE_BAR]
    sched = HG.chord_schedule(loop, rhythm=rhythm, rng=random.Random(1))
    assert len(sched) == 5, "the split bar did not add an event"
    voiced = HG.voice_loop(loop, [], bpm=108, bars=4, schedule=sched)
    assert len(voiced) == 5
    starts = sorted(s for s, _e, _p in voiced)
    spb = 60.0 / 108
    assert abs(starts[1] - 2 * spb) < 1e-6, "second chord is not on beat 3"


def test_melody_sees_the_chord_sounding_at_that_beat():
    """chord_at must be time-aware, not bar-indexed.

    This is the failure that would be silent: the melody would resolve its
    non-chord-tones against a chord that stopped sounding on beat 2 and nothing
    downstream would raise.
    """
    loop = ["IV", "I", "V", "vi"]
    # rearticulation_rate=0.0 forces the second chord to be a DIFFERENT degree.
    # Without that this test passes under a bar-indexed chord_at whenever the
    # draw happens to rearticulate -- a guard that cannot fail, which is
    # precisely what it is guarding against.
    sched = HG.chord_schedule(loop, rhythm=[(0.0, 2.0)] + [HG.WHOLE_BAR] * 3,
                              rng=random.Random(1), rearticulation_rate=0.0)
    at = HG.chord_at_for_loop(loop, None, sched)
    first, second = sched[0], sched[1]
    assert first["degree"] != second["degree"], "test set-up is degenerate"
    assert at(0, 0.0)[0] == first["degree"]
    assert at(0, 1.9)[0] == first["degree"]
    assert at(0, 2.0)[0] == second["degree"]
    assert at(0, 3.5)[0] == second["degree"]
    # And with no schedule the old bar-indexed answer is unchanged.
    plain = HG.chord_at_for_loop(loop)
    assert {plain(0, b)[0] for b in (0.0, 1.9, 2.0, 3.5)} == {4}


def test_within_bar_rearticulation_is_not_drawn_from_the_bigram_prior():
    """8 of 46 within-bar transitions repeat the degree (17.4%); the prior gives
    self-transitions a mean of 1.3%, so drawing from it would emit them 13x too
    rarely -- P(>=8 | prior) = 1.4e-07. A chord restruck on beat 3 is a rhythmic
    event and the prior only ever saw harmonic ones."""
    p = HG.corpus_harmonic_rhythm()
    assert p["nTransitions"] == 46
    assert 0.10 < p["rearticulationRate"] < 0.30
    prior = HG.load_prior()
    mean_self = sum((prior["bigram"].get(l) or {}).get(l, 0.0)
                    / (sum((prior["bigram"].get(l) or {}).values()) or 1)
                    for l in HG.diatonic_labels("major")) / 7
    assert p["rearticulationRate"] > mean_self * 5, (
        "rearticulation has collapsed to the prior's self-transition rate")
    # And the sampler honours it: forced to 1.0, every extra chord repeats.
    sched = HG.chord_schedule(["IV"], rhythm=[(0.0, 2.0)], rng=random.Random(0),
                              rearticulation_rate=1.0)
    assert sched[0]["label"] == sched[1]["label"] == "IV"
    # Forced to 0.0, none do.
    sched = HG.chord_schedule(["IV"], rhythm=[(0.0, 2.0)], rng=random.Random(0),
                              rearticulation_rate=0.0)
    assert sched[0]["label"] != sched[1]["label"]


def test_emitted_split_rate_tracks_the_corpus():
    draws = [HG.sample_harmonic_rhythm(random.Random(s), 4) for s in range(400)]
    bars = sum(len(d) for d in draws)
    splits = sum(1 for d in draws for b in d if len(b) > 1)
    rate = splits / bars
    assert 0.08 <= rate <= 0.18, (
        f"emitted pooled split rate {rate:.3f}; corpus pooled is 0.127")


def test_corpus_loops_still_flattens_and_says_so():
    """The flattening is deliberate now, but it must stay a HEAD-of-bar choice.

    If this ever starts emitting one loop entry per chord event, the loop stops
    being a four-bar backbone and the schedule is doing the job twice.
    """
    loops = HG.corpus_loops(bars=4)
    assert loops, "no loops read from the corpus"
    assert all(len(lp) == 4 for lp in loops), (
        "corpus_loops returned a loop that is not one label per bar")


def test_voicing_honours_the_same_offset_the_melody_was_written_against():
    """compose() rotates chord_at by one bar for a pickup; the voicing must
    rotate too.

    This shipped broken. On every pickup section the melody was harmonised
    against IV-I-V-vi while vi-IV-I-V sounded underneath it -- a different chord
    in every bar, on roughly a third of all sections. Nothing raised, because
    both halves were independently self-consistent.
    """
    loop = ["IV", "I", "V", "vi"]
    at = HG.chord_at_for_loop(loop)
    straight = HG.voice_loop(loop, [], bpm=108, bars=4, offset=0)
    rotated = HG.voice_loop(loop, [], bpm=108, bars=4, offset=-1)
    assert [p for _s, _e, p in rotated] != [p for _s, _e, p in straight], (
        "offset had no effect on the voicing -- the bug is back")
    # Bar b of the rotated voicing must spell the chord the melody sees at b.
    from nct_classify import chord_pc_factors
    for b, (_s, _e, pitches) in enumerate(rotated):
        deg, qual, bor = at(b - 1, 0.0)
        rec = {"chordRootSd": deg, "chordType": qual,
               "chordBorrowed": bor, "chordApplied": None}
        want = {pc % 12 for pc, _f in chord_pc_factors(rec, "major")}
        assert {p % 12 for p in pitches} == want, (
            f"bar {b}: melody was written against degree {deg}, "
            f"voicing spells {sorted({p % 12 for p in pitches})}")


def test_passing_chords_do_not_depend_on_set_iteration_order():
    """Determinism at a fixed seed, which this repo treats as load-bearing.

    diatonic_labels() returns a SET, and the first version of _passing_degree
    iterated it directly. Set order over strings varies with PYTHONHASHSEED, so
    the weighted draw landed differently in every process: seed 11 composed 473,
    474 and 477 notes on three consecutive runs of identical code.

    Simulating the hazard rather than the symptom -- shuffling the label order
    must not change the draw.
    """
    prior = HG.load_prior()
    baseline = [HG._passing_degree(random.Random(k), "IV", prior)
                for k in range(40)]
    real = HG.diatonic_labels

    for shuffle_seed in (1, 2, 3):
        def shuffled(scale="major", _s=shuffle_seed):
            labels = list(real(scale))
            random.Random(_s).shuffle(labels)
            return labels          # a LIST, in a deliberately wrong order
        HG.diatonic_labels = shuffled
        try:
            got = [HG._passing_degree(random.Random(k), "IV", prior)
                   for k in range(40)]
        finally:
            HG.diatonic_labels = real
        assert got == baseline, (
            f"label order {shuffle_seed} changed the draw -- "
            f"_passing_degree is order-dependent again")


# ---------------------------------------------------------------------------
# Borrowed chords (mode mixture)
# ---------------------------------------------------------------------------
def test_borrowed_labels_realise_as_the_chords_they_name():
    """bIII/bVI/bVII/iv must spell mixture, not the diatonic chord they sit on.

    If chordBorrowed were dropped anywhere in the chain these would come back as
    iii/vi/vii/IV and the whole feature would be a relabelling.
    """
    want = {"bIII": {3, 7, 10}, "bVI": {8, 0, 3},
            "bVII": {10, 2, 5}, "iv": {5, 8, 0}}
    for label, pcs in want.items():
        rec = {"chordRootSd": HG.BORROWED_LABELS[label], "chordType": HG.TRIAD,
               "chordBorrowed": HG.BORROWED_MODE, "chordApplied": None}
        got = {pc % 12 for pc, _f in chord_pc_factors(rec, "major")}
        assert got == pcs, (label, sorted(got), sorted(pcs))
        # and it must DIFFER from the diatonic chord on the same degree
        plain = dict(rec, chordBorrowed=None)
        assert {pc % 12 for pc, _f in chord_pc_factors(plain, "major")} != pcs


def test_borrowed_rate_comes_from_the_corpus_not_the_prior():
    """The prior's 17.8% excluded mass pools major and minor songs.

    In a minor-key song bIII, bVI and bVII are diatonic rather than borrowed, so
    reading mixture off the prior counts ordinary minor-key writing as mixture.
    The mode-correct figure is 13 of 481 major-key chord events.
    """
    c = HG.corpus_borrowed_rate()
    assert c["nEvents"] == 481 and c["nBorrowed"] == 13
    assert 0.02 < c["rate"] < 0.035
    ex = HG.excluded_prior_mass(HG.load_prior(), "major")
    assert ex["excludedMass"] > c["rate"] * 4, (
        "the prior no longer overstates borrowing -- re-check which source "
        "the rate should come from")
    # The prior really does pool modes; that is why it cannot be used here.
    assert {"i", "iv", "v"} <= set(HG.load_prior()["unigram"])


def test_borrowed_reaches_the_melody_and_the_accompaniment_alike():
    """The pickup bug's shape, guarded. A borrowed iv and a diatonic IV share a
    root and a type, so a dropped flag is invisible except in the pitches."""
    loop, borrowed = ["IV", "I", "bVII", "vi"], [None, None, "minor", None]
    sched = HG.chord_schedule(loop, borrowed=borrowed)
    at = HG.chord_at_for_loop(loop, None, sched)
    voiced = HG.voice_loop(loop, [], bpm=108, bars=4, schedule=sched)
    assert at(2, 0.0) == (7, HG.TRIAD, "minor")
    for b, (_s, _e, pitches) in enumerate(voiced):
        deg, qual, bor = at(b, 0.0)
        rec = {"chordRootSd": deg, "chordType": qual,
               "chordBorrowed": bor, "chordApplied": None}
        want = {pc % 12 for pc, _f in chord_pc_factors(rec, "major")}
        assert {p % 12 for p in pitches} == want, b
    # bar 2 must actually sound Bb-D-F, not the diatonic vii
    assert {p % 12 for p in voiced[2][2]} == {10, 2, 5}


def test_melody_records_carry_the_borrowed_flag():
    """melody_gen._chord_record() hardcoded chordBorrowed=None. If it still did,
    the melody would be written against a major IV while a minor iv sounded."""
    rec = MG._chord_record((4, HG.TRIAD, "minor"), 0, 0.0, 1.0, 1, 0, 0)
    assert rec["chordBorrowed"] == "minor"
    assert {pc % 12 for pc, _f in chord_pc_factors(rec, "major")} == {5, 8, 0}
    # A 2-tuple still works, for every caller that predates mixture.
    old = MG._chord_record((4, HG.TRIAD), 0, 0.0, 1.0, 1, 0, 0)
    assert old["chordBorrowed"] is None


def test_applied_chords_are_not_emitted_because_they_would_not_sound():
    """II carries more prior mass than any other excluded label and is still
    excluded, because the renderer does not tonicize -- hookpad_to_midi.py warns
    and emits a plain chord on the written root, and chord_pc_factors matches it
    on purpose. Emitting one would move the chord-prior score without changing a
    single pitch.

    This test exists to fail loudly if someone teaches the renderer to tonicize
    and forgets that this exclusion was downstream of that limitation.
    """
    assert "II" not in HG.BORROWED_LABELS
    v_of_v = {"chordRootSd": 2, "chordType": HG.TRIAD,
              "chordBorrowed": None, "chordApplied": 5}
    plain_ii = dict(v_of_v, chordApplied=None)
    assert (chord_pc_factors(v_of_v, "major")
            == chord_pc_factors(plain_ii, "major")), (
        "applied chords now realise differently -- revisit BORROWED_LABELS")


def test_emitted_borrowed_rate_tracks_the_corpus():
    prior = HG.load_prior()
    rate = HG.corpus_borrowed_rate()["rate"]
    rng = random.Random(0)
    n = tot = 0
    for _ in range(4000):
        _labels, flags = HG.sample_borrowed(rng, ["IV", "I", "V", "vi"],
                                            prior=prior, rate=rate)
        n += sum(1 for f in flags if f)
        tot += len(flags)
    assert abs(n / tot - rate) < 0.008, (n / tot, rate)


def test_a_borrowed_slot_changes_the_loops_degree():
    """Mixture is a substitution, not an annotation: bVII sits on degree 7 where
    the V it replaced sat on 5. If the degree did not move, the flag would be
    decorating a chord that never changed."""
    labels, flags = HG.sample_borrowed(random.Random(0), ["IV", "I", "V", "vi"],
                                       rate=1.0)
    assert all(f == HG.BORROWED_MODE for f in flags)
    assert all(l in HG.BORROWED_LABELS for l in labels)
    assert [HG._degree_of_any(l) for l in labels] == [
        HG.BORROWED_LABELS[l] for l in labels]


# ---------------------------------------------------------------------------
# Edge rests
# ---------------------------------------------------------------------------
def test_edge_rests_are_trimmed_and_interior_rests_still_reject():
    """Every chord rest in the qc-passed major corpus is a section's first event
    or its last -- harmony entering a bar late, or dropping out at the end.
    Rejecting the whole section for one threw away 8 sections of loop
    vocabulary, more than borrowed (+1) and applied (+2) combined.

    A rest in the MIDDLE is a hole in the loop rather than an edge, and there is
    no evidence in this corpus for what to do with one, so it still disqualifies
    the section.
    """
    import json
    with open(HG.CORPUS_PATH) as fh:
        data = json.load(fh)
    edge = interior = 0
    for sec in data["sections"].values():
        if not sec.get("qcPassed"):
            continue
        if ((sec.get("keys") or [{}])[0].get("scale") or "major") != "major":
            continue
        m = (sec.get("meters") or [{}])[0]
        if (m.get("beatUnit") or 1) != 1 or (m.get("numBeats") or 4) != 4:
            continue
        chs = list(sec.get("chords") or [])
        for i, c in enumerate(chs):
            if not c.get("isRest"):
                continue
            if i == 0 or i == len(chs) - 1:
                edge += 1
            else:
                interior += 1
    assert edge == 8, edge
    assert interior == 0, (
        f"{interior} interior rests appeared -- the trim's premise no longer "
        f"holds and corpus_loops needs a decision about holes in a loop")


def test_trimming_edge_rests_is_strictly_additive():
    """Recovering sections must not disturb the loops already being mined.

    An earlier version re-based EVERY section to its first chord rather than
    only the ones whose leading rest was removed. That silently shifted 12
    rest-free sections whose harmony also starts on bar 1, and the loop
    vocabulary went 14 -> 13: a loop was lost while sections were being gained.
    """
    loops = HG.corpus_loops(bars=4, mode="major")
    got = {"-".join(lp) for lp in loops}
    before = {"I-ii-vi-IV", "I-iii-vi-IV", "I-vi-I-IV", "IV-I-V-vi",
              "IV-I-iii-vi", "IV-V-I-vi", "IV-V-IV-V", "IV-V-vi-ii",
              "IV-iii-IV-V", "IV-iii-IV-iii", "V-IV-V-IV", "ii-ii-ii-ii",
              "vi-I-IV-I", "vi-IV-V-I"}
    assert not (before - got), sorted(before - got)
    assert len(got) > len(before), (len(got), len(before))
    assert sum(loops.values()) > 36, sum(loops.values())


def test_a_leading_rest_rebases_the_bar_grid():
    """The leading rests occupy all of bar 0 with the first chord on bar 1.

    Without the re-base the section's windows sit one bar off the loop it plays,
    and `all(win)` drops the first window outright because bar 0 is empty. This
    checks the three loops that only appear once the grid is corrected.
    """
    got = {"-".join(lp) for lp in HG.corpus_loops(bars=4, mode="major")}
    assert {"IV-V-vi-I", "vi-V-iii-IV", "vi-iii-IV-V"} <= got, sorted(got)


def test_corpus_chord_hold_rate_matches_the_measured_counts():
    """51 of 218 whole-bar-or-longer corpus chord events hold for TWO bars.

    `chord_schedule` ends every event at the barline, so it can currently emit
    zero of them. This is a different quantity from `corpus_harmonic_rhythm`'s
    split rate: that one is about extra chords packed INSIDE a bar, this one is
    about a single chord OUTLIVING the bar it started in.
    """
    p = HG.corpus_chord_hold_rate()
    assert p["oneBar"] == 167
    assert p["twoBar"] == 51
    assert p["other"] == 33
    assert p["nDownbeat"] == 251
    assert round(p["holdRate"], 6) == round(51 / 218, 6)


def test_chord_at_survives_a_bar_with_no_event_of_its_own():
    """A held chord leaves a bar with no event of its own; the reader must not
    treat that bar as empty.

    The old bar-bucketed lookup did `by_bar[bar][0]`, which raises IndexError
    on a bar with zero events of its own -- exactly what a held chord produces.
    """
    schedule = [
        {"bar": 0, "beat": 0.0, "durBeats": 8.0, "degree": 1, "label": "I",
         "quality": HG.TRIAD, "borrowed": None},
        {"bar": 2, "beat": 0.0, "durBeats": 4.0, "degree": 4, "label": "IV",
         "quality": HG.TRIAD, "borrowed": None},
    ]
    at = HG.chord_at_for_loop(["I"], None, schedule)
    assert at(0, 0.0)[0] == 1
    assert at(0, 3.0)[0] == 1
    # Bar 1 has no event of its own -- the held chord from bar 0 must still
    # answer, not raise IndexError.
    assert at(1, 0.0)[0] == 1
    assert at(1, 2.0)[0] == 1
    assert at(2, 0.0)[0] == 4


def test_corpus_loops_keeps_a_window_whose_chord_is_held():
    """A bar with no chord event of its own is a HELD chord, not a hole.

    `per_bar` only gets a key for a bar in which a chord STARTS, so the second
    bar of a two-bar chord was missing and the window test read it as a gap and
    discarded the window. That dropped 32 of 86 usable 4-bar windows -- 37% --
    and specifically the ones containing a held chord, leaving a vocabulary in
    which the chord changes on every single downbeat. Asserted on a named loop
    rather than only on the totals, because a count can be restored by an
    unrelated change while the held loops stay missing.
    """
    loops = HG.corpus_loops(bars=4, mode="major")
    assert ("I", "I", "vi", "vi") in loops
    assert ("IV", "I", "I", "ii") in loops
    held = [lp for lp in loops if any(a == b for a, b in zip(lp, lp[1:]))]
    assert len(held) == 16, "16 of the 32 distinct loops contain a held chord"
    assert sum(loops.values()) == 86
    assert len(loops) == 32


def test_loop_score_collapses_a_held_chord_before_scoring():
    """The prior is EVENT-level; the loop is BAR-level.

    A two-bar V is one V in the corpus, so P(V|V) = 0.020 describes something
    the corpus representation never had the chance to say. Charging a held chord
    that self-transition made ['I','I','V','V'] cost 3.27 bits against
    ['I','IV','V','vi']'s 2.50 -- so sample_loop's min(meanBits) would have
    rejected on sight every held loop corpus_loops() now returns, and the fix
    one level up would have been inert.
    """
    prior = HG.load_prior()
    held = HG.loop_score(["I", "I", "V", "V"], prior)["meanBits"]
    collapsed = HG.loop_score(["I", "V"], prior)["meanBits"]
    assert held == pytest.approx(collapsed), "a held chord is not a transition"
    # The premise: uncollapsed this loop is dearer than a plain one, which is
    # what would have kept it out of every selection.
    plain = HG.loop_score(["I", "IV", "V", "vi"], prior)["meanBits"]
    uncollapsed = sum(HG.transition_bits(prior, a, b) for a, b in
                      [("I", "I"), ("I", "V"), ("V", "V"), ("V", "I")]) / 4.0
    assert uncollapsed > plain > held

    # A loop that collapses to ONE chord has no transitions at all. Scoring it
    # 0.0 would make a four-bar vamp maximally idiomatic and win every
    # selection; it falls back to that chord's unigram surprisal instead.
    vamp = HG.loop_score(["ii", "ii", "ii", "ii"], prior)["meanBits"]
    assert vamp == pytest.approx(4.75, abs=0.01)
    assert vamp > plain


def test_a_repeated_bar_becomes_one_held_chord_not_two_attacks():
    """What the round-3 listener heard, and the rate that fixes it.

    Four of six generated clips had exactly ONE chord inter-onset interval, 4.0
    beats: an attack on every downbeat and nowhere else. corpus_loops() writes a
    held chord and a genuine re-attack identically -- the same label on adjacent
    bars -- so chord_schedule draws between them at the measured 51/62 = 82.3%.
    """
    rate = HG.corpus_chord_hold_rate()["barHoldRate"]
    assert rate == pytest.approx(51.0 / 62.0, abs=1e-9)

    # Forced on: the repeat becomes one 8-beat event and bar 1 has NO event.
    sch = HG.chord_schedule(["I", "I", "IV", "V"], n_bars=4,
                            rng=random.Random(0), hold_rate=1.0)
    assert [e["bar"] for e in sch] == [0, 2, 3]
    assert sch[0]["durBeats"] == 8.0

    # Forced off: two separate attacks, which is what shipped in round 3.
    sch = HG.chord_schedule(["I", "I", "IV", "V"], n_bars=4,
                            rng=random.Random(0), hold_rate=0.0)
    assert [e["bar"] for e in sch] == [0, 1, 2, 3]
    assert {e["durBeats"] for e in sch} == {4.0}

    # And at the measured rate it is a DRAW, not a rewrite: two mergeable pairs
    # per loop over 400 seeds, so ~800 draws and a standard error of ~1.4pp.
    merged = pairs = 0
    for seed in range(400):
        sch = HG.chord_schedule(["I", "I", "V", "V"], n_bars=4,
                                rng=random.Random(seed))
        merged += sum(1 for e in sch if e["durBeats"] == 8.0)
        pairs += 2
    assert merged / pairs == pytest.approx(rate, abs=0.05)

    # The cap is measured too: the corpus has 167 one-bar and 51 two-bar chords
    # and NOTHING longer, so a four-bar vamp must not become one 16-beat chord.
    sch = HG.chord_schedule(["ii", "ii", "ii", "ii"], n_bars=4,
                            rng=random.Random(0), hold_rate=1.0)
    assert max(e["durBeats"] for e in sch) == 8.0


def test_a_hold_on_the_last_bar_does_not_shorten_the_loop():
    """`max(bar) + 1` is the obvious length and it is wrong once chords hold.

    A 4-bar loop whose last two bars merge has no event on bar 3, so that
    expression reports 3: the loop wraps a bar early and every bar after it is
    written against a chord that is not sounding. Nothing raises -- it is the
    same class of silent misalignment as the harmonyOffset note in
    compose.section_records(), and it was introduced by the hold itself.
    """
    sch = HG.chord_schedule(["I", "IV", "V", "V"], n_bars=4,
                            rng=random.Random(0), hold_rate=1.0)
    assert [e["bar"] for e in sch] == [0, 1, 2]
    assert max(e["bar"] for e in sch) + 1 == 3, "the premise: the old expression"
    assert HG.schedule_bars(sch) == 4

    at = HG.chord_at_for_loop(["I", "IV", "V", "V"], schedule=sch)
    assert at(3, 0.0)[0] == HG._degree_of_any("V"), "bar 3 is the held V"
    assert at(4, 0.0)[0] == HG._degree_of_any("I"), "bar 4 wraps to the top"


def test_block_voicing_is_root_position_stacked_thirds():
    """The round-5 A/B scored 6/6 with harmony named the tell every time, and
    the instruction was to return to block chords (DECISIONS 13.19). A block
    voicing must be root position (bass IS the root) and a stack of thirds
    (every adjacent gap 3 or 4 semitones), which is what the corpus chord track
    does 93.9% of the time -- not the voice-leading DP's inversions and fourths.
    """
    from nct_classify import chord_pc_factors
    for degree, qual, name in [(1, HG.TRIAD, "I"), (5, HG.TRIAD, "V"),
                               (6, HG.TRIAD, "vi"), (2, HG.TRIAD, "ii"),
                               (5, HG.SEVENTH, "V7"), (2, HG.SEVENTH, "ii7")]:
        rec = {"chordRootSd": degree, "chordType": qual,
               "chordBorrowed": None, "chordApplied": None}
        pcf = chord_pc_factors(rec, "major")
        pitches = HG._block_pitches(pcf, tonic_midi=60)
        assert pitches == sorted(pitches), f"{name}: not ascending"
        # root position: the lowest note's pitch class is the chord root
        assert pitches[0] % 12 == (60 + pcf[0][0]) % 12, f"{name}: bass not root"
        gaps = [b - a for a, b in zip(pitches, pitches[1:])]
        assert all(g in (3, 4) for g in gaps), f"{name}: non-third gap in {gaps}"
        # centred: the mean sits within an octave of the register target
        assert abs(sum(pitches) / len(pitches) - HG.BLOCK_REGISTER_CENTER) <= 6
