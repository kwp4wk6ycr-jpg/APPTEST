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

    The flat-root labels (`bIII`, `bVI`, `bVII`) are now EMITTED, as mode
    mixture -- see BORROWED_LABELS. They were excluded on the grounds that they
    need a `chordBorrowed` value a root degree alone cannot give, which was
    true; the missing piece was the mapping, not the capability, and
    chord_pc_factors() has always built them correctly once told the mode.
    The rate comes from the corpus rather than from excluded_prior_mass(),
    because the prior pools major and minor songs and in a minor key those three
    degrees are diatonic -- see corpus_borrowed_rate().

    Applied (secondary-dominant) chords and the prior's `other` bucket are still
    excluded, and `II` is the largest single label in the prior that this module
    will not write. That one is not a mapping gap: the renderer does not
    tonicize, so an applied chord would sound identical to the diatonic chord on
    the same root. See the note above BORROWED_LABELS.
    excluded_prior_mass() reports exactly how much of the prior that still costs.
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
    """Observed per-bar chord BACKBONES, as tuples of degree Roman numerals.

    A section contributes a loop for each aligned `bars`-bar window in which
    every bar has a chord SOUNDING in it and every chord is diatonic (no
    borrowed/applied). Leading and trailing rests are trimmed first; an interior
    rest still disqualifies the section. Windows are non-overlapping so one long
    section cannot dominate the population with `n_bars` near-identical shifts of
    itself.

    "SOUNDING IN IT" USED TO MEAN "STARTING IN IT", AND THAT DISCARDED 37% OF THE
    VOCABULARY. A chord held across a barline starts in one bar and sounds
    through the next, so the bar it is held into has no entry of its own; the
    window test read that as a hole and threw the window away. 32 of 86 usable
    4-bar windows went that way, and the loops lost were exactly the ones with a
    held chord in them -- ('I','I','vi','vi'), ('IV','I','I','ii'),
    ('ii','ii','V','V'). The generator was then faithfully reproducing a
    vocabulary filtered to windows where the chord changes on every single
    downbeat, which is what a listener reported as "no harmonic rhythm" on the
    round-3 kit. See DECISIONS §13.15 and _merge_held().

    THE SONG-CONCENTRATION GUARD IS ABOUT SECTIONS AND THERE IS NO EQUIVALENT
    FOR SONGS, so the vocabulary is still narrower than 30 songs suggests: 86
    windows from 9 songs, the top song 28% of the population and the top two 45%.
    Every generated song's harmony is drawn from that. It was 54 windows from 6
    songs at 44%/69% before the held-chord fix above, and DECISIONS §13.5 said
    the remedy was more qc-passed corpus rather than a change here. That was
    wrong on both counts: a third of the population was being discarded by this
    function, and recovering it widened the vocabulary AND the song spread. More
    corpus is still the larger remedy; it was not the only one.

    ONE CHORD PER BAR IS A CHOICE HERE, NOT A PROPERTY OF THE CORPUS. 12.7% of
    qc-passed major 4/4 bars carry more than one chord, and this function keeps
    only the bar's FIRST chord -- 46 of 306 events (15.0%) do not appear in the
    returned loops. That used to happen via a bare `setdefault` while the
    docstring claimed multi-chord bars were skipped entirely; neither was true,
    and the discarded events were invisible.

    The flattening is retained deliberately: the loop is the harmonic BACKBONE
    that repeats, and a passing chord on beat 3 is ornament on top of it, not a
    fifth member of a four-bar loop. What changed is that the ornament is now
    measured instead of dropped -- see corpus_harmonic_rhythm(), which reads the
    same events this function discards.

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
        chords = list(sec.get("chords") or [])
        # EDGE RESTS ARE TRIMMED, INTERIOR RESTS STILL REJECT THE SECTION.
        # Every chord rest in the qc-passed major corpus -- all 8 of them, in 8
        # different sections -- is either the first event or the last, never in
        # between: a section whose harmony enters a bar late, or drops out at
        # the end. Rejecting the whole section for one of those threw away 8
        # sections of loop vocabulary, more than borrowed (+1) and applied (+2)
        # combined, and none of it for a reason to do with the progression.
        # A rest in the MIDDLE is a different thing -- a hole in the loop -- and
        # still disqualifies the section, because there is no evidence here for
        # what to do with one.
        trimmed_lead = False
        while chords and chords[0].get("isRest"):
            chords.pop(0)
            trimmed_lead = True
        while chords and chords[-1].get("isRest"):
            chords.pop()
        if not chords:
            continue
        # Re-base to where the harmony actually starts, but ONLY for a section
        # whose leading rest was just removed. Those rests occupy the whole of
        # bar 0 with the first chord on bar 1, so keeping the original numbering
        # would leave bar 0 empty and slide every non-overlapping window one bar
        # off the loop the section really plays.
        #
        # Re-basing unconditionally is tempting and wrong. 12 rest-free sections
        # also have their first chord on bar 1 -- harmony entering late with no
        # rest event written -- and shifting those too would change the loop
        # vocabulary every earlier result was computed against, as a silent
        # passenger on a rest fix. Whether they should be re-based as well is a
        # real question and an unmeasured one; it is recorded, not answered.
        base = int((chords[0]["beat"] - 1) // num) if trimmed_lead else 0
        per_bar = {}
        ok = True
        for ch in chords:
            if ch.get("isRest") or ch.get("borrowed") or ch.get("applied"):
                ok = False
                break
            bar = int((ch["beat"] - 1) // num) - base  # chords are 1-based on disk
            root = ch.get("root")
            if root is None or not 1 <= root <= 7:
                ok = False
                break
            # Explicit head-of-bar, so the 15% of events this drops is a stated
            # policy with a name rather than a side effect of setdefault().
            if bar not in per_bar:
                per_bar[bar] = label_for(root, mode)
        if not ok or not per_bar:
            continue
        n_bars = max(per_bar) + 1
        # A BAR WITH NO CHORD EVENT OF ITS OWN IS A HELD CHORD, NOT A HOLE.
        # `per_bar` only has a key for a bar in which a chord STARTS, so the
        # second bar of a two-bar chord is missing from it -- and the window
        # test below used to read that as a gap and discard the whole window.
        # That threw away 32 of the 86 otherwise usable 4-bar windows, 37%, and
        # every one of them for the same reason: a chord the songwriter held.
        held, cur = dict(per_bar), None
        for b in range(n_bars):
            if b in held:
                cur = held[b]
            elif cur is not None:
                held[b] = cur
        # `cur` starts as None rather than per_bar[0] deliberately: a section
        # whose harmony enters after bar 0 has nothing to carry forward, and
        # those bars stay missing so the window is still dropped.
        for start in range(0, n_bars - bars + 1, bars):
            win = [held.get(start + k) for k in range(bars)]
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
    which is what "the surprise chord" means operationally.

    THE PRIOR IS EVENT-LEVEL AND THE LOOP IS BAR-LEVEL, so adjacent bars holding
    the same chord are COLLAPSED before scoring. A held chord is one event in the
    corpus, and charging it a self-transition scores it against a probability the
    corpus representation never had a chance to express: P(V|V) is 0.020 because
    a two-bar V is written as one V, not as V followed by V. Uncollapsed,
    ['I','I','V','V'] costs 3.27 bits against ['I','IV','V','vi']'s 2.50 -- so
    sample_loop's min(meanBits) would reject every held loop on sight, and the
    held loops corpus_loops() now returns would be vocabulary the selector can
    see but will never pick. Collapsed, it is the progression I->V at 1.37 bits,
    which is what it actually is.

    A loop that collapses to ONE chord has no transitions at all, and scoring it
    0.0 would make a four-bar vamp maximally idiomatic and win every selection.
    It falls back to that chord's unigram surprisal instead -- 4.75 bits for ii
    against a typical loop's 2.5 -- so a vamp is scoreable, comparable, and not
    free."""
    prior = prior or load_prior()
    seq = [lbl for i, lbl in enumerate(loop) if i == 0 or lbl != loop[i - 1]]
    if len(seq) > 1 and seq[0] == seq[-1]:
        seq = seq[:-1]      # the wrap-round transition is a hold too
    n = len(seq)
    if n == 1:
        uni = prior["unigram"]
        total = sum(uni.values()) or 1.0
        p = max(uni.get(seq[0], 0.0) / total, PRIOR_FLOOR)
        return {"meanBits": -math.log(p, 2), "transitions": [], "worst": None}
    if n < 1:
        return {"meanBits": 0.0, "transitions": [], "worst": None}
    trans = []
    for i in range(n):
        a, b = seq[i], seq[(i + 1) % n]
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
    # Borrowed first: it can change WHICH degree a slot holds, and quality is
    # conditioned on degree. Sampling quality first would condition on the
    # degree the slot was about to stop having.
    labels, borrowed = sample_borrowed(rng, list(best), prior=prior, mode=mode)
    quality = sample_qualities(rng, labels)
    rhythm = sample_harmonic_rhythm(rng, len(labels))
    schedule = chord_schedule(labels, quality, rhythm, prior=prior, rng=rng,
                              mode=mode, borrowed=borrowed)
    return {
        "loop": labels,
        # The loop as the corpus had it, before mixture. Kept so corpusCount and
        # meanBits below stay attributable to a progression that was actually
        # observed rather than to one this function invented.
        "diatonicLoop": list(best),
        "borrowed": borrowed,
        "nBorrowed": sum(1 for b in borrowed if b),
        # Same reasoning as `quality` below: sampled here so every path that
        # gets a loop gets its rhythm, and a caller that ignores it degrades to
        # one chord per bar rather than to a KeyError.
        "rhythm": rhythm,
        "schedule": schedule,
        "nChords": len(schedule),
        "nSplitBars": sum(1 for r in rhythm if len(r) > 1),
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
        row = by.get(_degree_of_any(label))
        out.append(TRIAD if not row
                   else (SEVENTH if rng.random() < row[SEVENTH] else TRIAD))
    return out


def _degree_of(label):
    return ROMAN.index(label.upper()) + 1


# ---------------------------------------------------------------------------
# Borrowed chords (mode mixture)
# ---------------------------------------------------------------------------
BORROWED_MODE = "minor"
# Label -> the scale degree it is written on. All four are built by
# chord_pc_factors() from the borrowed mode's scale, verified in a major key
# with tonic C: bIII -> Eb G Bb, bVI -> Ab C Eb, bVII -> Bb D F, iv -> F Ab C.
BORROWED_LABELS = {"bIII": 3, "iv": 4, "bVI": 6, "bVII": 7}

# APPLIED (SECONDARY-DOMINANT) CHORDS ARE DELIBERATELY NOT HERE, and the reason
# is that emitting them today would be a lie. `II` carries 6.2% of the chord
# prior's unigram mass and is the single largest excluded label, but
# hookpad_to_midi.py does not model tonicization -- it prints
#
#     WARNING: chord has 'applied'=5 (secondary function); rendering as a plain
#     diatonic/borrowed chord on the written root
#
# and chord_pc_factors() matches it on purpose so analysis agrees with what
# sounds. Measured: degree 2 with applied=5 returns [2, 5, 9] (D F A, a plain
# ii) where V/V in C is D F# A. So a generated applied chord would be a
# diatonic triad wearing a label -- it would move the chord-prior score without
# changing a single pitch. Doing it properly means teaching the RENDERER to
# tonicize, which changes how the corpus itself is rendered and analysed, and
# that is a different change with its own verification burden.
_BORROWED_CACHE = {}


def corpus_borrowed_rate(path=CORPUS_PATH, beats_per_bar=4, mode="major",
                         qc_only=True):
    """How often a major-key section borrows, measured mode-correctly.

    THE PRIOR OVERSTATES THIS AND MUST NOT BE USED FOR IT. excluded_prior_mass()
    reports 17.8% of unigram mass on bIII/bVI/bVII/II/other, and the arithmetic
    is right, but the prior pools major and minor songs -- its unigram carries
    `i`, `iv`, `v`, `III` and `VII` alongside `I` and `IV`. In a minor-key song
    bIII, bVI and bVII are diatonic, not borrowed, so attributing that mass to
    major-key borrowing counts ordinary minor-key writing as mixture.

    Measured on qc-passed major 4/4 sections instead: 13 of 481 chord events
    (2.70%) are borrowed, and every one of them is a minor iv. n is small and
    concentrated -- two songs -- so the RATE is taken from here and the CHOICE
    of which borrowed chord fits a given context is left to the bigram prior,
    which has full coverage (16 outgoing and 16 incoming transitions for each of
    bIII, bVI and bVII).
    """
    key = (path, beats_per_bar, mode, qc_only)
    if key in _BORROWED_CACHE:
        return _BORROWED_CACHE[key]
    with open(path) as fh:
        data = json.load(fh)
    total = borrowed = 0
    by_degree = collections.Counter()
    for sec in data["sections"].values():
        if qc_only and not sec.get("qcPassed"):
            continue
        keys = sec.get("keys") or [{}]
        if (keys[0].get("scale") or "major") != mode:
            continue
        meters = sec.get("meters") or [{}]
        if ((meters[0].get("beatUnit") or 1) != 1
                or (meters[0].get("numBeats") or beats_per_bar)
                != beats_per_bar):
            continue
        for ch in sec.get("chords") or []:
            total += 1
            if ch.get("borrowed"):
                borrowed += 1
                by_degree[ch.get("root")] += 1
    out = {"rate": borrowed / total if total else 0.0,
           "nBorrowed": borrowed, "nEvents": total,
           "byDegree": dict(by_degree)}
    _BORROWED_CACHE[key] = out
    return out


def sample_borrowed(rng, loop, prior=None, rate=None, mode="major"):
    """One borrowed-mode flag per chord in `loop`: BORROWED_MODE or None.

    The rate comes from the corpus and the CHOICE from the prior. A slot that
    borrows is relabelled to whichever of BORROWED_LABELS the bigram prior likes
    best after the previous chord, so mixture lands where the corpus's
    transition statistics say it belongs rather than uniformly at random.

    Returns (labels, borrowed) -- the loop with substitutions applied, and the
    parallel flags. The loop itself changes because a borrowed chord sits on a
    different degree from the one it replaces.
    """
    prior = prior or load_prior()
    if rate is None:
        rate = corpus_borrowed_rate(mode=mode)["rate"]
    labels, flags = list(loop), [None] * len(loop)
    for i in range(len(labels)):
        if rng.random() >= rate:
            continue
        prev = labels[i - 1] if i else labels[-1]
        row = prior["bigram"].get(prev) or {}
        best = max(sorted(BORROWED_LABELS),
                   key=lambda lbl: row.get(lbl, 0.0))
        labels[i], flags[i] = best, BORROWED_MODE
    return labels, flags


def _degree_of_any(label):
    """Degree for a diatonic OR borrowed label."""
    if label in BORROWED_LABELS:
        return BORROWED_LABELS[label]
    return ROMAN.index(label.upper()) + 1


# ---------------------------------------------------------------------------
# Harmonic rhythm
# ---------------------------------------------------------------------------
WHOLE_BAR = (0.0,)
_RHYTHM_CACHE = {}


def corpus_harmonic_rhythm(path=CORPUS_PATH, beats_per_bar=4, mode="major",
                           qc_only=True):
    """How often a bar carries more than one chord, and where the extra ones go.

    THE MODEL IS TWO-LEVEL BECAUSE A ONE-LEVEL MODEL IS REJECTED AT p=0.0001.
    Pooled, 33 of 260 qc-passed major 4/4 bars split (12.7%), and the obvious
    thing to do is flip a 12.7% coin per bar. That is wrong, and measurably:

        sections with no split bar at all   observed 20 of 30
                                            expected 10.08 under independent bars
        P(>= 20 split-free | independent)   0.0001  (Monte Carlo, N=200,000)

    Splitting clusters by section. 20 of 30 sections never do it; the 10 that do
    split 35.5% of their bars, and 'i-had-some-help' does it in all three of its
    sections (57%, 50%, 57%) -- a song-level habit, not a per-bar accident.
    Sampling one pooled rate would give every generated song a little
    syncopation and no song a lot, which is the one shape the corpus never
    takes.

    So: P(this section splits at all) = 10/30, and then P(this bar splits |
    section splits) = 33/93, with the onset pattern drawn from what those bars
    actually did.

    REARTICULATION IS SEPARATE FROM THE PRIOR, for the same kind of reason. Of
    46 within-bar transitions, 8 (17.4%) repeat the same degree. The bigram
    prior gives self-transitions a mean of 1.3%, so drawing the second chord
    straight from it would produce that 13x too rarely -- P(>= 8 | prior) =
    1.4e-07. A chord restruck on beat 3 is a rhythmic event, and the prior only
    ever saw harmonic ones.

    n is small and stated: 30 sections, 260 bars, 33 splits, 46 within-bar
    transitions. The pattern vocabulary below is thin enough to name in full.
    """
    key = (path, beats_per_bar, mode, qc_only)
    if key in _RHYTHM_CACHE:
        return _RHYTHM_CACHE[key]
    with open(path) as fh:
        data = json.load(fh)
    n_sections = n_split_sections = 0
    split_bars = total_bars = 0
    bars_in_split_sections = 0
    patterns = collections.Counter()
    rearticulations = transitions = 0
    for sec in data["sections"].values():
        if qc_only and not sec.get("qcPassed"):
            continue
        keys = sec.get("keys") or [{}]
        if (keys[0].get("scale") or "major") != mode:
            continue
        meters = sec.get("meters") or [{}]
        num = meters[0].get("numBeats") or beats_per_bar
        if (meters[0].get("beatUnit") or 1) != 1 or num != beats_per_bar:
            continue
        per_bar, ok = collections.defaultdict(list), True
        for ch in sec.get("chords") or []:
            if ch.get("isRest") or ch.get("borrowed") or ch.get("applied"):
                ok = False
                break
            root = ch.get("root")
            if root is None or not 1 <= root <= 7:
                ok = False
                break
            per_bar[int((ch["beat"] - 1) // num)].append(ch)
        if not ok or not per_bar:
            continue
        n_sections += 1
        sec_splits = 0
        for chs in per_bar.values():
            total_bars += 1
            if len(chs) > 1:
                split_bars += 1
                sec_splits += 1
                patterns[tuple(round((c["beat"] - 1) % num, 3) for c in chs)] += 1
                for a, b in zip(chs, chs[1:]):
                    transitions += 1
                    rearticulations += int(a["root"] == b["root"])
        if sec_splits:
            n_split_sections += 1
            bars_in_split_sections += len(per_bar)
    if not total_bars:
        raise RuntimeError(f"no {mode} {beats_per_bar}/4 bars in {path}")
    out = {
        "sectionSplitRate": n_split_sections / n_sections,
        # Conditional on the section splitting at all. Dividing by total_bars
        # here instead would silently rebuild the pooled rate the Monte Carlo
        # above rejects.
        "barSplitRate": (split_bars / bars_in_split_sections
                         if bars_in_split_sections else 0.0),
        "rearticulationRate": (rearticulations / transitions
                               if transitions else 0.0),
        "patterns": patterns,
        "nSections": n_sections, "nSplitSections": n_split_sections,
        "nBars": total_bars, "nSplitBars": split_bars,
        "nTransitions": transitions,
    }
    _RHYTHM_CACHE[key] = out
    return out


_HOLD_CACHE = {}


def corpus_chord_hold_rate(path=CORPUS_PATH, beats_per_bar=4, mode="major",
                           qc_only=True):
    """How often a whole-bar-or-longer chord event outlives the bar it starts.

    51 of 218 corpus chord events that start on a downbeat and last a whole bar
    or more actually last TWO bars as a single sounding event. `chord_schedule`
    can emit zero of them, because it ends every event at the barline no matter
    what the corpus chord underneath it was doing -- a chord that should still
    be sounding on beat 1 of the next bar gets cut off and re-struck instead.

    This is NOT `corpus_harmonic_rhythm`'s split rate. That one measures extra
    chords packed INSIDE a bar (more events than the bar can hold); this one
    measures a single chord OUTLIVING the bar it started in (fewer events than
    the bars it spans). Nothing here says anything about mid-bar rearticulation
    or about chords that start off the downbeat -- those are outside this count.

    n: 30 sections, 251 downbeat chord events.
    """
    key = (path, beats_per_bar, mode, qc_only)
    if key in _HOLD_CACHE:
        return _HOLD_CACHE[key]
    with open(path) as fh:
        data = json.load(fh)
    one_bar = two_bar = other = reattack = 0
    for sec in data["sections"].values():
        if qc_only and not sec.get("qcPassed"):
            continue
        keys = sec.get("keys") or [{}]
        if (keys[0].get("scale") or "major") != mode:
            continue
        meters = sec.get("meters") or [{}]
        num = meters[0].get("numBeats") or beats_per_bar
        if (meters[0].get("beatUnit") or 1) != 1 or num != beats_per_bar:
            continue
        chords = sec.get("chords") or []
        ok = True
        for ch in chords:
            if ch.get("isRest") or ch.get("borrowed") or ch.get("applied"):
                ok = False
                break
            root = ch.get("root")
            if root is None or not 1 <= root <= 7:
                ok = False
                break
        if not ok or not chords:
            continue
        for i, ch in enumerate(chords):
            pos = (ch["beat"] - 1.0) % num
            if abs(pos - 0.0) > 1e-6:
                continue
            dur = (chords[i + 1]["beat"] - ch["beat"]
                   if i + 1 < len(chords) else num - pos)
            bars = dur / num
            if abs(bars - 1.0) < 1e-6:
                one_bar += 1
            elif abs(bars - 2.0) < 1e-6:
                two_bar += 1
            else:
                other += 1
        # A RE-ATTACK IS THE OTHER WAY TO SPEND TWO BARS ON ONE CHORD, and by
        # the time a loop reaches chord_schedule the two are indistinguishable:
        # corpus_loops() writes both as the same label on adjacent bars. This
        # is the rate that tells them apart.
        downbeats = [c for c in chords if abs((c["beat"] - 1.0) % num) < 1e-6]
        for a, b in zip(downbeats, downbeats[1:]):
            if (abs((b["beat"] - a["beat"]) - num) < 1e-6
                    and a.get("root") == b.get("root")):
                reattack += 1
    out = {
        "oneBar": one_bar, "twoBar": two_bar, "other": other,
        "reattack": reattack,
        "nDownbeat": one_bar + two_bar + other,
        "holdRate": (two_bar / (one_bar + two_bar)
                     if (one_bar + two_bar) else 0.0),
        # Given two adjacent bars on the same chord, P(the corpus held it)
        # rather than re-struck it on the second downbeat. This is the draw
        # chord_schedule makes; `holdRate` above is the unconditional rate and
        # is the figure to validate generated output against.
        "barHoldRate": (two_bar / (two_bar + reattack)
                        if (two_bar + reattack) else 0.0),
    }
    _HOLD_CACHE[key] = out
    return out


def sample_harmonic_rhythm(rng, n_bars, profile=None, section_splits=None):
    """Per-bar chord onset offsets, in beats from the bar line.

    Returns `n_bars` tuples. A section that does not split returns all
    WHOLE_BAR, which is byte-identical to the pre-harmonic-rhythm generator --
    and it is the majority outcome (20 of 30 corpus sections), so most output
    still looks exactly like it did.

    `section_splits` forces the section-level draw, which is what makes this
    testable: the two levels can be exercised independently.

    The emitted SECTION rate reads 28.7% against the corpus's 33.3%, and that
    gap is arithmetic rather than error: a 4-bar loop drawn at the 35.5% bar
    rate shows no split at all 1 - 0.827 = 17% of the time, so 0.333 x 0.827 =
    0.276 is what a correct sampler should emit at this length. It is also well
    inside the corpus figure's own 95% CI of [0.165, 0.502] -- 10 of 30 has a
    standard error of 8.6 points. It is NOT tuned up to close the gap, because
    dividing the rate by a manifestation probability would fit a correction to
    n=30 and make the section rate depend on loop length.
    """
    profile = profile or corpus_harmonic_rhythm()
    if section_splits is None:
        section_splits = rng.random() < profile["sectionSplitRate"]
    if not section_splits:
        return [WHOLE_BAR] * n_bars
    pats = list(profile["patterns"].elements())
    out = []
    for _ in range(n_bars):
        if pats and rng.random() < profile["barSplitRate"]:
            out.append(tuple(rng.choice(pats)))
        else:
            out.append(WHOLE_BAR)
    return out


def _passing_degree(rng, current, prior, mode="major"):
    """The next chord inside a bar, drawn from the bigram prior without self.

    Self-transition is handled by the caller at the measured 17.4%, so it is
    removed here rather than left in at the prior's 1.3% and double-counted.
    """
    # ORDER MATTERS AND diatonic_labels() IS A SET. Iterating it puts the
    # candidates in an order that changes with PYTHONHASHSEED, so the weighted
    # draw below lands somewhere different in every process: seed 11 composed
    # 473, 474 and 477 notes on three consecutive runs. Determinism is
    # load-bearing here -- search.family() states that a caller re-running with
    # the same seed must get the same family or the ear gate is comparing
    # different things. Sorted by degree, which is stable and musically ordered.
    diat = sorted((l for l in diatonic_labels(mode)
                   if l.upper() != current.upper()), key=_degree_of)
    row = prior["bigram"].get(current) or {}
    w = [max(row.get(l, 0.0), PRIOR_FLOOR) for l in diat]
    tot = sum(w)
    if tot <= 0:
        return rng.choice(diat)
    r, acc = rng.random() * tot, 0.0
    for label, weight in zip(diat, w):
        acc += weight
        if r <= acc:
            return label
    return diat[-1]


def chord_schedule(loop, qualities=None, rhythm=None, n_bars=None, prior=None,
                   rng=None, beats_per_bar=4, mode="major",
                   quality_profile=None, rearticulation_rate=None,
                   borrowed=None, hold_rate=None):
    """(bar, beat, durBeats, degree, quality) for every chord that sounds.

    This is the representation that replaces `loop[bar % len(loop)]`. That
    expression cannot express two chords in one bar -- it is not a lookup that
    needed extending, it is a lookup whose key was the wrong type. Everything
    downstream (the melody's chord_at, the voicing DP) now reads the schedule.

    With no `rhythm` the result is exactly one event per bar covering the whole
    bar, so every existing caller gets what it got before.
    """
    n_bars = n_bars or len(loop)
    quals = list(qualities) if qualities else [TRIAD] * len(loop)
    if rhythm is None:
        rhythm = [WHOLE_BAR] * n_bars
    if any(len(r) > 1 for r in rhythm):
        prior = prior or load_prior()
        rng = rng or random.Random(0)
        quality_profile = quality_profile or corpus_quality_profile()
        if rearticulation_rate is None:
            rearticulation_rate = corpus_harmonic_rhythm(
                beats_per_bar=beats_per_bar, mode=mode)["rearticulationRate"]
    # Needed unconditionally now: _merge_held draws even for an all-WHOLE_BAR
    # rhythm, which is the majority case and the one that sounded metronomic.
    rng = rng or random.Random(0)
    out = []
    bor_flags = list(borrowed) if borrowed else [None] * len(loop)
    for bar in range(n_bars):
        label = loop[bar % len(loop)]
        qual = quals[bar % len(quals)]
        bor = bor_flags[bar % len(bor_flags)]
        onsets = list(rhythm[bar % len(rhythm)]) or [0.0]
        ends = onsets[1:] + [float(beats_per_bar)]
        for k, (beat, end) in enumerate(zip(onsets, ends)):
            if k:
                if rng.random() >= rearticulation_rate:
                    # A passing chord is drawn diatonically: the borrowed rate
                    # was measured on chords the corpus WRITES, and inventing
                    # mixture on the ornament as well would emit it at a rate
                    # nobody measured.
                    label = _passing_degree(rng, label, prior, mode)
                    bor = None
                    row = quality_profile["byDegree"].get(_degree_of_any(label))
                    qual = (TRIAD if not row else
                            (SEVENTH if rng.random() < row[SEVENTH] else TRIAD))
            out.append({"bar": bar, "beat": float(beat),
                        "durBeats": float(end) - float(beat),
                        "degree": _degree_of_any(label), "label": label,
                        "quality": qual, "borrowed": bor})
    return _merge_held(out, rng, beats_per_bar, hold_rate)


def schedule_bars(schedule, beats_per_bar=4):
    """How many bars a schedule covers -- where its last event ENDS.

    `max(e["bar"]) + 1` is the obvious expression and it is wrong as soon as
    chords can be held: a hold that swallows the final bar removes that bar's
    event, so the schedule for a 4-bar loop whose last two bars merged reports
    3. Nothing raises. The loop simply wraps a bar early and every bar after it
    is written against a chord that is not sounding -- the same class of silent
    misalignment as the harmonyOffset note in compose.section_records().
    """
    return int(math.ceil(max(e["bar"] + e["durBeats"] / float(beats_per_bar)
                             for e in schedule) - 1e-9))


HOLD_MAX_BARS = 2
# The corpus never holds a chord longer. Measured over the 218 qc-passed major
# 4/4 downbeat chord events that last a whole bar or more: 167 last one bar, 51
# last two, and NOTHING lasts three or four. Without this cap a loop like
# ('ii','ii','ii','ii') -- which the corpus really does contain, four times --
# merges into a single 16-beat chord that no corpus song plays.


def _merge_held(events, rng, beats_per_bar, hold_rate):
    """Join a chord repeated on adjacent bars into ONE sounding event.

    This is where "no harmonic rhythm" was actually coming from. The listener's
    report on the round-3 kit was that the generated clips had none, and the
    measurement agreed: four of six had exactly one chord inter-onset interval,
    4.0 beats -- a chord attack on every downbeat and nowhere else, forever.
    The corpus does not do that. It holds chords, and a held chord is a bar with
    no attack in it at all.

    corpus_loops() writes a held chord as the same label on adjacent bars, and
    so does a genuine re-attack; the two are the same thing in a per-bar loop.
    `hold_rate` is the measured 51/62 = 82.3% that tells them apart -- see
    corpus_chord_hold_rate(). So this is a DRAW, not a rewrite: about one in six
    repeated bars still gets its downbeat struck again, which is what the corpus
    does.

    A split bar is never merged into or out of. Its head event is shorter than
    the bar, so the durBeats test below excludes it, and swallowing a bar whose
    whole point is that it carries an extra chord would undo Phase 13.3.

    NOT HANDLED: a hold across the loop boundary, i.e. the last bar tying into
    the first on repeat. The schedule is built for one pass of the loop and has
    no representation for an event that starts before it. Conservative -- it
    under-produces holds slightly rather than inventing one.
    """
    if hold_rate is None:
        hold_rate = corpus_chord_hold_rate(beats_per_bar=beats_per_bar
                                           )["barHoldRate"]
    out = []
    for e in events:
        prev = out[-1] if out else None
        if (prev is not None
                and abs(e["beat"]) < 1e-9
                and abs(e["durBeats"] - beats_per_bar) < 1e-9
                and abs(prev["beat"]) < 1e-9
                and prev["durBeats"] + e["durBeats"] <= HOLD_MAX_BARS * beats_per_bar + 1e-9
                and abs(prev["bar"] + prev["durBeats"] / beats_per_bar
                        - e["bar"]) < 1e-9
                and prev["label"] == e["label"]
                and prev["quality"] == e["quality"]
                and prev["borrowed"] == e["borrowed"]
                and rng.random() < hold_rate):
            prev["durBeats"] += e["durBeats"]
            continue
        out.append(dict(e))
    return out


def chord_at_for_loop(loop, qualities=None, schedule=None, beats_per_bar=4):
    """The `chord_at(bar, beat)` callable melody_gen.generate() expects.

    The degree comes from the loop and the quality from `qualities`, defaulting
    to triads so every existing caller is unaffected. Passing the quality
    through matters to the MELODY and not only to the accompaniment:
    chord_pc_factors() makes the 7th a chord tone, so under a seventh chord the
    sampler may write that degree on a strong beat without owing a resolution,
    which is exactly the freedom the corpus's 30.3% of sevenths gives a
    songwriter.

    The reader is TIME-INDEXED rather than bar-bucketed, because a chord that
    is held across a barline (see `corpus_chord_hold_rate`) leaves the bar it
    is held into with no event of its own. A bar-bucketed lookup answers that
    bar with an empty list, and `evs[0]` on an empty bucket is an IndexError --
    loud, but only if something actually reaches it, which a held chord does.
    """
    degrees = [_degree_of_any(lbl) for lbl in loop]
    quals = list(qualities) if qualities else [TRIAD] * len(degrees)
    if not schedule:
        return lambda bar, beat: (degrees[int(bar) % len(degrees)],
                                  quals[int(bar) % len(quals)], None)
    # With a schedule the melody must see the chord sounding AT that beat, not
    # the one that happens to head the bar. Getting this wrong is silent: the
    # melody would resolve its non-chord-tones against a chord that stopped
    # sounding on beat 2, and nothing downstream would raise.
    n_bars = schedule_bars(schedule, beats_per_bar)
    starts = sorted(((e["bar"] * beats_per_bar + e["beat"], e) for e in schedule),
                    key=lambda pair: pair[0])

    def chord_at(bar, beat):
        t = (int(bar) % n_bars) * beats_per_bar + beat
        hit = starts[0][1]
        for start, e in starts:
            if start <= t + 1e-9:
                hit = e
            else:
                break
        return hit["degree"], hit["quality"], hit.get("borrowed")
    return chord_at


# ---------------------------------------------------------------------------
# Realisation
# ---------------------------------------------------------------------------
BLOCK_REGISTER_CENTER = 60
# MIDI C4 -- the mean pitch a block voicing is octave-shifted toward, so the
# comp sits in a consistent register instead of wherever the root's tonic-
# relative pitch class happens to land.


def _block_pitches(pcf, tonic_midi, register_center=BLOCK_REGISTER_CENTER):
    """A root-position, close-position voicing: stacked thirds, no inversion.

    `pcf` is chord_pc_factors' output, root first, as (tonic-relative pc,
    factor). Each chord tone is placed in the lowest octave STRICTLY ABOVE the
    previous one, which turns the mod-12 pitch classes into an ascending stack
    of thirds -- adjacent gaps of 3 or 4 semitones, exactly what the corpus
    chord track does 93.9% of the time (DECISIONS 13.18). The whole stack is
    then octave-shifted so its mean sits near `register_center`.

    This is deliberately NOT voice_progression: the round-5 listening test was
    6/6 with harmony named as the tell every time, and the instruction was to
    return to block chords. The voice-leading DP's smooth inner parts and
    inversions are what the ear flagged as not-a-real-song; the corpus comp is
    block root-position triads with the root motion carried by a separate bass.
    """
    pitches = [tonic_midi + pcf[0][0]]
    for pc, _ in pcf[1:]:
        p = tonic_midi + pc
        while p <= pitches[-1]:
            p += 12
        pitches.append(p)
    mean = sum(pitches) / len(pitches)
    shift = round((register_center - mean) / 12.0) * 12
    return [p + shift for p in pitches]


def voice_loop(loop, melody_records, bpm=108, tonic_midi=60, scale="major",
               bars=None, beats_per_bar=4, qualities=None, schedule=None,
               offset=0, block=True):
    """Realise a loop as its chord track.

    `block` (default True) voices each chord as a root-position close stack of
    thirds via _block_pitches, independent of the melody -- the corpus comp
    style, chosen after the round-5 A/B scored 6/6 with harmony named as the
    tell every time (DECISIONS 13.19). `block=False` restores the Phase 3.3a
    voice-leading DP (leading-tone / chordal-7th resolution, parallel checks
    under the melody), kept for callers and tests that still want it."""
    from voice_leading import voice_progression
    spb = 60.0 / bpm
    n_bars = bars or (max(r["bar"] for r in melody_records) + 1
                      if melody_records else len(loop))
    # `offset` rotates the progression against the bar line, and it exists
    # because compose() rotates the MELODY's chord_at for a pickup bar. Both
    # sides must rotate or the section is written against chords that never
    # sound -- see the harmonyOffset note in compose.section_records().
    if schedule:
        # Tile the schedule out to n_bars: a 4-bar schedule under an 8-bar
        # section repeats, exactly as the loop did.
        span = schedule_bars(schedule, beats_per_bar)
        by_bar = collections.defaultdict(list)
        for e in schedule:
            by_bar[e["bar"]].append(e)
        plan = [dict(e, bar=b)
                for b in range(n_bars)
                for e in by_bar[(b + offset) % span]]
    else:
        plan = [{"bar": b, "beat": 0.0, "durBeats": float(beats_per_bar),
                 "degree": _degree_of_any(loop[(b + offset) % len(loop)]),
                 "quality": (qualities[(b + offset) % len(qualities)]
                             if qualities else TRIAD),
                 "borrowed": None}
                for b in range(n_bars)]
    events = []
    for e in plan:
        rec = {"chordRootSd": e["degree"], "chordType": e["quality"],
               "chordBorrowed": e.get("borrowed"), "chordApplied": None}
        pcf = chord_pc_factors(rec, scale)
        start = (e["bar"] * beats_per_bar + e["beat"]) * spb
        end = start + e["durBeats"] * spb
        if block:
            events.append((start, end, _block_pitches(pcf, tonic_midi)))
        else:
            # Root first: voice_progression treats pitches[0] as the root.
            pitches = ([tonic_midi + pcf[0][0]]
                       + [tonic_midi + pc for pc, _ in pcf[1:]])
            events.append([start, end, pitches])
    if block:
        return events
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
