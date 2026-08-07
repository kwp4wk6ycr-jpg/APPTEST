#!/usr/bin/env python3
"""
schema_mine.py -- T6 of the v9 theory-first analyzer: idiom/schema mining
(reports/theory_analysis_design.md section 3.E).

Mines recurring melodic-harmonic FRAMES (pop schemata, in the Gjerdingen
galant-schema sense) from aligned records in the pinned contract that
corpus_align.py / riff_lift.py emit.  This is the theory-grounded replacement
for the app's chromatic-interval extractMotifs (app/hit-lab.template.html
~line 1238): the same n-gram machinery, but run over
scale-degree-with-harmony tuples instead of chromatic intervals.

FRAME KEY DESIGN
================
A frame covers a window of n consecutive sounded notes (n = MIN_FRAME_LEN ..
MAX_FRAME_LEN, default 2..8) inside one phrase (windows never cross a phrase
boundary; see PHRASE SEGMENTATION).  The key is the string

    L{n}|s:{sdSteps}|c:{chordCtx}|i:{inflections}|m:{metClasses}|r:{rhythm}

built from five components:

  sdSteps  (n-1 values)  Signed DIATONIC degree-step motion between
           consecutive notes, computed from full degree positions
           pos = (sd - 1) + 7 * octave when both notes carry an octave
           (corpus and lifted records always do).  When octave is missing
           (hand-built records), the step is octave-folded to the nearest
           representative in [-3 .. +3] via ((sd2 - sd1) + 3) % 7 - 3 --
           the minimal-diatonic-motion assumption; a fifth (+/-4) folds to a
           fourth, which is only ever exercised by octave-less test data.
  chordCtx (n values)    Each note's intervalAboveChordRoot (0-6 diatonic
           steps above the sounding chord's root, the contract field), or
           'x' when no chord sounds.  Chord type / inversion / borrowed /
           root inflection are DELIBERATELY excluded: riff_lift can never
           see borrowed annotations (documented asymmetry in its header)
           and only distinguishes triads vs 7ths, so keying on them would
           make corpus and riff frames incomparable -- and with a 22-song
           corpus it would starve every count.  Root-relative position is
           the load-bearing harmonic axis.
  infl     (n values)    Each note's chromatic inflection in semitones
           (contract field), so a move TO b7 is a different frame from a
           move to natural 7 even though the diatonic step is the same.
  met      (n values)    Metrical class of each note, 'd'/'s'/'o' =
           downbeat/strong/offbeat via nct_classify.accent_name() -- the
           project's existing 3-level convention (legacy/compose_v8.py velocity
           accents), imported, not re-invented.  Corpus beatInBar is
           1-indexed (corpus_align.py convention) and is normalized to the
           0-based convention accent_name() expects by subtracting 1.
           accent_name()'s on-grid test uses nct_classify.BEAT_EPS (1e-6) --
           tight enough only for exact rational beat arithmetic, not for
           MIDI-lifted onsets, which can carry float/tick-rounding or
           genuine performance jitter many orders of magnitude bigger than
           1e-6 beat.  So the beat position is first snapped to the SAME
           IOI_GRID_PER_BEAT lattice used for rhythm (below) before
           accent_name() sees it -- one jitter-absorption mechanism, reused,
           rather than a second tolerance invented just for met class.
  rhythm   (n-1 values)  IOI-ratio classes: each inter-onset interval,
           QUANTIZED to the 1/12-beat grid (IOI_GRID_PER_BEAT below), then
           divided by the window's own first quantized IOI and rounded to
           RATIO_DECIMALS -- verbatim the app's _rhythmRatioPattern
           convention (ratios of consecutive IOIs to the first, 3 decimals)
           applied to beat-quantized IOIs instead of raw seconds.
           Quantization grid provenance: Hooktheory beats sit on a 1/4-beat
           grid plus exact 1/3 triplet subdivisions, so the minimal common
           lattice is 1/12 beat (see corpus_align.py's FLOAT_EPS comment).

THE KEY PROPERTY (the whole point of the representation):

  * Transposition-merge: two statements of the same idea at different scale
    degrees over correspondingly shifted harmony hash to the SAME frame.
    Proof sketch: diatonic transposition by k steps adds k to every degree
    position, so all sdSteps are unchanged; it adds k to both melody degree
    and chord root, so every chordCtx = (sd - root) % 7 is unchanged;
    rhythm and metrical placement are untouched.  (Chromatic-interval
    n-grams FAIL this: 5-3 and 6-4 in major are different semitone
    intervals.)
  * Harmony-split: identical chromatic intervals + rhythm over DIFFERENT
    harmonic contexts hash to DIFFERENT frames, because chordCtx differs
    (e.g. degree 1 over I is ctx 0; the same note over vi is ctx 2).
    (Chromatic-interval n-grams FAIL this too: they never see the chord.)

PHRASE SEGMENTATION
===================
Windows are taken inside chains of consecutive sounded notes.  A chain
breaks between two notes when (a) a rest record's onset falls between the
first note's end and the second's onset (corpus rests are explicit), or
(b) the silent gap (next onset - previous note end) is >= PHRASE_GAP_BEATS
(imported from nct_classify.py -- the same one-beat "breath" rule its
phrase segmentation uses), or (c) the raw IOI is <= 0 (simultaneous or
disordered onsets carry no melodic order).

SALIENCE (spread-weighted)
==========================
    salience(f) = len(f)**SALIENCE_LENGTH_EXPONENT
                  * spread(f) * log2(1 + count(f))

  spread = number of distinct songs with >= 1 occurrence.  It enters
  LINEARLY because cross-song currency is the genre-vs-idiom axis: a frame
  used 20x in one song is that song's idiom (spread 1); used across 15
  songs it is a genre schema.  count enters through log2(1 + .) -- standard
  tf-idf-style log-tf damping -- precisely so one song's obsessive
  repetition cannot outrank cross-song currency.  The length exponent 2 is
  the app's MOTIF_LENGTH_EXPONENT convention (hit-lab.template.html ~line
  1223, verified there against compose_v8's hooks: linear length let a
  trivial 2-note fragment outscore the real 6-note hook), reused so both
  miners rank length the same way.

CONSPICUOUS AVOIDANCE
=====================
For each of the top-N corpus schemata by salience that the riff does NOT
use: expected count = corpus rate x riff opportunity, i.e.

    p        = corpus_count(f) / corpus_total_windows(len(f))
    expected = p * riff_windows(len(f))

Flag when expected >= AVOIDANCE_MIN_EXPECTED (3.0) and observed == 0.
Threshold provenance (one-sided binomial tail): under the corpus rate the
probability of observing zero of the riff's m windows matching is
P(X=0) = (1-p)^m <= e^(-p*m) = e^(-expected); expected >= 3 caps that at
e^-3 ~= 0.0498 < 0.05, the conventional 5% level.  The exact (1-p)^m is
also reported per flagged frame.

Public API:
    frame_key_from_records(records, ...)          # one window -> key
    extract_frames(records, ...)                  # one record stream
    mine_frames(sections, ...)                    # corpus -> frame table
    riff_frames(riff_records, corpus_table, ...)  # riff vs corpus report
    save_table / load_table

CLI:
    python3 scripts/schema_mine.py --build          # mine QC corpus ->
                                                    #   data/schema_frames.json
    python3 scripts/schema_mine.py --riff some.mid  # riff vs built table
    python3 scripts/schema_mine.py --verify         # acceptance self-checks
"""

import argparse
import json
import math
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# Reused single-source conventions (README rule: no duplicated constants):
# accent_name = the project 3-level metrical convention; PHRASE_GAP_BEATS /
# BEAT_EPS = nct_classify's phrase-break and grid tolerances;
# build_meter_segments = corpus_align's bar<->beat map (inverted here).
from nct_classify import accent_name, PHRASE_GAP_BEATS, BEAT_EPS  # noqa: E402
from corpus_align import build_meter_segments  # noqa: E402

CORPUS_PATH = os.path.join(ROOT, "data", "corpus_aligned.json")
TABLE_PATH = os.path.join(ROOT, "data", "schema_frames.json")

MIN_FRAME_LEN = 2
MAX_FRAME_LEN = 8
# Frame lengths mined.  Lower bound 2 = the shortest n-gram that encodes any
# motion (the app's MOTIF_MIN_LEN).  Upper bound 8 covers compose_v8's
# 8-note hook statement head (HOOK_A degrees 5,5,3,6,1,5,6,6) -- the longest
# hand-authored idea the acceptance tests pin -- while staying countable on
# a 5,154-note corpus.

IOI_GRID_PER_BEAT = 12
# IOI quantization: 12 subdivisions per beat = the minimal common lattice of
# Hooktheory's 1/4-beat grid and its exact 1/3 triplet subdivisions
# (provenance: corpus_align.py FLOAT_EPS comment, "minimum spacing 1/12
# beat").

RATIO_DECIMALS = 3
# Rhythm ratios rounded to 3 decimals -- verbatim the app's
# _rhythmRatioPattern convention (hit-lab.template.html ~line 1232).

SALIENCE_LENGTH_EXPONENT = 2
# = the app's MOTIF_LENGTH_EXPONENT (see SALIENCE section of the module
# docstring for the shared rationale).

AVOIDANCE_MIN_EXPECTED = 3.0
# Binomial-tail threshold: expected >= 3 => P(zero matches) <= e^-3 ~ 0.0498
# < 0.05 (docstring, CONSPICUOUS AVOIDANCE).

DEFAULT_BEATS_PER_BAR = 4.0
# Fallback bar length for 0-indexed record streams with no meter info --
# the 4/4 default every other module (nct_classify.classify's meter=(4,4))
# uses.

MET_ABBREV = {"downbeat": "d", "strong": "s", "offbeat": "o"}


# ---------------------------------------------------------------------------
# Onset reconstruction
# ---------------------------------------------------------------------------
def _corpus_abs_beat(segments, bar, beat_in_bar):
    """Invert corpus_align.bar_and_beat(): 1-indexed (bar, beatInBar) plus
    the section's meter segments -> absolute 1-indexed beat.  Exact inverse
    within a segment (offset = (bar - bars_before - 1) * num + (bib - 1));
    the owning segment is the last one whose cumulative bar count is below
    the record's bar."""
    seg = segments[0]
    for s in segments:
        if s[2] < bar:  # bars_before < bar
            seg = s
        else:
            break
    start, num, bars_before = seg
    return start + (bar - bars_before - 1) * num + (beat_in_bar - 1)


def _prepare_stream(records, one_indexed=False, meters=None,
                    beats_per_bar=DEFAULT_BEATS_PER_BAR,
                    phrase_gap_beats=PHRASE_GAP_BEATS):
    """Turn a record stream into chains of note views (phrase segments).

    Each view: {sd, infl, octave, ctx, met, onset, end}.  `one_indexed=True`
    = corpus convention (1-indexed bar/beatInBar, per-section `meters`
    list); False = riff_lift / hand-built convention (0-based bar/beatInBar,
    constant meter of `beats_per_bar`).  Chain-break rules: module
    docstring, PHRASE SEGMENTATION."""
    if one_indexed:
        segments = build_meter_segments(meters or [])
        onset_of = lambda r: _corpus_abs_beat(
            segments, r["bar"], r["beatInBar"])
        bib_of = lambda r: r["beatInBar"] - 1
    else:
        onset_of = lambda r: (float(r["bar"]) * beats_per_bar
                              + float(r["beatInBar"]))
        bib_of = lambda r: r["beatInBar"]

    ordered = sorted(records, key=onset_of)
    rest_onsets = [onset_of(r) for r in ordered if r.get("isRest")]
    chains, cur = [], []
    prev_end = None
    for r in ordered:
        if r.get("isRest"):
            continue
        onset = onset_of(r)
        view = {
            "sd": r["sd"],
            "infl": int(r.get("inflection") or 0),
            "octave": r.get("octave"),
            "ctx": r.get("intervalAboveChordRoot"),
            "met": accent_name(_quantize_beat(bib_of(r))),
            "onset": onset,
            "end": onset + float(r["durBeats"]),
        }
        if cur:
            gap = onset - prev_end
            ioi = onset - cur[-1]["onset"]
            rest_between = any(prev_end - BEAT_EPS <= ro < onset + BEAT_EPS
                               for ro in rest_onsets)
            if rest_between or gap >= phrase_gap_beats - BEAT_EPS \
                    or ioi <= BEAT_EPS:
                chains.append(cur)
                cur = []
        cur.append(view)
        prev_end = view["end"]
    if cur:
        chains.append(cur)
    return chains


# ---------------------------------------------------------------------------
# Frame key
# ---------------------------------------------------------------------------
def _sd_step(a, b):
    """Signed diatonic step between two note views (docstring, sdSteps)."""
    if a["octave"] is not None and b["octave"] is not None:
        return ((b["sd"] - 1) + 7 * b["octave"]) - ((a["sd"] - 1) + 7 * a["octave"])
    return ((b["sd"] - a["sd"]) + 3) % 7 - 3  # octave-less fold to [-3, +3]


def _quantize_ioi(ioi):
    return round(ioi * IOI_GRID_PER_BEAT) / IOI_GRID_PER_BEAT


def _quantize_beat(b):
    """Snap a beat position to the IOI_GRID_PER_BEAT lattice (docstring,
    met).  Same formula as _quantize_ioi, applied to an absolute beat
    position instead of an interval, so accent_name()'s tight BEAT_EPS
    integer test sees a jitter-free value."""
    return round(b * IOI_GRID_PER_BEAT) / IOI_GRID_PER_BEAT


def _rhythm_ratios(iois):
    """App _rhythmRatioPattern convention over beat-quantized IOIs."""
    base = iois[0]
    if not base > 0:
        return [1.0] * len(iois)
    return [round(x / base, RATIO_DECIMALS) for x in iois]


def _key_from_views(window):
    n = len(window)
    steps = [_sd_step(window[j], window[j + 1]) for j in range(n - 1)]
    ctx = ["x" if w["ctx"] is None else str(int(w["ctx"])) for w in window]
    infl = [str(w["infl"]) for w in window]
    met = [MET_ABBREV[w["met"]] for w in window]
    iois = [_quantize_ioi(window[j + 1]["onset"] - window[j]["onset"])
            for j in range(n - 1)]
    ratios = _rhythm_ratios(iois)
    return ("L%d|s:%s|c:%s|i:%s|m:%s|r:%s" % (
        n,
        ",".join("%+d" % s for s in steps),
        ",".join(ctx),
        ",".join(infl),
        "".join(met),
        ",".join("%g" % r for r in ratios)))


def frame_key_from_records(records, one_indexed=False, meters=None,
                           beats_per_bar=DEFAULT_BEATS_PER_BAR):
    """Frame key of a record sequence treated as ONE window (no phrase
    segmentation applied) -- the test/verification entry point for
    hand-built windows."""
    chains = _prepare_stream(records, one_indexed, meters, beats_per_bar,
                             phrase_gap_beats=float("inf"))
    if len(chains) != 1:
        raise ValueError("records did not form a single window "
                         f"({len(chains)} chains; simultaneous onsets?)")
    return _key_from_views(chains[0])


# ---------------------------------------------------------------------------
# Mining
# ---------------------------------------------------------------------------
def extract_frames(records, min_len=MIN_FRAME_LEN, max_len=MAX_FRAME_LEN,
                   one_indexed=False, meters=None,
                   beats_per_bar=DEFAULT_BEATS_PER_BAR):
    """Slide all window lengths over one record stream.

    Returns (occurrences, windows_by_len):
      occurrences   : {frameKey: [firstNoteMetClass, ...]}  (one entry per
                      occurrence; the met list feeds metStarts stats)
      windows_by_len: Counter {n: number of length-n windows scanned}
                      (the denominator of every corpus/riff rate)."""
    chains = _prepare_stream(records, one_indexed, meters, beats_per_bar)
    occurrences = defaultdict(list)
    windows_by_len = Counter()
    for chain in chains:
        for n in range(min_len, max_len + 1):
            for i in range(len(chain) - n + 1):
                window = chain[i:i + n]
                windows_by_len[n] += 1
                occurrences[_key_from_views(window)].append(window[0]["met"])
    return occurrences, windows_by_len


def salience(length, count, spread):
    """Spread-weighted salience (module docstring, SALIENCE)."""
    return (length ** SALIENCE_LENGTH_EXPONENT) * spread * math.log2(1 + count)


def _frame_len(key):
    return int(key[1:key.index("|")])


def mine_frames(sections, min_len=MIN_FRAME_LEN, max_len=MAX_FRAME_LEN,
                one_indexed=True):
    """Mine a frame table from corpus sections.

    `sections`: mapping section-key -> {"songKey": str, "records": [...],
    "meters": [...] (optional)} -- exactly the shape of
    data/corpus_aligned.json's "sections" values (caller filters qcPassed).
    `one_indexed=True` = the corpus bar/beatInBar convention.

    Returns the frame table dict (the same structure save_table serializes):
      params, nSongs, totalWindowsByLen, frames {key: {len, count, spread,
      songs, salience, metStarts}}."""
    per_frame = {}
    total_windows = Counter()
    songs = set()
    for sec in sections.values():
        song = sec["songKey"]
        songs.add(song)
        occ, wins = extract_frames(
            sec["records"], min_len, max_len,
            one_indexed=one_indexed, meters=sec.get("meters"))
        total_windows.update(wins)
        for key, mets in occ.items():
            f = per_frame.setdefault(
                key, {"len": _frame_len(key), "count": 0, "songs": set(),
                      "metStarts": Counter()})
            f["count"] += len(mets)
            f["songs"].add(song)
            f["metStarts"].update(mets)
    frames = {}
    for key, f in per_frame.items():
        spread = len(f["songs"])
        frames[key] = {
            "len": f["len"],
            "count": f["count"],
            "spread": spread,
            "songs": sorted(f["songs"]),
            "salience": round(salience(f["len"], f["count"], spread), 4),
            "metStarts": {m: f["metStarts"].get(m, 0)
                          for m in ("downbeat", "strong", "offbeat")},
        }
    return {
        "generator": "scripts/schema_mine.py",
        "params": {"minLen": min_len, "maxLen": max_len,
                   "ioiGridPerBeat": IOI_GRID_PER_BEAT,
                   "salienceLengthExponent": SALIENCE_LENGTH_EXPONENT},
        "nSongs": len(songs),
        "nSections": len(sections),
        "totalWindowsByLen": {str(n): total_windows[n]
                              for n in sorted(total_windows)},
        "frames": frames,
    }


def top_frames(table, n=10, length=None):
    """Top-n frames by salience (desc), key as deterministic tiebreak.
    `length` filters to one frame length."""
    items = [(k, f) for k, f in table["frames"].items()
             if length is None or f["len"] == length]
    items.sort(key=lambda kf: (-kf[1]["salience"], kf[0]))
    return items[:n]


# ---------------------------------------------------------------------------
# Riff vs corpus
# ---------------------------------------------------------------------------
def riff_frames(riff_records, corpus_table, top_n_avoid=10,
                beats_per_bar=DEFAULT_BEATS_PER_BAR):
    """Compare a lifted riff against a mined corpus frame table.

    Returns {
      riffFrameCounts : {key: count} for every riff frame,
      riffWindowsByLen: {n: windows scanned}  (avoidance denominators),
      shared : [{key, riffCount, corpusCount, spread, salience}]  riff
               frames the corpus also uses, sorted by corpus salience desc,
      novel  : [{key, riffCount, len, score}]  riff frames the corpus does
               NOT contain (the riff's quirks), scored app-style
               len**SALIENCE_LENGTH_EXPONENT * count and sorted by it,
      avoided: [{key, salience, corpusCount, corpusRate, riffWindows,
                 expected, observed, pZero, flagged}]  the top_n_avoid
               corpus schemata (by salience) absent from the riff, with the
               expected-count math of the module docstring; flagged =
               conspicuous avoidance (expected >= AVOIDANCE_MIN_EXPECTED).
    }"""
    p = corpus_table["params"]
    occ, wins = extract_frames(
        riff_records, p["minLen"], p["maxLen"],
        one_indexed=False, beats_per_bar=beats_per_bar)
    riff_counts = {k: len(v) for k, v in occ.items()}
    frames = corpus_table["frames"]
    totals = {int(k): v for k, v in corpus_table["totalWindowsByLen"].items()}

    shared, novel = [], []
    for key, cnt in riff_counts.items():
        if key in frames:
            f = frames[key]
            shared.append({"key": key, "riffCount": cnt,
                           "corpusCount": f["count"], "spread": f["spread"],
                           "salience": f["salience"]})
        else:
            ln = _frame_len(key)
            novel.append({"key": key, "riffCount": cnt, "len": ln,
                          "score": (ln ** SALIENCE_LENGTH_EXPONENT) * cnt})
    shared.sort(key=lambda d: (-d["salience"], d["key"]))
    novel.sort(key=lambda d: (-d["score"], d["key"]))

    avoided = []
    for key, f in top_frames(corpus_table, top_n_avoid):
        observed = riff_counts.get(key, 0)
        if observed:
            continue
        rate = f["count"] / totals[f["len"]]
        m = wins.get(f["len"], 0)
        expected = rate * m
        avoided.append({
            "key": key, "salience": f["salience"],
            "corpusCount": f["count"], "corpusRate": round(rate, 6),
            "riffWindows": m, "expected": round(expected, 3),
            "observed": 0,
            "pZero": round((1.0 - rate) ** m, 6),
            "flagged": expected >= AVOIDANCE_MIN_EXPECTED,
        })
    return {"riffFrameCounts": riff_counts,
            "riffWindowsByLen": {str(n): wins[n] for n in sorted(wins)},
            "shared": shared, "novel": novel, "avoided": avoided}


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------
def save_table(table, path=TABLE_PATH):
    with open(path, "w") as fh:
        json.dump(table, fh, indent=1)
    return path


def load_table(path=TABLE_PATH):
    with open(path) as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------
# CLI actions
# ---------------------------------------------------------------------------
def _load_qc_sections():
    corpus = json.load(open(CORPUS_PATH))
    return {k: s for k, s in corpus["sections"].items() if s["qcPassed"]}


def build(out_path=TABLE_PATH, top_n=10):
    sections = _load_qc_sections()
    n_notes = sum(1 for s in sections.values()
                  for r in s["records"] if not r["isRest"])
    table = mine_frames(sections)
    print(f"Mined {len(sections)} QC sections, {table['nSongs']} songs, "
          f"{n_notes} sounded notes")
    print(f"Windows by length: "
          + ", ".join(f"n={k}: {v}"
                      for k, v in table["totalWindowsByLen"].items()))
    print(f"Distinct frames: {len(table['frames'])}")
    print(f"\nTop {top_n} genre schemata by spread-weighted salience:")
    for i, (key, f) in enumerate(top_frames(table, top_n), 1):
        ms = f["metStarts"]
        print(f" {i:2}. sal={f['salience']:8.1f} count={f['count']:3} "
              f"spread={f['spread']:2}/{table['nSongs']} "
              f"starts(d/s/o)={ms['downbeat']}/{ms['strong']}/{ms['offbeat']}")
        print(f"     {key}")
    path = save_table(table, out_path)
    print(f"\nWrote {path} ({os.path.getsize(path) / 1e6:.1f} MB)")
    return table


def analyze_riff(midi_path, table_path=TABLE_PATH, top_n_avoid=10):
    from riff_lift import lift_midi_file
    table = load_table(table_path)
    records, meta = lift_midi_file(midi_path)
    bpb = meta["meter"][0] * 4.0 / meta["meter"][1]
    rep = riff_frames(records, table, top_n_avoid, beats_per_bar=bpb)
    print(f"Riff: {midi_path}  ({len(records)} notes, "
          f"windows {rep['riffWindowsByLen']})")
    print(f"\nCorpus frames the riff uses (top by corpus salience):")
    for d in rep["shared"][:10]:
        print(f"  riff x{d['riffCount']:3} corpus x{d['corpusCount']:3} "
              f"spread {d['spread']:2}  {d['key']}")
    print(f"\nNovel riff frames (quirks; top by len^2*count):")
    for d in rep["novel"][:10]:
        print(f"  riff x{d['riffCount']:3} score {d['score']:4}  {d['key']}")
    print(f"\nTop corpus schemata absent from the riff:")
    for d in rep["avoided"]:
        flag = "CONSPICUOUS AVOIDANCE" if d["flagged"] else "(expected<3, ok)"
        print(f"  expected {d['expected']:6.2f} observed 0 "
              f"p0={d['pZero']:.4g} {flag}  {d['key']}")
    return rep


# ---------------------------------------------------------------------------
# Acceptance self-verification (--verify): real numbers printed, exit
# non-zero on any failure.  tests/test_schema_mine.py re-runs the same
# checks under pytest.
# ---------------------------------------------------------------------------
def _hand_rec(sd, bar, beat, dur, chord_root=None, infl=0, octave=4,
              is_rest=False):
    """Hand-built record in the pinned contract (0-based bar/beatInBar)."""
    return {
        "sd": sd, "inflection": infl, "pc": None, "octave": octave,
        "bar": bar, "beatInBar": beat, "durBeats": dur, "isRest": is_rest,
        "chordRootSd": chord_root, "chordType": 5 if chord_root else None,
        "chordInversion": 0 if chord_root else None,
        "chordBorrowed": None, "chordApplied": None,
        "intervalAboveChordRoot": ((sd - chord_root) % 7
                                   if chord_root is not None else None),
        "isChordTone": None, "chordFactor": None,
    }


def verify_transposition_merge():
    """Same idea at two scale degrees over correspondingly shifted chords
    -> SAME frame.  Idea: 5-3-6-1 over I; shifted up one step: 6-4-7-2 over
    ii.  Same contour (steps -2,+3,+2 via octaves 4,4,4,5), same rhythm
    (beats 0,1,2,3), same chord-relative positions (ctx 4,2,5,0)."""
    seq1 = [_hand_rec(5, 0, 0, 1, chord_root=1, octave=4),
            _hand_rec(3, 0, 1, 1, chord_root=1, octave=4),
            _hand_rec(6, 0, 2, 1, chord_root=1, octave=4),
            _hand_rec(1, 0, 3, 1, chord_root=1, octave=5)]
    seq2 = [_hand_rec(6, 0, 0, 1, chord_root=2, octave=4),
            _hand_rec(4, 0, 1, 1, chord_root=2, octave=4),
            _hand_rec(7, 0, 2, 1, chord_root=2, octave=4),
            _hand_rec(2, 0, 3, 1, chord_root=2, octave=5)]
    k1 = frame_key_from_records(seq1)
    k2 = frame_key_from_records(seq2)
    print("TRANSPOSITION-MERGE  5-3-6-1/I :", k1)
    print("                     6-4-7-2/ii:", k2)
    assert k1 == k2, "transposed statements must hash identically"
    print("  -> SAME frame: PASS")
    return k1, k2


def verify_harmony_split():
    """Identical pitches (=> identical chromatic intervals) and rhythm over
    I vs over vi -> DIFFERENT frames.  Melody 1-2-3 (C-D-E in C major,
    +2,+2 semitones both times)."""
    over_I = [_hand_rec(d, 0, b, 1, chord_root=1)
              for b, d in enumerate((1, 2, 3))]
    over_vi = [_hand_rec(d, 0, b, 1, chord_root=6)
               for b, d in enumerate((1, 2, 3))]
    k1 = frame_key_from_records(over_I)
    k2 = frame_key_from_records(over_vi)
    print("HARMONY-SPLIT  1-2-3 over I :", k1)
    print("               1-2-3 over vi:", k2)
    assert k1 != k2, "same chromatic intervals over different chords must split"
    print("  -> DIFFERENT frames: PASS")
    return k1, k2


# Expected repetition count of the 8-note hook head in track_v8, derived
# from legacy/compose_v8.py's SECTIONS *before measuring* (acceptance rule):
# HOOK_A and HOOK_B share their first 8 notes (degrees 5,5,3,6,1,5,6,6;
# HOOK_C diverges at note 7).  HOOK_A plays in chorus_open (8 bars / 2-bar
# phrase = 4 statements); HOOK_B in chorus1 + chorus3 (4 + 4) => 12
# statements.  The chorus loop I-V-vi-bVII at one chord per bar gives
# alternating 2-bar harmonic contexts, so statements split evenly: 6 over
# (I,V) and 6 over (vi,bVII).  The pinned frame is the (I,V)-context one.
TRACK_V8_EXPECTED_HOOK_COUNT = 6
TRACK_V8_HOOK = [(5, 0.0, 4), (5, 0.5, 4), (3, 1.0, 4), (6, 1.5, 4),
                 (1, 2.5, 5), (5, 3.0, 4), (6, 3.5, 4), (6, 4.0, 4)]
# (degree, phrase beat, octave) for HOOK_A/B notes 1-8; MIDI 67,67,64,69,
# 72,67,69,69 in C -> octaves per riff_lift's midi//12-1 convention.


def track_v8_expected_hook_key():
    """Frame key of the hook head over its (I,V) chorus context, built from
    hand records (first 7 notes over I in bar 0; note 8 on the bar-1
    downbeat where the chord loop moves to V)."""
    recs = []
    for sd, beat, octv in TRACK_V8_HOOK:
        bar, bib = int(beat // 4), beat % 4
        root = 1 if bar == 0 else 5
        # compose_v8 melody notes are 0.30 s at 108 bpm = 0.54 beats
        recs.append(_hand_rec(sd, bar, bib, 0.54, chord_root=root,
                              octave=octv))
    return frame_key_from_records(recs)


def verify_track_v8(midi_path=os.path.join(ROOT, "data", "track_v8.mid")):
    from riff_lift import lift_midi_file
    expected_key = track_v8_expected_hook_key()
    print(f"TRACK_V8  expected hook frame (stated before measuring; "
          f"expected count {TRACK_V8_EXPECTED_HOOK_COUNT}):")
    print(f"  {expected_key}")
    records, meta = lift_midi_file(midi_path)
    occ, wins = extract_frames(records, one_indexed=False)
    counts = {k: len(v) for k, v in occ.items()}
    n8 = sorted(((c, k) for k, c in counts.items() if _frame_len(k) == 8),
                reverse=True)
    print(f"  lifted {len(records)} notes; n=8 windows: {wins[8]}")
    print(f"  top n=8 frames:")
    for c, k in n8[:4]:
        print(f"    x{c}  {k}")
    got = counts.get(expected_key, 0)
    max8 = n8[0][0] if n8 else 0
    print(f"  hook frame count: {got} (expected "
          f"{TRACK_V8_EXPECTED_HOOK_COUNT}); max n=8 count: {max8}")
    assert got == TRACK_V8_EXPECTED_HOOK_COUNT, \
        f"hook frame count {got} != {TRACK_V8_EXPECTED_HOOK_COUNT}"
    assert max8 == TRACK_V8_EXPECTED_HOOK_COUNT, \
        "hook must be (joint) top n=8 frame"
    print("  -> hook is the top n=8 frame with the derived count: PASS")
    return counts, expected_key


def _synthetic_corpus_and_riff():
    """Controlled avoidance fixture (hand-checkable math).

    Corpus: 12 songs; each song = 5 statements of schema A (3-2-1 over I,
    one note per beat) + 5 song-unique 3-note junk chains, every chain
    isolated by >= 1 beat of silence.  So per song: 10 length-3 windows, 5
    of them schema A =>
        totalWindows[3] = 120, count(A) = 60, spread(A) = 12,
        rate p = 60/120 = 0.5.
    Riff: 20 isolated chains of 1-5-2 over I (never schema A) =>
        riffWindows[3] = 20, expected = 0.5 * 20 = 10 >= 3 -> FLAG,
        pZero = 0.5^20 ~ 9.54e-7."""
    def chain(notes, bar0, chord_root):
        # one 3-note chain in bars bar0 (notes on beats 0,1,2; the 1-beat
        # rest of the bar isolates it from the next chain)
        return [_hand_rec(sd, bar0, b, 0.5, chord_root=chord_root)
                for b, sd in enumerate(notes)]

    sections = {}
    for s in range(12):
        recs = []
        bar = 0
        for _ in range(5):                       # schema A statements
            recs += chain((3, 2, 1), bar, 1)
            bar += 1
        junk = (1 + s % 7, 1 + (s + 2) % 7, 1 + (s + 4) % 7)
        for _ in range(5):                       # song-unique junk
            recs += chain(junk, bar, 1 + s % 7)
            bar += 1
        sections[f"song{s}__sec"] = {"songKey": f"song{s}", "records": recs}
    riff = []
    for i in range(20):
        riff += chain((1, 5, 2), i, 1)
    return sections, riff


def verify_avoidance():
    sections, riff = _synthetic_corpus_and_riff()
    table = mine_frames(sections, min_len=3, max_len=3, one_indexed=False)
    rep = riff_frames(riff, table, top_n_avoid=1)
    a = rep["avoided"][0]
    print("AVOIDANCE  synthetic corpus: totalWindows[3]="
          f"{table['totalWindowsByLen']['3']}, top schema count="
          f"{a['corpusCount']}, spread top schema="
          f"{table['frames'][a['key']]['spread']}/12")
    print(f"  rate p = {a['corpusCount']}/{table['totalWindowsByLen']['3']}"
          f" = {a['corpusRate']}, riff windows m = {a['riffWindows']}")
    print(f"  expected = p*m = {a['expected']}  (hand-check: 0.5*20 = 10.0)")
    print(f"  observed = {a['observed']},  pZero = (1-p)^m = {a['pZero']}"
          f"  (hand-check: 0.5^20 = {0.5 ** 20:.6g})")
    assert a["expected"] == 10.0 and a["observed"] == 0 and a["flagged"]
    assert abs(a["pZero"] - 0.5 ** 20) < 1e-6
    print("  -> flagged as conspicuous avoidance with correct math: PASS")
    return rep


def verify():
    verify_transposition_merge()
    print()
    verify_harmony_split()
    print()
    verify_track_v8()
    print()
    verify_avoidance()
    print("\nALL SELF-CHECKS PASSED")
    return 0


def main():
    ap = argparse.ArgumentParser(
        description="Schema mining over aligned records (design doc 3.E)")
    ap.add_argument("--build", action="store_true",
                    help="mine QC corpus -> data/schema_frames.json")
    ap.add_argument("--riff", metavar="MID",
                    help="analyze a MIDI riff against the built table")
    ap.add_argument("--table", default=TABLE_PATH)
    ap.add_argument("--out", default=TABLE_PATH)
    ap.add_argument("--verify", action="store_true",
                    help="run acceptance self-checks (prints real numbers)")
    args = ap.parse_args()
    if args.verify:
        return verify()
    if args.build:
        build(args.out)
        return 0
    if args.riff:
        analyze_riff(args.riff, args.table)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
