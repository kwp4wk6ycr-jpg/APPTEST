"""Tests for scripts/search_objective.py -- the objective a search optimises.

The point of this module is that it has a GRADIENT where the reporting scorer
deliberately has none. That claim is the first thing tested, by measurement, in
both directions -- because "we added a search objective" is worthless if the new
function is as flat as the old one, and the flatness of the old one is a
deliberate property that must not silently acquire a peak either.
"""

import math
import os
import sys

import pretty_midi
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))

import hitmetrics as H  # noqa: E402
import search_objective as SO  # noqa: E402
import targets as T  # noqa: E402


# ---------------------------------------------------------------------------
# 1. The motivating property: a gradient where score_metric is a plateau.
# ---------------------------------------------------------------------------
def test_score_metric_is_flat_inside_the_band():
    """The premise. If this ever fails, the reporting scorer has grown a peak
    it is not entitled to -- the bands are intervals precisely because this
    corpus cannot resolve differences inside them."""
    lo, hi = T.TARGETS["syncopation_index"]
    inside = [lo, lo + (hi - lo) * 0.25, (lo + hi) / 2, hi - (hi - lo) * 0.1, hi]
    scores = [H.score_metric("syncopation_index", v) for v in inside]
    assert all(s == pytest.approx(1.0) for s in scores), (
        f"score_metric is no longer flat inside the band: {list(zip(inside, scores))}")


def test_band_hinge_is_zero_inside_and_grows_outside():
    """The hinge must be exactly 0 inside the band -- not merely small -- or it
    would pull every metric toward the corpus mean and optimise for the most
    average possible song, which contradicts the project's "one calibrated
    deviation" thesis."""
    lo, hi = T.TARGETS["syncopation_index"]
    for v in (lo, (lo + hi) / 2, hi):
        total, detail = SO.band_hinge({"syncopation_index": v})
        assert total == 0.0, f"hinge {total} at in-band value {v}"
        assert detail == {}

    # Outside, it must be strictly monotone in distance -- this is the gradient.
    sigma = T.CORPUS_MOMENTS["syncopation_index"]["sigma"]
    costs = []
    for k in (0.5, 1.0, 2.0, 4.0):
        total, _ = SO.band_hinge({"syncopation_index": hi + k * sigma})
        costs.append(total)
    assert all(b > a > 0 for a, b in zip(costs, costs[1:])), (
        f"hinge not strictly increasing outside the band: {costs}")


def test_hinge_gradient_exists_exactly_where_score_metric_has_none():
    """Side by side, on values where the reporting scorer cannot distinguish
    two candidates but a search must be able to."""
    lo, hi = T.TARGETS["onset_density"]
    sigma = T.CORPUS_MOMENTS["onset_density"]["sigma"]
    near, far = hi + 0.5 * sigma, hi + 3.0 * sigma

    # score_metric CAN separate these two (both out of band), so pick the case
    # that matters: two candidates the hinge ranks and score_metric ties.
    a, b = (lo + hi) / 2, hi
    assert H.score_metric("onset_density", a) == H.score_metric("onset_density", b)
    # Both in band -> hinge also ties at 0. That is correct and intended: inside
    # the band the gradient comes from PPM, not from the target term.
    assert SO.band_hinge({"onset_density": a})[0] == SO.band_hinge({"onset_density": b})[0] == 0.0

    # And outside, the hinge is quadratic while score_metric is linear and
    # floors at 0 -- so score_metric stops distinguishing badly-out candidates
    # entirely once they are one band width out, and the hinge never does.
    band_width = hi - lo
    way_out = hi + 3 * band_width
    further = hi + 6 * band_width
    assert H.score_metric("onset_density", way_out) == 0.0
    assert H.score_metric("onset_density", further) == 0.0, (
        "score_metric floors at 0, so it cannot rank two hopeless candidates")
    assert (SO.band_hinge({"onset_density": further})[0]
            > SO.band_hinge({"onset_density": way_out})[0] > 0), (
        "the hinge must keep ranking candidates that score_metric has floored")
    assert SO.band_hinge({"onset_density": far})[0] > SO.band_hinge({"onset_density": near})[0]


# ---------------------------------------------------------------------------
# 2. Constraints gate rather than penalise.
# ---------------------------------------------------------------------------
def test_constraint_violation_is_infeasible_not_expensive():
    """A finite penalty is tradeable: enough good syncopation would buy an
    unsingable melody. Infeasible is not a large number, it is not a number."""
    metrics = {"mono_overlap_share": 0.5, "syncopation_index": 0.25}
    out = SO.evaluate(metrics)
    assert out["feasible"] is False
    assert out["total"] == math.inf
    assert "mono_overlap_share" in out["constraint_violations"]
    assert "not tradeable" in out["why"]


def test_no_amount_of_band_perfection_rescues_a_violation():
    """Explicitly: a candidate that is dead-centre on EVERY scored band is
    still rejected for one constraint failure."""
    perfect = {k: (lo + hi) / 2 for k, (lo, hi) in T.TARGETS.items()
               if T.METRIC_ROLE.get(k) == "scored"}
    clean = SO.evaluate(dict(perfect, mono_overlap_share=0.0,
                             pct_articulate_notes=1.0))
    assert clean["feasible"] is True
    assert clean["band_hinge"] == 0.0

    violating = SO.evaluate(dict(perfect, mono_overlap_share=0.02,
                                 pct_articulate_notes=1.0))
    assert violating["feasible"] is False
    assert violating["total"] == math.inf


def test_constraints_pass_when_satisfied():
    ok, violations = SO.constraint_check({"mono_overlap_share": 0.0,
                                          "pct_articulate_notes": 1.0})
    assert ok and violations == {}


def test_absent_metrics_are_not_penalised():
    """Unmeasured is not bad -- the same convention drum_metrics() follows by
    returning {} for a drumless file. A candidate with no drum track must not
    be charged for the drum bands."""
    total, detail = SO.band_hinge({"syncopation_index": 0.25})
    assert total == 0.0 and detail == {}
    ok, violations = SO.constraint_check({})
    assert ok and violations == {}


# ---------------------------------------------------------------------------
# 3. Only scored metrics enter the hinge.
# ---------------------------------------------------------------------------
def test_hinge_ignores_constraint_and_reported_metrics():
    """A constraint must not also be charged through the hinge -- it would be
    counted twice, and worse, tradeably the second time."""
    for k in list(T.CONSTRAINTS) + list(T.REPORTED):
        band = T.TARGETS.get(k)
        if band is None:
            continue
        total, detail = SO.band_hinge({k: band[1] + 1000.0})
        assert total == 0.0, f"{k} is a {T.METRIC_ROLE[k]} but contributes {total}"
        assert k not in detail


def test_hinge_weights_metrics_by_their_derived_weight():
    """Two metrics equally far outside their bands in sigmas should contribute
    in proportion to WEIGHTS, so the search inherits the same evidence-based
    ranking the composite uses."""
    a, b = "mean_chord_surprise", "n_unique_chords"  # prec 0.49 vs 1.00
    assert T.WEIGHTS[a] > T.WEIGHTS[b]
    ca, _ = SO.band_hinge({a: T.TARGETS[a][1] + T.CORPUS_MOMENTS[a]["sigma"]})
    cb, _ = SO.band_hinge({b: T.TARGETS[b][1] + T.CORPUS_MOMENTS[b]["sigma"]})
    assert ca > cb, f"{a} (better-resolved band) must cost more than {b}: {ca} vs {cb}"
    assert ca / cb == pytest.approx(T.WEIGHTS[a] / T.WEIGHTS[b], rel=1e-6)


# ---------------------------------------------------------------------------
# 4. The objective does not touch the reporting scorer.
# ---------------------------------------------------------------------------
def test_evaluating_does_not_mutate_targets_or_weights():
    """2.1's actual requirement: add a search objective WITHOUT corrupting the
    reporting scorer. A module that reached in and peaked score_metric, or
    quietly reweighted, would pass every test above and fail the phase."""
    before_targets = dict(H.TARGETS)
    before_weights = dict(H.WEIGHTS)
    lo, hi = T.TARGETS["syncopation_index"]
    before_mid = H.score_metric("syncopation_index", (lo + hi) / 2)

    SO.evaluate({"syncopation_index": 0.9, "mono_overlap_share": 0.0})

    assert dict(H.TARGETS) == before_targets
    assert dict(H.WEIGHTS) == before_weights
    assert H.score_metric("syncopation_index", (lo + hi) / 2) == before_mid


# ---------------------------------------------------------------------------
# 5. End-to-end on real files.
# ---------------------------------------------------------------------------
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_evaluate_midi_on_a_corpus_song_is_feasible_and_finite():
    import glob
    songs = sorted(glob.glob(os.path.join(REPO, "data", "validated_midis", "*.mid")))
    if not songs:
        pytest.skip("no corpus MIDIs present")
    out = SO.evaluate_midi(songs[0], model=None)
    assert out["feasible"] is True, out["constraint_violations"]
    assert math.isfinite(out["total"])
    # No PPM model passed, so the objective is the hinge alone.
    assert out["ppm_mean_ic_bits"] is None
    assert out["total"] == pytest.approx(SO.HINGE_SCALE * out["band_hinge"])


def test_generated_demo_track_is_rejected_for_overlapping_melody():
    """The finding this module surfaced immediately: data/track_v9.mid scores a
    composite of 1.000 against the bands it was hand-tuned toward, and is
    INFEASIBLE here -- roughly half its melody transitions sound two pitches at
    once, which the 28-metric composite could not see at all. Kept as a test so
    a future composer cannot quietly reintroduce it."""
    path = os.path.join(REPO, "data", "track_v9.mid")
    if not os.path.exists(path):
        pytest.skip("data/track_v9.mid not present")
    out = SO.evaluate_midi(path, model=None)
    assert out["feasible"] is False
    assert "mono_overlap_share" in out["constraint_violations"]
    assert out["constraint_violations"]["mono_overlap_share"]["value"] > 0.4


def test_ppm_term_discriminates_between_real_songs():
    """Mean IC must actually vary across songs, or the inside-the-band gradient
    the design leans on does not exist."""
    import glob
    model = SO.load_model()
    if model is None:
        pytest.skip("no data/ppm_model.json")
    songs = sorted(glob.glob(os.path.join(REPO, "data", "validated_midis", "*.mid")))[:6]
    if len(songs) < 3:
        pytest.skip("need a few corpus MIDIs")
    ics = []
    for s in songs:
        out = SO.evaluate_midi(s, model=model)
        if out["ppm_mean_ic_bits"] is not None:
            ics.append(out["ppm_mean_ic_bits"])
    assert len(ics) >= 3
    assert max(ics) - min(ics) > 0.25, (
        f"PPM mean IC barely varies across songs ({ics}) -- it cannot serve as "
        f"the in-band gradient")
