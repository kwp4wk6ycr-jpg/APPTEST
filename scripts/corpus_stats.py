#!/usr/bin/env python3
"""
corpus_stats.py — Step 2: derive empirical target ranges from a corpus.

Two modes:

  MIDI mode (full recalibration, all 15 metrics):
      python corpus_stats.py --midi-dir ./corpus_midis --out targets.py

  Metadata mode (partial recalibration from a CSV of factual song data:
  tempo, duration, mode — no transcription needed):
      python corpus_stats.py --csv seed_corpus_metadata.csv --out targets.py

Percentile convention: target range = [p20, p80] of the corpus distribution.
Output is a ready-to-paste TARGETS dict for hitmetrics.py, plus a report of
p10/p20/p50/p80/p90 per metric.

Rows in the CSV with blank tempo/duration are skipped for those stats, so you
can fill the sheet incrementally.
"""

import argparse
import csv
import glob
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hitmetrics import TARGETS, analyze  # noqa: E402

PCTS = [10, 20, 50, 80, 90]


def summarize(values_by_metric):
    rows, new_targets = {}, {}
    for k, vals in values_by_metric.items():
        vals = np.array([v for v in vals if v is not None], dtype=float)
        if len(vals) < 3:
            continue
        p = {q: float(np.percentile(vals, q)) for q in PCTS}
        rows[k] = {"n": len(vals), **{f"p{q}": round(p[q], 2) for q in PCTS}}
        new_targets[k] = (round(p[20], 2), round(p[80], 2))
    return rows, new_targets


def run_midi_mode(midi_dir):
    files = sorted(glob.glob(os.path.join(midi_dir, "*.mid"))
                   + glob.glob(os.path.join(midi_dir, "*.midi")))
    if not files:
        raise SystemExit(f"No MIDI files found in {midi_dir}")
    per_song, vals = [], {k: [] for k in TARGETS}
    for f in files:
        try:
            res = analyze(f)
        except Exception as e:  # skip unreadable files, keep going
            print(f"  [skip] {os.path.basename(f)}: {e}")
            continue
        per_song.append(res)
        for k in TARGETS:
            vals[k].append(res["metrics"].get(k))
        print(f"  [ok] {os.path.basename(f)}  composite={res['composite_score']}")
    return vals, per_song


def run_csv_mode(csv_path):
    """Expected columns (extra columns ignored):
    title, artist, year, tempo_bpm, duration_s, mode(major/minor), confidence"""
    vals = {"tempo_bpm": [], "duration_s": []}
    modes = []
    with open(csv_path) as fh:
        for row in csv.DictReader(fh):
            for k in ("tempo_bpm", "duration_s"):
                v = (row.get(k) or "").strip()
                if v:
                    vals[k].append(float(v))
            m = (row.get("mode") or "").strip().lower()
            if m:
                modes.append(m)
    if modes:
        maj = modes.count("major") / len(modes)
        print(f"\nMode split (n={len(modes)}): {maj:.0%} major / {1-maj:.0%} minor")
    return vals, None


def emit(rows, new_targets, out):
    print(f"\n{'metric':26} {'n':>4} " + " ".join(f"{'p'+str(q):>8}" for q in PCTS))
    print("-" * 76)
    for k, r in rows.items():
        print(f"{k:26} {r['n']:>4} " + " ".join(f"{r['p'+str(q)]:>8}" for q in PCTS))
    print("-" * 76)
    merged = dict(TARGETS)
    merged.update(new_targets)
    lines = ["# Auto-derived targets: [p20, p80] of corpus. Metrics without",
             "# enough corpus data retain their literature-derived defaults.",
             "TARGETS = {"]
    for k, (lo, hi) in merged.items():
        tag = "corpus" if k in new_targets else "literature default"
        lines.append(f'    "{k}": ({lo}, {hi}),  # {tag}')
    lines.append("}")
    text = "\n".join(lines)
    if out:
        with open(out, "w") as fh:
            fh.write(text + "\n")
        print(f"\nRecalibrated TARGETS written to {out} "
              f"({len(new_targets)} corpus-derived, "
              f"{len(merged)-len(new_targets)} defaults kept)")
    else:
        print("\n" + text)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--midi-dir")
    g.add_argument("--csv")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", default=None, help="dump per-song results (MIDI mode)")
    args = ap.parse_args()

    if args.midi_dir:
        vals, per_song = run_midi_mode(args.midi_dir)
        if args.json and per_song:
            with open(args.json, "w") as fh:
                json.dump(per_song, fh, indent=2)
    else:
        vals, _ = run_csv_mode(args.csv)

    rows, new_targets = summarize(vals)
    emit(rows, new_targets, args.out)
