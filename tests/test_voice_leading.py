#!/usr/bin/env python3
"""Acceptance gate for scripts/voice_leading.py.

Loads the canonical data/track_v7.mid, reconstructs its chord_events + melody
notes, re-voices the chords via voice_progression(), and proves via
hitmetrics.py's own chord_metrics()/analyze() that harmony inference is
identical before and after -- voice_leading's hard requirement is that it may
change VOICING but never IDENTITY.

Phase 1 note: this file previously defined only `main()` under
`if __name__ == "__main__"`, so `pytest tests/` collected ZERO tests from it
and it silently never ran -- in CI or locally. pytest reports no error for a
file with no test functions, so nothing flagged it. It is the acceptance gate
for this module's core invariant, so that was a real hole.

Converting it also surfaced a missing assertion: the before/after
voice-leading QUALITY comparison (mean voice movement, common-tone retention)
was computed and printed but never asserted, so a regression that made
voicing worse while preserving identity would have passed. It is asserted now.
"""
import os
import sys
from collections import OrderedDict

import pretty_midi
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import hitmetrics  # noqa: E402
from voice_leading import voice_progression  # noqa: E402

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
SRC = os.path.join(DATA_DIR, "track_v7.mid")

HARMONY_KEYS = ["mean_chord_surprise", "n_unique_chords", "chromatic_chord_share"]


def load_chord_events(pm):
    """Reconstruct compose_v7.py's chord_events shape from the rendered
    "chords" track: group notes by (start, end); insertion order within a
    group is root, 3rd, 5th, which is what voice_leading expects for
    pitches[0] == root."""
    chords = next(i for i in pm.instruments if i.name == "chords")
    groups = OrderedDict()
    for n in chords.notes:
        groups.setdefault((round(n.start, 6), round(n.end, 6)), []).append(n.pitch)
    return [[s, e, pitches] for (s, e), pitches in groups.items()]


def load_melody_notes(pm):
    mel = next(i for i in pm.instruments if i.name == "melody")
    return [(n.start, n.end, n.pitch) for n in mel.notes]


def voicing_quality(chord_events):
    """(mean |semitone movement| per voice per transition, common-tone
    retention rate). Lower movement and higher retention are better."""
    moves, retained, retainable = [], 0, 0
    for i in range(1, len(chord_events)):
        prev = sorted(chord_events[i - 1][2])
        curr = sorted(chord_events[i][2])
        n = min(len(prev), len(curr))
        moves.extend(abs(curr[k] - prev[k]) for k in range(n))
        shared = set(p % 12 for p in prev) & set(p % 12 for p in curr)
        for k in range(n):
            if curr[k] % 12 in shared and prev[k] % 12 in shared:
                retainable += 1
                if curr[k] == prev[k]:
                    retained += 1
    return (sum(moves) / len(moves) if moves else 0.0,
            retained / retainable if retainable else 0.0)


def build_voiced_midi(pm, new_chord_events):
    """Copy the source, replacing only the "chords" notes. Tempo/melody/drums
    untouched."""
    tempi = pm.get_tempo_changes()[1]
    out = pretty_midi.PrettyMIDI(initial_tempo=float(tempi[0]) if len(tempi) else 120.0)
    for inst in pm.instruments:
        if inst.name != "chords":
            out.instruments.append(inst)
    new_chords = pretty_midi.Instrument(0, name="chords")
    for start, end, pitches in new_chord_events:
        for p in pitches:
            new_chords.notes.append(pretty_midi.Note(72, p, start, end))
    out.instruments.append(new_chords)
    return out


pytestmark = pytest.mark.skipif(not os.path.exists(SRC),
                                reason="data/track_v7.mid missing")


@pytest.fixture(scope="module")
def revoiced(tmp_path_factory):
    """Re-voice track_v7's chords once; every test below reads this.

    Writes to a tmp dir, not into data/. The original wrote
    data/track_v7_voiced_test.mid as a side effect of running the suite,
    which is why that file existed in the repo at all."""
    pm = pretty_midi.PrettyMIDI(SRC)
    chord_events = load_chord_events(pm)
    voiced_events = voice_progression(chord_events, load_melody_notes(pm))
    out_path = str(tmp_path_factory.mktemp("vl") / "track_v7_voiced.mid")
    build_voiced_midi(pm, voiced_events).write(out_path)
    return {
        "chord_events": chord_events,
        "voiced_events": voiced_events,
        "before": hitmetrics.analyze(SRC),
        "after": hitmetrics.analyze(out_path),
    }


def test_chord_count_unchanged(revoiced):
    assert len(revoiced["voiced_events"]) == len(revoiced["chord_events"])


def test_chord_timing_untouched(revoiced):
    """Voicing may move pitches; it must never move time."""
    for (s0, e0, _), (s1, e1, _) in zip(revoiced["chord_events"], revoiced["voiced_events"]):
        assert abs(s0 - s1) < 1e-6, f"chord start moved {s0} -> {s1}"
        assert abs(e0 - e1) < 1e-6, f"chord end moved {e0} -> {e1}"


@pytest.mark.parametrize("key", HARMONY_KEYS)
def test_harmony_metrics_identical(revoiced, key):
    """The hard requirement: re-voicing must not change what the scorer
    thinks the harmony IS."""
    b = revoiced["before"]["metrics"][key]
    a = revoiced["after"]["metrics"][key]
    ok = (b == a) if isinstance(b, int) else abs(b - a) < 1e-9
    assert ok, f"{key} changed under re-voicing: {b} -> {a}"


def test_roman_numeral_sequence_identical(revoiced):
    b = revoiced["before"]["chord_sequence"]
    a = revoiced["after"]["chord_sequence"]
    diffs = [(i, x, y) for i, (x, y) in enumerate(zip(b, a)) if x != y]
    assert not diffs, f"roman numerals changed at bars: {diffs[:8]}"


def test_full_metrics_dict_identical(revoiced):
    """Chord voicing must not move anything melody/rhythm/structure-related
    either -- a change here means voicing leaked into another metric family."""
    b, a = revoiced["before"]["metrics"], revoiced["after"]["metrics"]
    diffs = {k: (b[k], a[k]) for k in b if k in a and b[k] != a[k]}
    assert not diffs, f"non-harmony metrics moved under re-voicing: {diffs}"


def test_revoicing_actually_improves_voice_leading(revoiced):
    """This is the assertion the original file computed and only PRINTED.

    Identity preservation alone is satisfiable by doing nothing at all, so
    without this the gate could pass on a no-op. voice_leading exists to
    reduce voice movement and retain common tones versus root-position block
    chords; hold it to that."""
    mv_before, ret_before = voicing_quality(revoiced["chord_events"])
    mv_after, ret_after = voicing_quality(revoiced["voiced_events"])
    assert mv_after < mv_before, (
        f"mean voice movement did not improve: {mv_before:.2f} -> {mv_after:.2f}")
    assert ret_after >= ret_before, (
        f"common-tone retention regressed: {ret_before:.2%} -> {ret_after:.2%}")


def test_close_position_penalty_prefers_stacked_thirds():
    """The round-4 voicing tell (DECISIONS 13.16): the DP had no preference for
    close position -- W_SPACING only fired above a whole octave -- so between 1
    and 12 semitones every spacing was free and it scattered adjacent gaps to
    minimise movement, where the corpus stacks thirds (93.9% of corpus adjacent
    intervals are 3-4 semitones). W_CLOSE penalises each adjacent gap beyond
    CLOSE_POSITION_MAX.

    Constructed so the term is what decides: `wide` repeats the previous chord
    exactly (zero movement, three common tones) and would therefore be the
    cheaper choice on every OTHER term, while `close` has to move two voices.
    Only the close-position penalty on `wide`'s two open gaps (7 and 6
    semitones) can make `close` win, so a W_CLOSE of 0 flips the inequality --
    which is the mutation this asserts against.
    """
    import voice_leading as VL
    prev = (55, 62, 68)                    # gaps 7, 6 -- open
    close = (58, 62, 65)                   # gaps 4, 3 -- stacked thirds
    wide = (55, 62, 68)                    # == prev: no movement, but open
    c_close = VL._transition_cost(prev, close, None, None, None)
    c_wide = VL._transition_cost(prev, wide, None, None, None)
    assert c_close < c_wide, (
        f"a stacked-thirds voicing ({c_close:.1f}) must cost less than an open "
        f"one that merely repeats the previous chord ({c_wide:.1f}); without "
        f"the close-position term the movement-free open voicing wins")
    # the margin is net of the common tones and movement `wide` saves by
    # repeating the chord, so it is smaller than the raw 5-semitone penalty,
    # but must still clear at least one semitone's worth of it
    assert c_wide - c_close >= VL.W_CLOSE, "penalty smaller than one semitone's worth"
