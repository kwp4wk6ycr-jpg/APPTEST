#!/usr/bin/env python3
"""
tests/test_corpus_stats.py -- unit tests for scripts/corpus_stats.py's
uncertainty machinery (added when point-estimate bands were replaced with
bootstrap-CI-aware ones).

Covers:
  - the bootstrap percentile CI brackets the point estimate and is
    reproducible under a fixed seed;
  - summarize() emits BOTH a point band and a (wider) CI band, and the CI
    band contains the point band;
  - the MIN_N floor actually suppresses tiny-n metrics (the whole point of
    raising it from the old n>=3);
  - degenerate all-equal distributions (e.g. the corpus's all-zero drum
    metrics) are dropped, not emitted as a (0,0) band;
  - precision_ratio / n_needed_for behave sanely and shrink with n.

Run: python3 tests/test_corpus_stats.py   (also collectable by pytest)
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import corpus_stats as cs


def test_bootstrap_ci_brackets_point_estimate_and_is_reproducible():
    rng = np.random.default_rng(0)
    vals = rng.normal(10, 2, size=60)
    p20 = float(np.percentile(vals, 20))
    lo, hi = cs.bootstrap_percentile_ci(vals, 20, b=2000, seed=123)
    assert lo <= p20 <= hi, f"CI [{lo},{hi}] must bracket the point p20 {p20}"
    # same seed -> identical result
    lo2, hi2 = cs.bootstrap_percentile_ci(vals, 20, b=2000, seed=123)
    assert (lo, hi) == (lo2, hi2)


def test_bootstrap_ci_shrinks_with_n():
    rng = np.random.default_rng(1)
    base = rng.normal(0, 1, size=1000)
    small = base[:20]
    large = base[:400]
    w_small = np.subtract(*reversed(cs.bootstrap_percentile_ci(small, 20, b=2000, seed=7)))
    w_large = np.subtract(*reversed(cs.bootstrap_percentile_ci(large, 20, b=2000, seed=7)))
    assert w_large < w_small, "more data must give a tighter CI on the percentile"


def test_summarize_emits_point_and_ci_bands_with_ci_wider():
    rng = np.random.default_rng(2)
    vals = {"m": list(rng.normal(5, 1.5, size=40))}
    rows, point, ci = cs.summarize(vals, min_n=20, b=3000, seed=5)
    assert "m" in point and "m" in ci
    plo, phi = point["m"]
    clo, chi = ci["m"]
    # CI band = (p20 CI lower, p80 CI upper) must contain the point band
    assert clo <= plo and chi >= phi, "CI band must be at least as wide as the point band"
    r = rows["m"]
    assert r["n"] == 40
    assert 0.0 <= r["in_sample_coverage"] <= 1.0
    assert np.isfinite(r["precision"])


def test_min_n_floor_suppresses_small_samples():
    vals = {"tiny": [1.0, 2.0, 3.0, 4.0], "ok": list(range(25))}
    rows, point, ci = cs.summarize(vals, min_n=cs.MIN_N)
    assert "tiny" not in point, "n=4 must not produce a band under the raised floor"
    assert "ok" in point, "n=25 should produce a band"
    # and the historically-indefensible n>=3 floor would have emitted 'tiny'
    rows3, point3, _ = cs.summarize(vals, min_n=3)
    assert "tiny" in point3, "sanity: with min_n=3 the tiny sample IS emitted (the old bug)"


def test_degenerate_all_equal_distribution_is_dropped():
    # the four drum metrics read exactly 0.0 for every corpus song; a (0,0)
    # band is meaningless and must be suppressed so the literature default
    # survives instead.
    vals = {"drum": [0.0] * 30, "real": list(np.linspace(0, 10, 30))}
    rows, point, ci = cs.summarize(vals, min_n=20)
    assert "drum" not in point and "drum" not in ci
    assert "real" in point


def test_precision_ratio_and_n_needed():
    # edge CIs each 1 wide, band 4 wide -> precision 0.25
    pr = cs.precision_ratio((0, 1), (10, 11), 2.0, 6.0)
    assert abs(pr - 0.25) < 1e-9
    # to halve precision you need ~4x the data (1/sqrt(n))
    n = cs.n_needed_for(0.5, 22, 0.25)
    assert abs(n - 88) < 1e-6


def test_ci_band_over_covers_in_sample():
    # a CI band is deliberately conservative: its in-sample coverage should
    # meet or exceed the nominal 60% of the point band.
    rng = np.random.default_rng(3)
    vals = rng.normal(0, 1, size=50)
    plo, phi = np.percentile(vals, [20, 80])
    clo = cs.bootstrap_percentile_ci(vals, 20, b=3000, seed=1)[0]
    chi = cs.bootstrap_percentile_ci(vals, 80, b=3000, seed=1)[1]
    point_cov = np.mean((vals >= plo) & (vals <= phi))
    ci_cov = np.mean((vals >= clo) & (vals <= chi))
    assert ci_cov >= point_cov >= 0.5


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"\nall {len(fns)} corpus_stats tests passed")
