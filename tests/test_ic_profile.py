#!/usr/bin/env python3
"""
tests/test_ic_profile.py -- acceptance gate for scripts/ic_profile.py (Phase 3.4).

The deviation engine's whole claim is that it constrains WHERE surprise lives,
not how much of it there is. So the tests are mostly about direction and shape:

  * a flat curve and a curve with a peak in the right place must not score the
    same, and the flat one must score WORSE (a quantity-based objective would
    prefer it);
  * moving one note's worth of surprise from the middle of a phrase to its last
    note must raise the cost, because the peak-interior requirement is the one
    thing the corpus is nearly unanimous about (95% of phrases);
  * the measured bands must come from held-out sections, since in-sample IC is
    ~7x lower and an in-sample band would be a band around memorisation.

The synthetic-curve tests build IC arrays directly rather than generating
melodies: the scoring geometry is what is under test there, and a melody would
make the assertion depend on the sampler as well.
"""
import math
import os
import statistics
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import ic_profile as IP  # noqa: E402
import melody_gen as MG  # noqa: E402
from nct_classify import PHRASE_GAP_BEATS  # noqa: E402


@pytest.fixture(scope="module")
def profile():
    return IP.corpus_ic_profile(None)


@pytest.fixture(scope="module")
def model():
    return MG.load_model()


# ---------------------------------------------------------------------------
# 1. The measured target.
# ---------------------------------------------------------------------------
def test_profile_is_measured_from_held_out_sections(profile):
    assert profile["holdoutOnly"] is True
    assert profile["nPhrases"] >= 20, profile["nPhrases"]
    for k in ("baselineBand", "peakOverBaseBand", "peakPosBand"):
        lo, hi = profile[k]
        assert lo < hi, (k, lo, hi)


def test_in_sample_ic_is_much_lower_and_that_is_why_holdout_matters(model):
    """Not a property of the code -- a property of the corpus that justifies the
    design. If these ever converge, the holdout split has stopped working."""
    held = IP.corpus_ic_profile(None)
    insample = IP.corpus_ic_profile(model, holdout_only=False)
    assert insample["medianBaseline"] < held["medianBaseline"] / 2, (
        insample["medianBaseline"], held["medianBaseline"])


def test_the_corpus_puts_its_peak_inside_the_phrase(profile):
    """The one near-unanimous fact in the measurement, and the only part of the
    profile scored as a hard requirement rather than a band."""
    assert profile["peakInteriorRate"] > 0.9, profile["peakInteriorRate"]


def test_the_two_roadmap_claims_the_corpus_rejects(profile):
    """Phase 3.4 was specified as 'exactly one spike per phrase placed at the
    phrase climax'. Both halves are measurably false, and this test pins the
    measurement so nobody re-adds them as constraints later.

    Deliberately asserted as inequalities against chance, not as exact numbers:
    the point is the direction and the magnitude, and those hold across models."""
    assert profile["exactlyOneSpikeRate"] < 0.5, (
        "if most phrases really did have exactly one spike, the 'one spike' "
        "constraint would be justified after all -- re-read the docstring")
    assert profile["medianSpikes"] >= 2
    assert profile["peakIsPitchClimaxRate"] < 0.35, (
        "IC peak and pitch climax coincide only slightly above chance")
    assert profile["medianPeakDominance"] < 0.5, (
        "the top note leads a cluster; it is not an isolated spike")


# ---------------------------------------------------------------------------
# 2. Scoring geometry, on synthetic curves.
# ---------------------------------------------------------------------------
def _flat_then(peak_at, n=13, base=2.5, peak=8.0):
    ic = [base] * n
    if peak_at is not None:
        ic[peak_at] = peak
    return ic


def _score(ic, profile):
    """profile_cost's per-phrase scoring, applied to one synthetic curve."""
    pitches = list(range(len(ic)))       # monotonic: pitch climax is the last note
    p = IP.phrase_profile(ic, list(range(len(ic))), pitches)
    terms = {
        "baseline": IP._hinge(p["baseline"], profile["baselineBand"]),
        "peakOverBase": IP._hinge(p["peakOverBase"], profile["peakOverBaseBand"]),
        "peakPos": IP._hinge(p["peakPos"], profile["peakPosBand"]),
        "peakInterior": 0.0 if p["peakIsInterior"] else IP.PEAK_INTERIOR_PENALTY,
    }
    return sum(terms.values()), terms, p


def test_a_peak_in_the_right_place_beats_a_flat_curve(profile):
    """The direction that matters. A mean-IC objective ranks the flat curve
    first (it is more predictable); the profile must rank it last."""
    good, _, _ = _score(_flat_then(8), profile)     # peak at 0.67 of the phrase
    flat, _, _ = _score(_flat_then(None), profile)
    assert good < flat, (good, flat)


def test_a_peak_on_the_last_note_costs_more_than_the_same_peak_inside(profile):
    inside, _, _ = _score(_flat_then(8), profile)
    final, terms, _ = _score(_flat_then(12), profile)
    assert final > inside
    assert terms["peakInterior"] == IP.PEAK_INTERIOR_PENALTY


def test_a_peak_on_the_first_note_is_also_penalised(profile):
    """The PPM has no phrase-boundary viewpoint, so IC at a phrase start is
    inflated by the model's ignorance. Rewarding it would reward the blind
    spot."""
    _, terms, _ = _score(_flat_then(0), profile)
    assert terms["peakInterior"] == IP.PEAK_INTERIOR_PENALTY


def test_too_little_surprise_costs_as_much_as_too_much(profile):
    """Two-sided, unlike mean IC. This is the property that resolves the
    tension Phase 3.2 measured: an objective you can satisfy by being ever more
    predictable will be, and this one cannot be."""
    lo, hi = profile["peakOverBaseBand"]
    under, _, _ = _score(_flat_then(8, peak=2.5 + lo / 2), profile)
    over, _, _ = _score(_flat_then(8, peak=2.5 + hi * 3), profile)
    assert under > 0 and over > 0


def test_baseline_uses_the_median_not_the_mean(profile):
    """The peak must not raise the baseline it is measured against."""
    ic = _flat_then(8, n=13, base=2.5, peak=40.0)
    _, _, p = _score(ic, profile)
    assert p["baseline"] == pytest.approx(2.5)
    assert p["meanIC"] > 4.0, "sanity: the mean IS dragged, the baseline is not"


# ---------------------------------------------------------------------------
# 3. Scoring real generated melodies.
# ---------------------------------------------------------------------------
def test_generated_melodies_are_scorable_and_have_several_phrases(model, profile):
    """Phase 3.4 needs phrases to exist. Before melody_gen grew a phrase plan,
    every generated melody segmented into exactly ONE 47-note phrase and the
    profile was undefined in practice."""
    for seed in (1, 2, 3):
        records, _info = MG.generate(n_bars=8, bpm=108, seed=seed, model=model)
        out = IP.profile_cost(records, model, profile=profile)
        assert out["cost"] is not None, out["why"]
        assert out["nPhrases"] >= 2, (seed, out["nPhrases"])
        for p in out["phrases"]:
            assert p["n"] >= IP.PHRASE_MIN_NOTES


def test_unscorable_is_reported_not_scored_as_zero(model, profile):
    """A melody with no phrase long enough has no shape. Returning 0.0 would
    make it the best candidate in any search."""
    records, _ = MG.generate(n_bars=8, bpm=108, seed=1, model=model)
    short = records[:2]
    out = IP.profile_cost(short, model, profile=profile)
    assert out["cost"] is None
    assert "unscorable" in out["why"]


def test_temperature_is_calibrated_to_the_measured_baseline_band(model, profile):
    """SAMPLING_TEMPERATURE is a measurement, not a taste. At T=1.0 the fused
    geometric mean is sharp enough that generated phrases sit well BELOW the
    corpus baseline band; the shipped default was picked as the argmin of
    profile cost. This asserts the direction, which is what would break if
    someone reset it to 1.0."""
    assert MG.SAMPLING_TEMPERATURE > 1.0
    cold, warm = [], []
    for seed in (1, 2, 3, 4):
        for T, bucket in ((1.0, cold), (MG.SAMPLING_TEMPERATURE, warm)):
            recs, _ = MG.generate(n_bars=8, bpm=108, seed=seed, model=model,
                                  temperature=T)
            out = IP.profile_cost(recs, model, profile=profile)
            bucket += [p["baseline"] for p in out["phrases"]]
    lo, _hi = profile["baselineBand"]
    assert statistics.median(cold) < lo, statistics.median(cold)
    assert statistics.median(warm) > statistics.median(cold)


def test_ic_profile_tiebreak_holds_surprise_at_corpus_level(model, profile):
    """THE Phase 3.4 result. Both tiebreaks land every seed in band -- the band
    GATE does that, not the tiebreak. The difference is where they leave the
    surprise, and the right quantity to compare is the one the profile actually
    targets: each phrase's baseline IC against the corpus baseline band.

    Re-measured 2026-08-05 over 6 seeds x 24 attempts, the SHIPPED
    generate_best default (corpus band [2.11, 3.25]):

      tiebreak      median phrase baseline   phrases below band   profile cost
      ic_profile            2.164                  5/12               0.156
      total                 1.972                  9/13               0.828

    Ranking on the objective total drives the baseline BELOW the corpus on 69%
    of phrases; the profile leaves it below on 42%. Mean IC would be the wrong
    statistic here -- it includes the peak, so it sits above the baseline by
    construction, and its signed error cancels across seeds.

    THE BUDGET IS 24 BECAUSE THAT IS WHAT SHIPS, AND IT USED TO BE 8. The
    corpus-derived write floor (DECISIONS.md Section 13.7) made a fully in-band
    candidate rarer, and at 8 attempts seed 2 stopped clearing the band gate on
    arch_score for BOTH tiebreaks -- which broke this test's opening premise
    that the gate lands every seed in band. Measured at 24 the premise holds
    again, all three comparisons below still hold, and the table above is the
    re-measurement rather than the old 8-attempt numbers carried forward. The
    earlier reading, for the record: ic_profile 2.233 / 4-of-12 / 0.347 and
    total 1.946 / 9-of-13 / 0.890.
    """
    lo, _hi = profile["baselineBand"]
    res = {}
    for tb in ("ic_profile", "total"):
        bases, costs = [], []
        for seed in (1, 2, 3, 4, 5, 6):
            records, info = MG.generate_best(attempts=24, n_bars=8, bpm=108,
                                             seed=seed, model=model, tiebreak=tb)
            assert info["score"]["n_metrics_out_of_band"] == 0, (tb, seed)
            out = IP.profile_cost(records, model, profile=profile)
            bases += [p["baseline"] for p in out["phrases"]]
            costs.append(out["cost"])
        res[tb] = (statistics.median(bases),
                   sum(1 for b in bases if b < lo) / len(bases),
                   statistics.median(costs))
    assert res["ic_profile"][0] > res["total"][0], res
    assert res["ic_profile"][1] < res["total"][1], res
    assert res["ic_profile"][2] < res["total"][2], res


# ---------------------------------------------------------------------------
# 4. Phrase segmentation agrees with the rest of the project.
# ---------------------------------------------------------------------------
def test_phrases_use_the_same_gap_rule_as_nct_classify(model):
    """One definition of 'phrase' in the project, or the deviation engine and
    the NCT classifier disagree about which notes are in which phrase."""
    records, _ = MG.generate(n_bars=8, bpm=108, seed=1, model=model)
    _ic, sounded = IP.ic_curve(model, records, "major", 4)
    mine = IP.phrases_of(sounded, 4)
    assert sum(len(p) for p in mine) == len(sounded)
    assert all(p for p in mine)
    # rebuild with a gap of 0 -> one phrase per note; with a huge gap -> one
    # phrase overall. Both are the degenerate ends of the same rule.
    assert len(IP.phrases_of(sounded, 4, gap=0.0)) == len(sounded)
    assert len(IP.phrases_of(sounded, 4, gap=1e6)) == 1
    assert PHRASE_GAP_BEATS == 1.0


def test_phrase_rest_clears_both_gap_conventions():
    """nct_classify/ic_profile split at >= 1 BEAT; hitmetrics' arch_score splits
    at > 1 SECOND. At 108 BPM one beat is 0.56 s, so a beat-sized rest would give
    the project phrases for one half of itself and not the other."""
    for bpm in (70, 108, 150):
        cells = MG.phrase_rest_cells(bpm, 4)
        beats = cells / 4.0
        assert beats >= PHRASE_GAP_BEATS - 1e-9, (bpm, beats)
        assert beats * 60.0 / bpm > MG.ARCH_PHRASE_GAP_S - 1e-9, (bpm, beats)
