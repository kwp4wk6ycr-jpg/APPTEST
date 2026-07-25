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


def test_metric_order_covers_every_target():
    assert set(targets.METRIC_ORDER) == set(targets.TARGETS), (
        "METRIC_ORDER and TARGETS disagree: "
        f"{set(targets.METRIC_ORDER) ^ set(targets.TARGETS)}")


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
