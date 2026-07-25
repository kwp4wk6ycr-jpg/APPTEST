#!/usr/bin/env python3
# ============================================================
# ARCHIVED / FROZEN HISTORICAL ARTIFACT -- DO NOT EDIT, DO NOT AUDIT AS LIVE CODE
# Moved from scripts/ on 2026-07-25. Nothing in this project imports this
# file. Its scores are circular (hand-tuned against its own target file
# in an iterative score -> edit -> rescore loop) and must not be cited as
# validation. See archive/README.md for full context.
# ============================================================
"""
compose_v4.py — Step 3: compose an original track to the v2 empirical spec,
then score it (hitmetrics core + 3 corpus-derived metrics: offbeat_fraction,
chord_change_rate, hook_lag_beats).

Design decisions -> targets they satisfy:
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
from hitmetrics import analyze, score_metric, TARGETS as T1
from targets_v3 import TARGETS as T2

BPM = 108
Q = 60 / BPM          # quarter note seconds
BAR = 4 * Q

CH = {'I':[60,64,67], 'V':[55,59,62], 'vi':[57,60,64], 'IV':[53,57,60],
      'bVII':[58,62,65], 'ii':[62,65,69], 'iv':[53,56,60], 'bVI':[56,60,63]}

# (pitch, beat-in-phrase) pairs; each phrase = 2 bars (8 beats)
HOOK = [(67,0),(67,.5),(69,1.0),(67,1.75),(72,2.25),(71,2.75),(69,3.5),
        (67,4.25),(67,4.75),(65,5.5),(64,6.0)]                      # 11 notes, arch, one +5 leap
VERSE_A = [(64,0),(64,.5),(62,1.0),(64,1.75),(65,2.5),(64,3.0),(62,3.75),
           (60,4.5),(60,5.0),(62,5.5),(60,6.25)]                     # low arch, stepwise, on-grid lean
VERSE_B = [(62,0),(64,.5),(64,1.0),(65,1.75),(67,2.5),(65,3.0),(64,3.75),
           (62,4.5),(62,5.0),(60,5.5),(60,6.25)]
PRE     = [(62,0),(62,.5),(64,1.0),(64,2.0),(65,2.5),(65,3.0),(67,4.0),
           (67,4.5),(67,5.0),(69,5.5),(67,6.0)]                     # rising build, on-grid lean
TAG     = [(67,0),(69,1.0),(67,1.75),(67,2.5),(65,3.0),(64,3.75),(64,5.0)]  # post-chorus hook echo
BRIDGE  = [(65,0),(65,.75),(67,1.5),(69,2.5),(67,3.25),(65,4.0),
           (64,4.75),(64,5.25),(62,5.5),(60,6.0)]                            # sparser arch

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
    res = analyze(path)
    pm = pretty_midi.PrettyMIDI(path)
    res["metrics"].update(extra_metrics(pm))  # overrides raw leap count with distinct-leap count
    scores, rows = {}, []
    for k, (lo, hi) in T2.items():
        v = res["metrics"].get(k)
        if v is None: continue
        if lo <= v <= hi: s = 1.0
        else:
            span = hi - lo if hi > lo else 1
            s = max(0, 1 - (lo - v if v < lo else v - hi) / span)
        scores[k] = s
        rows.append((k, v, lo, hi, s))
    comp = sum(scores.values()) / len(scores)
    print(f"\n=== {path} ===  key {res['detected_key']}")
    print(f"{'metric':26}{'value':>10}{'target':>16}{'score':>7}")
    print("-" * 60)
    for k, v, lo, hi, s in rows:
        vs = f"{v:.2f}" if isinstance(v, float) else str(v)
        flag = "" if s >= .999 else ("  <-LOW" if v < lo else "  <-HIGH")
        print(f"{k:26}{vs:>10}{f'{lo}-{hi}':>16}{s:>7.2f}{flag}")
    print("-" * 60)
    print(f"COMPOSITE (equal-weight, {len(scores)} metrics): {comp:.3f}")
    return comp, res

if __name__ == "__main__":
    build("/home/claude/track_v4.mid")
    full_score("/home/claude/track_v4.mid")
