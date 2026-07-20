#!/usr/bin/env python3
"""
sheetsage_to_midi.py — Convert entries from the SheetSage/HookTheory research
dataset (chrisdonahue/sheetsage-data, "Hooktheory.json", CC BY-NC-SA 3.0,
Donahue, Thickstun & Liang, "Melody transcription via generative pre-training",
ISMIR 2022) into MIDI files consumable by scripts/hitmetrics.py.

This is a SEPARATE converter from scripts/hookpad_to_midi.py: the SheetSage
dataset schema differs from the live Hookpad JSON schema in several ways and
does not cleanly reuse that converter's internals:
  - melody notes are given as absolute {onset, offset, octave, pitch_class}
    (seconds, not beats; pitch class 0-11 not scale-degree-relative-to-key)
  - chords are given as {onset, offset, root_pitch_class, root_position_intervals,
    inversion} (also absolute pitch class + explicit interval stack, not
    scale-degree/roman-numeral-ish "type"/"borrowed"/"adds"/"omits")
  - timing is anchored via a per-song beat->seconds alignment array
    (annotations['keys']/['melody']/['harmony'] use onset/offset in BEATS;
    alignment.refined.{beats,times} maps integer beat -> real seconds; we
    linearly interpolate between the surrounding integer beats for
    fractional onsets)
  - there is no explicit tempo/meter-change list to drive a Timeline the way
    hookpad_to_midi.py does; refined alignment already encodes tempo
    (including rubato) implicitly via the beat->time mapping.

scripts/hookpad_to_midi.py is NOT modified by this file.

Usage:
    python scripts/sheetsage_to_midi.py Hooktheory.json --ids id1 id2 ... --out-dir midis/
    python scripts/sheetsage_to_midi.py Hooktheory.json --ids-file selected_songs.json --out-dir midis/

--ids-file accepts either a JSON list of raw HookTheory ID strings, or a JSON
list of objects each containing an "id" key (as produced by the Billboard
matching step for this task).
"""

import argparse
import json
import os
import sys

import pretty_midi

CHORD_TONE_MIN = 3  # root position_intervals list always has len>=2 (triad+)


def load_dataset(path):
    with open(path) as f:
        return json.load(f)


def make_beat_to_seconds(entry):
    """Build an interpolating beat->seconds function from the refined
    alignment. Falls back to the user alignment's 2-point line if refined
    is absent, and to a flat 120bpm assumption if neither is present."""
    align = entry.get("alignment") or {}
    refined = align.get("refined")
    if refined and refined.get("beats") and refined.get("times"):
        beats = refined["beats"]
        times = refined["times"]

        def f(b):
            if b <= beats[0]:
                # extrapolate backwards using first segment's slope
                if len(beats) > 1:
                    slope = (times[1] - times[0]) / (beats[1] - beats[0])
                    return times[0] + (b - beats[0]) * slope
                return times[0]
            if b >= beats[-1]:
                if len(beats) > 1:
                    slope = (times[-1] - times[-2]) / (beats[-1] - beats[-2])
                    return times[-1] + (b - beats[-1]) * slope
                return times[-1]
            # binary search / linear scan (beat lists are short, per-song)
            lo = 0
            hi = len(beats) - 1
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if beats[mid] <= b:
                    lo = mid
                else:
                    hi = mid
            b0, b1 = beats[lo], beats[hi]
            t0, t1 = times[lo], times[hi]
            if b1 == b0:
                return t0
            frac = (b - b0) / (b1 - b0)
            return t0 + frac * (t1 - t0)

        return f

    user = align.get("user")
    if user and len(user.get("beats", [])) >= 2:
        b0, b1 = user["beats"][0], user["beats"][1]
        t0, t1 = user["times"][0], user["times"][1]
        slope = (t1 - t0) / (b1 - b0) if b1 != b0 else 0.5

        def f(b):
            return t0 + (b - b0) * slope

        return f

    def f(b):
        return b * 0.5  # 120bpm fallback

    return f


def build_chord_tones(root_pc, intervals, inversion):
    """root_position_intervals is a list of successive semitone gaps
    (e.g. [4,3] = major triad root-3rd-5th). Build absolute offsets from
    root, then apply inversion by moving the bottom `inversion` tones up an
    octave (same convention as hookpad_to_midi.py's chord inversion)."""
    offsets = [0]
    acc = 0
    for gap in intervals:
        acc += gap
        offsets.append(acc)
    offsets = sorted(offsets)
    for _ in range(inversion or 0):
        if len(offsets) > 1:
            lowest = offsets.pop(0)
            offsets.append(lowest + 12)
            offsets.sort()
    return [root_pc + o for o in offsets]


def convert_entry(entry_id, entry, out_path):
    ann = entry.get("annotations") or {}
    melody = ann.get("melody") or []
    harmony = ann.get("harmony") or []
    if not melody:
        raise ValueError(f"{entry_id}: no melody annotations")

    b2s = make_beat_to_seconds(entry)

    melody_notes = []  # (start_s, end_s, pitch)
    for n in melody:
        pitch = 60 + n["pitch_class"] + 12 * n.get("octave", 0)
        start_s = b2s(n["onset"])
        end_s = b2s(n["offset"])
        melody_notes.append((start_s, end_s, pitch))

    chord_notes = []
    bass_notes = []
    for c in harmony:
        tones = build_chord_tones(
            c["root_pitch_class"], c.get("root_position_intervals", [4, 3]),
            c.get("inversion", 0))
        start_s = b2s(c["onset"])
        end_s = b2s(c["offset"])
        base_pitch = 48
        for off in tones:
            chord_notes.append((start_s, end_s, base_pitch + off))
        bass_notes.append((start_s, end_s, 36 + c["root_pitch_class"]))

    pm = pretty_midi.PrettyMIDI(initial_tempo=120)

    melody_inst = pretty_midi.Instrument(program=53, name="melody")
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

    pm.instruments.append(bass_inst)
    pm.instruments.append(chord_inst)
    pm.instruments.append(melody_inst)  # last = usually highest mean pitch

    pm.write(out_path)
    return len(melody_notes), len(chord_notes)


def resolve_ids(args):
    if args.ids:
        return list(args.ids)
    if args.ids_file:
        with open(args.ids_file) as f:
            data = json.load(f)
        ids = []
        for item in data:
            if isinstance(item, str):
                ids.append(item)
            elif isinstance(item, dict) and "id" in item:
                ids.append(item["id"])
        return ids
    raise SystemExit("Must supply --ids or --ids-file")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", help="Path to Hooktheory.json (decompressed)")
    ap.add_argument("--ids", nargs="*", help="HookTheory IDs to convert")
    ap.add_argument("--ids-file", help="JSON file with a list of IDs or "
                     "objects containing an 'id' key")
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    ids = resolve_ids(args)
    dataset = load_dataset(args.dataset)

    ok, skipped = 0, 0
    for entry_id in ids:
        entry = dataset.get(entry_id)
        if entry is None:
            print(f"  [skip] {entry_id}: not found in dataset", file=sys.stderr)
            skipped += 1
            continue
        artist = entry["hooktheory"]["artist"]
        song = entry["hooktheory"]["song"]
        safe_name = f"{artist}__{song}__{entry_id}".replace("/", "-")
        out_path = os.path.join(args.out_dir, safe_name + ".mid")
        try:
            n_mel, n_chord = convert_entry(entry_id, entry, out_path)
        except Exception as e:
            print(f"  [skip] {entry_id} ({artist} - {song}): {e}", file=sys.stderr)
            skipped += 1
            continue
        print(f"  [ok] {entry_id} ({artist} - {song}): "
              f"{n_mel} melody notes, {n_chord} chord notes -> {out_path}")
        ok += 1

    print(f"\nConverted {ok} songs, skipped {skipped}, -> {args.out_dir}")


if __name__ == "__main__":
    main()
