#!/usr/bin/env python3
# ============================================================
# ARCHIVED / FROZEN HISTORICAL ARTIFACT -- DO NOT EDIT, DO NOT AUDIT AS LIVE CODE
# Moved from scripts/ on 2026-07-25. Nothing in this project imports this
# file. Its scores are circular (hand-tuned against its own target file
# in an iterative score -> edit -> rescore loop) and must not be cited as
# validation. See archive/README.md for full context.
# ============================================================
"""
compose_v6.py — adapted copy of compose_v5.py, retuned to score against
targets_v6.py (the 22-song Hooktheory-Theorytab corpus-calibrated targets,
built after fixing the QC-gate self-censoring bug and the pick_melody_track
bug — see reports/targets_v6_diff.md) and hitmetrics.py's now-empirical
default CHORD_PRIOR (data/chord_prior_2020s.json, was a hand-guessed dict).

WHY A SEPARATE FILE INSTEAD OF EDITING compose_v5.py IN PLACE: same reasoning
as compose_v5.py's own header — compose_v5.py's track_v5.mid remains the
documented v5 artifact scored against targets_v5; overwriting it in place
would silently change what "compose_v5.py" means to a future reader diffing
history against the README. compose_v6.py is again a melody-only fork: same
section/chord structure, retuned notes, scored against v6.

Per project guardrail #2 ("never widen a target to make a composition
pass"), every change below is a COMPOSITION change (which notes get played),
never a change to targets_v6.py's ranges.

track_v5.mid scored 0.956 against targets_v6 (under the new empirical
CHORD_PRIOR) with 3 metrics outside band — see reports/targets_v6_diff.md
for the full accounting. Changes below close exactly those three, and only
those three:

  - pitch_range_semitones: track_v5.mid = 17st, v6 floor = 19st. Raising
    HOOK's peak (72 -> 75) was tried first and rejected: it turns a <5st
    interval into a new >=5st "leap" at every one of the 5 hook occurrences,
    which broke leap_anomaly_count's own ceiling as a side effect. Instead
    VERSE_A/VERSE_B/BRIDGE's existing low dip was lowered 55 -> 52 (extending
    an already-large descending run 3st further adds no new leap), bringing
    the melody's full span from 55-72 (17st) to 52-72 (20st).
  - arch_score: track_v5.mid = -0.143, v6 floor = -0.12. Traced to BRIDGE's
    4 repeated "dip-then-rise" phrases each scoring -1 (compose_v5.py wrote
    this on purpose, to counteract v4's every-phrase-arches habit — but it
    overshot for v6's tighter floor). One of the 4 bridge repeats (the 3rd)
    is now a plain ascending contour (BRIDGE_ASC, score 0 instead of -1),
    bringing the mean from -4/28 (-0.143) to -3/28 (-0.107) — inside band,
    without reversing the original "not every phrase arches" intent (3/4
    bridge reps still anti-arch).
  - syncopation_index: track_v5.mid = 0.377, v6 ceiling = 0.35. Computed
    hitmetrics.py's syncopation_index weighting directly against track_v5's
    onsets to find which weak-beat positions contributed the most weighted
    events; the ".75-beat" ("a"-subdivision) onsets in HOOK/VERSE_A/VERSE_B/
    BRIDGE were the heaviest contributors, so those (and a couple of
    BRIDGE's ".25-beat" onsets) are snapped a half-beat closer to the
    downbeat. Still plenty of off-grid onsets left (medium-syncopation
    target, not zero) — result is 0.23, comfortably inside band rather than
    hugging the ceiling.

mean_chord_surprise, previously a near-miss under the old hand-guessed
CHORD_PRIOR (2.74 vs floor 2.79), now passes cleanly (3.22 vs new empirical-
prior band 3.14-4.41) with NO composition change — it was a prior-choice
artifact, not a real melody/chord problem. See hitmetrics.py's
_load_default_chord_prior().
"""

import sys, os
import numpy as np
import pretty_midi

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hitmetrics import analyze, score_metric
import hitmetrics
from targets_v6 import TARGETS as T2

BPM = 108
Q = 60 / BPM          # quarter note seconds
BAR = 4 * Q

CH = {'I':[60,64,67], 'V':[55,59,62], 'vi':[57,60,64], 'IV':[53,57,60],
      'bVII':[58,62,65], 'ii':[62,65,69], 'iv':[53,56,60], 'bVI':[56,60,63]}

# (pitch, beat-in-phrase) pairs; each phrase = 2 bars (8 beats)
# retuned vs. compose_v5.py: VERSE_A/VERSE_B/BRIDGE's low dip lowered 55->52
# (widens range past v6's 19st floor from the LOW end, not the hook's peak --
# raising HOOK's peak was tried first and rejected: it turns a <5st interval
# into a new >=5st "leap" at every one of the 5 hook occurrences, blowing
# leap_anomaly_count past its own v6 ceiling as a side effect. Lowering an
# existing already-large descending run by 3 more semitones adds no new
# leap.) Several off-grid ".75-beat" onsets (the biggest syncopation_index
# contributors per-position, checked directly against hitmetrics.py's
# syncopation_index weighting) snapped a half-beat closer to the downbeat
# across HOOK/VERSE_A/VERSE_B/BRIDGE, to bring syncopation_index under v6's
# 0.35 ceiling -- still plenty of syncopation left (medium-syncopation
# target, not zero), just fewer of the heaviest-weighted weak-beat onsets.
HOOK = [(67,0),(67,.5),(64,1.0),(69,1.5),(72,2.5),(67,3.0),(69,3.5),
        (69,4.0),(67,4.5),(65,5.5),(67,6.0)]                      # 1.75->1.5, 2.75->3.0 snapped on-grid; meander + one +5 leap + 2 repeats unchanged
VERSE_A = [(64,0),(64,.5),(62,1.0),(64,1.5),(65,2.5),(64,3.0),(62,3.5),
           (60,4.5),(58,5.0),(55,5.5),(52,6.25)]                     # 1.75->1.5, 3.75->3.5 snapped; stepwise descent extended 3st further, widens range to 52
VERSE_B = [(62,0),(64,.5),(64,1.0),(65,1.5),(67,2.5),(65,3.0),(64,3.5),
           (62,4.5),(59,5.0),(56,5.5),(52,6.25)]
PRE     = [(62,0),(62,.5),(64,1.0),(64,2.0),(65,2.5),(65,3.0),(67,4.0),
           (67,4.5),(67,5.0),(69,5.5),(67,6.0)]                     # unchanged: rising build, on-grid lean
TAG     = [(67,0),(64,1.0),(67,2.0),(69,2.5),(65,3.0),(67,3.75),(64,5.0)]  # unused (not referenced in SECTIONS, same as in compose_v5.py) -- left as dead code, not touched
BRIDGE  = [(65,0),(62,.5),(62,1.25),(52,2.5),(58,3.0),(60,4.0),
           (62,4.5),(62,5.0),(67,5.5),(69,6.0)]                            # .75->.5, 4.75->4.5 snapped; dip lowered 55->52 (widens range); still dip-then-rise + 2 repeats (scores -1)
BRIDGE_ASC = [(58,0),(60,.75),(62,1.5),(64,2.25),(65,3.0),(67,3.75),
              (67,4.5),(69,5.25),(67,5.75),(69,6.0)]                        # NEW: plain ascending run (scores 0, not -1) -- used for one of the 4 bridge repeats to fix arch_score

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
    ("bridge",      8, ['iv','bVII','I','V'],     "BRIDGE_MIX"),  # special-cased below: reps 0,1,3 = BRIDGE, rep 2 = BRIDGE_ASC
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
        if phrase == "BRIDGE_MIX":
            for rep in range(nbars // 2):
                t0 = (bar_i + rep*2) * BAR
                use = BRIDGE_ASC if rep == 2 else BRIDGE
                for p, beat in use:
                    st = t0 + beat * Q
                    mel.notes.append(pretty_midi.Note(92, p, st, st + 0.30))
        elif phrase:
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

# --------- extra corpus metrics (unchanged from compose_v5.py) ---------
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
    hitmetrics.TARGETS temporarily swapped to targets_v6.TARGETS for the
    call (same no-file-changed swap technique used for compose_v5.py and
    reports/targets_v5_diff.md). CHORD_PRIOR is NOT swapped -- it uses
    hitmetrics.py's actual default (the empirical data/chord_prior_2020s.json
    prior as of the v6 pass), which is what targets_v6.py's
    mean_chord_surprise range was computed under.
    """
    orig = dict(hitmetrics.TARGETS)
    hitmetrics.TARGETS = T2
    try:
        res = analyze(path)
    finally:
        hitmetrics.TARGETS = orig
    print(f"\n=== {path} ===  key {res['detected_key']}  (scored vs. targets_v6)")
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
    print(f"COMPOSITE (weighted per hitmetrics.WEIGHTS, vs targets_v6): {res['composite_score']:.3f}")
    return res['composite_score'], res

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "data/track_v6.mid"
    build(out)
    full_score(out)
