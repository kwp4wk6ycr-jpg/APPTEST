#!/usr/bin/env python3
"""
tests/test_listen_ab.py -- acceptance gate for scripts/listen_ab.py (Phase 6.3).

The blind A/B is the only gate in this project that does not depend on a metric,
which means it is also the only one whose failure mode is silent: a test that
measures rendering instead of music still produces a number, and the number
looks like evidence. Every test here is about that.

WHAT WENT WRONG WHILE BUILDING IT, AND IS NOW GUARDED
=====================================================
Three tells were measured in the first build, each of which would have let a
listener score 6/6 without hearing anything:

  1. THE INSTRUMENTS. The corpus ships melody=53 (voice) + chords=0 (piano) +
     bass; compose.render() ships melody=80 (synth lead) + chords=48 (strings)
     and no bass. Different patches, one second, done.
  2. THE MISSING HARMONY. compose.render() selects each section's notes by
     ABSOLUTE bar, and search._hook_records() returns SECTION-LOCAL ones, so the
     chord voicer looked in the wrong bars and 1 of 6 generated clips came out
     melody-only -- no harmony at all against a real song.
  3. THE FILE SIZES. A 14-bar chorus at 122 BPM is 27.5 s against a corpus clip
     trimmed to 30, and that survived into the audio: 3 of 6 generated files were
     210-306 KB while every real one was 356-373 KB, with no overlap. Sorting the
     directory by size beat listening.
"""
import ast
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)

import listen_ab as AB                      # noqa: E402
from midi_helpers import add_track, make_pm  # noqa: E402


# ---------------------------------------------------------------------------
# 1. THE RENDERING MUST CARRY NO INFORMATION
# ---------------------------------------------------------------------------
def _two_sided_inputs():
    """One PrettyMIDI shaped like the corpus, one like compose.render()."""
    corpus = make_pm()
    add_track(corpus, "bass", [(40, 0.0, 1.0, 80)], program=33)
    add_track(corpus, "chords", [(60, 0.0, 1.0, 70)], program=0)
    add_track(corpus, "melody", [(72, 0.0, 0.5, 100), (74, 0.5, 0.5, 100)],
              program=53)
    gen = make_pm()
    add_track(gen, "melody", [(72, 0.0, 0.5, 92), (74, 0.5, 0.5, 92)], program=80)
    add_track(gen, "chords", [(60, 0.0, 1.0, 64)], program=48)
    return corpus, gen


def test_normalise_erases_every_rendering_difference():
    """Programs, velocities and track inventory must be identical afterwards.

    Mutation-checked: dropping the program override from normalise() turns this
    red, and it is the exact defect that shipped in the first build.
    """
    corpus, gen = _two_sided_inputs()
    a, b = AB.normalise(corpus), AB.normalise(gen)

    def fingerprint(pm):
        return (
            tuple(sorted(i.program for i in pm.instruments)),
            tuple(sorted(i.name for i in pm.instruments)),
            tuple(sorted({n.velocity for i in pm.instruments for n in i.notes})),
        )

    assert fingerprint(a) == fingerprint(b), (
        "the two sides are still distinguishable by rendering alone; a blind "
        "A/B built on this measures General MIDI program numbers")
    assert fingerprint(a)[0] == (AB.CHORD_PROGRAM, AB.MELODY_PROGRAM)


def test_the_bass_is_dropped_from_both_sides():
    """The generator writes no bass, so the corpus side must not keep one.

    This is a stated cost, not an oversight: it removes information a listener
    could legitimately have used, in exchange for removing a tell the corpus
    would otherwise get for free.
    """
    corpus, _gen = _two_sided_inputs()
    assert any(i.name == "bass" for i in corpus.instruments), "premise"
    out = AB.normalise(corpus)
    assert not any(i.name == "bass" for i in out.instruments)
    assert {i.name for i in out.instruments} == set(AB.KEEP_TRACKS)


def test_trim_equalises_length_exactly():
    """Within a pair the two clips must be the same length, or file size is the
    answer. Measured before this existed: 3 of 6 generated clips were 210-306 KB
    against 356-373 KB for every real one, with no overlap at all."""
    corpus, gen = _two_sided_inputs()
    a, b = AB.normalise(corpus), AB.normalise(gen)
    span = min(a.get_end_time(), b.get_end_time())
    a, b = AB._trim(a, span), AB._trim(b, span)
    assert a.get_end_time() == pytest.approx(b.get_end_time())
    assert a.get_end_time() <= span + 1e-9


# ---------------------------------------------------------------------------
# 2. THE STATISTIC
# ---------------------------------------------------------------------------
def test_binomial_p_is_exact():
    """6 of 6 by guessing is 1/64. The sheet quotes this number, so it has to be
    the real one and not an approximation."""
    assert AB.binomial_p(6, 6) == pytest.approx(1.0 / 64.0)
    assert AB.binomial_p(0, 6) == pytest.approx(1.0)
    assert AB.binomial_p(3, 6) > 0.5, "3/6 is what a coin does"
    for n in (4, 6, 8):
        assert AB.binomial_p(0, n) == pytest.approx(1.0)
        assert AB.binomial_p(n, n) == pytest.approx(0.5 ** n)


def test_three_of_six_is_not_evidence_of_parity():
    """The result the project most wants is the one it is least entitled to
    claim at n=6, so the reporting must not claim it."""
    s = {"n": 6, "correct": 3, "accuracy": 0.5, "p": AB.binomial_p(3, 6),
         "detail": []}
    text = AB.report_score(s)
    assert "NOT as parity" in text
    assert s["p"] > 0.05


# ---------------------------------------------------------------------------
# 3. NO HAND-AUTHORING
# ---------------------------------------------------------------------------
def test_no_hardcoded_note_tables():
    """test_compose.py's guard, which does not follow into new modules."""
    src = open(os.path.join(HERE, "..", "scripts", "listen_ab.py")).read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.List, ast.Tuple)):
            continue
        nums = sum(1 for e in ast.walk(node)
                   if isinstance(e, ast.Constant)
                   and isinstance(e.value, (int, float)))
        assert nums < 8, f"listen_ab.py line {node.lineno}: literal note table"
