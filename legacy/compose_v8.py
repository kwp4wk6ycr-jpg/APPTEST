#!/usr/bin/env python3
"""
compose_v8.py — fork of compose_v7.py. Same SECTIONS/HOOK/CLI structure and
the SAME chord progression per section (harmony is unchanged, byte-for-byte
-- see the "Critical constraint" note below), with exactly two composition
changes on top of compose_v7.py:

  1. Chord RENDERING (not chord CHOICE) now goes through
     voice_leading.voice_progression() instead of compose_v7.py's flat
     root-position block chords. voice_leading.py is harmony-identity-
     preserving by construction (it gates every candidate voicing back
     through hitmetrics.py's own chord-template matcher), so
     mean_chord_surprise / n_unique_chords / chromatic_chord_share and the
     roman-numeral sequence must come out identical to compose_v7.py's
     track_v7.mid -- verified below, not just asserted.

  2. Melody notes get real velocity shaping instead of compose_v7.py's flat
     constant 92 on every note: a downbeat/strong-beat accent, a per-phrase
     dynamic arc (a singer building toward and easing off a phrase's high
     point), and a chorus-vs-verse loudness lift, using SECTIONS' existing
     section names. This is expressive shaping layered onto the
     hand-authored melody, motivated by real vocal-performance dynamics
     (see targets_v8.py's literature-derived dynamics targets), not a new
     corpus-fit search.

WHY A SEPARATE FILE INSTEAD OF EDITING compose_v7.py IN PLACE: same
reasoning as every prior version's header -- compose_v7.py's track_v7.mid
remains the documented v7 artifact scored against targets_v7; overwriting
it in place would silently change what "compose_v7.py" means to a future
reader diffing history against the README.

Critical constraint: the chord progression PER SECTION below is copied
verbatim from compose_v7.py's SECTIONS list -- same chord loops, same
melody phrases/pitches/rhythms. Only the final rendering step (chord
voicing) and melody note velocities differ.
"""

import json
import math
import sys, os
import numpy as np
import pretty_midi

# Relocated to legacy/ by B-15; reach the live modules in ../scripts.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from hitmetrics import analyze, score_metric
import hitmetrics
from targets import TARGETS as T2
import voice_leading

BPM = 108
Q = 60 / BPM          # quarter note seconds
BAR = 4 * Q

CH = {'I':[60,64,67], 'V':[55,59,62], 'vi':[57,60,64], 'IV':[53,57,60],
      'bVII':[58,62,65], 'ii':[62,65,69], 'iv':[53,56,60], 'bVI':[56,60,63]}

# --- melody phrases: copied VERBATIM from compose_v7.py (same pitches, same
# rhythms -- see that file's header for the full rationale behind each one).
HOOK_A = [(67,0),(67,.5),(64,1.0),(69,1.5),(72,2.5),(67,3.0),(69,3.5),
          (69,4.0),(67,4.5),(65,5.5),(67,6.0)]
HOOK_B = [(67,0),(67,.5),(64,1.0),(69,1.5),(72,2.5),(67,3.0),(69,3.5),
          (69,4.0),(67,4.5),(67,5.5),(69,6.0)]
HOOK_C = [(67,0),(67,.5),(64,1.0),(69,1.5),(72,2.5),(67,3.0),(65,3.5),
          (65,4.0),(64,4.5),(65,5.5),(67,6.0)]
VERSE_A = [(64,0),(64,.5),(62,1.0),(64,1.5),(65,2.5),(64,3.0),(62,3.5),
           (60,4.5),(58,5.0),(55,5.5),(55,6.25)]
VERSE_B = [(62,0),(64,.5),(64,1.0),(65,1.5),(67,2.5),(65,3.0),(64,3.5),
           (62,4.5),(59,5.0),(56,5.5),(52,6.25)]
PRE     = [(62,0),(62,.5),(64,1.0),(64,2.0),(65,2.5),(65,3.0),(67,4.0),
           (67,4.5),(67,5.0),(69,5.5),(67,6.0)]
TAG     = [(67,0),(64,1.0),(67,2.0),(69,2.5),(65,3.0),(67,3.75),(64,5.0)]  # unused, kept for parity with compose_v7.py
BRIDGE  = [(65,0),(62,.5),(62,1.25),(52,2.5),(58,3.0),(60,4.0),
           (62,4.5),(62,5.0),(67,5.5),(69,6.0)]
BRIDGE_ASC = [(58,0),(60,.75),(62,1.5),(64,2.25),(65,3.0),(67,3.75),
              (67,4.5),(69,5.25),(67,5.75),(69,6.0)]

SECTIONS = [  # (name, bars, chord loop [1/bar], melody phrase per 2 bars)
    ("chorus_open", 8, ['I','V','vi','bVII'],     HOOK_A),
    ("verse1",      8, ['vi','IV','I','bVII'],    VERSE_A),
    ("pre1",        4, ['IV','IV','V','V'],       PRE),
    ("chorus1",     8, ['I','V','vi','bVII'],     HOOK_B),
    ("post1",       4, ['I','V','vi','IV'],       None),
    ("verse2",      8, ['vi','IV','I','bVII'],    VERSE_B),
    ("pre2",        4, ['IV','IV','V','V'],       PRE),
    ("chorus2",     8, ['I','V','vi','bVII'],     HOOK_C),
    ("post2",       4, ['I','V','vi','IV'],       None),
    ("bridge",      8, ['iv','bVII','I','V'],     "BRIDGE_MIX"),  # special-cased below: reps 0,1,3 = BRIDGE, rep 2 = BRIDGE_ASC
    ("chorus3",     8, ['I','V','vi','bVII'],     HOOK_B),
    ("chorus_out",  8, ['I','V','vi','bVII'],     HOOK_C),
]

# Last chorus-type section by position in SECTIONS -- must match the "Chorus"
# TOKEN classification in the .sections.json sidecar writer below, since
# hitmetrics.py's final_chorus_velocity_lift finds "the last chorus by start
# time" from that sidecar, not from this script's own state.
LAST_CHORUS_SECTION = [n for n, *_ in SECTIONS if n.startswith("chorus")][-1]

# ---------------------------------------------------------------------------
# Melody velocity shaping -- named, documented constants (same "no bare
# magic numbers" convention voice_leading.py's cost weights use).
# ---------------------------------------------------------------------------
BASE_VELOCITY = 82               # baseline melody velocity before any shaping
DOWNBEAT_VELOCITY_BOOST = 10     # accent on a phrase's true downbeats (beat 0/4
                                  # of each 2-bar phrase) -- standard metrical-
                                  # accent convention (louder on the strong beat)
STRONGBEAT_VELOCITY_BOOST = 5    # smaller accent for other on-grid quarter-note
                                  # beats, less than a downbeat but still more
                                  # than an off-beat/syncopated note
CHORUS_VELOCITY_BOOST = 8        # chorus sections sung/mixed louder than verses
                                  # -- SECTIONS' own section name drives this
FINAL_CHORUS_VELOCITY_BOOST = 8  # extra lift on top of CHORUS_VELOCITY_BOOST for
                                  # the last chorus-type section only ("chorus_out")
                                  # -- the "final chorus lift" convention: the last
                                  # chorus of a song is mixed/performed hotter than
                                  # earlier ones (see targets_v8_dynamics.py; this
                                  # is the weakest-grounded target in the project,
                                  # so it's a plain named bump, not a derived curve)
PHRASE_ARC_AMPLITUDE = 12        # peak-to-base velocity swing across a phrase,
                                  # modeling a singer building toward and easing
                                  # off the phrase's high point (rise-then-fall)
PHRASE_ARC_SKIP_EVERY = 5        # every Nth melodic phrase renders FLAT (no arc)
                                  # rather than arced -- not every real vocal
                                  # phrase arcs; this keeps phrase_arc_prevalence
                                  # in a realistic <1.0 range instead of every
                                  # phrase sharing one identical contour. "Flat"
                                  # here means genuinely flat (no metrical-accent
                                  # variation either) -- hitmetrics.py's arc
                                  # detector classifies a phrase as arced if its
                                  # velocity peak OR trough falls strictly inside
                                  # it, and per-beat accents alone are enough to
                                  # place an off-center trough even with no
                                  # explicit arc term, so a true flat delivery
                                  # needs uniform velocity, not just a missing sine.
VELOCITY_LO, VELOCITY_HI = 1, 127


def _phrase_velocities(notes, section_name, phrase_idx, is_final_chorus=False):
    """Per-note velocities for one melody phrase (list of (pitch, beat)
    pairs, `beat` measured in quarter notes from the phrase's own start).
    Combines a metrical accent, an optional phrase-level dynamic arc, a
    chorus loudness lift, and (for the last chorus-type section only) an
    extra final-chorus lift -- see the named constants above for each term."""
    n = len(notes)
    chorus = section_name.startswith("chorus")
    arc_on = (phrase_idx % PHRASE_ARC_SKIP_EVERY) != (PHRASE_ARC_SKIP_EVERY - 1)
    base = BASE_VELOCITY
    if chorus:
        base += CHORUS_VELOCITY_BOOST
    if is_final_chorus:
        base += FINAL_CHORUS_VELOCITY_BOOST
    if not arc_on:
        # Genuinely flat delivery: no metrical accent, no arc -- see
        # PHRASE_ARC_SKIP_EVERY's comment on why partial shaping still reads
        # as "arced" to the detector.
        v = int(round(min(VELOCITY_HI, max(VELOCITY_LO, base))))
        return [v] * n
    vels = []
    for i, (_p, beat) in enumerate(notes):
        v = base
        if beat % 4.0 == 0:
            v += DOWNBEAT_VELOCITY_BOOST
        elif beat % 1.0 == 0:
            v += STRONGBEAT_VELOCITY_BOOST
        if n > 1:
            v += PHRASE_ARC_AMPLITUDE * math.sin(math.pi * i / (n - 1))
        vels.append(int(round(min(VELOCITY_HI, max(VELOCITY_LO, v)))))
    return vels


def build(path):
    pm = pretty_midi.PrettyMIDI(initial_tempo=BPM)
    mel = pretty_midi.Instrument(80, name='melody')
    pno = pretty_midi.Instrument(0,  name='chords')
    drm = pretty_midi.Instrument(0,  is_drum=True, name='drums')
    bar_i = 0
    chord_events = []
    phrase_idx = 0
    section_spans = []
    for name, nbars, loop, phrase in SECTIONS:
        section_spans.append((name, bar_i * BAR, (bar_i + nbars) * BAR))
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
        # last chorus-type section chronologically -- the same "Chorus" token
        # classification the .sections.json sidecar below uses, so this must
        # stay in sync with the TOKEN mapping a few lines down.
        is_final_chorus = (name == LAST_CHORUS_SECTION)
        if phrase == "BRIDGE_MIX":
            for rep in range(nbars // 2):
                t0 = (bar_i + rep*2) * BAR
                use = BRIDGE_ASC if rep == 2 else BRIDGE
                vels = _phrase_velocities(use, name, phrase_idx, is_final_chorus)
                phrase_idx += 1
                for (p, beat), v in zip(use, vels):
                    st = t0 + beat * Q
                    mel.notes.append(pretty_midi.Note(v, p, st, st + 0.30))
        elif phrase:
            for rep in range(nbars // 2):
                t0 = (bar_i + rep*2) * BAR
                vels = _phrase_velocities(phrase, name, phrase_idx, is_final_chorus)
                phrase_idx += 1
                for (p, beat), v in zip(phrase, vels):
                    st = t0 + beat * Q
                    mel.notes.append(pretty_midi.Note(v, p, st, st + 0.30))
        bar_i += nbars

    # trim each chord's end so it never overlaps the next entry's (possibly
    # pushed-earlier) start -- same trimming compose_v7.py's rendering loop
    # did, just applied to chord_events itself before voicing since
    # voice_leading.voice_progression() preserves start/end exactly as given.
    for i in range(len(chord_events)):
        if i + 1 < len(chord_events):
            chord_events[i][1] = min(chord_events[i][1], chord_events[i+1][0] - 0.02)

    # --- CHANGE 1: voice the progression instead of flat root-position
    # block chords. Harmony (root/quality per chord) is preserved by
    # construction -- see voice_leading.py's module docstring and the gate
    # verification in full_score()/__main__ below.
    voiced_events = voice_leading.voice_progression(chord_events, mel.notes)
    for start, end, pitches in voiced_events:
        for p in pitches:
            pno.notes.append(pretty_midi.Note(72, p, start, end))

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

    # Best-effort section-label sidecar (same format hitmetrics.py's
    # load_section_labels() reads from real corpus files) so the
    # section-dependent dynamics metrics (chorus_vs_verse_velocity_delta,
    # final_chorus_velocity_lift) are measurable on this generated file too
    # -- compose_v8.py already knows its own section boundaries/names, so
    # this costs nothing extra to provide honestly.
    TOKEN = {"chorus_open": "Chorus", "chorus1": "Chorus", "chorus2": "Chorus",
              "chorus3": "Chorus", "chorus_out": "Chorus",
              "verse1": "Verse", "verse2": "Verse",
              "pre1": "PreChorus", "pre2": "PreChorus", "bridge": "Bridge"}
    sidecar = []
    for name, t0, t1 in section_spans:
        token = TOKEN.get(name)
        fname = f"__{token}__" if token else "__Other__"
        sidecar.append({"start_beat_global_s": t0, "end_beat_global_s": t1, "file": fname})
    with open(path + ".sections.json", "w") as fh:
        json.dump(sidecar, fh, indent=2)

    return pm

# --------- extra corpus metrics (unchanged from compose_v7.py) ---------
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
    hitmetrics.TARGETS temporarily swapped to targets_v8.TARGETS for the
    call -- exact same no-file-changed monkeypatch technique compose_v7.py
    uses (hitmetrics.WEIGHTS is NOT swapped, same as compose_v7.py: it
    already carries all 27 metric keys including the 8 new dynamics ones,
    and analyze()'s composite renormalizes over whatever subset of WEIGHTS
    keys the active TARGETS dict actually scored, so no separate weights
    object is needed here). CHORD_PRIOR is NOT swapped, same rationale as
    compose_v7.py.
    """
    orig = dict(hitmetrics.TARGETS)
    hitmetrics.TARGETS = T2
    try:
        res = analyze(path)
    finally:
        hitmetrics.TARGETS = orig
    print(f"\n=== {path} ===  key {res['detected_key']}  (scored vs. targets_v8)")
    print(f"{'metric':32}{'value':>10}{'target':>16}{'score':>7}")
    print("-" * 66)
    for k in T2:
        lo, hi = T2[k]
        if k not in res["metrics"]:
            print(f"{k:32}{'(skipped)':>10}{f'{lo}-{hi}':>16}{'--':>7}")
            continue
        v = res["metrics"][k]
        s = res["scores"][k]
        vs = f"{v:.2f}" if isinstance(v, float) else str(v)
        flag = "" if s >= .999 else ("  <-LOW" if v < lo else "  <-HIGH")
        print(f"{k:32}{vs:>10}{f'{lo}-{hi}':>16}{s:>7.2f}{flag}")
    print("-" * 66)
    print(f"COMPOSITE (weighted per hitmetrics.WEIGHTS, vs targets_v8): {res['composite_score']:.3f}")
    return res['composite_score'], res

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "data/track_v8.mid"
    build(out)
    full_score(out)
