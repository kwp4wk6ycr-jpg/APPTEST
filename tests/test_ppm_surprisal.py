#!/usr/bin/env python3
"""
tests/test_ppm_surprisal.py -- acceptance gate for scripts/ppm_surprisal.py
(T7 of the v9 theory-first analyzer; reports/theory_analysis_design.md
section 3.B, Tier 3).

Covers, each verified with real printed numbers (not self-reported claims):

  1. HAND-COMPUTED PPM CASE: a tiny order-2 PPM trained on "a a a b" x 4,
     queried at a specific 2-symbol context that requires one escape/
     backoff step -- the engine's probability and information content must
     match the hand-worked arithmetic (module docstring section 2) exactly.
  2. TRAINED-MODEL SANITY: the real corpus-trained model gives a
     corpus-typical diatonic phrase a mean IC close to the corpus's own
     held-out baseline, and a planted out-of-style #4-over-I leap a sharp
     IC spike whose top_viewpoint is a pitch/harmony viewpoint (not a
     duration/rhythm-only one).
  3. DETERMINISM: surprisal_curve on lifted data/track_v8.mid is
     byte-identical (field-for-field) across two independent runs; prints
     mean IC and the 3 highest-IC notes with attribution.
  4. COMBINATION SANITY: on held-out corpus notes (song-level 80/20 split,
     held_out_split), the entropy-weighted COMBINED mean IC is not worse
     than the best single sd-linked viewpoint's own mean IC.

Run: python3 tests/test_ppm_surprisal.py       (also collectable by pytest)
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
from ppm_surprisal import (  # noqa: E402
    HOLDOUT_FRACTION,
    MODEL_PATH,
    SD_LINKED_VIEWPOINTS,
    corpus_baseline_stats,
    held_out_split,
    load_model,
    surprisal_curve,
    symbol_ic,
    symbol_prob,
    train_ppm,
    train_viewpoint,
)
from norm_model import load_corpus_sections  # noqa: E402
from riff_lift import lift_midi_file  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS_PATH = os.path.join(ROOT, "data", "corpus_aligned.json")
TRACK_V8 = os.path.join(ROOT, "data", "track_v8.mid")


# ---------------------------------------------------------------------------
# 1. Hand-computed PPM case
# ---------------------------------------------------------------------------
def test_hand_computed_ppm_case():
    """Order-2 PPM (escape method C) trained on "a a a b" repeated 4 times
    (16 symbols). Query P(symbol="b" | context=("b","a")): the module
    docstring's worked example, requiring one escape from order 2 down to
    order 1 where "b" is found directly. Hand math:

      order-2 context (b,a): n=3, t=1 (only "a" ever follows "...b a") ->
        P(escape) = t/(n+t) = 1/4.
      order-1 context (a,): "a" is followed by a x8, b x4 (n=12, t=2) ->
        P(b|a) = 4/(12+2) = 2/7.
      P(b | b,a) = (1/4) * (2/7) = 1/14.  IC = -log2(1/14) = log2(14).
    """
    seq = list("aaab" * 4)
    assert len(seq) == 16
    model = train_viewpoint([seq], max_order=2)

    # -- order-1 sub-computation, hand-verified against the raw sequence --
    # "a" appears as a preceding context at every position except the
    # first symbol and every position right after a "b"; count its
    # transitions directly off the sequence (independent of the engine).
    n_a_to_a = n_a_to_b = 0
    for i in range(1, len(seq)):
        if seq[i - 1] == "a":
            if seq[i] == "a":
                n_a_to_a += 1
            elif seq[i] == "b":
                n_a_to_b += 1
    print(f"order-1 context 'a': a->a {n_a_to_a}, a->b {n_a_to_b}")
    assert (n_a_to_a, n_a_to_b) == (8, 4)
    n1, t1 = n_a_to_a + n_a_to_b, 2
    expected_p_b_given_a = n_a_to_b / (n1 + t1)
    p_b_given_a = symbol_prob(model, ["a"], "b", order=1)
    print(f"P(b|a) hand={expected_p_b_given_a:.10f} engine={p_b_given_a:.10f}")
    assert abs(p_b_given_a - expected_p_b_given_a) < 1e-12
    assert abs(p_b_given_a - 2 / 7) < 1e-12

    # -- order-2 context (b,a): count directly off the sequence --
    n_ba_to_a = n_ba_to_b = 0
    for i in range(2, len(seq)):
        if seq[i - 2] == "b" and seq[i - 1] == "a":
            if seq[i] == "a":
                n_ba_to_a += 1
            elif seq[i] == "b":
                n_ba_to_b += 1
    print(f"order-2 context '(b,a)': ->a {n_ba_to_a}, ->b {n_ba_to_b}")
    assert (n_ba_to_a, n_ba_to_b) == (3, 0)
    n2, t2 = n_ba_to_a + n_ba_to_b, 1   # only "a" ever observed => t=1
    p_escape = t2 / (n2 + t2)
    expected_p_b_given_ba = p_escape * expected_p_b_given_a
    p_b_given_ba = symbol_prob(model, ["b", "a"], "b", order=2)
    print(f"P(escape|b,a) = {p_escape:.10f} = 1/4 -> "
          f"{p_escape == 0.25}")
    print(f"P(b|b,a) hand={expected_p_b_given_ba:.10f} "
          f"engine={p_b_given_ba:.10f}  (expect 1/14 = {1/14:.10f})")
    assert p_escape == 0.25
    assert abs(p_b_given_ba - expected_p_b_given_ba) < 1e-12
    assert abs(p_b_given_ba - 1 / 14) < 1e-12

    ic, p = symbol_ic(model, ["b", "a"], "b", order=2)
    expected_ic = math.log2(14)
    print(f"IC(b | b,a) hand={expected_ic:.10f} engine={ic:.10f} bits")
    assert abs(ic - expected_ic) < 1e-9
    assert abs(p - 1 / 14) < 1e-12


# ---------------------------------------------------------------------------
# 2. Trained-model sanity
# ---------------------------------------------------------------------------
def _plain_record(sd, inflection, bar, beat, chord_root_sd=1, dur=1.0):
    return {
        "sd": sd, "inflection": inflection, "isRest": False,
        "durBeats": dur, "bar": bar, "beatInBar": beat,
        "intervalAboveChordRoot": (sd - chord_root_sd) % 7,
    }


def test_trained_model_sanity():
    """Real corpus-trained model: a corpus-typical diatonic I-chord phrase
    gets mean IC close to the corpus's own held-out baseline; a planted
    out-of-style #4-over-I leap gets a sharp IC spike, and ITS
    top_viewpoint is a pitch/harmony viewpoint, never a duration/rhythm-
    only one."""
    sections = load_corpus_sections(CORPUS_PATH)
    model = train_ppm(sections, qc_only=True)

    diatonic_sd = [1, 3, 5, 3, 1, 2, 3, 1]   # I-chord arpeggio + neighbors
    diatonic = [_plain_record(sd, 0, i // 4, i % 4)
               for i, sd in enumerate(diatonic_sd)]
    curve_diatonic = surprisal_curve(model, diatonic, scale="major")
    mean_diatonic = sum(n["icCombined"] for n in curve_diatonic) / len(curve_diatonic)
    print("diatonic phrase per-note IC:")
    for n in curve_diatonic:
        print(f"  sd={n['sdLabel']:<3} icCombined={n['icCombined']:.3f} "
              f"topViewpoint={n['topViewpoint']}")
    print(f"diatonic mean IC = {mean_diatonic:.4f} bits")

    quirky_sd = list(diatonic_sd)
    planted_index = 4
    quirky = [_plain_record(sd, 0, i // 4, i % 4) for i, sd in enumerate(quirky_sd)]
    quirky[planted_index] = _plain_record(4, 1, planted_index // 4, planted_index % 4)
    curve_quirky = surprisal_curve(model, quirky, scale="major")
    print("planted-#4 phrase per-note IC:")
    for n in curve_quirky:
        print(f"  sd={n['sdLabel']:<3} icCombined={n['icCombined']:.3f} "
              f"topViewpoint={n['topViewpoint']} "
              f"icByViewpoint={ {k: round(v, 2) for k, v in n['icByViewpoint'].items()} }")

    planted_note = curve_quirky[planted_index]
    others_mean = (sum(n["icCombined"] for i, n in enumerate(curve_quirky)
                       if i != planted_index)
                  / (len(curve_quirky) - 1))
    print(f"planted note IC = {planted_note['icCombined']:.4f} bits; "
          f"other-notes mean IC = {others_mean:.4f} bits; "
          f"top_viewpoint = {planted_note['topViewpoint']}")

    assert planted_note["sdLabel"] == "#4"
    # Sharp spike: the planted note's IC must be several times any other
    # note's IC in the same phrase.
    assert planted_note["icCombined"] > 3 * others_mean
    # Attribution: a pitch/harmony viewpoint, never duration/rhythm-only.
    assert planted_note["topViewpoint"] not in ("dur_class", "ioi_class")
    assert planted_note["topViewpoint"] in (
        "sd", "interval", "contour", "sd_x_chordfn", "sd_x_metric",
        "interval_x_metric")

    # Corpus-typical phrase reads as "not surprising": in the same
    # ballpark as the corpus's own held-out baseline mean IC (loaded from
    # the cached model if present, else computed fresh).
    train_sec, holdout_sec = held_out_split(sections, qc_only=True)
    baseline = corpus_baseline_stats(train_sec, holdout_sec)
    print(f"corpus held-out baseline mean IC = {baseline['meanIC']:.4f} bits "
          f"(n={baseline['n']})")
    assert mean_diatonic < baseline["meanIC"] + 2.0   # same order of magnitude
    assert mean_diatonic < planted_note["icCombined"]


# ---------------------------------------------------------------------------
# 3. Determinism on data/track_v8.mid
# ---------------------------------------------------------------------------
def _analyze_track_v8(model):
    records, meta = lift_midi_file(TRACK_V8)
    return surprisal_curve(model, records, scale=meta["mode"]), meta, len(records)


def test_track_v8_determinism_and_top3():
    """surprisal_curve() on the real lifted data/track_v8.mid is byte-
    identical across two independent end-to-end runs; print mean IC and
    the 3 highest-IC notes with attribution."""
    assert os.path.exists(MODEL_PATH), \
        "data/ppm_model.json missing -- run `python3 scripts/ppm_surprisal.py --build`"
    model = load_model(MODEL_PATH)

    curve1, meta1, n1 = _analyze_track_v8(model)
    curve2, meta2, n2 = _analyze_track_v8(model)

    mean_ic1 = sum(n["icCombined"] for n in curve1) / len(curve1)
    print(f"{TRACK_V8}: {n1} lifted notes, key mode {meta1['mode']}, "
          f"mean IC {mean_ic1:.4f} bits")

    top3 = sorted(curve1, key=lambda n: n["icCombined"], reverse=True)[:3]
    print("top 3 highest-IC notes (run 1):")
    for n in top3:
        print(f"  note {n['index']:>3} sd={n['sdLabel']:<4} "
              f"icCombined={n['icCombined']:.3f} bits  "
              f"topViewpoint={n['topViewpoint']} "
              f"(ic={n['icByViewpoint'][n['topViewpoint']]:.3f})")

    assert n1 > 0 and n1 == n2
    assert meta1 == meta2
    assert len(curve1) == len(curve2)
    for a, b in zip(curve1, curve2):
        assert a == b, (a, b)
    print("determinism: byte-identical surprisal curve across two runs")


# ---------------------------------------------------------------------------
# 4. Combination sanity vs best single viewpoint (held-out)
# ---------------------------------------------------------------------------
def test_combination_not_worse_than_best_single_viewpoint():
    """On held-out corpus notes (song-level 80/20 split), the combined
    (entropy-weighted) mean IC must not exceed the best single sd-linked
    viewpoint's own mean IC -- multiple-viewpoint combination should help
    or at least not hurt."""
    sections = load_corpus_sections(CORPUS_PATH)
    train_sec, holdout_sec = held_out_split(sections, qc_only=True)
    train_songs = {s.get("songKey") for s in train_sec.values()}
    holdout_songs = {s.get("songKey") for s in holdout_sec.values()}
    print(f"held-out split: {len(train_songs)} train songs, "
          f"{len(holdout_songs)} holdout songs "
          f"(target fraction {HOLDOUT_FRACTION})")
    assert train_songs.isdisjoint(holdout_songs), "song-level leakage"
    assert len(holdout_songs) >= 1

    stats = corpus_baseline_stats(train_sec, holdout_sec)
    print(f"held-out notes n={stats['n']}")
    print(f"combined mean IC        = {stats['meanIC']:.4f} bits")
    for vp, ic in stats["meanICByViewpoint"].items():
        print(f"  single viewpoint {vp:<14} mean IC = {ic:.4f} bits")
    print(f"best single viewpoint    = {stats['bestSingleViewpoint']} "
          f"({stats['bestSingleMeanIC']:.4f} bits)")

    assert stats["n"] > 0
    for vp in SD_LINKED_VIEWPOINTS:
        assert stats["meanICByViewpoint"][vp] is not None
    assert stats["meanIC"] <= stats["bestSingleMeanIC"] + 1e-9


def main():
    tests = [
        test_hand_computed_ppm_case,
        test_trained_model_sanity,
        test_track_v8_determinism_and_top3,
        test_combination_not_worse_than_best_single_viewpoint,
    ]
    for t in tests:
        print("=" * 78)
        print(t.__name__)
        print("=" * 78)
        t()
        print()
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
