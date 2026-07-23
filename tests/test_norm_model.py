#!/usr/bin/env python3
"""
tests/test_norm_model.py -- acceptance gate for scripts/norm_model.py (T4 of
the v9 theory-first analyzer; reports/theory_analysis_design.md sections 3.A
and 4).

Covers, each verified with real printed numbers (not self-reported claims):

  a) no-deviation: a riff reconstructed EXACTLY from the corpus's own
     per-context conditional counts (same rate, same n) yields zero
     significant deviations -- the math must not manufacture false quirks
     from noise when there is none.
  b) planted quirk: a synthetic riff that hammers b7 over I (a cell with
     ZERO occurrences in the real corpus's I-major-triad context) surfaces
     "b7 over I" as the single top-ranked, significant, positive-log-odds
     deviation, with hand-checkable counts.
  c) backoff: a chord context absent from the corpus full level (13th chord,
     phrygianDominant borrow) still yields a finite, nonzero probability,
     served by a coarser (rootQuality/global) level -- demonstrated by name.
  d) real smoke: deviation_profile on lifted data/track_v8.mid against the
     cached corpus norm, top 5 printed with full evidence counts, and shown
     stable (byte-identical) across two independent runs.

Also checks the qc-only population contract (22 songs / 84 sections / 5154
sounded notes, matching targets_v7/v8's calibration population) and that the
smoothed conditional distribution normalizes to 1 over the 21-cell outcome
vocabulary.

Run: python3 tests/test_norm_model.py       (also collectable by pytest)
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
from norm_model import (  # noqa: E402
    ALPHA, EFFECT_FLOOR_LOG_ODDS, HALDANE_ANSCOMBE_C, OUTCOMES, Z_95,
    build_norm, ctx_keys, deviation_profile, load_corpus_sections, load_norm,
    sd_probability,
)
from nct_classify import classify  # noqa: E402
from riff_lift import lift_midi_file  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS_PATH = os.path.join(ROOT, "data", "corpus_aligned.json")
NORM_PATH = os.path.join(ROOT, "data", "norm_model.json")
TRACK_V8 = os.path.join(ROOT, "data", "track_v8.mid")


def _label_to_sd_infl(label):
    infl = 0
    s = label
    if s.startswith("b"):
        infl, s = -1, s[1:]
    elif s.startswith("#"):
        infl, s = 1, s[1:]
    return int(s), infl


def _plain_record(sd, inflection, root_sd, chord_type, borrowed=None):
    return {
        "sd": sd, "inflection": inflection, "isRest": False,
        "chordRootSd": root_sd, "chordType": chord_type,
        "chordBorrowed": borrowed,
    }


# ---------------------------------------------------------------------------
# Fixture: build a fresh norm from the real corpus (same object the CLI
# --build writes to data/norm_model.json -- this test rebuilds it in-memory
# so it exercises build_norm() itself, not just the cache).
# ---------------------------------------------------------------------------
def _built_norm():
    return build_norm(load_corpus_sections(CORPUS_PATH))


def test_qc_only_population():
    """build_norm must restrict to qcPassed sections (module docstring
    'Why QC-passed sections only'): the 22-song / 84-section / 5154-note
    population targets_v7/v8 were calibrated on."""
    norm = _built_norm()
    m, cfg = norm["meta"], norm["config"]
    print(f"qcOnly={cfg['qcOnly']}  songs={m['nSongs']} sections={m['nSections']}"
          f" sounded={m['nSounded']} withChord={m['nWithChord']}")
    assert cfg["qcOnly"] is True
    assert m["nSongs"] == 22
    assert m["nSections"] == 84
    assert m["nSounded"] == 5154
    assert m["nWithChord"] == 4968
    assert m["keyChangeSections"] == 0

    # Cross-check: building with qc_only=False must see MORE sections (all
    # 109 raw sections), proving the flag actually gates something and isn't
    # a no-op.
    sections = load_corpus_sections(CORPUS_PATH)
    norm_all = build_norm(sections, qc_only=False)
    print(f"qc_only=False -> sections={norm_all['meta']['nSections']} "
          f"(raw corpus has {len(sections)} sections total)")
    assert norm_all["meta"]["nSections"] == len(sections) == 109
    assert norm_all["meta"]["nSections"] > m["nSections"]


def test_probability_normalizes():
    """The smoothed conditional P(sd,inflection | ctx) must sum to 1 over
    the 21-cell outcome vocabulary, for both a thick (I-major-triad) and a
    thin/backed-off context."""
    norm = _built_norm()
    for ctx in (
        {"family": "major", "rootSd": 1, "chordType": 5, "borrowed": None,
         "quality": "maj"},
        {"family": "major", "rootSd": 1, "chordType": 13,
         "borrowed": "phrygiandominant", "quality": "maj"},
    ):
        total = 0.0
        for label in OUTCOMES:
            sd, infl = _label_to_sd_infl(label)
            p, _ = sd_probability(norm, sd, infl, ctx=ctx)
            total += p
        print(f"ctx={ctx}: sum over {len(OUTCOMES)} outcomes = {total:.12f}")
        assert abs(total - 1.0) < 1e-9


# ---------------------------------------------------------------------------
# (a) No-deviation
# ---------------------------------------------------------------------------
def test_no_deviation_when_riff_matches_corpus_conditionals():
    """A riff literally reconstructed from the corpus's own full-level
    counts for two real contexts (I-major-triad, V-major-triad) -- same
    label counts, same N -- must show ZERO significant deviations: the
    2x2 tables reduce to a==c, n1==n2 for every cell, so LOR is exactly (or
    Haldane-Anscombe-nearly) 0 and can never clear the significance gates."""
    norm = _built_norm()
    full = norm["levels"]["full"]
    contexts = ["major|1|5|-", "major|5|5|-"]
    for key in contexts:
        assert key in full and full[key]["n"] > 0, key

    riff = []
    for key in contexts:
        node = full[key]
        _fam, root, ctype, borrowed = key.split("|")
        for label, cnt in node["counts"].items():
            sd, infl = _label_to_sd_infl(label)
            riff.extend([_plain_record(sd, infl, int(root), int(ctype),
                                       None if borrowed == "-" else borrowed)
                        for _ in range(cnt)])

    prof = deviation_profile(riff, norm, scale="major")
    sig = [e for e in prof if e["significant"]]
    print(f"reconstructed riff: {len(riff)} notes over {contexts}; "
          f"{len(prof)} cells examined, {len(sig)} significant")
    for e in prof:
        if abs(e["logOdds"]) > 1e-9:
            print(f"  nonzero-but-insignificant: {e['kind']} {e['cell']} "
                  f"logOdds={e['logOdds']:+.6f}")
    assert sig == [], sig
    # Sanity: every sd_over_chord cell for these two contexts really is
    # a==c / n1==n2 (proves this is a genuine identity check, not a fluke).
    for e in prof:
        if e["kind"] == "sd_over_chord":
            assert e["riffCount"] == e["corpusCount"]
            assert e["riffN"] == e["corpusN"]


# ---------------------------------------------------------------------------
# (b) Planted quirk
# ---------------------------------------------------------------------------
def test_planted_b7_over_I_quirk():
    """15/20 riff notes over a I-major-triad forced to b7 (a cell with ZERO
    occurrences in the real corpus's I context) must surface as the single
    top-ranked, significant, positive-log-odds deviation, with the counts
    hand-checkable straight off the corpus."""
    norm = _built_norm()
    full = norm["levels"]["full"]
    i_node = full["major|1|5|-"]
    corpus_b7 = i_node["counts"].get("b7", 0)
    corpus_n = i_node["n"]
    print(f"corpus I-major-triad context: n={corpus_n}, b7 count={corpus_b7}")
    assert corpus_b7 == 0, "test assumes corpus has zero b7-over-I (verify)"

    riff = ([_plain_record(7, -1, 1, 5) for _ in range(15)]
            + [_plain_record(1, 0, 1, 5) for _ in range(5)])
    prof = deviation_profile(riff, norm, scale="major")
    assert prof, "expected at least one deviation entry"
    top = prof[0]
    print("top deviation:", top)

    assert top["kind"] == "sd_over_chord"
    assert top["cell"] == "b7 over I"
    assert top["significant"] is True
    assert top["logOdds"] > 0
    assert top["riffCount"] == 15 and top["riffN"] == 20
    assert top["corpusCount"] == 0 and top["corpusN"] == corpus_n

    # Hand-check the log-odds arithmetic against the documented formula
    # (Haldane-Anscombe 0.5 correction, module docstring).
    h = HALDANE_ANSCOMBE_C
    a, n1, c, n2 = 15, 20, 0, corpus_n
    b, d = n1 - a, n2 - c
    expected_lor = math.log(((a + h) * (d + h)) / ((b + h) * (c + h)))
    print(f"hand-computed LOR = {expected_lor:.6f}, engine LOR = "
          f"{top['logOdds']:.6f}")
    assert abs(top["logOdds"] - expected_lor) < 1e-9
    assert top["logOdds"] > EFFECT_FLOOR_LOG_ODDS
    lo, hi = top["ci95"]
    assert lo > 0, "95% CI must exclude 0 for a significant cell"

    # The corresponding modal_inflection "b7 usage" cell must be shadowed
    # (100% of its riff occurrences are covered by the significant
    # sd_over_chord cell above) -- module docstring 'SHADOWING'.
    modal_b7 = [e for e in prof if e["kind"] == "modal_inflection"
               and e["cell"] == "b7 usage"]
    print(f"modal 'b7 usage' entries after shadowing: {modal_b7}")
    assert modal_b7 == [], "modal b7 cell should be shadowed by sd_over_chord"


# ---------------------------------------------------------------------------
# (c) Backoff
# ---------------------------------------------------------------------------
def test_backoff_serves_absent_context():
    """A chord context absent from the corpus's full level (13th chord,
    phrygianDominant borrow over I) must still yield a finite, nonzero
    probability, served by a coarser backoff level -- demonstrated by the
    servedLevel name the query itself reports."""
    norm = _built_norm()
    ctx = {"family": "major", "rootSd": 1, "chordType": 13,
           "borrowed": "phrygiandominant", "quality": "maj"}
    full_key, rq_key = ctx_keys(ctx)
    has_full = full_key in norm["levels"]["full"]
    has_rq = rq_key in norm["levels"]["rootQuality"]
    print(f"full context {full_key!r} present: {has_full}")
    print(f"rootQuality context {rq_key!r} present: {has_rq}")
    assert not has_full, "test assumes this exact chord is absent (verify)"

    p_root, served_root = sd_probability(norm, 1, 0, ctx=ctx)
    p_b7, served_b7 = sd_probability(norm, 7, -1, ctx=ctx)
    print(f"P(sd=1 | ctx) = {p_root:.6f}  served={served_root}")
    print(f"P(b7   | ctx) = {p_b7:.6e}  served={served_b7}")

    assert math.isfinite(p_root) and p_root > 0
    assert math.isfinite(p_b7) and p_b7 > 0
    assert served_root != "full" and served_b7 != "full"
    assert served_root in ("rootQuality", "global", "uniform")

    # And the deviation engine's corpus-node lookup agrees: for this context
    # it must resolve to a coarser node too (module docstring: no minimum-N
    # threshold beyond n > 0, finest available level with evidence).
    from norm_model import _corpus_node_for
    node, level = _corpus_node_for(norm, ctx)
    print(f"_corpus_node_for -> level={level!r}, node n={node['n']}")
    assert level != "full"
    assert node["n"] > 0


# ---------------------------------------------------------------------------
# (d) Real smoke test on data/track_v8.mid
# ---------------------------------------------------------------------------
def _analyze_track_v8(norm):
    records, meta = lift_midi_file(TRACK_V8)
    classified = classify(records, meter=meta["meter"], scale=meta["mode"])
    return deviation_profile(classified, norm, scale=meta["mode"]), meta, \
        len(records)


def test_track_v8_smoke_and_stability():
    """deviation_profile() on the real lifted data/track_v8.mid against the
    cached corpus norm: print top 5 with full evidence counts, and show the
    result is stable (identical) across two independent end-to-end runs."""
    assert os.path.exists(NORM_PATH), \
        "data/norm_model.json missing -- run `python3 scripts/norm_model.py --build`"
    norm = load_norm(NORM_PATH)

    prof1, meta1, n1 = _analyze_track_v8(norm)
    prof2, meta2, n2 = _analyze_track_v8(norm)

    print(f"{TRACK_V8}: {n1} lifted notes, key mode {meta1['mode']}, "
          f"{len(prof1)} deviation cells, "
          f"{sum(e['significant'] for e in prof1)} significant")
    print("top 5 deviations (run 1):")
    for e in prof1[:5]:
        print(f"  [{e['kind']}] {e['cell']}: riff {e['riffCount']}/{e['riffN']}"
              f" vs corpus {e['corpusCount']}/{e['corpusN']} "
              f"({e['corpusLevel']})  logOdds {e['logOdds']:+.3f} "
              f"ci95 [{e['ci95'][0]:+.3f}, {e['ci95'][1]:+.3f}] "
              f"z {e['rankScore']:.2f}"
              f"{'  <-- SIGNIFICANT' if e['significant'] else ''}")

    assert n1 > 0 and len(prof1) > 0
    assert meta1["mode"] == meta2["mode"]
    assert n1 == n2
    assert len(prof1) == len(prof2)
    for e1, e2 in zip(prof1, prof2):
        assert e1 == e2, (e1, e2)
    print("stability: identical deviation profile across two independent runs")


def main():
    tests = [
        test_qc_only_population,
        test_probability_normalizes,
        test_no_deviation_when_riff_matches_corpus_conditionals,
        test_planted_b7_over_I_quirk,
        test_backoff_serves_absent_context,
        test_track_v8_smoke_and_stability,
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
