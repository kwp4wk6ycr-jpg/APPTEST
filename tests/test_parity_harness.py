#!/usr/bin/env python3
"""
tests/test_parity_harness.py -- wire the project's two shipped one-shot parity
scripts into pytest so they run in the suite / CI instead of by hand.

  * scripts/verify_app_parity.py    -- app JS scorer   vs hitmetrics.py
  * scripts/verify_theory_parity.py -- app JS theory   vs quirk_profile.py

Both were designed as human-run diff tools over a single app-exported JSON
(tests/fixtures/app_export_track_v8.json). This module runs each as a
subprocess and asserts exit 0, surfacing the harness's own stdout on failure.

These run against the SHIPPED export fixture, which the project treats as its
canonical parity witness. If an in-flight edit to hitmetrics.py / quirk_profile
lands a formula change without re-exporting the app, these go red -- which is
the drift alarm working. See the module report for how to regenerate the
fixture (open the app, import data/track_v8.mid, click "export analysis").
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "app_export_track_v8.json")
RIFF = os.path.join(ROOT, "data", "track_v8.mid")


def _run(argv):
    return subprocess.run([sys.executable] + argv, cwd=ROOT,
                          capture_output=True, text=True, timeout=300)


# Phase 1: was parametrized over targets_v7/targets_v8. There is now exactly
# one target set, so there is exactly one case.
@pytest.mark.parametrize("targets", ["targets"])
def test_app_parity_harness(targets):
    """verify_app_parity.py must PASS: the app's JS scorer agrees with
    hitmetrics.py on every shared-definition metric for the canonical export."""
    if not os.path.exists(FIXTURE):
        pytest.skip("app export fixture missing")
    p = _run([os.path.join(SCRIPTS, "verify_app_parity.py"), FIXTURE, "--targets", targets])
    assert p.returncode == 0, (
        f"verify_app_parity.py FAILED ({targets}). This is a real Python<->app "
        f"drift signal unless another agent's hitmetrics.py edit is mid-landing.\n"
        f"--- stdout ---\n{p.stdout[-3000:]}\n--- stderr ---\n{p.stderr[-1500:]}")


def test_theory_parity_harness():
    """verify_theory_parity.py must PASS: the app's JS theory engine agrees
    with quirk_profile.py on all ported quirks for the canonical riff."""
    if not (os.path.exists(FIXTURE) and os.path.exists(RIFF)):
        pytest.skip("theory parity fixture or riff MIDI missing")
    p = _run([os.path.join(SCRIPTS, "verify_theory_parity.py"), FIXTURE, "--riff", RIFF])
    assert p.returncode == 0, (
        f"verify_theory_parity.py FAILED. Real drift unless quirk_profile.py / "
        f"schema tables are mid-edit.\n--- stdout ---\n{p.stdout[-3000:]}\n"
        f"--- stderr ---\n{p.stderr[-1500:]}")
