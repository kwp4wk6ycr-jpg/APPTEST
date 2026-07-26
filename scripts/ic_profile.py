#!/usr/bin/env python3
"""
ic_profile.py -- the deviation engine: target an information-content SHAPE.

ROADMAP Phase 3.4, the project's founding thesis made executable:

    reward = predictability x one calibrated deviation

A trained PPM gives per-note information content directly, so the thesis can be
written down as a target IC profile instead of admired as a slogan. This module
measures what that profile actually is in the corpus, and scores a candidate
melody against it.

WHY THIS IS THE BEST ANTI-GOODHART DEFENCE IN THE PLAN
    Every other metric in the project constrains HOW MUCH of something a melody
    has. This one constrains WHERE it may live. A search can drive mean IC down
    by making everything predictable, and drive it up by making everything
    strange; it cannot satisfy a profile without putting the surprise in the
    right place. A quantity is gameable in one dimension; a shape is not.

WHAT THE ROADMAP ASSERTED, AND WHAT THE CORPUS SAYS
    The plan specified the target as "low mean IC, with exactly one spike per
    phrase-group placed at the phrase climax". Measured over 40 held-out corpus
    phrases of >= 5 notes, scored by a model that never saw them:

      CONFIRMED  a low baseline with a pronounced peak. Baseline IC p25/p50/p75
                 = 2.11 / 2.40 / 3.20 bits; peak p10/p50/p90 = 4.65 / 8.03 /
                 14.12. The peak sits at a median 2.98x the baseline. This half
                 of the thesis is real and measurable.

      CONFIRMED  and STRENGTHENED: the peak is INTERIOR in 38 of 40 phrases
                 (95%) -- never the last note, almost never the first -- and its
                 median position is 0.64, i.e. past the middle. The plan never
                 claimed this; the corpus volunteers it, and it is the most
                 reliable single fact in the measurement.

      REJECTED   "exactly one spike". Counting notes above baseline + 3 MAD
                 gives a median of 2 spikes per held-out phrase (3 in-sample);
                 exactly one occurs in 21% of phrases and ZERO in 25%. Peak
                 dominance over the runner-up -- (peak - 2nd) / (peak - base) --
                 has a median of 0.288, so the top note is not isolated, it
                 leads a cluster. A generator that enforced a single spike would
                 be enforcing something the corpus does not do.

      REJECTED   "placed at the phrase climax". The IC peak coincides with the
                 highest pitch of the phrase in 7 of 43 phrases (16%), against
                 roughly 8% by chance for a 12-note phrase. A real but weak
                 association, nothing like a rule. Melodic peak and surprise
                 peak are different events.

    So the target profile here has three measured components -- baseline level,
    peak-over-baseline, peak position -- plus one hard requirement, that the peak
    be interior. The thesis survives in a corrected form: predictability, then
    one pronounced late-and-interior deviation, NOT one isolated spike at the
    high note.

A CONFOUND THAT MUST BE STATED
    The PPM has no concept of a phrase boundary. Its context window runs across
    them, so a phrase-initial note is unpredictable partly because the model
    does not know a phrase just began -- ignorance, not musical surprise. That
    inflates IC at phrase starts and is one reason the interior requirement
    matters: it refuses to reward the model's own blind spot. Fixing it properly
    means adding a phrase-position viewpoint to ppm_surprisal, which is Phase 4
    territory (the form grammar is what defines the phrase in the first place).

WHY THE BANDS ARE MEASURED AT RUN TIME AND NOT PINNED HERE
    Absolute IC depends entirely on the model. The same corpus phrases measure
    a 0.35-bit baseline under a model trained on them and 2.40 bits under one
    that has not seen them -- a 7x difference from the training split alone. A
    hardcoded band would therefore silently become wrong the moment the shipped
    model is retrained (which ROADMAP 3.1 has already measured as worth doing).
    corpus_ic_profile() computes the bands from whatever model is in use, on
    held-out sections, every time. The cost is a few seconds; the alternative is
    a number that lies.
"""
import argparse
import json
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from nct_classify import PHRASE_GAP_BEATS, note_pitch
from norm_model import load_corpus_sections, prepare_section_records
from ppm_surprisal import (_note_ic_record, _sounded_sorted, held_out_split,
                           load_model, section_symbol_streams, train_ppm)

PHRASE_MIN_NOTES = 5
# Below this a "profile" is not a shape. A 4-note phrase has one interior note
# after excluding the first and last, so peak position carries no information.

MAD_SPIKE_K = 3.0
# Spike threshold in median-absolute-deviations above baseline, for the REPORTED
# spike count only. Nothing is scored against it -- the measurement above is why
# (the corpus does not produce exactly one).

BAND_LO_PCT, BAND_HI_PCT = 25, 75
# The measured bands are corpus interquartile ranges, the same p25/p75 convention
# derive_targets.py uses for every other band in the project. Not p20/p80: those
# bands come from a bootstrap over songs, this is a direct quantile over phrases.

PEAK_INTERIOR_PENALTY = 1.0
# One band-width of cost for a peak on the first or last note of a phrase. Equal
# to the largest penalty a single band miss can contribute before it saturates,
# so "surprise in the wrong place" is never cheaper than "surprise of the wrong
# size" -- which is the whole point of scoring a shape.


# ---------------------------------------------------------------------------
# Phrases and curves
# ---------------------------------------------------------------------------
def phrases_of(records, beats_per_bar, gap=PHRASE_GAP_BEATS):
    """Sounded-record indices grouped into phrases on the absolute beat axis.

    Same rule nct_classify.classify() uses -- a silence of >= PHRASE_GAP_BEATS
    ends a phrase -- deliberately, so "phrase" means one thing in this project.
    """
    pos = [(r["bar"] * beats_per_bar + r["beatInBar"],
            r["bar"] * beats_per_bar + r["beatInBar"] + r["durBeats"])
           for r in records]
    out, cur = [], []
    for i in range(len(records)):
        if cur and pos[i][0] - pos[cur[-1]][1] >= gap - 1e-9:
            out.append(cur)
            cur = []
        cur.append(i)
    if cur:
        out.append(cur)
    return out


def ic_curve(model, records, scale="major", beats_per_bar=4):
    """Per-note combined IC in bits, in onset order over sounded notes.

    Returns (ic, sounded_records). Uses ppm_surprisal's own per-note routine
    rather than a reimplementation, so the numbers here are the same numbers
    surprisal_curve() and search_objective.ppm_mean_ic() produce."""
    sounded = _sounded_sorted([r for r in records if not r.get("isRest")],
                              beats_per_bar)
    if not sounded:
        return [], []
    streams = section_symbol_streams(sounded, scale, beats_per_bar)
    ic = [_note_ic_record(model, streams, i, i)["icCombined"]
          for i in range(len(sounded))]
    return ic, sounded


def phrase_profile(ic, phrase, pitches):
    """The shape of one phrase's IC curve.

    baseline is the MEDIAN of every note except the peak -- not the mean, which
    the peak itself would drag upward, and not the minimum, which one very
    predictable note would set."""
    v = [ic[i] for i in phrase]
    pk = max(range(len(v)), key=lambda k: v[k])
    rest = [v[k] for k in range(len(v)) if k != pk]
    base = statistics.median(rest)
    spread = statistics.median([abs(x - base) for x in rest]) or 1e-9
    climax = max(range(len(phrase)), key=lambda k: pitches[phrase[k]])
    denom = max(len(v) - 1, 1)
    ordered = sorted(v, reverse=True)
    return {
        "n": len(v),
        "baseline": base,
        "peak": v[pk],
        "peakOverBase": v[pk] - base,
        "peakPos": pk / denom,
        "peakIsInterior": 0 < pk < len(v) - 1,
        "peakIsPitchClimax": pk == climax,
        "peakDominance": ((ordered[0] - ordered[1]) / max(v[pk] - base, 1e-9)
                          if len(ordered) > 1 else 1.0),
        "nSpikes": sum(1 for x in v if x > base + MAD_SPIKE_K * spread),
        "meanIC": sum(v) / len(v),
    }


def section_profiles(model, sections, names=None):
    """Per-phrase profiles over a corpus sections dict."""
    rows = []
    for name in (names if names is not None else sections):
        sec = sections[name]
        cl, scale, bpb = prepare_section_records(sec)
        ic, sounded = ic_curve(model, cl, scale, bpb)
        if not ic:
            continue
        pitches = [note_pitch(r, scale) for r in sounded]
        for ph in phrases_of(sounded, bpb):
            if len(ph) < PHRASE_MIN_NOTES:
                continue
            rows.append(phrase_profile(ic, ph, pitches))
    return rows


# ---------------------------------------------------------------------------
# The measured target
# ---------------------------------------------------------------------------
def _band(rows, key):
    v = sorted(r[key] for r in rows)
    if not v:
        return None
    def q(p):
        return v[min(len(v) - 1, int(len(v) * p / 100))]
    return (q(BAND_LO_PCT), q(BAND_HI_PCT))


def corpus_ic_profile(model=None, sections=None, holdout_only=True):
    """Measure the target profile from the corpus under `model`.

    holdout_only=True scores only sections the model never trained on. That is
    not fastidiousness: in-sample IC is 7x lower here (0.35 vs 2.40 bits at the
    baseline), so an in-sample band would be a band around the model's own
    memorisation, and every generated melody would look wildly surprising
    against it.

    Pass model=None to train a fresh train/holdout pair, which is the only
    honest option when the model on disk was trained on everything.
    """
    sections = sections if sections is not None else load_corpus_sections()
    train, hold = held_out_split(sections, qc_only=True)
    if model is None:
        model = train_ppm(train, qc_only=True)
        scored = hold
    elif holdout_only:
        scored = hold
    else:
        scored = {n: s for n, s in sections.items() if s.get("qcPassed")}
    rows = section_profiles(model, scored)
    if not rows:
        raise RuntimeError("no corpus phrase reached PHRASE_MIN_NOTES")
    return {
        "nPhrases": len(rows),
        "holdoutOnly": bool(holdout_only),
        "baselineBand": _band(rows, "baseline"),
        "peakOverBaseBand": _band(rows, "peakOverBase"),
        "peakPosBand": _band(rows, "peakPos"),
        "peakInteriorRate": sum(1 for r in rows if r["peakIsInterior"]) / len(rows),
        # Reported, never scored -- see the module docstring on what the corpus
        # does NOT do.
        "medianSpikes": statistics.median([r["nSpikes"] for r in rows]),
        "exactlyOneSpikeRate": sum(1 for r in rows if r["nSpikes"] == 1) / len(rows),
        "peakIsPitchClimaxRate": sum(1 for r in rows
                                     if r["peakIsPitchClimax"]) / len(rows),
        "medianPeakDominance": statistics.median([r["peakDominance"]
                                                 for r in rows]),
        "medianBaseline": statistics.median([r["baseline"] for r in rows]),
        "medianPeak": statistics.median([r["peak"] for r in rows]),
    }


# ---------------------------------------------------------------------------
# Scoring a candidate
# ---------------------------------------------------------------------------
def _hinge(x, band):
    """Band-width-normalised one-sided distance outside a band; 0 inside.

    Same shape search_objective.band_hinge uses, so a profile cost and a metric
    cost are in comparable units and neither silently dominates."""
    lo, hi = band
    width = max(hi - lo, 1e-9)
    if x < lo:
        return (lo - x) / width
    if x > hi:
        return (x - hi) / width
    return 0.0


def profile_cost(records, model, scale="major", profile=None, beats_per_bar=4):
    """How far a melody's IC shape is from the corpus's.

    Cost is a MEAN over phrases, not a sum, so a long melody is not penalised
    for having more phrases -- and a generator cannot lower it by writing fewer,
    longer phrases either, because each phrase is scored on its own shape.

    Returns a dict with the per-phrase detail. A bare float would make
    "surprise in the wrong place" indistinguishable from "surprise of the wrong
    size", and those call for different fixes.
    """
    profile = profile or corpus_ic_profile(model)
    ic, sounded = ic_curve(model, records, scale, beats_per_bar)
    if not ic:
        return {"cost": None, "phrases": [], "why": "no sounded notes"}
    pitches = [note_pitch(r, scale) for r in sounded]
    rows, costs = [], []
    for ph in phrases_of(sounded, beats_per_bar):
        if len(ph) < PHRASE_MIN_NOTES:
            continue
        p = phrase_profile(ic, ph, pitches)
        terms = {
            "baseline": _hinge(p["baseline"], profile["baselineBand"]),
            "peakOverBase": _hinge(p["peakOverBase"],
                                   profile["peakOverBaseBand"]),
            "peakPos": _hinge(p["peakPos"], profile["peakPosBand"]),
            "peakInterior": (0.0 if p["peakIsInterior"]
                             else PEAK_INTERIOR_PENALTY),
        }
        p["terms"] = terms
        p["cost"] = sum(terms.values())
        rows.append(p)
        costs.append(p["cost"])
    if not costs:
        return {"cost": None, "phrases": [],
                "why": (f"no phrase reached {PHRASE_MIN_NOTES} notes -- an IC "
                        f"SHAPE is undefined, so this is reported as unscorable "
                        f"rather than as a cost of 0")}
    worst = max(rows, key=lambda r: r["cost"])
    return {
        "cost": sum(costs) / len(costs),
        "nPhrases": len(rows),
        "phrases": rows,
        "meanIC": sum(ic) / len(ic),
        "worstPhraseTerms": worst["terms"],
        "why": ("every phrase matches the corpus IC shape"
                if max(costs) == 0 else
                "worst phrase misses on: " + ", ".join(
                    k for k, v in worst["terms"].items() if v > 0)),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def report_profile(prof):
    print(f"corpus IC profile -- {prof['nPhrases']} phrases "
          f"({'held-out only' if prof['holdoutOnly'] else 'IN-SAMPLE, biased'})")
    print(f"  baseline IC band       {_fmt(prof['baselineBand'])}  "
          f"(median {prof['medianBaseline']:.3f})")
    print(f"  peak - baseline band   {_fmt(prof['peakOverBaseBand'])}  "
          f"(median peak {prof['medianPeak']:.3f})")
    print(f"  peak position band     {_fmt(prof['peakPosBand'])}")
    print(f"  peak is interior       {prof['peakInteriorRate']:.1%} of phrases "
          f"-- scored as a hard requirement")
    print("  REPORTED, NOT SCORED (the roadmap asserted these; the corpus "
          "does not do them):")
    print(f"    median spikes/phrase       {prof['medianSpikes']:.1f} "
          f"(exactly one in {prof['exactlyOneSpikeRate']:.1%})")
    print(f"    peak IS the pitch climax   {prof['peakIsPitchClimaxRate']:.1%}")
    print(f"    median peak dominance      "
          f"{prof['medianPeakDominance']:.3f} (1.0 = an isolated spike)")


def _fmt(band):
    return f"[{band[0]:.3f}, {band[1]:.3f}]" if band else "[unmeasurable]"


def main(argv=None):
    ap = argparse.ArgumentParser(description="measure or apply the IC profile")
    ap.add_argument("--measure", action="store_true",
                    help="measure the corpus profile and print it")
    ap.add_argument("--in-sample", action="store_true",
                    help="measure on training sections too (shows the bias)")
    ap.add_argument("--score-json",
                    help="score a melody_gen --out-json file against the profile")
    ap.add_argument("--out-json", help="write the measured profile here")
    a = ap.parse_args(argv)

    if a.score_json:
        with open(a.score_json) as fh:
            payload = json.load(fh)
        records = payload["records"]
        scale = payload.get("info", {}).get("scale", "major")
        prof = corpus_ic_profile(None)
        out = profile_cost(records, load_model(), scale=scale, profile=prof)
        report_profile(prof)
        print(f"\ncandidate: {out['nPhrases']} scorable phrases, "
              f"mean IC {out['meanIC']:.3f}, profile cost {out['cost']:.4f}")
        print(f"  {out['why']}")
        for i, p in enumerate(out["phrases"]):
            print(f"    phrase {i} ({p['n']} notes): baseline "
                  f"{p['baseline']:.3f} peak {p['peak']:.3f} "
                  f"pos {p['peakPos']:.2f} interior {p['peakIsInterior']} "
                  f"cost {p['cost']:.3f}")
        return 0

    prof = corpus_ic_profile(None if not a.in_sample else load_model(),
                             holdout_only=not a.in_sample)
    report_profile(prof)
    if a.out_json:
        with open(a.out_json, "w") as fh:
            json.dump(prof, fh, indent=2)
        print(f"  wrote {a.out_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
