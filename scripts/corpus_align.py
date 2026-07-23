#!/usr/bin/env python3
"""
corpus_align.py — Tier-1 corpus alignment (T1 of the v9 theory-analysis plan).

Parses every Theorytab section file in data/theorytab_raw/ (raw Hooktheory
public-API JSON, fetched by scripts/fetch_theorytab.py) and emits one "aligned
record" per melody note event, joining the note to the chord sounding at its
onset.  Output is cached to data/corpus_aligned.json; all downstream v9
modules (nct_classify, norm_model, rhythm_analysis, schema_mine, ...) consume
that cache.

The record schema is the pinned contract from
reports/theory_analysis_design.md ("The pinned aligned-record contract"):

    { sd, inflection,        # diatonic degree 1-7 + chromatic alteration (semitones)
      pc, octave, bar, beatInBar, durBeats, isRest,
      chordRootSd, chordType, chordInversion, chordBorrowed, chordApplied,
      intervalAboveChordRoot,
      isChordTone, chordFactor }   # placeholders (null) — filled by nct_classify.py

Conventions (documented here, relied on by every consumer):

- Rest events ARE emitted (isRest=true) so downstream code sees the full
  rhythmic stream, but their pitch fields (sd/inflection/pc/octave) and all
  chord-join fields are null — Hooktheory stores placeholder sd/octave values
  on rests that carry no musical meaning.
- Chord-at-onset join: the non-rest chord whose [beat, beat+duration)
  interval contains the note's onset (FLOAT_EPS tolerance for the triplet
  grid).  Hooktheory chord events with isRest=true are silence, so notes over
  them — like notes over gaps with no chord event at all — get null chord
  fields.
- intervalAboveChordRoot = (melodyDegree - chordRootDegree) mod 7, i.e. the
  number of diatonic steps above the chord root: 0=root, 2=third, 4=fifth,
  6=seventh, 1=ninth/second, 3=eleventh/fourth, 5=thirteenth/sixth.
- bar / beatInBar are 1-indexed and derived from the section's meter list
  (meters can change mid-section; e.g. dance-the-night Verse switches
  4/4 -> 2/4 at beat 61).  beatInBar can be fractional (offbeats, triplets).
- pc is an absolute pitch class 0-11 (C=0) computed from the key signature
  active at the note's onset (keys can change mid-section; e.g. the
  die-with-a-smile sections modulate F#m -> A).  Scale-offset and tonic
  tables are reused from scripts/hookpad_to_midi.py — single source of truth.
- qcPassed per section: a song passed QC iff a MIDI for it exists in
  data/validated_midis/ (the 22-song hard-pass set; that directory is the
  machine-readable artifact of the "22/30 passed all hard gates" verdict in
  data/qc_report.md).

Verification: run this script directly — it prints real corpus totals and
compares them against independently measured ground truth pinned in
reports/theory_analysis_design.md section 2 (6,724 events / 142 rests /
chromatic tally / borrowed & applied & chord-type tallies) and exits non-zero
on any mismatch.  tests/test_corpus_align.py re-derives the same checks from
the cache.

Usage:
    python3 scripts/corpus_align.py            # writes data/corpus_aligned.json
"""

import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# Reuse the existing, tested sd/scale/key primitives rather than duplicating
# the tables (README rule: one provenance-documented source per constant).
from hookpad_to_midi import (  # noqa: E402
    TONIC_PC,
    key_at_beat,
    parse_sd,
    scale_offsets_for,
)

RAW_DIR = os.path.join(ROOT, "data", "theorytab_raw")
VALIDATED_DIR = os.path.join(ROOT, "data", "validated_midis")
OUT_PATH = os.path.join(ROOT, "data", "corpus_aligned.json")

# Tolerance for beat comparisons.  Hooktheory beats sit on a 1/4-beat grid
# plus exact 1/3 triplet subdivisions; both are represented exactly enough in
# binary floats that 1e-6 cleanly separates neighbouring grid points (minimum
# spacing 1/12 beat ~ 0.083).
FLOAT_EPS = 1e-6

# Ground truth pinned in reports/theory_analysis_design.md section 2
# (independently measured from data/theorytab_raw before this script was
# written).  The script fails if its own totals disagree.
EXPECTED = {
    "total_events": 6724,
    "rests": 142,
    "sounded": 6582,
    "chromatic": {
        "b6": 31, "#7": 8, "#5": 6, "b3": 6, "#3": 6,
        "#1": 3, "b5": 3, "b1": 2, "#4": 1, "#2": 1,
    },
    "borrowed": {
        "major": 33, "minor": 14, "dorian": 9,
        "harmonicMinor": 3, "phrygianDominant": 1,
    },
    "applied5": 30,
    "chord_types": {5: 926, 7: 429, 11: 39, 9: 35, 13: 1},
}


# ---------------------------------------------------------------------------
# Meter map: absolute 1-indexed beat -> (bar, beatInBar), both 1-indexed
# ---------------------------------------------------------------------------
def build_meter_segments(meters):
    """Precompute cumulative bar counts for each meter segment.

    Returns a list of (start_beat, num_beats, bars_before_segment) sorted by
    start_beat.  A segment covers [start_beat, next_start_beat).
    """
    ms = sorted(meters, key=lambda m: m["beat"]) if meters else []
    if not ms or ms[0]["beat"] > 1:
        # Defensive default: Theorytab sections always open with a meter at
        # beat 1 (verified across all 109 files); 4/4 fallback if not.
        ms = [{"beat": 1, "numBeats": 4, "beatUnit": 1}] + ms
    segments = []
    bars_before = 0
    for i, m in enumerate(ms):
        start = m["beat"]
        num = m["numBeats"]
        segments.append((start, num, bars_before))
        if i + 1 < len(ms):
            span = ms[i + 1]["beat"] - start
            # Bars completed inside this segment (partial final bar counts:
            # a meter change mid-bar starts a new bar, as in Hookpad).
            bars_before += -(-span // num)  # ceil division on the beat span
    return segments


def bar_and_beat(segments, beat):
    """Map an absolute 1-indexed beat to 1-indexed (bar, beatInBar)."""
    seg = segments[0]
    for s in segments:
        if s[0] <= beat + FLOAT_EPS:
            seg = s
        else:
            break
    start, num, bars_before = seg
    offset = beat - start
    bar = bars_before + int((offset + FLOAT_EPS) // num) + 1
    beat_in_bar = offset - int((offset + FLOAT_EPS) // num) * num + 1
    return bar, beat_in_bar


# ---------------------------------------------------------------------------
# Alignment
# ---------------------------------------------------------------------------
def chord_at_onset(chords, onset):
    """Return the non-rest chord sounding at `onset`, or None.

    Chords in a Theorytab section are non-overlapping; we take the last
    chord whose [beat, beat+duration) interval contains the onset.
    """
    hit = None
    for c in chords:
        if c.get("isRest"):
            continue
        if c["beat"] - FLOAT_EPS <= onset < c["beat"] + c["duration"] - FLOAT_EPS:
            hit = c
    return hit


def normalize_borrowed(value):
    """Hooktheory encodes 'not borrowed' as '' or null; unify to None."""
    return value if value else None


def align_section(inner):
    """Yield one aligned record per note event of a parsed jsonData dict."""
    keys = inner.get("keys") or [{"beat": 1, "scale": "major", "tonic": "C"}]
    segments = build_meter_segments(inner.get("meters") or [])
    chords = sorted(inner.get("chords") or [], key=lambda c: c["beat"])
    records = []
    for n in sorted(inner.get("notes") or [], key=lambda n: n["beat"]):
        onset = n["beat"]
        bar, beat_in_bar = bar_and_beat(segments, onset)
        rec = {
            "sd": None, "inflection": None, "pc": None, "octave": None,
            "bar": bar, "beatInBar": beat_in_bar,
            "durBeats": n["duration"], "isRest": bool(n.get("isRest")),
            "chordRootSd": None, "chordType": None, "chordInversion": None,
            "chordBorrowed": None, "chordApplied": None,
            "intervalAboveChordRoot": None,
            "isChordTone": None, "chordFactor": None,  # filled by nct_classify
        }
        if not rec["isRest"]:
            degree_idx, accidental = parse_sd(str(n["sd"]))
            tonic, scale = key_at_beat(keys, onset)
            offs = scale_offsets_for(scale)
            rec["sd"] = degree_idx + 1
            rec["inflection"] = accidental
            rec["pc"] = (TONIC_PC[tonic] + offs[degree_idx % 7] + accidental) % 12
            rec["octave"] = n["octave"]
            chord = chord_at_onset(chords, onset)
            if chord is not None:
                rec["chordRootSd"] = chord["root"]
                rec["chordType"] = chord["type"]
                rec["chordInversion"] = chord["inversion"]
                rec["chordBorrowed"] = normalize_borrowed(chord.get("borrowed"))
                rec["chordApplied"] = chord.get("applied") or 0
                rec["intervalAboveChordRoot"] = (rec["sd"] - chord["root"]) % 7
        records.append(rec)
    return records


def slim_chord(c):
    """Chord event kept in the cache (for chord-level stats downstream)."""
    return {
        "root": c["root"], "beat": c["beat"], "duration": c["duration"],
        "type": c["type"], "inversion": c["inversion"],
        "applied": c.get("applied") or 0,
        "borrowed": normalize_borrowed(c.get("borrowed")),
        "isRest": bool(c.get("isRest")),
    }


def parse_filename(fname):
    """artist__song__Section__ID.json -> (song_key, artist, song, section, id).

    Section IDs may themselves contain '__' (e.g. jDgX__eKNmK), so only the
    first three separators are structural.
    """
    parts = fname[:-len(".json")].split("__")
    artist, song, section = parts[0], parts[1], parts[2]
    section_id = "__".join(parts[3:])
    return f"{artist}__{song}", artist, song, section, section_id


def load_qc_passed_songs():
    """Song keys that passed QC = stems of data/validated_midis/*.mid.

    That directory holds exactly the 22 songs with a HARD PASS verdict in
    data/qc_report.md ("22/30 passed all hard gates"); using the filenames
    avoids re-parsing the human-readable report.
    """
    return {
        f[:-len(".mid")]
        for f in os.listdir(VALIDATED_DIR)
        if f.endswith(".mid")
    }


def build_corpus():
    qc_passed = load_qc_passed_songs()
    sections = {}
    skipped = []
    for path in sorted(glob.glob(os.path.join(RAW_DIR, "*.json"))):
        fname = os.path.basename(path)
        try:
            outer = json.load(open(path))
            inner = json.loads(outer["jsonData"])
            if not isinstance(inner, dict) or "notes" not in inner:
                raise ValueError("jsonData has no notes")
        except Exception as exc:  # bad/missing jsonData: skip, don't crash
            print(f"WARNING: skipping {fname}: {exc}", file=sys.stderr)
            skipped.append((fname, str(exc)))
            continue
        song_key, artist, song, section, section_id = parse_filename(fname)
        key = fname[:-len(".json")]
        sections[key] = {
            "songKey": song_key,
            "artist": artist,
            "songTitle": outer.get("song") or song,
            "section": section,
            "sectionId": section_id,
            "qcPassed": song_key in qc_passed,
            "keys": inner.get("keys"),
            "meters": inner.get("meters"),
            "tempos": inner.get("tempos"),
            "chords": [slim_chord(c) for c in inner.get("chords") or []],
            "records": align_section(inner),
        }
    return sections, skipped, sorted(qc_passed)


# ---------------------------------------------------------------------------
# Verification against pinned ground truth
# ---------------------------------------------------------------------------
def tally(sections):
    from collections import Counter

    t = {
        "total_events": 0, "rests": 0, "sounded": 0,
        "chromatic": Counter(), "borrowed": Counter(),
        "applied5": 0, "chord_types": Counter(),
        "qc_sections": 0, "qc_sounded": 0,
    }
    for sec in sections.values():
        if sec["qcPassed"]:
            t["qc_sections"] += 1
        for r in sec["records"]:
            t["total_events"] += 1
            if r["isRest"]:
                t["rests"] += 1
                continue
            t["sounded"] += 1
            if sec["qcPassed"]:
                t["qc_sounded"] += 1
            if r["inflection"]:
                label = ("#" if r["inflection"] > 0 else "b") * abs(r["inflection"])
                t["chromatic"][f"{label}{r['sd']}"] += 1
        for c in sec["chords"]:
            t["chord_types"][c["type"]] += 1
            if c["borrowed"]:
                t["borrowed"][c["borrowed"]] += 1
            if c["applied"] == 5:
                t["applied5"] += 1
    return t


def verify(t):
    checks = [
        ("total note events", t["total_events"], EXPECTED["total_events"]),
        ("rests", t["rests"], EXPECTED["rests"]),
        ("sounded records", t["sounded"], EXPECTED["sounded"]),
        ("chromatic tally", dict(t["chromatic"]), EXPECTED["chromatic"]),
        ("borrowed tally", dict(t["borrowed"]), EXPECTED["borrowed"]),
        ("applied(=5) chords", t["applied5"], EXPECTED["applied5"]),
        ("chord types", dict(t["chord_types"]), EXPECTED["chord_types"]),
    ]
    ok = True
    for name, got, want in checks:
        match = got == want
        ok &= match
        print(f"  {'PASS' if match else 'FAIL'}  {name}: {got}"
              + ("" if match else f"  (expected {want})"))
    return ok


def main():
    sections, skipped, qc_songs = build_corpus()
    out = {
        "generator": "scripts/corpus_align.py",
        "source": "data/theorytab_raw (Hooktheory Theorytab public API JSON)",
        "qcSource": "data/validated_midis/*.mid stems "
                    "(= HARD PASS set of data/qc_report.md)",
        "qcPassedSongs": qc_songs,
        "skippedFiles": [{"file": f, "reason": r} for f, r in skipped],
        "sections": sections,
    }
    t = tally(sections)
    print(f"Parsed {len(sections)} section files "
          f"({len(skipped)} skipped) from {RAW_DIR}")
    print("Verification vs pinned ground truth "
          "(reports/theory_analysis_design.md section 2):")
    ok = verify(t)
    print(f"QC-passed subset: {len(qc_songs)} songs, "
          f"{t['qc_sections']} sections, {t['qc_sounded']} sounded notes")
    if not ok:
        print("GROUND-TRUTH MISMATCH — cache NOT written", file=sys.stderr)
        return 1
    with open(OUT_PATH, "w") as fh:
        json.dump(out, fh, indent=1)
    print(f"Wrote {OUT_PATH} "
          f"({os.path.getsize(OUT_PATH) / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
