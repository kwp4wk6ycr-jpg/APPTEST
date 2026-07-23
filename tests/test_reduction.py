#!/usr/bin/env python3
"""
tests/test_reduction.py -- acceptance gate for scripts/reduction.py (T8 of
the v9 theory-first analyzer; reports/theory_analysis_design.md section
3.C, Tier 3).

Covers, each verified with real printed numbers (not self-reported claims):

  a) Fixture A: an UNUSUAL structural leap (a Mixolydian b7 chord tone,
     landed as a legitimate 7th of an I7-borrowed-mixolydian chord) on a
     strong beat, decorated with NORMAL diatonic passing tones on offbeats
     -> the b7 note is in the skeleton, the passing tones are surface, and
     a hand-built 'b7 over I7' quirk tags 'structural'.
  b) Fixture B (the reverse): a NORMAL diatonic skeleton (root-3rd-5th on
     downbeat/strong beats) decorated with an UNUSUAL chromatic (#4)
     escape-type ornament on offbeats -> the #4 notes are surface, the
     skeleton is unaffected, and a hand-built '#4 usage' quirk tags
     'surface'.
  c) Reduction sanity on data/track_v8.mid: the first hook's skeleton
     keeps the strong-beat chord tones (5,3,1,5 -- see schema_mine.py's
     TRACK_V8_HOOK / HOOK_A degrees 5,5,3,6,1,5,6,6) and drops the
     offbeat/NCT ornaments (the repeated 5, the two 6's).
  d) Determinism: isSkeleton + structuralWeight identical across two
     independent lift+reduce runs of track_v8.
  e) Integration smoke: norm_model.deviation_profile on lifted track_v8,
     top entries fed through tag_quirks -- runs end to end, every entry
     gets a real (non-'unmatched') tag with >=1 evidence note.

Run: python3 tests/test_reduction.py       (also collectable by pytest)
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
from reduction import (  # noqa: E402
    REDUCTION_FRACTION, W_CHORD, W_DUR, W_METER, W_PHRASE,
    reduce, structural_weight, tag_quirks,
)
from nct_classify import classify  # noqa: E402
import norm_model as nm  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACK_V8 = os.path.join(ROOT, "data", "track_v8.mid")


def rec(sd, bar, beat, dur, chord, inflection=0, octave=4, is_rest=False):
    """Hand-built pinned-schema record (same helper shape as
    test_nct_classify.py's rec())."""
    root, ctype, borrowed = (None, None, None)
    if chord is not None:
        root, ctype = chord[0], chord[1]
        borrowed = chord[2] if len(chord) > 2 else None
    return {
        "sd": sd, "inflection": inflection, "pc": None, "octave": octave,
        "bar": bar, "beatInBar": beat, "durBeats": dur, "isRest": is_rest,
        "chordRootSd": root, "chordType": ctype, "chordInversion": 0,
        "chordBorrowed": borrowed, "chordApplied": None,
        "intervalAboveChordRoot": None,
        "isChordTone": None, "chordFactor": None,
    }


I = (1, 5)
I7_MIXO = (1, 7, "mixolydian")   # stacks thirds in Mixolydian -> b7 chord tone


# ---------------------------------------------------------------------------
# Weight/combination sanity
# ---------------------------------------------------------------------------
def test_weights_sum_to_one():
    total = W_METER + W_CHORD + W_DUR + W_PHRASE
    print(f"weights: meter={W_METER} chord={W_CHORD} dur={W_DUR} "
          f"phrase={W_PHRASE}  sum={total}")
    assert abs(total - 1.0) < 1e-9


# ---------------------------------------------------------------------------
# a) Fixture A -- unusual skeleton, normal surface -> 'structural'
# ---------------------------------------------------------------------------
def build_fixture_a():
    """root(downbeat, chord tone) -> normal passing NCT(offbeat)
    -> b7(strong beat, UNUSUAL but legitimate 7th chord tone of I7-mixo)
    -> normal passing NCT(offbeat) -> 5th(phrase-final, chord tone)."""
    return [
        rec(1, 0, 0.0, 1.0, I7_MIXO),
        rec(2, 0, 0.5, 0.5, I7_MIXO),
        rec(7, 0, 1.0, 1.0, I7_MIXO, inflection=-1),
        rec(6, 0, 2.0, 0.5, I7_MIXO),
        rec(5, 0, 3.0, 1.0, I7_MIXO),
    ]


def test_fixture_a_unusual_skeleton_tags_structural():
    recs = build_fixture_a()
    red = reduce(recs)
    weighted = red["weighted"]
    print("\nFIXTURE A weights:")
    for w in weighted:
        print(f"  sd={w['sd']:>2} infl={w.get('inflection'):+d} "
              f"beat={w['beatInBar']:>4.2f} chordFactor={w.get('chordFactor')} "
              f"nctType={w.get('nctType')} weight={w['structuralWeight']:.3f}")
    print("isSkeleton:", red["isSkeleton"])

    # The b7 (index 2) is a legitimate chord tone (7th of I7-mixolydian) on
    # a strong beat: it must be in the skeleton.
    assert red["isSkeleton"][2] is True
    # The two diatonic passing NCTs (indices 1, 3) are surface.
    assert red["isSkeleton"][1] is False
    assert red["isSkeleton"][3] is False
    # Root and 5th anchor the phrase: also skeleton.
    assert red["isSkeleton"][0] is True
    assert red["isSkeleton"][4] is True

    ctx = nm.record_context(recs[2], "major")
    cname = nm.chord_label(ctx)
    assert cname == "I7"
    quirk = {"kind": "sd_over_chord", "cell": f"b7 over {cname}",
             "riffCount": 1, "riffN": 5, "corpusCount": 0, "corpusN": 200}
    tagged = tag_quirks([quirk], recs, red, scale="major")[0]
    print("quirk tag:", tagged["structuralTag"],
          "evidence:", tagged["evidenceCount"])
    assert tagged["evidenceCount"] == 1
    assert tagged["structuralTag"] == "structural"


# ---------------------------------------------------------------------------
# b) Fixture B -- normal skeleton, unusual surface -> 'surface'
# ---------------------------------------------------------------------------
def build_fixture_b():
    """root(downbeat) -> #4 chromatic ornament(offbeat, NCT)
    -> 3rd(strong beat) -> #4 chromatic ornament again(offbeat, NCT)
    -> 5th(phrase-final): a plain diatonic root-3rd-5th skeleton decorated
    with an unusual raised-4th escape-type figure."""
    return [
        rec(1, 0, 0.0, 1.0, I),
        rec(4, 0, 0.5, 0.5, I, inflection=1),
        rec(3, 0, 1.0, 1.0, I),
        rec(4, 0, 2.5, 0.5, I, inflection=1),
        rec(5, 0, 3.0, 1.0, I),
    ]


def test_fixture_b_unusual_surface_tags_surface():
    recs = build_fixture_b()
    red = reduce(recs)
    weighted = red["weighted"]
    print("\nFIXTURE B weights:")
    for w in weighted:
        print(f"  sd={w['sd']:>2} infl={w.get('inflection'):+d} "
              f"beat={w['beatInBar']:>4.2f} chordFactor={w.get('chordFactor')} "
              f"nctType={w.get('nctType')} weight={w['structuralWeight']:.3f}")
    print("isSkeleton:", red["isSkeleton"])

    # The plain diatonic skeleton (root, 3rd, 5th) survives.
    assert red["isSkeleton"][0] is True
    assert red["isSkeleton"][2] is True
    assert red["isSkeleton"][4] is True
    # Both #4 ornaments are surface.
    assert red["isSkeleton"][1] is False
    assert red["isSkeleton"][3] is False

    quirk = {"kind": "modal_inflection", "cell": "#4 usage",
             "riffCount": 2, "riffN": 5, "corpusCount": 1, "corpusN": 500}
    tagged = tag_quirks([quirk], recs, red, scale="major")[0]
    print("quirk tag:", tagged["structuralTag"],
          "evidence:", tagged["evidenceCount"])
    assert tagged["evidenceCount"] == 2
    assert tagged["structuralTag"] == "surface"


# ---------------------------------------------------------------------------
# c)/d) track_v8 reduction sanity + determinism
# ---------------------------------------------------------------------------
def test_track_v8_hook_skeleton_and_determinism():
    from riff_lift import lift_midi_file

    records, meta = lift_midi_file(TRACK_V8)
    red = reduce(records, meter=meta["meter"], scale=meta["mode"])
    n = 8
    weighted = red["weighted"][:n]
    print(f"\nTRACK_V8 first {n} notes (hook head):")
    for i, w in enumerate(weighted):
        print(f"  i={i} sd={w['sd']} beat={w['beatInBar']:.2f} "
              f"chordFactor={w.get('chordFactor')} nctType={w.get('nctType')} "
              f"weight={w['structuralWeight']:.3f} "
              f"skeleton={red['isSkeleton'][i]}")

    skel_sd = [str(records[i]["sd"]) for i in range(n) if red["isSkeleton"][i]]
    print("skeleton scale degrees:", skel_sd)
    # HOOK_A/B degrees 5,5,3,6,1,5,6,6 (schema_mine.py TRACK_V8_HOOK):
    # indices 0,2,4,5 are the strong-beat chord-tone frame (5,3,1,5); the
    # repeated offbeat 5 (index 1) and the two 6's (indices 3,6 -- NCTs,
    # nctType 'unresolved') are ornaments.
    assert skel_sd == ["5", "3", "1", "5"]
    assert red["isSkeleton"][0] and red["isSkeleton"][2] \
        and red["isSkeleton"][4] and red["isSkeleton"][5]
    assert not red["isSkeleton"][1] and not red["isSkeleton"][3] \
        and not red["isSkeleton"][6]

    # Determinism: two independent lift+reduce runs agree exactly.
    records2, meta2 = lift_midi_file(TRACK_V8)
    red2 = reduce(records2, meter=meta2["meter"], scale=meta2["mode"])
    same_skel = red["isSkeleton"] == red2["isSkeleton"]
    same_weights = ([w["structuralWeight"] for w in red["weighted"]]
                    == [w["structuralWeight"] for w in red2["weighted"]])
    print(f"determinism: isSkeleton equal={same_skel} "
          f"structuralWeight equal={same_weights}")
    assert same_skel and same_weights


# ---------------------------------------------------------------------------
# e) Integration smoke: norm_model deviation_profile -> tag_quirks
# ---------------------------------------------------------------------------
def test_integration_deviation_profile_tag_quirks():
    from riff_lift import lift_midi_file

    norm = nm.load_norm()
    records, meta = lift_midi_file(TRACK_V8)
    classified = classify(records, meter=meta["meter"], scale=meta["mode"])
    devs = nm.deviation_profile(classified, norm, scale=meta["mode"])
    assert len(devs) > 0

    red = reduce(records, meter=meta["meter"], scale=meta["mode"])
    top = devs[:10]
    tagged = tag_quirks(top, records, red, scale=meta["mode"],
                        meter=meta["meter"])
    print("\nINTEGRATION: top deviations tagged structural/surface:")
    n_structural = n_surface = n_unmatched = 0
    for e, t in zip(top, tagged):
        print(f"  {nm.format_entry(e)}")
        print(f"      -> {t['structuralTag']} "
              f"(evidence notes: {t['evidenceCount']})")
        if t["structuralTag"] == "structural":
            n_structural += 1
        elif t["structuralTag"] == "surface":
            n_surface += 1
        else:
            n_unmatched += 1
    print(f"  totals: structural={n_structural} surface={n_surface} "
          f"unmatched={n_unmatched}")
    assert len(tagged) == len(top)
    # Every top entry (sd_over_chord and nct_treatment cells, all matchable
    # by the documented rules) must resolve to a real tag with evidence --
    # not silently 'unmatched'.
    assert n_unmatched == 0
    for t in tagged:
        assert t["evidenceCount"] >= 1
        assert t["structuralTag"] in ("structural", "surface")


def run_all():
    test_weights_sum_to_one()
    test_fixture_a_unusual_skeleton_tags_structural()
    test_fixture_b_unusual_surface_tags_surface()
    test_track_v8_hook_skeleton_and_determinism()
    test_integration_deviation_profile_tag_quirks()
    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    run_all()
