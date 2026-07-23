#!/usr/bin/env python3
"""
riff_lift.py -- T2 of the theory-first analysis plan (see
reports/theory_analysis_design.md): "lift" an imported MIDI riff (melody
notes + optional chord events) into the same aligned
scale-degree-over-chord representation the corpus alignment (T1,
corpus_align.py) emits, so every downstream module (nct_classify.py,
norm_model.py, ...) consumes one record shape regardless of whether the
notes came from Theorytab JSON or an imported MIDI file.

The pinned aligned-record contract (design doc, "The pinned aligned-record
contract" section) -- every record emitted here carries exactly these keys:

    { sd, inflection, pc, octave, bar, beatInBar, durBeats, isRest,
      chordRootSd, chordType, chordInversion, chordBorrowed, chordApplied,
      intervalAboveChordRoot, isChordTone, chordFactor }

plus two documented lift-side EXTRA keys (see "Chromatic chord roots"
below): chordRootInflection and chordQuality. Extras are additive; contract
consumers that iterate the pinned keys are unaffected.

Field conventions (coordinate with corpus_align.py via the design doc):

  sd, inflection   -- diatonic degree 1-7 relative to the detected key,
                      plus chromatic alteration in semitones from that
                      degree's diatonic pitch (b6 -> sd 6, inflection -1),
                      exactly the corpus's own note encoding (Theorytab
                      stores sd strings "1".."7", "b6", "#4", ...). The
                      chromatic spelling convention is the pinned
                      DEGREE_SPELLING table below.
  pc               -- ABSOLUTE pitch class, midi_pitch % 12 (C=0). The
                      key-relative view is already carried by sd+inflection;
                      pc keeps the concrete pitch recoverable.
  octave           -- standard MIDI octave, midi_pitch // 12 - 1 (C4=60 ->
                      octave 4).
  bar, beatInBar   -- 0-based bar index and quarter-note-unit offset within
                      the bar (0 <= beatInBar < beats-per-bar), from the
                      meter. beats-per-bar = numerator * 4 / denominator.
  durBeats         -- duration in quarter-note beats.
  isRest           -- always False for lifted MIDI: MIDI carries no explicit
                      rest events (the corpus does), and this module lifts
                      only sounded notes; gaps are NOT synthesized into rest
                      records. (Corpus-side rests come from corpus_align.)
  chordRootSd      -- chord root as scale degree 1-7 relative to the
                      detected key (Theorytab's own chord `root` field
                      convention).
  chordType        -- 5 = triad, 7 = seventh chord: the Theorytab `type`
                      convention (corpus survey over data/theorytab_raw:
                      type counts {5: 926, 7: 429, 11: 39, 9: 35, 13: 1}).
                      Template chord identification here only distinguishes
                      triads vs 7ths (hitmetrics.TRIAD_TEMPLATES has no
                      9/11/13 templates), so lifted chordType is 5 or 7.
  chordInversion   -- 0 = root position, 1 = 3rd in bass, 2 = 5th in bass,
                      3 = 7th in bass, derived from the chord event's
                      lowest sounding pitch. Falls back to 0 if the bass is
                      somehow not a chord tone (template match tolerates
                      non-chord content).
  chordBorrowed,   -- ALWAYS None for lifted MIDI. This is a documented
  chordApplied        asymmetry vs corpus records: borrowed-mode and
                      applied-dominant annotations are human annotations
                      that exist only in the Theorytab source data; nothing
                      in a raw MIDI file carries them, and inventing them
                      from pitch content would be a separate (harder)
                      inference task. Downstream consumers must treat None
                      as "unknown", not "not borrowed".
  intervalAboveChordRoot -- melody degree relative to the chord root in
                      DIATONIC STEPS 0-6: (sd - chordRootSd) % 7. 0 = root,
                      2 = a third above, 4 = a fifth above (G over a C
                      chord -> 4). Inflections are deliberately ignored
                      here -- this is the generic-interval (step-count)
                      view; the chromatic detail stays recoverable from
                      sd/inflection + chordRootSd(+Inflection).
  isChordTone,     -- ALWAYS None here: filled by nct_classify.py (T3,
  chordFactor         built in parallel), which owns chord-tone/NCT
                      classification for both corpus and lifted records.

Chromatic chord roots (the chordRootInflection extra): Theorytab expresses
chromatic-root chords (bVII, bVI, ...) as a plain diatonic `root` 1-7 plus
a `borrowed` mode annotation. Lifted MIDI has no borrowed annotation
(always None, above), so a chromatic root like Bb-in-C-major is instead
spelled with the same DEGREE_SPELLING table as melody notes: chordRootSd=7,
chordRootInflection=-1 (i.e. b7). For diatonic roots chordRootInflection
is 0. chordQuality additionally preserves the matched template quality
("maj"/"min"/"maj7"/"min7"/"dom7") since chordType 5/7 alone does not
encode major-vs-minor.

Chromatic scale-degree spelling convention (DEGREE_SPELLING): each of the
12 pitch classes relative to the tonic maps to exactly one (degree,
inflection) spelling per mode -- a pinned table, not nearest-degree
arithmetic (which is ambiguous for pcs equidistant from two diatonic
degrees, e.g. pc 1 in major sits 1 semitone from both degree 1 and degree
2). Spellings are chosen to match how the corpus itself spells chromatic
notes -- inflection counts measured directly from data/theorytab_raw (109
sections, 6,582 sounded notes; same numbers quoted in the design doc):
b6 31x, #7 8x, #5 6x, b3 6x, #3 6x, #1 3x, b5 3x, b1 2x, #4 1x, #2 1x.

  major (diatonic pcs 0,2,4,5,7,9,11; chromatic pcs 1,3,6,8,10):
    pc  1 -> #1  (corpus spells this #1 3x vs b2 0x: ascending chromatic /
                  leading tone into degree 2)
    pc  3 -> b3  (blues third over major: corpus b3 6x vs #2 1x)
    pc  6 -> #4  (Lydian 4 / V-of-V leading tone; classic sharpened-lower
                  spelling)
    pc  8 -> b6  (corpus b6 31x vs #5 6x -- the single most common
                  chromatic degree in the corpus)
    pc 10 -> b7  (Mixolydian b7; universal pop convention)
  minor (natural-minor diatonic pcs 0,2,3,5,7,8,10; chromatic 1,4,6,9,11):
    pc  1 -> b2  (Phrygian second -- flattened-upper is the standard minor
                  spelling here, unlike major's #1)
    pc  4 -> #3  (raised/borrowed-major third: corpus #3 6x)
    pc  6 -> b5  (blues flat five: corpus b5 3x vs #4 1x)
    pc  9 -> #6  (Dorian sixth: 'dorian' is the 3rd-most-common borrowed
                  mode in the corpus, 9 chords)
    pc 11 -> #7  (harmonic-minor leading tone: corpus #7 8x)

General rule the table encodes: spell toward the modal-inflection vocabulary
pop actually uses (Mixolydian/blues/Lydian inflections in major; Phrygian/
Dorian/harmonic-minor inflections in minor), which in practice means
flattened-upper spellings for the "modal color" degrees (b3/b6/b7 in major,
b2/b5 in minor) and sharpened-lower spellings for leading-tone-like motion
(#1/#4 in major, #3/#6/#7 in minor).

Reused from hitmetrics.py (imported, not reimplemented):
  - detect_key()          -- Krumhansl-Schmuckler key finding (the key/tonic
                             estimator hitmetrics' chord/roman-numeral
                             metrics already rely on)
  - pick_melody_track()   -- named-"melody"-first, else highest-mean-pitch
  - TRIAD_TEMPLATES + CHORD_TEMPLATE_MISMATCH_PENALTY /
    CHORD_TEMPLATE_MISSING_PENALTY / CHORD_TONE_PRESENCE_FRACTION
                          -- the exact chord-template scoring chord_metrics()
                             uses per-bar, applied here per chord event
  - MONO_ONSET_CLUSTER_S  -- onset-simultaneity window for grouping the
                             chord track's notes into chord events

CLI:
    python3 scripts/riff_lift.py some.mid [--melody-track N] [--no-chords]

Loads via pretty_midi, picks the melody track, detects a chord track
(prefer a track literally named "chords" -- the same naming convention
hitmetrics.chord_metrics() trusts -- else the most polyphonic remaining
non-drum track), estimates the key, and prints the aligned table.
"""

import argparse
import os
import sys

import numpy as np
import pretty_midi

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hitmetrics import (
    detect_key,
    pick_melody_track,
    TRIAD_TEMPLATES,
    CHORD_TEMPLATE_MISMATCH_PENALTY,
    CHORD_TEMPLATE_MISSING_PENALTY,
    CHORD_TONE_PRESENCE_FRACTION,
    MONO_ONSET_CLUSTER_S,
)

# ---------------------------------------------------------------------------
# Pinned chromatic-spelling tables (provenance: module docstring above --
# corpus-measured inflection counts from data/theorytab_raw).
# pc-relative-to-tonic -> (degree 1-7, inflection in semitones).
# ---------------------------------------------------------------------------
DEGREE_SPELLING = {
    "major": {
        0: (1, 0), 1: (1, +1), 2: (2, 0), 3: (3, -1), 4: (3, 0), 5: (4, 0),
        6: (4, +1), 7: (5, 0), 8: (6, -1), 9: (6, 0), 10: (7, -1), 11: (7, 0),
    },
    "minor": {
        0: (1, 0), 1: (2, -1), 2: (2, 0), 3: (3, 0), 4: (3, +1), 5: (4, 0),
        6: (5, -1), 7: (5, 0), 8: (6, 0), 9: (6, +1), 10: (7, 0), 11: (7, +1),
    },
}

# Chord-quality bookkeeping for the qualities hitmetrics.TRIAD_TEMPLATES
# defines. FACTOR_SEMITONES lists each quality's tones in factor order
# (root, 3rd, 5th[, 7th]) as semitones above the root -- chordInversion is
# the factor index of the bass tone. QUALITY_CHORD_TYPE maps quality ->
# Theorytab `type` convention (5 = triad, 7 = seventh chord; see docstring).
FACTOR_SEMITONES = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "maj7": (0, 4, 7, 11),
    "min7": (0, 3, 7, 10),
    "dom7": (0, 4, 7, 10),
}
QUALITY_CHORD_TYPE = {"maj": 5, "min": 5, "maj7": 7, "min7": 7, "dom7": 7}

# Chord-name parsing for pre-identified chord events ({start, end,
# chord_name}). Deliberately minimal: root letter + optional #/b + one of
# the quality suffixes below (the qualities TRIAD_TEMPLATES knows). Suffix
# table ordered longest-first so "maj7" wins over "maj".
_NOTE_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_NAME_QUALITY = [  # (suffix, quality) -- longest first
    ("maj7", "maj7"), ("min7", "min7"), ("m7", "min7"), ("M7", "maj7"),
    ("dom7", "dom7"), ("7", "dom7"), ("maj", "maj"), ("min", "min"),
    ("m", "min"), ("M", "maj"), ("", "maj"),
]


def parse_chord_name(name):
    """"Cmaj7" / "Am" / "Bb" / "G7" -> (root_pc, quality). Raises ValueError
    on anything the minimal grammar above doesn't cover."""
    s = name.strip()
    if not s or s[0].upper() not in _NOTE_PC:
        raise ValueError(f"unparseable chord name: {name!r}")
    root = _NOTE_PC[s[0].upper()]
    rest = s[1:]
    while rest and rest[0] in "#b":
        root = (root + (1 if rest[0] == "#" else -1)) % 12
        rest = rest[1:]
    for suffix, quality in _NAME_QUALITY:
        if rest == suffix:
            return root, quality
    raise ValueError(f"unparseable chord quality in {name!r}")


def identify_chord(pitches, weights=None):
    """Identify (root_pc, quality) from sounding MIDI pitches via the exact
    template-scoring rule hitmetrics.chord_metrics() uses per-bar (same
    templates, same mismatch/missing penalties, same presence floor) --
    applied to one chord event's pitch content instead of a bar window.
    `weights`: optional per-pitch weights (defaults to 1.0 each, i.e.
    pitch-class counts; chord_metrics weights by overlap duration, but a
    single chord event has uniform duration across its own tones)."""
    pcw = np.zeros(12)
    if weights is None:
        weights = [1.0] * len(pitches)
    for p, w in zip(pitches, weights):
        pcw[p % 12] += w
    if pcw.sum() == 0:
        return None
    presence_floor = CHORD_TONE_PRESENCE_FRACTION * pcw.sum()
    sounding = [p for p in range(12) if pcw[p] > presence_floor]
    mean_tone_w = pcw.sum() / max(len(sounding), 1)
    best, best_s = None, -1e18
    for (root, qual), tpl in TRIAD_TEMPLATES.items():
        explained = sum(pcw[p] for p in tpl)
        unexplained = sum(pcw[p] for p in range(12) if p not in tpl)
        missing = sum(1 for p in tpl if pcw[p] <= presence_floor)
        sscore = (explained
                  - CHORD_TEMPLATE_MISMATCH_PENALTY * unexplained
                  - CHORD_TEMPLATE_MISSING_PENALTY * mean_tone_w * missing)
        if sscore > best_s:
            best_s, best = sscore, (root, qual)
    return best


def chord_inversion(root_pc, quality, bass_pitch):
    """0 = root position, 1 = 3rd in bass, 2 = 5th in bass, 3 = 7th in
    bass. Bass not a chord tone -> 0 (documented fallback)."""
    rel = (bass_pitch - root_pc) % 12
    factors = FACTOR_SEMITONES[quality]
    return factors.index(rel) if rel in factors else 0


def estimate_key(melody_notes, chord_events=None):
    """Key estimation for raw note/event dicts, by REUSING
    hitmetrics.detect_key() (Krumhansl-Schmuckler over duration-weighted
    pitch-class content): the notes are wrapped in an in-memory
    pretty_midi.PrettyMIDI object so the one existing key finder serves
    both the file path and the raw-API path. Returns (tonic_pc, mode)."""
    pm = pretty_midi.PrettyMIDI()
    inst = pretty_midi.Instrument(program=0)
    for n in melody_notes:
        inst.notes.append(pretty_midi.Note(
            velocity=80, pitch=n["pitch"], start=n["start"],
            end=n["start"] + n["dur"]))
    for c in (chord_events or []):
        for p in c.get("pitches", []):
            inst.notes.append(pretty_midi.Note(
                velocity=80, pitch=p, start=c["start"], end=c["end"]))
    pm.instruments.append(inst)
    return detect_key(pm)


# Bar-index computation guard: beat positions recovered from a real MIDI
# tempo map are exact up to float noise (~1e-9 beats -- verified against
# data/track_v8.mid's tick roundtrip), so a note intended for beat 4.0
# could compute as 3.999999999. The epsilon only needs to absorb that
# noise; it must stay far below any musical duration (a 64th note = 0.0625
# beats).
BAR_INDEX_EPS = 1e-6


def _prepare_chords(chord_events, tonic_pc, mode, to_beats):
    """Normalize caller-supplied chord events into internal records with
    identified root/quality and precomputed contract fields."""
    out = []
    for ev in sorted(chord_events, key=lambda e: e["start"]):
        if "pitches" in ev and ev["pitches"]:
            ident = identify_chord(ev["pitches"])
            if ident is None:
                continue
            root_pc, quality = ident
            inversion = chord_inversion(root_pc, quality, min(ev["pitches"]))
        elif "chord_name" in ev:
            root_pc, quality = parse_chord_name(ev["chord_name"])
            inversion = 0  # a name alone carries no voicing information
        else:
            continue
        root_sd, root_infl = DEGREE_SPELLING[mode][(root_pc - tonic_pc) % 12]
        out.append({
            "start": ev["start"], "end": ev["end"],
            "chordRootSd": root_sd, "chordRootInflection": root_infl,
            "chordQuality": quality,
            "chordType": QUALITY_CHORD_TYPE[quality],
            "chordInversion": inversion,
        })
    return out


def lift_riff(melody_notes, chord_events=None, tempo_bpm=None, meter=(4, 4),
              key=None, time_to_beats=None):
    """Lift a riff into the pinned aligned-record representation.

    melody_notes : [{pitch: midi int, start: sec, dur: sec}]
    chord_events : optional [{start, end, pitches: [midi ints]}] or
                   [{start, end, chord_name: "Am"/"Cmaj7"/...}] (seconds).
                   None/empty -> all chord fields None in every record.
    tempo_bpm    : seconds -> beats conversion factor (beats = s * bpm/60).
                   Required unless `time_to_beats` is given.
    meter        : (numerator, denominator); beats-per-bar =
                   numerator * 4 / denominator (quarter-note beat units).
    key          : optional (tonic_pc, "major"/"minor"). None -> estimated
                   via hitmetrics.detect_key() over melody+chord content.
    time_to_beats: optional callable seconds -> quarter-note beats,
                   overriding tempo_bpm (the CLI passes the MIDI file's real
                   tempo map here via pretty_midi's tick clock, so
                   mid-file tempo changes are honored exactly).

    Returns a list of aligned records (see module docstring for the full
    field contract), one per melody note, sorted by (start, pitch).
    """
    if time_to_beats is None:
        if tempo_bpm is None:
            raise ValueError("need tempo_bpm (or a time_to_beats callable) "
                             "to place notes on the beat grid")
        time_to_beats = lambda t: t * tempo_bpm / 60.0
    if key is None:
        key = estimate_key(melody_notes, chord_events)
    tonic_pc, mode = key
    if mode not in DEGREE_SPELLING:
        raise ValueError(f"mode must be 'major' or 'minor', got {mode!r}")
    beats_per_bar = meter[0] * 4.0 / meter[1]

    chords = _prepare_chords(chord_events, tonic_pc, mode, time_to_beats) \
        if chord_events else []

    records = []
    for n in sorted(melody_notes, key=lambda n: (n["start"], n["pitch"])):
        onset, pitch = n["start"], n["pitch"]
        b = round(time_to_beats(onset), 6)
        b_end = round(time_to_beats(onset + n["dur"]), 6)
        bar = int((b + BAR_INDEX_EPS) // beats_per_bar)
        beat_in_bar = max(b - bar * beats_per_bar, 0.0)
        sd, inflection = DEGREE_SPELLING[mode][(pitch - tonic_pc) % 12]
        rec = {
            "sd": sd, "inflection": inflection,
            "pc": pitch % 12, "octave": pitch // 12 - 1,
            "bar": bar, "beatInBar": round(beat_in_bar, 6),
            "durBeats": round(b_end - b, 6),
            "isRest": False,  # MIDI lifts sounded notes only (see docstring)
            "chordRootSd": None, "chordType": None, "chordInversion": None,
            "chordBorrowed": None, "chordApplied": None,  # never available
                                                          # from raw MIDI --
                                                          # documented asymmetry
            "chordRootInflection": None, "chordQuality": None,  # lift extras
            "intervalAboveChordRoot": None,
            "isChordTone": None, "chordFactor": None,  # filled by nct_classify
        }
        # chord join: the chord SOUNDING AT NOTE ONSET (containment rule,
        # same as corpus_align: chord.start <= onset < chord.end)
        for ch in chords:
            if ch["start"] <= onset < ch["end"]:
                rec["chordRootSd"] = ch["chordRootSd"]
                rec["chordRootInflection"] = ch["chordRootInflection"]
                rec["chordQuality"] = ch["chordQuality"]
                rec["chordType"] = ch["chordType"]
                rec["chordInversion"] = ch["chordInversion"]
                rec["intervalAboveChordRoot"] = (sd - ch["chordRootSd"]) % 7
                break
        records.append(rec)
    return records


# ---------------------------------------------------------------------------
# MIDI-file front end (the CLI path)
# ---------------------------------------------------------------------------
# Minimum polyphony share for a track to read as a chord track when nothing
# is named "chords": at least half its notes must sound simultaneously with
# another note in the same track. A melody with occasional double-stops
# stays below this; block/voiced chord tracks (3+ notes per onset) sit near
# 1.0.
CHORD_TRACK_MIN_POLYPHONY = 0.5


def pick_chord_track(pm, melody_inst):
    """Prefer a track literally named "chords" (the naming convention
    hitmetrics.chord_metrics() already trusts); else the most polyphonic
    non-drum track that isn't the melody. Returns None if nothing
    plausibly chordal exists (melody-only lift)."""
    named = [i for i in pm.instruments if i.name == "chords"]
    if named:
        return named[0]
    best, best_poly = None, CHORD_TRACK_MIN_POLYPHONY
    for inst in pm.instruments:
        if inst.is_drum or inst is melody_inst or len(inst.notes) < 3:
            continue
        notes = sorted(inst.notes, key=lambda n: n.start)
        simul = sum(
            1 for i, n in enumerate(notes)
            if (i > 0 and n.start - notes[i - 1].start < MONO_ONSET_CLUSTER_S)
            or (i + 1 < len(notes) and notes[i + 1].start - n.start < MONO_ONSET_CLUSTER_S))
        poly = simul / len(notes)
        if poly >= best_poly:
            best, best_poly = inst, poly
    return best


def chord_events_from_track(inst):
    """Group a chord track's notes into {start, end, pitches} events: notes
    whose onsets fall within MONO_ONSET_CLUSTER_S of the cluster start
    sound together (same simultaneity window hitmetrics' monophonic
    reduction uses); each event ends at its longest note's end, clipped to
    the next event's start so containment joins are unambiguous."""
    notes = sorted(inst.notes, key=lambda n: (n.start, n.pitch))
    clusters = []
    for n in notes:
        if clusters and n.start - clusters[-1][0].start < MONO_ONSET_CLUSTER_S:
            clusters[-1].append(n)
        else:
            clusters.append([n])
    events = []
    for i, cl in enumerate(clusters):
        start = cl[0].start
        end = max(n.end for n in cl)
        if i + 1 < len(clusters):
            end = min(end, clusters[i + 1][0].start)
        events.append({"start": start, "end": end,
                       "pitches": [n.pitch for n in cl]})
    return events


def lift_midi_file(path, melody_track=None, use_chords=True):
    """Load a MIDI file and lift it. Returns (records, meta) where meta
    carries {tonic_pc, mode, melody_track_name, n_chord_events, meter}."""
    pm = pretty_midi.PrettyMIDI(path)
    tonic_pc, mode = detect_key(pm)             # REUSED from hitmetrics
    mel = pick_melody_track(pm, melody_track)   # REUSED from hitmetrics
    if mel is None:
        raise SystemExit("No suitable melody track found.")
    chord_inst = pick_chord_track(pm, mel) if use_chords else None
    chord_events = chord_events_from_track(chord_inst) if chord_inst else None

    ts = pm.time_signature_changes
    meter = (ts[0].numerator, ts[0].denominator) if ts else (4, 4)

    melody_notes = [{"pitch": n.pitch, "start": n.start, "dur": n.end - n.start}
                    for n in mel.notes]
    # the file's REAL tempo map, via pretty_midi's tick clock (ticks are the
    # authoritative musical-time axis; resolution = ticks per quarter note)
    to_beats = lambda t: pm.time_to_tick(t) / pm.resolution
    records = lift_riff(melody_notes, chord_events, meter=meter,
                        key=(tonic_pc, mode), time_to_beats=to_beats)
    meta = {"tonic_pc": tonic_pc, "mode": mode,
            "melody_track_name": mel.name or f"program {mel.program}",
            "n_chord_events": len(chord_events) if chord_events else 0,
            "meter": meter}
    return records, meta


PC_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


def _sd_str(sd, inflection):
    return ("#" if inflection > 0 else "b" if inflection < 0 else "") * abs(inflection or 0) + str(sd)


def print_table(records, meta):
    print(f"Key: {PC_NAMES[meta['tonic_pc']]} {meta['mode']}   "
          f"melody track: {meta['melody_track_name']}   "
          f"chord events: {meta['n_chord_events']}   "
          f"meter: {meta['meter'][0]}/{meta['meter'][1]}   "
          f"records: {len(records)}")
    hdr = (f"{'bar':>4} {'beat':>6} {'sd':>4} {'pc':>3} {'oct':>3} {'dur':>6} "
           f"{'rootSd':>6} {'type':>4} {'inv':>3} {'qual':>5} {'ivl':>3}")
    print(hdr)
    print("-" * len(hdr))
    for r in records:
        root = (_sd_str(r["chordRootSd"], r["chordRootInflection"])
                if r["chordRootSd"] is not None else "-")
        print(f"{r['bar']:>4} {r['beatInBar']:>6.2f} "
              f"{_sd_str(r['sd'], r['inflection']):>4} {r['pc']:>3} "
              f"{r['octave']:>3} {r['durBeats']:>6.2f} "
              f"{root:>6} {str(r['chordType'] or '-'):>4} "
              f"{('-' if r['chordInversion'] is None else r['chordInversion']):>3} "
              f"{str(r['chordQuality'] or '-'):>5} "
              f"{('-' if r['intervalAboveChordRoot'] is None else r['intervalAboveChordRoot']):>3}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("midi")
    ap.add_argument("--melody-track", type=int, default=None,
                    help="Instrument index override (same as hitmetrics.py)")
    ap.add_argument("--no-chords", action="store_true",
                    help="Melody-only lift: skip chord-track detection; all "
                         "chord fields come out None")
    ap.add_argument("--json", default=None, help="Also write records to this path")
    args = ap.parse_args()
    records, meta = lift_midi_file(args.midi, args.melody_track,
                                   use_chords=not args.no_chords)
    print_table(records, meta)
    if args.json:
        import json
        with open(args.json, "w") as fh:
            json.dump({"meta": meta, "records": records}, fh, indent=2)
        print(f"JSON written to {args.json}")


if __name__ == "__main__":
    main()
