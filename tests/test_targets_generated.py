"""targets.py is GENERATED. These tests keep the literal honest.

The point of splitting derive_targets.py (hand-written, carries all rationale)
from targets.py (generated, pure data) is to get reproducibility AND
auditability at the same time -- a band change shows up as a readable diff
instead of silently reappearing at import time, which is what
targets_v10.py did.

That only holds if the committed literal actually matches what the corpus
produces. Hence the no-op check.
"""

import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import targets  # noqa: E402


def test_regenerating_targets_is_a_noop():
    """The committed targets.py must be exactly what derive_targets.py emits
    from the current corpus. If this fails, either someone hand-edited a
    generated file or data/validated_midis/ changed without the bands being
    re-cut -- both of which are exactly the drift this split exists to catch.

    Fix: python scripts/derive_targets.py"""
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "derive_targets.py"), "--check"],
                       cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert p.returncode == 0, (
        "targets.py is stale relative to the corpus.\n"
        "Run: python scripts/derive_targets.py\n\n"
        f"{p.stdout[-4000:]}\n{p.stderr[-1000:]}")


def test_targets_module_imports_nothing():
    """targets.py must stay import-free so hitmetrics.py can import it without
    a cycle. This is the property that let the built-in-preset footgun die:
    hitmetrics used to carry its own hardcoded TARGETS because importing a
    targets module would have cycled."""
    import ast
    with open(os.path.join(SCRIPTS, "targets.py")) as fh:
        tree = ast.parse(fh.read())
    imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert not imports, f"targets.py must be pure data, found imports: {imports}"


def test_every_target_declares_a_provenance_tier():
    """Guardrail #3 from the project's own lessons-learned: every number
    carries provenance. No metric may ship a band without one."""
    missing = [k for k in targets.TARGETS if k not in targets.TARGET_META]
    assert not missing, f"bands with no TARGET_META entry: {missing}"
    untiered = [k for k, m in targets.TARGET_META.items() if not m.get("tier")]
    assert not untiered, f"metrics with no evidence tier: {untiered}"


def test_metric_order_covers_every_metric_in_every_role():
    """METRIC_ORDER is the display/emit order and must name every metric,
    whatever its role. It is deliberately WIDER than TARGETS: reported-only
    metrics carry no band, so they are absent from TARGETS by design."""
    assert set(targets.METRIC_ORDER) == set(targets.METRIC_ROLE), (
        "METRIC_ORDER and METRIC_ROLE disagree: "
        f"{set(targets.METRIC_ORDER) ^ set(targets.METRIC_ROLE)}")
    assert set(targets.TARGETS) <= set(targets.METRIC_ORDER), (
        f"banded metrics missing from METRIC_ORDER: "
        f"{set(targets.TARGETS) - set(targets.METRIC_ORDER)}")


# ---------------------------------------------------------------------------
# METRIC_ROLE invariants (Phase 2). The roles only mean something if the
# declaration and the enforcement cannot drift apart.
# ---------------------------------------------------------------------------
def test_scored_iff_weighted():
    """THE role invariant. WEIGHTS membership is what actually keeps a metric
    out of the composite (analyze() sums `for k in scores if k in WEIGHTS`),
    while METRIC_ROLE is what a reader believes. If those two disagree, one of
    them is lying -- and the failure is silent, which is how pct_articulate_notes
    collected full weight on a value it read as 1.0 for every song in the
    corpus."""
    scored = {k for k, r in targets.METRIC_ROLE.items() if r == "scored"}
    weighted = set(targets.WEIGHTS)
    assert scored == weighted, (
        f"declared-scored but unweighted: {sorted(scored - weighted)}; "
        f"weighted but not declared scored: {sorted(weighted - scored)}")


def test_every_metric_has_exactly_one_role():
    valid = {"scored", "constraint", "reported"}
    bad = {k: r for k, r in targets.METRIC_ROLE.items() if r not in valid}
    assert not bad, f"unknown roles: {bad}"
    overlap = set(targets.CONSTRAINTS) & set(targets.REPORTED)
    assert not overlap, f"metrics both constraint and reported: {overlap}"
    for k in targets.CONSTRAINTS:
        assert targets.METRIC_ROLE[k] == "constraint", f"{k} in CONSTRAINTS but not declared so"
    for k in targets.REPORTED:
        assert targets.METRIC_ROLE[k] == "reported", f"{k} in REPORTED but not declared so"


def test_constraints_and_reported_carry_no_weight():
    """A constraint that carried weight would be a free point by definition:
    valid input always satisfies it, so the weight is awarded unconditionally."""
    for k in list(targets.CONSTRAINTS) + list(targets.REPORTED):
        assert k not in targets.WEIGHTS, (
            f"{k} is a {targets.METRIC_ROLE[k]} but carries weight "
            f"{targets.WEIGHTS[k]} -- that is a free point")


def test_reported_metrics_have_no_band_and_state_a_reason():
    """Reported-only means "we cannot defend a band here". Shipping a band
    anyway would invite something to score against it."""
    for k, why in targets.REPORTED.items():
        assert k not in targets.TARGETS, f"{k} is reported-only but still has a band"
        assert why and len(why) > 20, f"{k}: reported-only with no real reason given"


def test_weights_sum_to_one():
    total = sum(targets.WEIGHTS.values())
    assert abs(total - 1.0) < 1e-4, f"WEIGHTS sum to {total}, not 1.0"


def test_corpus_moments_cover_every_corpus_scored_metric():
    """The search objective descends toward the corpus centroid, so every
    corpus-grounded scored metric needs a mu/sigma or that metric silently
    drops out of the gradient."""
    need = {k for k, m in targets.TARGET_META.items()
            if m["tier"] == "corpus-hooktheory" and targets.METRIC_ROLE.get(k) == "scored"}
    assert need <= set(targets.CORPUS_MOMENTS), (
        f"corpus-scored metrics with no moments: {sorted(need - set(targets.CORPUS_MOMENTS))}")
    for k, m in targets.CORPUS_MOMENTS.items():
        assert m["sigma"] > 0, f"{k}: sigma={m['sigma']} would divide by zero in a z-score"
        assert m["n"] >= 20, f"{k}: n={m['n']} below MIN_N"


def test_corpus_bands_carry_n_and_precision():
    """A corpus-derived band without n and prec is indistinguishable from a
    guess. The prec rubric (<0.50 usable, >=1.00 decorative) is one of the
    better things in this repo; it only works if it is always present."""
    for k, m in targets.TARGET_META.items():
        if m["tier"] != "corpus-hooktheory":
            continue
        assert m["n"], f"{k}: corpus-derived band with no n"
        assert m["prec"] is not None, f"{k}: corpus-derived band with no precision"


@pytest.mark.parametrize("metric,band", sorted(targets.TARGETS.items()))
def test_bands_are_ordered_and_finite(metric, band):
    lo, hi = band
    assert lo <= hi, f"{metric}: inverted band {band}"
    assert all(abs(float(v)) < 1e6 for v in band), f"{metric}: implausible band {band}"
