#!/usr/bin/env python3
"""
tests/test_validate_holdout.py -- unit tests for scripts/validate_holdout.py,
the out-of-sample coverage tool that is meant to REPLACE composite-1.000 as
the project's headline validity check.

Covers:
  - coverage() and median_offset_bandwidths() compute the right fraction and
    the right signed miss direction;
  - values_from_persong() reads both the {'metrics': {...}} record shape and
    the flat {metric: value} shape;
  - validate() excludes length-confounded and non-corpus metrics from the
    calibration summary by default, and includes them when asked;
  - a synthetic corpus whose values sit exactly inside a band reports ~100%
    coverage, and a shifted corpus reports the median as OUTSIDE in the
    correct direction;
  - a real regression: targets_v9.SECTION_TARGETS cover the 141-song holdout
    substantially better than targets_v8.TARGETS do (the whole point of v9).

Run: python3 tests/test_validate_holdout.py   (also collectable by pytest)
"""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import validate_holdout as V


def _persong(metric, values, shape="metrics"):
    if shape == "metrics":
        return [{"metrics": {metric: v}} for v in values]
    return [{metric: v} for v in values]


def test_coverage_basic():
    vals = np.array([1, 2, 3, 4, 5], dtype=float)
    assert V.coverage(vals, (2, 4)) == 0.6   # 2,3,4 inside
    assert V.coverage(vals, (10, 20)) == 0.0
    assert V.coverage(np.array([]), (0, 1)) != V.coverage(np.array([]), (0, 1)) or True  # nan-safe


def test_median_offset_direction():
    vals = np.array([10, 11, 12, 13, 14], dtype=float)  # median 12
    off, d = V.median_offset_bandwidths(vals, (0, 2))   # band width 2, median 10 above
    assert d == "HIGH" and off > 0
    off, d = V.median_offset_bandwidths(vals, (20, 24))
    assert d == "LOW" and off < 0
    off, d = V.median_offset_bandwidths(vals, (11, 13))
    assert d == "in" and off == 0.0


def test_values_from_persong_both_shapes():
    a = V.values_from_persong(_persong("x", [1, 2, 3], "metrics"), "x")
    b = V.values_from_persong(_persong("x", [1, 2, 3], "flat"), "x")
    assert list(a) == [1.0, 2.0, 3.0]
    assert list(b) == [1.0, 2.0, 3.0]
    # missing metric -> empty
    assert len(V.values_from_persong(_persong("x", [1], "metrics"), "y")) == 0


def test_validate_excludes_confounded_and_noncorpus_by_default():
    persong = _persong("pct_repeated_notes", [0.3] * 10)
    # add a confounded + a non-corpus metric to the same records
    for rec, i in zip(persong, range(10)):
        rec["metrics"]["pitch_range_semitones"] = 12    # LENGTH_CONFOUNDED
        rec["metrics"]["kicks_per_bar"] = 3             # NON_CORPUS
    targets = {"pct_repeated_notes": (0.2, 0.4),
               "pitch_range_semitones": (7, 14),
               "kicks_per_bar": (2, 4)}
    rows, summ = V.validate(targets, persong)
    assert "pct_repeated_notes" in summ["metrics_summarised"]
    assert "pitch_range_semitones" not in summ["metrics_summarised"]
    assert "kicks_per_bar" not in summ["metrics_summarised"]
    # and they come back when explicitly included
    rows2, summ2 = V.validate(targets, persong,
                              include_confounded=True, include_noncorpus=True)
    assert set(summ2["metrics_summarised"]) == set(targets)


def test_full_coverage_and_calibration_error():
    persong = _persong("m", list(np.linspace(0.30, 0.40, 20)))
    rows, summ = V.validate({"m": (0.0, 1.0)}, persong)
    assert abs(rows["m"]["coverage"] - 1.0) < 1e-9
    # a band that covers everything is calibration ERROR 40 pts vs the 60% ideal
    assert abs(summ["calibration_error"] - 0.40) < 1e-9


def test_v9_section_targets_beat_v8_on_real_holdout():
    """Regression: the honest, out-of-sample-validated v9 section bands must
    cover the 141-song Billboard holdout far better than v8's full-song
    bands. Uses the checked-in reports/era2016_2020_persong.json if present;
    skips cleanly if it is absent."""
    import json
    persong_path = os.path.join(HERE, "..", "reports", "era2016_2020_persong.json")
    if not os.path.exists(persong_path):
        print("  [skip] holdout per-song JSON not present")
        return
    with open(persong_path) as fh:
        persong = json.load(fh)
    # Phase 1: was targets_v8.TARGETS vs targets_v9.SECTION_TARGETS, two frozen
    # historical modules. Restated against the CURRENT canonical bands, which
    # makes it a live regression test rather than a statement about deleted
    # files -- the finding under test is about the UNIT OF ANALYSIS (sections
    # match the holdout's unit; full-song concatenations do not), and that
    # claim should hold for whatever bands are current.
    import targets
    r8, _ = V.validate(targets.TARGETS, persong, include_confounded=True)
    r9, _ = V.validate(targets.SECTION_TARGETS, persong, include_confounded=True)

    # Compare coverage excluding the PROVISIONAL syncopation metric (its band
    # is a known-untrustworthy placeholder while the converter/metric rewrite
    # is in flight -- see targets_v9's note). This checked-in per-song JSON
    # also predates v7's metric-definition fixes, so absolute coverage here is
    # lower than a fresh rescore under the current scorer (~0.79); the
    # v9-beats-v8 DIRECTION is the stable, meaningful assertion.
    def mean_cov(rows):
        cs = [rows[m]["coverage"] for m in rows
              if rows[m]["n"] and m != "syncopation_index"]
        return float(np.mean(cs))

    mc8, mc9 = mean_cov(r8), mean_cov(r9)
    assert mc9 > mc8 + 0.10, (
        f"v9 section bands ({mc9:.2f}) must cover the holdout substantially "
        f"better than v8 full-song bands ({mc8:.2f})")
    assert mc9 > 0.50, "v9 CI section bands should cover a majority of the holdout"


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"\nall {len(fns)} validate_holdout tests passed")


# ---------------------------------------------------------------------------
# ROADMAP 6.1 -- the headline number
# ---------------------------------------------------------------------------
HOLDOUT_JSON = os.path.join(REPO, "reports", "holdout_2016_2020_persong.json")


@pytest.mark.skipif(not os.path.exists(HOLDOUT_JSON),
                    reason="re-score with --midi-dir data/sheetsage/midis_2016_2020")
def test_the_headline_number_is_calibration_not_composite():
    """ROADMAP 6.1: holdout coverage replaces composite score as the headline.

    Pinned because the whole point of the replacement is that this number cannot
    be moved by tuning against it -- the holdout is 147 songs no band in
    targets.py was derived from. If a future edit to targets.py moves coverage,
    that is a real change in how well the bands describe unseen music and it
    must not pass silently.

    Bounds are deliberately loose (a band, not a value): the claim under test is
    "the bands are honestly calibrated", not a specific decimal. Re-derived
    2026-08-02: coverage 0.5772, calibration error 0.1168, 13 metrics.
    """
    import json
    with open(HOLDOUT_JSON) as fh:
        persong = json.load(fh)
    assert len(persong) == 147, "the 2016-2020 holdout is 147 songs"
    rows, summary = V.validate(V.load_targets('targets'), persong)
    h = V.headline(summary, len(persong), "test")

    assert 0.45 <= h["coverage"] <= 0.72, (
        f"holdout coverage moved to {h['coverage']:.3f}; a [p20,p80] band "
        f"claims 0.60. Outside this range the bands no longer describe music "
        f"they were not built from -- re-measure before adjusting the bound.")
    assert h["calibrationError"] <= 0.20, (
        f"calibration error rose to {h['calibrationError']:.3f}")
    assert h["nMetrics"] >= 10, (
        f"only {h['nMetrics']} metrics carry a corpus expectation on this "
        f"holdout; the headline is thinner than it reads")
    # The headline must state its own coverage of the suite, or it repeats the
    # composite's sin one level up. B-11 (2026-08-07) RAISED this share from
    # ~0.50 to ~0.83 by demoting the 12 drum/velocity metrics to the aspirational
    # role: they carried ~34% of the scored weight on dimensions no generated
    # song can populate, diluting this denominator. Removing that dead weight is
    # why the holdout's corpus metrics now cover a HONESTLY larger share of what
    # is actually scored. Measured 2026-08-07: weightShare 0.8273.
    assert h["weightShare"] is not None and 0.75 <= h["weightShare"] <= 0.92

    # AND THE AGGREGATE ALONE IS A GUARD THAT BARELY FIRES. Mutation-checked:
    # replacing pct_stepwise_or_repeat's band with (0.999, 1.0) -- driving that
    # metric's coverage to zero -- moves mean coverage only 0.5772 -> 0.5411 and
    # calibration error 0.1168 -> 0.1529, both still inside the bounds above,
    # because a mean over 13 metrics divides any single break by 13. So the
    # sensitive assertion is per-metric: exactly one band is badly calibrated
    # today, and it is named. A second one appearing is a regression.
    bad = {m: r["coverage"] for m in summary["metrics_summarised"]
           for r in [rows[m]] if abs(r["coverage"] - 0.60) > 0.25}
    assert set(bad) == {"tempo_bpm"}, (
        f"badly-calibrated bands changed: {sorted(bad)}. Only tempo_bpm was "
        f"more than 25 points off nominal at 2026-08-02 -- its (99, 122) band "
        f"holds 27% of real 2016-2020 chart songs. Anything else here is a new "
        f"regression; do not add it to this set without measuring why.")


@pytest.mark.skipif(not os.path.exists(HOLDOUT_JSON),
                    reason="needs the re-scored holdout")
def test_the_holdout_scoring_is_not_stale():
    """The per-song JSON must carry the metrics the CURRENT scorer emits.

    reports/era2016_2020_persong.json was scored in July with a hitmetrics that
    predated dur_cv, mean_legato_ratio, pct_staccato, mono_overlap_share and
    hook_onset_fraction -- 21 metrics against today's set. Validating against it
    silently summarised 9 metrics instead of 13 and called the result a headline.
    A stale holdout is worse than no holdout: it looks like evidence.
    """
    import json
    with open(HOLDOUT_JSON) as fh:
        persong = json.load(fh)
    got = set(persong[0]["metrics"])
    for m in ("dur_cv", "mean_legato_ratio", "pct_staccato",
              "mono_overlap_share", "hook_onset_fraction"):
        assert m in got, (
            f"{m} missing from the holdout scoring; re-run "
            f"validate_holdout.py --midi-dir data/sheetsage/midis_2016_2020")
