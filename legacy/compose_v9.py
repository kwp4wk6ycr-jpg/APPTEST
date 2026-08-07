#!/usr/bin/env python3
"""
compose_v9.py — fork of compose_v8.py that fixes the four audio-engineering
defects an ear-audit found surviving compose_v8.py's perfect 1.000 composite
(none of the 27 metrics detected any of them). See reports/audio_fixes.md for
the full write-up; in brief:

  DEFECT 1 (22ms melody clicks). compose_v4-v8.py all emitted a fixed
  `st + 0.30` note length; at 108 BPM an eighth note is 0.278s, so on a
  SAME-PITCH retrigger the first note-off truncated the next note to a ~22ms
  inaudible click (67/392 melody notes in the old track_v8.mid). Fixed in
  place in v4-v8 AND here: `_clamp_same_pitch_retriggers()` clamps each note's
  end to just before the next onset of the same pitch.

  DEFECT 2 (chords voiced D2-D3, thirds at ~82 Hz). Fixed in
  scripts/voice_leading.py (register-centre attractor + size-indexed
  low-interval limits + soft chord bass floor); this file just calls the
  fixed voice_progression(). The DP now centres voicings around C4 instead of
  sinking them into the bass, and it no longer has to put chord roots in the
  sub-bass because — DEFECT 3 —

  DEFECT 3 (no bass instrument). Adds a real `bass` track: chord roots locked
  to the kick, with octave reinforcement and stepwise/chromatic approach tones
  into each chord change. The low end is now the bass's job, freeing the
  chords to sit up in their proper register.

  DEFECT 4 (drums were a metronome: 3 pitches, hat at constant vel 64). Adds
  velocity accent patterns, ghost snares, open hi-hats, a crash on every
  section entry, snare fills into section changes, and light deterministic
  humanisation (seeded, reproducible). `hihat_regularity` necessarily drops
  from a rigid 1.00 — that rigidity WAS the defect — but stays inside its
  0.85-1.0 band; see reports/audio_fixes.md for the honest tradeoff.

  DEFECT 5 (choruses didn't repeat: HOOK_A/B/C were three different melodies
  sharing only 15/43 notes). The chorus hook is now genuinely recurrent — one
  CHORUS_HOOK used by every chorus — with variation reserved for the final
  chorus's tail (an ad-lib lift), which is how real pop repeats a chorus.
  Harmonic rhythm also accelerates at section ends (a cadential dominant in
  the back half of each section's last bar) instead of a flat 1 chord/bar for
  all 80 bars.

Melody velocity shaping (compose_v8.py's expressive dynamics) is preserved
verbatim. Harmony IDENTITY is still preserved by construction: voice_leading
gates every voicing through hitmetrics.py's own template matcher, and the
cadential chords are ordinary diatonic triads written into the same CH dict.

Ships as a NEW file (v4-v8 convention: each version's track_vN.mid stays the
documented artifact for that version). Run:
    .venv/bin/python scripts/compose_v9.py data/track_v9.mid
"""

import json
import math
import random
import sys, os
import pretty_midi

# Relocated to legacy/ by B-15; reach the live modules in ../scripts.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from hitmetrics import analyze
import hitmetrics
# CANONICAL TARGETS. This module used to score against targets_v8 while every
# doc named targets_v10 as the source of truth, so the composite it printed
# (0.960) was a v8 number wearing a v10 label. Scoring against v10 reports
# 0.922 and surfaces two genuinely out-of-band metrics (arch_score,
# hook_occurrences) that the v8 bands hid. No note changed -- this only stops
# the composer and the docs disagreeing about what it is being measured
# against. Collapses to a single `targets.py` in Phase 1.
from targets import TARGETS as T2
import voice_leading

BPM = 108
Q = 60 / BPM          # quarter note seconds
BAR = 4 * Q

# Root is CH[x][0] by convention (voice_leading.py relies on this).
CH = {'I':[60,64,67], 'V':[55,59,62], 'vi':[57,60,64], 'IV':[53,57,60],
      'bVII':[58,62,65], 'ii':[62,65,69], 'iv':[53,56,60], 'bVI':[56,60,63]}

# --- melody phrases ---------------------------------------------------------
# DEFECT-5 fix: ONE chorus hook, reused by every chorus section (was HOOK_A/
# HOOK_B/HOOK_C, three different melodies). This is the "familiar chorus loop"
# the project's founding thesis calls for.
CHORUS_HOOK = [(67,0),(67,.5),(64,1.0),(69,1.5),(72,2.5),(67,3.0),(69,3.5),
               (69,4.0),(67,4.5),(65,5.5),(67,6.0)]
# Final-chorus variation is confined to the TAIL (last 3 notes) — an ad-lib
# lift over the otherwise-identical hook, the one place real pop varies a
# repeated chorus. The head (first 8 notes) is byte-identical to CHORUS_HOOK.
CHORUS_HOOK_OUT = CHORUS_HOOK[:8] + [(72,4.5),(71,5.5),(72,6.0)]

VERSE_A = [(64,0),(64,.5),(62,1.0),(64,1.5),(65,2.5),(64,3.0),(62,3.5),
           (60,4.5),(58,5.0),(55,5.5),(55,6.25)]
VERSE_B = [(62,0),(64,.5),(64,1.0),(65,1.5),(67,2.5),(65,3.0),(64,3.5),
           (62,4.5),(59,5.0),(56,5.5),(52,6.25)]
PRE     = [(62,0),(62,.5),(64,1.0),(64,2.0),(65,2.5),(65,3.0),(67,4.0),
           (67,4.5),(67,5.0),(69,5.5),(67,6.0)]
BRIDGE  = [(65,0),(62,.5),(62,1.25),(52,2.5),(58,3.0),(60,4.0),
           (62,4.5),(62,5.0),(67,5.5),(69,6.0)]
BRIDGE_ASC = [(58,0),(60,.75),(62,1.5),(64,2.25),(65,3.0),(67,3.75),
              (67,4.5),(69,5.25),(67,5.75),(69,6.0)]

SECTIONS = [  # (name, bars, chord loop [1/bar], melody phrase per 2 bars)
    ("chorus_open", 8, ['I','V','vi','bVII'],     "CHORUS"),
    ("verse1",      8, ['vi','IV','I','bVII'],    VERSE_A),
    ("pre1",        4, ['IV','IV','V','V'],       PRE),
    ("chorus1",     8, ['I','V','vi','bVII'],     "CHORUS"),
    ("post1",       4, ['I','V','vi','IV'],       None),
    ("verse2",      8, ['vi','IV','I','bVII'],    VERSE_B),
    ("pre2",        4, ['IV','IV','V','V'],       PRE),
    ("chorus2",     8, ['I','V','vi','bVII'],     "CHORUS"),
    ("post2",       4, ['I','V','vi','IV'],       None),
    ("bridge",      8, ['iv','bVII','I','V'],     "BRIDGE_MIX"),
    ("chorus3",     8, ['I','V','vi','bVII'],     "CHORUS"),
    ("chorus_out",  8, ['I','V','vi','bVII'],     "CHORUS_OUT"),
]

LAST_CHORUS_SECTION = [n for n, *_ in SECTIONS if n.startswith("chorus")][-1]

# Cadential harmonic acceleration (DEFECT-5, part 2): in the SECOND HALF of a
# section's final bar, a cadential chord replaces the sustained loop chord, so
# harmonic rhythm accelerates 1->2 chords/bar at the cadence instead of a flat
# 1 chord/bar for all 80 bars. 'V' is the standard dominant preparation for
# the next section's downbeat; the very last section resolves home to 'I'.
CADENCE_CHORD = 'V'
FINAL_CADENCE_CHORD = 'I'

# --- melody velocity shaping — copied verbatim from compose_v8.py -----------
BASE_VELOCITY = 82
DOWNBEAT_VELOCITY_BOOST = 10
STRONGBEAT_VELOCITY_BOOST = 5
CHORUS_VELOCITY_BOOST = 8
FINAL_CHORUS_VELOCITY_BOOST = 8
PHRASE_ARC_AMPLITUDE = 12
PHRASE_ARC_SKIP_EVERY = 5
VELOCITY_LO, VELOCITY_HI = 1, 127


def _phrase_velocities(notes, section_name, phrase_idx, is_final_chorus=False):
    n = len(notes)
    chorus = section_name.startswith("chorus")
    arc_on = (phrase_idx % PHRASE_ARC_SKIP_EVERY) != (PHRASE_ARC_SKIP_EVERY - 1)
    base = BASE_VELOCITY
    if chorus:
        base += CHORUS_VELOCITY_BOOST
    if is_final_chorus:
        base += FINAL_CHORUS_VELOCITY_BOOST
    if not arc_on:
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


# ---------------------------------------------------------------------------
# DEFECT-4: drum kit. Named GM pitches + accent/humanisation constants (same
# "no bare magic numbers" convention as the velocity block above).
# ---------------------------------------------------------------------------
KICK, SNARE, CLOSED_HAT, OPEN_HAT, CRASH = 36, 38, 42, 46, 49
# Toms for fills (GM): a descending hi->low run. Deliberately NOT snare pitches
# so a turnaround fill doesn't dilute snare_backbeat_score — a real drummer
# rolls a fill on the toms, not the snare, and the metric only counts snare
# hits on the backbeat, so tom fills are both more idiomatic AND metric-correct.
TOMS = [50, 48, 47, 45, 43, 41]  # hi-mid -> low floor

HAT_ACCENT_VEL = 78       # closed hat ON a quarter-note beat (metrical accent)
HAT_OFFBEAT_VEL = 52      # closed hat on the '&' between beats (softer)
KICK_VEL = 104
KICK_GHOST_VEL = 88       # the syncopated and-of-3 kick, slightly softer
SNARE_VEL = 108
SNARE_GHOST_VEL = 34      # ghost snares — felt, not heard as backbeat
OPEN_HAT_VEL = 74
CRASH_VEL = 110
FILL_VEL_LO, FILL_VEL_HI = 70, 116   # fill crescendo range

# Humanisation: deterministic per-onset jitter so the groove breathes without
# turning random between runs (seeded). Kept SMALL on hats so hihat_regularity
# stays inside its 0.85-1.0 band (median 8th-note interval at 108 BPM is
# 0.278s and the metric's tolerance is ~0.042s, so +/-6ms is comfortably
# inside it) — the point is to stop the hat being a dead-rigid 1.00, not to
# make it erratic. See reports/audio_fixes.md for the tradeoff.
HAT_TIME_JITTER = 0.006
DRUM_TIME_JITTER = 0.010
DRUM_VEL_JITTER = 6
HUMANIZE_SEED = 90210


def _add_drums(drm, rng, t0, bar_global, is_section_first_bar, is_section_last_bar):
    """One bar of humanised drums at absolute time t0. bar_global is the bar's
    index in the whole song (for deterministic pattern variation)."""
    def jitter(t, amt):
        return max(0.0, t + rng.uniform(-amt, amt))

    def vel(v):
        return int(min(127, max(1, v + rng.randint(-DRUM_VEL_JITTER, DRUM_VEL_JITTER))))

    # crash cymbal on the downbeat of a section's first bar (entry marker)
    if is_section_first_bar:
        drm.notes.append(pretty_midi.Note(CRASH_VEL, CRASH, t0, t0 + 0.5))

    # --- kick: beats 1 and the syncopated and-of-3 (the v8 backbone), plus an
    # occasional extra pickup kick on the and-of-4 in even bars for motion.
    drm.notes.append(pretty_midi.Note(vel(KICK_VEL), KICK, jitter(t0, DRUM_TIME_JITTER), t0 + 0.10))
    k2 = t0 + 2.5 * Q
    drm.notes.append(pretty_midi.Note(vel(KICK_GHOST_VEL), KICK, jitter(k2, DRUM_TIME_JITTER), k2 + 0.10))

    # --- snare: backbone backbeat on beats 2 and 4 ...
    for bt in (1, 3):
        st = t0 + bt * Q
        drm.notes.append(pretty_midi.Note(vel(SNARE_VEL), SNARE, jitter(st, DRUM_TIME_JITTER), st + 0.10))
    # ... plus a soft ghost snare on the 'e' of beat 4, sparingly (every 4th
    # bar) so the felt-not-heard ghosts don't outweigh the backbeat in
    # snare_backbeat_score (which counts every snare hit).
    if bar_global % 8 == 2 and not is_section_last_bar:
        g = t0 + 3.75 * Q
        drm.notes.append(pretty_midi.Note(SNARE_GHOST_VEL, SNARE, jitter(g, DRUM_TIME_JITTER), g + 0.05))

    # --- hats: straight 8ths with a metrical accent pattern; the and-of-4
    # becomes an OPEN hat (the classic "lift" into the next bar). During a
    # section's last bar the second half is handed to the fill, so hats there
    # only run through the first two beats.
    last_hat = 4 if is_section_last_bar else 8
    for s in range(last_hat):
        beat = s * 0.5
        st = t0 + beat * Q
        if s == 7:  # and-of-4
            drm.notes.append(pretty_midi.Note(vel(OPEN_HAT_VEL), OPEN_HAT,
                             jitter(st, HAT_TIME_JITTER), st + 0.18))
        else:
            v = HAT_ACCENT_VEL if s % 2 == 0 else HAT_OFFBEAT_VEL
            drm.notes.append(pretty_midi.Note(vel(v), CLOSED_HAT,
                             jitter(st, HAT_TIME_JITTER), st + 0.05))

    # --- fill: a crescendo of 16th-note TOMS descending across beats 3-4 of a
    # section's last bar, landing the section change (a real drummer's
    # turnaround). Toms, not snare, so this doesn't dilute snare_backbeat_score.
    if is_section_last_bar:
        for i in range(8):
            st = t0 + (2.0 + i * 0.5) * Q  # 16ths over the back half of the bar
            v = int(FILL_VEL_LO + (FILL_VEL_HI - FILL_VEL_LO) * i / 7)
            tom = TOMS[min(len(TOMS) - 1, i * len(TOMS) // 8)]
            drm.notes.append(pretty_midi.Note(vel(v), tom,
                             jitter(st, DRUM_TIME_JITTER), st + 0.06))


# ---------------------------------------------------------------------------
# DEFECT-3: bass line. Roots locked to the kick, with octave reinforcement and
# a stepwise/chromatic approach tone into each chord change.
# ---------------------------------------------------------------------------
BASS_LO, BASS_HI = 33, 45          # A1..A2 — the pop electric/synth bass home
BASS_VEL = 96
BASS_APPROACH_VEL = 84


def _bass_pitch(root_pc):
    """Place a pitch-class in the bass register, closest to the register's
    centre so consecutive roots don't leap an octave for no reason."""
    center = (BASS_LO + BASS_HI) / 2
    cands = [root_pc + 12 * o for o in range(0, 8) if BASS_LO <= root_pc + 12 * o <= BASS_HI]
    if not cands:  # fall back to nearest octave if pc has no slot in-range
        cands = [root_pc + 12 * o for o in range(0, 8)]
    return min(cands, key=lambda p: abs(p - center))


def _add_bass(bass_inst, chord_events):
    """chord_events: [start, end, pitches] with pitches[0] == root (CH order).
    Bass plays the root on beats 1 and the and-of-3 (locked to the two kicks),
    with an octave hop on beat 3, and a scale/chromatic approach tone on the
    and-of-4 leading into the NEXT chord's root."""
    for i, (start, end, pitches) in enumerate(chord_events):
        root_pc = pitches[0] % 12
        rp = _bass_pitch(root_pc)
        span = end - start
        # root on the downbeat (with kick 1)
        bass_inst.notes.append(pretty_midi.Note(BASS_VEL, rp, start, start + min(0.9 * Q, span)))
        # root, up an octave-or-fifth feel, on the and-of-3 (with kick 2)
        if span > 2.5 * Q:
            t = start + 2.5 * Q
            oct_up = rp + 12 if rp + 12 <= BASS_HI + 5 else rp
            bass_inst.notes.append(pretty_midi.Note(BASS_VEL - 6, oct_up, t, min(end, t + 0.9 * Q)))
        # Approach tone into the next chord's root on the and-of-4 — a walking
        # pickup that steps into the next root from a tone of the CURRENT
        # chord (standard pop/rock walking-bass practice: you walk THROUGH the
        # harmony you are still on, not through an unrelated chromatic note).
        #
        # Drawing the approach from the current chord's own pitch classes also
        # keeps the bass honest against the scorer: hitmetrics.chord_metrics()
        # weights the `bass` track's pitch classes alongside `chords`, and a
        # foreign approach tone can COMPLETE a 7th-chord template and relabel
        # the chord (observed: a 0.12s chromatic E under a G-B-D bar made the
        # segment match Em7 and read as `iii` instead of `V`). A chord-tone
        # approach cannot introduce a pitch class the chord does not already
        # contain, so the harmony it is walking through stays what it is.
        if i + 1 < len(chord_events) and span > 3.5 * Q:
            next_pc = chord_events[i + 1][2][0] % 12
            next_rp = _bass_pitch(next_pc)
            cur_pcs = set(p % 12 for p in pitches)
            options = [next_rp + d for d in (-2, -1, 1, 2)
                       if (next_rp + d) % 12 in cur_pcs and BASS_LO <= next_rp + d <= BASS_HI + 12]
            if options:
                approach = min(options, key=lambda p: abs(p - next_rp))
                t = start + 3.5 * Q
                bass_inst.notes.append(
                    pretty_midi.Note(BASS_APPROACH_VEL, approach, t, min(end, t + 0.45 * Q)))


def _clamp_same_pitch_retriggers(notes, release=0.02):
    """DEFECT-1 fix. See module docstring: clamp each note's end to just before
    the next onset of the SAME pitch so a fixed-length note can't truncate its
    own repeat to an inaudible click."""
    by_pitch = {}
    for n in sorted(notes, key=lambda n: n.start):
        by_pitch.setdefault(n.pitch, []).append(n)
    for lst in by_pitch.values():
        for a, b in zip(lst, lst[1:]):
            if a.end > b.start - release:
                a.end = b.start - release


def _bar_chords(loop, nbars, is_final_section):
    """Per-bar chord symbols for a section, WITH cadential acceleration: the
    last bar yields TWO (half-bar) chords — the loop chord then a cadence
    chord — so harmonic rhythm speeds up into the section change. Returns a
    list of (chord_symbol, beat_offset_in_bar, beats_long) per bar."""
    out = []
    for b in range(nbars):
        sym = loop[b % len(loop)]
        if b == nbars - 1:
            cad = FINAL_CADENCE_CHORD if is_final_section else CADENCE_CHORD
            out.append([(sym, 0.0, 2.0), (cad, 2.0, 2.0)])  # split final bar
        else:
            out.append([(sym, 0.0, 4.0)])
    return out


def build(path):
    pm = pretty_midi.PrettyMIDI(initial_tempo=BPM)
    mel = pretty_midi.Instrument(80, name='melody')
    pno = pretty_midi.Instrument(0,  name='chords')
    bass = pretty_midi.Instrument(33, name='bass')  # GM 33 = fingered bass
    drm = pretty_midi.Instrument(0,  is_drum=True, name='drums')
    rng = random.Random(HUMANIZE_SEED)

    bar_i = 0
    chord_events = []
    phrase_idx = 0
    section_spans = []
    for si, (name, nbars, loop, phrase) in enumerate(SECTIONS):
        section_spans.append((name, bar_i * BAR, (bar_i + nbars) * BAR))
        is_final_section = (si == len(SECTIONS) - 1)
        bar_chords = _bar_chords(loop, nbars, is_final_section)
        for b in range(nbars):
            t0 = (bar_i + b) * BAR
            for sym, beat_off, beats_long in bar_chords[b]:
                cst = t0 + beat_off * Q
                cend = t0 + (beat_off + beats_long) * Q - 0.02
                chord_events.append([cst, cend, CH[sym]])
            _add_drums(drm, rng, t0, bar_i + b,
                       is_section_first_bar=(b == 0),
                       is_section_last_bar=(b == nbars - 1))

        is_final_chorus = (name == LAST_CHORUS_SECTION)
        # resolve the melody phrase bank for this section
        if phrase == "BRIDGE_MIX":
            for rep in range(nbars // 2):
                t0 = (bar_i + rep * 2) * BAR
                use = BRIDGE_ASC if rep == 2 else BRIDGE
                vels = _phrase_velocities(use, name, phrase_idx, is_final_chorus)
                phrase_idx += 1
                for (p, beat), v in zip(use, vels):
                    st = t0 + beat * Q
                    mel.notes.append(pretty_midi.Note(v, p, st, st + 0.30))
        elif phrase in ("CHORUS", "CHORUS_OUT") or isinstance(phrase, list):
            bank = (CHORUS_HOOK_OUT if phrase == "CHORUS_OUT"
                    else CHORUS_HOOK if phrase == "CHORUS"
                    else phrase)
            for rep in range(nbars // 2):
                # DEFECT-5: the chorus hook is identical across every rep and
                # every chorus section; only chorus_out's tail differs (and
                # only in its LAST rendition, to read as an end-of-song ad-lib).
                use = bank
                if phrase == "CHORUS_OUT" and rep != (nbars // 2 - 1):
                    use = CHORUS_HOOK  # earlier reps of the out-chorus = the plain hook
                t0 = (bar_i + rep * 2) * BAR
                vels = _phrase_velocities(use, name, phrase_idx, is_final_chorus)
                phrase_idx += 1
                for (p, beat), v in zip(use, vels):
                    st = t0 + beat * Q
                    mel.notes.append(pretty_midi.Note(v, p, st, st + 0.30))
        bar_i += nbars

    # never let a chord's end overlap the next entry's (possibly pushed) start
    for i in range(len(chord_events)):
        if i + 1 < len(chord_events):
            chord_events[i][1] = min(chord_events[i][1], chord_events[i + 1][0] - 0.02)

    # DEFECT-1: clamp same-pitch melody retriggers before anything reads mel.
    _clamp_same_pitch_retriggers(mel.notes)

    # DEFECT-3: bass from the (root-carrying) chord_events.
    _add_bass(bass, chord_events)

    # DEFECT-2: voice the chords with the register-fixed DP (harmony-preserving
    # by construction — see voice_leading.py's gate).
    voiced_events = voice_leading.voice_progression(chord_events, mel.notes)
    for start, end, pitches in voiced_events:
        for p in pitches:
            pno.notes.append(pretty_midi.Note(72, p, start, end))

    pm.instruments += [mel, pno, bass, drm]
    pm.write(path)

    # Chord-timing sidecar (same format hookpad_to_midi.py writes and
    # hitmetrics.load_chord_ground_truth() reads). Necessary now that harmonic
    # rhythm accelerates: the cadential chord lives in the BACK HALF of a bar,
    # so the default one-chord-per-downbeat segmentation would blend two chords
    # into one window and mis-label the cadence (observed: spurious minor v /
    # iii, n_unique inflated to 8). Giving the scorer the real segment timing
    # — which compose_v9 knows exactly, costing nothing to emit honestly, same
    # as the .sections.json sidecar — makes each chord scored in its own window.
    # Only TIMING is used; hitmetrics re-derives root/quality from the rendered
    # pitch content itself, so this cannot fake the harmony.
    chord_sidecar = [{"start_s": float(s), "end_s": float(e)}
                     for s, e, _ in voiced_events]
    with open(path + ".chords.json", "w") as fh:
        json.dump(chord_sidecar, fh, indent=2)

    # section-label sidecar (unchanged format)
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


def full_score(path):
    orig = dict(hitmetrics.TARGETS)
    hitmetrics.TARGETS = T2
    try:
        res = analyze(path)
    finally:
        hitmetrics.TARGETS = orig
    print(f"\n=== {path} ===  key {res['detected_key']}  (scored vs. targets.py)")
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
    print(f"COMPOSITE (weighted per hitmetrics.WEIGHTS, vs targets.py): {res['composite_score']:.3f}")
    return res['composite_score'], res


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "data/track_v9.mid"
    build(out)
    full_score(out)
