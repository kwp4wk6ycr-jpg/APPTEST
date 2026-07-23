#!/usr/bin/env python3
"""
tests/test_nct_classify.py -- acceptance gate for scripts/nct_classify.py.

Hand-built aligned records (the pinned schema from
reports/theory_analysis_design.md) covering one textbook instance of EVERY
NCT type, chord tones of several factors, the neighbor-vs-appoggiatura
ambiguity case, a 9th-chord extension case, and a borrowed-chord case.
Every label is asserted individually; treatment_profile() is demonstrated
with its real numbers.

All fixtures are in C major (scale='major'), 4/4.  Pitches are given as
scale degrees: C=1, D=2, E=3, F=4, G=5, A=6, B=7; Eb = sd 3 inflection -1.
Phrases are separated by >= 1 beat of silence (the module's documented
phrase-gap default).

Run: python3 tests/test_nct_classify.py       (also collectable by pytest)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
from nct_classify import classify, treatment_profile, accent_name


def rec(sd, bar, beat, dur, chord, inflection=0, octave=0, is_rest=False):
    """Build one pinned-schema aligned record.  `chord` is
    (chordRootSd, chordType) or (chordRootSd, chordType, chordBorrowed) or
    None for no sounding chord.  isChordTone/chordFactor start null -- this
    module fills them."""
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


I = (1, 5)            # C major triad {C E G}
IV = (4, 5)           # F major triad {F A C}
V = (5, 5)            # G major triad {G B D}
V7 = (5, 7)           # G7 {G B D F}
I9 = (1, 9)           # C9 (diatonic stack) {C E G B D}
i_min = (1, 5, "minor")   # minor-borrowed i {C Eb G}


def build_fixture():
    """One phrase per figure (>= 1 beat gap between figures)."""
    r = []
    # A) PASSING (bar 0, I): C -> D -> E, D approached and left by step, same
    #    direction.
    r += [rec(1, 0, 0, 1, I), rec(2, 0, 1, 1, I), rec(3, 0, 2, 1, I)]
    # B) NEIGHBOR (bar 1, I): E -> F -> E, step up then step back down.
    r += [rec(3, 1, 0, 1, I), rec(4, 1, 1, 1, I), rec(3, 1, 2, 1, I)]
    # C) APPOGGIATURA (bar 2, I): E -> A -> G.  A is a +5 leap from E, NCT
    #    over I, on beat 1 (strong) resolving down by step to G on beat 1.5
    #    (offbeat) => accented relative to its resolution.
    r += [rec(3, 2, 0, 1, I), rec(6, 2, 1, 0.5, I), rec(5, 2, 1.5, 1.5, I)]
    # D) ESCAPE (bar 3, I): E -> F -> C.  F approached by step up, left by
    #    leap down (opposite direction).
    r += [rec(3, 3, 0, 1, I), rec(4, 3, 1, 1, I), rec(1, 3, 2, 1, I)]
    # E) ANTICIPATION (bar 4): D over V (chord tone, 5th of G), then C over V
    #    (NCT) repeated as C over I (chord tone) -- the C sounds the next
    #    chord's root early.
    r += [rec(2, 4, 0, 1, V), rec(1, 4, 1, 1, V), rec(1, 4, 2, 1, I)]
    # F) SUSPENSION (bar 5): F held from IV (where it was the root) over I,
    #    resolving DOWN by step to E (the classic 4-3 suspension).
    r += [rec(4, 5, 0, 2, IV), rec(4, 5, 2, 1, I), rec(3, 5, 3, 1, I)]
    # G) RETARDATION (bar 6, beats 1-3): B held from V (where it was the 3rd)
    #    over I, resolving UP by step to C (octave 1 so B -> C is +1).
    r += [rec(7, 6, 1, 1, V), rec(7, 6, 2, 1, I), rec(1, 6, 3, 1, I, octave=1)]
    # H) PEDAL (bar 7, beats 1-3): G over I (chord tone), same G over IV
    #    (NCT), same G over I again (chord tone) -- chord tone before and
    #    after but not during.
    r += [rec(5, 7, 1, 1, I), rec(5, 7, 2, 1, IV), rec(5, 7, 3, 1, I)]
    # I) UNRESOLVED, left by leap (bar 8, beats 1-3, I): C -> D -> G.  D is
    #    approached by step but left by a +5 leap in the SAME direction --
    #    not passing/neighbor/escape/anticipation, tension never discharged.
    r += [rec(1, 8, 1, 1, I), rec(2, 8, 2, 1, I), rec(5, 8, 3, 1, I)]
    # J) UNRESOLVED, phrase-final (bar 9, beats 1-3, V7): F (7th of V7,
    #    chord-tone factor coverage) -> G (root) -> A, an NCT that is the
    #    last note of its phrase.
    r += [rec(4, 9, 1, 1, V7), rec(5, 9, 2, 1, V7), rec(6, 9, 3, 2, V7)]
    # K) NOCHORD (bar 10, beat 2): C with no sounding chord.
    r += [rec(1, 10, 2, 1, None)]
    # L) 9TH CHORD (bar 11): D over C9 must be a CHORD TONE, factor '9th'.
    r += [rec(2, 11, 0, 1, I9)]
    # M) BORROWED CHORD (bar 12): Eb (sd 3, inflection -1) over the
    #    minor-borrowed i chord in C major => chord tone, factor '3rd'.
    r += [rec(3, 12, 0, 1, i_min, inflection=-1)]
    # N) AMBIGUITY (bars 13-14, I): E (bar 13 beat 3) -> F (bar 14 DOWNBEAT)
    #    -> E.  F is an accented dissonance some textbooks would call an
    #    appoggiatura, but it is approached AND left by step (returning) --
    #    the documented decision order tests approach interval before accent,
    #    so it must deterministically classify as 'neighbor'.
    r += [rec(3, 13, 3, 1, I), rec(4, 14, 0, 1, I), rec(3, 14, 1, 1, I)]
    return r


# Expected (index -> (isChordTone, chordFactor, nctType)), same order as
# build_fixture() appends.
EXPECTED = [
    # A: passing
    (True, "root", None), (False, None, "passing"), (True, "3rd", None),
    # B: neighbor
    (True, "3rd", None), (False, None, "neighbor"), (True, "3rd", None),
    # C: appoggiatura
    (True, "3rd", None), (False, None, "appoggiatura"), (True, "5th", None),
    # D: escape
    (True, "3rd", None), (False, None, "escape"), (True, "root", None),
    # E: anticipation
    (True, "5th", None), (False, None, "anticipation"), (True, "root", None),
    # F: suspension
    (True, "root", None), (False, None, "suspension"), (True, "3rd", None),
    # G: retardation
    (True, "3rd", None), (False, None, "retardation"), (True, "root", None),
    # H: pedal
    (True, "5th", None), (False, None, "pedal"), (True, "5th", None),
    # I: unresolved (left by leap)
    (True, "root", None), (False, None, "unresolved"), (True, "5th", None),
    # J: unresolved (phrase-final) + 7th factor coverage
    (True, "7th", None), (True, "root", None), (False, None, "unresolved"),
    # K: nochord
    (None, None, "nochord"),
    # L: 9th chord -- D over C9 is a chord tone
    (True, "9th", None),
    # M: borrowed -- Eb over minor-borrowed i is the 3rd
    (True, "3rd", None),
    # N: ambiguity -- accented neighbor stays neighbor
    (True, "3rd", None), (False, None, "neighbor"), (True, "3rd", None),
]

FIGURE_OF = (["A.passing"] * 3 + ["B.neighbor"] * 3 + ["C.appoggiatura"] * 3
             + ["D.escape"] * 3 + ["E.anticipation"] * 3
             + ["F.suspension"] * 3 + ["G.retardation"] * 3
             + ["H.pedal"] * 3 + ["I.unresolved-leap"] * 3
             + ["J.unresolved-final"] * 3 + ["K.nochord"]
             + ["L.ninth-chord"] + ["M.borrowed"] + ["N.ambiguity"] * 3)

SD_NAME = {1: "C", 2: "D", 3: "E", 4: "F", 5: "G", 6: "A", 7: "B"}


def note_name(r):
    base = SD_NAME[r["sd"]]
    if r["inflection"] == -1:
        base += "b"
    elif r["inflection"] == 1:
        base += "#"
    return base


def test_all_labels():
    records = build_fixture()
    got = classify(records, meter=(4, 4), scale="major")
    assert len(got) == len(EXPECTED)
    print(f"{'#':>2} {'fig':<19}{'note':<5}{'bar':>3} {'beat':>4}  "
          f"{'accent':<9}{'isCT':<6}{'factor':<7}{'nctType':<13}ok")
    failures = 0
    for idx, (r, exp) in enumerate(zip(got, EXPECTED)):
        exp_ct, exp_factor, exp_nct = exp
        triple = (r["isChordTone"], r["chordFactor"], r["nctType"])
        ok = triple == exp
        failures += (not ok)
        print(f"{idx:>2} {FIGURE_OF[idx]:<19}{note_name(r):<5}"
              f"{r['bar']:>3} {r['beatInBar']:>4}  "
              f"{accent_name(r['beatInBar']):<9}"
              f"{str(r['isChordTone']):<6}{str(r['chordFactor']):<7}"
              f"{str(r['nctType']):<13}"
              f"{'PASS' if ok else 'FAIL expected ' + str(exp)}")
        assert r["isChordTone"] == exp_ct, (idx, FIGURE_OF[idx], triple, exp)
        assert r["chordFactor"] == exp_factor, (idx, FIGURE_OF[idx], triple, exp)
        assert r["nctType"] == exp_nct, (idx, FIGURE_OF[idx], triple, exp)
    # inputs must not be mutated
    assert all(r["isChordTone"] is None and r["chordFactor"] is None
               for r in records), "classify() must not mutate its input"
    assert failures == 0
    print(f"\nall {len(got)} labels correct "
          f"(every NCT type + factors root/3rd/5th/7th/9th covered)")


def test_ambiguity_determinism():
    """The accented step-approached dissonance (figure N) must classify as
    'neighbor' on every run and regardless of record ordering (classify sorts
    internally by onset)."""
    records = build_fixture()
    for trial in range(3):
        shuffled = list(records)
        if trial == 1:
            shuffled = shuffled[::-1]
        elif trial == 2:
            shuffled = shuffled[18:] + shuffled[:18]
        got = classify(shuffled, meter=(4, 4), scale="major")
        amb = [r for r in got if r["bar"] == 14 and r["beatInBar"] == 0]
        assert len(amb) == 1 and amb[0]["nctType"] == "neighbor", (trial, amb)
    print("ambiguity case: accented downbeat F between two Es over I -> "
          "'neighbor' in all 3 orderings (approach interval outranks accent; "
          "documented decision order, rule 4 before rule 5)")


def test_treatment_profile():
    got = classify(build_fixture(), meter=(4, 4), scale="major")
    prof = treatment_profile(got)
    print("\ntreatment_profile on the full fixture set:")
    for k, v in prof.items():
        print(f"  {k}: {v}")
    # 24 chord tones, 11 NCTs, 1 nochord (excluded), 36 records total.
    assert prof["nNotes"] == 35
    assert prof["nChordTones"] == 24
    assert prof["nNCTs"] == 11
    assert prof["nNoChord"] == 1
    assert abs(prof["chordToneRate"] - 24 / 35) < 1e-12
    assert prof["nctTypeHistogram"] == {
        "passing": 1, "neighbor": 2, "appoggiatura": 1, "escape": 1,
        "anticipation": 1, "suspension": 1, "retardation": 1, "pedal": 1,
        "unresolved": 2,
    }
    # 9 of 11 NCTs discharge their tension (everything but the 2 unresolved).
    assert abs(prof["resolutionRate"] - 9 / 11) < 1e-12
    # Metrical placement: figure N's neighbor sits on a downbeat; the other
    # 10 NCTs sit on non-downbeat integer beats; none off-grid.
    assert prof["nctByMetricalPosition"] == {
        "downbeat": 1, "strong": 10, "offbeat": 0}
    print("profile numbers verified: chordToneRate 24/35 = "
          f"{24 / 35:.4f}, resolutionRate 9/11 = {9 / 11:.4f}")


def main():
    print("=" * 78)
    print("test_all_labels")
    print("=" * 78)
    test_all_labels()
    print()
    print("=" * 78)
    print("test_ambiguity_determinism")
    print("=" * 78)
    test_ambiguity_determinism()
    print()
    print("=" * 78)
    print("test_treatment_profile")
    print("=" * 78)
    test_treatment_profile()
    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    main()
