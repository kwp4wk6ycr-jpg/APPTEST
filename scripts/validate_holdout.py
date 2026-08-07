#!/usr/bin/env python3
"""
validate_holdout.py — out-of-sample validation of a targets_vN band file.

WHY THIS EXISTS
---------------
The project's headline result has been "track_v8.mid scores a composite of
exactly 1.000 against targets_v8". That number is CIRCULAR and cannot be a
validity claim:

  - track_v8.mid is not a generated artefact of a model; it is a hardcoded
    note table (legacy/compose_v8.py's HOOK_A/etc.) hand-edited by the same author,
    over compose_v5/v6/v7, in an explicit score -> see-which-metric-misses
    -> edit-the-notes -> rescore loop (their own docstrings narrate it).
  - Some target BANDS were moved to fit that fixed melody, and at least one
    metric DEFINITION was changed to match what the hand-tuning had already
    been using (targets_v7.py:40 on leap_anomaly_count).

So composite 1.000 measures only that one fixed melody and one scorer, tuned
against each other by one author, converged. It says nothing about whether
the bands describe hit songs. The only way to learn that is to score a
corpus the bands were NOT derived from and ask: does the band actually
contain the songs it claims to describe?

WHAT IT DOES
------------
Given a targets file and a holdout corpus, reports per metric:

  inside%    — fraction of holdout songs whose value falls in the band.
               For a [p20,p80] band this SHOULD be ~60% on a comparable
               sample (COVERAGE). Far below => band too narrow or misplaced;
               far above => band too wide (e.g. a near-unfalsifiable "free
               points" band like chromatic_chord_share 0.00-0.79).
  z / dir    — how far the holdout median sits outside the band, in band-
               widths, and which way (LOW/HIGH/in).

Plus a calibration summary: mean coverage vs the 60% a [p20,p80] band
targets, and a calibration error (mean |inside% - 60%|). A well-calibrated
band file has coverage near 60% on every non-excluded metric.

LENGTH CONFOUND
---------------
Several metrics are excerpt-length-sensitive and must NOT be compared
across corpora of different lengths without correction (see --exclude and
the LENGTH_CONFOUNDED set below). The n=22 Hooktheory corpus is multi-
section full-song concatenations (median ~229 melody notes); the 141
Billboard SheetSage excerpts are single short sections (median ~60 notes).
pitch_range, duration_s, leap_anomaly_count, hook_occurrences and
time_to_first_hook_s all scale with how much melody you feed them, so a raw
cross-corpus gap on those is an artefact of unit-of-analysis, not a real
disagreement. This tool flags them and excludes them from the calibration
summary by default; pass --include-confounded to see them anyway.

USAGE
-----
  # score a corpus dir and validate targets_v8 against it
  python validate_holdout.py --targets targets_v8 --midi-dir data/sheetsage/midis_2016_2020

  # reuse an already-scored per-song JSON (corpus_stats.py --json output, or
  # reports/era2016_2020_persong.json)
  python validate_holdout.py --targets targets_v8 --persong reports/era2016_2020_persong.json

  # compare two band files head to head on the same holdout
  python validate_holdout.py --targets targets_v8 --targets2 targets_v9 \\
      --persong my_holdout.json
"""

import argparse
import glob
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# A [p20,p80] band leaves 20% of a comparable sample below it and 20% above,
# so nominal coverage is 60%. This is the number every "inside%" is compared
# against.
NOMINAL_COVERAGE = 0.60

# Metrics whose value scales with excerpt length. A raw cross-corpus
# comparison on these conflates "different musical content" with "different
# amount of melody measured", so they are excluded from the calibration
# summary unless --include-confounded is passed. Each carries a one-line
# reason; see the module docstring's LENGTH CONFOUND section and
# reports/holdout_validation.md for the measured length-vs-value correlations.
LENGTH_CONFOUNDED = {
    "pitch_range_semitones":
        "range can only grow as more notes are sampled (max-min); "
        "full-song corpus is mechanically wider than single-section excerpts",
    "duration_s":
        "literal length of the excerpt; full songs vs single sections",
    "leap_anomaly_count":
        "distinct-leap-size count saturates with more notes",
    "hook_occurrences":
        "a repeated hook recurs more times in a longer excerpt",
    "time_to_first_hook_s":
        "measured from absolute t=0; sensitive to leading silence and to how "
        "far into the song the excerpt starts",
}

# Metrics the project itself flags as NOT corpus-grounded (drums + velocity
# have no data in the Hooktheory corpus at all). Reported but excluded from
# the calibration summary because there is no corpus expectation to
# calibrate against in the first place.
NON_CORPUS = {
    "kicks_per_bar", "snare_backbeat_score", "hihat_regularity",
    "drum_syncopation_index",
    "downbeat_vs_weakbeat_velocity_delta", "metrical_accent_consistency",
    "phrase_velocity_arc_range", "phrase_arc_prevalence",
    "melody_velocity_range_full_track", "melody_velocity_std_dev",
    "chorus_vs_verse_velocity_delta", "final_chorus_velocity_lift",
}

# Constraints (METRIC_ROLE == "constraint") carry a band, so they appear in
# TARGETS and this script would otherwise compute coverage for them. They must
# be labelled, not silently averaged in: a constraint reads 100% on all valid
# input BY DESIGN, and 100% in a calibration table is the exact signature of the
# free-point defect Phase 2 removed. Averaging a deliberate 100% into the
# calibration error would inflate it and, worse, make a correctly-behaving
# constraint look like a broken band.
try:
    from targets import METRIC_ROLE as _METRIC_ROLE
except ImportError:  # a targets file that predates roles
    _METRIC_ROLE = {}
CONSTRAINT_METRICS = {m for m, r in _METRIC_ROLE.items() if r == "constraint"}


def load_targets(name):
    """Load a targets_vN module's TARGETS dict by module name or file path."""
    if name.endswith(".py") or os.path.sep in name:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_targets_mod", name)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.TARGETS
    return __import__(name).TARGETS


def values_from_persong(persong, metric):
    """Pull one metric's values out of a per-song results list. Accepts both
    the {'metrics': {...}} record shape (hitmetrics.analyze / corpus_stats
    --json output, reports/era*_persong.json) and a flat {metric: value}
    record shape."""
    out = []
    for rec in persong:
        m = rec.get("metrics", rec) if isinstance(rec, dict) else {}
        v = m.get(metric)
        if v is not None:
            out.append(float(v))
    return np.array(out, dtype=float)


def score_midi_dir(midi_dir):
    """Score every MIDI in a directory with hitmetrics.analyze and return a
    per-song list (same shape as reports/era*_persong.json)."""
    import hitmetrics
    files = sorted(glob.glob(os.path.join(midi_dir, "*.mid"))
                   + glob.glob(os.path.join(midi_dir, "*.midi")))
    if not files:
        raise SystemExit(f"No MIDI files found in {midi_dir}")
    out = []
    for f in files:
        try:
            out.append(hitmetrics.analyze(f))
        except Exception as e:
            print(f"  [skip] {os.path.basename(f)}: {e}", file=sys.stderr)
    return out


def coverage(values, band):
    """Fraction of `values` inside [lo, hi]."""
    lo, hi = band
    if len(values) == 0:
        return float("nan")
    return float(np.mean((values >= lo) & (values <= hi)))


def median_offset_bandwidths(values, band):
    """Signed distance of the holdout median from the band, in band-widths.
    0 => median sits inside; +1 => a full band-width above hi; -1 => below
    lo. Direction of the miss even when inside% is low tells you whether the
    band is misplaced (median outside) or merely narrow (median inside)."""
    lo, hi = band
    if len(values) == 0:
        return float("nan"), "n/a"
    med = float(np.median(values))
    width = hi - lo if hi > lo else 1.0
    if med < lo:
        return (med - lo) / width, "LOW"
    if med > hi:
        return (med - hi) / width, "HIGH"
    return 0.0, "in"


def validate(targets, persong, include_confounded=False, include_noncorpus=False):
    """Return per-metric rows + a calibration summary dict."""
    rows = {}
    for metric, band in targets.items():
        vals = values_from_persong(persong, metric)
        if len(vals) == 0:
            rows[metric] = {"n": 0, "band": band, "coverage": float("nan"),
                            "offset": float("nan"), "dir": "n/a",
                            "confounded": metric in LENGTH_CONFOUNDED,
                            "non_corpus": metric in NON_CORPUS,
                            "constraint": metric in CONSTRAINT_METRICS,
                            "median": float("nan")}
            continue
        cov = coverage(vals, band)
        off, direction = median_offset_bandwidths(vals, band)
        rows[metric] = {
            "n": len(vals), "band": band, "coverage": cov,
            "offset": off, "dir": direction, "median": float(np.median(vals)),
            "p20": float(np.percentile(vals, 20)),
            "p80": float(np.percentile(vals, 80)),
            "confounded": metric in LENGTH_CONFOUNDED,
            "non_corpus": metric in NON_CORPUS,
            "constraint": metric in CONSTRAINT_METRICS,
        }
    # calibration summary over the metrics that carry a real corpus expectation
    summ_keys = [m for m, r in rows.items()
                 if r["n"] > 0
                 and not r["constraint"]  # never: a constraint is 100% by design
                 and (include_confounded or not r["confounded"])
                 and (include_noncorpus or not r["non_corpus"])]
    covs = np.array([rows[m]["coverage"] for m in summ_keys])
    summary = {
        "n_metrics_summarised": len(summ_keys),
        "metrics_summarised": summ_keys,
        "mean_coverage": float(np.mean(covs)) if len(covs) else float("nan"),
        "nominal_coverage": NOMINAL_COVERAGE,
        # calibration error: average absolute gap from the 60% a band claims
        "calibration_error": float(np.mean(np.abs(covs - NOMINAL_COVERAGE)))
        if len(covs) else float("nan"),
        "excluded_confounded": sorted(m for m, r in rows.items() if r["confounded"]),
        "excluded_non_corpus": sorted(m for m, r in rows.items()
                                      if r["non_corpus"] and r["n"] > 0),
        "excluded_constraints": sorted(m for m, r in rows.items()
                                       if r["constraint"] and r["n"] > 0),
    }
    return rows, summary


def print_report(rows, summary, label, holdout_label):
    print(f"\n=== Holdout validation: {label} vs {holdout_label} ===")
    print(f"{'metric':26} {'band':>16} {'holdout p20/p50/p80':>22} "
          f"{'inside%':>8} {'off(bw)':>8}  flag")
    print("-" * 100)
    for m, r in rows.items():
        if r["n"] == 0:
            lo, hi = r["band"]
            print(f"{m:26} {f'{lo}-{hi}':>16} "
                  f"{'(not in holdout)':>22} {'--':>8} {'--':>8}")
            continue
        flag = ""
        if r["constraint"]:
            # 100% here is the correct reading, not a free point -- see
            # CONSTRAINT_METRICS. Labelled so nobody reads the row as a band.
            flag = "CONSTRAINT (100% by design; excluded)"
        elif r["confounded"]:
            flag = "LENGTH-CONFOUNDED (excluded)"
        elif r["non_corpus"]:
            flag = "non-corpus (excluded)"
        elif r["dir"] != "in":
            flag = f"median {r['dir']}"
        lo, hi = r["band"]
        print(f"{m:26} {f'{lo}-{hi}':>16} "
              f"{r['p20']:6.2f}{r['median']:8.2f}{r['p80']:8.2f} "
              f"{r['coverage']*100:7.0f}% {r['offset']:+8.2f}  {flag}")
    print("-" * 100)
    print(f"Calibration ({summary['n_metrics_summarised']} corpus-grounded, "
          f"non-confounded metrics):")
    print(f"  mean coverage       = {summary['mean_coverage']*100:.0f}%   "
          f"(a [p20,p80] band targets {summary['nominal_coverage']*100:.0f}%)")
    print(f"  calibration error   = {summary['calibration_error']*100:.0f} pts   "
          f"(mean |inside% - {summary['nominal_coverage']*100:.0f}%|; lower is better)")
    if summary["excluded_confounded"]:
        print(f"  excluded (length-confounded): "
              f"{', '.join(summary['excluded_confounded'])}")
    if summary["excluded_non_corpus"]:
        print(f"  excluded (no corpus data):    "
              f"{', '.join(summary['excluded_non_corpus'])}")
    if summary.get("excluded_constraints"):
        print(f"  excluded (constraints, 100% by design): "
              f"{', '.join(summary['excluded_constraints'])}")


def weight_share(metrics):
    """Share of the suite's scored weight the summarised metrics carry.

    The headline has to state its own coverage of the suite or it repeats the
    composite's sin one level up. A calibration figure over 13 metrics is not a
    statement about 28, and "58% coverage" with no denominator reads as though
    it were.
    """
    try:
        from targets import WEIGHTS
    except ImportError:
        return None
    total = sum(WEIGHTS.values())
    if not total:
        return None
    return sum(WEIGHTS.get(m, 0.0) for m in metrics) / total


def headline(summary, n_holdout, holdout_label):
    """The number ROADMAP 6.1 asks to replace the composite with.

    WHY THIS AND NOT THE COMPOSITE. A composite says "this track sits inside
    bands built from a corpus"; when the track was hand-tuned against those
    bands, as the 1.000 demo was, it says only that a loop closed. Coverage asks
    the opposite question and the bands cannot influence the answer: given songs
    the bands were NOT derived from, does each band actually contain the
    fraction of them it claims to? A [p20, p80] band claims 60%. Everything
    else here is that comparison.

    It is not a quality score and must never be read as one. A band file that
    covered 60% of every holdout metric exactly would be perfectly calibrated
    and would still say nothing about whether the songs inside it are good.
    """
    share = weight_share(summary["metrics_summarised"])
    return {
        "coverage": summary["mean_coverage"],
        "nominal": summary["nominal_coverage"],
        "calibrationError": summary["calibration_error"],
        "nMetrics": summary["n_metrics_summarised"],
        "weightShare": share,
        "nHoldout": n_holdout,
        "holdout": holdout_label,
    }


def print_headline(h):
    share = ("" if h["weightShare"] is None
             else f" = {h['weightShare']:.0%} of scored weight")
    print(f"HOLDOUT COVERAGE  {h['coverage']:.0%}  "
          f"(a [p20,p80] band claims {h['nominal']:.0%})")
    print(f"CALIBRATION ERROR {h['calibrationError']*100:.0f} pts  "
          f"(mean |coverage - {h['nominal']:.0%}|; lower is better)")
    print(f"  over {h['nMetrics']} corpus-grounded, non-confounded "
          f"metrics{share},")
    print(f"  against {h['nHoldout']} out-of-sample songs ({h['holdout']}).")
    print(f"  This is a CALIBRATION figure, not a quality score: it says the "
          f"bands describe")
    print(f"  songs they were not built from. It does not say those songs, or "
          f"any generated")
    print(f"  song inside the bands, are good.")


def load_holdout(args):
    if args.persong:
        with open(args.persong) as fh:
            return json.load(fh), os.path.basename(args.persong)
    if args.midi_dir:
        return score_midi_dir(args.midi_dir), os.path.basename(args.midi_dir.rstrip("/"))
    # Default: the shipped re-scored holdout. The MIDIs it came from live under
    # data/sheetsage/, which is gitignored (1,291 files), so the per-song JSON
    # is the only durable record and the headline has to be reproducible from a
    # clean clone without it.
    default = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "reports", "holdout_2016_2020_persong.json")
    if os.path.exists(default):
        with open(default) as fh:
            return json.load(fh), os.path.basename(default)
    raise SystemExit("Must supply --persong or --midi-dir")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--targets", default="targets",
                    help="targets module name or .py path (default: the "
                         "canonical targets.py)")
    ap.add_argument("--headline", action="store_true",
                    help="print only the ROADMAP 6.1 headline: holdout "
                         "coverage and calibration error")
    ap.add_argument("--targets2", default=None,
                    help="a second targets file to compare head-to-head on the "
                         "same holdout")
    src = ap.add_mutually_exclusive_group(required=False)
    src.add_argument("--persong", help="pre-scored per-song JSON "
                     "(corpus_stats.py --json output or reports/era*_persong.json)")
    src.add_argument("--midi-dir", help="directory of MIDI to score on the fly")
    ap.add_argument("--include-confounded", action="store_true",
                    help="keep length-confounded metrics in the calibration summary")
    ap.add_argument("--include-non-corpus", action="store_true",
                    help="keep drum/velocity metrics (no corpus data) in the summary")
    ap.add_argument("--json", default=None, help="write the per-metric rows + summary here")
    args = ap.parse_args()

    persong, holdout_label = load_holdout(args)

    def run(tname):
        targets = load_targets(tname)
        rows, summary = validate(targets, persong,
                                 args.include_confounded, args.include_non_corpus)
        if args.headline:
            print_headline(headline(summary, len(persong), holdout_label))
        else:
            print_report(rows, summary, tname, f"{holdout_label} (n={len(persong)})")
        return rows, summary

    rows, summary = run(args.targets)
    out = {"targets": args.targets, "holdout": holdout_label,
           "n_holdout": len(persong), "rows": rows, "summary": summary,
           "headline": headline(summary, len(persong), holdout_label)}

    if args.targets2:
        rows2, summary2 = run(args.targets2)
        print(f"\n=== Head-to-head calibration error ===")
        print(f"  {args.targets:20}: {summary['calibration_error']*100:.0f} pts   "
              f"(mean coverage {summary['mean_coverage']*100:.0f}%)")
        print(f"  {args.targets2:20}: {summary2['calibration_error']*100:.0f} pts   "
              f"(mean coverage {summary2['mean_coverage']*100:.0f}%)")
        out["targets2"] = args.targets2
        out["rows2"] = rows2
        out["summary2"] = summary2

    if args.json:
        with open(args.json, "w") as fh:
            json.dump(out, fh, indent=2, default=float)
        print(f"\nWrote {args.json}")
