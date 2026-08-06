#!/usr/bin/env python3
"""
tests/test_listen_ab.py -- acceptance gate for scripts/listen_ab.py (Phase 6.3).

The blind A/B is the only gate in this project that does not depend on a metric,
which means it is also the only one whose failure mode is silent: a test that
measures rendering instead of music still produces a number, and the number
looks like evidence. Every test here is about that.

WHAT WENT WRONG WHILE BUILDING IT, AND IS NOW GUARDED
=====================================================
Three tells were measured in the first build, each of which would have let a
listener score 6/6 without hearing anything:

  1. THE INSTRUMENTS. The corpus ships melody=53 (voice) + chords=0 (piano) +
     bass; compose.render() ships melody=80 (synth lead) + chords=48 (strings)
     and no bass. Different patches, one second, done.
  2. THE MISSING HARMONY. compose.render() selects each section's notes by
     ABSOLUTE bar, and search._hook_records() returns SECTION-LOCAL ones, so the
     chord voicer looked in the wrong bars and 1 of 6 generated clips came out
     melody-only -- no harmony at all against a real song.
  3. THE FILE SIZES. A 14-bar chorus at 122 BPM is 27.5 s against a corpus clip
     trimmed to 30, and that survived into the audio: 3 of 6 generated files were
     210-306 KB while every real one was 356-373 KB, with no overlap. Sorting the
     directory by size beat listening.
"""
import ast
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)

import listen_ab as AB                      # noqa: E402
from midi_helpers import add_track, make_pm  # noqa: E402


# ---------------------------------------------------------------------------
# 1. THE RENDERING MUST CARRY NO INFORMATION
# ---------------------------------------------------------------------------
def _two_sided_inputs():
    """One PrettyMIDI shaped like the corpus, one like compose.render()."""
    corpus = make_pm()
    add_track(corpus, "bass", [(40, 0.0, 1.0, 80)], program=33)
    add_track(corpus, "chords", [(60, 0.0, 1.0, 70)], program=0)
    add_track(corpus, "melody", [(72, 0.0, 0.5, 100), (74, 0.5, 0.5, 100)],
              program=53)
    gen = make_pm()
    add_track(gen, "melody", [(72, 0.0, 0.5, 92), (74, 0.5, 0.5, 92)], program=80)
    add_track(gen, "chords", [(60, 0.0, 1.0, 64)], program=48)
    return corpus, gen


def test_normalise_erases_every_rendering_difference():
    """Programs, velocities and track inventory must be identical afterwards.

    Mutation-checked: dropping the program override from normalise() turns this
    red, and it is the exact defect that shipped in the first build.
    """
    corpus, gen = _two_sided_inputs()
    a, b = AB.normalise(corpus), AB.normalise(gen)

    def fingerprint(pm):
        return (
            tuple(sorted(i.program for i in pm.instruments)),
            tuple(sorted(i.name for i in pm.instruments)),
            tuple(sorted({n.velocity for i in pm.instruments for n in i.notes})),
        )

    assert fingerprint(a) == fingerprint(b), (
        "the two sides are still distinguishable by rendering alone; a blind "
        "A/B built on this measures General MIDI program numbers")
    assert fingerprint(a)[0] == (AB.CHORD_PROGRAM, AB.MELODY_PROGRAM)


def test_the_bass_is_dropped_from_both_sides():
    """The generator writes no bass, so the corpus side must not keep one.

    This is a stated cost, not an oversight: it removes information a listener
    could legitimately have used, in exchange for removing a tell the corpus
    would otherwise get for free.
    """
    corpus, _gen = _two_sided_inputs()
    assert any(i.name == "bass" for i in corpus.instruments), "premise"
    out = AB.normalise(corpus)
    assert not any(i.name == "bass" for i in out.instruments)
    assert {i.name for i in out.instruments} == set(AB.KEEP_TRACKS)


def test_trim_equalises_length_exactly():
    """Within a pair the two clips must be the same length, or file size is the
    answer. Measured before this existed: 3 of 6 generated clips were 210-306 KB
    against 356-373 KB for every real one, with no overlap at all."""
    corpus, gen = _two_sided_inputs()
    a, b = AB.normalise(corpus), AB.normalise(gen)
    span = min(a.get_end_time(), b.get_end_time())
    a, b = AB._trim(a, span), AB._trim(b, span)
    assert a.get_end_time() == pytest.approx(b.get_end_time())
    assert a.get_end_time() <= span + 1e-9


# ---------------------------------------------------------------------------
# 2. THE STATISTIC
# ---------------------------------------------------------------------------
def test_binomial_p_is_exact():
    """6 of 6 by guessing is 1/64. The sheet quotes this number, so it has to be
    the real one and not an approximation."""
    assert AB.binomial_p(6, 6) == pytest.approx(1.0 / 64.0)
    assert AB.binomial_p(0, 6) == pytest.approx(1.0)
    assert AB.binomial_p(3, 6) > 0.5, "3/6 is what a coin does"
    for n in (4, 6, 8):
        assert AB.binomial_p(0, n) == pytest.approx(1.0)
        assert AB.binomial_p(n, n) == pytest.approx(0.5 ** n)


def test_three_of_six_is_not_evidence_of_parity():
    """The result the project most wants is the one it is least entitled to
    claim at n=6, so the reporting must not claim it."""
    s = {"n": 6, "correct": 3, "accuracy": 0.5, "p": AB.binomial_p(3, 6),
         "detail": []}
    text = AB.report_score(s)
    assert "NOT as parity" in text
    assert s["p"] > 0.05


# ---------------------------------------------------------------------------
# 3. NO HAND-AUTHORING
# ---------------------------------------------------------------------------
def test_no_hardcoded_note_tables():
    """test_compose.py's guard, which does not follow into new modules."""
    src = open(os.path.join(HERE, "..", "scripts", "listen_ab.py")).read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.List, ast.Tuple)):
            continue
        nums = sum(1 for e in ast.walk(node)
                   if isinstance(e, ast.Constant)
                   and isinstance(e.value, (int, float)))
        assert nums < 8, f"listen_ab.py line {node.lineno}: literal note table"


# ---------------------------------------------------------------------------
# 4. THE FOURTH TELL: ABSOLUTE REGISTER
# ---------------------------------------------------------------------------
# compose.render() pins every generated song's tonic to MIDI 60 and the melody
# window is tonic-relative, so generated melody cannot leave 50..67. The corpus
# is in its original keys. Measured on the round-2 kit: melody-top, chord-top
# and chord-bottom each separated the two sides with NO overlap over six pairs,
# so "pick the higher one" scored 6/6 without hearing anything.
def _clip(median_pitch, chord_top=None, name="melody"):
    """A one-track (or two-track) clip whose melody median is `median_pitch`."""
    pm = make_pm()
    add_track(pm, name, [(median_pitch - 2, 0.0, 0.5), (median_pitch, 0.5, 0.5),
                         (median_pitch + 3, 1.0, 0.5)], program=53)
    if chord_top is not None:
        add_track(pm, "chords", [(chord_top - 7, 0.0, 1.0), (chord_top, 0.0, 1.0)],
                  program=0)
    return pm


def _melody_pitches(pm):
    inst = next(i for i in pm.instruments if i.name.startswith("melody"))
    return sorted(n.pitch for n in inst.notes)


def _chord_pitches(pm):
    inst = next(i for i in pm.instruments if i.name.startswith("chords"))
    return sorted(n.pitch for n in inst.notes)


def test_median_helper_picks_the_upper_middle_and_sorts_first():
    """_median() is unguarded but load-bearing: transpose_to_median() uses it
    to compute the semitone shift that removes the register tell (DECISIONS.md
    Section 13.6). MEASURED: changing '// 2' to '// 3' in _median left all 23
    tests in this file green while a direct probe showed _median([1,2,3,4,5,6])
    silently changing from 4 to 3 -- so every clip in a listening kit would be
    transposed by a different, wrong delta with no test noticing.

    Even-length input picks the UPPER-middle element (this implementation's
    behaviour, not "the" median): [1,2,3,4,5,6] -> 4, not 3 or 3.5.
    Odd-length input picks the exact middle. Unsorted input must still work,
    proving the helper sorts rather than assuming sorted order.
    """
    assert AB._median([1, 2, 3, 4, 5, 6]) == 4
    assert AB._median([5, 3, 1]) == 3
    assert AB._median([6, 2, 4, 1, 5, 3]) == 4


def test_transposition_lands_both_sides_on_the_same_melody_median():
    """The whole point: after this, median register carries no information."""
    real, gen = _clip(69), _clip(60)
    r = AB.transpose_to_median(real)
    g = AB.transpose_to_median(gen)
    rp, gp = _melody_pitches(r), _melody_pitches(g)
    assert rp[len(rp) // 2] == gp[len(gp) // 2] == AB.NORMALISE_MEDIAN_PITCH


def test_transposition_is_semitone_exact_not_octave_quantised():
    """Measured on the round-2 kit: quantising the shift to whole octaves leaves
    chord-top separating the two sides perfectly, because the generated voicing
    sits at a fixed offset from a fixed tonic. A 7-semitone correction must be
    applied as 7, not rounded to 12 or 0."""
    out = AB.transpose_to_median(_clip(AB.NORMALISE_MEDIAN_PITCH - 7))
    p = _melody_pitches(out)
    assert p[len(p) // 2] == AB.NORMALISE_MEDIAN_PITCH


def test_transposition_moves_chords_by_the_melody_delta():
    """One delta for every track. Centring the chords independently would
    flatten the melody-against-harmony relationship, which is the musical
    content the listener is being asked to judge -- it would erase the
    difference under test rather than the key."""
    before = _clip(55, chord_top=60)
    gap = _chord_pitches(before)[-1] - _melody_pitches(before)[len(_melody_pitches(before)) // 2]
    after = AB.transpose_to_median(before)
    mp = _melody_pitches(after)
    assert _chord_pitches(after)[-1] - mp[len(mp) // 2] == gap


def test_transposition_uses_the_even_length_median_not_a_neighbour():
    """Consequence test for _median(): an even-count melody exercises the
    upper-middle-element rule directly, rather than through _clip()'s 3-note
    (odd-length) helper where '// 2' and '// 3' happen to agree. Six sorted
    pitches [55,57,59,60,62,64] have upper-middle 60 under '// 2'; the
    '// 3' mutation would pick index 2 (59) instead, landing the clip a
    whole tone away from NORMALISE_MEDIAN_PITCH.
    """
    pm = make_pm()
    add_track(pm, "melody",
              [(55, 0.0, 0.5), (57, 0.5, 0.5), (59, 1.0, 0.5),
               (60, 1.5, 0.5), (62, 2.0, 0.5), (64, 2.5, 0.5)],
              program=53)
    out = AB.transpose_to_median(pm)
    mp = _melody_pitches(out)
    assert mp[len(mp) // 2] == AB.NORMALISE_MEDIAN_PITCH


def test_transposition_leaves_a_clip_with_no_melody_alone():
    pm = make_pm()
    add_track(pm, "chords", [(48, 0.0, 1.0)], program=0)
    assert _chord_pitches(AB.transpose_to_median(pm)) == [48]


# ---------------------------------------------------------------------------
# 5. THE AUDIT THAT SHOULD HAVE CAUGHT ALL FOUR
# ---------------------------------------------------------------------------
def _pairs_from(reals, gens, tmpdir):
    out = []
    for i, (r, g) in enumerate(zip(reals, gens), 1):
        pa = os.path.join(str(tmpdir), f"p{i}_A.mid")
        pb = os.path.join(str(tmpdir), f"p{i}_B.mid")
        r.write(pa)
        g.write(pb)
        out.append({"pair": i, "real": "A", "A": pa, "B": pb})
    return out


def test_surface_stats_sees_chord_onset_spacing_not_just_the_count():
    """chord_onsets is a COUNT and is blind to spacing. Measured on the round-3
    kit: 17 statistics reported it clean and a listener found the tell in one
    pass anyway ("no harmonic rhythm") -- four of six generated clips had
    exactly one distinct chord inter-onset interval, a chord attack on every
    downbeat and nowhere else. Two clips with the same number of chord onsets
    but different spacing must give the same chord_onsets (the premise: the
    old statistic cannot tell them apart) and different chord_ioi_* values."""
    even = make_pm()
    add_track(even, "melody", [(60, 0.0, 0.5), (62, 1.0, 0.5)], program=53)
    add_track(even, "chords",
              [(48, 0.0, 1.0), (48, 1.0, 1.0), (48, 2.0, 1.0), (48, 3.0, 1.0)],
              program=0)

    uneven = make_pm()
    add_track(uneven, "melody", [(60, 0.0, 0.5), (62, 1.0, 0.5)], program=53)
    add_track(uneven, "chords",
              [(48, 0.0, 0.5), (48, 0.5, 1.5), (48, 2.0, 1.0), (48, 3.0, 1.0)],
              program=0)

    se, su = AB.surface_stats(even), AB.surface_stats(uneven)

    assert se["chord_onsets"] == su["chord_onsets"] == 4, (
        "premise: the old statistic cannot tell evenly- and unevenly-spaced "
        "onsets apart, and the test is worthless without checking that")
    assert se["chord_ioi_distinct"] == 1
    assert su["chord_ioi_distinct"] > 1
    assert se["chord_ioi_spread_s"] == 0.0
    assert su["chord_ioi_spread_s"] > 0.0


def test_tell_audit_finds_a_planted_free_answer(tmpdir):
    """Register separation with no overlap is exactly the round-2 tell."""
    pairs = _pairs_from([_clip(p) for p in (69, 70, 71, 72)],
                        [_clip(p) for p in (60, 60, 61, 60)], tmpdir)
    a = AB.tell_audit(pairs)
    flagged = {r["stat"] for r in a["perfect"]}
    assert "melody_median" in flagged
    assert "melody_high" in flagged


def test_tell_audit_does_not_report_a_constant_as_a_discriminator(tmpdir):
    """TIES ARE NOT HITS. Scoring the sign test as max(up, n - up) calls a
    column of identical values a perfect discriminator, which is backwards: a
    constant carries no information. The first version of this audit did that
    and made the register fix look like it had introduced a new tell."""
    pairs = _pairs_from([_clip(64) for _ in range(6)],
                        [_clip(64) for _ in range(6)], tmpdir)
    a = AB.tell_audit(pairs)
    assert a["perfect"] == []
    assert a["sign"] == []
    assert "not the same as" in AB.report_audit(a)


def test_tell_audit_is_silent_on_the_normalised_kit_register(tmpdir):
    """After transpose_to_median the planted register tell is gone -- and the
    audit must agree, or it is not measuring what it claims to."""
    reals = [AB.transpose_to_median(_clip(p)) for p in (69, 70, 71, 72)]
    gens = [AB.transpose_to_median(_clip(p)) for p in (60, 60, 61, 60)]
    a = AB.tell_audit(_pairs_from(reals, gens, tmpdir))
    assert {r["stat"] for r in a["perfect"]} == set()


# ---------------------------------------------------------------------------
# 6. RECOGNITION: --obscure MOVES BOTH SIDES
# ---------------------------------------------------------------------------
def test_obscure_avoids_every_chorus_label_including_compounds(monkeypatch):
    """Hooktheory labels include compounds like 'Pre-Chorus-and-Chorus' and
    'Chorus-Lead-Out', which a prefix test lets through -- and both carry the
    hook. The compound here is also the LONGEST section, so a prefix test does
    not merely permit it, it selects it."""
    secs = [("Verse", 0.0, 8.0, 20), ("Chorus", 8.0, 24.0, 40),
            ("Pre-Chorus-and-Chorus", 24.0, 60.0, 80)]
    monkeypatch.setattr(AB.ear_check, "sections_of", lambda slug: secs)
    assert AB._corpus_section("x", obscure=True)[0] == "Verse"
    assert AB._corpus_section("x", obscure=False)[0] == "Chorus"


def test_obscure_accepts_a_bare_pre_chorus_only_as_a_second_choice(monkeypatch):
    """Measured: 29 of 30 corpus songs have a section with no 'chorus' in the
    label at all, and tate-mcrae__exes has only Pre-Chorus / Chorus /
    Chorus-Lead-Out. A bare Pre-Chorus is distinct material and a fair fallback;
    the compounds are not, and must stay excluded even when nothing else is
    left."""
    monkeypatch.setattr(AB.ear_check, "sections_of", lambda slug: [
        ("Pre-Chorus", 0.0, 16.0, 55), ("Chorus", 16.0, 31.0, 61),
        ("Chorus-Lead-Out", 31.0, 40.0, 20)])
    assert AB._corpus_section("x", obscure=True)[0] == "Pre-Chorus"
    monkeypatch.setattr(AB.ear_check, "sections_of", lambda slug: [
        ("Chorus", 0.0, 16.0, 61), ("Pre-Chorus-and-Chorus", 16.0, 40.0, 80)])
    assert AB._corpus_section("x", obscure=True) is None, (
        "a compound carrying the chorus is never an obscure section")


def test_every_corpus_song_yields_an_obscure_section():
    """If this ever fails the pool has shrunk, not the code broken -- build()
    would take the next song, but the fact is worth knowing."""
    missing = [s for s in AB.corpus_slugs()
               if AB._corpus_section(s, obscure=True) is None]
    assert missing == [], missing


def test_obscure_picks_a_non_hook_section_on_the_generated_side():
    """Both sides move together. A generated chorus against a real verse would
    replace the recognition tell with a structural one."""
    info = {"sections": [
        {"materialId": "chorus", "variant": 0, "literal": True, "bars": 8,
         "startBar": 8, "index": 1},
        {"materialId": "chorus", "variant": 1, "literal": True, "bars": 8,
         "startBar": 24, "index": 3},
        {"materialId": "verse", "variant": 0, "literal": False, "bars": 8,
         "startBar": 0, "index": 0}]}
    recs = [{"bar": b, "beat": 1.0, "sd": 1, "inflection": "", "octave": 0}
            for b in range(32)]
    _r, hook = AB._hook_section(recs, info, obscure=False)
    _r, other = AB._hook_section(recs, info, obscure=True)
    assert hook["materialId"] == "chorus"
    assert other["materialId"] == "verse"


def test_obscure_falls_back_to_the_hook_rather_than_dropping_the_pair():
    """A form with one material group has no non-hook section to offer."""
    info = {"sections": [{"materialId": "only", "variant": 0, "literal": True,
                          "bars": 8, "startBar": 0, "index": 0}]}
    recs = [{"bar": b, "beat": 1.0, "sd": 1, "inflection": "", "octave": 0}
            for b in range(8)]
    _r, sec = AB._hook_section(recs, info, obscure=True)
    assert sec["materialId"] == "only"


def test_trim_drops_notes_it_clips_to_nothing():
    """A note starting just before the cut becomes a fragment. It is inaudible,
    so it is not part of what the listener hears -- but it IS part of every
    duration statistic over the clip, and melody_shortest_note_s is one of the
    tells tell_audit reports. Measured: an obscure-mode corpus clip came out
    with a shortest note of 0.0 s, which is not a fact about the song."""
    pm = make_pm()
    add_track(pm, "melody", [(60, 0.0, 1.0), (62, 1.99, 1.0)], program=53)
    out = AB._trim(pm, 2.0)
    durs = [n.end - n.start for n in out.instruments[0].notes]
    assert durs == [pytest.approx(1.0)], durs


def test_trim_keeps_a_note_at_the_corpus_floor_and_drops_one_below_it():
    """The threshold must not swallow legitimately short GENERATED notes -- the
    generator writes at WRITE_DURATION_FLOOR_S, and whatever tell that produces
    is a real finding (§13.7) that has to stay visible -- while still dropping
    fragments no side actually plays.

    THIS USED TO TEST THE AUDIBILITY FLOOR (0.06 s) AND THAT WAS THE BUG. The
    trim inherited hitmetrics' metric threshold, so a note clipped at the clip
    boundary could survive at 0.08 s: shorter than anything the generator writes
    and shorter than any of the 6582 corpus notes. It reached
    melody_shortest_note_s, one of the audited statistics, as a fact about
    neither side. Both halves are asserted here because keeping the short note
    and dropping the fragment are different failures."""
    pm = make_pm()
    keep = AB.melody_gen.WRITE_DURATION_FLOOR_S
    add_track(pm, "melody", [(60, 0.0, keep)], program=53)
    assert len(AB._trim(pm, 5.0).instruments[0].notes) == 1

    below = make_pm()
    add_track(below, "melody", [(60, 0.0, 1.0), (62, 1.92, 1.0)], program=53)
    durs = [n.end - n.start for n in AB._trim(below, 2.0).instruments[0].notes]
    assert durs == [pytest.approx(1.0)], (
        f"a 0.08 s boundary fragment survived: {durs} -- shorter than the "
        f"corpus floor {keep}, so it is not a fact about either side")


def test_separation_by_chance_is_the_exact_combinatorial_null():
    """Split 2n exchangeable values into two labelled groups of n: exactly 2 of
    the C(2n, n) splits separate perfectly. Hand-checked at n=1 (both splits
    separate, so 1.0) and n=3 (2/20)."""
    assert AB.separation_by_chance(1) == pytest.approx(1.0)
    assert AB.separation_by_chance(3) == pytest.approx(2.0 / 20.0)
    assert AB.separation_by_chance(6) == pytest.approx(2.0 / 924.0)
    for n in range(1, 12):
        assert AB.separation_by_chance(n) >= AB.separation_by_chance(n + 1)


def test_audit_report_states_its_own_null_and_flags_an_unauditable_kit(tmpdir):
    """A free answer is CHEAP at small n. An audit that reports one without its
    null becomes the thing it exists to prevent: a number that looks like
    evidence because nobody stated what chance would have produced."""
    pairs = _pairs_from([_clip(p) for p in (69, 70, 71)],
                        [_clip(p) for p in (60, 60, 61)], tmpdir)
    a = AB.tell_audit(pairs)
    assert a["checked"] > 0
    assert a["expectedFalseAlarms"] == pytest.approx(
        a["checked"] * AB.separation_by_chance(3))
    assert a["expectedFalseAlarms"] >= 1.0, "n=3 over ~17 stats is unauditable"
    assert "too few pairs to audit" in AB.report_audit(a)


def test_the_sheet_carries_the_audit_verdict(tmpdir):
    """The build prints the audit to whoever cuts the kit; the SHEET is what
    survives into the post-mortem, where every previous free answer was found.

    A 6/6 alongside a statistic that separates the sides means something
    different from a 6/6 alongside none, and if the sheet does not say which it
    was, the two are indistinguishable by the time anyone reads the score --
    which is exactly how rounds 1 and 2 came to be recorded as evidence and
    then retrospectively withdrawn (Section 13.6). Both branches are asserted:
    a planted tell must be NAMED, and a clean kit must not be described as
    proven clean.

    CALLED WITHOUT `audit=`, on purpose. sheet() computes it when it is not
    given, so a caller cannot produce a verdict-free sheet by forgetting the
    argument -- and this test would not notice if it could, since it would be
    passing one itself."""
    dirty = _pairs_from([_clip(p) for p in (69, 70, 71, 72)],
                        [_clip(p) for p in (60, 60, 61, 60)], tmpdir)
    text = open(AB.sheet(dirty, str(tmpdir))).read()
    assert "SEPARATE THE SIDES WITH NO OVERLAP" in text
    assert "melody_median" in text, "the sheet names no statistic"

    clean = _pairs_from([_clip(64) for _ in range(6)],
                        [_clip(64) for _ in range(6)], tmpdir)
    text = open(AB.sheet(clean, str(tmpdir))).read()
    assert "None separates the sides with no overlap" in text
    assert "not the" in text and "same as 'no tell exists'" in text, (
        "a clean audit must not read as proof the kit is clean")


def test_six_pairs_is_enough_for_the_audit_even_though_it_is_not_enough_to_pass(tmpdir):
    """The two sample-size questions are different and have different answers.
    Six pairs cannot establish indistinguishability (0.5**6 = 0.016 is the
    floor), but it makes a perfect separation cost 2/924, so the audit is
    meaningful at exactly the size the listening test already runs at."""
    pairs = _pairs_from([_clip(64) for _ in range(6)],
                        [_clip(64) for _ in range(6)], tmpdir)
    a = AB.tell_audit(pairs)
    assert a["expectedFalseAlarms"] < 1.0
    assert "too few pairs to audit" not in AB.report_audit(a)


def test_surface_stats_sees_the_melody_gap_and_the_voicing_spread():
    """The two round-4 tells the fixed audit missed and a sweep found.

    tell_audit reported the round-4 kit with 0 perfect separations. A 6-lens
    adversarial sweep then separated all 8 pairs with no overlap on two
    statistics it did not compute, and both reproduced on independent recompute:

      * chord_adj_spacing_mean -- real voicings are stacked thirds (adjacent
        gaps 3-4 semitones), the generator's DP scatters them 1-7. Transposition
        -invariant, so the register normalisation cannot hide it, and
        chord_high/low/spread cannot see it: a wide-but-low voicing and a close
        one can share both extremes.
      * melody_max_gap_s -- every generated clip drops the melody for 3+ seconds
        mid-clip while the chords keep sounding; no real clip is silent past
        1.83s. notes_per_s cannot see it: a clip can be sparse on average and
        never go quiet, or dense with one hole.

    Built two clips that share note count and pitch set but differ only in
    voicing spacing and in whether the melody has a hole, so each assertion
    isolates the statistic it names.
    """
    stacked = make_pm()
    add_track(stacked, "melody",
              [(60, i * 0.5, 0.5) for i in range(8)], program=53)
    # close-position triad: adjacent gaps 4 and 3 -> mean 3.5, two distinct sizes
    add_track(stacked, "chords",
              [(48, 0.0, 2.0), (52, 0.0, 2.0), (55, 0.0, 2.0)], program=0)
    scattered = make_pm()
    # same eight melody notes but with a 2.0s hole in the middle
    add_track(scattered, "melody",
              [(60, i * 0.5, 0.5) for i in range(4)]
              + [(60, 4.0 + i * 0.5, 0.5) for i in range(4)], program=53)
    # scattered voicing: adjacent gaps 1,3,5,7 -> mean 4.0, four distinct sizes
    add_track(scattered, "chords",
              [(48, 0.0, 2.0), (49, 0.0, 2.0), (52, 0.0, 2.0),
               (57, 0.0, 2.0), (64, 0.0, 2.0)], program=0)

    a, b = AB.surface_stats(stacked), AB.surface_stats(scattered)

    # distinct interval-size count is the spread-INDEPENDENT half: for one
    # voicing the mean gap is just (top-bottom)/(voices-1), so mean alone can be
    # matched by two very different voicings, but the number of distinct gap
    # sizes cannot -- stacked thirds use 3 and 4, a scattered voicing uses many.
    assert a["chord_adj_spacing_distinct"] == 2
    assert b["chord_adj_spacing_distinct"] == 4
    assert a["chord_adj_spacing_mean"] == pytest.approx(3.5)   # (4 + 3) / 2
    assert b["chord_adj_spacing_mean"] == pytest.approx(4.0)   # (1 + 3 + 5 + 7) / 4

    # the melody hole: same 8 notes, but one clip is silent 2.0s in the middle
    assert a["melody_max_gap_s"] < 0.1
    assert b["melody_max_gap_s"] == pytest.approx(2.0, abs=0.01)
    assert b["melody_sounding_frac"] < a["melody_sounding_frac"]
