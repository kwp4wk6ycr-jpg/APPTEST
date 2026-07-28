#!/usr/bin/env python3
"""
form.py -- the song-level plan: which sections, how long, what repeats, and
what each section's last phrase lands on.

ROADMAP Phase 4.1 and 4.3.  PPM produces locally-plausible, globally-aimless
melodies.  Nothing inside melody_gen.py has any representation of "this is the
second chorus and it must be the same tune as the first", because its whole
input is one section's bar count.  This module is that missing representation:
it emits a list of SLOTS, and compose.py realises them.

WHAT THE CORPUS CANNOT TELL US, AND WHY THE PLAN ASSUMED IT COULD
=================================================================
ROADMAP 4.1 opens "Sample section sequences from corpus `.sections.json`
statistics".  That is not possible with this data, and the measurement is one
line -- `python scripts/form.py --measure` reproduces it:

    songs with a section sidecar                     30
    songs in which ANY section label occurs twice     0

Zero.  Every real pop song repeats its chorus; none of these do.  The reason is
structural rather than a data defect: Theorytab publishes ONE tab per DISTINCT
section, so a song with three choruses contributes a single "Chorus" entry.  The
sidecars list the sections that exist, in a canonical type order (Intro < Verse
< Pre-Chorus < Chorus < Bridge < Solo < Outro), and that ordering is an artifact
of the fetcher, not a playback order.  The larger corpus is no help either: the
26,175-entry SheetSage release has no section-type field at all -- its
`annotations` are num_beats/meters/keys/melody/harmony and nothing else.

So a sequence grammar sampled from this corpus would emit forms whose chorus
occurs exactly once, which contradicts the very next clause of ROADMAP 4.1
("chorus hook identical every time") and would make the Phase 4 exit criterion
unreachable by construction.

WHAT IS CORPUS-DERIVED HERE, AND WHAT IS NOT
============================================
Rather than claim the whole grammar or abandon it, the pieces are separated and
each is labelled, the same way derive_targets.py's LITERATURE_BANDS separates
its drum conventions from its measured melody bands:

  corpus-measured  section LENGTH in bars, per section type
                   (`corpus_section_lengths()`; mode 8 bars, Chorus median 14.5,
                   Verse 16, Pre-Chorus 8)
  corpus-measured  which optional sections a song HAS, and how often
                   (`corpus_section_rates()`; Bridge in 14/30 songs, Pre-Chorus
                   12/30, Intro 6/30) -- an inventory question, which is exactly
                   the question this data CAN answer
  corpus-measured  what a section's phrases END on, per section type
                   (`corpus_cadence_profile()`, see below)
  convention       the ORDER, and the repeat counts -- FORM_TEMPLATES

The convention part is the smaller part and it is the part that is honestly
unmeasurable here, so it is written as a literal table with its reasoning
attached rather than dressed up as a derivation.

WHAT THE CORPUS SAYS ABOUT 4.3'S CADENCE RULE
=============================================
ROADMAP 4.3: "Phrase endings land on 1/3/5 by cadence type; half-cadences on
2/7."  Measured over 131 phrases in the major-key QC sections:

    landing degree      1      2      3      4      5      6      7
    all phrases      29.8%   9.9%  26.0%   3.1%  11.5%  13.7%   6.1%
    section-final    40.0%  13.3%  15.6%   4.4%  11.1%   8.9%   6.7%

The tonic triad takes 67.2%, so the rule's direction is right -- but it is a
tendency, not a rule, and the taxonomy is incomplete in one specific way:
**degree 6 takes 13.7%, more than degree 5's 11.5%, and it appears nowhere in
the plan's list.**  That is the deceptive landing (the relative minor), and in
verses it reaches 22.0%.  A generator holding to "1/3/5 or 2/7" would refuse the
third most common ending in the corpus.

The section conditioning matters more than the cadence-type conditioning:

    Chorus      45.7% on 1, 0.0% on 7   -- closes hardest, never on the LT
    Verse       31.7% on 3, 22.0% on 6  -- weak closure, often deceptive
    Pre-Chorus   6.7% on 1, 40.0% on 5  -- hangs on the dominant

The Pre-Chorus row is the pre-chorus's textbook job (withhold resolution so the
chorus supplies it) falling out of a measurement that was not looking for it.
So cadence targets here are conditioned on SECTION TYPE and taken from the
corpus distribution, not from a fixed degree list.

These are TARGETS, not filters.  `cadence_targets()` returns a weight per degree
and compose.py uses it to bias the final note's sampling; nothing is rejected for
landing on 4.  A hard rule would manufacture a 100%-in-band metric of exactly the
kind Phase 2 spent its time deleting.

RECORD CONVENTION
=================
0-based bar/beatInBar, as melody_gen emits.  Slots carry absolute `startBar`.
"""
import argparse
import collections
import glob
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BAND_LO_PCT, BAND_HI_PCT = 25, 75
# The interquartile convention ic_profile.py, motif.py and derive_targets.py all
# use, so a band means one thing across the project.

DEFAULT_BARS = 8
# Fallback when a template names a section type the corpus has no length for.
# MEASURED: 8 is the modal section length (30 of 84 QC sections) and the modal
# length of every individual section type except Verse.

CELL_BARS = 2
# The unit sections are built from. motif.py measured that this corpus repeats
# at the 2-bar cell (best-pair similarity 0.909 at 2 bars vs 0.750 at 4), and
# ROADMAP 4.1's "2/4-bar units" is right about the unit. Kept as a name here so
# form and motif cannot drift apart on it.


# ---------------------------------------------------------------------------
# Corpus measurement -- the parts this data can actually answer
# ---------------------------------------------------------------------------
def _quantile(values, pct):
    if not values:
        return None
    v = sorted(values)
    return v[min(int(len(v) * pct / 100.0), len(v) - 1)]


def _sections(qc_only=True):
    from norm_model import load_corpus_sections
    out = {}
    for k, v in load_corpus_sections().items():
        if qc_only and not v.get("qcPassed"):
            continue
        out[k] = v
    return out


def corpus_section_lengths(qc_only=True, sections=None):
    """{label: {n, p25, median, p75, mode}} -- section length in bars.

    Bars are counted from the section's own sounded notes, so a section whose
    final note hangs over the barline counts that bar. That is deliberate: it is
    the number of bars the material OCCUPIES, which is what a form plan needs to
    allocate, and it is why 9 and 17 appear alongside 8 and 16 in the histogram.
    """
    secs = _sections(qc_only) if sections is None else sections
    from norm_model import prepare_section_records
    by = collections.defaultdict(list)
    for v in secs.values():
        recs, _scale, _bpb = prepare_section_records(v)
        sounded = [r for r in recs if not r.get("isRest")]
        if not sounded:
            continue
        by[str(v.get("section") or "Other")].append(
            max(r["bar"] for r in sounded) + 1)
    return {lab: {"n": len(v), "p25": _quantile(v, BAND_LO_PCT),
                  "median": statistics.median(v),
                  "p75": _quantile(v, BAND_HI_PCT),
                  "mode": collections.Counter(v).most_common(1)[0][0]}
            for lab, v in by.items()}


def corpus_section_rates(pattern=None):
    """{label: fraction of songs containing at least one} -- the INVENTORY
    question, which is the one the sidecars can answer honestly.

    Read from the `.sections.json` sidecars rather than corpus_aligned.json
    because the question is per-SONG, and a song contributes several sections.
    The sidecar's `file` field holds an absolute path from the machine that
    built it (a `handoff/` directory that no longer exists), so only the
    basename is parsed -- the path itself is dead and must not be resolved.
    """
    pattern = pattern or os.path.join(ROOT, "data", "validated_midis",
                                      "*.sections.json")
    files = sorted(glob.glob(pattern))
    have = collections.Counter()
    for f in files:
        with open(f) as fh:
            labels = {_label_of(x.get("file", "")) for x in json.load(fh)}
        have.update(labels)
    n = len(files) or 1
    return {"nSongs": len(files),
            "rate": {lab: c / n for lab, c in have.most_common()},
            "count": dict(have)}


def _label_of(path):
    """artist__song__Label__hash.json -> 'Label'."""
    base = os.path.basename(str(path).strip("_")).replace(".json", "")
    parts = base.split("__")
    return parts[2] if len(parts) >= 3 else "Other"


def corpus_form_repeats(pattern=None):
    """How many songs repeat ANY section label. The measurement that decides
    whether a sequence grammar can be sampled from this corpus at all.

    Kept as a function rather than a docstring number because it is the load
    bearing claim of this module: if a future corpus DOES carry playback order,
    this returns non-zero and FORM_TEMPLATES should be replaced by a derivation.
    """
    pattern = pattern or os.path.join(ROOT, "data", "validated_midis",
                                      "*.sections.json")
    files = sorted(glob.glob(pattern))
    repeated = 0
    for f in files:
        with open(f) as fh:
            labels = [_label_of(x.get("file", "")) for x in json.load(fh)]
        if len(labels) != len(set(labels)):
            repeated += 1
    return {"nSongs": len(files), "nWithRepeatedLabel": repeated,
            "canSampleSequences": repeated > 0}


def corpus_cadence_profile(qc_only=True, scale="major", sections=None):
    """{label: {degree: share}} for phrase-final scale degrees, plus 'ALL'.

    The phrase definition is ic_profile.phrases_of, NOT a new one -- generation
    and analysis have to share it or the target describes something the scorer
    cannot see. Phase 3.2 already paid for that lesson once (see DECISIONS 10.2).
    """
    from ic_profile import phrases_of
    from norm_model import prepare_section_records
    secs = _sections(qc_only) if sections is None else sections
    by = collections.defaultdict(collections.Counter)
    final = collections.Counter()
    n = 0
    for v in secs.values():
        recs, sc, bpb = prepare_section_records(v)
        if scale and sc != scale:
            continue
        sounded = sorted([r for r in recs if not r.get("isRest")],
                         key=lambda r: (r["bar"] * bpb + r["beatInBar"]))
        phrs = [p for p in phrases_of(sounded, bpb) if p]
        lab = str(v.get("section") or "Other")
        for i, p in enumerate(phrs):
            sd = sounded[p[-1]].get("sd")
            if sd is None:
                continue
            n += 1
            by[lab][sd] += 1
            by["ALL"][sd] += 1
            if i == len(phrs) - 1:
                final[sd] += 1
    out = {}
    for lab, c in by.items():
        t = sum(c.values())
        out[lab] = {"n": t, "share": {d: c.get(d, 0) / t for d in range(1, 8)}}
    t = sum(final.values()) or 1
    out["SECTION_FINAL"] = {"n": sum(final.values()),
                            "share": {d: final.get(d, 0) / t for d in range(1, 8)}}
    return {"byLabel": out, "nPhrases": n, "scale": scale}


# ---------------------------------------------------------------------------
# The convention part -- stated as convention
# ---------------------------------------------------------------------------
FORM_TEMPLATES = {
    # (sequence, tier, note). The sequence is a list of section LABELS; repeat
    # counts and order are the convention. Section lengths come from the corpus
    # at build time, never from this table.
    #
    # These are the three shapes that cover contemporary radio pop. They are
    # written out rather than generated from a grammar because there are only a
    # few of them and an explicit list can be read and argued with, which a
    # production-rule grammar with invented probabilities cannot.
    "verse-chorus": (
        ["Verse", "Chorus", "Verse", "Chorus", "Bridge", "Chorus"],
        "convention",
        "the default contemporary pop form; chorus 3x, bridge before the last"),
    "prechorus": (
        ["Intro", "Verse", "Pre-Chorus", "Chorus",
         "Verse", "Pre-Chorus", "Chorus", "Bridge", "Chorus"],
        "convention",
        "the same with the pre-chorus lift; the corpus's 12/30 pre-chorus rate "
        "is what makes this a coin-flip against verse-chorus"),
    "short": (
        ["Verse", "Chorus", "Verse", "Chorus"],
        "convention",
        "no bridge; the 16/30 of corpus songs with no bridge section"),
}

DEFAULT_TEMPLATE = "verse-chorus"

# Sections whose repeats are LITERAL (the hook must be the same tune every
# time) versus sections whose repeats are VARIED (A / A').
#
# This split is the whole point of the module and it is convention, but it is
# convention with a measurement behind it: motif.py found literal repetition to
# be the corpus's single most common device between 2-bar cells (present in
# 41.7% of sections, the highest of any relation), so "repeat it exactly" is
# what this corpus does more than anything else.
LITERAL_REPEAT = ("Chorus", "Intro", "Outro", "Chorus-Lead-Out")
VARIED_REPEAT = ("Verse", "Pre-Chorus", "Bridge")


def cadence_targets(label, profile=None):
    """{degree: weight} for a section's phrase endings, from the corpus.

    Conditioned on SECTION TYPE only. The obvious refinement -- also condition
    on whether the phrase is the section's last -- is deliberately NOT made, and
    that is a measurement rather than an omission: section-final phrases really
    do close harder in aggregate (40.0% on the tonic against 24.4% for
    non-final), but crossing that with the label leaves n<=11 in EVERY cell
    (Chorus-final 11, Verse-final 11, Pre-Chorus-final 7, Bridge-final 7). A
    seven-phrase distribution over seven degrees is one song's habit, and
    splitting a 131-phrase sample 15 ways to chase it would produce weights that
    look conditioned and are noise. The pooled SECTION_FINAL row stays in the
    profile as reported evidence; it does not steer generation.

    Falls back to the pooled 'ALL' distribution for a label the corpus has too
    little of. `source` in the return says which happened, because a caller
    silently getting the pooled average when it asked for a Bridge is exactly
    the kind of quiet substitution this repo keeps finding.
    """
    profile = profile or corpus_cadence_profile()
    by = profile["byLabel"]
    key = label if (label in by and by[label]["n"] >= MIN_CADENCE_N) else "ALL"
    row = by[key]
    return {"weights": dict(row["share"]), "n": row["n"], "source": key,
            "requested": label}


MIN_CADENCE_N = 10
# Below ten phrases a per-label landing distribution is one or two songs'
# idiosyncrasy. Measured counts: Verse 41, Chorus 35, Bridge 17, Pre-Chorus 15,
# Outro 12 clear it; everything else pools into ALL.


# ---------------------------------------------------------------------------
# Sampling a form
# ---------------------------------------------------------------------------
def _length_for(label, lengths, rng, jitter=True):
    """Bars for one section, from the corpus distribution for its type.

    Samples between p25 and p75 in whole 2-bar cells rather than taking the
    median, because a form whose every verse is exactly the median length is a
    form no song has. Snapped to CELL_BARS so the motif layer always has whole
    cells to work with.
    """
    row = lengths.get(label)
    if not row:
        return DEFAULT_BARS
    lo = row["p25"] or DEFAULT_BARS
    hi = row["p75"] or lo
    if not jitter or hi <= lo:
        n = int(round(row["median"]))
    else:
        n = rng.randint(int(lo), int(hi))
    n = max(CELL_BARS, int(round(n / CELL_BARS)) * CELL_BARS)
    return n


def sample_form(rng, template=None, lengths=None, jitter=True):
    """A list of slot dicts describing the whole song.

    Each slot:
      index       position in the song
      label       'Verse' / 'Chorus' / ...
      bars        length, corpus-sampled for the type
      startBar    absolute bar of the slot's first bar
      materialId  slots sharing this share melodic material
      variant     0 for the first statement, 1+ for a developed variant
      literal     True  -> this slot must be note-identical to variant 0
                  False -> this slot is a variation of variant 0
      cadence     the label whose landing distribution this slot targets

    `materialId` + `variant` + `literal` is the entire repetition scheme, and it
    is what makes the Phase 4 exit criteria checkable rather than asserted:
    "identical hooks across choruses" is "every literal slot with the same
    materialId emits the same notes", which compose.py can assert and a test can
    verify from the OUTPUT rather than from the code path taken.
    """
    name = template or DEFAULT_TEMPLATE
    if name not in FORM_TEMPLATES:
        raise ValueError(f"unknown form template {name!r}; "
                         f"have {sorted(FORM_TEMPLATES)}")
    seq, _tier, _note = FORM_TEMPLATES[name]
    lengths = lengths if lengths is not None else corpus_section_lengths()

    seen = collections.Counter()
    slots, bar = [], 0
    for i, label in enumerate(seq):
        variant = seen[label]
        seen[label] += 1
        literal = label in LITERAL_REPEAT
        if variant == 0:
            bars = _length_for(label, lengths, rng, jitter)
            first_bars = bars
        else:
            # A repeat is the same LENGTH as its first statement whether it is
            # literal or varied -- a varied verse is a different tune over the
            # same span, not a different span. Without this, an A' one cell
            # longer than A cannot be compared to it cell-for-cell and the
            # motivic-relation measurement has nothing to align.
            first_bars = next(s["bars"] for s in slots
                              if s["materialId"] == label and s["variant"] == 0)
            bars = first_bars
        slots.append({
            "index": i, "label": label, "bars": bars, "startBar": bar,
            "materialId": label, "variant": variant, "literal": literal,
            "cadence": label,
        })
        bar += bars
    return slots


def form_summary(slots):
    """One line per slot plus the totals, for --show and for report output."""
    total = sum(s["bars"] for s in slots)
    lines = [f"{len(slots)} sections, {total} bars"]
    for s in slots:
        kind = ("statement" if s["variant"] == 0
                else ("literal repeat" if s["literal"]
                      else f"variation {s['variant']}"))
        lines.append(f"  bar {s['startBar']:3d}  {s['label']:<12} "
                     f"{s['bars']:2d} bars  {kind}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="the song-level form plan")
    ap.add_argument("--measure", action="store_true",
                    help="the corpus facts this module rests on")
    ap.add_argument("--show", action="store_true", help="sample a form")
    ap.add_argument("--template", default=DEFAULT_TEMPLATE,
                    choices=sorted(FORM_TEMPLATES))
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    if not (a.measure or a.show):
        a.measure = a.show = True

    if a.measure:
        rep = corpus_form_repeats()
        print(f"CAN A SEQUENCE GRAMMAR BE SAMPLED FROM THIS CORPUS?")
        print(f"  songs with a section sidecar        {rep['nSongs']:3d}")
        print(f"  songs repeating ANY section label   "
              f"{rep['nWithRepeatedLabel']:3d}"
              f"   <- {'yes' if rep['canSampleSequences'] else 'NO'}")
        if not rep["canSampleSequences"]:
            print("  Theorytab publishes one tab per DISTINCT section, so the")
            print("  sidecars are an inventory, not a playback order. Sequence")
            print("  and repeat counts are convention here; see FORM_TEMPLATES.")

        rates = corpus_section_rates()
        print(f"\nSECTION INVENTORY, {rates['nSongs']} songs "
              f"(corpus-measured, and the part that IS answerable):")
        for lab, r in sorted(rates["rate"].items(), key=lambda x: -x[1]):
            print(f"  {lab:<24} {rates['count'][lab]:3d}/{rates['nSongs']} "
                  f"{r:6.1%}")

        lengths = corpus_section_lengths()
        print("\nSECTION LENGTH IN BARS (corpus-measured):")
        print("  %-24s %4s %5s %6s %5s %5s" % ("label", "n", "p25", "med",
                                               "p75", "mode"))
        for lab, r in sorted(lengths.items(), key=lambda x: -x[1]["n"]):
            print("  %-24s %4d %5s %6.1f %5s %5d"
                  % (lab, r["n"], r["p25"], r["median"], r["p75"], r["mode"]))

        prof = corpus_cadence_profile()
        print(f"\nPHRASE-FINAL SCALE DEGREE, {prof['nPhrases']} major-key "
              f"phrases (corpus-measured):")
        print("  %-22s %5s  %s" % ("", "n", "  ".join(
            f"  {d}  " for d in range(1, 8))))
        order = ["ALL", "SECTION_FINAL", "Verse", "Chorus", "Bridge",
                 "Pre-Chorus", "Outro"]
        for lab in order:
            row = prof["byLabel"].get(lab)
            if not row or row["n"] < MIN_CADENCE_N:
                continue
            cells = "  ".join("%5.1f%%" % (100 * row["share"][d])
                              for d in range(1, 8))
            print("  %-22s %5d  %s" % (lab, row["n"], cells))
        print("  NOTE degree 6 outranks degree 5 overall and reaches 22% in "
              "verses;\n       ROADMAP 4.3's '1/3/5 or 2/7' has no room for it.")

    if a.show:
        import random
        rng = random.Random(a.seed)
        slots = sample_form(rng, a.template)
        print(f"\nFORM '{a.template}' (seed {a.seed}) -- "
              f"{FORM_TEMPLATES[a.template][1]}:")
        print(form_summary(slots))
    return 0


if __name__ == "__main__":
    sys.exit(main())
