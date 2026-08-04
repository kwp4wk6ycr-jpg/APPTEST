#!/usr/bin/env python3
"""
harmony_gen.py -- sample a chord loop from the corpus, then realise it.

ROADMAP Phase 3.3's other half. The voice-leading rules landed earlier (Phase
3.3a: the leading-tone and chordal-7th resolutions that were entirely absent,
plus the parallel check that inspected only the outer voices). What was still
missing is the thing that decides WHICH chords -- so `melody_gen.generate()` has
been taking `chord_at` as a parameter with a documented placeholder loop. This
supplies the real one.

TWO SOURCES, USED FOR TWO DIFFERENT JOBS
    PROPOSAL comes from this project's own corpus. `data/corpus_aligned.json`
    carries every QC-passed section's chord track, so the observed one-chord-
    per-bar loops can be read straight off it. These are real loops from real
    songs that passed this project's QC gate, conditioned on the section's own
    bar count.

    SELECTION comes from `data/chord_prior_2020s.json`, a Roman-numeral bigram
    model over the Chordonomicon dataset (~666k progressions). It knows which
    chord FOLLOWS which across a corpus three orders of magnitude larger than
    ours, which is exactly the judgement a 22-song corpus cannot make.

    Same propose-and-select shape melody_gen uses for rhythm, for the same
    reason: the small validated corpus proposes musically real material, and the
    large corpus decides which of it is idiomatic. Neither is asked to do the
    other's job, and no arithmetic combines two distributions over different
    sample spaces.

WHAT "ONE SURPRISE CHORD" MEANS HERE, MEASURED
    The founding thesis asks for one deliberate deviation per section. Phase 3.4
    measured that the corpus does NOT isolate its melodic deviations (median 2
    IC spikes per phrase, not 1), so this module does not force a single surprise
    either. It REPORTS the loop's least-likely transition under the bigram prior
    and its surprisal in bits, and `surprise_share()` gives the mass of the loop
    that the prior finds unusual. A caller that wants to select for one
    pronounced surprise can; nothing here asserts that the corpus demands it.

CASE CARRIES QUALITY, AND GETTING THAT WRONG IS SILENT
    The prior's labels are Roman numerals in the ordinary convention: UPPERCASE
    is major, lowercase is minor (`diatonic_major` in the file is
    `["I","ii","iii","IV","V","vi"]`, which settles it). The first version of
    this module labelled every corpus chord uppercase from its root degree alone
    and looked THAT up in the prior. It produced numbers -- 11 to 20 bits per
    transition -- and every one of them was the unseen-transition floor, because
    `I-ii-vi-IV` was being scored as `I-II-VI-IV`: a major II and a major VI,
    which in a major key are secondary dominants, not the diatonic chords the
    corpus actually had. A plausible-looking bits figure is exactly how that kind
    of mistake survives.

    Quality is therefore DERIVED, not assumed: nct_classify.chord_pc_factors()
    stacks diatonic thirds from the root in the section's own scale, and the
    label's case comes from whether that third is major or minor. Loops are
    tagged with the mode they were mined from and only used for a generation in
    the same mode, since the same degree is a different chord in the other one.

    The flat-root labels (`bIII`, `bVI`, `bVII`) and the prior's `other` bucket
    are excluded: they need a `chordBorrowed` value a root degree alone cannot
    give, and inventing one would put unverifiable chords into the generator.
    excluded_prior_mass() reports exactly how much of the prior that costs.
"""
import argparse
import collections
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from nct_classify import chord_pc_factors, note_pitch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS_PATH = os.path.join(ROOT, "data", "corpus_aligned.json")
PRIOR_PATH = os.path.join(ROOT, "data", "chord_prior_2020s.json")

ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII"]
# Degree index -> the uppercase stem. Case is applied afterwards from the chord's
# actual third (see label_for / the module docstring) -- the prior's labels
# encode quality and treating them as degree-only silently scores every diatonic
# minor chord as an unseen secondary dominant.

MAJ_THIRD = 4
# Semitones in a major third. norm_model.MAJ_THIRD, restated so this module does
# not import a norm-model just to read one integer.

TRIAD = 5
# nct_classify's chordType convention: 5 = a 3-note stack (a triad), 7 = 4-note.
# The corpus loops keep whatever type they were transcribed with; this is the
# fallback for a chord the loop reader could not type.

LOOP_PROPOSALS = 64
# Corpus loops sampled per call before selection. Small: the corpus only has a
# few hundred distinct loops of a given length, so this is a real fraction of the
# population rather than a token sample.

PRIOR_FLOOR = 1e-6
# Laplace-style floor for a transition the prior never saw, so an unseen
# transition costs a large finite number of bits instead of infinity. An
# infinite cost would make one unusual chord veto an otherwise good loop
# outright, which is precisely the "one calibrated deviation" the thesis wants
# to allow.


# ---------------------------------------------------------------------------
# Reading the two sources
# ---------------------------------------------------------------------------
def load_prior(path=PRIOR_PATH):
    with open(path) as fh:
        return json.load(fh)


def label_for(degree, scale):
    """The prior's label for a diatonic triad on `degree` in `scale`.

    Case from the chord's own third, computed by the same routine the analyser
    uses. A diminished triad (vii in major, ii in minor) has a minor third and so
    reads lowercase, which is what the prior's own label set does with it."""
    rec = {"chordRootSd": degree, "chordType": TRIAD,
           "chordBorrowed": None, "chordApplied": None}
    pcf = chord_pc_factors(rec, scale)
    third = (pcf[1][0] - pcf[0][0]) % 12
    stem = ROMAN[degree - 1]
    return stem if third == MAJ_THIRD else stem.lower()


def diatonic_labels(scale="major"):
    return {label_for(d, scale) for d in range(1, 8)}


def excluded_prior_mass(prior=None, scale="major"):
    """How much unigram mass sits on labels this module refuses to emit.

    Reported, not hidden: it is the honest size of the gap between what the
    prior knows and what the generator can write."""
    prior = prior or load_prior()
    uni = prior["unigram"]
    keep = diatonic_labels(scale) | diatonic_labels(
        "minor" if scale == "major" else "major")
    total = sum(uni.values())
    excluded = {k: v for k, v in uni.items() if k not in keep}
    return {
        "excludedLabels": sorted(excluded),
        "excludedMass": sum(excluded.values()) / total if total else 0.0,
        "keptMass": sum(v for k, v in uni.items() if k in keep) / total
                    if total else 0.0,
    }


def corpus_loops(path=CORPUS_PATH, bars=4, beats_per_bar=4, qc_only=True,
                 mode="major"):
    """Observed one-chord-per-bar loops, as tuples of degree Roman numerals.

    A section contributes a loop for each aligned `bars`-bar window in which
    every bar has exactly one sounding chord and every chord is diatonic (no
    borrowed/applied). Windows are non-overlapping so one long section cannot
    dominate the population with `n_bars` near-identical shifts of itself.

    `mode` filters to sections in that mode and fixes the label case, because the
    same degree is a different chord in the other one.
    """
    with open(path) as fh:
        data = json.load(fh)
    out = collections.Counter()
    for sec in data["sections"].values():
        if qc_only and not sec.get("qcPassed"):
            continue
        keys = sec.get("keys") or [{}]
        if (keys[0].get("scale") or "major") != mode:
            continue
        meters = sec.get("meters") or [{}]
        num = meters[0].get("numBeats") or beats_per_bar
        unit = meters[0].get("beatUnit") or 1
        if unit != 1 or num != beats_per_bar:
            continue          # a 12/8 loop is not a 4/4 loop; skip, don't fake
        per_bar = {}
        ok = True
        for ch in sec.get("chords") or []:
            if ch.get("isRest") or ch.get("borrowed") or ch.get("applied"):
                ok = False
                break
            bar = int((ch["beat"] - 1) // num)      # chords are 1-based on disk
            root = ch.get("root")
            if root is None or not 1 <= root <= 7:
                ok = False
                break
            per_bar.setdefault(bar, label_for(root, mode))
        if not ok or not per_bar:
            continue
        n_bars = max(per_bar) + 1
        for start in range(0, n_bars - bars + 1, bars):
            win = [per_bar.get(start + k) for k in range(bars)]
            if all(win):
                out[tuple(win)] += 1
    return out


# ---------------------------------------------------------------------------
# Scoring a loop
# ---------------------------------------------------------------------------
def transition_bits(prior, a, b):
    """-log2 P(b | a) under the bigram prior, floored (see PRIOR_FLOOR)."""
    row = prior["bigram"].get(a) or {}
    p = row.get(b)
    if not p:
        p = PRIOR_FLOOR
    return -math.log2(p)


def loop_score(loop, prior=None):
    """Bigram plausibility of a loop, wrapping round (loops repeat).

    Returns mean bits per transition plus the single least likely transition,
    which is what "the surprise chord" means operationally."""
    prior = prior or load_prior()
    n = len(loop)
    if n < 2:
        return {"meanBits": 0.0, "transitions": [], "worst": None}
    trans = []
    for i in range(n):
        a, b = loop[i], loop[(i + 1) % n]
        trans.append({"from": a, "to": b, "bits": transition_bits(prior, a, b)})
    worst = max(trans, key=lambda t: t["bits"])
    return {
        "meanBits": sum(t["bits"] for t in trans) / len(trans),
        "transitions": trans,
        "worst": worst,
    }


def surprise_share(loop, prior=None):
    """Fraction of a loop's total transition surprisal carried by its single
    least likely transition. 1/n means "evenly spread"; high means "one
    deviation and otherwise conventional" -- the founding thesis's shape,
    measured rather than imposed."""
    sc = loop_score(loop, prior)
    total = sum(t["bits"] for t in sc["transitions"])
    if total <= 0:
        return 0.0
    return sc["worst"]["bits"] / total


# ---------------------------------------------------------------------------
# Sampling
# ---------------------------------------------------------------------------
def sample_loop(rng, bars=4, loops=None, prior=None, prefer="idiomatic",
                mode="major"):
    """Propose corpus loops, select by the bigram prior.

    prefer='idiomatic' takes the lowest mean bits (the most conventional loop the
    corpus offers); prefer='surprise' takes the highest single-transition share,
    i.e. the loop that is conventional except in one place. The second is the
    founding thesis's shape and is offered as a CHOICE rather than a default,
    because 3.4 measured that the corpus does not consistently isolate its
    deviations.
    """
    loops = loops if loops is not None else corpus_loops(bars=bars, mode=mode)
    prior = prior or load_prior()
    if not loops:
        raise RuntimeError(f"no {bars}-bar diatonic loop in the corpus")
    population = list(loops.elements())
    picks = [tuple(rng.choice(population))
             for _ in range(min(LOOP_PROPOSALS, len(population)))]
    if prefer == "surprise":
        best = max(picks, key=lambda lp: surprise_share(lp, prior))
    else:
        best = min(picks, key=lambda lp: loop_score(lp, prior)["meanBits"])
    sc = loop_score(best, prior)
    quality = sample_qualities(rng, list(best))
    return {
        "loop": list(best),
        # Sampled here rather than by the caller so that every path which gets a
        # loop also gets its quality, and a caller that ignores it degrades to
        # triads instead of to a KeyError.
        "quality": quality,
        "nSevenths": quality.count(SEVENTH),
        "corpusCount": loops[best],
        "nDistinctLoops": len(loops),
        "meanBits": sc["meanBits"],
        "worstTransition": sc["worst"],
        "surpriseShare": surprise_share(best, prior),
        "prefer": prefer,
        "nProposals": len(picks),
    }


SEVENTH = 7
QUALITIES = (TRIAD, SEVENTH)
# What the generator can currently emit. The corpus also uses 9ths (2.5%),
# 11ths (2.8%) and one 13th, and chord_pc_factors() already realises 9ths --
# they are left out because the measured mass is small and because adding a
# colour the voice-leading rules have never been checked against is a different
# change from adding the one that is 30.3% of the corpus.

_QUALITY_CACHE = {}


def corpus_quality_profile(path=None):
    """P(chord quality | scale degree), measured from the validated corpus.

    THE CONDITIONING IS THE POINT, and the corpus is emphatic about it. Sampling
    sevenths at the pooled 30.3% rate would put them on iii as often as on ii,
    and the corpus does the opposite -- measured over 1,408 chord events in 30
    songs:

        degree   n     P(7th)     degree   n     P(7th)
          1     461    26.9%        5     210    36.2%
          2     150    49.3%        6     151    27.8%
          3      80    18.8%        7      58     5.2%
          4     298    31.2%

    ii takes a seventh nearly half the time and vii almost never -- a spread of
    9.5x that a pooled rate erases entirely.

    Restricted to QUALITIES and renormalised, so the 5.4% extension mass is
    redistributed onto the triad/seventh split for that degree rather than
    silently becoming triads. That slightly inflates sevenths (degree 7 reads
    6.8% here against a true 5.2%); the alternative under-states colour on the
    degrees that actually take it, and the distortion is stated rather than
    absorbed.
    """
    import glob
    key = path or "default"
    if key in _QUALITY_CACHE:
        return _QUALITY_CACHE[key]
    pattern = path or os.path.join(ROOT, "data", "validated_midis", "*.chords.json")
    counts = {}
    for f in sorted(glob.glob(pattern)):
        try:
            events = json.load(open(f))
        except (OSError, ValueError):
            continue
        for c in events:
            d, t = c.get("root_degree"), c.get("type")
            if d is None or t is None:
                continue
            counts.setdefault(int(d), collections.Counter())[int(t)] += 1
    prof = {}
    for d, row in counts.items():
        kept = {q: row.get(q, 0) for q in QUALITIES}
        tot = sum(kept.values())
        prof[d] = ({q: kept[q] / tot for q in QUALITIES} if tot
                   else {TRIAD: 1.0, SEVENTH: 0.0})
    if not prof:
        raise RuntimeError("no chord sidecars under data/validated_midis/")
    _QUALITY_CACHE[key] = {"byDegree": prof,
                           "n": sum(sum(r.values()) for r in counts.values())}
    return _QUALITY_CACHE[key]


def sample_qualities(rng, loop, profile=None):
    """One quality per chord in `loop`, drawn from P(quality | degree).

    Independent per chord on purpose: the corpus was not measured for
    quality-to-quality dependence, and inventing a chain here would be asserting
    a pattern nobody looked for. A degree the corpus never showed falls back to
    a triad, which is the conservative direction.
    """
    profile = profile or corpus_quality_profile()
    by = profile["byDegree"]
    out = []
    for label in loop:
        row = by.get(_degree_of(label))
        out.append(TRIAD if not row
                   else (SEVENTH if rng.random() < row[SEVENTH] else TRIAD))
    return out


def _degree_of(label):
    return ROMAN.index(label.upper()) + 1


def chord_at_for_loop(loop, qualities=None):
    """The `chord_at(bar, beat)` callable melody_gen.generate() expects.

    The degree comes from the loop and the quality from `qualities`, defaulting
    to triads so every existing caller is unaffected. Passing the quality
    through matters to the MELODY and not only to the accompaniment:
    chord_pc_factors() makes the 7th a chord tone, so under a seventh chord the
    sampler may write that degree on a strong beat without owing a resolution,
    which is exactly the freedom the corpus's 30.3% of sevenths gives a
    songwriter.
    """
    degrees = [_degree_of(lbl) for lbl in loop]
    quals = list(qualities) if qualities else [TRIAD] * len(degrees)
    return lambda bar, beat: (degrees[int(bar) % len(degrees)],
                              quals[int(bar) % len(quals)])


# ---------------------------------------------------------------------------
# Realisation
# ---------------------------------------------------------------------------
def voice_loop(loop, melody_records, bpm=108, tonic_midi=60, scale="major",
               bars=None, beats_per_bar=4, qualities=None):
    """Realise a loop with the voice_leading DP, under the generated melody.

    The DP is the whole reason Phase 3.3a mattered: it now knows about
    leading-tone and chordal-7th resolution and checks every voice pair for
    parallels, so handing it the melody actually buys something."""
    from voice_leading import voice_progression
    spb = 60.0 / bpm
    n_bars = bars or (max(r["bar"] for r in melody_records) + 1
                      if melody_records else len(loop))
    events = []
    for bar in range(n_bars):
        degree = _degree_of(loop[bar % len(loop)])
        qual = (qualities[bar % len(qualities)] if qualities else TRIAD)
        rec = {"chordRootSd": degree, "chordType": qual,
               "chordBorrowed": None, "chordApplied": None}
        pcf = chord_pc_factors(rec, scale)
        # Root first: voice_progression treats pitches[0] as the root.
        pitches = [tonic_midi + pcf[0][0]] + [tonic_midi + pc for pc, _ in pcf[1:]]
        start = bar * beats_per_bar * spb
        events.append([start, start + beats_per_bar * spb, pitches])
    melody = [(( r["bar"] * beats_per_bar + r["beatInBar"]) * spb,
               ((r["bar"] * beats_per_bar + r["beatInBar"]) + r["durBeats"]) * spb,
               tonic_midi + note_pitch(r, scale)) for r in melody_records]
    return voice_progression(events, melody)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="sample and score a chord loop")
    ap.add_argument("--bars", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--prefer", choices=("idiomatic", "surprise"),
                    default="idiomatic")
    ap.add_argument("--mode", choices=("major", "minor"), default="major")
    ap.add_argument("--top", type=int, default=8,
                    help="also list the N most common corpus loops")
    a = ap.parse_args(argv)

    prior = load_prior()
    ex = excluded_prior_mass(prior, scale=a.mode)
    loops = corpus_loops(bars=a.bars, mode=a.mode)
    print(f"corpus: {len(loops)} distinct {a.bars}-bar diatonic {a.mode} loops "
          f"from {sum(loops.values())} windows")
    print(f"prior: keeps {ex['keptMass']:.1%} of unigram mass; excludes "
          f"{ex['excludedMass']:.1%} on {ex['excludedLabels']} "
          f"(needs a chordBorrowed value a degree alone cannot give)")
    if a.top:
        print(f"  most common corpus loops:")
        for lp, n in loops.most_common(a.top):
            sc = loop_score(lp, prior)
            print(f"    {'-'.join(lp):<24} x{n:<4} "
                  f"{sc['meanBits']:.2f} bits/transition, worst "
                  f"{sc['worst']['from']}->{sc['worst']['to']} "
                  f"({sc['worst']['bits']:.2f})")
    out = sample_loop(random.Random(a.seed), bars=a.bars, loops=loops,
                      prior=prior, prefer=a.prefer, mode=a.mode)
    print(f"\nselected ({a.prefer}, best of {out['nProposals']}): "
          f"{'-'.join(out['loop'])}")
    print(f"  seen {out['corpusCount']}x in the corpus; "
          f"{out['meanBits']:.3f} bits/transition")
    w = out["worstTransition"]
    print(f"  least likely transition {w['from']}->{w['to']} at "
          f"{w['bits']:.2f} bits -- {out['surpriseShare']:.1%} of the loop's "
          f"total surprisal (even spread would be "
          f"{1 / len(out['loop']):.1%})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
