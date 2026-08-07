#!/usr/bin/env python3
"""
tests/test_compose_defects.py -- audio-level regression gate for the SHIPPED
composer, scripts/compose.py.

WHY THIS EXISTS (B-15). The five-defect gate in test_compose_v9.py asserts
directly against rendered MIDI, but it drives legacy/compose_v9.py -- a
hand-authored fork that is NOT what ships. compose.py could regress the same
audible defects with that gate still green, because nothing exercised the
shipped composer's rendered output at this level.

compose.py emits only melody + chords (constant velocity, no bass, no drums --
that is the whole premise of B-11 / the aspirational tier). So of compose_v9's
five defects, only THREE can occur in compose.py's output, and those three are
guarded here:

  Defect 1  inaudible same-pitch retrigger clicks (melody)
  Defect 2  chords voiced down into sub-bass mud (register)
  Defect 5  choruses that do not actually repeat (form)

Defects 3 (no bass) and 4 (metronome drums) are about instruments compose.py
does not produce; they stay in test_compose_v9.py as prototype coverage for the
Phase 8 arrangement layer. Asserted against the rendered MIDI, not the scorer:
each defect survived a PERFECT 1.000 composite once, so the scorer is exactly
what must not be trusted to catch them.
"""
import os
import sys
from collections import defaultdict

import pretty_midi
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import compose  # noqa: E402
import voice_leading as vl  # noqa: E402

CORPUS = os.path.join(HERE, "..", "data", "corpus_aligned.json")
MODEL = os.path.join(HERE, "..", "data", "ppm_model.json")
pytestmark = pytest.mark.skipif(
    not (os.path.exists(CORPUS) and os.path.exists(MODEL)),
    reason="corpus_aligned.json or ppm_model.json not present")


@pytest.fixture(scope="module")
def track():
    """One deterministic shipped-composer render. seed=0 matches CI's compose
    step and test_compose.py, so a failure here reproduces from the same song."""
    records, info = compose.compose(seed=0, attempts=4)
    pm = compose.render(records, info)
    return pm, info


def _inst(pm, name):
    return next(i for i in pm.instruments if i.name == name)


# ---------------------------------------------------------------------------
# DEFECT 1 -- inaudible clicks / same-pitch retrigger overlap (melody)
# ---------------------------------------------------------------------------
def test_no_inaudible_melody_notes(track):
    pm, _ = track
    mel = _inst(pm, "melody")
    short = [n for n in mel.notes if (n.end - n.start) < 0.05]
    assert not short, f"{len(short)} melody notes are inaudible clicks (<50ms)"


def test_same_pitch_notes_never_overlap(track):
    """A same-pitch repeat whose note-off falls after the next note-on kills its
    own retrigger -- the mechanism of compose_v9's defect 1, asserted here on the
    shipped melody so compose.py cannot reintroduce it."""
    pm, _ = track
    mel = _inst(pm, "melody")
    by_pitch = defaultdict(list)
    for n in sorted(mel.notes, key=lambda n: n.start):
        by_pitch[n.pitch].append(n)
    for pitch, notes in by_pitch.items():
        for a, b in zip(notes, notes[1:]):
            assert a.end <= b.start + 1e-9, \
                f"pitch {pitch}: note ending {a.end} overlaps retrigger at {b.start}"


# ---------------------------------------------------------------------------
# DEFECT 2 -- chords sink into sub-bass mud (register)
# ---------------------------------------------------------------------------
def test_chords_sit_in_a_sane_register(track):
    pm, _ = track
    ch = _inst(pm, "chords")
    pitches = [n.pitch for n in ch.notes]
    mean = sum(pitches) / len(pitches)
    # track_v8.mid's mean chord pitch was 44.1 -- the bug this guards against.
    assert mean > 50, f"chords sank into the bass (mean pitch {mean:.1f})"
    assert min(pitches) >= 42, f"chord voice at MIDI {min(pitches)} is sub-bass mud"


def test_no_low_thirds(track):
    """A third voiced far below its Adler low-interval limit was the specific
    audible complaint; voice_leading's register centering must keep compose.py's
    chords above it."""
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
# DEFECT 5 -- choruses must actually repeat (form)
# ---------------------------------------------------------------------------
def test_chorus_hook_actually_recurs(track):
    """The chorus is the thing a listener is meant to recognise, so it must
    repeat near-identically. compose.py generates a repeated section once and
    retimes it (THEORY.md section 6), so this should be exact -- asserted at the
    rendered-MIDI level, independent of that construction."""
    pm, info = track
    mel = _inst(pm, "melody")
    spb = 60.0 / info["bpm"]
    bar = 4 * spb
    choruses = [s for s in info["sections"]
                if str(s.get("label", "")).lower().startswith("chorus")]
    if len(choruses) < 2:
        pytest.skip("this form has fewer than two choruses")

    def noteset(s):
        lo = s["startBar"] * bar
        hi = (s["startBar"] + s["bars"]) * bar
        return set((round((n.start - lo) / spb, 2), n.pitch)
                   for n in mel.notes if lo - 1e-6 <= n.start < hi - 1e-6)

    base = noteset(choruses[0])
    for s in choruses[1:]:
        other = noteset(s)
        jaccard = len(base & other) / len(base | other) if (base | other) else 0.0
        assert jaccard >= 0.80, (
            f"chorus at bar {s['startBar']} only {jaccard:.0%} similar to the first")


if __name__ == "__main__":
    import pytest as _pytest
    sys.exit(_pytest.main([__file__, "-v"]))
