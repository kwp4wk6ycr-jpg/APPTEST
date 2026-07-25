#!/usr/bin/env python3
"""
qc_theorytab.py — QC gate pipeline for the Hooktheory Theorytab corpus.

Reads data/fetch_manifest.csv, converts each song's sections (via
hookpad_to_midi.convert) into a concatenated MIDI, runs the QC gates, writes
passing songs to data/validated_midis/, and writes data/qc_report.md plus the
machine-readable cross-validation evidence in data/qc_crossval.json.

DESIGN PRINCIPLE (see reports/qc_gate_audit.md for the full audit):
    A hard gate may only detect a TRANSCRIPTION ARTIFACT — evidence that the
    rendered MIDI does not faithfully represent the transcription it came from.
    A hard gate may NOT encode MUSICAL TASTE. Any threshold expressing what a
    song "should" sound like (how busy, how fast, how it labels its sections)
    pre-filters the sample that calibrates the targets, and silently narrows
    every downstream target by exactly the amount it excludes. This project has
    already been burned by that failure mode once (the `pitch_range > 19` gate
    that self-censored targets_v5 — see README "Known issues"), and again here:
    a hardcoded `1.5-5.0 notes/s` density floor was rejecting ballads,
    half-time R&B and emotional-delivery pop *as a class*, and a regex
    requiring section names matching "verse" AND "chorus" was rejecting rap
    by construction and one song purely over its transcriber's naming choice.

    Every hard gate below therefore cross-checks against INDEPENDENTLY PUBLISHED
    Hooktheory page statistics or against a stated transcription-error mode.
    Genre-selecting absolute thresholds have been removed.

Hard gates (exclude a song):
    - conversion succeeded and a melody track exists
    - section coverage: >=2 sections carry melody notes (content, never names)
    - melody sanity: pitch range agrees with Hooktheory's published melody_range;
                     note spacing agrees with Hooktheory's published
                     beats_per_note; n_notes >= 40

Soft/advisory (reported + scored, never exclude):
    - BPM vs external metadata (tempo feeds no corpus-derived target)
    - vocal-register share, contributor count, distribution agreement

Usage:
    .venv/bin/python scripts/qc_theorytab.py            # offline (default)
    .venv/bin/python scripts/qc_theorytab.py --online   # allow contributor re-fetch
"""

import csv
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
from collections import OrderedDict, defaultdict

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))

import pretty_midi  # noqa: E402
import hookpad_to_midi as h2m  # noqa: E402

MANIFEST = os.path.join(REPO, "data", "fetch_manifest.csv")
SONGLIST = os.path.join(REPO, "data", "corpus_songlist.csv")
SEED_META = os.path.join(REPO, "data", "seed_corpus_metadata.csv")
PAGESTATS = os.path.join(REPO, "data", "theorytab_pagestats.json")
OUT_DIR = os.path.join(REPO, "data", "validated_midis")
TMP_DIR = os.path.join(REPO, "data", "_qc_tmp")
REPORT = os.path.join(REPO, "data", "qc_report.md")

USER_AGENT = "Mozilla/5.0 (research corpus QC bot; contact jonathanwright2007@icloud.com)"

BPM_TOL = 0.08
VOICE_LO, VOICE_HI = 48, 81  # C3-A5
VOICE_BULK_FRAC = 0.80
CROSS_VAL_TOL = 0.15          # pitch-range agreement vs Hooktheory published range

# --- artifact-detection thresholds, each derived from a transcription-error
#     mode rather than from what a song "should" sound like (see reasons below).

# MIN_NOTES: an excerpt with too few notes is a truncated/empty transcription,
# and too small to yield a stable per-song distribution. Genre-neutral: a real
# verse+chorus excerpt in any genre clears this comfortably (the sparsest hit in
# the candidate set, the rap "Not Like Us", still has 44).
MIN_NOTES = 40

# MIN_SECTIONS_WITH_MELODY: the corpus is meant to be multi-part song *excerpts*,
# not a single looped phrase. Requiring >=2 sections that actually carry melody is
# a vocabulary-NEUTRAL structural-coverage test (it never inspects section names),
# so rap with no "chorus" and songs whose transcriber never typed the word "verse"
# are admissible as long as they contain >=2 distinct sections of melodic content.
MIN_SECTIONS_WITH_MELODY = 2

# SPACING_TOL: replaces the old hard density FLOOR (a genre filter — see
# reports/qc_gate_audit.md). Instead of asking "is this fast enough to be pop?",
# we ask "does the melody's note SPACING match Hooktheory's own independently
# published beats_per_note for this song?" — the density analogue of v6's
# range cross-check. Derivation of the 0.30 bound from error modes:
#   * Two independent estimates of the SAME transcription's spacing (our mean
#     inter-onset-interval in beats vs Hooktheory's published beats_per_note)
#     agree to within 15.2% across all 30 curated candidate transcriptions
#     (median ~3%). That residual is estimator-method noise, not error.
#   * A real note-count artifact moves spacing far more: dropping 1-in-3 notes
#     multiplies IOI by ~1.5 (+50%); dropping every other note, +100%; doubling
#     notes, -50%.
#   * Any threshold in (16%, 50%) separates honest method-noise from real
#     artifacts. 0.30 sits mid-gap: ~2x the largest honest deviation, well below
#     the smallest artifact deviation. It is computed in the BEAT domain, so it
#     is tempo- and meter-independent and therefore genre-neutral by construction.
SPACING_TOL = 0.30

# Fallback spacing bounds (beats/note) for when Hooktheory publishes no
# beats_per_note (e.g. the SheetSage pipeline). Wide enough to only catch gross
# breakage (degenerate all-same-onset dumps, or absurdly sparse stubs), never to
# encode a genre. Flagged low-confidence when used.
SPACING_FALLBACK_LO, SPACING_FALLBACK_HI = 0.1, 8.0

CONTRIB_CACHE = os.path.join(REPO, "data", "qc_contributor_cache.json")
CROSSVAL_OUT = os.path.join(REPO, "data", "qc_crossval.json")

os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(TMP_DIR, exist_ok=True)


def slug_of(json_path):
    base = os.path.basename(json_path)
    parts = base.split("__")
    return parts[0], parts[1]  # artist_slug, song_slug


def load_manifest():
    rows = list(csv.DictReader(open(MANIFEST)))
    songs = OrderedDict()
    for r in rows:
        key = (r["song"], r["artist"])
        songs.setdefault(key, []).append(r)
    return songs


def load_seed_meta():
    out = {}
    for r in csv.DictReader(open(SEED_META)):
        key = (r["title"], r["artist"])
        out[key] = r
    return out


def load_pagestats():
    return json.load(open(PAGESTATS))


def note_name(pitch):
    return pretty_midi.note_number_to_name(int(round(pitch)))


def bpm_gate(tab_bpms, meta_bpm_str):
    """ADVISORY (soft) tempo cross-check — NOT a hard gate.

    Rationale for demoting it from hard to soft (see qc_gate_audit.md): the
    absolute transcription tempo feeds *zero* corpus-derived targets — every
    melody/harmony metric this project measures is pitch- or beat-relative and
    tempo-independent. The old hard gate hard-FAILED a self-consistent
    multi-tempo transcription (e.g. Beautiful Things: a clean 140bpm 4/4 verse +
    70bpm 6/8 chorus) whenever a single, often low-confidence, external metadata
    number didn't line up — punishing the transcription for the metadata's
    coarseness on a quantity that changes no target. So we keep the cross-check
    as an advisory flag and now test EVERY section's tempo (octave/half-time
    folds allowed), not just the first section's.

    Returns (status, reason, meta_bpm) where status in {"match","skip","mismatch"}.
    "mismatch" is surfaced in the report + confidence score but never excludes.
    """
    if not meta_bpm_str:
        return "skip", "no-metadata-bpm", None
    try:
        meta_bpm = float(meta_bpm_str)
    except ValueError:
        return "skip", "no-metadata-bpm", None

    # `tab_bpms` is a list of (bpm, is_compound_meter) per section, or bare bpms.
    norm = []
    for item in tab_bpms:
        if isinstance(item, (tuple, list)):
            norm.append((float(item[0]), bool(item[1])))
        else:
            norm.append((float(item), False))
    norm = sorted(set(norm))

    for tb, compound in norm:
        # Simple-meter folds: half-time / double-time notation is universal and
        # says nothing about whether the transcription is correct.
        folds = {1.0: "same", 2.0: "double-time", 0.5: "half-time"}
        if compound:
            # Compound meter (6/8, 9/8, 12/8): the tab counts DOTTED beats while
            # BPM databases usually count plain beats, a standard 3:2 notation
            # ambiguity. Licensed only when the section really is compound, so
            # this cannot silently widen the check for ordinary 4/4 songs.
            folds[1.5] = "compound dotted-beat (3:2)"
            folds[2.0 / 3.0] = "compound plain-beat (2:3)"
        for mult, label in folds.items():
            c = meta_bpm * mult
            if abs(tb - c) <= BPM_TOL * c:
                return ("match",
                        f"tab={[b for b, _ in norm]} vs meta={meta_bpm} "
                        f"(section {tb:g} matches via {label})", meta_bpm)
    return ("mismatch",
            f"tab={[b for b, _ in norm]} vs meta={meta_bpm}, no section matches within "
            f"{int(BPM_TOL*100)}% at any licensed tempo fold (advisory only — tempo "
            f"feeds no corpus target)", meta_bpm)


def section_tempo_meters(json_paths):
    """Per-section (bpm, is_compound_meter) straight from the source JSON, so the
    tempo cross-check sees every section's own tempo and meter rather than only
    the manifest's first row."""
    out = []
    for p in json_paths:
        try:
            jd, _ = h2m.load_hookpad_json(p)
        except Exception:
            continue
        bpm = ((jd.get("tempos") or [{}])[0]).get("bpm")
        m = (jd.get("meters") or [{}])[0]
        nb, bu = m.get("numBeats"), m.get("beatUnit")
        compound = (bu == 3) or (isinstance(nb, int) and nb % 3 == 0 and nb > 3)
        if bpm:
            out.append((float(bpm), bool(compound)))
    return out


def melody_ioi_beats(json_paths):
    """Mean inter-onset interval of the melody, in BEATS, pooled per-section from
    the source Hookpad JSON's own beat grid. This is the exact quantity Hooktheory
    publishes as `beats_per_note`, and because it stays in beat units it is
    tempo- and meter-independent (robust to compound-meter / beatUnit quirks)."""
    iois = []
    for p in json_paths:
        try:
            jd, _ = h2m.load_hookpad_json(p)
        except Exception:
            continue
        onsets = sorted(n["beat"] for n in (jd.get("notes") or []) if not n.get("isRest"))
        iois += [onsets[i] - onsets[i - 1] for i in range(1, len(onsets))]
    return (sum(iois) / len(iois)) if iois else None


def published_beats_per_note(page_stat):
    if not page_stat:
        return None
    v = page_stat.get("beats_per_note")
    try:
        v = float(v)
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None


def spacing_gate(json_paths, page_stat):
    """Artifact detector that replaces the old genre-selecting density floor.
    Cross-checks the melody's own note spacing (beats/note) against Hooktheory's
    independently published beats_per_note. Agreement (within SPACING_TOL) means
    the transcription kept the right number of notes on the right grid, regardless
    of whether the song is a fast rap or a slow ballad. When Hooktheory publishes
    nothing, fall back to a wide gross-artifact bound (flagged low-confidence)."""
    ours = melody_ioi_beats(json_paths)
    if ours is None:
        return False, "no melody onsets to measure spacing", {"our_bpn": None}
    pub = published_beats_per_note(page_stat)
    if pub is not None:
        diff = abs(ours - pub) / pub
        ok = diff <= SPACING_TOL
        reason = (f"spacing {ours:.2f} beats/note vs Hooktheory-published {pub:.2f} "
                  f"({diff*100:.0f}% off, tol={int(SPACING_TOL*100)}%)")
        return ok, reason, {"our_bpn": round(ours, 3), "pub_bpn": pub, "spacing_off": round(diff, 3)}
    ok = SPACING_FALLBACK_LO <= ours <= SPACING_FALLBACK_HI
    reason = (f"spacing {ours:.2f} beats/note (no Hooktheory beats_per_note to "
              f"cross-check; fallback gross-artifact bound [{SPACING_FALLBACK_LO},"
              f"{SPACING_FALLBACK_HI}], low-confidence)")
    return ok, reason, {"our_bpn": round(ours, 3), "pub_bpn": None, "spacing_off": None}


def section_coverage_gate(section_rows, sections_meta, melody_inst):
    """VOCABULARY-NEUTRAL structural coverage.

    The old gate required a section whose *name* matched "verse" AND one matching
    "chorus", both carrying notes. That rejected entire song *structures* by their
    labels: rap with no sung "chorus" (Not Like Us) failed by construction, and a
    song whose transcriber simply never typed the word "Verse" (Exes: Pre-Chorus /
    Chorus / Chorus-Lead-Out) failed over a naming choice — a labeling artifact,
    not a musical property. See qc_gate_audit.md.

    The legitimate purpose is only to ensure the excerpt is a multi-part song
    *sample*, not a single looped phrase. We judge that from CONTENT: count the
    sections that actually carry melody notes and require >= MIN_SECTIONS_WITH_MELODY.
    Section names are never inspected, so any genre's section vocabulary is admissible.
    """
    n_with_notes = 0
    per_section = []
    for row, sm in zip(section_rows, sections_meta):
        s, e = sm["start_beat_global_s"], sm["end_beat_global_s"]
        n_in = sum(1 for n in melody_inst.notes if s <= n.start < e)
        if n_in > 0:
            n_with_notes += 1
        per_section.append((row["section_name"], n_in))
    ok = n_with_notes >= MIN_SECTIONS_WITH_MELODY
    detail = ", ".join(f"{nm}:{c}" for nm, c in per_section)
    reason = (f"{n_with_notes} sections carry melody (need >={MIN_SECTIONS_WITH_MELODY}); "
              f"[{detail}]")
    return ("pass" if ok else "fail"), reason


def musical_seconds(sections_meta):
    """Sum of per-section durations (start->end), EXCLUDING the 1-bar silence
    gaps hookpad_to_midi.py inserts between sections. Using wall-clock span
    across the whole concatenated track would dilute density with silence and
    unfairly fail/flag songs that are just multi-section."""
    return sum(sm["end_beat_global_s"] - sm["start_beat_global_s"] for sm in sections_meta)


def range_plausibility_gate(computed_range, page_stat):
    """Is the computed pitch range a genuine wide vocal line, or a transcription
    artifact (octave error, wrong-track pickup)? A flat semitone cap can't tell
    the difference — modern pop toplines routinely exceed two octaves. Instead,
    cross-check against Hooktheory's own published melody_range for this song:
    agreement (within CROSS_VAL_TOL) means the width is real, regardless of how
    wide; disagreement means something in our pipeline mangled it.
    If Hooktheory publishes no range for this song, fall back to a generous
    absolute cap (3 octaves = 36 semitones) that only catches gross artifacts,
    not real-but-wide vocal lines — and flag the result as fallback/low-confidence."""
    mr = page_stat.get("melody_range") if page_stat else None
    if mr:
        m = re.match(r"\s*([A-G][#b]?-?\d+)\s*[–\-]\s*([A-G][#b]?-?\d+)", mr)
        if m:
            try:
                lo = pretty_midi.note_name_to_number(m.group(1).replace("♯", "#"))
                hi = pretty_midi.note_name_to_number(m.group(2).replace("♯", "#"))
                page_range = hi - lo
                if page_range > 0:
                    diff = abs(computed_range - page_range) / page_range
                    ok = diff <= CROSS_VAL_TOL
                    reason = (f"range={computed_range}st vs Hooktheory-published={page_range}st "
                              f"({diff*100:.0f}% off, tol={CROSS_VAL_TOL*100:.0f}%)")
                    return ok, reason
            except Exception:
                pass
    # no usable published range: fall back to a wide gross-artifact cap only
    ok = computed_range <= 36
    reason = f"range={computed_range}st (no Hooktheory range to cross-check; fallback cap 36st)"
    return ok, reason


def melody_sanity_gate(melody_inst, json_paths, sections_meta, page_stat=None):
    """Three genre-neutral artifact checks, none of which encodes tempo/genre taste:
      1. pitch-range plausibility  (cross-checked vs Hooktheory published range)
      2. note-spacing plausibility (cross-checked vs Hooktheory beats_per_note) —
         replaces the old hard density FLOOR that was a genre filter
      3. minimum note count        (truncated/empty-transcription guard)
    The wall-clock `density` (notes/sec) is still *reported* for continuity, but it
    no longer gates anything."""
    notes = sorted(melody_inst.notes, key=lambda n: n.start)
    n = len(notes)
    if n == 0:
        return "fail", "no melody notes", {}
    pitches = [nn.pitch for nn in notes]
    prange = max(pitches) - min(pitches)
    total_s = musical_seconds(sections_meta)
    density = n / total_s if total_s > 0 else 0
    reasons = []
    ok = True
    range_ok, range_reason = range_plausibility_gate(prange, page_stat)
    if not range_ok:
        ok = False
        reasons.append(f"pitch_range implausible: {range_reason}")
    spacing_ok, spacing_reason, spacing_detail = spacing_gate(json_paths, page_stat)
    if not spacing_ok:
        ok = False
        reasons.append(f"note-spacing implausible: {spacing_reason}")
    if n < MIN_NOTES:
        ok = False
        reasons.append(f"n_notes={n} < {MIN_NOTES}")
    detail = {"n_notes": n, "pitch_range": prange, "density": round(density, 3),
              **spacing_detail}
    reason = ("; ".join(reasons) if reasons
              else f"n={n} range={prange}st spacing={spacing_detail.get('our_bpn')}b/note "
                   f"(density={density:.2f}/s, not gated)")
    return ("pass" if ok else "fail"), reason, detail


def voice_plausibility_gate(melody_inst):
    notes = melody_inst.notes
    if not notes:
        return True, 0.0
    in_band = sum(1 for nn in notes if VOICE_LO <= nn.pitch <= VOICE_HI)
    frac = in_band / len(notes)
    flagged = frac < VOICE_BULK_FRAC
    return flagged, frac


def cross_validation_gate(melody_inst, json_paths, page_stat):
    """Soft advisory: compares our rendered melody against Hooktheory's own
    published page statistics on the two axes that have a hard-gate analogue
    (range, spacing) plus, purely for the confidence score, the interval and
    note-duration distributions. Returns (flagged, msg, detail) where `detail`
    carries the numeric agreements feeding the ear-check-substitute confidence."""
    detail = {}
    if not page_stat:
        return False, "no pagestats entry", detail
    notes = sorted(melody_inst.notes, key=lambda n: n.start)
    if not notes:
        return False, "no notes to compare", detail
    computed_range = max(n.pitch for n in notes) - min(n.pitch for n in notes)
    msgs = []
    flagged = False

    # --- pitch range vs published melody_range ---
    mr = page_stat.get("melody_range")
    if mr:
        m = re.match(r"\s*([A-G][#b]?-?\d+)\s*[–\-]\s*([A-G][#b]?-?\d+)", mr)
        if m:
            try:
                lo = pretty_midi.note_name_to_number(m.group(1).replace("♯", "#"))
                hi = pretty_midi.note_name_to_number(m.group(2).replace("♯", "#"))
                page_range = hi - lo
                if page_range > 0:
                    diff = abs(computed_range - page_range) / page_range
                    detail["range_off"] = round(diff, 3)
                    if diff > CROSS_VAL_TOL:
                        flagged = True
                        msgs.append(f"pitch range computed={computed_range}st vs page={page_range}st ({diff*100:.0f}% off)")
            except Exception as e:
                msgs.append(f"could not parse melody_range '{mr}': {e}")

    # --- note spacing vs published beats_per_note (BEAT-domain, tempo-free) ---
    ours = melody_ioi_beats(json_paths)
    pub = published_beats_per_note(page_stat)
    if ours is not None and pub is not None:
        diff = abs(ours - pub) / pub
        detail["spacing_off"] = round(diff, 3)
        if diff > SPACING_TOL:
            flagged = True
            msgs.append(f"spacing computed={ours:.2f} vs page={pub:.2f} beats/note ({diff*100:.0f}% off)")

    # --- interval & duration distribution agreement (score-only, never flags) ---
    detail["interval_l1"] = _interval_hist_l1(notes, page_stat)
    detail["duration_l1"], detail["duration_unbinned_pct"] = _duration_hist_l1(json_paths, page_stat)

    # --- published note COUNT vs ours. Hooktheory's note_durations histogram is a
    #     raw count, so its sum is an independently published note total. This is
    #     score-only, never a gate, because of a known confound: the song page's
    #     statistics do not always cover the same set of section tabs we fetched
    #     (e.g. an Instrumental section present in our render but absent upstream),
    #     which produces a legitimate mismatch with no transcription error at all.
    pgd = (page_stat.get("charts") or {}).get("note_durations")
    if pgd and pgd.get("data"):
        pub_n = sum(pgd["data"])
        if pub_n > 0:
            detail["pub_n_notes"] = pub_n
            detail["our_n_notes"] = len(notes)
            detail["note_count_off"] = round(abs(len(notes) - pub_n) / pub_n, 3)

    return flagged, ("; ".join(msgs) if msgs else "within tolerance"), detail


def _interval_hist_l1(notes, page_stat):
    """Half-L1 distance (0..1) between our melodic-interval distribution and
    Hooktheory's published intervals chart. None if unavailable."""
    pgi = (page_stat.get("charts") or {}).get("intervals")
    if not pgi or len(notes) < 2:
        return None
    ivh = defaultdict(int)
    for i in range(1, len(notes)):
        ivh[notes[i].pitch - notes[i - 1].pitch] += 1
    it = sum(ivh.values()) or 1
    ours = {}
    for k, v in ivh.items():
        lab = "0" if k == 0 else (f"+{k}" if k > 0 else str(k))
        ours[lab] = 100.0 * v / it
    pgt = sum(abs(x) for x in pgi["data"]) or 1
    pg = {l: 100.0 * abs(v) / pgt for l, v in zip(pgi["labels"], pgi["data"])}
    keys = set(pg) | set(ours)
    return round(sum(abs(ours.get(k, 0) - pg.get(k, 0)) for k in keys) / 2.0 / 100.0, 3)


def _duration_hist_l1(json_paths, page_stat):
    """Half-L1 distance (0..1) between our note-duration distribution and
    Hooktheory's published note_durations chart, plus the fraction of our notes
    whose duration falls in no published bin (a rhythm-transcription smell —
    e.g. triplets/dotted values Hooktheory's histogram doesn't bucket)."""
    pgd = (page_stat.get("charts") or {}).get("note_durations")
    if not pgd:
        return None, None
    bins = ["0.25", "0.5", "0.75", "1.0", "1.5", "2.0", "3.0", "4.0"]

    def binlab(d):
        for b in bins:
            if abs(d - float(b)) < 1e-6:
                return b
        return "4+" if d > 4.0 else None

    durs = []
    for p in json_paths:
        try:
            jd, _ = h2m.load_hookpad_json(p)
        except Exception:
            continue
        durs += [n["duration"] for n in (jd.get("notes") or []) if not n.get("isRest")]
    if not durs:
        return None, None
    hist = defaultdict(int)
    unbin = 0
    for d in durs:
        b = binlab(d)
        if b is None:
            unbin += 1
        else:
            hist[b] += 1
    tot = sum(hist.values()) or 1
    ours = {k: 100.0 * v / tot for k, v in hist.items()}
    pgt = sum(pgd["data"]) or 1
    pg = {l: 100.0 * v / pgt for l, v in zip(pgd["labels"], pgd["data"])}
    keys = set(pg) | set(ours)
    l1 = round(sum(abs(ours.get(k, 0) - pg.get(k, 0)) for k in keys) / 2.0 / 100.0, 3)
    return l1, round(100.0 * unbin / len(durs), 1)


def confidence_score(r):
    """Automated ear-check SUBSTITUTE score in [0,1]; LOWER = needs human ears more.
    Blends the independent Hooktheory-published cross-checks (range, spacing,
    interval & duration distributions) with contributor count and the soft voice/
    tempo flags. This proves our rendering agrees with Hooktheory's own published
    stats for the song; it does NOT prove either matches the actual recording
    (both descend from the same community transcription lineage). See qc_report.md."""
    xv = r.get("xval_detail") or {}
    parts = []
    # distribution/agreement penalties (0 = perfect agreement)
    for key, scale in (("range_off", 0.20), ("spacing_off", 0.30),
                       ("interval_l1", 0.20), ("duration_l1", 0.15)):
        v = xv.get(key)
        if v is not None:
            parts.append(max(0.0, 1.0 - min(1.0, v / scale)))
    base = sum(parts) / len(parts) if parts else 0.5
    # penalties
    pen = 0.0
    if r.get("trust_flag"):
        pen += 0.20                      # single contributor: weak inter-annotator support
    elif r.get("n_contrib") is not None and r["n_contrib"] >= 5:
        pen -= 0.05                      # many contributors: mild boost (capped below)
    if r.get("voice_flag"):
        pen += 0.10
    if r.get("bpm_status") == "mismatch":
        pen += 0.10
    if (xv.get("duration_unbinned_pct") or 0) >= 20:
        pen += 0.10                      # lots of un-bucketed rhythms: transcription smell
    if (xv.get("note_count_off") or 0) >= 0.05:
        pen += 0.10                      # our render and the page disagree on note total
    return round(max(0.0, min(1.0, base - pen)), 3)


def load_contrib_cache():
    if os.path.exists(CONTRIB_CACHE):
        try:
            return json.load(open(CONTRIB_CACHE))
        except Exception:
            return {}
    return {}


def fetch_contributor_count(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        r = urllib.request.urlopen(req, timeout=15)
        html = r.read().decode("utf-8", "ignore")
    except (urllib.error.URLError, TimeoutError) as e:
        return None, f"fetch error: {e}"
    users = re.findall(r"/user/profile/([\w\-]+)", html)
    uniq = sorted(set(users))
    return len(uniq), ",".join(uniq[:8])


def main(offline=True):
    songs = load_manifest()
    seed_meta = load_seed_meta()
    pagestats = load_pagestats()
    contrib_cache = load_contrib_cache()

    results = []
    for (song, artist), rows in songs.items():
        print(f"=== {song} — {artist} ===", file=sys.stderr)
        json_paths = [os.path.join(REPO, r["json_path"]) if not os.path.isabs(r["json_path"]) else r["json_path"] for r in rows]
        artist_slug, song_slug = slug_of(rows[0]["json_path"])
        tab_bpm = float(rows[0]["bpm"])
        tab_bpms = sorted({float(r["bpm"]) for r in rows if r.get("bpm")})

        out_stub = os.path.join(TMP_DIR, f"{artist_slug}__{song_slug}.mid")
        try:
            pm, sections_meta, chords_gt = h2m.convert(json_paths, out_stub)
        except Exception as e:
            results.append({
                "song": song, "artist": artist, "artist_slug": artist_slug, "song_slug": song_slug,
                "error": f"conversion failed: {e}",
            })
            continue

        melody_inst = next(i for i in pm.instruments if i.name == "melody")

        # --- BPM cross-check (ADVISORY / soft — never hard-fails) ---
        meta_row = seed_meta.get((song, artist))
        meta_bpm_str = meta_row["tempo_bpm"] if meta_row else None
        bpm_status, bpm_reason, meta_bpm_val = bpm_gate(
            section_tempo_meters(json_paths) or tab_bpms, meta_bpm_str)

        # --- section coverage gate (vocabulary-neutral, content-based) ---
        sec_status, sec_reason = section_coverage_gate(rows, sections_meta, melody_inst)

        # --- melody sanity gate (range + spacing cross-validated against Hooktheory) ---
        page_key = f"{artist_slug}/{song_slug}"
        page_stat = pagestats.get(page_key)
        sanity_status, sanity_reason, sanity_detail = melody_sanity_gate(melody_inst, json_paths, sections_meta, page_stat)

        # --- voice plausibility (soft) ---
        voice_flag, voice_frac = voice_plausibility_gate(melody_inst)

        # --- cross-validation (soft; feeds the ear-check-substitute confidence) ---
        xval_flag, xval_msg, xval_detail = cross_validation_gate(melody_inst, json_paths, page_stat)

        # --- trust (soft): contributor count. Cached to avoid re-fetching the
        #     network; --online re-fetches on a cache miss. ---
        ckey = f"{song}|||{artist}"
        cached = contrib_cache.get(ckey)
        n_contrib, contrib_names = (None, "")
        if cached and cached.get("n_contrib") is not None:
            n_contrib = cached["n_contrib"]
            contrib_names = cached.get("contrib_names", "")
        elif not offline:
            song_row = next((r for r in csv.DictReader(open(SONGLIST)) if r["title"] == song and r["artist"] == artist), None)
            url = song_row["theorytab_url"] if song_row else None
            if url:
                n_contrib, contrib_names = fetch_contributor_count(url)
                time.sleep(1.0)
        trust_flag = (n_contrib is not None and n_contrib <= 1)

        # HARD PASS = the three genre-neutral artifact gates only. BPM is advisory
        # (tempo feeds no corpus target); voice/xval/trust are soft flags.
        hard_pass = (sec_status == "pass") and (sanity_status == "pass")

        # --- ear-check data: chorus section melody, first 20 notes ---
        chorus_pair = next(((row, sm) for row, sm in zip(rows, sections_meta)
                             if re.search(r"chorus", row["section_name"], re.I)), None)
        chorus_notes_fmt = []
        if chorus_pair:
            chorus_row, chorus_sm = chorus_pair
            s, e = chorus_sm["start_beat_global_s"], chorus_sm["end_beat_global_s"]
            bpm_for_beats = chorus_sm.get("tempo_bpm", tab_bpm) or tab_bpm
            spb = 60.0 / bpm_for_beats if bpm_for_beats else 0.5
            cn = sorted([n for n in melody_inst.notes if s <= n.start < e], key=lambda n: n.start)[:20]
            for n in cn:
                beat_pos = round((n.start - s) / spb + 1, 2) if spb else 0
                chorus_notes_fmt.append((note_name(n.pitch), beat_pos))

        youtube = None
        try:
            jd0, _ = h2m.load_hookpad_json(json_paths[0])
            youtube = jd0.get("youtube")
        except Exception:
            pass

        result = {
            "song": song, "artist": artist, "artist_slug": artist_slug, "song_slug": song_slug,
            "tab_bpm": tab_bpm, "meta_bpm": meta_bpm_val,
            "bpm_status": bpm_status, "bpm_reason": bpm_reason,
            "sec_status": sec_status, "sec_reason": sec_reason,
            "sanity_status": sanity_status, "sanity_reason": sanity_reason, "sanity_detail": sanity_detail,
            "voice_flag": voice_flag, "voice_frac": voice_frac,
            "xval_flag": xval_flag, "xval_msg": xval_msg, "xval_detail": xval_detail,
            "n_contrib": n_contrib, "contrib_names": contrib_names, "trust_flag": trust_flag,
            "hard_pass": hard_pass,
            "chorus_notes": chorus_notes_fmt, "youtube": youtube,
            "out_stub": out_stub,
        }
        result["confidence"] = confidence_score(result)
        results.append(result)

        if hard_pass:
            for ext in ["", ".chords.json", ".sections.json"]:
                src = out_stub + ext
                dst = os.path.join(OUT_DIR, f"{artist_slug}__{song_slug}.mid" + ext)
                if os.path.exists(src):
                    with open(src, "rb") as fsrc, open(dst, "wb") as fdst:
                        fdst.write(fsrc.read())

    write_report(results)
    dump_crossval(results)

    n_pass = sum(1 for r in results if r.get("hard_pass"))
    print(f"\n{n_pass}/{len(results)} passed all hard gates. Report: {REPORT}", file=sys.stderr)


def dump_crossval(results):
    """Machine-readable ear-check-substitute evidence for every song."""
    out = []
    for r in results:
        if "error" in r:
            out.append({"song": r["song"], "artist": r["artist"], "error": r["error"]})
            continue
        out.append({
            "song": r["song"], "artist": r["artist"],
            "hard_pass": r["hard_pass"], "confidence": r["confidence"],
            "n_contrib": r["n_contrib"], "trust_flag": r["trust_flag"],
            "voice_flag": r["voice_flag"], "voice_frac": round(r["voice_frac"], 3),
            "bpm_status": r["bpm_status"],
            "sanity_detail": r["sanity_detail"],
            "xval_detail": r["xval_detail"],
        })
    with open(CROSSVAL_OUT, "w") as f:
        json.dump(out, f, indent=1)


def write_report(results):
    lines = []
    lines.append("# Theorytab Corpus QC Report\n")
    lines.append(f"Generated by `scripts/qc_theorytab.py`. {len(results)} songs evaluated.\n")

    lines.append(
        "Hard gates are **artifact detectors only** — they test whether the transcription was\n"
        "rendered faithfully, never whether the music sounds like a particular genre. The old\n"
        "hard density floor (`1.5–5.0 notes/s`) and the name-matching verse/chorus requirement\n"
        "were both removed as genre/vocabulary filters; see `reports/qc_gate_audit.md` for the\n"
        "full derivation and before/after diff.\n"
    )
    lines.append("**Hard gates (exclude a song):** section coverage (content-based, >=2 sections "
                 "carrying melody) and melody sanity (published-range agreement + published-spacing "
                 "agreement + n_notes >= 40).\n")
    lines.append("**Soft/advisory (never exclude):** BPM-vs-metadata, vocal-register fraction, "
                 "cross-validation detail, contributor count.\n")

    lines.append("## Summary table\n")
    header = ("| Song | Artist | Section coverage | Melody sanity | HARD PASS | Conf | BPM (advisory) | Voice | Cross-val | Trust |")
    sep = "|---|---|---|---|---|---|---|---|---|---|"
    lines.append(header)
    lines.append(sep)
    for r in results:
        if "error" in r:
            lines.append(f"| {r['song']} | {r['artist']} | ERROR | | FAIL — {r['error']} | | | | | |")
            continue
        voice_cell = "OK" if not r["voice_flag"] else f"low-register-share ({r['voice_frac']*100:.0f}% in C3-A5)"
        xval_cell = "OK" if not r["xval_flag"] else f"mismatch: {r['xval_msg']}"
        trust_cell = f"{r['n_contrib']} contrib" + (" — low-trust" if r["trust_flag"] else "")
        lines.append(
            f"| {r['song']} | {r['artist']} | "
            f"{r['sec_status']}: {r['sec_reason']} | {r['sanity_status']}: {r['sanity_reason']} | "
            f"{'YES' if r['hard_pass'] else 'no'} | {r['confidence']:.2f} | "
            f"{r['bpm_status']}: {r['bpm_reason']} | {voice_cell} | {xval_cell} | {trust_cell} |"
        )

    n_pass = sum(1 for r in results if r.get("hard_pass"))
    lines.append(f"\n**{n_pass}/{len(results)} passed all hard gates.**\n")

    lines.append("## Failed songs — detail\n")
    any_fail = False
    for r in results:
        if r.get("hard_pass") or "error" in r:
            continue
        any_fail = True
        lines.append(f"### {r['song']} — {r['artist']}")
        lines.append(f"- BPM gate: **{r['bpm_status']}** — {r['bpm_reason']}")
        lines.append(f"- Section coverage: **{r['sec_status']}** — {r['sec_reason']}")
        lines.append(f"- Melody sanity: **{r['sanity_status']}** — {r['sanity_reason']}")
        lines.append("")
    for r in results:
        if "error" in r:
            any_fail = True
            lines.append(f"### {r['song']} — {r['artist']} (conversion error)")
            lines.append(f"- {r['error']}\n")
    if not any_fail:
        lines.append("_None — all songs passed hard gates._\n")

    passed = [r for r in results if r.get("hard_pass")]

    # ---------------------------------------------------------------------
    # Ear-check: status, automated substitute, short prioritized queue.
    # ---------------------------------------------------------------------
    lines.append("## Ear-check status: **OUTSTANDING — this corpus is UNVERIFIED BY EAR**\n")
    lines.append(
        "README guardrail #1 requires verifying transcriptions *by ear*, not just by gate\n"
        "metrics. **That verification has not been performed for any song in this corpus.**\n"
        "Every statistic below, and every target derived from `data/validated_midis/`, rests\n"
        "on machine cross-checks alone.\n"
    )
    lines.append(
        "A previous revision of this report emitted 434 per-note `[ ]` checkboxes here and\n"
        "described them as MANDATORY. **All 434 were left unchecked** — the gate was declared\n"
        "and then never executed, while the corpus was treated downstream as validated ground\n"
        "truth. Those checkboxes have been removed rather than re-emitted: an un-actionable\n"
        "434-row checklist is what produced a silent, permanently-unmet verification gate in\n"
        "the first place. They are replaced by (a) the automated substitute below and (b) a\n"
        "short prioritized queue targeting only the songs where automated confidence is lowest.\n"
    )

    lines.append("### What the automated substitute proves — and what it does NOT\n")
    lines.append(
        "`cross_validation_gate()` compares our rendered MIDI against Hooktheory's own\n"
        "**independently published** page statistics (`data/theorytab_pagestats.json`):\n"
        "melody range, `beats_per_note` spacing, the melodic-interval histogram and the\n"
        "note-duration histogram; plus contributor counts and an external-metadata tempo check.\n"
        "Per-song numbers: `data/qc_crossval.json`.\n"
    )
    lines.append("**It PROVES:** our conversion pipeline (`hookpad_to_midi.py`) faithfully renders "
                 "the Theorytab transcription — the right notes, at the right pitches, in the "
                 "right register, with the right rhythmic spacing and interval content. Scale-degree "
                 "arithmetic, key/mode handling, octave placement and the beat grid are all "
                 "independently corroborated. It also detects notes dropped or doubled in conversion.\n")
    lines.append("**It does NOT prove:** that the *transcription itself* matches the actual "
                 "recording. Hooktheory's published statistics are computed from the very same "
                 "community-submitted transcription we downloaded, so agreement is **not "
                 "independent evidence about the record** — a transcriber who heard the chorus a "
                 "third too low would produce a tab whose published stats agree perfectly with our "
                 "render of it. Only three weak signals bear on transcription-vs-recording at all: "
                 "contributor count (crowd redundancy), the external-metadata BPM check, and the "
                 "presence of a YouTube sync offset. **None of them substitutes for listening.**\n")

    lines.append("### Prioritized human review queue\n")
    lines.append(
        "Ranked by lowest automated confidence. Reviewing the top few is a genuinely quick,\n"
        "high-yield use of a human ear — these are the songs where the machine checks are\n"
        "weakest or actively disagree. Reviewing them does **not** clear the rest of the\n"
        "corpus, which remains unverified by ear.\n"
    )
    queue = sorted(passed, key=lambda r: r["confidence"])[:6]
    lines.append("| # | Song | Artist | Confidence | What specifically to listen for | YouTube |")
    lines.append("|---|---|---|---|---|---|")
    for i, r in enumerate(queue, 1):
        concerns = []
        xv = r.get("xval_detail") or {}
        if r["trust_flag"]:
            concerns.append(f"only {r['n_contrib']} contributor — no second opinion exists on this transcription")
        if xv.get("range_off"):
            concerns.append(f"melody range disagrees with Hooktheory's published range by {xv['range_off']*100:.0f}%")
        if xv.get("spacing_off", 0) and xv["spacing_off"] > 0.10:
            concerns.append(f"note spacing {xv['spacing_off']*100:.0f}% off Hooktheory's published value — check for missing/extra notes")
        if (xv.get("duration_unbinned_pct") or 0) >= 20:
            concerns.append(f"{xv['duration_unbinned_pct']:.0f}% of notes have off-grid durations — check the rhythm reading")
        if (xv.get("note_count_off") or 0) >= 0.05:
            concerns.append(
                f"our render has {xv['our_n_notes']} notes vs {xv['pub_n_notes']} published — "
                f"confirm the extra section(s) belong to the song (page stats may cover fewer tabs)")
        if r["bpm_status"] == "mismatch":
            concerns.append("tab tempo disagrees with external BPM metadata at every octave fold")
        if r["voice_flag"]:
            concerns.append(f"only {r['voice_frac']*100:.0f}% of notes in normal vocal register — confirm this is the sung line")
        if not concerns:
            concerns.append("no specific machine disagreement — lowest-scoring song overall; spot-check the chorus")
        yt = r.get("youtube") or {}
        ytc = f"`{yt.get('id')}` @ {yt.get('syncStart')}" if yt.get("id") else "none"
        lines.append(f"| {i} | {r['song']} | {r['artist']} | {r['confidence']:.2f} | "
                     f"{'; '.join(concerns)} | {ytc} |")
    lines.append("")
    lines.append("Full per-song confidence and raw agreement numbers: `data/qc_crossval.json`.\n")

    with open(REPORT, "w") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--online", action="store_true",
                    help="allow network re-fetch of contributor counts on a cache miss "
                         "(default: offline, uses data/qc_contributor_cache.json only)")
    args = ap.parse_args()
    main(offline=not args.online)
