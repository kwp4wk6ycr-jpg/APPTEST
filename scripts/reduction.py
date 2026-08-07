#!/usr/bin/env python3
"""
scripts/reduction.py -- T8 of the v9 theory-first analyzer: GTTM/
Schenkerian-lite structural reduction (reports/theory_analysis_design.md
section 3.C, Tier 3).

Assigns every sounded note a per-note STRUCTURAL WEIGHT from documented,
theory-grounded factors, splits a melody into a SKELETON (structural
backbone) and SURFACE (ornamentation) by a documented cut rule, and tags
quirks -- deviation entries from norm_model.deviation_profile and/or frame
entries from schema_mine.riff_frames -- as 'structural' (the deviation
touches skeleton notes: the underlying line itself is unusual) or 'surface'
(the deviation touches only ornamental notes: a normal skeleton is decorated
unusually).  This is the difference between imitating a style and copying a
melody (design doc section 3.C).

----------------------------------------------------------------------------
1. STRUCTURAL WEIGHT -- factors and their provenance
----------------------------------------------------------------------------
Lerdahl & Jackendoff's *A Generative Theory of Tonal Music* (GTTM, 1983)
time-span reduction picks, within each time-span, a single "head" event by
jointly applying the Metrical Preference Rules (deeper metrical position =
more stable) and the Time-Span Reduction Preference Rules, principally
TSRPR 1-4, which prefer the event that is a member of the sounding harmony
(structurally/consonantly more stable) and, among ties, the more strongly
metrically accented or longer event.  Four factors are combined here, each
directly citable to that framework:

  (a) METRICAL WEIGHT -- reuses the project's existing 3-level accent
      convention (nct_classify.accent_rank / ACCENT_*: downbeat > strong
      beat > offbeat, itself citing legacy/compose_v8.py's velocity-accent tiers).
      This is GTTM's Metrical Preference Rules, operationalized exactly as
      the rest of the project already operationalizes them -- not a new
      hierarchy.

  (b) CHORD-TONE STATUS + CHORD FACTOR -- GTTM's TSRPR 1 ("of the possible
      choices for head of a time-span, prefer an event that is in the
      relevant harmony" -- consonance/stability). Root and fifth are the
      chord's structural pillars (the outer voices of any triadic
      stack -- root defines the harmony, fifth reinforces it without adding
      color); third and seventh carry the chord's quality/tension but are
      the notes voice-leading and reduction theory treat as more
      substitutable (e.g. a I chord's structural role survives a 3rd
      dropped far more readily than its root); 9th/11th/13th are
      color-tone extensions, present in the sonority but structurally the
      most dispensable stacked thirds; a non-chord-tone (nct_classify's
      isChordTone=False) is by definition NOT a member of the sounding
      harmony -- TSRPR 1's stability criterion is failed outright, so NCTs
      rank lowest. 'nochord' notes (isChordTone=None, no chord annotation)
      carry no harmonic-stability evidence at all and are conservatively
      scored at the NCT floor (rank 0) rather than assumed structural.

  (c) DURATION -- GTTM's durational accent (an event's length is itself an
      accent: TSRPR 4 prefers, among tied harmonic/metrical stability, the
      longer event; this is also Lerdahl & Jackendoff's general "length =
      accent" principle, independently well attested -- e.g. Povel &
      Essens 1985 treat long notes as accented in their accent-detection
      model). Longer notes are more structural.

  (d) PHRASE-BOUNDARY SALIENCE -- phrase-initial and phrase-final notes are
      elevated. Phrase segmentation reuses the SAME phrase-gap convention
      as nct_classify.classify (PHRASE_GAP_BEATS / rest-triggered breaks):
      not a new phrase model. Phrase edges carry structural salience for
      two independently documented reasons: phrase-initial notes anchor
      the melodic gesture (the point of departure GTTM's grouping structure
      treats as structurally privileged), and phrase-final notes carry the
      cadential/goal function (the note a phrase resolves onto -- the
      strongest-weighted position in Narmour's and Schellenberg's melodic-
      expectancy literature the design doc cites in section 3.B). Both
      ends, not just one, because a reduction that dropped a phrase's
      arrival note would defeat its own purpose.

COMBINATION RULE: a documented WEIGHTED SUM of the four factors, each first
normalized to [0, 1]:

    structuralWeight = W_METER  * normMeter
                      + W_CHORD * normChord
                      + W_DUR   * normDur
                      + W_PHRASE* phraseBonus

  normMeter  = accent_rank / 2                     (0, 0.5, 1)
  normChord  = chordFactorRank / 3                 (0, 1/3, 2/3, 1)
  normDur    = min(durBeats, DUR_CAP_BEATS) / DUR_CAP_BEATS
  phraseBonus= 1.0 if phrase-initial or phrase-final else 0.0

WEIGHTS (provenance, no unexplained magic numbers):
  W_METER = W_CHORD = 0.35 -- GTTM's time-span reduction is driven JOINTLY
      by metrical strength and harmonic (time-span) stability with neither
      rule made subordinate to the other (TSRPR 1-2 apply prior to, and on
      equal footing with, the Metrical Preference Rules in choosing a
      time-span head) -- so the two GTTM-primary factors get equal, and the
      largest, shares.
  W_DUR = 0.20 -- durational accent is GTTM's tie-breaking rule (TSRPR 4,
      invoked only among events already close in metrical/harmonic
      stability), so it is weighted below the two primary factors but
      still substantial (it is decisive for e.g. a syncopated long NCT vs a
      short chord tone).
  W_DUR + W_PHRASE + ... : all four weights sum to 1.0 so
      structuralWeight in [0, 1] is directly interpretable as a fraction of
      maximum possible structural salience.
  W_PHRASE = 0.10 -- the smallest weight: phrase-boundary salience is a
      binary bonus (not a graded criterion like the other three) that
      exists to guarantee phrase edges are not discarded by an unlucky
      combination of weak beat + non-chord-tone + short duration; it is a
      correction term, not a primary determinant, hence the smallest share.
  (0.35 + 0.35 + 0.20 + 0.10 = 1.00)

----------------------------------------------------------------------------
2. THE SKELETON/SURFACE CUT -- documented rule
----------------------------------------------------------------------------
A well-documented per-phrase weight-threshold reducer (task spec: acceptable
alternative to full iterative GTTM time-span reduction, citing GTTM for the
theory and stating the simplified span logic used here). Per phrase (the
SAME phrase segmentation used for factor (d) above -- one span per phrase,
not the full recursive GTTM span hierarchy):

    keep = ceil(REDUCTION_FRACTION * len(phrase))   notes (at least 1)

the `keep` HIGHEST-weight notes of the phrase become the SKELETON; ties
broken by earliest onset (deterministic); the rest are SURFACE.

REDUCTION_FRACTION = 0.5 (default, overridable): GTTM's own reduction depth
has no single "correct" cutoff -- the theory produces a NESTED hierarchy of
reductions, and the point at which "skeleton" stops and "surface" begins is
a modeling choice, not a fact to look up. 0.5 (the median split -- keep the
more-structural HALF of each phrase's notes) is the simplest unbiased
default consistent with the task's own framing ("skeleton vs surface", a
binary split): it does not build in an assumption that skeletons are sparse
or dense, and it is trivially auditable by hand. Exposed as `fraction` on
every public entry point so callers needing a different reduction depth
(sparser Schenkerian-style skeletons, or a denser near-surface skeleton) can
override it without touching the weighting itself.

----------------------------------------------------------------------------
3. QUIRK TAGGING -- the structural-vs-surface rule
----------------------------------------------------------------------------
A "quirk" (norm_model.deviation_profile entry or a schema_mine.riff_frames
shared/novel entry) is a STATISTIC about a class of notes, not a note index
-- so tagging first recovers its EVIDENCE NOTES (the riff notes that
instantiate the deviation) by parsing the quirk's own cell/key label back
against the classified record stream (MATCHING RULES below), then asks: is
ANY evidence note a skeleton note?

  ANY evidence note in the skeleton -> 'structural' (the deviation touches
      the backbone: the underlying line -- not just its decoration -- is
      unusual; a single unusual structural tone is enough to indict the
      skeleton, since the skeleton is by construction the sparser, load-
      bearing half of the phrase).
  ALL evidence notes are surface (and >=1 evidence note was found) ->
      'surface' (a normal skeleton, decorated with an unusual habit).
  NO evidence notes located in `records` -> 'unmatched' (reported, not
      silently dropped or guessed -- project rule: never trust an
      unmeasured claim).

This asymmetric (any-skeleton-note-wins) rule, not a majority vote, is
deliberate: "the underlying line itself deviates" is a claim that is true
the moment ONE skeleton note is implicated, regardless of how many surface
notes also happen to match the same statistical cell.

MATCHING RULES (how a quirk's cell/key maps back onto notes in `records`):

  norm_model kind 'sd_over_chord', cell "{label} over {romanNumeral}":
      evidence = sounded notes whose (sd, inflection) label matches AND
      whose sounding-chord roman-numeral label (norm_model.chord_label)
      matches. (Both halves of the cell are re-derived with norm_model's
      own functions -- no re-implementation of chord-context logic here.)

  norm_model kind 'modal_inflection', cell "{label} usage":
      evidence = sounded notes whose (sd, inflection) label matches,
      regardless of chord context (the cell itself is chord-context-free).

  norm_model kind 'nct_treatment':
      cell == 'chord-tone rate'      -> evidence = all chord-tone notes.
      cell == 'NCT resolution rate'  -> evidence = all real NCTs (nctType
                                          not in {None, 'nochord'}).
      cell starts 'NCT type: X'      -> evidence = notes with nctType == X.
      cell starts 'NCT on '          -> evidence = real NCTs whose metrical
                                          position (nct_classify.accent_name)
                                          matches the named position.

  schema_mine frame entries (identified by a 'key' field instead of
  'cell' -- schema_mine's shared/novel dict shape, see riff_frames()):
      evidence = every note in every window of `records` whose frame key
      (schema_mine.frame_key_from_records, reused verbatim -- the frame-key
      formula is not duplicated here) equals the quirk's key. Windows are
      built with the SAME chain/phrase logic schema_mine._prepare_stream
      uses (reused, not reimplemented) plus the note's index in `records`
      (schema_mine's own occurrence table only carries the first note's
      metrical class, not indices -- indices are recovered locally here).

Any quirk kind/cell shape not covered above is tagged 'unmatched' with a
note in its 'matchNote' field, rather than guessed at.

Public API:
    structural_weight(records, meter=(4,4), scale="major",
                       phrase_gap_beats=PHRASE_GAP_BEATS) -> weighted records
    reduce(records, meter=(4,4), scale="major",
           fraction=REDUCTION_FRACTION, phrase_gap_beats=...) -> dict
    tag_quirks(quirks, records, reduction, scale="major") -> tagged quirks

CLI:
    python3 scripts/reduction.py --track-v8     # skeleton of the first hook
    python3 scripts/reduction.py --integration  # deviation_profile -> tag_quirks smoke
"""

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nct_classify import (  # noqa: E402
    PHRASE_GAP_BEATS,
    accent_name,
    accent_rank,
    classify,
)
import norm_model as nm  # noqa: E402
import schema_mine as sm  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACK_V8 = os.path.join(ROOT, "data", "track_v8.mid")

# ---------------------------------------------------------------------------
# Constants (provenance in the module docstring, section 1 and 2)
# ---------------------------------------------------------------------------
W_METER, W_CHORD, W_DUR, W_PHRASE = 0.35, 0.35, 0.20, 0.10
assert abs((W_METER + W_CHORD + W_DUR + W_PHRASE) - 1.0) < 1e-9

FACTOR_STRUCTURAL_RANK = {
    "root": 3, "5th": 3,      # outer-voice pillars (docstring 1b)
    "3rd": 2, "7th": 2,       # quality/tension-defining, more substitutable
    "9th": 1, "11th": 1, "13th": 1,   # color extensions
}
NCT_RANK = 0          # not a chord member at all: TSRPR 1 fails outright
NOCHORD_RANK = 0       # no harmonic evidence: conservatively the NCT floor
MAX_CHORD_RANK = 3     # normalizes normChord to [0, 1]

DUR_CAP_BEATS = 4.0
# One bar's worth of quarter-note beats in the project's usual 4/4 corpus
# meter: GTTM's durational accent (TSRPR 4) is a WITHIN-time-span
# tie-breaker, not an unbounded scale -- a note already as long as a full
# bar is already maximally durationally accented relative to the pop
# melodic durations this project's corpus and generator actually produce
# (targets_v7/v8's calibrated note-duration ranges never approach a full
# bar for a single melody event), so capping here avoids one very long
# pedal tone mathematically swamping every other factor.

REDUCTION_FRACTION = 0.5
# Median per-phrase split -- see module docstring section 2 for the "no
# single correct GTTM cutoff" justification.


# ---------------------------------------------------------------------------
# Phrase segmentation -- SAME rule as nct_classify.classify's internal
# phrase splitting (rest record OR silence >= phrase_gap_beats), reused
# here (not duplicated logic-by-guesswork) because factor (d) and the
# reduction cut both need explicit phrase membership, which classify()
# does not expose.
# ---------------------------------------------------------------------------
def _segment_phrases(records, meter, phrase_gap_beats):
    beats_per_bar = float(meter[0])

    def onset(r):
        return float(r["bar"]) * beats_per_bar + float(r["beatInBar"])

    order = sorted(range(len(records)), key=lambda i: onset(records[i]))
    sounded = [i for i in order if not records[i].get("isRest")]
    rest_onsets = [onset(records[i]) for i in order if records[i].get("isRest")]

    ends = {i: onset(records[i]) + float(records[i]["durBeats"]) for i in sounded}
    phrases, cur = [], []
    for i in sounded:
        if cur:
            prev = cur[-1]
            gap = onset(records[i]) - ends[prev]
            rest_between = any(
                ends[prev] - 1e-6 <= ro < onset(records[i]) + 1e-6
                for ro in rest_onsets)
            if gap >= phrase_gap_beats - 1e-6 or rest_between:
                phrases.append(cur)
                cur = []
        cur.append(i)
    if cur:
        phrases.append(cur)
    return phrases, onset


# ---------------------------------------------------------------------------
# 1. structural_weight
# ---------------------------------------------------------------------------
def structural_weight(records, meter=(4, 4), scale="major",
                       phrase_gap_beats=PHRASE_GAP_BEATS):
    """Per-note structural weight (module docstring section 1).

    Runs nct_classify.classify() internally so isChordTone/chordFactor are
    always fresh and consistent with the metrical/scale arguments given
    here (the same discipline norm_model.prepare_section_records uses:
    never trust stale classification fields).

    Returns NEW record dicts, in the SAME order as `records` (rests
    included, with all reduction fields present but weight 0 / not
    skeleton-eligible), each augmented with:
        accentRank, chordFactorRank, normMeter, normChord, normDur,
        phraseBoundary ('initial'|'final'|'both'|'internal'|None-for-rest),
        structuralWeight
    """
    classified = classify(records, meter=meter, scale=scale,
                          phrase_gap_beats=phrase_gap_beats)
    phrases, onset = _segment_phrases(classified, meter, phrase_gap_beats)

    boundary = {}
    for phrase in phrases:
        if len(phrase) == 1:
            boundary[phrase[0]] = "both"
        else:
            boundary[phrase[0]] = "initial"
            boundary[phrase[-1]] = "final"
            for i in phrase[1:-1]:
                boundary[i] = "internal"

    out = []
    for idx, r in enumerate(classified):
        r = dict(r)
        if r.get("isRest"):
            r.update(accentRank=None, chordFactorRank=None, normMeter=0.0,
                     normChord=0.0, normDur=0.0, phraseBoundary=None,
                     structuralWeight=0.0)
            out.append(r)
            continue

        arank = accent_rank(r["beatInBar"])
        norm_meter = arank / 2.0

        if r.get("isChordTone") is True:
            crank = FACTOR_STRUCTURAL_RANK.get(r.get("chordFactor"), 0)
        elif r.get("isChordTone") is False:
            crank = NCT_RANK
        else:
            crank = NOCHORD_RANK
        norm_chord = crank / MAX_CHORD_RANK

        norm_dur = min(float(r["durBeats"]), DUR_CAP_BEATS) / DUR_CAP_BEATS

        pb = boundary.get(idx, "internal")
        phrase_bonus = 1.0 if pb in ("initial", "final", "both") else 0.0

        weight = (W_METER * norm_meter + W_CHORD * norm_chord
                  + W_DUR * norm_dur + W_PHRASE * phrase_bonus)

        r.update(accentRank=arank, chordFactorRank=crank, normMeter=norm_meter,
                 normChord=norm_chord, normDur=norm_dur, phraseBoundary=pb,
                 structuralWeight=weight)
        out.append(r)
    return out


# ---------------------------------------------------------------------------
# 2. reduce -- skeleton / surface split
# ---------------------------------------------------------------------------
def reduce(records, meter=(4, 4), scale="major", fraction=REDUCTION_FRACTION,
           phrase_gap_beats=PHRASE_GAP_BEATS):
    """Split `records` into a structural skeleton and ornamental surface.

    Returns {
      'weighted' : structural_weight() output, SAME order/length as
                   `records` (index-aligned -- tag_quirks relies on this),
      'isSkeleton': [bool, ...] SAME order/length -- True for skeleton
                   sounded notes, False for surface notes and for rests,
      'skeleton' : weighted records tagged skeleton, in onset order,
      'surface'  : weighted records tagged surface, in onset order,
      'fraction' : the fraction used,
      'nPhrases' : number of phrases the cut was applied within,
    }
    """
    weighted = structural_weight(records, meter, scale, phrase_gap_beats)
    phrases, onset = _segment_phrases(weighted, meter, phrase_gap_beats)

    is_skel = [False] * len(weighted)
    for phrase in phrases:
        keep = max(1, math.ceil(fraction * len(phrase)))
        ranked = sorted(phrase,
                        key=lambda i: (-weighted[i]["structuralWeight"],
                                       onset(weighted[i])))
        for i in ranked[:keep]:
            is_skel[i] = True

    skeleton = [weighted[i] for i in range(len(weighted))
                if is_skel[i]]
    surface = [weighted[i] for i in range(len(weighted))
              if not is_skel[i] and not weighted[i].get("isRest")]
    return {
        "weighted": weighted,
        "isSkeleton": is_skel,
        "skeleton": skeleton,
        "surface": surface,
        "fraction": fraction,
        "nPhrases": len(phrases),
    }


# ---------------------------------------------------------------------------
# 3. tag_quirks
# ---------------------------------------------------------------------------
def _sd_label_of(r):
    return nm.sd_label(r["sd"], r.get("inflection") or 0)


def _evidence_sd_over_chord(cell, sounded, scale):
    label, _, rest = cell.partition(" over ")
    cname = rest.strip()
    out = []
    for i, r in sounded:
        if _sd_label_of(r) != label:
            continue
        ctx = nm.record_context(r, scale)
        if ctx is not None and nm.chord_label(ctx) == cname:
            out.append(i)
    return out


def _evidence_modal(cell, sounded):
    label = cell.split(" ")[0]
    return [i for i, r in sounded if _sd_label_of(r) == label]


def _evidence_nct(cell, sounded):
    if cell == "chord-tone rate":
        return [i for i, r in sounded if r.get("isChordTone") is True]
    if cell == "NCT resolution rate":
        return [i for i, r in sounded
                if r.get("isChordTone") is False
                and r.get("nctType") not in (None, "nochord")]
    if cell.startswith("NCT type: "):
        t = cell[len("NCT type: "):]
        return [i for i, r in sounded if r.get("nctType") == t]
    if cell.startswith("NCT on "):
        pos = cell[len("NCT on "):]
        return [i for i, r in sounded
                if r.get("isChordTone") is False
                and r.get("nctType") not in (None, "nochord")
                and accent_name(r["beatInBar"]) == pos]
    return None


def _frame_windows_with_index(records, meter):
    """Local re-derivation of schema_mine's chain/window structure that
    additionally carries each window note's index into `records` (see
    module docstring, schema_mine MATCHING RULES).  Frame KEYS themselves
    are computed by schema_mine._key_from_views (imported, reused
    verbatim) -- only the index bookkeeping is local."""
    beats_per_bar = float(meter[0])
    chains = sm._prepare_stream(records, one_indexed=False,
                                beats_per_bar=beats_per_bar)
    # _prepare_stream drops index info; rebuild chains of (index, view) by
    # replaying the same onset/gap logic with indices attached.
    def onset_of(r):
        return float(r["bar"]) * beats_per_bar + float(r["beatInBar"])

    ordered = sorted(range(len(records)), key=lambda i: onset_of(records[i]))
    rest_onsets = [onset_of(records[i]) for i in ordered
                  if records[i].get("isRest")]
    idx_chains, cur = [], []
    prev_end = None
    for i in ordered:
        r = records[i]
        if r.get("isRest"):
            continue
        onset = onset_of(r)
        end = onset + float(r["durBeats"])
        if cur:
            gap = onset - prev_end
            ioi = onset - onset_of(records[cur[-1]])
            rest_between = any(prev_end - sm.BEAT_EPS <= ro < onset + sm.BEAT_EPS
                               for ro in rest_onsets)
            if rest_between or gap >= sm.PHRASE_GAP_BEATS - sm.BEAT_EPS \
                    or ioi <= sm.BEAT_EPS:
                idx_chains.append(cur)
                cur = []
        cur.append(i)
        prev_end = end
    if cur:
        idx_chains.append(cur)

    windows = []   # (frameKey, [indices])
    for chain, idx_chain in zip(chains, idx_chains):
        for n in range(sm.MIN_FRAME_LEN, sm.MAX_FRAME_LEN + 1):
            for i in range(len(chain) - n + 1):
                window = chain[i:i + n]
                key = sm._key_from_views(window)
                windows.append((key, idx_chain[i:i + n]))
    return windows


def _evidence_frame(key, records, meter):
    out = set()
    for k, idxs in _frame_windows_with_index(records, meter):
        if k == key:
            out.update(idxs)
    return sorted(out)


def tag_quirks(quirks, records, reduction, scale="major", meter=(4, 4)):
    """Tag each quirk 'structural' / 'surface' / 'unmatched' (module
    docstring, section 3).  `records` must be the SAME list (same order and
    length) that produced `reduction` (from reduce()/structural_weight()).
    Returns a NEW list of quirk dicts (inputs untouched) each with
    'structuralTag' and 'evidenceCount' added.

    Runs nct_classify.classify() internally (same discipline as
    structural_weight -- never trust a caller's possibly-stale
    isChordTone/nctType fields; riff_lift output in particular always
    carries isChordTone=None and no nctType key at all) so the
    nct_treatment matchers below have real chord-tone/NCT data to match
    against, regardless of whether `records` was pre-classified.  classify()
    preserves input order/length (its own docstring), so indices still line
    up 1:1 with `records` and reduction['isSkeleton']."""
    classified = classify(records, meter=meter, scale=scale)
    is_skel = reduction["isSkeleton"]
    sounded = [(i, r) for i, r in enumerate(classified) if not r.get("isRest")]

    out = []
    for q in quirks:
        q2 = dict(q)
        evidence = None
        note = None
        if "key" in q:  # schema_mine frame entry
            evidence = _evidence_frame(q["key"], records, meter)
        elif "cell" in q:
            kind = q.get("kind")
            cell = q["cell"]
            if kind == "sd_over_chord":
                evidence = _evidence_sd_over_chord(cell, sounded, scale)
            elif kind == "modal_inflection":
                evidence = _evidence_modal(cell, sounded)
            elif kind == "nct_treatment":
                evidence = _evidence_nct(cell, sounded)
            else:
                note = f"unrecognized kind {kind!r}"
        else:
            note = "quirk has neither 'cell' nor 'key'"

        if evidence is None:
            q2["structuralTag"] = "unmatched"
            q2["evidenceCount"] = 0
            q2["matchNote"] = note or "no evidence notes located"
        elif len(evidence) == 0:
            q2["structuralTag"] = "unmatched"
            q2["evidenceCount"] = 0
            q2["matchNote"] = "matcher ran but found zero evidence notes"
        else:
            q2["evidenceCount"] = len(evidence)
            q2["structuralTag"] = ("structural"
                                   if any(is_skel[i] for i in evidence)
                                   else "surface")
        out.append(q2)
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _print_weighted(weighted, limit=None):
    hdr = (f"{'i':>3} {'bar':>4} {'beat':>6} {'sd':>4} {'accent':>7} "
           f"{'chordF':>7} {'dur':>5} {'phrase':>8} {'weight':>7} {'skel':>5}")
    print(hdr)
    rows = weighted if limit is None else weighted[:limit]
    for i, r in enumerate(rows):
        if r.get("isRest"):
            print(f"{i:>3}  rest")
            continue
        sdl = ("#" if (r.get("inflection") or 0) > 0
              else "b" if (r.get("inflection") or 0) < 0 else "") \
            * abs(r.get("inflection") or 0) + str(r["sd"])
        print(f"{i:>3} {r['bar']:>4} {r['beatInBar']:>6.2f} {sdl:>4} "
              f"{accent_name(r['beatInBar']):>7} "
              f"{str(r.get('chordFactor') or r.get('nctType')):>7} "
              f"{r['durBeats']:>5.2f} {str(r['phraseBoundary']):>8} "
              f"{r['structuralWeight']:>7.3f}")


def _cmd_track_v8():
    from riff_lift import lift_midi_file
    records, meta = lift_midi_file(TRACK_V8)
    red = reduce(records, meter=meta["meter"], scale=meta["mode"])
    print(f"{TRACK_V8}: {len(records)} notes lifted, key mode {meta['mode']}, "
          f"{red['nPhrases']} phrases, fraction={red['fraction']}")
    # First hook = first 8 melody notes (compose_v8's HOOK_A head; see
    # schema_mine.py TRACK_V8_HOOK).
    n = 8
    print(f"\nFirst {n} notes (the hook head) -- full weight breakdown:")
    _print_weighted(red["weighted"], limit=n)
    print(f"\nSkeleton flags for the first {n}: "
          f"{red['isSkeleton'][:n]}")
    skel_sd = [nm.sd_label(red['weighted'][i]['sd'],
                           red['weighted'][i].get('inflection') or 0)
              for i in range(n) if red['isSkeleton'][i]]
    print(f"Skeleton scale degrees (first {n} notes, onset order): {skel_sd}")

    print("\nDeterminism check (second independent run):")
    records2, meta2 = lift_midi_file(TRACK_V8)
    red2 = reduce(records2, meter=meta2["meter"], scale=meta2["mode"])
    same = (red["isSkeleton"] == red2["isSkeleton"] and
            [w["structuralWeight"] for w in red["weighted"]] ==
            [w["structuralWeight"] for w in red2["weighted"]])
    print(f"  isSkeleton + structuralWeight identical across two runs: {same}")
    return red


def _cmd_integration():
    from riff_lift import lift_midi_file
    print("Integration smoke: norm_model.deviation_profile -> tag_quirks\n")
    norm = nm.load_norm()
    records, meta = lift_midi_file(TRACK_V8)
    classified = classify(records, meter=meta["meter"], scale=meta["mode"])
    devs = nm.deviation_profile(classified, norm, scale=meta["mode"])
    red = reduce(records, meter=meta["meter"], scale=meta["mode"])
    top = devs[:10]
    tagged = tag_quirks(top, records, red, scale=meta["mode"],
                        meter=meta["meter"])
    for e, t in zip(top, tagged):
        print(f"  {nm.format_entry(e)}")
        print(f"      -> {t['structuralTag']} "
              f"(evidence notes: {t['evidenceCount']})")
    return tagged


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Structural reduction (design doc section 3.C)")
    ap.add_argument("--track-v8", action="store_true",
                    help="print the first-hook skeleton of data/track_v8.mid")
    ap.add_argument("--integration", action="store_true",
                    help="deviation_profile -> tag_quirks smoke test")
    args = ap.parse_args(argv)
    if args.track_v8:
        _cmd_track_v8()
    if args.integration:
        _cmd_integration()
    if not args.track_v8 and not args.integration:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
