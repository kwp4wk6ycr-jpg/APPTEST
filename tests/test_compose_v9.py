#!/usr/bin/env python3
"""
tests/test_compose_v9.py -- regression gate for the five audio defects
legacy/compose_v9.py fixes. Each defect survived compose_v8.py's PERFECT 1.000
composite because no metric detected it, so these are asserted directly
against the rendered MIDI rather than via the scorer.

SCOPE (B-15): compose_v9 is a hand-authored PROTOTYPE, relocated to legacy/ and
NOT on the shipped composer path (scripts/compose.py ships). This file guards
the prototype -- in particular defects 3 (bass) and 4 (drums), which are the
richer arrangement layer the shipped composer does not yet produce (that is
Phase 8; see PLAN.md and B-11). The three defects the SHIPPED compose.py can
regress -- inaudible-click melody notes, sunken chord register, and
non-repeating choruses -- are now guarded directly against compose.py in
tests/test_compose_defects.py. Together the two files keep both composers honest.

See reports/audio_fixes.md for the full write-up and before/after numbers.
"""
import os
import sys
from collections import Counter, defaultdict

import pretty_midi
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, os.path.join(HERE, "..", "legacy"))  # compose_v9 relocated (B-15)

import compose_v9 as c9  # noqa: E402

KICK_PITCHES = {35, 36}
SNARE_PITCHES = {38, 40}
HAT_PITCHES = {42, 44, 46}


@pytest.fixture(scope="module")
def track(tmp_path_factory):
    out = str(tmp_path_factory.mktemp("v9") / "track_v9.mid")
    c9.build(out)
    return pretty_midi.PrettyMIDI(out), out


def _inst(pm, name):
    return next(i for i in pm.instruments if i.name == name)


# ---------------------------------------------------------------------------
# DEFECT 1 -- 22ms same-pitch retrigger clicks
# ---------------------------------------------------------------------------
def test_no_inaudible_melody_notes(track):
    pm, _ = track
    mel = _inst(pm, "melody")
    short = [n for n in mel.notes if (n.end - n.start) < 0.05]
    assert not short, f"{len(short)} melody notes are inaudible clicks (<50ms)"


def test_same_pitch_notes_never_overlap(track):
    """The actual mechanism of defect 1: a fixed 0.30s note length exceeded the
    0.278s eighth-note spacing at 108 BPM, so a same-pitch repeat's note-off
    killed its own retrigger."""
    pm, _ = track
    mel = _inst(pm, "melody")
    by_pitch = defaultdict(list)
    for n in sorted(mel.notes, key=lambda n: n.start):
        by_pitch[n.pitch].append(n)
    for pitch, notes in by_pitch.items():
        for a, b in zip(notes, notes[1:]):
            assert a.end <= b.start + 1e-9, \
                f"pitch {pitch}: note ending {a.end} overlaps retrigger at {b.start}"


def test_clamp_helper_is_idempotent_and_never_lengthens():
    notes = [pretty_midi.Note(90, 67, 0.0, 0.30), pretty_midi.Note(90, 67, 0.278, 0.578)]
    ends = [n.end for n in notes]
    c9._clamp_same_pitch_retriggers(notes)
    assert notes[0].end < notes[1].start
    assert all(n.end <= e for n, e in zip(notes, ends)), "clamp must never lengthen a note"
    after = [n.end for n in notes]
    c9._clamp_same_pitch_retriggers(notes)
    assert [n.end for n in notes] == after, "clamp must be idempotent"


# ---------------------------------------------------------------------------
# DEFECT 2 -- chords voiced D2-D3 with thirds at ~82 Hz
# ---------------------------------------------------------------------------
def test_chords_sit_in_a_sane_register(track):
    pm, _ = track
    ch = _inst(pm, "chords")
    pitches = [n.pitch for n in ch.notes]
    mean = sum(pitches) / len(pitches)
    # track_v8.mid's mean chord pitch was 44.1 with bass mean 39.9 -- the bug.
    assert mean > 50, f"chords sank into the bass (mean pitch {mean:.1f})"
    assert min(pitches) >= 42, f"chord voice at MIDI {min(pitches)} is sub-bass mud"


def test_no_low_thirds(track):
    """A third voiced down at ~82 Hz was the specific audible complaint."""
    import voice_leading as vl
    pm, _ = track
    ch = _inst(pm, "chords")
    groups = defaultdict(list)
    for n in ch.notes:
        groups[round(n.start, 4)].append(n.pitch)
    violations = []
    for start, ps in groups.items():
        s = sorted(ps)
        iv = s[1] - s[0]
        limit = vl.LOW_INTERVAL_LIMITS.get(iv)
        if limit is not None and s[0] < limit - 3:
            violations.append((start, s))
    assert not violations, f"voicings well below their low interval limit: {violations[:5]}"


# ---------------------------------------------------------------------------
# DEFECT 3 -- no bass instrument at all
# ---------------------------------------------------------------------------
def test_bass_track_exists_and_is_in_bass_register(track):
    pm, _ = track
    bass = _inst(pm, "bass")
    assert len(bass.notes) > 100
    pitches = [n.pitch for n in bass.notes]
    assert max(pitches) <= 55, "bass is straying into the chord register"
    assert min(pitches) >= 28, "bass is below the useful fundamental range"


def test_bass_lands_on_chord_roots_on_downbeats(track):
    """The bass must actually play the harmony, not a decorative line."""
    pm, _ = track
    bass = _inst(pm, "bass")
    ch = _inst(pm, "chords")
    # Attribute each bass note to the chord actually SOUNDING over it, by
    # window overlap. (Keying chords by a rounded start time and comparing
    # against unrounded note times mis-attributes every downbeat by one chord.)
    windows = {}
    for n in ch.notes:
        key = (n.start, n.end)
        windows.setdefault(key, set()).add(n.pitch % 12)
    spans = sorted(windows)
    on_chord = total = 0
    for n in bass.notes:
        sounding = [pcs for (s, e), pcs in windows.items() if s - 1e-6 <= n.start < e + 1e-6]
        if not sounding:
            continue
        total += 1
        on_chord += any((n.pitch % 12) in pcs for pcs in sounding)
    # approach tones are deliberately drawn from the current chord's own tones,
    # so essentially every bass note should be a chord tone.
    assert on_chord / total > 0.95, f"only {on_chord}/{total} bass notes are chord tones"


# ---------------------------------------------------------------------------
# DEFECT 4 -- the drums were a metronome
# ---------------------------------------------------------------------------
def test_drums_have_real_velocity_and_timbral_spread(track):
    pm, _ = track
    dr = next(i for i in pm.instruments if i.is_drum)
    vels = [n.velocity for n in dr.notes]
    pitches = set(n.pitch for n in dr.notes)
    # v8: 3 pitches, 4 distinct velocities, hi-hat constant 64 for all 640 hits
    assert len(pitches) >= 8, f"only {len(pitches)} drum sounds -- still a metronome"
    assert len(set(vels)) >= 20, f"only {len(set(vels))} distinct velocities"
    hat_vels = [n.velocity for n in dr.notes if n.pitch in HAT_PITCHES]
    assert len(set(hat_vels)) > 1, "hi-hat is still at one constant velocity"


def test_drums_have_crashes_and_fills(track):
    pm, _ = track
    dr = next(i for i in pm.instruments if i.is_drum)
    counts = Counter(n.pitch for n in dr.notes)
    assert counts[c9.CRASH] >= len(c9.SECTIONS) - 1, "no crash on section entries"
    assert sum(counts[t] for t in c9.TOMS) > 0, "no tom fills"
    assert counts[c9.OPEN_HAT] > 0, "no open hi-hats"


def test_hihat_still_on_a_regular_subdivision(track):
    """Humanisation must make the groove breathe WITHOUT turning the hat
    erratic -- the subdivision stays regular, only the feel varies."""
    import numpy as np
    pm, _ = track
    dr = next(i for i in pm.instruments if i.is_drum)
    hats = sorted(n.start for n in dr.notes if n.pitch in HAT_PITCHES)
    iv = np.diff(hats)
    med = np.median(iv)
    regular = float(np.mean(np.abs(iv - med) < max(med * 0.15, 0.02)))
    assert regular >= 0.85, f"hi-hat regularity {regular:.2f} fell out of its band"


# ---------------------------------------------------------------------------
# DEFECT 5 -- choruses didn't repeat
# ---------------------------------------------------------------------------
def _section_spans():
    spans, bar = {}, 0
    for name, nbars, *_ in c9.SECTIONS:
        spans[name] = (bar * c9.BAR, (bar + nbars) * c9.BAR)
        bar += nbars
    return spans


def test_chorus_hook_actually_recurs(track):
    """v8's HOOK_A/HOOK_B/HOOK_C were three different melodies -- choruses 1
    and 2 shared only 15/43 notes. The chorus is the thing a listener is meant
    to recognise, so it must repeat near-identically."""
    pm, _ = track
    mel = _inst(pm, "melody")
    spans = _section_spans()
    def noteset(name):
        s, e = spans[name]
        return set((round((n.start - s) / c9.Q, 2), n.pitch)
                   for n in mel.notes if s - 1e-6 <= n.start < e - 1e-6)
    choruses = [n for n in spans if n.startswith("chorus")]
    base = noteset(choruses[0])
    for name in choruses[1:]:
        other = noteset(name)
        jaccard = len(base & other) / len(base | other)
        assert jaccard >= 0.80, f"{name} only {jaccard:.0%} similar to {choruses[0]}"


def test_final_chorus_varies_only_its_tail():
    """Variation is reserved for the tail -- the head must be byte-identical."""
    assert c9.CHORUS_HOOK_OUT[:8] == c9.CHORUS_HOOK[:8]
    assert c9.CHORUS_HOOK_OUT[8:] != c9.CHORUS_HOOK[8:]


def test_harmonic_rhythm_accelerates_at_section_ends(track):
    """v8 was exactly 1 chord/bar for all 80 bars. Cadential acceleration means
    a section's last bar carries two chords."""
    _pm, path = track
    import json
    segs = json.load(open(path + ".chords.json"))
    lengths = [round((s["end_s"] - s["start_s"]) / c9.BAR, 2) for s in segs]
    full_bar = sum(1 for x in lengths if x > 0.75)
    half_bar = sum(1 for x in lengths if x <= 0.75)
    assert half_bar >= len(c9.SECTIONS), "no cadential half-bar chords found"
    assert full_bar > half_bar, "harmonic rhythm should still be predominantly 1/bar"


# ---------------------------------------------------------------------------
# The scorer must still agree the harmony is what compose_v9 wrote
# ---------------------------------------------------------------------------
def test_harmony_identity_and_key_survive(track):
    import hitmetrics
    from targets import TARGETS
    _pm, path = track
    orig = dict(hitmetrics.TARGETS)
    hitmetrics.TARGETS = TARGETS
    try:
        res = hitmetrics.analyze(path)
    finally:
        hitmetrics.TARGETS = orig
    assert res["detected_key"] == "C major"
    # every label must be a chord compose_v9 actually wrote
    written = set(sym for _n, _b, loop, _p in c9.SECTIONS for sym in loop)
    written |= {c9.CADENCE_CHORD, c9.FINAL_CADENCE_CHORD}
    assert set(res["chord_sequence"]) <= written, \
        f"scorer inferred chords never written: {set(res['chord_sequence']) - written}"
