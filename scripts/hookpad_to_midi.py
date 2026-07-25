#!/usr/bin/env python3
"""
hookpad_to_midi.py — Convert Hooktheory "Hookpad JSON" section exports into a
single MIDI file consumable by scripts/hitmetrics.py.

Usage:
    python scripts/hookpad_to_midi.py section1.json [section2.json ...] --out song.mid

Input files are either:
  - the raw API response {"ID":..., "song":..., "xmlData":..., "jsonData": "<json string>"}
    from https://api.hooktheory.com/v1/songs/public/<ID>?fields=ID,xmlData,song,jsonData
  - or the already-unwrapped Hookpad JSON object itself (has "notes"/"chords"/"tempos" keys).

Multiple sections are concatenated in time order with one empty bar (per the
first section's meter) of silence inserted between consecutive sections.

Outputs:
  - <out>.mid                 melody + chords, ready for hitmetrics.py
  - <out>.chords.json         human-readable chord ground truth (roman numeral,
                               type, borrowed flag) per rendered chord, for QC
  - <out>.sections.json       section name / start-beat / end-beat bookkeeping
"""

import argparse
import json
import sys

import pretty_midi

# ---------------------------------------------------------------------------
# Scale degree -> semitone offset tables.
# Index 0 = scale degree 1 ... index 6 = scale degree 7.
# ---------------------------------------------------------------------------
SCALE_OFFSETS = {
    "major":        [0, 2, 4, 5, 7, 9, 11],
    "ionian":       [0, 2, 4, 5, 7, 9, 11],
    "minor":        [0, 2, 3, 5, 7, 8, 10],
    "aeolian":      [0, 2, 3, 5, 7, 8, 10],
    "dorian":       [0, 2, 3, 5, 7, 9, 10],
    "phrygian":     [0, 1, 3, 5, 7, 8, 10],
    "lydian":       [0, 2, 4, 6, 7, 9, 11],
    "mixolydian":   [0, 2, 4, 5, 7, 9, 10],
    "locrian":      [0, 1, 3, 5, 6, 8, 10],
    "harmonicminor": [0, 2, 3, 5, 7, 8, 11],
    "melodicminor":  [0, 2, 3, 5, 7, 9, 11],
}

TONIC_PC = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "Fb": 4,
    "E#": 5, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9,
    "A#": 10, "Bb": 10, "B": 11, "Cb": 11, "B#": 0,
}

WARNED_SCALES = set()


def normalize_scale_name(name):
    return (name or "major").strip().replace(" ", "").replace("_", "").lower()


def scale_offsets_for(name):
    key = normalize_scale_name(name)
    if key in SCALE_OFFSETS:
        return SCALE_OFFSETS[key]
    if key not in WARNED_SCALES:
        print(f"WARNING: unrecognized scale/mode '{name}', falling back to major", file=sys.stderr)
        WARNED_SCALES.add(key)
    return SCALE_OFFSETS["major"]


def parse_sd(sd):
    """Parse a scale-degree string like '6', '#4', 'b7' into (degree_index, accidental_semitones)."""
    sd = sd.strip()
    accidental = 0
    i = 0
    while i < len(sd) and sd[i] in "#b":
        accidental += 1 if sd[i] == "#" else -1
        i += 1
    digit = int(sd[i:])
    return digit - 1, accidental


def degree_semitones(degree_idx, scale_name):
    """Semitone offset from tonic for a (possibly >7 or <0) scale-degree index,
    walking scale + octave folds so extensions (9th/11th/13th) work."""
    offs = scale_offsets_for(scale_name)
    octave_fold, idx = divmod(degree_idx, 7)
    return offs[idx] + 12 * octave_fold


# ---------------------------------------------------------------------------
# Key / tempo / meter timeline helpers
# ---------------------------------------------------------------------------
class Timeline:
    """Maps beat numbers (1-indexed, section-local) to seconds, given possibly
    multiple tempo/meter change points. Sorted ascending by beat."""

    def __init__(self, tempos):
        self.tempos = sorted(tempos, key=lambda t: t["beat"])
        if not self.tempos or self.tempos[0]["beat"] != 1:
            self.tempos = [{"beat": 1, "bpm": 120}] + self.tempos

    def beat_to_seconds(self, beat):
        """Integrate seconds-per-beat across tempo segments up to `beat`."""
        secs = 0.0
        segs = self.tempos
        for i, seg in enumerate(segs):
            seg_start = seg["beat"]
            seg_end = segs[i + 1]["beat"] if i + 1 < len(segs) else None
            spb = 60.0 / seg["bpm"]
            if beat <= seg_start:
                break
            if seg_end is None or beat <= seg_end:
                secs += (beat - seg_start) * spb
                break
            else:
                secs += (seg_end - seg_start) * spb
        return secs

    def total_seconds(self, end_beat):
        return self.beat_to_seconds(end_beat)


MIDI_RESOLUTION = 480  # ticks per quarter note (beat), matches sheetsage_to_midi.py


def key_at_beat(keys, beat):
    """Return (tonic_str, scale_name) active at the given beat."""
    active = None
    for k in sorted(keys, key=lambda k: k["beat"]):
        if k["beat"] <= beat:
            active = k
        else:
            break
    if active is None:
        active = keys[0] if keys else {"tonic": "C", "scale": "major"}
    return active["tonic"], active["scale"]


# ---------------------------------------------------------------------------
# Chord tone construction
# ---------------------------------------------------------------------------
CHORD_TONE_COUNT = {5: 3, 7: 4, 9: 5, 11: 6, 13: 7}


def build_chord_pitch_classes(chord, main_tonic_pc, main_scale, key_scale_lookup):
    """Return (root_pc, list of pitch offsets from root_pc forming the voicing,
    roman-numeral-ish label components) for one Hookpad chord dict."""
    scale_name = main_scale
    borrowed = chord.get("borrowed") or ""
    if borrowed:
        # borrowed is a mode-mixture source scale name (e.g. "aeolian", "phrygian").
        candidate = normalize_scale_name(borrowed)
        if candidate in SCALE_OFFSETS:
            scale_name = candidate
        else:
            if candidate not in WARNED_SCALES:
                print(f"WARNING: unrecognized borrowed scale '{borrowed}', using main key scale",
                      file=sys.stderr)
                WARNED_SCALES.add(candidate)

    root_degree_idx, root_accidental = chord["root"] - 1, 0
    root_semi = degree_semitones(root_degree_idx, scale_name) + root_accidental
    root_pc = (main_tonic_pc + root_semi) % 12

    n_tones = CHORD_TONE_COUNT.get(chord.get("type", 5), 3)
    # Stack diatonic thirds within `scale_name`, starting at the root's degree,
    # skipping every other scale step (1,3,5,7,9,11,13 relative to root).
    tone_offsets = []
    for k in range(n_tones):
        deg_idx = root_degree_idx + 2 * k
        semi = degree_semitones(deg_idx, scale_name) - degree_semitones(root_degree_idx, scale_name)
        tone_offsets.append(semi)

    # omits: list of chord-tone ordinal markers like "3", "5" (1-indexed thirds stack position)
    omits = set()
    for o in chord.get("omits", []) or []:
        try:
            omits.add(_ordinal_to_stack_index(o))
        except Exception:
            print(f"WARNING: could not interpret omit spec {o!r}, ignoring", file=sys.stderr)
    if omits:
        tone_offsets = [t for i, t in enumerate(tone_offsets) if i not in omits]

    # adds: extra scale-degree tones (strings like notes' sd, e.g. "6", "b6", "9")
    for a in chord.get("adds", []) or []:
        try:
            add_idx, add_acc = parse_sd(str(a))
            semi = degree_semitones(add_idx, scale_name) + add_acc - degree_semitones(root_degree_idx, scale_name)
            tone_offsets.append(semi)
        except Exception:
            print(f"WARNING: could not interpret add spec {a!r}, ignoring", file=sys.stderr)

    # alterations: list of dicts, shape not fully documented upstream; handle the
    # common {"chordTone": n, "semitones": s} / {"degree": n, "alteration": s} shapes
    # defensively, otherwise warn and skip.
    for alt in chord.get("alterations", []) or []:
        applied = False
        if isinstance(alt, dict):
            stack_i = alt.get("chordTone", alt.get("degree"))
            semis = alt.get("semitones", alt.get("alteration"))
            if stack_i is not None and semis is not None:
                try:
                    stack_i = _ordinal_to_stack_index(stack_i)
                    if 0 <= stack_i < len(tone_offsets):
                        tone_offsets[stack_i] += int(semis)
                        applied = True
                except Exception:
                    pass
        if not applied:
            print(f"WARNING: could not interpret alteration spec {alt!r}, ignoring", file=sys.stderr)

    applied_target = chord.get("applied", 0)
    if applied_target:
        print(f"WARNING: chord has 'applied'={applied_target} (secondary function); "
              f"rendering as a plain diatonic/borrowed chord on the written root "
              f"(secondary-dominant tonicization not modeled)", file=sys.stderr)

    # inversion: move the bottom `inversion` tones up an octave
    inv = chord.get("inversion", 0) or 0
    tone_offsets = sorted(tone_offsets)
    for _ in range(inv):
        if len(tone_offsets) > 1:
            lowest = tone_offsets.pop(0)
            tone_offsets.append(lowest + 12)
            tone_offsets.sort()

    return root_pc, tone_offsets, scale_name, borrowed


def _ordinal_to_stack_index(spec):
    """Map an omit/alteration position spec (e.g. '3', '5', 3, 5, '7') to an
    index into the [root,3rd,5th,7th,9th,11th,13th] stack (0-indexed)."""
    n = int(spec)
    # positions 1,3,5,7,9,11,13 -> stack index 0,1,2,3,4,5,6
    return (n - 1) // 2


ROMAN_MAJOR = ["I", "ii", "iii", "IV", "V", "vi", "vii"]
ROMAN_MINOR = ["i", "ii", "III", "iv", "v", "VI", "VII"]


def roman_label(chord, main_scale):
    deg_idx, _ = chord["root"] - 1, 0
    is_minor_ish = normalize_scale_name(main_scale) in ("minor", "aeolian", "harmonicminor", "melodicminor", "dorian", "phrygian", "locrian")
    base = (ROMAN_MINOR if is_minor_ish else ROMAN_MAJOR)[deg_idx % 7]
    suffix = {5: "", 7: "7", 9: "9", 11: "11", 13: "13"}.get(chord.get("type", 5), "")
    borrowed = chord.get("borrowed") or ""
    label = base + suffix
    if borrowed:
        label += f" (borrowed:{borrowed})"
    if chord.get("applied", 0):
        label += f" (applied:{chord['applied']})"
    return label


# ---------------------------------------------------------------------------
# Main conversion
# ---------------------------------------------------------------------------
def load_hookpad_json(path):
    with open(path) as f:
        raw = json.load(f)
    if "jsonData" in raw and isinstance(raw["jsonData"], str):
        jd = json.loads(raw["jsonData"])
        name = raw.get("song") or path
    else:
        jd = raw
        name = jd.get("name") or path
    return jd, name


def convert(paths, out_path):
    melody_notes = []   # list of (start_s, end_s, pitch)
    chord_notes = []    # list of (start_s, end_s, pitch)
    bass_notes = []      # list of (start_s, end_s, pitch) -- root of each chord, one
    # octave below the chord voicing. Hookpad sections carry a dedicated "bass" band
    # (see jd['bands'][...]['bass']) that plays chord roots; we render that explicitly
    # rather than relying on the chord voicing's lowest tone, since a real arrangement's
    # bass emphasis on the root is what makes Krumhansl-Schmuckler key detection land on
    # the correct tonic (root-only chord tones can otherwise tie/favor the relative key).
    chord_ground_truth = []
    sections = []

    cursor_beats = 0.0  # running offset (in "global seconds-equivalent beats" isn't
    # meaningful across tempo changes, so we track a running time offset in seconds
    # instead and treat each section's own beat grid independently).
    cursor_seconds = 0.0
    SILENT_BAR_SECONDS_DEFAULT = 2.0  # fallback if a section has no meter/tempo info

    # Tempo map (see TIMING CONTRACT note below): ticks are proportional to
    # beats regardless of tempo, so a global tick counter can be advanced
    # section-by-section (and across the inserted silent bars) in lockstep
    # with cursor_seconds, while emitting one (tick, sec_per_tick) knot per
    # tempo change -- exactly reproducing what tl.beat_to_seconds() computed
    # for the note times above.
    ticks_per_beat = MIDI_RESOLUTION
    tempo_scales = []  # list of (tick, sec_per_tick)
    cursor_ticks = 0.0

    def _add_scale(tick, sec_per_tick):
        tick = int(round(tick))
        if tempo_scales and tempo_scales[-1][0] == tick:
            tempo_scales[-1] = (tick, sec_per_tick)
        else:
            tempo_scales.append((tick, sec_per_tick))

    for path in paths:
        jd, name = load_hookpad_json(path)

        tempos = jd.get("tempos") or [{"beat": 1, "bpm": 120}]
        meters = jd.get("meters") or [{"beat": 1, "numBeats": 4, "beatUnit": 1}]
        keys = jd.get("keys") or [{"beat": 1, "tonic": "C", "scale": "major"}]
        notes = jd.get("notes") or []
        chords = jd.get("chords") or []
        end_beat = jd.get("endBeat") or (max(
            [n["beat"] + n["duration"] for n in notes] +
            [c["beat"] + c["duration"] for c in chords] + [1]
        ))

        tl = Timeline(tempos)
        section_duration_s = tl.total_seconds(end_beat)
        section_start_s = cursor_seconds

        # Emit one tempo-map knot per tempo change in this section (TIMING
        # CONTRACT: this is what makes get_beats()/get_downbeats() agree with
        # the note times placed via tl.beat_to_seconds() below, instead of
        # the old code's single flat tempo for the whole file).
        for seg in tl.tempos:
            seg_tick = cursor_ticks + (seg["beat"] - 1) * ticks_per_beat
            sec_per_tick = (60.0 / seg["bpm"]) / ticks_per_beat
            _add_scale(seg_tick, sec_per_tick)

        # --- melody ---
        n_rendered = 0
        for n in notes:
            if n.get("isRest"):
                continue
            deg_idx, accidental = parse_sd(n["sd"])
            tonic_str, scale_name = key_at_beat(keys, n["beat"])
            tonic_pc = TONIC_PC.get(tonic_str, 0)
            semi = degree_semitones(deg_idx, scale_name) + accidental
            octave = n.get("octave", 0) or 0
            pitch = 60 + tonic_pc + semi + 12 * octave
            start_s = section_start_s + tl.beat_to_seconds(n["beat"])
            end_s = section_start_s + tl.beat_to_seconds(n["beat"] + n["duration"])
            melody_notes.append((start_s, end_s, pitch))
            n_rendered += 1

        # --- chords ---
        for c in chords:
            if c.get("isRest"):
                continue
            tonic_str, scale_name = key_at_beat(keys, c["beat"])
            tonic_pc = TONIC_PC.get(tonic_str, 0)
            root_pc, tone_offsets, used_scale, borrowed = build_chord_pitch_classes(
                c, tonic_pc, scale_name, keys)
            start_s = section_start_s + tl.beat_to_seconds(c["beat"])
            end_s = section_start_s + tl.beat_to_seconds(c["beat"] + c["duration"])
            base_pitch = 48 + root_pc  # chord register below melody
            for off in tone_offsets:
                chord_notes.append((start_s, end_s, base_pitch + off))
            bass_notes.append((start_s, end_s, 36 + root_pc))
            chord_ground_truth.append({
                "section": name,
                "beat": c["beat"],
                "roman": roman_label(c, scale_name),
                "type": c.get("type"),
                "root_degree": c["root"],
                "borrowed": borrowed,
                "applied": c.get("applied", 0),
                "start_s": round(start_s, 3),
                "end_s": round(end_s, 3),
            })

        sections.append({
            "name": name,
            "file": path,
            "start_beat_global_s": round(section_start_s, 3),
            "end_beat_global_s": round(section_start_s + section_duration_s, 3),
            "local_end_beat": end_beat,
            "n_melody_notes": n_rendered,
            "tempo_bpm": tempos[0]["bpm"],
        })

        # advance cursor: section duration + one empty bar of silence
        numbeats = meters[0].get("numBeats", 4)
        bpm = tl.tempos[-1]["bpm"]
        bar_seconds = numbeats * (60.0 / bpm)
        cursor_seconds = section_start_s + section_duration_s + bar_seconds
        # ticks are proportional to beats at the section's final tempo (no
        # new tempo knot needed for the silent bar -- it continues at bpm)
        cursor_ticks += (end_beat - 1) * ticks_per_beat + numbeats * ticks_per_beat

    # --- build the MIDI file ---
    # TIMING CONTRACT (see scripts/sheetsage_to_midi.py's docstring for the
    # full rationale): the tempo map written into the file must reproduce the
    # same beat grid the note onsets were placed on. The original code wrote
    # only the first section's tempo (`initial_tempo=_first_tempo(paths[0])`)
    # for the whole file, so any tempo change -- within a section, or between
    # sections -- silently desynced get_beats() from where notes actually
    # were, corrupting grid-relative metrics such as syncopation_index for
    # every song with a tempo change after bar 1. `tempo_scales` above was
    # built to exactly match the (tick, sec_per_tick) knots implied by each
    # section's Timeline, so install it directly via pretty_midi's private
    # `_tick_scales` (its only multi-tempo-map hook) instead of the
    # single-BPM constructor argument.
    pm = pretty_midi.PrettyMIDI(resolution=MIDI_RESOLUTION)
    if not tempo_scales:
        tempo_scales = [(0, (60.0 / 120.0) / ticks_per_beat)]
    if tempo_scales[0][0] != 0:
        tempo_scales.insert(0, (0, tempo_scales[0][1]))
    pm._tick_scales = tempo_scales
    max_time = max([e for _, e, _ in melody_notes + chord_notes + bass_notes] + [0.0])
    _, last_spt = tempo_scales[-1]
    overshoot_ticks = int((max(0.0, max_time) / last_spt)) + 4 * MIDI_RESOLUTION
    end_tick = max(int(cursor_ticks) + overshoot_ticks, tempo_scales[-1][0] + 1)
    pm._update_tick_to_time(end_tick)

    melody_inst = pretty_midi.Instrument(program=53, name="melody")  # voice-ish lead
    for start_s, end_s, pitch in melody_notes:
        if end_s <= start_s:
            end_s = start_s + 0.05
        melody_inst.notes.append(pretty_midi.Note(
            velocity=100, pitch=int(pitch), start=start_s, end=end_s))

    chord_inst = pretty_midi.Instrument(program=0, name="chords")
    for start_s, end_s, pitch in chord_notes:
        if end_s <= start_s:
            end_s = start_s + 0.05
        chord_inst.notes.append(pretty_midi.Note(
            velocity=70, pitch=int(pitch), start=start_s, end=end_s))

    bass_inst = pretty_midi.Instrument(program=33, name="bass")
    for start_s, end_s, pitch in bass_notes:
        if end_s <= start_s:
            end_s = start_s + 0.05
        bass_inst.notes.append(pretty_midi.Note(
            velocity=90, pitch=int(pitch), start=start_s, end=end_s))

    pm.instruments.append(bass_inst)    # lowest mean pitch
    pm.instruments.append(chord_inst)   # chords (mid, lower mean pitch than melody)
    pm.instruments.append(melody_inst)  # melody last (usually highest mean pitch)

    pm.write(out_path)

    with open(out_path + ".chords.json", "w") as f:
        json.dump(chord_ground_truth, f, indent=2)

    with open(out_path + ".sections.json", "w") as f:
        json.dump(sections, f, indent=2)

    return pm, sections, chord_ground_truth


def _first_tempo(path):
    try:
        jd, _ = load_hookpad_json(path)
        return jd.get("tempos", [{"bpm": 120}])[0]["bpm"]
    except Exception:
        return 120


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sections", nargs="+", help="Hookpad JSON section files (raw API response or unwrapped)")
    ap.add_argument("--out", required=True, help="Output MIDI path")
    args = ap.parse_args()

    pm, sections, chords = convert(args.sections, args.out)
    mel = next(i for i in pm.instruments if i.name == "melody")
    ch = next(i for i in pm.instruments if i.name == "chords")
    print(f"Wrote {args.out}")
    print(f"  melody notes: {len(mel.notes)}")
    print(f"  chord notes:  {len(ch.notes)}")
    print(f"  sections:     {len(sections)}  -> {args.out}.sections.json")
    print(f"  chord ground truth -> {args.out}.chords.json")


if __name__ == "__main__":
    main()
