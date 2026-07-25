#!/usr/bin/env python3
"""
corpus_stats.py — Step 2: derive empirical target ranges from a corpus.

Two modes:

  MIDI mode (full recalibration, all corpus-derivable metrics):
      python corpus_stats.py --midi-dir ./corpus_midis --out targets.py

  Metadata mode (partial recalibration from a CSV of factual song data:
  tempo, duration, mode — no transcription needed):
      python corpus_stats.py --csv seed_corpus_metadata.csv --out targets.py

Rows in the CSV with blank tempo/duration are skipped for those stats, so you
can fill the sheet incrementally.

============================================================================
UNCERTAINTY (added 2026-07, supersedes the bare-[p20,p80] behaviour)
============================================================================
Percentile convention is still target range = [p20, p80] of the corpus
distribution — the sample interval covering the middle 60% of the corpus.
What changed is that p20 and p80 are now reported as ESTIMATES WITH ERROR
BARS rather than as if they were known constants.

Why this was needed: every targets_v3-v8 band is a pair of point estimates
from n=22, published with no interval of any kind. When those bands were
finally checked against a corpus they were NOT derived from (141 Billboard
Year-End Hot 100 songs, 2016-2020 — see scripts/validate_holdout.py and
reports/holdout_validation.md), several covered a fraction of the holdout
wildly different from the ~60% a [p20,p80] band implies. Part of that was
confounding (see validate_holdout.py), but part of it is simply that a
percentile estimated from 22 numbers is not precise enough to publish
without an interval.

Two bands are therefore emitted for every metric:

  point band = (p20, p80)
      The sample estimate. Answers "where does the middle 60% of THIS
      corpus sit?". Correct nominal coverage (60%), but at small n its
      edges bounce around a lot from song to song.

  ci band    = (lower bound of p20's CI, upper bound of p80's CI)
      The union of the two edge confidence intervals: the widest band that
      the data cannot rule out. Answers "which bands are CONSISTENT with
      this corpus?". Deliberately CONSERVATIVE — it over-covers (its
      in-sample coverage runs well above 60%) and that is the point: it
      will not fail a track for a difference this much data cannot
      resolve. Use it when the band is a scoring gate.

The intervals come from a nonparametric percentile bootstrap (resample the
corpus with replacement B times, recompute the percentile, take the
empirical 2.5/97.5 quantiles of those B values). No distributional
assumption — appropriate here, since several metrics are bounded shares,
small integer counts, or visibly skewed.

Also reported per metric is

  precision = mean(width of the two edge CIs) / width of the point band

a direct readout of whether the band has any resolving power at this n.
precision >= 1.0 means the uncertainty on where the edges sit is as large
as the band those edges enclose — the band is decorative. Rules of thumb
used in this project: < 0.50 usable, 0.50-1.00 weak, >= 1.00 not
publishable as a gate. Because bootstrap CI width shrinks like 1/sqrt(n),
n_needed ~= n_now * (precision_now / precision_target)^2, which is printed
in the summary so corpus-growth work has a concrete target to aim at.

MINIMUM n
---------
This script used to compute a target for any metric with >= 3 values. Three
observations cannot estimate a 20th percentile: with n=3 the sample p20 is
an interpolation inside the gap between the smallest and second-smallest
value, i.e. it is a restatement of the minimum, and its bootstrap CI spans
essentially the whole lower half of the data. The floor is now MIN_N (20),
on the rule that each tail the band's edges sit in should contain at least
~4 observations before that edge is treated as measured: p20/p80 leave 20%
of the sample outside each edge, and 0.20 * 20 = 4. That is still a LOW
bar — it is the point where an estimate stops being vacuous, not the point
where it becomes precise. Pass --min-n to override (with, ideally, a
reason recorded wherever the output lands).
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

# ---------------------------------------------------------------------------
# EVIDENCE TIER
# ---------------------------------------------------------------------------
# Two corpus sources feed this pipeline and they are NOT the same quality of
# evidence:
#   TIER_VERIFIED   -- data/validated_midis/: Hooktheory Theorytab songs that
#                       scripts/qc_theorytab.py cross-checked against
#                       INDEPENDENTLY PUBLISHED per-song statistics (melody
#                       range, beats_per_note spacing). See
#                       reports/qc_gate_audit.md.
#   TIER_UNVERIFIED -- data/sheetsage/: the SheetSage-derived historical
#                       corpus (reports/corpus_expansion.md). These songs have
#                       NO published Hooktheory page stats to cross-check
#                       against, so qc_theorytab.py's two strongest hard gates
#                       (range/spacing cross-validation) fall back to wide
#                       generic bounds and cannot meaningfully validate them.
#
# Pooling these silently would let a handful of hard-verified songs lend
# false confidence to a much larger pile of unverified ones (or vice versa).
# Every function below that aggregates songs into a band is therefore made
# TIER-AWARE: it can report which tier(s) contributed to a given band, and a
# band derived from more than one tier is explicitly flagged MIXED-TIER in
# whatever it emits, rather than being silently pooled.
#
# This is additive: existing callers that don't pass tier information keep
# working exactly as before (no tier columns, no behaviour change, no band
# value changes).
TIER_VERIFIED = "verified"
TIER_UNVERIFIED = "unverified"
TIER_UNKNOWN = "unknown"


def classify_tier(path):
    """Classify a corpus file's evidence tier from its path.

    data/validated_midis/  -> "verified"   (Hooktheory-published-stat cross-checked)
    data/sheetsage/         -> "unverified" (no published stats to cross-check)
    anything else           -> "unknown"    (caller should pass an explicit tier
                                              instead of relying on this guess)
    """
    p = os.path.normpath(path)
    if f"{os.sep}validated_midis{os.sep}" in p or p.endswith("validated_midis"):
        return TIER_VERIFIED
    if f"{os.sep}sheetsage{os.sep}" in p or f"{os.sep}sheetsage" == p[-len(f'{os.sep}sheetsage'):]:
        return TIER_UNVERIFIED
    return TIER_UNKNOWN

# Band edges. [p20, p80] = middle 60% of the corpus; unchanged convention.
BAND_LO_PCT, BAND_HI_PCT = 20, 80
NOMINAL_COVERAGE = (BAND_HI_PCT - BAND_LO_PCT) / 100.0  # 0.60

# Minimum corpus size before a percentile band is emitted at all. See the
# module docstring's "MINIMUM n" section for the derivation (>= ~4
# observations outside each band edge => n >= 4 / 0.20 = 20).
MIN_N = 20
MIN_OBS_OUTSIDE_EDGE = 4

# Bootstrap settings. B=10000 puts the Monte-Carlo error on a 2.5% quantile
# well below the sampling error we are trying to measure; SEED makes the
# emitted numbers reproducible, which matters because these get pasted into
# a targets_vN.py file and cited later.
BOOTSTRAP_B = 10000
BOOTSTRAP_ALPHA = 0.05
SEED = 20260724

# precision = edge-CI width / band width. See docstring.
PRECISION_USABLE = 0.50
PRECISION_WEAK = 1.00


def bootstrap_percentile_ci(vals, q, b=BOOTSTRAP_B, alpha=BOOTSTRAP_ALPHA, seed=SEED):
    """Nonparametric percentile-bootstrap CI for the q-th percentile of
    `vals`. Returns (lo, hi) at the (1-alpha) level.

    Resamples n values with replacement b times and takes the empirical
    alpha/2 and 1-alpha/2 quantiles of the recomputed percentile. Makes no
    distributional assumption, which is what we want: these metrics include
    bounded shares (chromatic_chord_share in [0,1]), small integer counts
    (n_unique_chords), and skewed times (time_to_first_hook_s), none of
    which are near-normal at n=22.
    """
    vals = np.asarray([v for v in vals if v is not None], dtype=float)
    n = len(vals)
    if n == 0:
        return (float("nan"), float("nan"))
    if n == 1:
        return (float(vals[0]), float(vals[0]))
    rng = np.random.default_rng(seed)
    draws = vals[rng.integers(0, n, size=(b, n))]
    stat = np.percentile(draws, q, axis=1)
    return (float(np.percentile(stat, 100 * alpha / 2)),
            float(np.percentile(stat, 100 * (1 - alpha / 2))))


def precision_ratio(ci_lo, ci_hi, band_lo, band_hi):
    """mean(edge-CI width) / band width. Lower is better; >= 1.0 means the
    band's own edges are less certain than the band is wide."""
    band_w = band_hi - band_lo
    if not np.isfinite(band_w) or band_w <= 0:
        return float("inf")
    edge_w = ((ci_lo[1] - ci_lo[0]) + (ci_hi[1] - ci_hi[0])) / 2.0
    return float(edge_w / band_w)


def n_needed_for(precision_now, n_now, precision_target):
    """Bootstrap CI width shrinks ~ 1/sqrt(n), so precision does too.
    Returns the corpus size that would reach `precision_target`."""
    if not np.isfinite(precision_now) or precision_now <= 0:
        return float("nan")
    return float(n_now * (precision_now / precision_target) ** 2)


def summarize(values_by_metric, min_n=MIN_N, bootstrap=True,
              b=BOOTSTRAP_B, alpha=BOOTSTRAP_ALPHA, seed=SEED,
              tiers_by_metric=None):
    """Returns (rows, point_targets, ci_targets).

    rows[metric] carries n, the p10/p20/p50/p80/p90 percentiles, the
    bootstrap CI on each band edge, the precision ratio, and the band's
    realised IN-SAMPLE coverage (which should land near NOMINAL_COVERAGE by
    construction — when it does not, that metric's distribution is lumpy
    enough, usually a small integer count, that the percentile band cannot
    hit its nominal rate at all, and the band should be read as
    approximate).

    point_targets[metric] = (p20, p80)                  — nominal 60% band
    ci_targets[metric]    = (p20 CI lower, p80 CI upper) — conservative band

    `tiers_by_metric`, if given, is a dict {metric: [tier_of_value, ...]}
    PARALLEL to values_by_metric[metric] (same length, same order; a None
    value's tier entry is ignored). When supplied, each emitted row also
    carries:
        "tiers"       -- sorted list of distinct evidence tiers that
                         contributed a value to this band
        "mixed_tier"  -- True iff more than one tier contributed. This is the
                         mechanism that makes it IMPOSSIBLE to silently pool
                         evidence tiers: any band derived from more than one
                         tier is flagged here rather than being indistinguishable
                         from a single-tier band. See classify_tier()/TIER_*.
    Omitting this argument leaves behaviour and output identical to before
    tiers existed (no tier keys are added).
    """
    rows, point_targets, ci_targets = {}, {}, {}
    for k, raw_vals in values_by_metric.items():
        tier_seq = tiers_by_metric.get(k) if tiers_by_metric else None
        pairs = list(zip(raw_vals, tier_seq)) if tier_seq is not None else [(v, None) for v in raw_vals]
        kept = [(v, t) for v, t in pairs if v is not None]
        vals = np.array([v for v, _ in kept], dtype=float)
        n = len(vals)
        if n < min_n:
            continue
        # Degenerate distribution: every value identical (in practice this is
        # the 4 drum metrics, which read exactly 0.0 for every song because
        # the Hooktheory corpus carries no drum tracks -- see
        # targets_v7.py's drum block). A percentile band of (0.0, 0.0) is not
        # a measurement of anything; there is simply nothing in the corpus to
        # calibrate from, so leave the metric to its literature default.
        if np.ptp(vals) == 0:
            continue
        p = {q: float(np.percentile(vals, q)) for q in PCTS}
        lo, hi = p[BAND_LO_PCT], p[BAND_HI_PCT]
        row = {"n": n, **{f"p{q}": round(p[q], 2) for q in PCTS},
               # mean/std are NOT used for any band -- every band here is a
               # percentile band, deliberately, because these distributions are
               # not assumed normal. They are carried so derive_targets.py can
               # emit CORPUS_MOMENTS, which the search objective needs (a
               # gradient toward the corpus centroid) and which 2.4's
               # inverse-variance weights are computed from. Keeping them out of
               # band derivation is the point: a moment leaking into a band edge
               # would quietly impose normality on a lumpy integer metric.
               "mean": round(float(vals.mean()), 4),
               "std": round(float(vals.std(ddof=1)), 4) if n > 1 else 0.0,
               "in_sample_coverage": float(np.mean((vals >= lo) & (vals <= hi)))}
        if tier_seq is not None:
            tiers_present = sorted({t for _, t in kept if t is not None})
            row["tiers"] = tiers_present
            row["mixed_tier"] = len(tiers_present) > 1
        if bootstrap:
            ci_lo = bootstrap_percentile_ci(vals, BAND_LO_PCT, b, alpha, seed)
            ci_hi = bootstrap_percentile_ci(vals, BAND_HI_PCT, b, alpha, seed)
            row["ci_p20"] = (round(ci_lo[0], 2), round(ci_lo[1], 2))
            row["ci_p80"] = (round(ci_hi[0], 2), round(ci_hi[1], 2))
            row["precision"] = round(precision_ratio(ci_lo, ci_hi, lo, hi), 2)
            ci_targets[k] = (round(ci_lo[0], 2), round(ci_hi[1], 2))
        point_targets[k] = (round(lo, 2), round(hi, 2))
        rows[k] = row
    return rows, point_targets, ci_targets


def run_midi_mode(midi_dir, tier=None):
    """`tier`, if given, overrides classify_tier() for every file found here
    (use when midi_dir mixes sources, or when the directory name alone
    doesn't tell you the tier). Otherwise each file's tier is inferred from
    its path via classify_tier()."""
    files = sorted(glob.glob(os.path.join(midi_dir, "*.mid"))
                   + glob.glob(os.path.join(midi_dir, "*.midi")))
    if not files:
        raise SystemExit(f"No MIDI files found in {midi_dir}")
    per_song, vals = [], {k: [] for k in TARGETS}
    tiers = {k: [] for k in TARGETS}
    for f in files:
        try:
            res = analyze(f)
        except Exception as e:  # skip unreadable files, keep going
            print(f"  [skip] {os.path.basename(f)}: {e}")
            continue
        song_tier = tier or classify_tier(f)
        res["source_tier"] = song_tier
        per_song.append(res)
        for k in TARGETS:
            vals[k].append(res["metrics"].get(k))
            tiers[k].append(song_tier)
        print(f"  [ok] {os.path.basename(f)}  composite={res['composite_score']}  tier={song_tier}")
    return vals, per_song, tiers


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
    return vals, None, None


def _skipped_report(values_by_metric, rows, min_n):
    """Metrics that had SOME data but not enough to estimate a band."""
    out = []
    for k, vals in values_by_metric.items():
        n = len([v for v in vals if v is not None])
        if k not in rows and n:
            out.append((k, n))
    return sorted(out, key=lambda kv: -kv[1])


def emit(rows, point_targets, ci_targets, out, min_n=MIN_N, band="ci"):
    print(f"\n{'metric':26} {'n':>4} " + " ".join(f"{'p'+str(q):>8}" for q in PCTS))
    print("-" * 76)
    for k, r in rows.items():
        print(f"{k:26} {r['n']:>4} " + " ".join(f"{r['p'+str(q)]:>8}" for q in PCTS))
    print("-" * 76)

    if rows and "tiers" in next(iter(rows.values())):
        mixed = [k for k, r in rows.items() if r.get("mixed_tier")]
        print("\nEVIDENCE TIER (data/validated_midis/=verified, data/sheetsage/=unverified)")
        for k, r in rows.items():
            flag = "  *** MIXED-TIER — pooled across sources, see reports ***" if r["mixed_tier"] else ""
            print(f"  {k:26} tiers={','.join(r['tiers'])}{flag}")
        if mixed:
            print(f"\n  WARNING: {len(mixed)} band(s) derived from MIXED evidence tiers "
                  f"(verified Hooktheory cross-checked songs pooled with unverified "
                  f"SheetSage-derived songs that have no published stats to check "
                  f"against): {', '.join(mixed)}")

    if rows and "ci_p20" in next(iter(rows.values())):
        print(f"\nUNCERTAINTY ON THE BAND EDGES  "
              f"({int((1-BOOTSTRAP_ALPHA)*100)}% percentile bootstrap, B={BOOTSTRAP_B})")
        print(f"{'metric':26} {'p20 [95% CI]':>24} {'p80 [95% CI]':>24} "
              f"{'prec':>6} {'in-samp':>8}")
        print("-" * 94)
        for k, r in rows.items():
            c20, c80 = r["ci_p20"], r["ci_p80"]
            flag = ("" if r["precision"] < PRECISION_USABLE
                    else ("  weak" if r["precision"] < PRECISION_WEAK else "  UNRESOLVED"))
            print(f"{k:26} {f'{r[chr(112)+chr(50)+chr(48)]:.2f} [{c20[0]}, {c20[1]}]':>24} "
                  f"{f'{r[chr(112)+chr(56)+chr(48)]:.2f} [{c80[0]}, {c80[1]}]':>24} "
                  f"{r['precision']:>6.2f} {r['in_sample_coverage']*100:>7.0f}%{flag}")
        print("-" * 94)
        precs = [r["precision"] for r in rows.values() if np.isfinite(r["precision"])]
        if precs:
            med = float(np.median(precs))
            n_now = int(np.median([r["n"] for r in rows.values()]))
            unresolved = sum(1 for p in precs if p >= PRECISION_WEAK)
            print(f"median precision = {med:.2f} at n={n_now}  "
                  f"({unresolved}/{len(precs)} metrics UNRESOLVED, i.e. edge CI "
                  f"wider than the band)")
            print(f"  to reach precision {PRECISION_USABLE:.2f} (usable): "
                  f"n ~= {n_needed_for(med, n_now, PRECISION_USABLE):.0f} songs")
            print(f"  to reach precision 0.33 (good):   "
                  f"n ~= {n_needed_for(med, n_now, 0.33):.0f} songs")

    chosen = ci_targets if (band == "ci" and ci_targets) else point_targets
    band_label = ("[p20 CI lower, p80 CI upper] -- conservative, over-covers"
                  if chosen is ci_targets else "[p20, p80] -- nominal 60% coverage")
    merged = dict(TARGETS)
    merged.update(chosen)
    lines = [f"# Auto-derived targets. Band = {band_label}.",
             f"# Corpus-derived where n >= {min_n} (see corpus_stats.py's MIN_N rationale);",
             "# metrics without enough corpus data retain their literature-derived defaults.",
             "# `prec` = bootstrap edge-CI width / band width; >= 1.00 means this n cannot",
             "# resolve the band at all. Re-run corpus_stats.py when the corpus grows.",
             "TARGETS = {"]
    for k, (lo, hi) in merged.items():
        if k in chosen:
            r = rows.get(k, {})
            tag = (f"corpus (n={r.get('n', '?')}, {band}-band, "
                   f"prec={r.get('precision', float('nan')):.2f})")
            if "tiers" in r:
                tag += f", tiers={'+'.join(r['tiers'])}"
                if r.get("mixed_tier"):
                    tag += " MIXED-TIER"
        else:
            tag = "literature default"
        lines.append(f'    "{k}": ({lo}, {hi}),  # {tag}')
    lines.append("}")
    text = "\n".join(lines)
    if out:
        with open(out, "w") as fh:
            fh.write(text + "\n")
        print(f"\nRecalibrated TARGETS written to {out} "
              f"({len(chosen)} corpus-derived, "
              f"{len(merged)-len(chosen)} defaults kept)")
    else:
        print("\n" + text)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--midi-dir")
    g.add_argument("--csv")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", default=None, help="dump per-song results (MIDI mode)")
    ap.add_argument("--min-n", type=int, default=MIN_N,
                    help=f"minimum corpus size before a band is emitted "
                         f"(default {MIN_N}; see the MINIMUM n section of this "
                         f"script's docstring for why 3 was indefensible)")
    ap.add_argument("--band", choices=("point", "ci"), default="ci",
                    help="which band to write into the emitted TARGETS dict: "
                         "'point' = [p20,p80] (nominal 60%% coverage), "
                         "'ci' = [p20 CI lower, p80 CI upper] (conservative, "
                         "default -- appropriate when the band is a scoring gate)")
    ap.add_argument("--no-bootstrap", action="store_true",
                    help="skip the bootstrap CIs (forces --band point)")
    ap.add_argument("--boot-samples", type=int, default=BOOTSTRAP_B)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--tier", choices=(TIER_VERIFIED, TIER_UNVERIFIED), default=None,
                     help="override the per-file evidence-tier guess (classify_tier()) "
                          "for every file in --midi-dir, e.g. when the directory mixes "
                          "sources or has an unrecognised name")
    args = ap.parse_args()

    if args.midi_dir:
        vals, per_song, tiers = run_midi_mode(args.midi_dir, tier=args.tier)
        if args.json and per_song:
            with open(args.json, "w") as fh:
                json.dump(per_song, fh, indent=2, default=float)
    else:
        vals, _, tiers = run_csv_mode(args.csv)

    rows, point_targets, ci_targets = summarize(
        vals, min_n=args.min_n, bootstrap=not args.no_bootstrap,
        b=args.boot_samples, seed=args.seed, tiers_by_metric=tiers)
    emit(rows, point_targets, ci_targets, args.out, min_n=args.min_n,
         band="point" if args.no_bootstrap else args.band)

    skipped = _skipped_report(vals, rows, args.min_n)
    if skipped:
        print(f"\nNO BAND EMITTED (n < {args.min_n}):")
        for k, n in skipped:
            print(f"  {k:34} n={n}"
                  + ("  <- all-zero/absent in this corpus" if n and n else ""))
