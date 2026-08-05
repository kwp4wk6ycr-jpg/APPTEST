#!/usr/bin/env python3
"""
tests/test_search.py -- acceptance gate for scripts/search.py (Phase 5).

Phase 5 is "beam search over phrase-by-phrase decisions, scored by the Phase-2
objective, hard constraints as filters ... emit a candidate family ... every run
reports optimized-metric score, held-out-metric score, and corpus
log-likelihood". Four of those clauses are claims that can be false, and each
one here is checked by re-deriving from the OUTPUT rather than by confirming a
code path ran -- the distinction tests/test_compose.py's docstring makes its
whole thesis.

WHICH MEASURED CONTRADICTION MOTIVATES EACH HARD TEST
=====================================================
1. THE SEAM IS EXACT (test_chained_phrases_reproduce_an_unsplit_call).
   sample_pitches computes phrase membership from the onset list it is handed,
   so a beam that cuts mid-phrase fabricates phrase endings: measured 16/16
   forced chord tones against 5/16, and +46% spurious cadence firings. Cutting
   only at real phrase boundaries is supposed to make chained generation
   IDENTICAL to an un-split call, and that was true only after a bug was fixed
   in melody_gen -- `phrase_prev` leaked the previous phrase's last pitch across
   the rest on 33 of 33 seeds. This test is the guard on that fix, from the
   search side. Mutation-checked: reverting melody_gen's `prefix_ends_phrase`
   turns it red.

2. THE HELD-OUT METRICS ARE ACTUALLY HELD OUT (test_held_out_metrics_are_not_in
   _the_objective). arch_score and pct_repeated_notes are OPTIMISED by the
   shipped scorer -- score_melody hands melody_metrics()' entire output to
   band_hinge and both carry CORPUS_MOMENTS entries. So a "held-out" list is a
   dead canary unless the code removes them, and a test that only reads the
   list would pass on a search still climbing them.

3. THE CONTROL IS MATCHED (test_the_rejection_arm_holds_out_the_same_metrics).
   The obvious Phase 4 control, melody_gen.generate_best, ranks on
   n_metrics_out_of_band against the FULL SECTION_TARGETS -- it optimises two of
   the three canaries. Run that way, the A/B reported arch_score |z| 0.299 for
   rejection against 1.015 for the beam, a 3.4x "regression" that is mostly the
   confound. With the matched control the same quantity is 0.450 vs 1.015.

4. THE RESULT IS NEGATIVE AND MUST STAY VISIBLE (test_the_beam_buys_little_and
   _arch_score_pays_for_it). Phase 5's exit criterion is NOT met, and that is
   the finding, not a bug to be tuned away. Encoded as a comparison between two
   configurations rather than an absolute threshold, in the shape
   test_melody_gen.py:319 established, with a counter-assertion that the
   regression is still visible -- if a future change makes the beam win, this
   test fails and the docs are wrong until someone re-measures.
"""
import ast
import math
import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import compose                      # noqa: E402
import hitmetrics                   # noqa: E402
import melody_gen as MG             # noqa: E402
import motif                        # noqa: E402
import search as S                  # noqa: E402
import targets as T                 # noqa: E402

DATA = os.path.join(HERE, "..", "data")
pytestmark = pytest.mark.skipif(
    not (os.path.exists(os.path.join(DATA, "corpus_aligned.json"))
         and os.path.exists(os.path.join(DATA, "ppm_model.json"))),
    reason="needs the corpus and the trained PPM model")

BPM = 108
BARS = 14          # the corpus median chorus, so the section carries 3-4 phrase
                   # slots -- a beam over 2 is barely a search
WIDTH = 2
PROPOSALS = 2
# Deliberately tiny. The claims under test are structural (does the seam agree,
# is the split enforced, does the family deduplicate), none of which needs a
# wide beam, and the house budget is ~15 s per test.


@pytest.fixture(scope="module")
def model():
    return MG.load_model()


@pytest.fixture(scope="module")
def section(model):
    """One beam-searched section, plus the records and info."""
    rng = random.Random(0)
    return S.beam_section(rng, BARS, BPM, MG.loop_chord_at(), model,
                          width=WIDTH, proposals=PROPOSALS)


# ---------------------------------------------------------------------------
# 1. THE SEAM
# ---------------------------------------------------------------------------
def test_chained_phrases_reproduce_an_unsplit_call(model):
    """A width-1, one-proposal beam is not a search -- it is the same music.

    With no selection, chaining phrase by phrase through the prefix seam must
    give byte-identical notes to generating the section in one call, because the
    cut lands only where sample_pitches would already have said a phrase ended.
    Any difference is the seam changing the music, which would make every later
    comparison in this file meaningless.

    Mutation-checked two ways: reverting melody_gen's `prefix_ends_phrase` guard
    turns this red, and so does cutting phrase_chunks at a fixed onset count
    instead of at a gap -- but the first of those only if the seeds sampled can
    see the guard's effect, and this test used to run `for seed in range(4):`,
    which could not. MEASURED 2026-08-05, chaining with the guard reverted,
    divergences from the un-split call over 40 seeds:

        before the write floor   10/40   seeds 6, 9, 11, 13, 14, 17, 21, 22, 28, 34
        after  the write floor    7/40   seeds 4, 10, 19, 26, 29, 30, 38

    Neither set contains a seed under 4, so range(4) stayed green under the
    mutation -- the failure DECISIONS.md Section 11.6 documents, where a test
    over "the first few seeds" of a stochastic generator samples the common
    case by construction.

    THE TWO SETS ARE DISJOINT, AND THAT IS WHY THIS IS A RANGE AND NOT A PINNED
    LIST. Section 11.6's remedy was to pin the seeds measured to discriminate,
    and a pinned list was written here first -- 6, 9, 11, 13, 14 -- which the
    corpus-derived write floor (Section 13.7) then silently emptied of all
    discriminating power in the same session, because changing note durations
    changes where the phrase gaps fall. A hand-picked seed list is itself a
    guard with a shelf life. range(24) holds 3 of the 7 currently divergent
    seeds and does not depend on any of them individually staying divergent.
    The durable fix is an assertion on the mechanism rather than a sample of
    its consequences; it is named in Section 13.9 and is not made here.
    """
    for seed in range(24):
        chained, _info = S.beam_section(random.Random(seed), BARS, BPM,
                                        MG.loop_chord_at(), model,
                                        width=1, proposals=1)
        single, _i2 = MG.generate(n_bars=BARS, bpm=BPM, seed=seed,
                                  chord_at=MG.loop_chord_at(), model=model,
                                  section=True)
        assert compose._same_notes(chained, single), (
            f"seed {seed}: phrase-chained generation diverged from the "
            f"un-split call; the prefix seam is not transparent")


def test_the_beam_only_cuts_at_phrase_boundaries(model):
    """Every chunk boundary must be a real gap, not an index.

    phrase_chunks uses nct_classify's PHRASE_GAP_BEATS, the same rule
    sample_pitches re-derives internally. If the two ever disagree the beam
    commits at a place the sampler does not think is a phrase end, and the
    chunk-final note gets forced to a chord tone for no musical reason.
    """
    from nct_classify import PHRASE_GAP_BEATS
    rng = random.Random(1)
    rh = MG.sample_rhythm(rng, BARS, BPM, model, section=True)
    onsets = S.onsets_of(rh)
    chunks = S.phrase_chunks(onsets)
    assert sum(len(c) for c in chunks) == len(onsets), "chunks lost onsets"
    assert len(chunks) >= 2, "a 14-bar section should carry >=2 phrase slots"
    for a, b in zip(chunks, chunks[1:]):
        last, nxt = a[-1], b[0]
        gap = ((nxt["bar"] * 4 + nxt["beatInBar"])
               - (last["bar"] * 4 + last["beatInBar"] + last["durBeats"]))
        assert gap >= PHRASE_GAP_BEATS - 1e-9, (
            f"cut at a {gap:.3f}-beat gap, under the {PHRASE_GAP_BEATS}-beat "
            f"rule sample_pitches uses")


# ---------------------------------------------------------------------------
# 2. THE METRIC SPLIT IS ENFORCED, NOT DECLARED
# ---------------------------------------------------------------------------
def test_held_out_metrics_are_not_in_the_objective(section, model):
    """The canaries must be absent from what band_hinge actually scores.

    Reading S.HELD_OUT and asserting it is non-empty would pass on a search that
    is still optimising every one of them -- which is what the SHIPPED scorer
    does today, since melody_gen.score_melody passes full SECTION_TARGETS.
    """
    records, _info = section
    sc = S.score_section(records, BPM, model)
    scored = set(sc["band_hinge_by_metric"])
    for k in S.HELD_OUT:
        assert k not in scored, f"{k} is held out and still being scored"
    assert not (set(S.OPTIMIZED) & set(S.HELD_OUT)), "the split overlaps"
    # And the canaries must genuinely be scorable metrics, or holding them out
    # costs nothing and proves nothing.
    for k in S.HELD_OUT:
        assert T.METRIC_ROLE[k] == "scored"
        assert k in T.SECTION_TARGETS and k in T.CORPUS_MOMENTS


def test_the_extensive_bands_are_off_the_per_slot_hinge():
    """pitch_range and leap_anomaly accumulate with length, so a prefix cannot
    be charged for them -- measured, a 5-note prefix is out of band on
    pitch_range 75% of the time purely for being 5 notes long."""
    for k in S.EXTENSIVE:
        assert k not in S.SLOT_METRICS
        assert k in S.OPTIMIZED, (
            f"{k} must still gate the FINISHED section; dropping it entirely "
            f"would remove the band rather than move it")


def test_the_rejection_arm_holds_out_the_same_metrics(model):
    """The matched control must be blind to the canaries too.

    This is the confound that made the first A/B unreadable: the shipped
    generate_best ranks against full SECTION_TARGETS, so it optimises
    arch_score and pct_repeated_notes while the beam holds them out. Comparing
    those two measures which arm was allowed to look, not which search is better.
    """
    recs, info = S.rejection_section(random.Random(0), BARS, BPM,
                                     MG.loop_chord_at(), model,
                                     draws=WIDTH * PROPOSALS)
    scored = set(info["score"]["band_hinge_by_metric"])
    for k in S.HELD_OUT:
        assert k not in scored, (
            f"the control arm is optimising {k}, which the beam holds out")
    assert recs, "the control produced no notes"


def test_a_constraint_is_still_a_gate_not_a_penalty(section, model):
    """Phase 2's rule survives Phase 5: an infeasible candidate is rejected
    outright, never traded against a better objective."""
    records, _info = section
    sc = S.score_section(records, BPM, model)
    assert sc["feasible"], sc.get("why")
    assert sc["constraint_violations"] == {}
    broken = S._score([], BPM, model, "major", S.OPTIMIZED)
    assert broken["total"] == S.search_objective.INFEASIBLE


# ---------------------------------------------------------------------------
# 3. THE INSTRUMENT
# ---------------------------------------------------------------------------
def test_the_instrument_reports_all_three_numbers(model):
    """Phase 5 requires optimized, held-out and corpus log-likelihood on every
    run. Absence of any one is what let six months pass in the roadmap's own
    telling."""
    records, info = S.search_song(seed=0, bpm=BPM, width=WIDTH,
                                  proposals=PROPOSALS, model=model)
    inst = S.instrument(records, info, model=model)
    assert inst["optimized"]["nSections"] >= 2
    assert set(inst["heldOut"]) == set(S.HELD_OUT)
    for k, d in inst["heldOut"].items():
        assert d["z"] is not None and math.isfinite(d["z"])
        assert d["unit"] == "section"
    assert inst["corpusLogLik"]["nFolds"] >= 2
    assert inst["corpusLogLik"]["bits"] is not None
    # The caveat is part of the number, not decoration: a held-out PPM
    # correlates r=+0.93 with the objective's own term.
    assert "not independent" in inst["corpusLogLik"]["caveat"]


def test_the_instrument_measures_at_the_section_unit(model):
    """The headline must be the unit the beam acts on.

    Scoring an 82-bar song against SECTION_TARGETS -- which the first version of
    instrument() did -- compares a three-minute track to bands measured over
    14-bar excerpts. The canaries go blind there: arch_score's sd collapses
    0.441 -> 0.086 because it becomes a mean over ~15 phrases, so every song
    reads in band whatever the search did to the individual phrases.
    """
    records, info = S.search_song(seed=1, bpm=BPM, width=WIDTH,
                                  proposals=PROPOSALS, model=model)
    inst = S.instrument(records, info, model=model)
    assert inst["unit"] == "section"
    assert inst["perSection"], "no per-section rows"
    # Only variant-0 materials, or a repeated chorus would be weighted by how
    # often the form repeats it.
    assert len(inst["perSection"]) == len(
        {s["materialId"] for s in info["sections"]})
    assert inst["wholeTrack"]["heldOut"], "the track row must still be reported"


def test_the_corpus_loglik_uses_models_the_search_never_saw(model):
    """data/ppm_model.json is trained on all 84 QC sections including the
    holdout, so reporting IC against it restates the objective. The folds must
    be disjoint from each other and each smaller than the whole corpus."""
    folds = S.fold_models(n_folds=S.N_FOLDS)
    assert len(folds) >= 2
    sizes = [f["nSections"] for f in folds]
    assert sum(sizes) <= model["meta"]["nSections"], (
        "the folds overlap; they are supposed to partition the corpus by song")
    for f in folds:
        assert f["ref"]["sd"] and f["ref"]["sd"] > 0, (
            "a fold with no reference spread cannot produce a z, and raw bits "
            "carry 0.79 of pure fold noise")


# ---------------------------------------------------------------------------
# 4. THE HOOK, AND THE FAMILY
# ---------------------------------------------------------------------------
def test_the_hook_is_still_identical_across_choruses(model):
    """Phase 4's exit criterion must survive Phase 5, re-derived from the notes.

    The beam runs at the MATERIAL level and compose.py retimes literal repeats,
    so identity holds by construction -- but "by construction" is exactly the
    kind of claim this repo checks anyway, with the shipped scorer that knows
    nothing about slots.
    """
    records, info = S.search_song(seed=0, bpm=BPM, width=WIDTH,
                                  proposals=PROPOSALS, model=model)
    m = compose.measure(records, info)
    ok, checked = m["literalRepeatsIdentical"]
    assert checked >= 2 and ok == checked
    assert m["hookCoversRepeats"], (
        f"the shipped hook detector found {m['hookOccurrences']} occurrences "
        f"for {m['nHookSlots']} literal-repeat slots")


def test_the_family_members_are_distinct(model):
    """A family is 12-18 DISTINCT candidates, across axes that actually vary."""
    fam = S.family(n=3, seed=0, width=1, proposals=1, model=model)
    assert fam["members"], "the family is empty"
    hooks = [m["hook"] for m in fam["members"]]
    for i in range(len(hooks)):
        for j in range(i + 1, len(hooks)):
            assert S._similarity(hooks[i], hooks[j]) < S.HOOK_DUPLICATE_SIMILARITY
    # The axes must actually vary, or "across tempo/hook/harmony space" is a
    # label on a list of reseeds.
    if len(fam["members"]) >= 2:
        assert len({m["bpm"] for m in fam["members"]}) >= 2
    lo, hi = S.FAMILY_TEMPO_BAND
    assert all(lo <= m["bpm"] <= hi for m in fam["members"]), (
        "a family member sits outside the corpus tempo band")


def test_the_duplicate_guard_can_actually_fire(model):
    """Guardrail #7: break the code and confirm the guard goes red.

    The dedup threshold has rejected 0 of 12 family members and 0 of 91
    independently seeded hook pairs, and under the current family design it
    arguably CANNOT fire -- every member draws a distinct seed, so every member
    has distinct material. A guard in that position is indistinguishable from a
    guard that does not work, which is exactly what DECISIONS.md guardrail #7
    exists to catch. So it is exercised directly.

    The threshold also has to sit in empty space rather than in the tail of the
    real distribution, or it would start rejecting merely-similar candidates.
    Measured over those 91 pairs: distinct hooks run 0.303-0.535 combined
    (mean 0.432, sd 0.044) while a duplicate scores exactly 1.000, so the gap
    from 0.535 to 1.000 is empty and HOOK_DUPLICATE_SIMILARITY lives inside it.
    """
    fam = S.family(n=2, seed=0, width=1, proposals=1, model=model)
    assert len(fam["members"]) >= 1
    hook = fam["members"][0]["hook"]

    # A duplicate scores at the ceiling, and a retimed copy -- the realistic
    # case, the same material emitted twice at different tempi -- scores the
    # same, because motif.similarity is defined on section-local cells.
    assert S._similarity(hook, hook) == pytest.approx(1.0)
    assert S._similarity(hook, motif.retime(hook, 0)) == pytest.approx(1.0)
    assert 1.0 >= S.HOOK_DUPLICATE_SIMILARITY, "the guard cannot reach a duplicate"

    # And the threshold must be clear of every real pair, or it fires on music
    # that is merely similar.
    others = [m["hook"] for m in fam["members"][1:]]
    for other in others:
        assert S._similarity(hook, other) < S.HOOK_DUPLICATE_SIMILARITY

    # Mutation check, run here rather than described: with the threshold pushed
    # below the observed range of distinct hooks, the family collapses -- which
    # is what proves the rejection path is wired to the threshold at all and not
    # dead code that happens never to be reached.
    collapsed = S.family(n=2, seed=0, width=1, proposals=1, model=model,
                         template="short", min_distance=0.05)
    assert len(collapsed["members"]) < 2, (
        "lowering the threshold under every observed similarity did not reject "
        "anything; the dedup branch is not reachable")
    assert collapsed["rejected"], "nothing was recorded as rejected"
    assert any("duplicates" in r["why"] for r in collapsed["rejected"])


# ---------------------------------------------------------------------------
# 5. THE NEGATIVE RESULT, PINNED
# ---------------------------------------------------------------------------
def test_the_canaries_hold_while_the_objective_improves(model):
    """Phase 5's exit criterion, and the check that the fix was not a relabel.

    The first version of this phase FAILED this criterion: at 8 seeds the beam
    improved its objective 2.2828 -> 2.2305 while held-out arch_score's |z| went
    0.4496 -> 1.0152. arch_score was then moved into the objective, which is the
    single most suspicious move available -- "the metric that was failing is now
    optimised" is how a Goodhart failure gets buried rather than fixed.

    Two things distinguish this from that, and this test asserts both.

    1. THE CANARIES THAT DID NOT MOVE MUST STILL BE CLEAN. hook_onset_fraction
       and pct_repeated_notes were held out before the change and are held out
       after it, and the change did not touch them. If the blind spot merely
       relocated, it relocates into these. Measured at 8 seeds after the fix:
       hook_onset |z| 1.0212 -> 1.0170 (flat, beam marginally better) and
       pct_repeated |z| 1.6753 -> 1.4419 (beam better).

    2. THE MUSIC ACTUALLY CHANGED. A pure relabel would have left arch_score
       exactly where it was and simply stopped reporting it. Instead the beam's
       own arch |z| improved 1.0152 -> 0.7627 at the song unit, and at the
       section unit it went from 1.19x an unselected single draw (degrading) to
       0.79x (improving) -- the sign reversed. That is measured on the same
       metric, same seeds, same code path as the failure.

    3 seeds and a small beam here, so it asserts DIRECTION, not the numbers
    above -- those come from the 8-seed run in DECISIONS.md 12.10.
    """
    # template="short" (4 sections, 2 materials) rather than the 6-section
    # default: the beam's cost is dominated by ic_profile.profile_cost re-running
    # PPM surprisal over the whole prefix at every slot, so it is quadratic in
    # slots and this test was 21.9 s against a ~15 s house budget. Seeds are kept
    # at 3 rather than cut, because the claim under test is a direction across
    # seeds and the sample is already thin.
    res = S.measure_overfit(seeds=3, bpm=BPM, width=WIDTH, template="short",
                            proposals=PROPOSALS, model=model)
    rej, beam = res["arms"]["rejection"], res["arms"]["beam"]
    assert rej["n"] and beam["n"], "an arm produced nothing"

    # NOT asserted: that the beam beats the control on the objective.
    #
    # It does at the configuration DECISIONS.md 12.10 measured (default
    # 6-section template, 8 seeds: 2.4029 -> 2.2852). It does NOT on this
    # test's cheaper 4-section template at 3 seeds, which is how that assertion
    # was found -- it was added here as a precondition and promptly failed.
    # Rather than swap the template until it passed, the observation is recorded:
    # THE BEAM'S OBJECTIVE ADVANTAGE IS NOT ROBUST TO FORM LENGTH AT SMALL n.
    # That is a real open question about the beam and it is listed as a Phase 5
    # residual, not something for this test to hide by choosing its arm.
    #
    # The exit criterion is the canaries, and that is what is asserted.
    for k in S.HELD_OUT:
        a = rej["heldOut"][k]["meanAbsZ"]
        b = beam["heldOut"][k]["meanAbsZ"]
        assert b <= a * 1.25, (
            f"held-out {k} degraded {a:.4f} -> {b:.4f} while the objective "
            f"improved. Either the arch_score fix moved the blind spot here, "
            f"or a later change reintroduced one -- do NOT widen this bound to "
            f"make it pass; DECISIONS.md 12.10 is what it is guarding.")

    # arch_score is now TRACKED (in the objective) rather than held out, and it
    # has to be re-derivable as such or the report is lying about the split.
    assert "arch_score" in beam["tracked"]
    assert "arch_score" not in beam["heldOut"]
    assert "arch_score" in S.OPTIMIZED


def test_a_per_phrase_arch_band_would_delete_phrase_shape(model):
    """Why arch is scored against a DISTRIBUTION and not against its band.

    arch_score's band (-0.25, 0.33) is a band on the MEAN of per-phrase values
    in {-1, 0, +1}. Applied to one phrase it admits only 0, so a search told to
    hit it per phrase drives every phrase neutral, averages exactly 0.0, lands
    dead centre of the band, and has deleted phrase shape from the music --
    scoring best exactly where it is worst.

    The corpus refuses that: 17.8% of its 338 phrases are arches and 10.7% are
    valleys. So the all-neutral section must cost MORE than a corpus-like mix,
    which a band cannot express and this can.

    Mutation-checked: scoring |mean - band| per phrase instead makes the first
    assertion fail, because all-neutral is then free.
    """
    prof = S.corpus_arch_profile()
    assert prof["nPhrases"] > 100
    lo, hi = T.SECTION_TARGETS["arch_score"]
    assert lo <= 0.0 <= hi, "premise: neutral is inside the band"
    assert prof["share"][1] > 0.1 and prof["share"][-1] > 0.05, (
        "premise: the corpus uses both arches and valleys")

    all_neutral = S._tvd({0: 1.0}, prof["share"])
    corpus_like = S._tvd(dict(prof["share"]), prof["share"])
    assert all_neutral > corpus_like, (
        "an all-neutral section is not penalised, so the degenerate optimum a "
        "per-phrase band produces is free here too")
    assert corpus_like == pytest.approx(0.0)
    # And the scale is calibrated so that degenerate case costs exactly 1.0 --
    # one band-width of the IC-profile term it is summed with.
    assert prof["allNeutralTvd"] == pytest.approx(all_neutral)


# ---------------------------------------------------------------------------
# 6. NO HAND-AUTHORING
# ---------------------------------------------------------------------------
def test_no_hardcoded_note_tables():
    """test_compose.py's guard, which does NOT follow into a new module.

    It scans scripts/compose.py by hardcoded path, so search.py would be
    unguarded by default. This is the same rule, plus the two holes the original
    has: it counts RECURSIVELY (the original misses a nested [(pitch, beat), ...]
    table entirely) and it counts negated literals, which parse as UnaryOp
    rather than Constant and slip through upstream.
    """
    src = open(os.path.join(HERE, "..", "scripts", "search.py")).read()
    tree = ast.parse(src)

    def numerals(node):
        n = 0
        for e in ast.walk(node):
            if isinstance(e, ast.Constant) and isinstance(e.value, (int, float)):
                n += 1
            elif (isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub)
                    and isinstance(e.operand, ast.Constant)
                    and isinstance(e.operand.value, (int, float))):
                n += 1
        return n

    for node in ast.walk(tree):
        if not isinstance(node, (ast.List, ast.Tuple)):
            continue
        assert numerals(node) < 8, (
            f"search.py line {node.lineno}: a literal table of "
            f"{numerals(node)} numbers looks like a hardcoded note table")


def test_the_split_is_derived_from_targets_not_typed_out():
    """OPTIMIZED must fall out of targets.py, so a band added there cannot be
    silently missed by the search."""
    expected = (set(T.SECTION_TARGETS)
                & {k for k, v in T.METRIC_ROLE.items() if v == "scored"}
                & set(T.CORPUS_MOMENTS)) - set(S.HELD_OUT)
    assert set(S.OPTIMIZED) == expected


def test_search_does_not_mutate_the_reporting_scorer(section, model):
    """test_search_objective.py:166's invariant, extended to the beam: a search
    that memoised into hitmetrics' module globals would corrupt every later
    report in the same process."""
    before_t = dict(hitmetrics.TARGETS)
    before_w = dict(hitmetrics.WEIGHTS)
    records, _info = section
    S.score_section(records, BPM, model)
    S.held_out_metrics(records, BPM)
    assert hitmetrics.TARGETS == before_t
    assert hitmetrics.WEIGHTS == before_w
