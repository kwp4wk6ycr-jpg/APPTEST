#!/usr/bin/env python3
"""
tests/test_melody_gen.py -- acceptance gate for scripts/melody_gen.py.

The generator makes two kinds of claim and they need two kinds of test.

CLAIM 1 -- "these five metrics are satisfied by CONSTRUCTION".  That is only
true if the generator's own arithmetic agrees with the shipped measurement.  So
the cross-implementation tests render generated rhythms to MIDI and assert
hitmetrics.py reproduces the generator's numbers to float tolerance.  If they
ever disagree, the construction claim is worthless and this file says so
loudly -- exactly the drift verify_app_parity.py catches between Python and JS,
one layer down.

CLAIM 2 -- "these are HARD filters".  A filter is only hard if no generated
note violates it, so those tests re-derive each rule from the finished records
rather than trusting the diagnostics.  The strongest of them re-runs
nct_classify.classify() on the generator's output and asserts every strong-beat
dissonance came back with a named resolution: the generator promises a
resolution, and the analyser is asked whether the promise was kept.
"""
import math
import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import hitmetrics  # noqa: E402
import melody_gen as MG  # noqa: E402
import nct_classify as NC  # noqa: E402
import targets  # noqa: E402
from nct_classify import (RESOLVED_NCT_TYPES, PHRASE_GAP_BEATS, accent_name,
                          classify)  # noqa: E402

BPM = 108
BARS = 8
SEEDS = list(range(1, 9))


@pytest.fixture(scope="module")
def model():
    return MG.load_model()


@pytest.fixture(scope="module")
def runs(model):
    """One generate() per seed, plus its hitmetrics measurement."""
    out = []
    for seed in SEEDS:
        records, info = MG.generate(n_bars=BARS, bpm=BPM, seed=seed,
                                    model=model, section=True)
        pm = MG.records_to_pretty_midi(records, BPM)
        metrics, mono = hitmetrics.melody_metrics(pm.instruments[0])
        metrics["syncopation_index"] = hitmetrics.syncopation_index(pm, mono)
        metrics["onset_density"] = len(mono) / pm.get_end_time()
        out.append((seed, records, info, metrics, mono))
    return out


# ---------------------------------------------------------------------------
# 0. The restated constants cannot rot.
# ---------------------------------------------------------------------------
def test_restated_constants_match_their_sources():
    """melody_gen copies four numbers out of hitmetrics/nct_classify so the
    rhythm sampler can run without pretty_midi. Copies rot; this is the
    tripwire."""
    assert MG.LHL_W16 == hitmetrics._LHL_W16
    assert MG.ARTICULATE_DURATION_FLOOR_S == hitmetrics.ARTICULATE_DURATION_FLOOR_S
    assert MG.STACCATO_LEGATO_RATIO == hitmetrics.STACCATO_LEGATO_RATIO
    assert MG.LEAP_MIN_SEMITONES == 5, "hitmetrics counts leaps at >= 5 semitones"
    assert MG.STEP_MAX_SEMITONES == NC.STEP_MAX_SEMITONES


def test_no_written_note_is_shorter_than_the_write_floor(runs):
    """DECISIONS.md Sec13.7: MG.WRITE_DURATION_FLOOR_S is the corpus-derived
    write floor (MEASURED: corpus p0 over 6582 QC melody notes = 0.09375 s),
    distinct from the metric's pass/fail threshold ARTICULATE_DURATION_FLOOR_S.
    Every written note's duration in seconds must clear it. Compared against
    the measured corpus value directly (not MG.WRITE_DURATION_FLOOR_S itself)
    so a regression that quietly lowers the constant cannot pass by trivially
    staying self-consistent."""
    CORPUS_P0_S = 0.09375  # MEASURED: corpus p0 over 6582 QC melody notes
    assert MG.WRITE_DURATION_FLOOR_S >= CORPUS_P0_S - 1e-9
    sec_per_beat = 60.0 / BPM
    for seed, records, _info, _metrics, _mono in runs:
        for rec in records:
            if rec["isRest"]:
                continue
            dur_s = rec["durBeats"] * sec_per_beat
            assert dur_s >= CORPUS_P0_S - 1e-9, (seed, dur_s)


# ---------------------------------------------------------------------------
# 1. Cross-implementation: the generator's arithmetic vs the shipped metrics.
# ---------------------------------------------------------------------------
def test_lhl_index_agrees_with_hitmetrics(runs):
    """The whole rhythm-first argument rests on this. lhl_index() scores grid
    cells; hitmetrics.syncopation_index() scores quantised SECONDS. They must
    land on the same number or 'in band by construction' means nothing."""
    for seed, _records, info, metrics, _mono in runs:
        mine = MG.lhl_index(info["rhythm"]["cells"])
        theirs = metrics["syncopation_index"]
        assert abs(mine - theirs) < 1e-9, (seed, mine, theirs)


def test_onset_density_agrees_with_hitmetrics(runs):
    for seed, records, info, metrics, mono in runs:
        assert len(mono) == len(records), (seed, len(mono), len(records))
        assert abs(info["rhythm"]["metrics"]["onset_density"]
                   - metrics["onset_density"]) < 1e-6, seed


def test_articulation_agrees_with_hitmetrics(runs):
    """mean_legato_ratio / pct_staccato / dur_cv are computed twice -- once in
    cells before any note exists, once in seconds after rendering."""
    for seed, _records, info, metrics, _mono in runs:
        mine = info["rhythm"]["metrics"]
        for k in ("mean_legato_ratio", "pct_staccato", "dur_cv"):
            assert abs(mine[k] - metrics[k]) < 1e-6, (seed, k, mine[k], metrics[k])


# ---------------------------------------------------------------------------
# 2. The construction claim.
# ---------------------------------------------------------------------------
STRUCTURAL = ("onset_density", "syncopation_index", "dur_cv",
              "mean_legato_ratio", "pct_staccato")


def test_the_five_structural_bands_hold_on_every_seed(runs):
    """No search, no rejection at the melody level -- these are in band on the
    first draw, every time, because the sampler will not emit a rhythm that
    isn't."""
    for seed, _records, _info, metrics, _mono in runs:
        for k in STRUCTURAL:
            lo, hi = targets.SECTION_TARGETS[k]
            assert lo <= metrics[k] <= hi, (seed, k, metrics[k], (lo, hi))


def test_both_constraints_hold_on_every_seed(runs):
    """CONSTRAINTS are not tradeable (METRIC_ROLE), so a generator that
    violates one is broken, not merely low-scoring. pct_articulate_notes needed
    an explicit floor: clipping a 16th note to 0.35 of its IOI at 108 BPM gives
    49 ms, under the 60 ms audibility floor."""
    for seed, _records, _info, metrics, _mono in runs:
        for k, (lo, hi) in targets.CONSTRAINTS.items():
            assert lo <= metrics[k] <= hi, (seed, k, metrics[k], (lo, hi))


def test_density_band_conversion_is_tempo_aware():
    """onset_density is notes per SECOND. The same rhythm changes density with
    tempo, so the sampler must convert rather than assume onsets per bar."""
    lo108, hi108 = MG.onsets_per_bar_band((0.96, 3.09), 108, 4)
    lo70, hi70 = MG.onsets_per_bar_band((0.96, 3.09), 70, 4)
    # A bar at 70 BPM lasts longer, so MORE onsets fit inside it at the same
    # notes-per-second. The direction is the point: get it backwards and the
    # sampler would thin out slow songs instead of filling them.
    assert lo70 > lo108 and hi70 > hi108
    # 4 beats at 108 BPM is 2.2222 s; 3.09 notes/s is 6.867 onsets/bar.
    assert abs(hi108 - 3.09 * 4 * 60 / 108) < 1e-9


def test_an_unreachable_band_raises_instead_of_going_out_of_band(model):
    """A band the grid cannot satisfy is information about the band. The one
    thing the sampler must not do is quietly emit something out of band."""
    rng = __import__("random").Random(0)
    with pytest.raises(ValueError, match="no integer"):
        # A band so narrow that no integer count of onsets/bar lands inside it.
        saved = targets.TARGETS["onset_density"]
        try:
            targets.TARGETS["onset_density"] = (1.0, 1.05)
            MG.sample_rhythm(rng, 4, 108, model, section=False)
        finally:
            targets.TARGETS["onset_density"] = saved


def test_non_four_four_is_refused_not_faked(model):
    """hitmetrics._LHL_W16 is a 4/4 template. Scoring a 3/4 bar against it would
    produce a number, and the number would be meaningless."""
    rng = __import__("random").Random(0)
    with pytest.raises(NotImplementedError, match="4/4"):
        MG.sample_rhythm(rng, 4, 108, model, meter=(3, 4))


# ---------------------------------------------------------------------------
# 3. The hard filters, re-derived from the finished notes.
# ---------------------------------------------------------------------------
def _pitches(records, scale="major"):
    return [NC.note_pitch(r, scale) for r in records]


def test_every_strong_beat_dissonance_actually_resolved(runs):
    """THE Phase 3.2 test. The generator commits to a resolution when it writes a
    strong-beat dissonance; classify() is then asked, independently, whether the
    figure it produced has a name. Checking only that a resolution EXISTED left
    45% of non-chord tones unresolved -- existence is not commitment."""
    total = resolved = 0
    for seed, records, _info, _metrics, _mono in runs:
        for r in classify(records, meter=(4, 4), scale="major"):
            if r["isChordTone"] is not False:
                continue
            if accent_name(r["beatInBar"]) not in ("downbeat", "strong"):
                continue
            total += 1
            assert r["nctType"] in RESOLVED_NCT_TYPES, (seed, r["bar"],
                                                        r["beatInBar"],
                                                        r["nctType"])
            resolved += 1
    assert total >= 20, f"only {total} strong-beat dissonances -- not a test yet"
    assert resolved == total


def test_gap_fill_holds_after_every_leap(runs):
    """A leap is answered by a step in the opposite direction, with no
    exceptions -- that is what makes it a mask and not a penalty."""
    for seed, records, _info, _m, _mono in runs:
        ps = _pitches(records)
        ivs = [b - a for a, b in zip(ps, ps[1:])]
        for k in range(len(ivs) - 1):
            if abs(ivs[k]) > MG.STEP_MAX_SEMITONES:
                nxt = ivs[k + 1]
                assert 0 < abs(nxt) <= MG.STEP_MAX_SEMITONES, \
                    (seed, k, ivs[k], nxt)
                assert (nxt > 0) != (ivs[k] > 0), (seed, k, ivs[k], nxt)


def test_distinct_leap_budget_is_never_exceeded(runs):
    """leap_anomaly_count counts DISTINCT leap sizes >= 5. Its band top is a
    budget spent at generation time, so the measured count can never exceed it
    -- which is a stronger statement than 'usually in band'."""
    budget = targets.SECTION_TARGETS["leap_anomaly_count"][1]
    for seed, records, info, metrics, _mono in runs:
        assert metrics["leap_anomaly_count"] <= budget, (seed, metrics)
        assert info["pitch"]["distinctLeapSizes"] == sorted(
            {abs(b - a) for a, b in zip(_pitches(records), _pitches(records)[1:])
             if abs(b - a) >= MG.LEAP_MIN_SEMITONES}), seed


def test_pitch_window_and_running_range_hold(runs):
    top = targets.SECTION_TARGETS["pitch_range_semitones"][1]
    for seed, records, info, metrics, _mono in runs:
        ps = _pitches(records)
        lo, hi = info["pitch"]["window_lo"], info["pitch"]["window_hi"]
        assert min(ps) >= lo and max(ps) <= hi, (seed, min(ps), max(ps), lo, hi)
        assert metrics["pitch_range_semitones"] <= top, (seed, metrics)


def test_window_is_centred_on_the_measured_tessitura():
    """The centre is a corpus measurement (mean tonic-relative semitone over
    5154 notes), not a preference. If someone edits it to taste, this fails."""
    assert MG.TESSITURA_CENTRE_SEMITONES == pytest.approx(-1.66)
    lo, hi = MG._window((7, 17.8))
    assert lo <= MG.TESSITURA_CENTRE_SEMITONES <= hi
    assert hi - lo == pytest.approx(17.0, abs=1.0)


# ---------------------------------------------------------------------------
# 4. Contract with the rest of the project.
# ---------------------------------------------------------------------------
def test_records_carry_the_full_aligned_contract(runs):
    """Three consumers read these keys by name; a missing one does not raise,
    it silently trains on partial information."""
    required = {"sd", "inflection", "pc", "octave", "bar", "beatInBar",
                "durBeats", "isRest", "chordRootSd", "chordType",
                "chordInversion", "chordBorrowed", "chordApplied",
                "intervalAboveChordRoot", "isChordTone", "chordFactor"}
    for _seed, records, _info, _m, _mono in runs:
        for r in records:
            assert set(r) == required, set(r) ^ required


def test_records_are_zero_based_and_prepare_round_trips(runs):
    """0-based out; to_section_records() adds the 1 back for anything going
    through norm_model.prepare_section_records(), which subtracts it again."""
    from norm_model import prepare_section_records
    for _seed, records, info, _m, _mono in runs:
        assert min(r["bar"] for r in records) == 0
        assert any(r["beatInBar"] == 0 for r in records), \
            "no downbeat at beatInBar 0 -- looks 1-based"
        sec = {"records": MG.to_section_records(records),
               "keys": [{"scale": "major", "tonic": 0}],
               "meters": [{"numBeats": 4, "beatUnit": 1}]}
        back, scale, bpb = prepare_section_records(sec)
        assert bpb == 4 and scale == "major"
        assert [r["bar"] for r in back] == [r["bar"] for r in records]
        assert [r["beatInBar"] for r in back] == [r["beatInBar"] for r in records]


def test_ppm_can_score_the_output(runs, model):
    """The generated records must be consumable by the very model that produced
    them -- the loop that Phase 3.4 and Phase 5 both close."""
    import search_objective
    for _seed, records, _info, _m, _mono in runs:
        ic = search_objective.ppm_mean_ic(records, model)
        assert ic is not None and 0.0 < ic < 12.0, ic


# ---------------------------------------------------------------------------
# 5. Determinism, and no hidden note tables.
# ---------------------------------------------------------------------------
def test_same_seed_same_melody(model):
    a, _ = MG.generate(n_bars=4, bpm=BPM, seed=42, model=model)
    b, _ = MG.generate(n_bars=4, bpm=BPM, seed=42, model=model)
    assert a == b


def test_different_seeds_give_different_melodies(runs):
    """Phase 3's exit criterion is 'no hardcoded note tables'. If two seeds
    produced the same pitches, something is a table."""
    seqs = {tuple(_pitches(records)) for _s, records, _i, _m, _mo in runs}
    assert len(seqs) == len(runs), "seeds are not producing distinct melodies"


def test_no_literal_pitch_table_in_the_source():
    """legacy/compose_v8/v9.py hold hand-authored lists like
    CHORUS_HOOK = [(67,0),(67,.5),...]. This asserts melody_gen has no such
    thing: the only integer lists in it are the LHL weight template and the
    placeholder chord loop, both named and both justified in a comment."""
    src = open(os.path.join(HERE, "..", "scripts", "melody_gen.py")).read()
    import re
    lists = re.findall(r"^([A-Z_]+)\s*=\s*\[", src, re.M)
    assert set(lists) <= {"LHL_W16", "DEFAULT_LOOP"}, lists


# ---------------------------------------------------------------------------
# 6. generate_best: what selecting by the objective does to band compliance.
# ---------------------------------------------------------------------------
def test_generate_best_lands_in_every_band(model):
    records, info = MG.generate_best(attempts=12, n_bars=BARS, bpm=BPM,
                                     seed=1, model=model, section=True)
    sc = info["score"]
    assert sc["feasible"], sc["constraint_violations"]
    assert sc["n_metrics_out_of_band"] == 0, sc["band_hinge_by_metric"]
    assert len(records) > 20


def test_selecting_on_total_alone_can_leave_a_band(model):
    """Documents a MEASURED regression rather than guarding against one.
    Ranking purely by objective total prefers the most predictable melody the
    model can make, which is smoother than the corpus average -- so band
    compliance gets worse, not better. This is why generate_best gates on bands
    and uses the total only to break ties, and why Phase 3.4 (an IC PROFILE
    rather than minimal IC) is the real fix.

    Asserted as a comparison, not an absolute: the gated ranking must never be
    worse than the ungated one.

    RUNS AT THE SHIPPED BUDGET (24), AND THAT IS NOT A SPEED CHOICE. It used to
    pass attempts=12, half of generate_best's default, and the corpus-derived
    WRITE_DURATION_FLOOR_S (§13.7) broke it there. Measured over 16 seeds at
    8 bars, gated selection landing every metric in band:

        no write floor,  attempts=12    16/16
        write floor,     attempts=12    14/16   (seeds 2 and 10, both arch_score)
        write floor,     attempts=24    16/16

    So the floor did not make the achievable melody worse -- it made a fully
    in-band candidate RARER, and a halved budget stopped finding one every time.
    The number that matters is the one that ships, so this measures 24. The cost
    is real and is recorded in DECISIONS.md §13.9; do not quietly drop the budget
    back to 12 and weaken the assertion instead."""
    kw = dict(attempts=24, n_bars=BARS, bpm=BPM, model=model, section=True)
    worse = better = 0
    for seed in (1, 2, 3, 4):
        _, ig = MG.generate_best(seed=seed, prefer_in_band=True, **kw)
        _, iu = MG.generate_best(seed=seed, prefer_in_band=False, **kw)
        g = ig["score"]["n_metrics_out_of_band"]
        u = iu["score"]["n_metrics_out_of_band"]
        assert g <= u, (seed, g, u)
        worse += (u > g)
        better += (g == 0)
    assert better == 4, "the band-gated ranking should land every seed in band"
    assert worse >= 1, ("no seed showed the regression -- either the pool got "
                        "luckier or the IC term stopped dominating; re-measure "
                        "before deleting this test")


# ---------------------------------------------------------------------------
# 7. The phrase-rest guard, checked directly rather than by seed luck.
# ---------------------------------------------------------------------------
def test_prefix_pitch_cannot_leak_across_a_phrase_rest(model):
    """Section 13.9 names the guard that test_search.py's
    test_chained_phrases_reproduce_an_unsplit_call could not durably be: an
    end-to-end equivalence check over a range of seeds, whose discriminating
    seeds moved out from under it once (pre-floor {6,9,11,13,14,17,21,22,28,34},
    post-floor {4,10,19,26,29,30,38} -- DISJOINT sets) and can move again the
    next time anything upstream of onset timing changes. That test is a sample
    of the rule's consequences, not an assertion on the rule.

    The rule itself, from melody_gen.sample_pitches: across a phrase rest (a
    gap of at least PHRASE_GAP_BEATS between the end of `prefix` and the start
    of `onsets`), the prefix's last pitch must NOT seed `phrase_prev` at i==0,
    because nct_classify never looks across that gap to check a resolution --
    seeding it anyway lets a strong-beat dissonance be 'prepared' by a note the
    analyser cannot see, which is invisible in output because both the prefixed
    and un-split calls still return legal melodies; they just disagree with
    each other.

    So instead of comparing a chained call to an un-split one, this asserts the
    property directly on onsets[0] -- the only slot `phrase_prev` can possibly
    reach, since it is computed once at i==0 and every later slot derives its
    own `phrase_prev` from `ends_phrase`, not from the prefix. Call
    sample_pitches with the SAME onsets and the SAME freshly-seeded rng, and
    vary only the PITCH the prefix ends on. If `prefix_ends_phrase` correctly
    makes phrase_prev None at i==0, that pitch is invisible to onsets[0]'s
    admissibility check and every call must pick the SAME degree there. Under
    the reverted guard (`if n_prefix else None`) the leaked pitch changes which
    candidates a strong-beat non-chord tone is allowed to resolve to (the
    `p == 0 and prev_was_prepared` suspension branch in
    nct_classify.resolution_options keys directly off it), so the winner can
    change.

    Two things keep this from being fooled by noise unrelated to the guard:

    - temperature=1e6 flattens the sampler's weights to (numerically)
      uniform, so a difference in outcome can only come from a difference in
      the CANDIDATE SET at that onset (what the hard filters admit), not from
      continuous re-weighting by the interval/PPM terms -- which DO legitimately
      vary with the prefix's carried-forward `prev_pitch` and would otherwise
      make this an unfalsifiable-by-construction flaky comparison.
    - only onsets[0]'s pitch is compared, not the whole chained output: later
      onsets' running-range filter legitimately depends on the prefix's actual
      pitch (that carry-forward is deliberate, per sample_pitches' own
      docstring on `prefix`), so comparing beyond onsets[0] would fail even
      under correct code and prove nothing about this guard specifically.

    MEASURED before writing the assertion: over 60 fresh seeds with this exact
    construction, the shipped guard gives 0/60 divergent seeds and the
    reverted guard (`if n_prefix else None`) gives 25/60 -- confirming the
    construction actually exercises the rule rather than being vacuously
    green either way.

    Premise checks keep the construction itself honest: (a) it really does set
    diag['prefixEndsPhrase'] True, and (b) shrinking the gap so the prefix does
    NOT end a phrase makes onsets[0] vary with the prefix pitch on at least one
    seed -- proving this test can tell the two situations apart.
    """
    chord_at = MG.loop_chord_at()
    scale = "major"
    # Two onsets: sample_pitches' resolution-options path needs a `nxt` onset
    # to consider a strong-beat non-chord tone resolvable at all ("if nxt is
    # None: return False, None"), so onsets[0] alone would never exercise the
    # dissonance-admissibility branch the guard protects.
    onsets = [
        {"bar": 4, "beatInBar": 0.0, "durBeats": 1.0},
        {"bar": 4, "beatInBar": 1.0, "durBeats": 1.0},
    ]
    SEEDS = range(60)

    def make_prefix(inflection, gap_beats):
        # A single finished record, ending `gap_beats` before onsets[0]. Only
        # `inflection` (and so the pitch) varies across calls; sd, octave and
        # everything else about the record are held fixed.
        end_beat = 4 * 4 + 0.0 - gap_beats   # bar*4+beat of onsets[0], minus gap
        pr_bar, pr_beat = divmod(end_beat - 1.0, 4)
        return [{
            "sd": 1, "inflection": inflection, "pc": None, "octave": 0,
            "bar": int(pr_bar), "beatInBar": pr_beat, "durBeats": 1.0,
            "isRest": False, "chordRootSd": 1, "chordType": "triad",
            "chordInversion": 0, "chordBorrowed": None, "chordApplied": None,
            "intervalAboveChordRoot": 0, "isChordTone": None,
            "chordFactor": None,
        }]

    inflections = list(range(-3, 5))   # 8 distinct prefix pitches

    def first_degrees(gap_beats, seed):
        out = []
        for infl in inflections:
            prefix = make_prefix(infl, gap_beats)
            records, diag = MG.sample_pitches(
                random.Random(seed), onsets, chord_at, model, scale=scale,
                section=True, prefix=prefix, temperature=1e6)
            out.append(records[0]["sd"] if records else None)
        return out, diag

    # --- premise (a): this construction really does end the phrase ----------
    degrees0, diag0 = first_degrees(PHRASE_GAP_BEATS, 0)
    assert diag0["prefixEndsPhrase"] is True

    # --- the guarded property: onsets[0] is identical regardless of the ----
    # --- prefix's pitch, once a real phrase rest separates them ------------
    divergent = []
    for seed in SEEDS:
        degrees, _diag = first_degrees(PHRASE_GAP_BEATS, seed)
        if len(set(degrees)) > 1:
            divergent.append(seed)
    assert not divergent, (
        "the prefix's pre-rest pitch changed onsets[0]'s degree across a "
        "phrase rest on seeds %r -- phrase_prev leaked" % divergent)

    # --- premise (b): with a small gap (no rest) the pitch DOES matter, on -
    # --- at least one seed -- so this construction can tell the two cases --
    # --- apart and is not just always identical regardless of the guard ----
    small_gap = 0.25   # well under PHRASE_GAP_BEATS, no rest
    degrees_small, diag_small = first_degrees(small_gap, 0)
    assert diag_small["prefixEndsPhrase"] is False

    varied_seeds = [seed for seed in SEEDS
                    if len(set(first_degrees(small_gap, seed)[0])) > 1]
    assert varied_seeds, (
        "no seed's onsets[0] varied with the prefix pitch even across a "
        "non-rest gap -- this construction cannot distinguish the guarded "
        "case from the unguarded one")


def test_no_phrase_start_bar_is_skipped():
    """The bug that made every generated melody drop out mid-section (13.16).

    stop_of_bar_map assigns each bar to the phrase its FIRST cell falls in. The
    prior range/setdefault version handed the bar just past a phrase to the
    phrase before it, so that bar's room came out negative and sample_rhythm
    skipped it -- the first bar of every phrase after the first fell silent,
    stacking a whole empty bar onto the designed ~1.75-beat rest and making the
    ~8-beat hole a listener hears. Asserted on the mapping directly, over the
    section lengths and tempos compose actually uses, so no stochastic band draw
    can hide a regression the way a sampled-melody check could.
    """
    grid = MG.GRID_CELLS_PER_BAR
    for n_bars in (8, 10, 14, 16):
        for bpm in (99, 108, 114, 122):
            rest = MG.phrase_rest_cells(bpm, 4, grid)
            spans = sorted(MG.phrase_spans(n_bars, MG.PHRASE_BARS_DEFAULT,
                                           rest, grid))
            sob = MG.stop_of_bar_map(spans, n_bars, grid)
            # the exact bug: no bar may have non-positive room, or it is skipped
            for b in range(n_bars):
                room = min(grid, sob[b] - b * grid)
                assert room > 0, (
                    f"{n_bars} bars @ {bpm} BPM: bar {b} has room {room} "
                    f"(stop {sob[b]}) -- sample_rhythm skips it, a silent bar")
            # and a phrase-start bar of a multi-bar phrase must get the WHOLE
            # bar, not the tail of the previous phrase's stop
            for i, (first, _, _) in enumerate(spans):
                b = first // grid
                nxt = spans[i + 1][0] // grid if i + 1 < len(spans) else n_bars
                if b > 0 and nxt - b >= 2:
                    assert min(grid, sob[b] - b * grid) == grid, (
                        f"{n_bars} bars @ {bpm} BPM: phrase-start bar {b} "
                        f"truncated to {sob[b] - b * grid} cells")


def test_within_phrase_rhythmic_motif_restates_the_first_bar():
    """DECISIONS 13.22: each bar of a phrase restates the phrase's first bar's
    onset pattern, so the melody uses a few note-lengths (the corpus's ~4) not
    the ~11 independent sampling produced. Asserted on the onset cells: within a
    phrase, a full (unclipped) later bar carries the SAME within-bar offsets as
    the phrase's opening bar. motif=False leaves them independently sampled.
    """
    import random
    grid = MG.GRID_CELLS_PER_BAR
    model = MG.load_model()
    # 8 bars, 4-bar phrases -> phrase starts at bar 0 and bar 4.
    rh = MG.sample_rhythm(random.Random(3), 8, 108, model, section=True, motif=True)
    by_bar = {}
    for cell in rh["cells"]:
        bar, within = divmod(cell, grid)
        by_bar.setdefault(bar, []).append(within)
    # bars 1,2 restate bar 0; bars 5,6 restate bar 4 (bars 3 and 7 are clipped
    # by the phrase rest, so they are a prefix of the pattern, not identical).
    for phrase_start in (0, 4):
        base = by_bar.get(phrase_start, [])
        for b in (phrase_start + 1, phrase_start + 2):
            assert by_bar.get(b, []) == base, (
                f"bar {b} should restate bar {phrase_start}: "
                f"{by_bar.get(b)} vs {base}")
    # motif=False: the same seed does NOT make every phrase-internal bar match
    rh0 = MG.sample_rhythm(random.Random(3), 8, 108, model, section=True,
                           motif=False)
    bb0 = {}
    for cell in rh0["cells"]:
        bar, within = divmod(cell, grid)
        bb0.setdefault(bar, []).append(within)
    all_match = all(bb0.get(b, []) == bb0.get(ps, [])
                    for ps in (0, 4) for b in (ps + 1, ps + 2))
    assert not all_match, "motif=False should not restate every bar by chance"
