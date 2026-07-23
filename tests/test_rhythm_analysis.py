#!/usr/bin/env python3
"""
tests/test_rhythm_analysis.py -- acceptance gate for scripts/rhythm_analysis.py
(T5 of the v9 theory-first analyzer, design doc section 3.D).

Every acceptance item is verified with REAL printed numbers, not just a
pass/fail assert:
  (a) LHL and WNBD each reproduce a HAND-COMPUTED worked example (son clave
      3-2, a backbeat, and pure tresillo) -- the hand math is shown in the
      module docstring (LONGUET-HIGGINS & LEE / WEIGHTED NOTE-TO-BEAT
      DISTANCE sections) and reproduced in the comments below; the code's
      output is asserted equal to that hand math.
  (b) A synthesized pure-tresillo bar template-matches tresillo at
      similarity 1.0; a straight four-on-the-floor bar does not (both
      scores printed).
  (c) Anticipation vs hesitation typing on two hand-built fixtures.
  (d) Corpus norms over QC-passed sections: aggregate 16-grid onset
      histogram, mean LHL/WNBD per section, template rates, swing norm --
      all printed.
  (e) rhythm_deviation for lifted data/track_v8.mid vs the corpus norms,
      printed via print_deviation.

All fixture records use this module's pinned 0-based record schema (bar,
beatInBar, durBeats, isRest) -- beatInBar/durBeats in BEAT-AXIS units (see
module docstring "COORDINATE CONVENTIONS").  A "cell" is a 16th-note grid
position; beat-axis units for 4/4 (beatUnit 1) are quarters, so
beatInBar = cell / 4, durBeats = dur_cells / 4.

Run: python3 tests/test_rhythm_analysis.py        (also collectable by pytest)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
from rhythm_analysis import (
    lhl_weights, lhl_syncopation, wnbd, best_rotation_jaccard,
    template_match, TEMPLATES, load_corpus_sections, rhythm_norms,
    rhythm_deviation, print_norms, print_deviation,
)


def cell_rec(bar, cell, dur_cells, cells_per_beat=4):
    """Build one 0-based aligned record from a 16th-grid cell position and
    duration (both in 16th cells), for 4/4 (beatUnit 1, 4 cells/beat)."""
    return {"bar": bar, "beatInBar": cell / cells_per_beat,
            "durBeats": dur_cells / cells_per_beat, "isRest": False}


# ---------------------------------------------------------------------------
# (a) LHL + WNBD hand-computed worked examples
# ---------------------------------------------------------------------------
def test_lhl_weight_tree():
    """4/4 metrical weight vector, pinned in the module docstring:
    [0,-4,-3,-4,-2,-4,-3,-4,-1,-4,-3,-4,-2,-4,-3,-4]
    (bar=0; half=-1 at cell8; quarter=-2 at 4,12; 8th=-3 at 2,6,10,14;
    16th=-4 elsewhere) -- the standard LHL duple metrical tree for 4/4
    (Longuet-Higgins & Lee 1984; Fitch & Rosenfeld 2007 operationalization)."""
    expected_44 = [0, -4, -3, -4, -2, -4, -3, -4, -1, -4, -3, -4, -2, -4, -3, -4]
    got = lhl_weights((4, 1))
    print("4/4 LHL weights:", got)
    assert got == expected_44

    # 12/8: duple-duple-triple-duple tree (bar > 2 dotted-half > 4 dotted-
    # quarter beats > triplet 8ths > 16ths), docstring "2,2,3,2".
    expected_128 = [0, -4, -3, -4, -3, -4, -2, -4, -3, -4, -3, -4,
                    -1, -4, -3, -4, -3, -4, -2, -4, -3, -4, -3, -4]
    got_128 = lhl_weights((12, 3))
    print("12/8 LHL weights:", got_128)
    assert got_128 == expected_128
    assert len(got_128) == 24  # 12 beat-axis eighths * 2 cells/eighth


def test_lhl_worked_examples():
    """Son clave 3-2, backbeat, and tresillo -- hand math in the module
    docstring reproduced here.

    Son clave 3-2 (onsets 0,3,6,10,12; cyclic):
      note@0  (w0):  scan 1,2 max -3            -> no event
      note@3  (w-4): scan 4,5   max -2 @4        -> score 2, still sounding
                      (3..5 inclusive since dur=3) -> ANTICIPATION
      note@6  (w-3): scan 7,8,9 max -1 @8        -> score 2, still sounding
                      (6..9, dur=4)              -> ANTICIPATION
      note@10 (w-3): scan 11   max -4            -> no event
      note@12 (w-2): scan 13,14,15 max -3        -> no event (-3 <= -2)
      TOTAL = 4
    """
    clave = [cell_rec(0, 0, 3), cell_rec(0, 3, 3), cell_rec(0, 6, 4),
             cell_rec(0, 10, 2), cell_rec(0, 12, 4)]
    res = lhl_syncopation(clave, (4, 1), cyclic=True)
    print("son clave 3-2: LHL total =", res["total"], " events =", res["events"])
    assert res["total"] == 4
    assert len(res["events"]) == 2
    assert {e["cell"] for e in res["events"]} == {3, 6}
    assert all(e["type"] == "anticipation" for e in res["events"])

    wb = wnbd(clave, (4, 1))
    # x=0 on beat -> 0; x=3 T=1/4 ends@6<=e4..e8(1st beat window) -> 2/(1/4)=8
    # x=6 T=1/2 ends@10<=e12 (held through e8) -> 2/(1/2)=4
    # x=10 T=1/2 ends@12=e12 (<=e_{i+1}) -> 1/(1/2)=2; x=12 on beat -> 0
    # WNBD = (0+8+4+2+0)/5 = 14/5 = 2.8
    print("son clave 3-2: WNBD =", wb["perNote"], " scores =", wb["scores"])
    assert wb["scores"] == [0.0, 8.0, 4.0, 2.0, 0.0]
    assert abs(wb["perNote"] - 2.8) < 1e-12

    # Backbeat: snare on beats 2 and 4 (cells 4, 12), each a half note (dur 8)
    backbeat = [cell_rec(0, 4, 8), cell_rec(0, 12, 8)]
    res_bb = lhl_syncopation(backbeat, (4, 1), cyclic=True)
    print("backbeat: LHL total =", res_bb["total"], " events =", res_bb["events"])
    assert res_bb["total"] == 3   # 1 (cell4->8) + 2 (cell12->wraps to cell16=bar)
    wb_bb = wnbd(backbeat, (4, 1))
    print("backbeat: WNBD =", wb_bb["perNote"])
    assert wb_bb["perNote"] == 0.0   # both onsets land exactly on a beat
    print("  -> LHL flags the backbeat as syncopated (3), WNBD does not (0):"
          " this is the design doc's headline example of why both measures"
          " are kept.")

    # Tresillo 3+3+2 (cells 0, 6, 12)
    tresillo = [cell_rec(0, 0, 6), cell_rec(0, 6, 6), cell_rec(0, 12, 4)]
    res_tr = lhl_syncopation(tresillo, (4, 1), cyclic=True)
    print("tresillo: LHL total =", res_tr["total"], " events =", res_tr["events"])
    assert res_tr["total"] == 2
    wb_tr = wnbd(tresillo, (4, 1))
    print("tresillo: WNBD =", wb_tr["perNote"])
    assert abs(wb_tr["perNote"] - 4 / 3) < 1e-12


# ---------------------------------------------------------------------------
# (b) Template matching
# ---------------------------------------------------------------------------
def test_template_match_tresillo_vs_four_on_floor():
    """A pure tresillo bar (onsets exactly {0,6,12}) must template-match
    'tresillo' at similarity 1.0 (identical onset sets, rotation 0). A
    straight four-on-the-floor bar (onsets {0,4,8,12}) must NOT match any
    template at the pinned threshold 0.75 -- both full score dicts are
    printed so the numbers are visible, not just the pass/fail."""
    tresillo_bar = [cell_rec(0, 0, 6), cell_rec(0, 6, 6), cell_rec(0, 12, 4)]
    tm = template_match(tresillo_bar, (4, 1))
    bar0 = tm["perBar"][0]
    print("pure tresillo bar scores:", bar0["scores"])
    print("  matched:", bar0["matched"])
    assert bar0["scores"]["tresillo"] == (1.0, 0)
    assert bar0["matched"] == ["tresillo"]
    assert tm["rates"]["tresillo"]["nMatched"] == 1
    assert tm["rates"]["tresillo"]["rate"] == 1.0

    floor_bar = [cell_rec(0, b * 4, 4) for b in range(4)]
    tm2 = template_match(floor_bar, (4, 1))
    bar0f = tm2["perBar"][0]
    print("four-on-floor bar scores:", bar0f["scores"])
    print("  matched:", bar0f["matched"])
    assert bar0f["matched"] == []
    for name, (s, _r) in bar0f["scores"].items():
        assert s < 0.75, f"{name} unexpectedly matched 4-on-floor at {s}"


def test_template_cross_similarities_below_threshold():
    """Sanity check behind the 0.75 threshold's provenance (docstring
    'Provenance of 0.75'): no pair of named templates, and no template vs
    four-on-the-floor, exceeds the match threshold."""
    names = list(TEMPLATES)
    four_floor = frozenset({0, 4, 8, 12})
    maxima = {}
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            s, _r = best_rotation_jaccard(TEMPLATES[names[i]], TEMPLATES[names[j]])
            maxima[(names[i], names[j])] = s
            assert s < 0.75
    for name in names:
        s, _r = best_rotation_jaccard(four_floor, TEMPLATES[name])
        assert s < 0.75
        maxima[("4-on-floor", name)] = s
    print("cross-template similarities:", maxima)
    # spot-check the specific maxima cited in the docstring provenance note
    assert abs(maxima[("tresillo", "son_clave_32")] - 0.6) < 1e-9
    assert abs(maxima[("son_clave_32", "double_tresillo")] - 4 / 7) < 1e-9
    assert abs(maxima[("4-on-floor", "tresillo")] - 0.4) < 1e-9


# ---------------------------------------------------------------------------
# (c) Anticipation vs hesitation typing
# ---------------------------------------------------------------------------
def test_anticipation_typing():
    """An eighth-note pre-beat push tied over beat 3: onset at cell 10
    (beat 2.5), duration 3 cells so it still sounds through cell 12 (beat 3,
    weight -2, stronger than the onset's -3). The note is tied through beat
    3 -> ANTICIPATION. A second onset at cell 13 bounds the scan so this is
    the only candidate position examined."""
    recs = [cell_rec(0, 10, 3), cell_rec(0, 13, 3)]
    res = lhl_syncopation(recs, (4, 1), cyclic=True)
    ev = res["events"][0]
    print("anticipation fixture event:", ev)
    assert ev["cell"] == 10
    assert ev["strongCell"] == 12
    assert ev["type"] == "anticipation"
    assert ev["score"] == 1


def test_hesitation_typing():
    """A note entering an eighth after a silent downbeat: a note ends at
    cell 7 (beat 1.75), so the downbeat of the next bar (cell 16, weight 0)
    is silent when the scan reaches it; the following note only enters at
    cell 18 (an eighth/2 cells after that downbeat). Because the first
    note has already ended (7 < 16) when the strong position is reached,
    this is a HESITATION, not an anticipation."""
    recs = [cell_rec(0, 6, 1), cell_rec(1, 2, 1)]   # cell6 dur1; next-bar cell18
    res = lhl_syncopation(recs, (4, 1), cyclic=False)
    ev = res["events"][0]
    print("hesitation fixture event:", ev)
    assert ev["cell"] == 6
    assert ev["strongCell"] == 16
    assert ev["type"] == "hesitation"
    assert ev["score"] == 3


# ---------------------------------------------------------------------------
# (d) Corpus norms
# ---------------------------------------------------------------------------
_NORMS_CACHE = {}


def _get_norms():
    """Cached corpus norms so pytest (which collects/runs each test_* function
    independently, with no argument passing between them) and the standalone
    __main__ runner both only compute this once."""
    if "norms" not in _NORMS_CACHE:
        sections = load_corpus_sections()
        _NORMS_CACHE["norms"] = rhythm_norms(sections)
    return _NORMS_CACHE["norms"]


def test_corpus_norms():
    norms = _get_norms()
    print_norms(norms)
    h = norms["histogram16"]
    assert norms["nSections"] > 0
    assert sum(h["counts"]) == h["nOnsets"]
    assert h["nOnsets"] > 0
    assert norms["lhlPerBar"]["n"] == norms["nSections"] or \
        norms["lhlPerBar"]["n"] <= norms["nSections"]
    assert norms["wnbdPerNote"]["mean"] > 0
    # every template rate ships its evidence count
    for name, t in norms["templates"].items():
        assert t["nBars"] == norms["templates"][name]["nBars"]
        assert 0.0 <= t["rate"] <= 1.0
    sw = norms["swing"]
    assert sw["nSwung"] <= sw["nSections"]


# ---------------------------------------------------------------------------
# (e) Riff deviation
# ---------------------------------------------------------------------------
def test_track_v8_deviation():
    norms = _get_norms()
    from riff_lift import lift_midi_file
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    midi_path = os.path.join(root, "data", "track_v8.mid")
    records, meta = lift_midi_file(midi_path)
    ts = meta["meter"]
    dev = rhythm_deviation(records, norms, ts=ts)
    print_deviation(dev, label="track_v8.mid")
    assert dev["lhl"]["riffBars"] > 0
    assert dev["wnbd"]["riffOnsets"] > 0
    for c in dev["histogram"]["cells"]:
        assert isinstance(c["flagged"], bool)


def main():
    tests_no_arg = [
        test_lhl_weight_tree,
        test_lhl_worked_examples,
        test_template_match_tresillo_vs_four_on_floor,
        test_template_cross_similarities_below_threshold,
        test_anticipation_typing,
        test_hesitation_typing,
    ]
    for t in tests_no_arg:
        print("=" * 78)
        print(t.__name__)
        print("=" * 78)
        t()
        print()

    print("=" * 78)
    print("test_corpus_norms")
    print("=" * 78)
    test_corpus_norms()
    print()

    print("=" * 78)
    print("test_track_v8_deviation")
    print("=" * 78)
    test_track_v8_deviation()

    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    sys.exit(main())
