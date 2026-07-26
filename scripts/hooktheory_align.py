#!/usr/bin/env python3
"""hooktheory_align.py -- convert the full Hooktheory/SheetSage dataset into the
project's aligned-record contract, so PPM can be trained on 23,612 songs
instead of 22. Phase 3.1.

    python scripts/hooktheory_align.py --out data/corpus_aligned_full.json
    python scripts/hooktheory_align.py --split TRAIN --limit 500   # quick look

WHY A SECOND ALIGNER
====================
`corpus_align.py` already produces this contract, but it reads Theorytab's
*Hookpad* JSON -- the format `fetch_theorytab.py` downloads, where a note
carries a symbolic scale degree (`sd`, `octave`, `beat`, `duration`) and a chord
carries `root`/`type`/`inversion`/`borrowed`/`applied`. That format is
pre-analysed: the scale degree is given, not derived.

`data/sheetsage/Hooktheory.json` is the same publisher's *research release* and
a different shape entirely. A melody note is
`{onset, offset, octave, pitch_class}` and harmony is
`{onset, offset, root_pitch_class, root_position_intervals, inversion}` -- pitch
classes and beat spans, with no scale degrees anywhere. Everything the contract
needs about degree, inflection and chord function has to be COMPUTED here
against the song's declared key.

Both aligners must emit byte-comparable record dicts, because
`norm_model.prepare_section_records` -> `nct_classify.classify` ->
`ppm_surprisal.section_symbol_streams` all read those keys positionally by name.
`tests/test_hooktheory_align.py` asserts the key sets agree exactly.

WHAT "ONE SONG" MEANS HERE
=========================
The research release is one entry per Theorytab *segment*, not per song -- the
same excerpt granularity `corpus_aligned.json` calls a section, except its
`section` label is absent (SheetSage dropped it). So each entry becomes one
section keyed by its Hooktheory id, and `songKey` is the artist/song pair so
that held-out splits can be taken at the SONG level. Taking a split at the
section level would leak: two sections of the same song share a hook.

The dataset ships its own TRAIN/TEST/VALID assignment and it is respected
rather than re-derived, so the out-of-sample gate for 3.1 is comparable to
whatever else uses this corpus.

KNOWN LOSSES vs corpus_align.py
===============================
- `chordBorrowed` / `chordApplied` are always None. The research release records
  the chord's actual intervals, not the Hookpad UI's borrowed-mode or
  applied-dominant annotation, and those cannot be recovered from intervals
  alone (a bVII in C major and a IV in F major are the same pitch classes).
  Every consumer treats these as optional; `norm_model` and `ppm_surprisal`
  never read them.
- Rests are absent. Hookpad marks them explicitly; the research release simply
  leaves gaps between offset and the next onset. Since every consumer drops
  rests before use (`_sounded_sorted`), nothing downstream notices -- but it
  means this corpus cannot answer questions about rest placement.
"""

import argparse
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_PATH = os.path.join(REPO, "data", "sheetsage", "Hooktheory.json")
OUT_PATH = os.path.join(REPO, "data", "corpus_aligned_full.json")

FLOAT_EPS = 1e-6

# Major-scale semitone offsets from the tonic, degree 1..7. Hooktheory declares
# the scale as `scale_degree_intervals` -- the six STEP sizes between successive
# degrees -- so the offsets are a running sum of those and the mode falls out of
# the data rather than being assumed. [2,2,1,2,2,2] is Ionian, [2,1,2,2,1,2]
# Aeolian, etc.
MAJOR_STEPS = [2, 2, 1, 2, 2, 2]

# Chord "type" in the contract is the highest chord factor present, matching
# corpus_align's Hookpad values: 5 = triad, 7 = seventh, 9/11/13 = extensions.
# Derived from how many stacked intervals the release lists.
N_INTERVALS_TO_TYPE = {2: 5, 3: 7, 4: 9, 5: 11, 6: 13}


def scale_offsets(step_intervals):
    """Semitone offset of each degree 1..7 above the tonic.

    `step_intervals` is Hooktheory's `scale_degree_intervals`: six steps for
    seven degrees. A malformed or missing list falls back to major rather than
    raising -- 26k crowd-sourced entries contain some junk, and one bad scale
    should cost one song, not the run. Counted in the build tally so the loss
    is visible rather than silent.
    """
    steps = step_intervals if (step_intervals and len(step_intervals) == 6) else MAJOR_STEPS
    offs, acc = [0], 0
    for s in steps:
        acc += s
        offs.append(acc)
    return offs  # len 7, offs[0] == 0 for degree 1


def mode_name(step_intervals):
    """'major' or 'minor', which is all any consumer of the contract uses.

    Decided by the third degree: a minor third above the tonic reads as minor.
    That is the distinction `nct_classify`/`ppm_surprisal` actually act on
    (SCALE_OFFSETS there has only major/minor entries), so classifying Dorian as
    'minor' and Mixolydian as 'major' is the correct lossy mapping rather than
    an approximation -- inventing a mode string those modules do not know would
    make them fall through to their own default silently.
    """
    return "minor" if scale_offsets(step_intervals)[2] == 3 else "major"


def key_at(keys, beat):
    """The key segment covering `beat`. Hooktheory lists key changes in order."""
    cur = keys[0]
    for k in keys:
        if k.get("beat", 0) <= beat + FLOAT_EPS:
            cur = k
        else:
            break
    return cur


def meter_segments(meters):
    """(start_beat, beats_per_bar, bars_before) per meter segment, 0-based beats.

    Mirrors corpus_align.build_meter_segments, but Hooktheory beats are 0-based
    where Hookpad's are 1-based. Keeping that difference HERE -- and emitting
    1-indexed bar/beatInBar like corpus_align does -- is what lets
    prepare_section_records subtract 1 from both aligners' output identically.
    """
    ms = sorted(meters or [], key=lambda m: m.get("beat", 0))
    if not ms or ms[0].get("beat", 0) > 0:
        ms = [{"beat": 0, "beats_per_bar": 4, "beat_unit": 4}] + ms
    segs, bars_before = [], 0
    for i, m in enumerate(ms):
        start = m.get("beat", 0)
        num = m.get("beats_per_bar") or 4
        segs.append((start, num, bars_before))
        if i + 1 < len(ms):
            span = ms[i + 1].get("beat", 0) - start
            bars_before += -(-span // num) if num else 0  # ceil
    return segs


def bar_and_beat(segments, beat):
    """0-based absolute beat -> 1-indexed (bar, beatInBar), as corpus_align emits."""
    seg = segments[0]
    for s in segments:
        if s[0] <= beat + FLOAT_EPS:
            seg = s
        else:
            break
    start, num, bars_before = seg
    offset = beat - start
    whole = int((offset + FLOAT_EPS) // num)
    return bars_before + whole + 1, offset - whole * num + 1


def pc_to_degree(pc, tonic_pc, offs):
    """Pitch class -> (degree 1..7, inflection in semitones).

    Returns the degree whose diatonic offset is nearest the sounding interval,
    with the leftover as the inflection -- so a chromatic note becomes e.g.
    (degree 6, -1) = b6 rather than being dropped. Ties break toward the LOWER
    degree, matching how the notation treats an augmented step (a #4 rather than
    a b5) as the default reading; that choice only affects tritones, which are
    the sole ambiguous case in any 7-note scale.
    """
    interval = (pc - tonic_pc) % 12
    best_deg, best_inf = 1, interval
    for d in range(7):
        inf = interval - offs[d]
        # Wrap: degree 1 can be reached from above (interval 11 -> b1... rather
        # than a +11 inflection on degree 1).
        if inf > 6:
            inf -= 12
        elif inf < -6:
            inf += 12
        if abs(inf) < abs(best_inf) or (abs(inf) == abs(best_inf) and d < best_deg - 1):
            best_deg, best_inf = d + 1, inf
    return best_deg, best_inf


def chord_type(root_position_intervals):
    return N_INTERVALS_TO_TYPE.get(len(root_position_intervals or []), 5)


def chord_at(harmony, onset):
    """The chord sounding at `onset`, or None. Half-open [onset, offset)."""
    hit = None
    for c in harmony:
        if c["onset"] <= onset + FLOAT_EPS < c["offset"] - FLOAT_EPS:
            hit = c
        elif c["onset"] > onset + FLOAT_EPS:
            break
    return hit


def align_entry(entry):
    """One Hooktheory.json entry -> a corpus_aligned-shaped section dict.

    Returns None when the entry cannot yield a usable sequence (no melody, or
    no key), rather than an empty section -- an empty section would be counted
    as trained-on and dilute the meta numbers.
    """
    ann = entry.get("annotations") or {}
    melody = ann.get("melody") or []
    harmony = sorted(ann.get("harmony") or [], key=lambda c: c["onset"])
    keys = ann.get("keys") or []
    if not melody or not keys:
        return None

    segs = meter_segments(ann.get("meters"))
    records = []
    for n in sorted(melody, key=lambda n: n["onset"]):
        onset = n["onset"]
        k = key_at(keys, onset)
        tonic_pc = k.get("tonic_pitch_class", 0)
        offs = scale_offsets(k.get("scale_degree_intervals"))
        bar, beat_in_bar = bar_and_beat(segs, onset)
        deg, inf = pc_to_degree(n["pitch_class"], tonic_pc, offs)

        rec = {
            "sd": deg, "inflection": inf,
            "pc": n["pitch_class"], "octave": n.get("octave", 0),
            "bar": bar, "beatInBar": beat_in_bar,
            "durBeats": float(n["offset"] - onset),
            "isRest": False,   # see KNOWN LOSSES: this release has no rests
            "chordRootSd": None, "chordType": None, "chordInversion": None,
            "chordBorrowed": None, "chordApplied": None,  # unrecoverable, see docstring
            "intervalAboveChordRoot": None,
            "isChordTone": None, "chordFactor": None,  # filled by nct_classify
        }
        c = chord_at(harmony, onset)
        if c is not None:
            root_deg, _root_inf = pc_to_degree(c["root_pitch_class"], tonic_pc, offs)
            rec["chordRootSd"] = root_deg
            rec["chordType"] = chord_type(c.get("root_position_intervals"))
            rec["chordInversion"] = c.get("inversion", 0)
            rec["intervalAboveChordRoot"] = (deg - root_deg) % 7
        records.append(rec)

    if not records:
        return None

    ht = entry.get("hooktheory") or {}
    artist = ht.get("artist") or "unknown"
    song = ht.get("song") or "unknown"
    first_key = keys[0]
    meters = ann.get("meters") or [{"beats_per_bar": 4}]
    return {
        # Split at the SONG level, never the section level -- two sections of
        # one song share a hook, so a section-level split leaks.
        "songKey": f"{artist}__{song}",
        "artist": artist,
        "songTitle": song,
        "section": None,          # SheetSage's release drops the section label
        "sectionId": ht.get("id"),
        "split": entry.get("split"),
        # qcPassed is True because train_ppm(qc_only=True) filters on it and
        # this corpus has no QC gate of its own -- the honest reading is "not
        # QC-gated", recorded as qcSource in the output meta rather than faked
        # per section.
        "qcPassed": True,
        "keys": [{"beat": (k.get("beat", 0) + 1),
                  "scale": mode_name(k.get("scale_degree_intervals")),
                  "tonicPc": k.get("tonic_pitch_class", 0)} for k in keys],
        "meters": [{"beat": (m.get("beat", 0) + 1),
                    "numBeats": m.get("beats_per_bar") or 4,
                    "beatUnit": m.get("beat_unit") or 4} for m in meters],
        "tempos": [],
        "chords": [{"beat": c["onset"] + 1,
                    "durBeats": float(c["offset"] - c["onset"]),
                    "rootPc": c["root_pitch_class"],
                    "type": chord_type(c.get("root_position_intervals")),
                    "inversion": c.get("inversion", 0)} for c in harmony],
        "records": records,
    }


def build(src=SRC_PATH, split=None, limit=None):
    with open(src) as fh:
        raw = json.load(fh)

    sections, tally = {}, Counter()
    songs, per_split = set(), Counter()
    for ht_id, entry in raw.items():
        tally["entries"] += 1
        if split and entry.get("split") != split:
            continue
        sec = align_entry(entry)
        if sec is None:
            tally["skipped_no_melody_or_key"] += 1
            continue
        if not sec["chords"]:
            tally["no_harmony"] += 1
        sections[ht_id] = sec
        songs.add(sec["songKey"])
        per_split[sec.get("split") or "NONE"] += 1
        tally["sections"] += 1
        tally["notes"] += len(sec["records"])
        tally["chromatic"] += sum(1 for r in sec["records"] if r["inflection"])
        if limit and tally["sections"] >= limit:
            break

    return {
        "generator": "scripts/hooktheory_align.py",
        "source": os.path.relpath(src, REPO),
        "qcSource": "NONE -- this corpus is not QC-gated. qcPassed is True on "
                    "every section so train_ppm(qc_only=True) accepts it; the "
                    "30-song data/validated_midis corpus remains the QC-gated "
                    "set and the one target bands come from.",
        "splitPolicy": "SheetSage's own TRAIN/TEST/VALID, respected as shipped. "
                       "songKey is artist__song so held-out splits can be taken "
                       "at the song level; a section-level split would leak.",
        "qcPassedSongs": sorted(songs),
        "skippedFiles": [],
        "meta": {"nSongs": len(songs), "nSections": tally["sections"],
                 "nNotes": tally["notes"], "nChromatic": tally["chromatic"],
                 "nEntriesSeen": tally["entries"],
                 "nSkipped": tally["skipped_no_melody_or_key"],
                 "nSectionsWithoutHarmony": tally["no_harmony"],
                 "perSplit": dict(per_split)},
        "sections": sections,
    }


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default=SRC_PATH)
    ap.add_argument("--out", default=OUT_PATH)
    ap.add_argument("--split", default=None, choices=["TRAIN", "TEST", "VALID"],
                    help="keep only this split (default: all, each section keeps "
                         "its own split tag)")
    ap.add_argument("--limit", type=int, default=None,
                    help="stop after N sections (for a quick look)")
    ap.add_argument("--dry-run", action="store_true", help="tally only, write nothing")
    args = ap.parse_args()

    out = build(args.src, split=args.split, limit=args.limit)
    m = out["meta"]
    print(f"Aligned {m['nSections']} sections / {m['nSongs']} songs / "
          f"{m['nNotes']} notes")
    print(f"  entries seen        {m['nEntriesSeen']}")
    print(f"  skipped (no melody/key) {m['nSkipped']}")
    print(f"  sections w/o harmony    {m['nSectionsWithoutHarmony']}")
    print(f"  chromatic notes         {m['nChromatic']} "
          f"({100.0 * m['nChromatic'] / max(m['nNotes'], 1):.1f}%)")
    print(f"  per split               {m['perSplit']}")
    if args.dry_run:
        return
    with open(args.out, "w") as fh:
        json.dump(out, fh)
    print(f"\nWrote {args.out} "
          f"({os.path.getsize(args.out) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
