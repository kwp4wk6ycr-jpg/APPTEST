#!/usr/bin/env python3
"""
scripts/nct_classify.py -- non-chord-tone classification over aligned records.

Tier-1 module of the v9 theory-first analyzer (see
reports/theory_analysis_design.md, section 3.A "Non-chord-tone taxonomy and
treatment"). Consumes sequences of records in the pinned aligned-record
contract:

    { sd, inflection,                # diatonic degree 1-7 + chromatic alteration (semitones)
      pc, octave, bar, beatInBar, durBeats, isRest,
      chordRootSd, chordType, chordInversion, chordBorrowed, chordApplied,
      intervalAboveChordRoot,
      isChordTone, chordFactor }     # <- null on input; THIS module fills them

and fills, per sounded note:

    isChordTone : True / False / None (None when no chord sounds)
    chordFactor : 'root'|'3rd'|'5th'|'7th'|'9th'|'11th'|'13th' for chord tones
    nctType     : named NCT category for non-chord tones (see DECISION ORDER),
                  'nochord' when chordRootSd is null, None for chord tones/rests

Zero coupling policy: this module is standalone over hand-built record lists.
It deliberately does NOT import corpus_align / riff_lift / hookpad_to_midi --
the shared aligned-record schema is the only contract.  The scale-offset and
chord-stacking tables below are therefore duplicated from
scripts/hookpad_to_midi.py (SCALE_OFFSETS, build_chord_pitch_classes) with a
citation instead of an import; any change there must be mirrored here.

Public API:
    classify(records, meter=(4,4), scale="major", phrase_gap_beats=1.0)
    treatment_profile(records)     # records must already be classified
"""

import copy

# ---------------------------------------------------------------------------
# Scale tables -- duplicated verbatim from scripts/hookpad_to_midi.py
# SCALE_OFFSETS (standard church-mode / minor-variant semitone patterns;
# index 0 = scale degree 1 ... index 6 = scale degree 7).
# ---------------------------------------------------------------------------
SCALE_OFFSETS = {
    "major":         [0, 2, 4, 5, 7, 9, 11],
    "ionian":        [0, 2, 4, 5, 7, 9, 11],
    "minor":         [0, 2, 3, 5, 7, 8, 10],
    "aeolian":       [0, 2, 3, 5, 7, 8, 10],
    "dorian":        [0, 2, 3, 5, 7, 9, 10],
    "phrygian":      [0, 1, 3, 5, 7, 8, 10],
    "lydian":        [0, 2, 4, 6, 7, 9, 11],
    "mixolydian":    [0, 2, 4, 5, 7, 9, 10],
    "locrian":       [0, 1, 3, 5, 6, 8, 10],
    "harmonicminor": [0, 2, 3, 5, 7, 8, 11],
    "melodicminor":  [0, 2, 3, 5, 7, 9, 11],
    # Hookpad's "phrygianDominant" borrowed label (1 chord in the corpus, see
    # design doc section 2): phrygian with a major 3rd (5th mode of harmonic
    # minor) -- present in the corpus data but not in hookpad_to_midi.py's
    # table (that script falls back to major with a warning; here we map it
    # properly since borrowed 3rd quality decides chord-tone membership).
    "phrygiandominant": [0, 1, 4, 5, 7, 8, 10],
}

# Chord extension -> number of stacked diatonic thirds.  Same table as
# hookpad_to_midi.py CHORD_TONE_COUNT: standard Hookpad chord construction is
# "stack (type+1)/2 diatonic thirds above the root within the chord's scale":
# type 5 = root/3rd/5th triad, 7 adds the 7th, 9 the 9th, 11 the 11th,
# 13 the 13th.
CHORD_TONE_COUNT = {5: 3, 7: 4, 9: 5, 11: 6, 13: 7}

# Names for the k-th stacked third above the root (k = 0..6).
FACTOR_NAMES = ["root", "3rd", "5th", "7th", "9th", "11th", "13th"]

# ---------------------------------------------------------------------------
# Named constants (project rule: no unexplained magic numbers)
# ---------------------------------------------------------------------------
STEP_MAX_SEMITONES = 2
# Standard classical definition of conjunct motion: a "step" is a minor or
# major second (1-2 semitones); 3+ semitones is a leap/skip.  This is the
# boundary every NCT textbook definition (passing/neighbor/appoggiatura/
# escape) is written in terms of, and matches the task spec ("approached by
# leap (>2 semitones)").

PHRASE_GAP_BEATS = 1.0
# Default silence (between one note's end and the next note's onset) that
# reads as a phrase boundary.  One full beat is the smallest gap that is
# unambiguously a breath rather than an articulation gap at pop tempos
# (at 120 bpm, 0.5 s of silence); sub-beat gaps are routine staccato/
# note-shortening in the Theorytab corpus.  Exposed as a classify() parameter
# so callers with better phrase information can override it.

BEAT_EPS = 1e-6
# Float tolerance for "is this beat position on the integer grid" tests --
# beatInBar values come from rational beat arithmetic, so anything within
# 1e-6 of an integer is on-grid.  Same order of tolerance hitmetrics.py uses
# for its onset-grid comparisons.

# Metrical accent ranks.  This is the project's existing 3-level convention,
# NOT a new hierarchy: legacy/compose_v8.py's velocity accents (lines ~102-107 and
# _phrase_velocities) distinguish exactly downbeat (DOWNBEAT_VELOCITY_BOOST,
# beat % bar == 0) > other integer beats (STRONGBEAT_VELOCITY_BOOST,
# beat % 1 == 0) > off-beats (no boost), and hitmetrics.py's
# downbeat_vs_weakbeat_velocity_delta measures the same downbeat-vs-rest
# split.  Ranks are ordinal (used only for ">" comparisons), so the exact
# values carry no meaning beyond their order.
ACCENT_DOWNBEAT = 2   # beatInBar == 0
ACCENT_STRONG = 1     # other integer beats
ACCENT_OFFBEAT = 0    # everything else

# nctType values whose tension is discharged (used by treatment_profile's
# resolutionRate).  Everything except 'unresolved': passing/neighbor/
# appoggiatura/incomplete_neighbor/suspension/retardation resolve by step, an
# escape resolves by its characteristic leap, an anticipation resolves by
# becoming the next chord's tone, and a pedal is consonant again when the
# harmony returns.
RESOLVED_NCT_TYPES = {
    "passing", "neighbor", "appoggiatura", "incomplete_neighbor", "escape",
    "anticipation", "suspension", "retardation", "pedal",
}


# ---------------------------------------------------------------------------
# Pitch helpers (tonic-relative semitone space)
# ---------------------------------------------------------------------------
def _scale_offsets_for(name):
    key = (name or "major").strip().replace(" ", "").replace("_", "").lower()
    return SCALE_OFFSETS.get(key, SCALE_OFFSETS["major"])


def _degree_semitones(degree_idx, scale_name):
    """Semitone offset from tonic for a 0-based (possibly >6) scale-degree
    index, octave-folding so stacked thirds reach 9th/11th/13th.  Mirrors
    hookpad_to_midi.degree_semitones()."""
    offs = _scale_offsets_for(scale_name)
    octave_fold, idx = divmod(degree_idx, 7)
    return offs[idx] + 12 * octave_fold


def _parse_root_sd(root_sd):
    """chordRootSd is an int 1-7 in the corpus (Hookpad chord 'root'); also
    accept '#4'/'b6'-style strings for hand-built records.  Returns
    (degree_index_0based, accidental_semitones)."""
    if isinstance(root_sd, int):
        return root_sd - 1, 0
    s = str(root_sd).strip()
    acc, i = 0, 0
    while i < len(s) and s[i] in "#b":
        acc += 1 if s[i] == "#" else -1
        i += 1
    return int(s[i:]) - 1, acc


def note_pitch(rec, scale="major"):
    """Chromatic pitch of a record in tonic-relative semitones, from
    sd + inflection + octave (the schema's own key-relative encoding; the
    redundant `pc` field is ignored so hand-built records need not fill it)."""
    return (_degree_semitones(int(rec["sd"]) - 1, scale)
            + int(rec.get("inflection") or 0)
            + 12 * int(rec.get("octave") or 0))


def chord_pc_factors(rec, scale="major"):
    """Pitch-class set of the record's sounding chord, as an ordered list of
    (pc, factor_name) with pc in tonic-relative semitones mod 12.

    Standard Hookpad chord construction (see hookpad_to_midi.py
    build_chord_pitch_classes, which renders the corpus audibly with the same
    rule): stack diatonic thirds above the root *within the chord's scale* --
    the borrowed mode if chordBorrowed names one (mode mixture: the borrowed
    scale supplies the 3rd/6th/7th qualities, e.g. a 'minor'-borrowed i in a
    major key gets the b3), else the main key scale.  chordType picks how many
    thirds (CHORD_TONE_COUNT).  Inversion only reorders voicing, never changes
    the pitch-class set, so it is irrelevant here (task spec:
    "inversion-irrelevant").  Applied (secondary-function) chords are built on
    the written root exactly like hookpad_to_midi.py renders them (it warns
    and does the same), so classification stays consistent with what sounds.
    adds/omits/alterations are not part of the pinned record contract and are
    out of scope.

    Returns None when no chord sounds (chordRootSd null)."""
    root_sd = rec.get("chordRootSd")
    if root_sd is None:
        return None
    chord_scale = scale
    borrowed = rec.get("chordBorrowed")
    if borrowed:
        cand = str(borrowed).strip().replace(" ", "").replace("_", "").lower()
        if cand in SCALE_OFFSETS:
            chord_scale = cand
    root_idx, root_acc = _parse_root_sd(root_sd)
    n_tones = CHORD_TONE_COUNT.get(rec.get("chordType") or 5, 3)
    out = []
    for k in range(n_tones):
        semi = _degree_semitones(root_idx + 2 * k, chord_scale) + root_acc
        out.append((semi % 12, FACTOR_NAMES[k]))
    return out


def accent_rank(beat_in_bar):
    """Project metrical-accent convention (see ACCENT_* constants above,
    citing legacy/compose_v8.py / hitmetrics.py): downbeat > integer beats >
    off-beats."""
    b = float(beat_in_bar)
    if abs(b) < BEAT_EPS:
        return ACCENT_DOWNBEAT
    if abs(b - round(b)) < BEAT_EPS:
        return ACCENT_STRONG
    return ACCENT_OFFBEAT


def accent_name(beat_in_bar):
    return {ACCENT_DOWNBEAT: "downbeat", ACCENT_STRONG: "strong",
            ACCENT_OFFBEAT: "offbeat"}[accent_rank(beat_in_bar)]


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------
def _is_step(iv):
    return 0 < abs(iv) <= STEP_MAX_SEMITONES


def _is_leap(iv):
    return abs(iv) > STEP_MAX_SEMITONES


def _chord_id(rec):
    """Chord identity for change detection (voicing-irrelevant)."""
    return (rec.get("chordRootSd"), rec.get("chordType"),
            rec.get("chordBorrowed"))


def _member_factor(pitch, pc_factors):
    """First chord factor whose pitch class matches, or None."""
    if pc_factors is None:
        return None
    pc = pitch % 12
    for cpc, name in pc_factors:
        if cpc == pc:
            return name
    return None


def _linear_type(p, rv, accented):
    """Rules 3-6 of classify()'s decision order: the purely interval-based
    part of the taxonomy, as a pure function of the approach interval `p`,
    the resolution interval `rv` (both signed semitones) and whether the note
    is metrically accented relative to its resolution.  None = no linear rule
    claims this figure.

    This exists as ONE function with TWO callers on purpose.  classify()
    reads it forwards (given a resolution, name the figure) and
    resolution_options() reads it backwards (given a figure, which
    resolutions name it).  Generation and analysis therefore cannot drift
    apart by editing one and forgetting the other -- the failure mode a
    second, "equivalent" copy of these four conditions would invite."""
    if p is None or rv is None:
        return None
    if _is_step(p) and _is_step(rv):
        return "passing" if p * rv > 0 else "neighbor"
    if _is_leap(p) and _is_step(rv):
        return "appoggiatura" if accented else "incomplete_neighbor"
    if _is_step(p) and _is_leap(rv) and p * rv < 0:
        return "escape"
    return None


def classify(records, meter=(4, 4), scale="major",
             phrase_gap_beats=PHRASE_GAP_BEATS):
    """Fill isChordTone / chordFactor / nctType on a sequence of aligned
    records (monophonic melody).  Returns NEW record dicts in the input
    order; inputs are not mutated.

    `scale` is the main key's scale/mode name ("major" by default -- the
    schema encodes sd/inflection relative to the key, so the caller that
    knows the section key passes its scale here).  `meter` gives the bar
    length in beats (meter[0] beats per bar, beatInBar/durBeats expressed in
    the meter's own beat unit -- the corpus convention).

    DECISION ORDER for a sounded non-chord tone (fixed, so every ambiguous
    case is deterministic; p = approach interval from the previous sounded
    note in the phrase, r = resolution interval to the next one, both in
    signed semitones):

      0. nochord      -- chordRootSd is null: isChordTone=None, excluded
                         from treatment stats.
         (chord tone)  -- pitch class in the chord's pc set: not an NCT.
      1. suspension / retardation -- p == 0, the previous note sounded over a
         DIFFERENT chord of which it was a chord tone (the preparation), and
         the note resolves by step: down = suspension, up = retardation.
         Checked first because preparation-by-tie is the strongest, most
         specific signal in the classical taxonomy; a prepared accented
         dissonance is never called an appoggiatura.
      2. pedal        -- an INTERIOR note of a maximal same-pitch run whose
         first and last notes are chord tones of their own chords, while this
         one is not.  A pedal is a property of the whole repeated-pitch SPAN
         ("consonant, then held through a harmonic change, then consonant
         again"), not of one note's two immediate neighbours: the earlier
         `p == 0 and r == 0` form recognised only the exactly-3-note figure
         and dropped every interior note of a longer pedal into
         'unresolved', which is the one label that is definitely wrong for a
         pitch the harmony returns to.  Disjoint from suspension (which needs
         a step resolution) but kept after it so the precedence is total, not
         case-by-case.
      3. passing      -- step approach, step departure in the SAME direction.
      4. neighbor     -- step approach, step departure in the OPPOSITE
         direction.  Steps 3-4 come before appoggiatura: approach interval
         (step vs leap) outranks metrical accent, so an ACCENTED upper/lower
         neighbor stays 'neighbor' -- this is the documented resolution of
         the classic neighbor-vs-appoggiatura ambiguity (some textbooks call
         any accented step-approached dissonance an appoggiatura; we don't,
         deterministically).
      5. appoggiatura / incomplete_neighbor -- leap approach
         (> STEP_MAX_SEMITONES) and step resolution.  Which of the two it is
         is decided by metrical accent relative to the resolution
         (accent_rank(note) > accent_rank(next), project accent convention):
         accented = 'appoggiatura', unaccented = 'incomplete_neighbor'.
         The accent test is not decoration -- an appoggiatura IS an accented
         dissonance by definition (it leans on the beat; that is what the
         name means), so folding the unaccented leap-in/step-out figure into
         it, as this module used to, mislabels a genuinely different gesture.
         Both resolve by step, so both are in RESOLVED_NCT_TYPES; they are
         separated because generation cares about the difference (an accented
         dissonance needs a strong beat to lean on and 3.2 places it
         deliberately).
      6. escape (echappee) -- step approach, LEAP departure in the opposite
         direction.
      7. anticipation -- the note's pitch is a chord tone of the chord
         sounding at the note's end (approximated by the next in-phrase
         note's chord, since the schema carries chords at note onsets), that
         chord differs from the current one.  Checked late so genuinely
         linear figures (passing etc.) that happen to hit next-chord tones
         keep their linear names, and before unresolved per the task spec
         ("anticipation before unresolved"): the tension IS discharged, by
         the harmony moving to the note.
      8. unresolved   -- everything left: last sounded note of its phrase
         (next phrase gap >= phrase_gap_beats, or end of sequence), or a
         dissonance left by leap / not left at all in a way none of the
         patterns above claim.  A FIRST-CLASS category (design doc 3.A:
         modern pop leaves 4ths/9ths hanging), not an error bucket.

    Phrase-initial NCTs (no previous sounded note) skip the approach-based
    rules: they are 'anticipation' if rule 7 matches, else 'appoggiatura' if
    they resolve by step and are accented relative to the resolution (the
    incomplete-appoggiatura figure: no approach is maximally disjunct), else
    'unresolved'.
    """
    beats_per_bar = float(meter[0])
    out = [copy.copy(r) for r in records]

    # Order internally by onset; keep mapping back to input order.
    def onset(r):
        return float(r["bar"]) * beats_per_bar + float(r["beatInBar"])

    order = sorted(range(len(out)), key=lambda i: onset(out[i]))
    sounded = [i for i in order if not out[i].get("isRest")]

    # Rests: nothing to classify.
    for i in order:
        if out[i].get("isRest"):
            out[i]["isChordTone"] = None
            out[i]["chordFactor"] = None
            out[i]["nctType"] = None

    # Precompute pitch / chord data / phrase segmentation over sounded notes.
    info = {}
    for i in sounded:
        r = out[i]
        info[i] = {
            "pitch": note_pitch(r, scale),
            "pcf": chord_pc_factors(r, scale),
            "onset": onset(r),
            "end": onset(r) + float(r["durBeats"]),
        }

    # Phrase boundaries: a rest record OR a silence >= phrase_gap_beats
    # between consecutive sounded notes splits phrases.
    rest_onsets = [onset(out[i]) for i in order if out[i].get("isRest")]
    phrases = []
    cur = []
    for k, i in enumerate(sounded):
        if cur:
            prev_i = cur[-1]
            gap = info[i]["onset"] - info[prev_i]["end"]
            rest_between = any(info[prev_i]["end"] - BEAT_EPS <= ro
                               < info[i]["onset"] + BEAT_EPS
                               for ro in rest_onsets)
            if gap >= phrase_gap_beats - BEAT_EPS or rest_between:
                phrases.append(cur)
                cur = []
        cur.append(i)
    if cur:
        phrases.append(cur)

    # Maximal same-pitch runs within each phrase, for rule 2 (pedal): index ->
    # (first, last) sounded index of the run it belongs to.  Runs never cross a
    # phrase boundary, for the same reason approach/resolution intervals don't.
    runs = {}
    for phrase in phrases:
        s = 0
        while s < len(phrase):
            e = s
            while (e + 1 < len(phrase)
                   and info[phrase[e + 1]]["pitch"] == info[phrase[s]]["pitch"]):
                e += 1
            for k in range(s, e + 1):
                runs[phrase[k]] = (phrase[s], phrase[e])
            s = e + 1

    def _is_consonant(j):
        return (info[j]["pcf"] is not None
                and _member_factor(info[j]["pitch"], info[j]["pcf"]) is not None)

    for phrase in phrases:
        for k, i in enumerate(phrase):
            r = out[i]
            d = info[i]
            pcf = d["pcf"]

            # Rule 0: no sounding chord.
            if pcf is None:
                r["isChordTone"] = None
                r["chordFactor"] = None
                r["nctType"] = "nochord"
                continue

            factor = _member_factor(d["pitch"], pcf)
            if factor is not None:
                r["isChordTone"] = True
                r["chordFactor"] = factor
                r["nctType"] = None
                continue

            r["isChordTone"] = False
            r["chordFactor"] = None

            prev_i = phrase[k - 1] if k > 0 else None
            next_i = phrase[k + 1] if k + 1 < len(phrase) else None
            p = (d["pitch"] - info[prev_i]["pitch"]) if prev_i is not None else None
            rv = (info[next_i]["pitch"] - d["pitch"]) if next_i is not None else None

            prev_was_ct_of_other_chord = (
                prev_i is not None
                and _chord_id(out[prev_i]) != _chord_id(r)
                and info[prev_i]["pcf"] is not None
                and _member_factor(info[prev_i]["pitch"],
                                   info[prev_i]["pcf"]) is not None
            )
            next_chord_differs = (
                next_i is not None
                and _chord_id(out[next_i]) != _chord_id(r)
                and info[next_i]["pcf"] is not None
            )

            # Rule 1: suspension / retardation.
            if (p == 0 and prev_was_ct_of_other_chord
                    and rv is not None and _is_step(rv)):
                r["nctType"] = "suspension" if rv < 0 else "retardation"
                continue

            # Rule 2: pedal -- an interior note of a same-pitch run that is
            # consonant at both ends of the run (see docstring).
            run_first, run_last = runs[i]
            if (i != run_first and i != run_last
                    and _is_consonant(run_first) and _is_consonant(run_last)):
                r["nctType"] = "pedal"
                continue

            # Rules 3-6: the interval-based taxonomy, shared with
            # resolution_options() so generation and analysis cannot drift.
            accented = (next_i is not None
                        and accent_rank(r["beatInBar"])
                        > accent_rank(out[next_i]["beatInBar"]))
            linear = _linear_type(p, rv, accented)
            if linear is not None:
                r["nctType"] = linear
                continue

            # Phrase-initial step resolution (no approach): incomplete
            # appoggiatura when accented relative to its resolution.
            if (p is None and rv is not None and _is_step(rv)
                    and next_i is not None
                    and accent_rank(r["beatInBar"])
                    > accent_rank(out[next_i]["beatInBar"])):
                r["nctType"] = "appoggiatura"
                continue

            # Rule 7: anticipation.
            if (next_chord_differs
                    and _member_factor(d["pitch"], info[next_i]["pcf"])
                    is not None):
                r["nctType"] = "anticipation"
                continue

            # Rule 8: unresolved.
            r["nctType"] = "unresolved"

    return out


# ---------------------------------------------------------------------------
# Generate mode -- classify() read backwards
# ---------------------------------------------------------------------------
# classify() answers "this note resolved like THIS, so it is a passing tone".
# A generator needs the same taxonomy asked the other way round: "I want to
# put a dissonance here -- is there any continuation that would make it a
# named figure rather than a hanging wrong note?"  Same rule table
# (_linear_type), read backwards.  ROADMAP Phase 3.2 calls this the
# highest-leverage single change in the plan, because it turns the module from
# a post-hoc scorer into the thing that decides what may be written.
#
# What this deliberately does NOT offer as an admissibility route:
#   * pedal    -- decidable only over a whole same-pitch run, whose end is in
#                 the generator's future.  Offering it here would mean
#                 promising a resolution the generator cannot yet guarantee.
#   * unresolved -- by construction: it is the absence of a resolution.  The
#                 band-level target (nct resolution rate) is what permits
#                 unresolved notes at all; admissibility is about the notes
#                 the generator claims ARE resolved.
def resolution_options(pitch, prev_pitch, pcf, next_pcf, beat_in_bar,
                       next_beat_in_bar, continuations,
                       prev_was_prepared=False):
    """{continuation_pitch: nctType} for every continuation in
    `continuations` that gives `pitch` a legal named resolution.

    pitch / prev_pitch  : tonic-relative semitones (note_pitch's space);
                          prev_pitch None = phrase-initial.
    pcf / next_pcf      : chord_pc_factors() of this note's chord and the next
                          note's chord (None = no chord sounding).
    beat_in_bar / next_beat_in_bar : for the accent test rule 5 needs.
    prev_was_prepared   : the previous note was a chord tone of a DIFFERENT
                          chord (classify()'s prev_was_ct_of_other_chord) --
                          the precondition for suspension/retardation.

    An empty dict means: writing `pitch` here leaves a dissonance that this
    taxonomy has no name for, whatever comes next."""
    if pcf is not None and _member_factor(pitch, pcf) is not None:
        raise ValueError("resolution_options is for non-chord tones; "
                         f"pitch {pitch} is a chord tone of this chord")
    accented = (next_beat_in_bar is not None
                and accent_rank(beat_in_bar) > accent_rank(next_beat_in_bar))
    p = None if prev_pitch is None else pitch - prev_pitch
    anticipates = (next_pcf is not None
                   and _member_factor(pitch, next_pcf) is not None)

    out = {}
    for cand in continuations:
        rv = cand - pitch
        # Rule 1 (suspension/retardation) outranks the linear rules, exactly
        # as in classify().
        if p == 0 and prev_was_prepared and _is_step(rv):
            out[cand] = "suspension" if rv < 0 else "retardation"
            continue
        linear = _linear_type(p, rv, accented)
        if linear is not None:
            out[cand] = linear
            continue
        # Phrase-initial step resolution: classify()'s no-approach branch.
        if p is None and _is_step(rv) and accented:
            out[cand] = "appoggiatura"
            continue
        # Rule 7 (anticipation) is a property of pitch and harmony alone, so
        # it licenses EVERY continuation -- but only after the linear rules
        # have had their say, which is classify()'s order.
        if anticipates:
            out[cand] = "anticipation"
    return out


def nct_admissible(pitch, prev_pitch, pcf, next_pcf, beat_in_bar,
                   next_beat_in_bar, continuations, prev_was_prepared=False):
    """True if `pitch` may be written here: it is a chord tone, or there is no
    chord sounding, or it is an NCT with at least one legal resolution
    available in `continuations`."""
    if pcf is None:
        return True
    if _member_factor(pitch, pcf) is not None:
        return True
    return bool(resolution_options(pitch, prev_pitch, pcf, next_pcf,
                                   beat_in_bar, next_beat_in_bar,
                                   continuations, prev_was_prepared))


# ---------------------------------------------------------------------------
# Treatment profile
# ---------------------------------------------------------------------------
def treatment_profile(records):
    """Summary statistics over already-classified records, for the deviation
    engine (norm_model.py) downstream.

    Returns {
      chordToneRate:         chord tones / (chord tones + NCTs) -- 'nochord'
                             notes and rests excluded (task spec),
      nctTypeHistogram:      {nctType: count} over real NCTs,
      nctByMetricalPosition: {'downbeat'|'strong'|'offbeat': count} over real
                             NCTs (project accent convention, accent_name()),
      resolutionRate:        fraction of NCTs whose tension is discharged
                             (nctType in RESOLVED_NCT_TYPES, i.e. everything
                             but 'unresolved'),
      nNotes, nChordTones, nNCTs, nNoChord: raw evidence counts (project
                             rule: every rate ships with its counts).
    }"""
    ct = nct = nochord = 0
    hist = {}
    by_pos = {"downbeat": 0, "strong": 0, "offbeat": 0}
    resolved = 0
    for r in records:
        if r.get("isRest"):
            continue
        if r.get("nctType") == "nochord":
            nochord += 1
            continue
        if r.get("isChordTone"):
            ct += 1
        elif r.get("isChordTone") is False:
            nct += 1
            t = r.get("nctType")
            hist[t] = hist.get(t, 0) + 1
            by_pos[accent_name(r["beatInBar"])] += 1
            if t in RESOLVED_NCT_TYPES:
                resolved += 1
    denom = ct + nct
    return {
        "chordToneRate": (ct / denom) if denom else None,
        "nctTypeHistogram": hist,
        "nctByMetricalPosition": by_pos,
        "resolutionRate": (resolved / nct) if nct else None,
        "nNotes": denom,
        "nChordTones": ct,
        "nNCTs": nct,
        "nNoChord": nochord,
    }
