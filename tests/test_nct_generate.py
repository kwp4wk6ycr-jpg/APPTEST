#!/usr/bin/env python3
"""
tests/test_nct_generate.py -- Phase 3.2's inversion of nct_classify, plus the
two theory errors fixed alongside it.

Three things are under test and they are not independent:

  1. APPOGGIATURA NEEDS AN ACCENT.  classify() used to fold the unaccented
     leap-in/step-out figure into 'appoggiatura'.  An appoggiatura is an
     accented dissonance by definition, so the unaccented figure is now
     'incomplete_neighbor'.  Measured consequence on this project's own
     corpus: of 193 notes previously labelled appoggiatura, 87 stay and
     **106 were the unaccented figure** -- the majority of the label was
     wrong.  Both are in RESOLVED_NCT_TYPES, so resolutionRate must NOT move.

  2. PEDAL IS A PROPERTY OF A SPAN.  The old rule needed p == 0 and r == 0,
     which recognises exactly the 3-note figure and drops every interior note
     of a longer pedal into 'unresolved'.  The corpus has zero pedals, so this
     one is only testable synthetically -- which is precisely why it survived
     this long.

  3. resolution_options() IS classify() READ BACKWARDS.  Both call
     _linear_type(), so test_generate_mode_agrees_with_classify walks the
     hand-built fixture from test_nct_classify and asserts that, for every
     NCT in it, asking "which continuations resolve this?" returns the label
     classify() actually assigned to the continuation that occurred.  If
     someone edits one path and not the other, that test fails.
"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)

import nct_classify as NC  # noqa: E402
from nct_classify import (RESOLVED_NCT_TYPES, classify, nct_admissible,  # noqa: E402
                          note_pitch, resolution_options, treatment_profile)
from test_nct_classify import I, IV, V, build_fixture, rec  # noqa: E402


# ---------------------------------------------------------------------------
# 1. Appoggiatura requires metrical accent.
# ---------------------------------------------------------------------------
def test_unaccented_leap_in_step_out_is_incomplete_neighbor():
    """E (beat 0.5, offbeat) -> A (beat 1, STRONG) is a leap up; A -> G is a
    step down.  The dissonance is WEAKER than its resolution, so it cannot be
    leaning on anything: incomplete_neighbor, not appoggiatura."""
    r = [rec(3, 0, 0.5, 0.5, I), rec(6, 0, 1, 1, I), rec(5, 0, 2, 1, I)]
    got = classify(r, meter=(4, 4), scale="major")
    assert got[1]["nctType"] == "incomplete_neighbor", got[1]["nctType"]


def test_accented_leap_in_step_out_is_still_appoggiatura():
    """Same intervals, accent reversed: A on the DOWNBEAT resolving to an
    offbeat G.  This is the figure the name is for."""
    r = [rec(3, 0, 3, 1, I), rec(6, 1, 0, 0.5, I), rec(5, 1, 0.5, 1, I)]
    got = classify(r, meter=(4, 4), scale="major")
    assert got[1]["nctType"] == "appoggiatura", got[1]["nctType"]


def test_the_split_is_exhaustive_and_both_halves_resolve():
    """Every leap-in/step-out note gets one of the two labels (never
    'unresolved'), and both count as resolved -- so splitting the label cannot
    move resolutionRate.  That invariant is what makes this a re-labelling
    rather than a change of measured behaviour."""
    assert "incomplete_neighbor" in RESOLVED_NCT_TYPES
    assert "appoggiatura" in RESOLVED_NCT_TYPES
    # (approach onset, dissonance onset, resolution onset) as (bar, beat), laid
    # out contiguously so no phrase gap ever opens -- the approach interval has
    # to exist for rule 5 to be the rule under test.
    cases = (
        (((0, 3.0), (1, 0.0), (1, 0.5)), "appoggiatura"),        # downbeat->offbeat
        (((0, 0.0), (0, 1.0), (0, 1.5)), "appoggiatura"),        # strong  ->offbeat
        (((0, 0.0), (0, 0.5), (0, 1.0)), "incomplete_neighbor"),  # offbeat->strong
        (((0, 0.0), (0, 0.5), (0, 1.5)), "incomplete_neighbor"),  # offbeat->offbeat
        (((0, 0.0), (0, 1.0), (0, 2.0)), "incomplete_neighbor"),  # strong ->strong
    )
    for (onsets, expect) in cases:
        (b0, t0), (b1, t1), (b2, t2) = onsets
        span = lambda ba, ta, bb, tb: (bb * 4 + tb) - (ba * 4 + ta)
        r = [rec(3, b0, t0, span(b0, t0, b1, t1), I),
             rec(6, b1, t1, span(b1, t1, b2, t2), I),
             rec(5, b2, t2, 1, I)]
        got = classify(r, meter=(4, 4), scale="major")
        assert got[1]["nctType"] == expect, (onsets, got[1]["nctType"])


def test_corpus_resolution_rate_is_unchanged_by_the_split():
    """The shipped fixture's resolutionRate is 9/11; the split must not touch
    it even though it moves a label."""
    prof = treatment_profile(classify(build_fixture(), meter=(4, 4),
                                     scale="major"))
    assert abs(prof["resolutionRate"] - 9 / 11) < 1e-12


# ---------------------------------------------------------------------------
# 2. Pedal over a run, not over two neighbours.
# ---------------------------------------------------------------------------
def _pedal_run(n_interior):
    """G over I (consonant), n_interior repeats of G over IV (dissonant), then
    G over I again (consonant).  A textbook melodic pedal of any length."""
    r = [rec(5, 0, 0, 1, I)]
    for k in range(n_interior):
        r.append(rec(5, 0, 1 + k * 0.5, 0.5, IV))
    r.append(rec(5, 0, 1 + n_interior * 0.5, 1, I))
    return r


def test_three_note_pedal_still_works():
    got = classify(_pedal_run(1), meter=(4, 4), scale="major")
    assert [x["nctType"] for x in got] == [None, "pedal", None]


@pytest.mark.parametrize("n_interior", [2, 3, 4])
def test_longer_pedal_labels_every_interior_note(n_interior):
    """The bug: with the old p==0 and r==0 rule, interior notes whose
    NEIGHBOUR was also dissonant fell through to 'unresolved' -- the one label
    that is definitely wrong for a pitch the harmony returns to."""
    got = classify(_pedal_run(n_interior), meter=(4, 4), scale="major")
    types = [x["nctType"] for x in got]
    assert types[0] is None and types[-1] is None, types
    assert all(t == "pedal" for t in types[1:-1]), types
    assert "unresolved" not in types, types


def test_a_repeated_dissonance_that_never_returns_is_not_a_pedal():
    """No consonance at the end of the run = nothing to return to.  The
    span-based rule must not turn every repeated note into a pedal."""
    r = [rec(5, 0, 0, 1, I), rec(4, 0, 1, 1, I), rec(4, 0, 2, 1, I),
         rec(4, 0, 3, 1, I)]
    got = classify(r, meter=(4, 4), scale="major")
    assert [x["nctType"] for x in got] == [None, "unresolved", "unresolved",
                                           "unresolved"]


def test_pedal_runs_do_not_cross_a_phrase_boundary():
    """Consonant G, gap, then G over IV as the last note of a new phrase: the
    'return' is in a different phrase, so it cannot license a pedal."""
    r = [rec(5, 0, 0, 1, I),
         rec(5, 1, 0, 1, IV), rec(5, 1, 1, 1, IV), rec(5, 1, 2, 1, I)]
    got = classify(r, meter=(4, 4), scale="major", phrase_gap_beats=1.0)
    assert got[0]["nctType"] is None
    # bar-1 run establishes its own consonance at the end only, so its first
    # note has no preceding consonance inside the phrase.
    assert got[1]["nctType"] != "pedal", got[1]["nctType"]


# ---------------------------------------------------------------------------
# 3. Generate mode == classify read backwards.
# ---------------------------------------------------------------------------
def _pcf(r, scale="major"):
    return NC.chord_pc_factors(r, scale)


def test_generate_mode_agrees_with_classify():
    """For every NCT in the shipped fixture, resolution_options() asked at
    that note must contain the note that actually followed, mapped to the very
    label classify() assigned.  This is the anti-drift gate: the two paths
    share _linear_type, and this proves they stay wired to it.

    Skipped figures are the ones generate mode deliberately does not offer
    (see the module comment in nct_classify): 'pedal' needs the whole run,
    'unresolved' is the absence of a resolution, 'nochord' has no chord."""
    got = classify(build_fixture(), meter=(4, 4), scale="major")
    ordered = sorted(got, key=lambda r: (r["bar"], r["beatInBar"]))
    checked = 0
    for k, r in enumerate(ordered):
        if r.get("isChordTone") is not False:
            continue
        if r["nctType"] in ("pedal", "unresolved", "nochord"):
            continue
        prev = ordered[k - 1] if k > 0 else None
        nxt = ordered[k + 1] if k + 1 < len(ordered) else None
        assert nxt is not None, "a resolved NCT must have a following note"
        # Same phrase test classify uses: figures are >= 1 beat apart.
        pitch = note_pitch(r, "major")
        prev_pitch = note_pitch(prev, "major") if prev is not None else None
        nxt_pitch = note_pitch(nxt, "major")
        prev_prepared = (prev is not None
                         and NC._chord_id(prev) != NC._chord_id(r)
                         and _pcf(prev) is not None
                         and NC._member_factor(note_pitch(prev, "major"),
                                               _pcf(prev)) is not None)
        opts = resolution_options(pitch, prev_pitch, _pcf(r), _pcf(nxt),
                                  r["beatInBar"], nxt["beatInBar"],
                                  [nxt_pitch], prev_was_prepared=prev_prepared)
        assert nxt_pitch in opts, (r["bar"], r["nctType"], opts)
        assert opts[nxt_pitch] == r["nctType"], (r["bar"], r["nctType"],
                                                 opts[nxt_pitch])
        checked += 1
    assert checked >= 6, f"only {checked} figures exercised -- fixture drift?"


def test_no_legal_resolution_means_inadmissible():
    """D over I (a 2nd) approached by step from C.  Continuations that are
    neither a step nor a legal escape leap leave it with no named figure, so
    the generator must not write it."""
    r_cur = rec(2, 0, 1, 1, I)
    r_nxt = rec(5, 0, 2, 1, I)
    pitch, prev_pitch = note_pitch(r_cur, "major"), note_pitch(rec(1, 0, 0, 1, I), "major")
    # +5 in the SAME direction as the approach: not an escape (escape needs the
    # opposite direction), not a step. Nothing names it.
    opts = resolution_options(pitch, prev_pitch, _pcf(r_cur), _pcf(r_nxt),
                              1, 2, [note_pitch(r_nxt, "major")])
    assert opts == {}, opts
    assert not nct_admissible(pitch, prev_pitch, _pcf(r_cur), _pcf(r_nxt),
                              1, 2, [note_pitch(r_nxt, "major")])
    # Widen the continuation set with a step and it becomes admissible.
    assert nct_admissible(pitch, prev_pitch, _pcf(r_cur), _pcf(r_nxt), 1, 2,
                          [note_pitch(r_nxt, "major"), pitch + 2])


def test_chord_tones_and_nochord_are_always_admissible():
    ct = rec(3, 0, 0, 1, I)           # E over I
    assert nct_admissible(note_pitch(ct, "major"), None, _pcf(ct), None, 0, None, [])
    nc = rec(2, 0, 0, 1, None)        # no chord sounding
    assert nct_admissible(note_pitch(nc, "major"), None, None, None, 0, None, [])


def test_resolution_options_refuses_a_chord_tone():
    """Calling it on a consonance is a caller bug, not a 'no options' answer --
    silently returning {} there would make the generator reject chord tones."""
    ct = rec(3, 0, 0, 1, I)
    with pytest.raises(ValueError):
        resolution_options(note_pitch(ct, "major"), None, _pcf(ct), None,
                           0, None, [note_pitch(ct, "major") + 2])


def test_suspension_needs_a_preparation():
    """F over I, repeated from an F that was IV's root, resolving down a step:
    a 4-3 suspension -- but only when the caller says it was prepared."""
    cur = rec(4, 0, 2, 1, I)
    pitch = note_pitch(cur, "major")
    prev_pitch = pitch                      # p == 0
    nxt_pitch = note_pitch(rec(3, 0, 3, 1, I), "major")
    kw = dict(pcf=_pcf(cur), next_pcf=_pcf(rec(3, 0, 3, 1, I)),
              beat_in_bar=2, next_beat_in_bar=3, continuations=[nxt_pitch])
    prepared = resolution_options(pitch, prev_pitch, prev_was_prepared=True, **kw)
    assert prepared == {nxt_pitch: "suspension"}, prepared
    bare = resolution_options(pitch, prev_pitch, prev_was_prepared=False, **kw)
    # Unprepared: p == 0 is neither a step nor a leap, so no linear rule fires
    # and E is not a tone of I... it is, so anticipation cannot fire either.
    assert bare == {}, bare


def test_retardation_is_the_upward_suspension():
    cur = rec(7, 0, 2, 1, I)                 # B over I
    pitch = note_pitch(cur, "major")
    up = note_pitch(rec(1, 0, 3, 1, I, octave=1), "major")
    opts = resolution_options(pitch, pitch, _pcf(cur), _pcf(rec(1, 0, 3, 1, I)),
                              2, 3, [up], prev_was_prepared=True)
    assert opts == {up: "retardation"}, opts


def test_linear_rules_outrank_anticipation():
    """A note that both resolves by step AND happens to be a tone of the next
    chord keeps its linear name -- classify()'s documented order.  If generate
    mode reordered these, the generator would aim for anticipations the
    analyser would then report as passing tones."""
    cur = rec(2, 0, 1, 1, I)                          # D over I, an NCT
    nxt = rec(3, 0, 2, 1, I)                          # E over I, a step up
    prev = rec(1, 0, 0, 1, I)
    pitch = note_pitch(cur, "major")
    # next chord is V, of which D IS a tone -> anticipation is available...
    v_next = rec(2, 0, 2, 1, V)
    opts = resolution_options(pitch, note_pitch(prev, "major"), _pcf(cur),
                              _pcf(v_next), 1, 2, [note_pitch(nxt, "major")])
    assert opts[note_pitch(nxt, "major")] == "passing", opts
    # ...and with a continuation no linear rule claims, anticipation applies.
    far = pitch + 7
    opts2 = resolution_options(pitch, note_pitch(prev, "major"), _pcf(cur),
                               _pcf(v_next), 1, 2, [far])
    assert opts2 == {far: "anticipation"}, opts2


def test_every_offered_type_is_a_resolved_type():
    """Generate mode must never license a figure the analyser will count as
    unresolved -- otherwise the constraint and the metric disagree."""
    cur = rec(2, 0, 1, 1, I)
    pitch = note_pitch(cur, "major")
    prev = note_pitch(rec(1, 0, 0, 1, I), "major")
    cands = [pitch + d for d in range(-12, 13) if d != 0]
    for prepared in (False, True):
        opts = resolution_options(pitch, prev, _pcf(cur), _pcf(rec(2, 0, 2, 1, V)),
                                  1, 2, cands, prev_was_prepared=prepared)
        assert opts, "no options at all -- fixture is not exercising the rules"
        for cand, t in opts.items():
            assert t in RESOLVED_NCT_TYPES, (cand, t)
