#!/usr/bin/env python3
"""
build_chord_prior.py — Build an empirical roman-numeral chord prior from the
Chordonomicon dataset (ailsntua/Chordonomicon, HuggingFace), as a drop-in
replacement/augmentation for the hand-guessed CHORD_PRIOR in hitmetrics.py.

Pipeline:
  1. Download chordonomicon_v2.csv via huggingface_hub.
  2. Filter to main_genre in {pop, pop rock} and release_date year >= 2015.
  3. Parse each song's chord-symbol sequence (strip structure tags like
     <verse_1>), extract chord root pitch class + quality (maj/min) for
     each token (slash-chord bass notes are ignored for root purposes,
     matching hitmetrics' triad-root treatment).
  4. Infer a per-song (tonic, mode) by scoring all 24 major/minor diatonic
     templates via chord-root membership (weighted by chord occurrence
     count, i.e. an unweighted-by-duration histogram since the dataset has
     no per-chord duration/beat info) and taking the argmax. Songs whose
     top score doesn't beat the runner-up by a relative margin >= MARGIN_THRESHOLD
     are discarded as key-ambiguous.
  5. Map every chord to a roman-numeral label using EXACTLY the same
     degree-map + quality-adjustment rules as hitmetrics.chord_metrics()
     (which is itself mode-agnostic: it always maps relative to the major
     rn map using the detected tonic, regardless of major/minor mode --
     we replicate that quirk on purpose so the empirical prior lines up
     with what hitmetrics will actually query it with).
  6. Build unigram P(label) and bigram P(label_t | label_{t-1}) distributions
     with add-k smoothing, save to data/chord_prior_2020s.json.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date

import numpy as np
import pandas as pd
from huggingface_hub import hf_hub_download

# Repo-relative default output. Was a hardcoded absolute path under one
# machine's ~/Desktop/handoff (B-7), which made the corpus chord prior
# non-regenerable anywhere else -- and hitmetrics.py silently falls back to
# HAND_GUESSED_CHORD_PRIOR when the file is missing, so a fresh clone would have
# run on guesses while looking corpus-backed. Derived from __file__ so it lands
# in data/ regardless of cwd or checkout location.
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(REPO, "data", "chord_prior_2020s.json")

DATASET_REPO = "ailsntua/Chordonomicon"
DATASET_FILE = "chordonomicon_v2.csv"
DATASET_URL = "https://huggingface.co/datasets/ailsntua/Chordonomicon"
LICENSE = "cc-by-nc-4.0 (per HuggingFace dataset card for ailsntua/Chordonomicon)"

GENRE_FILTER = {"pop", "pop rock"}
MIN_YEAR = 2015
MARGIN_THRESHOLD = 0.03  # relative (best-second)/best; empirically ~15th percentile
                          # of margins on this corpus (Krumhansl-profile correlation
                          # scoring), chosen to discard ~15% most key-ambiguous songs
ADD_K = 0.5  # add-k smoothing constant for unigram/bigram counts

# ---------------------------------------------------------------------------
# Chord token parsing
# ---------------------------------------------------------------------------
NOTE_TO_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

TOKEN_RE = re.compile(r"^([A-G])(s|b)?(.*)$")


def parse_chord(token):
    """Return (root_pc, quality) for a chord token like 'Csmin7', 'Bb', 'D/Fs'.
    quality is 'min' if the (pre-slash) quality string contains 'min', else 'maj'.
    Returns None if unparseable (e.g. structure tags already stripped upstream)."""
    token = token.split("/")[0]  # ignore slash-bass for root purposes
    m = TOKEN_RE.match(token)
    if not m:
        return None
    letter, accidental, rest = m.groups()
    pc = NOTE_TO_PC[letter]
    if accidental == "s":
        pc = (pc + 1) % 12
    elif accidental == "b":
        pc = (pc - 1) % 12
    quality = "min" if "min" in rest else "maj"
    return pc, quality


def extract_chords(chord_string):
    out = []
    for tok in str(chord_string).split():
        if tok.startswith("<"):
            continue
        parsed = parse_chord(tok)
        if parsed is not None:
            out.append(parsed)
    return out


# ---------------------------------------------------------------------------
# Key inference: 24 diatonic-membership templates
# ---------------------------------------------------------------------------
# Krumhansl-Schmuckler key profiles (same ones hitmetrics.py uses for
# note-level key detection). Plain diatonic-membership scoring over chord
# roots ties every major key exactly with its relative minor (they share the
# same 7-pitch-class set), which produced degenerate ~0 margins in practice.
# Using these profiles (which weight scale degrees unevenly -- tonic and
# fifth much more than e.g. the raised leading tone) breaks that tie
# naturally and gives a much more informative unambiguous-ness signal.
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def infer_key(chords):
    """chords: list of (pc, quality). Scores all 24 (tonic, mode) templates
    by correlating a chord-root pitch-class weight histogram (weight = raw
    occurrence count per root, since the dataset has no duration/beat info)
    against the rolled Krumhansl major/minor profiles. Returns
    (tonic, mode, margin) or None if no chords, where margin is the relative
    gap (best - second) / best between the top-scoring template and the
    runner-up."""
    if not chords:
        return None
    w = np.zeros(12)
    for pc, _ in chords:
        w[pc] += 1
    if w.sum() == 0:
        return None
    scores = []
    for tonic in range(12):
        for mode, prof in (("major", MAJOR_PROFILE), ("minor", MINOR_PROFILE)):
            rolled = np.roll(prof, tonic)
            corr = np.corrcoef(w, rolled)[0, 1]
            if np.isnan(corr):
                corr = -2.0
            scores.append((corr, tonic, mode))
    scores.sort(key=lambda t: -t[0])
    best_score, best_tonic, best_mode = scores[0]
    second_score = scores[1][0]
    if best_score <= 0:
        return None
    margin = (best_score - second_score) / best_score
    return best_tonic, best_mode, margin


# ---------------------------------------------------------------------------
# Roman numeral mapping -- mirrors hitmetrics.chord_metrics() exactly
# ---------------------------------------------------------------------------
RN_MAP_MAJ = {0: "I", 2: "ii", 4: "iii", 5: "IV", 7: "V", 9: "vi",
              10: "bVII", 3: "bIII", 8: "bVI", 1: "other", 6: "other", 11: "VII"}


def chord_to_rn(pc, quality, tonic):
    deg = (pc - tonic) % 12
    rn = RN_MAP_MAJ.get(deg, "other")
    if rn == "IV" and quality == "min":
        rn = "iv"
    if rn == "ii" and quality == "maj":
        rn = "II"
    if rn == "V" and quality == "min":
        rn = "v"
    if rn == "I" and quality == "min":
        rn = "i"
    if rn == "iii" and quality == "maj":
        rn = "III"
    return rn


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=DEFAULT_OUT,
                    help=f"output JSON path (default: {DEFAULT_OUT})")
    args = ap.parse_args()

    print("Downloading Chordonomicon from HuggingFace...", file=sys.stderr)
    path = hf_hub_download(repo_id=DATASET_REPO, filename=DATASET_FILE, repo_type="dataset")
    df = pd.read_csv(path, low_memory=False)
    n_total = len(df)

    df["release_date_parsed"] = pd.to_datetime(df["release_date"], errors="coerce")
    mask = df["main_genre"].isin(GENRE_FILTER) & (df["release_date_parsed"].dt.year >= MIN_YEAR)
    filtered = df[mask]
    n_filtered_pre_key = len(filtered)
    print(f"Total songs in dataset: {n_total}", file=sys.stderr)
    print(f"After genre({sorted(GENRE_FILTER)}) + year>={MIN_YEAR} filter: {n_filtered_pre_key}", file=sys.stderr)

    margins = []
    kept_songs = []  # list of (tonic, mode, [rn labels in order])
    n_no_chords = 0
    for chord_str in filtered["chords"]:
        chords = extract_chords(chord_str)
        if not chords:
            n_no_chords += 1
            continue
        key_result = infer_key(chords)
        if key_result is None:
            n_no_chords += 1
            continue
        tonic, mode, margin = key_result
        margins.append(margin)
        labels = [chord_to_rn(pc, q, tonic) for pc, q in chords]
        kept_songs.append((tonic, mode, margin, labels))

    margins_arr = np.array(margins)
    print(f"Songs with parseable chords & inferable key: {len(kept_songs)}", file=sys.stderr)
    print(f"Margin percentiles: p10={np.percentile(margins_arr,10):.3f} "
          f"p20={np.percentile(margins_arr,20):.3f} p50={np.percentile(margins_arr,50):.3f}", file=sys.stderr)

    final_songs = [(t, m, lab) for (t, m, marg, lab) in kept_songs if marg >= MARGIN_THRESHOLD]
    n_discarded_ambiguous = len(kept_songs) - len(final_songs)
    pct_discarded = n_discarded_ambiguous / len(kept_songs) if kept_songs else 0
    print(f"MARGIN_THRESHOLD={MARGIN_THRESHOLD}: discarded {n_discarded_ambiguous} "
          f"({pct_discarded:.1%}) as key-ambiguous; kept {len(final_songs)}", file=sys.stderr)

    # -----------------------------------------------------------------
    # Build unigram / bigram counts
    # -----------------------------------------------------------------
    unigram_counts = Counter()
    bigram_counts = defaultdict(Counter)
    n_chord_tokens = 0
    for _, _, labels in final_songs:
        for lab in labels:
            unigram_counts[lab] += 1
            n_chord_tokens += 1
        for a, b in zip(labels, labels[1:]):
            bigram_counts[a][b] += 1

    vocab = sorted(unigram_counts.keys())
    V = len(vocab)

    # add-k smoothing
    total_unigram = sum(unigram_counts.values())
    unigram_prior = {
        lab: (unigram_counts[lab] + ADD_K) / (total_unigram + ADD_K * V)
        for lab in vocab
    }
    # also give smoothed probability mass to labels never seen (fold into "other")
    # -- vocab already includes "other" bucket from chord_to_rn mapping.

    bigram_prior = {}
    for a in vocab:
        row_total = sum(bigram_counts[a].values())
        bigram_prior[a] = {
            b: (bigram_counts[a][b] + ADD_K) / (row_total + ADD_K * V)
            for b in vocab
        }

    diatonic_major = ["I", "ii", "iii", "IV", "V", "vi"]

    out = {
        "_meta": {
            "source_dataset": "ailsntua/Chordonomicon",
            "source_url": DATASET_URL,
            "source_file": DATASET_FILE,
            "license": LICENSE,
            "date_built": date.today().isoformat(),
            "filter_criteria": {
                "main_genre_in": sorted(GENRE_FILTER),
                "release_date_year_gte": MIN_YEAR,
            },
            "n_songs_total_dataset": n_total,
            "n_songs_after_genre_year_filter": n_filtered_pre_key,
            "n_songs_no_parseable_chords_or_key": n_no_chords,
            "n_songs_with_inferred_key": len(kept_songs),
            "n_songs_discarded_key_ambiguous": n_discarded_ambiguous,
            "n_songs_final": len(final_songs),
            "n_chord_tokens_final": n_chord_tokens,
            "key_inference_method": (
                "Per-song weighted pitch-class histogram of chord roots "
                "(weight = raw occurrence count of each chord token; the dataset "
                "has no per-chord duration/beat data). Scored against all 24 "
                "major/minor key templates using the Krumhansl-Schmuckler probe-tone "
                "profiles (same profiles hitmetrics.py uses for note-level key "
                "detection), via Pearson correlation between the root-weight "
                "histogram and each rolled profile; (tonic, mode) = argmax. Plain "
                "diatonic-membership scoring was tried first but produces exact "
                "ties between every major key and its relative minor (identical "
                "7-pc sets), yielding degenerate ~0 margins; the profile-correlation "
                "approach breaks this because scale degrees are weighted unevenly. "
                "Relative margin = (best_score - runner_up_score) / best_score; "
                f"songs with margin < {MARGIN_THRESHOLD} discarded as key-ambiguous "
                f"({pct_discarded:.1%} of key-inferable songs discarded here)."
            ),
            "roman_numeral_mapping": (
                "Chords mapped to roman numerals using the SAME degree map and "
                "quality-adjustment rules as hitmetrics.chord_metrics() (I, ii, "
                "iii, IV, V, vi, bVII, bIII, bVI, other for chromatic degrees, "
                "plus iv/II/v/i/III quality-swapped variants, VII). Note this "
                "mirrors hitmetrics' existing behavior of mapping relative to the "
                "major-key roman-numeral table using only the detected tonic "
                "pitch class, regardless of whether the inferred mode is major "
                "or minor -- intentional, so the prior matches what hitmetrics "
                "will query it with."
            ),
            "smoothing": f"add-k with k={ADD_K}, vocab size={V}",
            "vocab": vocab,
        },
        "unigram": unigram_prior,
        "bigram": bigram_prior,
        "diatonic_major": diatonic_major,
    }

    out_path = args.out
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w") as fh:
        json.dump(out, fh, indent=2)
    print(f"Wrote {out_path}", file=sys.stderr)
    print(f"Vocab ({V}): {vocab}", file=sys.stderr)
    top_unigram = sorted(unigram_prior.items(), key=lambda kv: -kv[1])[:10]
    print("Top unigram probs:", top_unigram, file=sys.stderr)


if __name__ == "__main__":
    main()
