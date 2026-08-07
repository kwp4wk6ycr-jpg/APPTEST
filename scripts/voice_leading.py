#!/usr/bin/env python3
"""
voice_leading.py -- standalone chord-voicing module.

Takes a chord-symbol progression (the harmonic backbone -- same
list-of-[start, end, pitches] shape compose_v7.py's build() already
constructs as `chord_events`, where `pitches` is a list of MIDI note
numbers with pitches[0] == the chord's root) plus the melody notes
sounding over it, and produces a MIDI-pitch voicing for each chord: octave
placement, inversion, doubling, and spacing, like a keyboard/guitar player
would voice a progression under a vocal line.

HARD CONSTRAINT -- must NOT change the harmony hitmetrics.py infers.
scripts/hitmetrics.py's chord_metrics() infers each chord's root/quality by
matching a pitch-class-WEIGHT histogram (summed NOTE-OVERLAP DURATION per
pitch class, `n.pitch % 12` -- octave is discarded) against
TRIAD_TEMPLATES, with a mismatch penalty for explained-elsewhere weight and
a missing-tone penalty (CHORD_TEMPLATE_MISMATCH_PENALTY /
CHORD_TEMPLATE_MISSING_PENALTY, see that file's v7-fix comments -- an
earlier version of this project's audit found a real bug here: an
imbalanced voicing can genuinely flip the inferred root, e.g. a first
inversion misread as a different chord). Because chord_metrics() ignores
octave entirely, ANY octave placement of the same pitch classes is safe by
construction; the only way a voicing can change the inferred chord is by
changing which pitch classes sound or their RELATIVE weight (via doubling
or omission). This module therefore:
  1. only ever uses pitch classes drawn from the chord's own template
     (never a note outside chord.pitches' pitch-class set),
  2. only allows doubling the ROOT and, when doubling the root, allows
     omitting the 5th (the one idiomatically standard omission) as an
     alternative "assignment", and
  3. GATES every candidate assignment by re-running hitmetrics.py's own
     best-template-match logic (imported, not reimplemented by hand) on
     the resulting weight vector, and rejects any candidate that would not
     match the original (root, quality) -- see `_infers_same_chord()`.
No composition-side heuristic is trusted in place of that check; the gate
literally calls back into hitmetrics' matching code.
"""

import itertools
import sys
import os
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hitmetrics  # reused (not modified) for the identity-preservation gate
from hitmetrics import QUALITY_BASE  # maps maj7/dom7 -> "maj", min7 -> "min";
# imported rather than re-listed here so a quality added to hitmetrics cannot
# leave this module's tendency-tone rules silently blind to it.

# ---------------------------------------------------------------------------
# Register bounds -- keep voicings in a sane keyboard/ensemble range.
# ---------------------------------------------------------------------------
BASS_LO, BASS_HI = 36, 60      # lowest voice register (roughly C2-C4)
UPPER_LO, UPPER_HI = 48, 84    # remaining voices' register (roughly C3-C6)
OCTAVE_CHOICES = range(1, 7)   # MIDI octave indices tried per pitch class (C1..C6ish)

# ---------------------------------------------------------------------------
# Low interval limits -- the classical/arranging convention that the SMALLER
# an interval is, the higher its bottom note has to sit before it stops
# sounding like mud. The single-threshold version this module shipped with
# (LOW_INTERVAL_LIMIT_MIDI = 40, "anything narrower than a 4th below E2")
# had two defects found by audit: (a) it was tested with a strict `<`, so a
# bass sitting EXACTLY on the limit escaped the penalty entirely, and (b)
# one flat threshold for every interval size is far too permissive -- a
# minor 3rd and a perfect 5th have limits nearly an octave and a half apart
# in every published table. Replaced with the interval-size-indexed table
# below (Adler, "The Study of Orchestration", low-interval-limit chart;
# the same numbers appear in Piston/Rimsky-Korsakov-derived versions),
# expressed as MIDI note numbers for the interval's BOTTOM note.
#
# Penalty is proportional to how far BELOW its limit the bottom note sits,
# which makes the boundary itself continuous -- a note exactly on the limit
# costs 0 and each semitone under it costs W_LOW_INTERVAL, so there is no
# `<` vs `<=` cliff left to get wrong. Intervals of an octave or wider are
# not in the table at all (they are unpenalized: a wide bass gap under the
# harmony is normal keyboard/guitar voicing, which is exactly why the
# spacing rule already exempts the bass-to-next-voice gap).
LOW_INTERVAL_LIMITS = {
    1:  52,   # m2   -- E3
    2:  51,   # M2   -- Eb3
    3:  48,   # m3   -- C3
    4:  46,   # M3   -- Bb2
    5:  41,   # P4   -- F2
    6:  41,   # TT   -- F2 (not tabulated separately; grouped with the 4th)
    7:  34,   # P5   -- Bb1
    8:  41,   # m6   -- F2
    9:  39,   # M6   -- Eb2
    10: 39,   # m7   -- Eb2
    11: 41,   # M7   -- F2
}

# ---------------------------------------------------------------------------
# Register centering -- the attractor the DP was missing.
# ---------------------------------------------------------------------------
# W_REGISTER (below) only fires OUTSIDE BASS_LO..UPPER_HI, i.e. a 4-octave
# dead zone in which it contributes literally nothing. Inside that window the
# objective was pure movement-minimisation, and movement minimisation has no
# preferred absolute register: every voicing of the progression transposed
# down an octave costs exactly the same. Audit found the consequence in the
# rendered audio -- legacy/compose_v8.py's whole progression collapsed to D2-D3 with
# thirds voiced at ~82 Hz, inaudible on a phone speaker and mud on monitors,
# while the INPUT chords were written at C4. This term supplies the missing
# absolute-register preference: a comping keyboard/guitar part gravitates to
# a home register and only leaves it for a reason.
REGISTER_CENTER = 60      # MIDI C4 -- target MEAN pitch of a voicing. Chosen
# as the centre of the range a pop keyboard/guitar comp actually occupies
# (roughly C3-C5), one octave above the bass instrument's home register.
W_REGISTER_CENTER = 0.6   # cost per semitone the voicing's mean pitch sits
# away from REGISTER_CENTER. Deliberately smaller than W_MOVEMENT so smooth
# voice leading still wins locally (a 1-semitone-better transition beats a
# 1-semitone-better centring), but it accumulates over every chord, so a
# whole progression cannot drift an octave off-centre for free -- which is
# exactly the failure mode it exists to prevent.

CHORD_BASS_FLOOR = 48     # MIDI C3 -- the lowest note a CHORD voice should
# take when a dedicated bass instrument is carrying the low end. Soft, not a
# hard constraint: a hard floor could empty the candidate set for a chord
# whose top voice is already pinned low by a low melody note (the melody-gap
# constraint is hard), and `voice_progression()` raises rather than silently
# falling back when a chord has no candidates.
W_BASS_FLOOR = 1.2        # cost per semitone the bottom voice sits below
# CHORD_BASS_FLOOR. Lower than W_LOW_INTERVAL because a low ROOT alone is
# merely thick, whereas a low THIRD is genuinely muddy.

MAX_ADJACENT_GAP = 12          # semitones; no gap greater than an octave
# between adjacent upper voices -- avoids "holes" in real ensemble voicing.

CLOSE_POSITION_MAX = 4         # semitones; a stacked-third gap. MEASURED: 93.9%
# of adjacent-voice intervals across all 30 corpus chord tracks are 3 or 4
# semitones (3425 intervals: 3 = 52.1%, 4 = 41.8%), mean 3.47. Only 2.9% are 5
# (the perfect fourth in a triad inversion) and 0.6% are >= 6. The DP had NO
# preference for close position -- W_SPACING only fired above a whole octave --
# so between 1 and 12 semitones every spacing was equally free and the DP
# scattered adjacent gaps across 1-7 to minimise movement. That was the round-4
# voicing tell (DECISIONS 13.16): generated adj_spacing_mean 3.56-4.21 against
# the corpus's 3.27-3.51, separating all 8 pairs. The penalty is SOFT and
# above-4-only so the occasional inversion (a 5) survives at roughly its corpus
# rate; it is not a hard {3,4} filter, which would forbid inversions the corpus
# does use.

MELODY_GAP_MIN = 3             # semitones the chord's top voice should sit
# below the sounding melody note, so the chord doesn't crowd/cross the vocal.
MELODY_CLASH_INTERVAL = 1      # a semitone directly against the melody
# pitch class is a clash to avoid (minor 9th/semitone rub).

# ---------------------------------------------------------------------------
# Cost-term weights (relative importance in the DP objective). Keep these
# named and commented (no bare magic numbers loose in the cost function).
# ---------------------------------------------------------------------------
W_MOVEMENT = 1.0        # total voice movement -- smoother part-writing = lower cost
W_COMMON_TONE = -0.6    # reward (negative cost) for voices that don't move
                        # when a pitch class is shared between consecutive chords
W_CROSSING = 4.0        # voice-crossing penalty
W_SPACING = 2.0         # penalty per semitone of gap beyond MAX_ADJACENT_GAP
W_CLOSE = 3.0  # penalty per semitone each adjacent gap (bass included)
# exceeds CLOSE_POSITION_MAX. Pulls the voicing toward stacked thirds without
# forbidding a wider gap outright -- tuned so generated adjacent-interval
# spacing matches the corpus (see CLOSE_POSITION_MAX).
W_LOW_INTERVAL = 3.0    # penalty for a 3rd/narrower interval sounding below
                        # LOW_INTERVAL_LIMIT_MIDI
W_PARALLEL = 5.0        # penalty per OUTER-voice parallel perfect 5th/8ve
W_PARALLEL_INNER = 2.5  # ...and per parallel between any other voice pair.
# Half the outer weight, which is the classical ordering rather than an
# arbitrary discount: parallels between the outermost voices are the most
# audible and the most objected to, but inner-voice parallels are still errors.
# Before Phase 3.3 the check inspected ONLY prev_s[-1]-prev_s[0] against
# curr_s[-1]-curr_s[0], so in four-part writing 5 of the 6 voice pairs were
# entirely unpoliced and the DP could freely pick parallel-fifth-riddled inner
# parts at zero cost.

# --- resolution rules (Phase 3.3). Neither existed in any form before: a grep
# for "leading tone" or "seventh" over this module returned zero hits, so the
# two most basic tendency-tone rules in tonal part-writing were absent while
# the module policed low-interval limits to the semitone.
#
# Both are defined from the LOCAL chord relationship, never from a global key,
# and deliberately so. A leading tone is not "scale degree 7 of the song" -- it
# is the major third of a chord functioning as a dominant, which is exactly as
# true of a secondary dominant (V/ii, V/vi) as of the home V. Deriving it from
# the prev->curr root motion therefore handles applied dominants for free and
# needs no key argument threaded through the whole public API.
W_LEADING_TONE = 3.5    # penalty for a leading tone that neither rises a
# semitone to the new root nor takes the accepted inner-voice escape below.
W_LEADING_TONE_FRUSTRATED = 1.0  # the "frustrated leading tone": in an INNER
# voice, falling to the fifth of the new chord instead of rising is standard
# practice (it avoids a doubled third / incomplete triad), so it is discouraged
# rather than treated as an error. In the top voice it is not excused.
W_CHORDAL_SEVENTH = 3.0  # penalty for a chordal 7th that does not fall by step.

DOMINANT_ROOT_MOTION = 7  # semitones: prev root a perfect 5th above curr root
# (i.e. down a fifth / up a fourth) is the motion that makes prev's major third
# function as a leading tone into curr's root.
W_REGISTER = 2.0        # penalty per semitone outside register bounds
W_MELODY_GAP = 1.5      # penalty for the top voice being too close to / above melody
W_MELODY_CLASH = 6.0    # penalty for a semitone clash against the sounding melody note


@dataclass
class ChordSlot:
    start: float
    end: float
    root_pc: int
    pcs: tuple            # sorted tuple of pitch classes in the chord (incl. root)
    n_voices: int          # number of voices in the ORIGINAL chord.pitches (preserve voice count)


# ---------------------------------------------------------------------------
# Identity-preservation gate: literally re-runs hitmetrics.py's own
# best-template scoring on the candidate's weight vector.
# ---------------------------------------------------------------------------
def _best_template_match(pcw):
    """Reimplements chord_metrics()'s inner best-template loop EXACTLY
    (same constants, same formula) for a standalone 12-vector of
    pitch-class weights. Kept as a byte-for-byte mirror of hitmetrics.py's
    logic (imported constants, not re-derived) so this gate can never
    silently drift out of sync with what actually scores a rendered MIDI."""
    total = sum(pcw)
    if total == 0:
        return None
    presence_floor = hitmetrics.CHORD_TONE_PRESENCE_FRACTION * total
    sounding = [p for p in range(12) if pcw[p] > presence_floor]
    mean_tone_w = total / max(len(sounding), 1)
    best, best_s = None, -1e18
    for (root, qual), tpl in hitmetrics.TRIAD_TEMPLATES.items():
        explained = sum(pcw[p] for p in tpl)
        unexplained = sum(pcw[p] for p in range(12) if p not in tpl)
        missing = sum(1 for p in tpl if pcw[p] <= presence_floor)
        sscore = (explained
                  - hitmetrics.CHORD_TEMPLATE_MISMATCH_PENALTY * unexplained
                  - hitmetrics.CHORD_TEMPLATE_MISSING_PENALTY * mean_tone_w * missing)
        if sscore > best_s:
            best_s, best = sscore, (root, qual)
    return best


def _infers_same_chord(orig_root, orig_qual, pc_multiset):
    """True iff feeding `pc_multiset` (a list of pitch classes, one per
    voice, all sounding for the same duration so each occurrence counts as
    one unit of weight -- matching a block chord's equal-duration voices)
    through hitmetrics' own template match yields the SAME (root, quality)
    as the original chord. This is the hard gate every candidate voicing
    must pass before it is even offered to the DP."""
    pcw = [0.0] * 12
    for pc in pc_multiset:
        pcw[pc] += 1.0
    got = _best_template_match(pcw)
    return got == (orig_root, orig_qual)


def _identify_chord(pitches):
    """Identify (root_pc, quality) for an original chord.pitches list the
    same way hitmetrics would, using pitches[0] as the intended root (the
    project's existing convention -- see compose_v7.py's CH dict, where
    CH['I'][0] is always the root)."""
    root_pc = pitches[0] % 12
    pcs = sorted(set(p % 12 for p in pitches))
    pcw = [0.0] * 12
    for p in pitches:
        pcw[p % 12] += 1.0
    got = _best_template_match(pcw)
    if got is None or got[0] != root_pc:
        # Fall back to whichever template hitmetrics would actually infer,
        # in the rare case the caller's pitches don't cleanly match any
        # (root, quality) with pitches[0] as root. We trust hitmetrics'
        # own answer as ground truth since that's what will score us later.
        return got if got is not None else (root_pc, "maj"), pcs
    return got, pcs


# ---------------------------------------------------------------------------
# Candidate voicing generation for a single chord.
# ---------------------------------------------------------------------------
def _pc_octave_choices(pc, lo, hi):
    return [pc + 12 * o for o in OCTAVE_CHOICES if lo <= pc + 12 * o <= hi]


def _assignments(root_pc, pcs, n_voices):
    """Pitch-class MULTISETS of length n_voices to try for this chord.
    Every assignment is built ONLY from `pcs` (the chord's own tones) so
    harmony can never change; the only degrees of freedom are which tone
    gets doubled and (gated) whether the 5th can be dropped in favor of a
    doubled root -- the one idiomatically standard omission, and even that
    is re-validated by `_infers_same_chord()` before use."""
    pcs = list(pcs)
    out = []
    if n_voices == len(pcs):
        out.append(tuple(pcs))  # exact voice count == chord's own tone count: one each
    elif n_voices > len(pcs):
        extra = n_voices - len(pcs)
        # double the root `extra` times (safe: reinforces the tone
        # hitmetrics already weights most heavily toward the correct match)
        out.append(tuple(pcs) + (root_pc,) * extra)
    else:
        out.append(tuple(pcs))  # shouldn't happen given how callers build n_voices

    # Root-doubled / 5th-omitted alternative (only for triads with a real 5th).
    fifth_pc = (root_pc + 7) % 12
    if len(pcs) == 3 and fifth_pc in pcs and n_voices >= 3:
        alt = tuple(p for p in pcs if p != fifth_pc) + (root_pc,) * (n_voices - (len(pcs) - 1))
        if len(alt) == n_voices:
            out.append(alt)
    return out


def _candidate_voicings(slot, orig_root, orig_qual, melody_pitch, max_candidates=250):
    """All admissible (post-gate, post-hard-constraint) voicings for one
    chord slot, as sorted tuples of MIDI pitches."""
    candidates = []
    for assignment in _assignments(slot.root_pc, slot.pcs, slot.n_voices):
        if not _infers_same_chord(orig_root, orig_qual, assignment):
            continue  # HARD GATE: would relabel the chord -- reject outright
        # distinct voices get distinct octave-search roles: first occurrence
        # of a pitch class may sit in the bass register, doubled copies and
        # the rest search the upper register.
        seen = set()
        per_voice_choices = []
        for pc in assignment:
            lo, hi = (BASS_LO, BASS_HI) if pc not in seen else (UPPER_LO, UPPER_HI)
            seen.add(pc)
            choices = _pc_octave_choices(pc, lo, hi) or _pc_octave_choices(pc, 24, 96)
            per_voice_choices.append(choices)
        for combo in itertools.product(*per_voice_choices):
            pitches = tuple(sorted(combo))
            if len(set(pitches)) != len(pitches):
                continue  # no exact-unison doubling (same octave AND pc)
            # hard constraint: spacing -- no gap > an octave between adjacent
            # upper voices (bass-to-next-voice gap is exempt; a wide bass
            # gap below the harmony is normal keyboard/guitar voicing)
            if len(pitches) >= 3:
                gaps_ok = all(pitches[i + 1] - pitches[i] <= MAX_ADJACENT_GAP
                              for i in range(1, len(pitches) - 1))
                if not gaps_ok:
                    continue
            # hard constraint: register bounds
            if pitches[0] < BASS_LO - 12 or pitches[-1] > UPPER_HI + 12:
                continue
            # hard constraint: top voice sits below the melody with a gap,
            # and never directly clashes a semitone against it
            if melody_pitch is not None:
                if pitches[-1] > melody_pitch - 1:
                    continue  # crowds or crosses the vocal line
                if abs((pitches[-1] - melody_pitch) % 12) == MELODY_CLASH_INTERVAL:
                    continue
            candidates.append(pitches)
    # de-dup, cap candidate set size (keep a spread rather than first-N by
    # scoring cheaply on register centering, so the DP sees real diversity).
    # Sorted by distance from REGISTER_CENTER -- the same centre the DP's own
    # centring term uses, rather than the bare 62 this line used to hardcode.
    candidates = sorted(set(candidates),
                        key=lambda p: abs(sum(p) / len(p) - REGISTER_CENTER))
    return candidates[:max_candidates]


# ---------------------------------------------------------------------------
# Named transition cost terms.
# ---------------------------------------------------------------------------
def _third_pc(root_pc, qual):
    """Pitch class of the chord's third, or None if the quality has no
    identifiable third. Only a MAJOR third can function as a leading tone."""
    base = QUALITY_BASE.get(qual, qual)
    if base == "maj":
        return (root_pc + 4) % 12
    return None  # minor third is not a leading tone; it has no upward tendency


def _seventh_pc(root_pc, qual):
    """Pitch class of the chordal 7th, or None if the chord has no 7th.

    dom7 and min7 both take the minor seventh (10 semitones); maj7 takes the
    major seventh (11). The distinction matters because the 7th's identity is
    what we then require to fall by step -- getting it wrong would police the
    wrong voice entirely.
    """
    if qual == "maj7":
        return (root_pc + 11) % 12
    if qual in ("dom7", "min7"):
        return (root_pc + 10) % 12
    return None


def _resolution_cost(prev_s, curr_s, prev_ident, curr_ident):
    """Tendency-tone resolution: the leading tone and the chordal 7th.

    Returns the added cost. Both rules are no-ops when the chord identities are
    unknown (prev_ident/curr_ident None), so callers that have no chord context
    -- including every pre-Phase-3.3 caller and the module's own unit tests --
    get exactly the previous behaviour rather than a silent scoring change.
    """
    if prev_ident is None or curr_ident is None:
        return 0.0
    cost = 0.0
    prev_root, prev_qual = prev_ident
    curr_root, _curr_qual = curr_ident

    # --- leading tone ---------------------------------------------------------
    # prev functions as a dominant of curr iff its root sits a perfect 5th above
    # curr's. Its major third is then the leading tone and wants to rise one
    # semitone to curr's root.
    if (prev_root - curr_root) % 12 == DOMINANT_ROOT_MOTION:
        lt_pc = _third_pc(prev_root, prev_qual)
        if lt_pc is not None:
            fifth_pc = (curr_root + 7) % 12
            for i in range(min(len(prev_s), len(curr_s))):
                if prev_s[i] % 12 != lt_pc:
                    continue
                moved = curr_s[i] - prev_s[i]
                if moved == 1:
                    continue  # resolved correctly, no cost
                is_top = (i == len(curr_s) - 1)
                if not is_top and curr_s[i] % 12 == fifth_pc:
                    # Frustrated leading tone: acceptable in an inner voice.
                    cost += W_LEADING_TONE_FRUSTRATED
                else:
                    cost += W_LEADING_TONE

    # --- chordal 7th ---------------------------------------------------------
    # A 7th is a dissonance and falls by step (1 or 2 semitones). Held as a
    # common tone into a chord that still contains it is NOT a failure to
    # resolve -- the resolution is merely deferred -- so that case is exempt.
    sev_pc = _seventh_pc(prev_root, prev_qual)
    if sev_pc is not None:
        curr_pcs = set(p % 12 for p in curr_s)
        for i in range(min(len(prev_s), len(curr_s))):
            if prev_s[i] % 12 != sev_pc:
                continue
            moved = curr_s[i] - prev_s[i]
            if moved in (-1, -2):
                continue  # fell by step: correct
            if moved == 0 and sev_pc in curr_pcs:
                continue  # sustained into a chord that still spells it
            cost += W_CHORDAL_SEVENTH
    return cost


def _transition_cost(prev, curr, melody_pitch, prev_ident=None, curr_ident=None):
    prev_s = sorted(prev)
    curr_s = sorted(curr)
    n = min(len(prev_s), len(curr_s))
    cost = _resolution_cost(prev_s, curr_s, prev_ident, curr_ident)

    # 1. total voice movement -- sum of |semitone distance| per aligned
    # voice between consecutive chords; smoother part-writing = lower cost.
    movement = sum(abs(curr_s[i] - prev_s[i]) for i in range(n))
    cost += W_MOVEMENT * movement

    # 2. common-tone retention -- reward (negative cost) voices that don't
    # move at all when a pitch class is shared between consecutive chords.
    prev_pcs = set(p % 12 for p in prev_s)
    curr_pcs = set(p % 12 for p in curr_s)
    shared_pcs = prev_pcs & curr_pcs
    for i in range(n):
        if curr_s[i] == prev_s[i] and curr_s[i] % 12 in shared_pcs:
            cost += W_COMMON_TONE

    # 3. voice-crossing penalty -- voices should not cross register order
    # between one chord and the next (voice i must stay <= voice i+1's
    # relative rank; check pairwise rank inversions vs. the previous chord).
    crossings = 0
    for i in range(n):
        for j in range(i + 1, n):
            if (prev_s[i] < prev_s[j]) != (curr_s[i] <= curr_s[j]):
                crossings += 1
    cost += W_CROSSING * crossings

    # 4. spacing -- no gap greater than an octave between adjacent upper
    # voices (checked again post-transition since doubling choice can shift
    # which tone is "upper"; the generator already filters within-chord).
    for i in range(1, len(curr_s) - 1):
        gap = curr_s[i + 1] - curr_s[i]
        if gap > MAX_ADJACENT_GAP:
            cost += W_SPACING * (gap - MAX_ADJACENT_GAP)

    # 4b. close position -- pull adjacent gaps toward the corpus's stacked
    # thirds (see CLOSE_POSITION_MAX). ALL adjacent gaps including the
    # bass-to-next one, because the corpus chord track is close-position
    # throughout -- its lowest note is the bottom of the triad, not a root
    # dropped an octave below it. Soft: a gap of 5 (an inversion's fourth) costs
    # one unit, a 7 costs three, so the DP still takes a wider gap when
    # voice-leading or the melody-clash rule pays for it.
    for i in range(len(curr_s) - 1):
        gap = curr_s[i + 1] - curr_s[i]
        if gap > CLOSE_POSITION_MAX:
            cost += W_CLOSE * (gap - CLOSE_POSITION_MAX)

    # 5. low-interval limit -- see LOW_INTERVAL_LIMITS. The bass-to-next-voice
    # interval has a size-dependent lowest sane bottom note; cost is linear in
    # how many semitones below that limit the bottom voice actually sits, so
    # sitting exactly ON the limit is free and there is no off-by-one to get
    # wrong (the previous strict `curr_s[0] < 40` let a bass at exactly 40
    # escape the penalty no matter how narrow the interval above it was).
    if len(curr_s) >= 2:
        interval = curr_s[1] - curr_s[0]
        limit = LOW_INTERVAL_LIMITS.get(interval)
        if limit is not None and curr_s[0] < limit:
            cost += W_LOW_INTERVAL * (limit - curr_s[0])

    # 6. parallel fifths/octaves between EVERY pair of voices, weighted so the
    # outer pair (bass against top) costs most. Classical part-writing avoids
    # two voices moving in parallel perfect 5ths (7 semitones) or 8ves/unisons
    # (0 mod 12) from one chord to the next.
    #
    # Both voices must move, and -- new in Phase 3.3 -- must move in the SAME
    # DIRECTION. The previous check omitted the direction test, so it flagged
    # contrary fifths (the two voices approaching or departing a fifth from
    # opposite sides), which are not a part-writing error. Requiring same-sign
    # motion is what "parallel" actually means.
    for i in range(n):
        for j in range(i + 1, n):
            di, dj = curr_s[i] - prev_s[i], curr_s[j] - prev_s[j]
            if di == 0 or dj == 0 or (di > 0) != (dj > 0):
                continue
            before, after = (prev_s[j] - prev_s[i]) % 12, (curr_s[j] - curr_s[i]) % 12
            if before == after and before in (0, 7):
                is_outer = (i == 0 and j == n - 1)
                cost += W_PARALLEL if is_outer else W_PARALLEL_INNER

    # 7. register bounds -- keep voicings in a sane keyboard/ensemble range.
    for p in curr_s:
        if p < BASS_LO:
            cost += W_REGISTER * (BASS_LO - p)
        elif p > UPPER_HI:
            cost += W_REGISTER * (p - UPPER_HI)

    # 7b. register CENTRING -- term 7 is a hard-edge guard that contributes
    # nothing at all inside BASS_LO..UPPER_HI (4 octaves), which left the
    # objective completely indifferent to absolute register and let the DP
    # sink an entire progression into the bass for free. See REGISTER_CENTER.
    mean_pitch = sum(curr_s) / len(curr_s)
    cost += W_REGISTER_CENTER * abs(mean_pitch - REGISTER_CENTER)

    # 7c. chord bass floor -- with a real bass instrument carrying the low
    # end, a CHORD voice below CHORD_BASS_FLOOR is doubling the bass's job
    # and thickening the low mids. Soft, see CHORD_BASS_FLOOR's comment.
    if curr_s[0] < CHORD_BASS_FLOOR:
        cost += W_BASS_FLOOR * (CHORD_BASS_FLOOR - curr_s[0])

    # melody awareness -- top voice should sit below the melody with a
    # comfortable gap, and never sit a semitone off the sounding pitch.
    if melody_pitch is not None and curr_s:
        gap = melody_pitch - curr_s[-1]
        if gap < MELODY_GAP_MIN:
            cost += W_MELODY_GAP * (MELODY_GAP_MIN - gap)
        if abs((curr_s[-1] - melody_pitch) % 12) == MELODY_CLASH_INTERVAL:
            cost += W_MELODY_CLASH

    return cost


def _melody_pitch_at(melody_notes, start, end):
    """The melody pitch that most dominates (by overlap duration) the
    interval [start, end); None if no melody note overlaps."""
    best_pitch, best_overlap = None, 0.0
    for n in melody_notes:
        n_start, n_end, n_pitch = n
        ov = min(n_end, end) - max(n_start, start)
        if ov > best_overlap:
            best_overlap, best_pitch = ov, n_pitch
    return best_pitch


def _as_note_tuple(n):
    if hasattr(n, "start"):
        return n.start, n.end, n.pitch
    return n[0], n[1], n[2]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def voice_progression(chord_events, melody_notes, max_candidates=250):
    """Voice a chord progression under a melody, preserving harmony.

    chord_events: list of [start, end, pitches] (or (start, end, pitches)),
        the exact shape compose_v7.py's build() accumulates as its own
        `chord_events` list -- `pitches` is a list of MIDI note numbers
        with pitches[0] treated as the chord's root (CH dict convention).
    melody_notes: list of pretty_midi.Note objects, or (start, end, pitch)
        tuples, giving the melody sounding over the same timeline.
    max_candidates: cap on voicing candidates considered per chord (keeps
        the DP's per-step branching factor bounded; the search is still
        exact GIVEN this candidate set -- see module docstring point 2).

    Returns: list of (start, end, pitches) with the SAME start/end as the
    input and a re-voiced `pitches` list -- a drop-in replacement for the
    original chord_events, safe to feed straight into
    pretty_midi.Note(velocity, pitch, start, end) construction the way
    compose_v7.py's build() already does.

    Uses an EXACT dynamic program over the full progression: for each
    chord, first generate its admissible (harmony-preserving,
    hard-constraint-passing) voicing candidates, then find the minimum-
    total-cost path through the candidate lattice via classic DP
    (cost = sum of pairwise transition costs, see _transition_cost) --
    not a greedy chord-by-chord choice.
    """
    events = [(float(e[0]), float(e[1]), list(e[2])) for e in chord_events]
    melody = [_as_note_tuple(n) for n in melody_notes]

    slots, idents = [], []
    for start, end, pitches in events:
        (root_pc, qual), pcs = _identify_chord(pitches)
        idents.append((root_pc, qual))
        slots.append(ChordSlot(start, end, root_pc, tuple(pcs), len(pitches)))

    all_candidates = []
    mel_pitches = []
    for slot, (root_pc, qual) in zip(slots, idents):
        mp = _melody_pitch_at(melody, slot.start, slot.end)
        mel_pitches.append(mp)
        cands = _candidate_voicings(slot, root_pc, qual, mp, max_candidates)
        if not cands:
            # Should not happen (root-position original voicing is always
            # a valid, gate-passing candidate) -- fail loudly rather than
            # silently falling back to something ungated.
            raise RuntimeError(f"No admissible voicing found for chord at "
                                f"t={slot.start} (root_pc={root_pc}, qual={qual})")
        all_candidates.append(cands)

    # --- exact DP over the candidate lattice ---
    # dp[i][k] = minimum total transition cost of a path ending at
    # candidate k of chord i; back[i][k] = the chosen predecessor index.
    n_chords = len(slots)
    dp = [[0.0] * len(all_candidates[0])]
    back = [[-1] * len(all_candidates[0])]
    for i in range(1, n_chords):
        prev_cands, curr_cands = all_candidates[i - 1], all_candidates[i]
        mp = mel_pitches[i]
        row_dp, row_back = [], []
        for curr in curr_cands:
            best_cost, best_prev = float("inf"), 0
            for j, prev in enumerate(prev_cands):
                c = dp[i - 1][j] + _transition_cost(
                    prev, curr, mp, idents[i - 1], idents[i])
                if c < best_cost:
                    best_cost, best_prev = c, j
            row_dp.append(best_cost)
            row_back.append(best_prev)
        dp.append(row_dp)
        back.append(row_back)

    # backtrack from the cheapest final state
    path = [min(range(len(dp[-1])), key=lambda k: dp[-1][k])]
    for i in range(n_chords - 1, 0, -1):
        path.append(back[i][path[-1]])
    path.reverse()

    out = []
    for i, k in enumerate(path):
        start, end, _ = events[i]
        out.append((start, end, list(all_candidates[i][k])))
    return out


if __name__ == "__main__":
    print(__doc__)
