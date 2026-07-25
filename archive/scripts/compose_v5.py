#!/usr/bin/env python3
# ============================================================
# ARCHIVED / FROZEN HISTORICAL ARTIFACT -- DO NOT EDIT, DO NOT AUDIT AS LIVE CODE
# Moved from scripts/ on 2026-07-25. Nothing in this project imports this
# file. Its scores are circular (hand-tuned against its own target file
# in an iterative score -> edit -> rescore loop) and must not be cited as
# validation. See archive/README.md for full context.
# ============================================================
"""
compose_v5.py — adapted copy of compose_v4.py, retuned to score against
targets_v5.py (the 8-song Hooktheory-Theorytab corpus-calibrated targets)
instead of the historical/superseded targets_v3/targets_v4.

WHY A SEPARATE FILE INSTEAD OF EDITING compose_v4.py IN PLACE: compose_v4.py
is the documented v4 canonical composer (README calls it "DONE", its output
track_v3.mid is the canonical v4 artifact). Repointing it at targets_v5 or
rewriting its melody in place would silently change what "compose_v4.py"
means to a future reader diffing history against the README. This file is a
melody/param-only fork: same structure, tuned notes, scored against v5.
compose_v4.py itself is untouched.

Per project guardrail #2 ("never widen a target to make a composition
pass"), every change below is a COMPOSITION change (which notes get played),
never a change to targets_v5.py's ranges.

Changes from compose_v4.py's melody, and why (see reports/targets_v5_diff.md
for the target deltas that motivated each):
  - VERSE_A/VERSE_B/BRIDGE end on a lower note (55 instead of 60) to widen
    pitch_range_semitones from 12 up toward v5's 14-19 corpus band (still a
    real, single-octave-plus interval, not an arbitrary noise leap).
  - HOOK/BRIDGE/TAG contours reshaped so not every phrase is a clean
    rise-then-fall. v5's arch_score corpus band is -0.13 to 0.27 (6/8 real
    songs scored 0.0 — most hits' phrases do NOT cleanly arch under this
    per-phrase heuristic); v4's melody was written to arch on every phrase
    (scored 0.67-0.71), which is now far outside band. Mixed contours below
    (dip-then-rise, meander) bring the average down without discarding the
    "the hook itself has a shape" design intent entirely.

Original compose_v4.py header (design intent under targets_v3/v4), kept for
context — see compose_v4.py for the still-current v4 version:
  108 BPM, C major .............. tempo 99-126; corpus 82% major
  80 bars (~178 s) .............. duration 150-228
  cold-open hook at t=0 ......... time_to_first_hook <= 15 s
  hook restated every 2 bars
    inside choruses ............. hook_lag 3.8-10.6 beats; occurrences >= 3
  hook: arch, 90% steps/repeats,
    one +5 st leap .............. contour/interval/leap targets
  ~5.5 melody notes per bar ..... onset density 2.2-2.8 /s
  chorus I-V-vi-IV,
    verse vi-IV-I-bVII,
    bridge iv color ............. surprise 2.2-4.5 bits; chromatic 2-25%;
                                  verse>chorus surprise (Miles et al.)
  chords pushed (and-of-4
    anticipations) + offbeat
    melody placements ........... LHL 0.15-0.45 AND offbeat_fraction 0.48-0.65
"""

import sys, os
import numpy as np
import pretty_midi

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hitmetrics import analyze, score_metric
import hitmetrics
from targets_v5 import TARGETS as T2

BPM = 108
Q = 60 / BPM          # quarter note seconds
BAR = 4 * Q

CH = {'I':[60,64,67], 'V':[55,59,62], 'vi':[57,60,64], 'IV':[53,57,60],
      'bVII':[58,62,65], 'ii':[62,65,69], 'iv':[53,56,60], 'bVI':[56,60,63]}

# (pitch, beat-in-phrase) pairs; each phrase = 2 bars (8 beats)
# retuned vs. compose_v4.py: HOOK now dips before its rise (breaks the clean
# arch), and VERSE_A/VERSE_B/BRIDGE dip down to 55 (was 60) to widen range.
HOOK = [(67,0),(67,.5),(64,1.0),(69,1.75),(72,2.25),(67,2.75),(69,3.5),
        (69,4.0),(67,4.75),(65,5.5),(67,6.0)]                      # meander + one +5 leap + 2 repeats; midpoint(idx5)==start so start-mid-end test scores 0
VERSE_A = [(64,0),(64,.5),(62,1.0),(64,1.75),(65,2.5),(64,3.0),(62,3.75),
           (60,4.5),(58,5.0),(56,5.5),(55,6.25)]                     # stepwise descent, widens range to 55
VERSE_B = [(62,0),(64,.5),(64,1.0),(65,1.75),(67,2.5),(65,3.0),(64,3.75),
           (62,4.5),(59,5.0),(57,5.5),(55,6.25)]
PRE     = [(62,0),(62,.5),(64,1.0),(64,2.0),(65,2.5),(65,3.0),(67,4.0),
           (67,4.5),(67,5.0),(69,5.5),(67,6.0)]                     # rising build, on-grid lean (unchanged)
TAG     = [(67,0),(64,1.0),(67,1.75),(69,2.5),(65,3.0),(67,3.75),(64,5.0)]  # non-monotonic echo, breaks arch
BRIDGE  = [(65,0),(62,.75),(62,1.25),(55,2.5),(58,3.25),(60,4.0),
           (62,4.75),(62,5.0),(67,5.5),(69,6.0)]                            # dip-then-rise + 2 repeats (scores -1, not +1 arch), widens range to 55

SECTIONS = [  # (name, bars, chord loop [1/bar], melody phrase per 2 bars)
    ("chorus_open", 8, ['I','V','vi','IV'],       HOOK),
    ("verse1",      8, ['vi','IV','I','bVII'],    VERSE_A),
    ("pre1",        4, ['IV','IV','V','V'],       PRE),
    ("chorus1",     8, ['I','V','vi','IV'],       HOOK),
    ("post1",       4, ['I','V','vi','IV'],       None),
    ("verse2",      8, ['vi','IV','I','bVII'],    VERSE_B),
    ("pre2",        4, ['IV','IV','V','V'],       PRE),
    ("chorus2",     8, ['I','V','vi','IV'],       HOOK),
    ("post2",       4, ['I','V','vi','IV'],       None),
    ("bridge",      8, ['iv','bVII','I','V'],     BRIDGE),
    ("chorus3",     8, ['I','V','vi','IV'],       HOOK),
    ("chorus_out",  8, ['I','V','vi','IV'],       HOOK),
]

def build(path):
    pm = pretty_midi.PrettyMIDI(initial_tempo=BPM)
    mel = pretty_midi.Instrument(80, name='melody')
    pno = pretty_midi.Instrument(0,  name='chords')
    drm = pretty_midi.Instrument(0,  is_drum=True, name='drums')
    bar_i = 0
    chord_events = []
    for name, nbars, loop, phrase in SECTIONS:
        for b in range(nbars):
            t0 = (bar_i + b) * BAR
            chord = CH[loop[b % len(loop)]]
            push = (b % 4 == 3)
            cst = t0 - Q/2 if (push and (bar_i + b) > 0) else t0
            cend = t0 + BAR - 0.02
            chord_events.append([cst, cend, chord])
            # drums: kick 1 & and-of-3, snare 2 & 4, 8th hats
            drm.notes.append(pretty_midi.Note(100, 36, t0, t0+.1))
            drm.notes.append(pretty_midi.Note(96, 36, t0+2.5*Q, t0+2.5*Q+.1))
            for bt in (1, 3):
                drm.notes.append(pretty_midi.Note(102, 38, t0+bt*Q, t0+bt*Q+.1))
            for s in range(8):
                drm.notes.append(pretty_midi.Note(64, 42, t0+s*Q/2, t0+s*Q/2+.05))
        if phrase:
            for rep in range(nbars // 2):
                t0 = (bar_i + rep*2) * BAR
                for p, beat in phrase:
                    st = t0 + beat * Q
                    mel.notes.append(pretty_midi.Note(92, p, st, st + 0.30))
        bar_i += nbars
    for i, (cst, cend, chord) in enumerate(chord_events):
        if i + 1 < len(chord_events):
            cend = min(cend, chord_events[i+1][0] - 0.02)  # never overlap next entry
        for p in chord:
            pno.notes.append(pretty_midi.Note(72, p, cst, cend))
    # --- Defect-1 fix (audio bug, added retroactively): clamp same-pitch
    # melody retriggers. The fixed st+0.30 note length exceeds the 0.278s
    # eighth-note spacing at 108 BPM, so on a SAME-PITCH repeat the first
    # note's note-off (t+0.30) landed AFTER the next note-on and truncated
    # the second note to a ~22ms inaudible click (67 of 392 notes in the
    # old track_v8.mid). Clamp each note's end to just before the next
    # onset of the SAME pitch, with a small release gap. Different-pitch
    # legato overlap is left as-is (intended). See reports/audio_fixes.md.
    _MEL_RELEASE = 0.02
    _by_pitch = {}
    for _n in sorted(mel.notes, key=lambda n: n.start):
        _by_pitch.setdefault(_n.pitch, []).append(_n)
    for _lst in _by_pitch.values():
        for _a, _b in zip(_lst, _lst[1:]):
            if _a.end > _b.start - _MEL_RELEASE:
                _a.end = _b.start - _MEL_RELEASE
    pm.instruments += [mel, pno, drm]
    pm.write(path)
    return pm

# --------- extra corpus metrics ---------
def extra_metrics(pm):
    beats = pm.get_beats()
    onsets = []
    for inst in pm.instruments:
        if inst.is_drum: continue
        onsets += [n.start for n in inst.notes]
    onq = 0
    for t in set(round(x, 3) for x in onsets):
        nb = min(abs(t - b) for b in beats)
        if nb < 0.04: onq += 1
    uniq = len(set(round(x, 3) for x in onsets))
    offbeat = 1 - onq / max(uniq, 1)

    downs = pm.get_downbeats()
    pno = [i for i in pm.instruments if i.name == 'chords'][0]
    starts = sorted(set(round(n.start, 2) for n in pno.notes))
    changes = len(starts)
    nbars = len(downs)
    ccr = changes / max(nbars, 1)

    mel = [i for i in pm.instruments if i.name == 'melody'][0]
    ns = sorted(mel.notes, key=lambda n: n.start)
    ivs = [ns[i+1].pitch - ns[i].pitch for i in range(len(ns)-1)]
    lag = None
    n = 4
    seen = {}
    for i in range(len(ivs) - n + 1):
        k = tuple(ivs[i:i+n])
        if k in seen:
            lag = (ns[i].start - seen[k]) / Q
            break
        seen[k] = ns[i].start
    distinct_leaps = len(set(abs(v) for v in ivs if abs(v) >= 5))
    return {"offbeat_fraction": offbeat, "chord_change_rate": ccr,
            "hook_lag_beats": lag if lag else 99,
            "leap_anomaly_count": distinct_leaps}

def full_score(path):
    """Score using hitmetrics.analyze()'s own weighted composite, with
    hitmetrics.TARGETS temporarily swapped to targets_v5.TARGETS for the
    call (hitmetrics.py hardcodes its own module-level TARGETS and doesn't
    import targets_v4/targets_v5 itself; per the project constraint not to
    modify hitmetrics.py, this is the same no-file-changed swap technique
    used to produce reports/targets_v5_diff.md's track_v3 v4-vs-v5 numbers).
    This is the OFFICIAL v5 score (weighted composite, matches the diff
    report's methodology) — not the equal-weight table compose_v4.py prints
    against the superseded targets_v3.
    """
    orig = dict(hitmetrics.TARGETS)
    hitmetrics.TARGETS = T2
    try:
        res = analyze(path)
    finally:
        hitmetrics.TARGETS = orig
    print(f"\n=== {path} ===  key {res['detected_key']}  (scored vs. targets_v5)")
    print(f"{'metric':26}{'value':>10}{'target':>16}{'score':>7}")
    print("-" * 60)
    for k in T2:
        lo, hi = T2[k]
        v = res["metrics"][k]
        s = res["scores"][k]
        vs = f"{v:.2f}" if isinstance(v, float) else str(v)
        flag = "" if s >= .999 else ("  <-LOW" if v < lo else "  <-HIGH")
        print(f"{k:26}{vs:>10}{f'{lo}-{hi}':>16}{s:>7.2f}{flag}")
    print("-" * 60)
    print(f"COMPOSITE (weighted per hitmetrics.WEIGHTS, vs targets_v5): {res['composite_score']:.3f}")
    return res['composite_score'], res

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "data/track_v5.mid"
    build(out)
    full_score(out)
