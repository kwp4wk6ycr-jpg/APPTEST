#!/usr/bin/env python3
"""
tests/test_voice_leading_register.py -- regression gate for the DEFECT-2
register fixes in scripts/voice_leading.py.

An ear-audit of data/track_v8.mid found every chord voiced into D2-D3 with a
minor third at ~82 Hz (first chords: [40,43,48], [38,43,47], ...), i.e. mud on
monitors and inaudible on a phone speaker -- while the INPUT chords were
written at C4. Cause: W_REGISTER only fires OUTSIDE BASS_LO(36)..UPPER_HI(84),
a four-octave dead zone, so inside it the DP objective was pure movement
minimisation, which is octave-invariant and has no preferred register. A
second bug: LOW_INTERVAL_LIMIT_MIDI was tested with a strict `<`, so a bass
sitting exactly on the limit escaped the penalty entirely.

These tests pin the fixes so they cannot silently regress:
  1. the register-centre attractor exists and actually pulls voicings up,
  2. low interval limits are interval-size-indexed and boundary-inclusive,
  3. harmony identity is STILL preserved (the fix must not buy register at
     the cost of the module's hard constraint).
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import voice_leading as vl  # noqa: E402


# A plain I-V-vi-IV loop written at C4, exactly the shape compose_v*.py's CH
# dict produces (pitches[0] == root).
CH = {"I": [60, 64, 67], "V": [55, 59, 62], "vi": [57, 60, 64], "IV": [53, 57, 60]}
LOOP = ["I", "V", "vi", "IV"] * 4


def _events(bar=2.0):
    return [[i * bar, (i + 1) * bar - 0.02, CH[sym]] for i, sym in enumerate(LOOP)]


def _melody(bar=2.0):
    """A mid-register topline (G4/A4) sitting above the chords, so the
    melody-gap constraint is satisfiable and does not itself pin the voicing."""
    out = []
    for i in range(len(LOOP)):
        out.append((i * bar, i * bar + 1.5, 67 + (i % 3)))
    return out


# ---------------------------------------------------------------------------
# 1. Register centring
# ---------------------------------------------------------------------------
def test_register_center_constants_exist():
    assert hasattr(vl, "REGISTER_CENTER")
    assert hasattr(vl, "W_REGISTER_CENTER")
    assert vl.W_REGISTER_CENTER > 0, "attractor must actually attract"
    # It must be weaker than movement, or smooth voice leading gets sacrificed.
    assert vl.W_REGISTER_CENTER < vl.W_MOVEMENT


def test_voicings_are_centred_not_sunk_into_the_bass():
    """The regression this file exists for: the whole progression must not
    collapse into the bass register the way track_v8.mid's did."""
    voiced = vl.voice_progression(_events(), _melody())
    pitches = [p for _s, _e, ps in voiced for p in ps]
    mean = sum(pitches) / len(pitches)
    # track_v8.mid's actual mean chord pitch was 44.1 (bass mean 39.9). Anything
    # near that is the bug. Require the voicing to sit in a real comping range.
    assert mean > 50, f"voicings sank into the bass (mean pitch {mean:.1f})"
    assert mean < 72, f"voicings floated implausibly high (mean pitch {mean:.1f})"


def test_no_chord_voice_far_below_the_bass_floor():
    voiced = vl.voice_progression(_events(), _melody())
    lowest = min(p for _s, _e, ps in voiced for p in ps)
    # CHORD_BASS_FLOOR is a SOFT preference, so allow some give, but the
    # sub-bass thirds of the v8 defect (bass 38-41) must not come back.
    assert lowest >= vl.CHORD_BASS_FLOOR - 6, f"chord voice at {lowest} is sub-bass mud"


# ---------------------------------------------------------------------------
# 2. Low interval limits
# ---------------------------------------------------------------------------
def test_low_interval_limits_are_interval_indexed_and_monotonic():
    lim = vl.LOW_INTERVAL_LIMITS
    # narrower intervals must have HIGHER (stricter) floors than a 5th
    assert lim[3] > lim[7], "a minor 3rd must be limited higher than a perfect 5th"
    assert lim[4] > lim[7], "a major 3rd must be limited higher than a perfect 5th"
    # thirds must not be allowed anywhere near the ~82 Hz the audit found
    assert lim[3] >= 46 and lim[4] >= 46


def test_low_interval_penalty_is_boundary_inclusive():
    """The old code used `curr_s[0] < LOW_INTERVAL_LIMIT_MIDI`, so a bass
    exactly ON the limit paid nothing. The replacement is linear in distance
    below the limit: zero AT the limit, strictly positive one semitone under."""
    limit = vl.LOW_INTERVAL_LIMITS[3]  # minor third
    on_limit = (limit, limit + 3, limit + 7)
    below = (limit - 1, limit + 2, limit + 6)
    ref = (60, 63, 67)
    c_on = vl._transition_cost(ref, on_limit, None)
    c_below = vl._transition_cost(ref, below, None)
    # one semitone lower must cost strictly more purely from the limit term
    assert c_below > c_on


def test_generated_voicings_respect_their_low_interval_limits():
    voiced = vl.voice_progression(_events(), _melody())
    violations = []
    for _s, _e, ps in voiced:
        s = sorted(ps)
        iv = s[1] - s[0]
        limit = vl.LOW_INTERVAL_LIMITS.get(iv)
        if limit is not None and s[0] < limit:
            violations.append((s, iv, limit))
    assert not violations, f"voicings below their low interval limit: {violations}"


# ---------------------------------------------------------------------------
# 3. The fix must not break the module's hard guarantee
# ---------------------------------------------------------------------------
def test_harmony_identity_still_preserved():
    """Every emitted voicing must still infer the SAME (root, quality) through
    hitmetrics.py's own template matcher -- the module's whole contract."""
    events = _events()
    voiced = vl.voice_progression(events, _melody())
    assert len(voiced) == len(events)
    for (_s0, _e0, orig), (_s1, _e1, new) in zip(events, voiced):
        want, _pcs = vl._identify_chord(orig)
        assert vl._infers_same_chord(want[0], want[1], [p % 12 for p in new]), \
            f"voicing {new} no longer infers {want}"


def test_timing_is_untouched():
    events = _events()
    voiced = vl.voice_progression(events, _melody())
    for (s0, e0, _), (s1, e1, _) in zip(events, voiced):
        assert abs(s0 - s1) < 1e-9 and abs(e0 - e1) < 1e-9


def test_voice_leading_quality_not_sacrificed_for_register():
    """Centring must not be bought with wild leaping: common-tone retention
    should stay high and mean movement small."""
    voiced = [ps for _s, _e, ps in vl.voice_progression(_events(), _melody())]
    moves, retained, retainable = [], 0, 0
    for prev, curr in zip(voiced, voiced[1:]):
        pv, cv = sorted(prev), sorted(curr)
        n = min(len(pv), len(cv))
        moves += [abs(cv[k] - pv[k]) for k in range(n)]
        shared = set(p % 12 for p in pv) & set(p % 12 for p in cv)
        for k in range(n):
            if cv[k] % 12 in shared and pv[k] % 12 in shared:
                retainable += 1
                retained += (cv[k] == pv[k])
    assert sum(moves) / len(moves) < 3.0
    assert retained / max(retainable, 1) > 0.5
