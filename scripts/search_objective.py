#!/usr/bin/env python3
"""search_objective.py -- the objective a SEARCH optimises. Phase 2.1.

    python scripts/search_objective.py song.mid [song2.mid ...]

WHY THIS IS A SEPARATE FILE FROM THE SCORER
===========================================
`hitmetrics.score_metric` is a flat plateau: dead-centre of a band scores
1.000 and so does the band edge, and outside it the falloff is linear in band
widths. As a REPORT that is correct and should not change. The bands are
[p20 CI-lo, p80 CI-hi] intervals, and the honest reading of an interval is that
this data cannot resolve differences inside it -- `prec` says exactly how badly
(0.19 at best, 1.47 for the metric that got demoted for it). Making the plateau
peaked to give a search something to climb would be inventing a preference the
corpus does not contain, and then reporting the invented preference as a score.

But a search cannot climb a plateau. So there are two functions, and this is
the other one. Nothing here is reported as a quality figure, and this module
imports hitmetrics rather than modifying it.

THE OBJECTIVE
=============
    total = ppm_mean_ic(candidate)          # bits/note -- MINIMISED
          + band_hinge(metrics)             # 0 inside every band, else > 0
    ... and -inf (infeasible) if any CONSTRAINT is violated.

Lower is better. Three deliberate choices:

1. CONSTRAINTS ARE A GATE, NOT A PENALTY TERM. The roadmap sketched
   `- gamma * constraint_violations` alongside the other terms. A weighted
   penalty is by definition tradeable: with gamma finite, a search can buy a
   monophony violation with enough syncopation. That is the same category error
   METRIC_ROLE exists to prevent -- an unsingable melody is not a slightly
   worse melody, it is not a melody. So a violation returns infeasible and the
   candidate is rejected outright, with the violating metrics named.

2. THE TARGET TERM IS A HINGE, NOT A DISTANCE TO THE CENTROID. A z-penalty
   toward the corpus mean, which the roadmap also sketched, has a gradient
   everywhere -- including inside the band, where it pulls every metric to its
   corpus average. Optimising that produces the most average possible song,
   which contradicts this project's founding thesis ("predictability x ONE
   calibrated deviation": the deviation is the point) and is textbook
   Goodharting of a number nobody claimed was a peak. The hinge is zero inside
   the band and quadratic in z outside it, so the target term's only job is to
   pull an infeasible candidate INTO the region the corpus supports, and then
   get out of the way.

3. INSIDE THE BANDS, THE GRADIENT COMES FROM PPM. Once every metric is in
   range the hinge is exactly 0 and the objective reduces to "be as plausible
   as this corpus's melodies, note by note". That is a real gradient over a
   held-out-validated model of actual songs rather than a preference invented
   to break a tie, and it is much harder to Goodhart: mean IC is an average
   over per-note predictions from an 8-viewpoint model, not a summary statistic
   with a wide null space. This is the term that makes the search a composer
   rather than a metric-satisfier.

CORPUS_MOMENTS supplies mu/sigma for the hinge's z-scores. Only corpus-derived
scored metrics have moments, which is the right subset: a literature band's z
would be a z against a convention nobody measured.
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from targets import (  # noqa: E402
    TARGETS, CONSTRAINTS, CORPUS_MOMENTS, METRIC_ROLE, WEIGHTS,
)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MODEL = os.path.join(REPO, "data", "ppm_model.json")

# Relative pull of the band hinge against PPM mean information content. The
# hinge is in "squared z outside the band" units and PPM IC is in bits/note;
# they are not commensurable a priori, so this is a scale, not a discovered
# constant. It is set so that a candidate one full sigma outside a band
# (hinge = 1.0 for that metric) costs about as much as 3 bits/note of extra
# surprisal -- i.e. leaving the corpus-supported range is expensive relative to
# ordinary note-level unpredictability, which is what makes the hinge dominate
# while any metric is out of range and vanish once none is.
HINGE_SCALE = 3.0

INFEASIBLE = math.inf  # cost, so infeasible is +inf (this objective is MINIMISED)


def band_hinge(metrics, targets=None, moments=None, weights=None):
    """Weighted sum of squared z-distance OUTSIDE each band; 0 inside.

    Returns (total, per_metric). z is measured in corpus sigmas rather than
    band widths so the term is comparable across metrics whose bands happen to
    be wide or narrow for reasons of sample size rather than musical tolerance
    -- band width already encodes n (that is what `prec` measures), and using
    it here would let a poorly-resolved metric look cheap to violate.

    Metrics absent from `metrics` are skipped rather than penalised: absent
    means unmeasurable for this input (no drum track, constant velocity), and
    hitmetrics' whole convention is that unmeasured is not bad.
    """
    targets = TARGETS if targets is None else targets
    moments = CORPUS_MOMENTS if moments is None else moments
    weights = WEIGHTS if weights is None else weights
    per_metric, total = {}, 0.0
    for k, (lo, hi) in targets.items():
        if METRIC_ROLE.get(k) != "scored" or k not in metrics or k not in moments:
            continue
        v = metrics[k]
        excess = (lo - v) if v < lo else ((v - hi) if v > hi else 0.0)
        if excess <= 0:
            continue
        sigma = moments[k]["sigma"]
        if sigma <= 0:
            continue
        z = excess / sigma
        contribution = weights.get(k, 0.0) * z * z
        per_metric[k] = {"value": v, "band": (lo, hi), "z_outside": round(z, 4),
                         "cost": contribution}
        total += contribution
    return total, per_metric


def constraint_check(metrics, constraints=None):
    """Returns (ok, violations). A violation makes the candidate infeasible --
    see choice 1 in the module docstring."""
    constraints = CONSTRAINTS if constraints is None else constraints
    violations = {}
    for k, (lo, hi) in constraints.items():
        if k not in metrics:
            continue
        v = metrics[k]
        if not (lo <= v <= hi):
            violations[k] = {"value": v, "allowed": (lo, hi)}
    return (not violations), violations


def ppm_mean_ic(records, model, scale="major"):
    """Mean per-note information content in bits, from the multiple-viewpoint
    PPM model. This is the negative log-likelihood per note of the candidate
    under a model of the corpus, so lower means "moves more like these songs
    move". Returns None when there is nothing to score."""
    from ppm_surprisal import surprisal_curve  # local: heavy import, and this
    # module is useful for the hinge alone when no PPM model is available.
    curve = surprisal_curve(model, records, scale=scale)
    ics = [r["icCombined"] for r in curve if r.get("icCombined") is not None]
    if not ics:
        return None
    return sum(ics) / len(ics)


def evaluate(metrics, records=None, model=None, scale="major",
             hinge_scale=HINGE_SCALE, targets=None, moments=None,
             weights=None):
    """Score one candidate. Returns a dict, not a float, deliberately: a search
    that logs only the total cannot tell "rejected for an unsingable melody"
    from "slightly high surprisal", and those need different fixes.

    `total` is a COST -- minimise it. math.inf means infeasible.
    """
    ok, violations = constraint_check(metrics)
    # `targets` lets a caller score against SECTION_TARGETS instead of the
    # whole-track bands -- a 4-bar phrase is not a 3-minute track, and the
    # corpus measured the two separately. Phase 3.2's generator and Phase 5's
    # per-phrase beam search both need the section bands.
    hinge, hinge_detail = band_hinge(metrics, targets=targets, moments=moments,
                                     weights=weights)
    mean_ic = None
    if records is not None and model is not None:
        mean_ic = ppm_mean_ic(records, model, scale=scale)

    out = {
        "feasible": ok,
        "constraint_violations": violations,
        "band_hinge": hinge,
        "band_hinge_by_metric": hinge_detail,
        "n_metrics_out_of_band": len(hinge_detail),
        "ppm_mean_ic_bits": mean_ic,
        "hinge_scale": hinge_scale,
    }
    if not ok:
        out["total"] = INFEASIBLE
        out["why"] = ("infeasible: " + ", ".join(sorted(violations)) +
                      " -- a constraint is not tradeable, see METRIC_ROLE")
        return out

    total = hinge_scale * hinge
    if mean_ic is not None:
        total += mean_ic
    out["total"] = total
    out["why"] = ("in every band; objective is PPM plausibility alone"
                  if not hinge_detail else
                  f"{len(hinge_detail)} metric(s) out of band dominate the objective")
    return out


def evaluate_midi(path, model=None, melody_track=None):
    """Convenience path for a MIDI file on disk: run the real scorer for the
    metrics and riff_lift for the PPM records, so this cannot drift from what
    hitmetrics actually measures."""
    from hitmetrics import analyze
    from riff_lift import lift_midi_file
    res = analyze(path, melody_track=melody_track)
    records, meta = lift_midi_file(path, melody_track=melody_track)
    scale = "minor" if str(meta.get("mode", "")).startswith("min") else "major"
    out = evaluate(res["metrics"], records=records, model=model, scale=scale)
    out["file"] = path
    out["composite_score"] = res["composite_score"]
    return out


def load_model(path=DEFAULT_MODEL):
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        return json.load(fh)


def report(out):
    print(f"\n=== {out.get('file', '(candidate)')} ===")
    if not out["feasible"]:
        print(f"  INFEASIBLE -- {out['why']}")
        for k, v in sorted(out["constraint_violations"].items()):
            print(f"    {k} = {v['value']:.4f}, must be in {v['allowed']}")
        return
    ic = out["ppm_mean_ic_bits"]
    print(f"  band hinge        {out['band_hinge']:.5f}"
          f"   ({out['n_metrics_out_of_band']} metric(s) out of band)")
    print(f"  PPM mean IC       {'n/a' if ic is None else f'{ic:.4f} bits/note'}")
    print(f"  TOTAL COST        {out['total']:.4f}   (lower is better)")
    print(f"  {out['why']}")
    if out["band_hinge_by_metric"]:
        print(f"\n  {'metric':30} {'value':>10} {'band':>16} {'z out':>8} {'cost':>9}")
        for k, d in sorted(out["band_hinge_by_metric"].items(),
                           key=lambda kv: -kv[1]["cost"]):
            lo, hi = d["band"]
            print(f"  {k:30} {d['value']:10.3f} {f'{lo}-{hi}':>16} "
                  f"{d['z_outside']:8.2f} {d['cost']:9.5f}")
    if out.get("composite_score") is not None:
        print(f"\n  (reporting composite, unchanged by this module: "
              f"{out['composite_score']})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("midi", nargs="+")
    ap.add_argument("--melody-track", type=int, default=None)
    ap.add_argument("--model", default=DEFAULT_MODEL,
                    help="PPM model JSON (default data/ppm_model.json). Without "
                         "it the objective is the band hinge alone.")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    model = load_model(args.model)
    if model is None:
        print(f"[warn] no PPM model at {args.model}; "
              f"objective is the band hinge alone (build with "
              f"`python scripts/ppm_surprisal.py --build`)")
    results = []
    for path in args.midi:
        out = evaluate_midi(path, model=model, melody_track=args.melody_track)
        report(out)
        results.append(out)
    if args.json:
        with open(args.json, "w") as fh:
            json.dump(results, fh, indent=2, default=float)
        print(f"\nWrote {args.json}")
