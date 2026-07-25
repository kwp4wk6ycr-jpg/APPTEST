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

TIMING CONTRACT (added 2026-07-24, see reports/syncopation_investigation.md)
--------------------------------------------------------------------------
The MIDI files this script writes must be *self-consistent*: the tempo map
stored in the file has to describe the same beat grid the note onsets were
placed on. The original version violated that on both axes and it silently
destroyed every grid-relative metric in hitmetrics.py:

  1. It wrote `PrettyMIDI(initial_tempo=120)` -- a flat 120 BPM map -- while
     placing notes at seconds taken from `alignment.refined`, which encodes
     the song's REAL tempo (median 0.56 s/beat across the 2016-2020 corpus,
     range 0.32-1.09 s/beat; only 5.8% of songs are actually near 120 BPM).
     `pretty_midi.get_beats()` therefore reported a beat every 0.5 s no
     matter what the song did, so hitmetrics' 16th-note grid drifted against
     the music and `_syncopation_from_onsets` read essentially random
     metrical weights. It also made `tempo_bpm` a constant 120.0 for all 141
     songs in reports/era2016_2020_persong.json.
  2. It kept the annotation's ABSOLUTE recording times, so an excerpt lifted
     from 80.9 s into "Hello" started at t=80.9 s in the MIDI. Beat 0 then
     did not land on `get_beats()[0]`, so even a correct tempo would have
     had the wrong bar phase -- and `get_end_time()` counted the leading
     silence as song duration, corrupting `duration_s`/`onset_density`.

So: notes are now emitted with beat 0 at t=0, and a real tempo map (one
tempo event per annotated beat, preserving the alignment's rubato) is
written into the file. `get_beats()` then reproduces the annotation's beat
grid to within tick quantization (~2e-5 s), and `get_downbeats()` lands on
real downbeats. The annotated meter is written as a MIDI time signature too.

Known remaining fidelity limit: `alignment.swing` is not modeled -- swung
8ths render straight, because the refined alignment only pins integer beats
and everything between them is linearly interpolated. This does not affect
grid-quantized metrics such as syncopation_index.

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


# ---------------------------------------------------------------------------
# Beat grid / tempo map  (see the TIMING CONTRACT block in the module docstring)
# ---------------------------------------------------------------------------
MIDI_RESOLUTION = 480  # ticks per quarter note; 480 keeps beat-grid quantization
# error around 1e-5 s at pop tempos, well under a 16th note.


def beat_grid(entry):
    """Return (beats, times): the knots `make_beat_to_seconds` interpolates
    between, using the same refined -> user -> 120bpm fallback chain.

    These knots ARE the song's beat grid, and are what the written MIDI tempo
    map must reproduce. Returning them separately (rather than only the
    interpolating closure) is what lets convert_entry() write a tempo map that
    agrees with the note times it places."""
    align = entry.get("alignment") or {}
    refined = align.get("refined")
    if refined and refined.get("beats") and refined.get("times") \
            and len(refined["beats"]) > 1:
        return list(refined["beats"]), list(refined["times"])

    user = align.get("user")
    if user and len(user.get("beats", [])) >= 2:
        b0, b1 = user["beats"][0], user["beats"][1]
        t0, t1 = user["times"][0], user["times"][1]
        slope = (t1 - t0) / (b1 - b0) if b1 != b0 else 0.5
        # synthesize a 2-knot straight line; the caller extrapolates past it
        return [b0, b1], [t0, t0 + (b1 - b0) * slope]

    return [0, 1], [0.0, 0.5]  # 120bpm fallback


def annotated_meter(entry):
    """(beats_per_bar, beat_unit) of the song's first meter annotation.
    Every song in the 2016-2020 selection is 4/4, but do not assume it."""
    meters = ((entry.get("annotations") or {}).get("meters")) or []
    if meters:
        m = meters[0]
        bpb = int(m.get("beats_per_bar", 4) or 4)
        unit = int(m.get("beat_unit", 4) or 4)
        if bpb > 0 and unit > 0:
            return bpb, unit
    return 4, 4


def apply_tempo_map(pm, beats, times, beat_unit, max_time):
    """Install a tempo map on `pm` that reproduces the (beats, times) grid.

    pretty_midi has no public API for a multi-tempo file, so this writes
    `_tick_scales` (the list of (tick, seconds-per-tick) pairs that both
    `write()` and `get_beats()` read) directly and rebuilds the tick<->time
    table. `times` must already be shifted so times[0] == 0.

    One tempo event is emitted per annotated beat interval, which preserves
    the alignment's rubato instead of flattening it to a single average BPM.
    The final tempo is extended past the last knot so notes/offsets that
    extrapolate beyond the annotated region still map to sane ticks."""
    res = pm.resolution
    # A MIDI tick count is per QUARTER note; an annotation "beat" is a
    # `beat_unit` note, i.e. 4/beat_unit quarter notes long.
    ticks_per_beat = res * 4.0 / beat_unit

    scales = []
    for i in range(len(beats) - 1):
        span_beats = beats[i + 1] - beats[i]
        span_secs = times[i + 1] - times[i]
        if span_beats <= 0 or span_secs <= 0:
            continue  # non-monotonic knot pair; the previous tempo carries on
        tick = int(round((beats[i] - beats[0]) * ticks_per_beat))
        sec_per_tick = (span_secs / span_beats) / ticks_per_beat
        if scales and scales[-1][0] == tick:
            scales[-1] = (tick, sec_per_tick)
        else:
            scales.append((tick, sec_per_tick))
    if not scales:
        scales = [(0, (60.0 / 120.0) / res)]
    if scales[0][0] != 0:
        scales.insert(0, (0, scales[0][1]))

    pm._tick_scales = scales
    _, last_scale = scales[-1]
    end_knot_tick = int(round((beats[-1] - beats[0]) * ticks_per_beat))
    overshoot_s = max(0.0, max_time - times[-1])
    end_tick = end_knot_tick + int(overshoot_s / last_scale) + 4 * res
    pm._update_tick_to_time(int(max(end_tick, scales[-1][0] + 1)))
    return scales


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
    grid_beats, grid_times = beat_grid(entry)
    beats_per_bar, beat_unit = annotated_meter(entry)

    # If anything is annotated before the grid's first beat it would land at a
    # negative time, which MIDI cannot represent. Extend the grid backwards by
    # whole BARS (never a partial bar -- that would rotate the bar phase and
    # reintroduce exactly the downbeat-misalignment this converter exists to
    # avoid) until it covers the earliest annotated onset.
    first_onset_beat = min([n["onset"] for n in melody]
                           + [c["onset"] for c in harmony] + [grid_beats[0]])
    while grid_beats[0] > first_onset_beat:
        step = beats_per_bar
        prev_b, prev_t = grid_beats[0], grid_times[0]
        spb = ((grid_times[1] - prev_t) / (grid_beats[1] - prev_b)
               if len(grid_beats) > 1 else 0.5)
        grid_beats.insert(0, prev_b - step)
        grid_times.insert(0, prev_t - step * spb)

    # Time origin: put the grid's first beat at t=0 so the MIDI's bar phase,
    # get_beats()[0] and get_end_time() all refer to the excerpt itself rather
    # than to its offset inside the original recording.
    t_origin = grid_times[0]

    melody_notes = []  # (start_s, end_s, pitch)
    for n in melody:
        pitch = 60 + n["pitch_class"] + 12 * n.get("octave", 0)
        start_s = b2s(n["onset"]) - t_origin
        end_s = b2s(n["offset"]) - t_origin
        melody_notes.append((start_s, end_s, pitch))

    chord_notes = []
    bass_notes = []
    for c in harmony:
        tones = build_chord_tones(
            c["root_pitch_class"], c.get("root_position_intervals", [4, 3]),
            c.get("inversion", 0))
        start_s = b2s(c["onset"]) - t_origin
        end_s = b2s(c["offset"]) - t_origin
        base_pitch = 48
        for off in tones:
            chord_notes.append((start_s, end_s, base_pitch + off))
        bass_notes.append((start_s, end_s, 36 + c["root_pitch_class"]))

    all_notes = melody_notes + chord_notes + bass_notes
    # Clamp any residual float fuzz below zero (grid extension above guarantees
    # this is at most a rounding epsilon, not a real negative onset).
    melody_notes = [(max(s, 0.0), max(e, 0.0), p) for s, e, p in melody_notes]
    chord_notes = [(max(s, 0.0), max(e, 0.0), p) for s, e, p in chord_notes]
    bass_notes = [(max(s, 0.0), max(e, 0.0), p) for s, e, p in bass_notes]

    pm = pretty_midi.PrettyMIDI(initial_tempo=120, resolution=MIDI_RESOLUTION)
    pm.time_signature_changes = [
        pretty_midi.TimeSignature(beats_per_bar, beat_unit, 0.0)]
    max_time = max([e for _, e, _ in all_notes] + [0.0])
    apply_tempo_map(pm, grid_beats, [t - t_origin for t in grid_times],
                    beat_unit, max_time)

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
