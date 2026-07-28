#!/usr/bin/env python3
"""
tests/test_form.py -- acceptance gate for scripts/form.py, the ROADMAP 4.1/4.3
song plan.

The load-bearing test is test_corpus_cannot_supply_section_sequences. ROADMAP
4.1 says to sample section sequences from the corpus; this module does not,
because the corpus has none -- Theorytab publishes one tab per DISTINCT section,
so a song with three choruses contributes one "Chorus" entry and no song in the
set repeats a label. That is the justification for FORM_TEMPLATES being a
literal convention table instead of a derivation, and if a future corpus ever
does carry playback order, that test starts failing and says so.

The rest guards the split between what is measured here and what is asserted:
lengths, inventory rates and cadence landings come from the corpus at run time;
order and repeat counts do not.
"""
import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import form  # noqa: E402

CORPUS = os.path.join(HERE, "..", "data", "corpus_aligned.json")
SIDECARS = os.path.join(HERE, "..", "data", "validated_midis")
needs_corpus = pytest.mark.skipif(not os.path.exists(CORPUS),
                                  reason="corpus_aligned.json not present")
needs_sidecars = pytest.mark.skipif(not os.path.isdir(SIDECARS),
                                    reason="validated_midis/ not present")


@pytest.fixture(scope="module")
def lengths():
    return form.corpus_section_lengths()


@pytest.fixture(scope="module")
def cadence():
    return form.corpus_cadence_profile()


# ---------------------------------------------------------------------------
# 1. What the corpus cannot say
# ---------------------------------------------------------------------------
@needs_sidecars
def test_corpus_cannot_supply_section_sequences():
    """The measurement that decides this module's whole shape.

    If this ever fails, the corpus has gained playback order and
    FORM_TEMPLATES should be replaced by a derivation from it.
    """
    rep = form.corpus_form_repeats()
    assert rep["nSongs"] >= 25, "expected the 30-song QC corpus"
    assert rep["nWithRepeatedLabel"] == 0, (
        "a song now repeats a section label -- the sidecars may carry real "
        "playback order, in which case sample_form() should derive from it")
    assert rep["canSampleSequences"] is False


@needs_sidecars
def test_section_labels_are_parsed_from_the_basename_not_the_dead_path():
    """The sidecars store absolute paths into a `handoff/` directory that does
    not exist on any current machine. Resolving one would fail; only the
    basename is meaningful."""
    assert form._label_of(
        "/gone/handoff/data/theorytab_raw/artist__song__Pre-Chorus__abc.json"
    ) == "Pre-Chorus"
    assert form._label_of("") == "Other"
    # A basename without the artist__song__Label__hash shape carries no section
    # label, so it must not be mistaken for one.
    assert form._label_of("nounderscores.json") == "Other"


@needs_sidecars
def test_section_inventory_rates_are_plausible(   ):
    """The inventory question IS answerable, and is what the optional-section
    reasoning in FORM_TEMPLATES rests on."""
    r = form.corpus_section_rates()
    assert r["nSongs"] >= 25
    assert r["rate"]["Chorus"] > 0.8
    assert r["rate"]["Verse"] > 0.8
    assert 0.2 < r["rate"]["Bridge"] < 0.8
    for lab, share in r["rate"].items():
        assert 0.0 < share <= 1.0, lab


# ---------------------------------------------------------------------------
# 2. Lengths
# ---------------------------------------------------------------------------
@needs_corpus
def test_section_lengths_are_measured_per_type(lengths):
    assert "Chorus" in lengths and "Verse" in lengths
    for lab, row in lengths.items():
        assert row["n"] >= 1
        assert row["p25"] <= row["median"] <= row["p75"], lab
        assert row["p25"] >= 1


@needs_corpus
def test_the_modal_section_is_eight_bars(lengths):
    """8 bars is the modal length overall; the form sampler's DEFAULT_BARS
    fallback is that number and must not drift from it."""
    import collections
    modes = collections.Counter()
    for row in lengths.values():
        modes[row["mode"]] += row["n"]
    assert modes.most_common(1)[0][0] == form.DEFAULT_BARS


@needs_corpus
def test_sampled_lengths_are_whole_cells(lengths):
    """The motif layer works in 2-bar cells; a section that is not a whole
    number of them leaves a ragged cell it cannot develop."""
    rng = random.Random(7)
    for _ in range(200):
        for lab in ("Verse", "Chorus", "Bridge", "Pre-Chorus"):
            n = form._length_for(lab, lengths, rng)
            assert n % form.CELL_BARS == 0, (lab, n)
            assert n >= form.CELL_BARS


def test_length_falls_back_for_an_unknown_type():
    assert form._length_for("NoSuchSection", {}, random.Random(0)) == \
        form.DEFAULT_BARS


# ---------------------------------------------------------------------------
# 3. Cadence -- ROADMAP 4.3
# ---------------------------------------------------------------------------
@needs_corpus
def test_cadence_profile_shares_are_distributions(cadence):
    for lab, row in cadence["byLabel"].items():
        assert sum(row["share"].values()) == pytest.approx(1.0), lab
        assert set(row["share"]) == set(range(1, 8)), lab


@needs_corpus
def test_the_tonic_triad_dominates_but_does_not_rule(cadence):
    """ROADMAP 4.3's direction is right; its certainty is not. If this ever
    reached 1.0 the 'rule' would be real -- it is 0.67."""
    share = cadence["byLabel"]["ALL"]["share"]
    triad = sum(share[d] for d in (1, 3, 5))
    assert 0.55 < triad < 0.8, triad


@needs_corpus
def test_degree_six_outranks_degree_five_and_the_plan_omits_it(cadence):
    """The specific way ROADMAP 4.3's taxonomy is incomplete. Degree 6 -- the
    deceptive landing -- appears in neither its '1/3/5' nor its '2/7', and it
    is more common than degree 5."""
    share = cadence["byLabel"]["ALL"]["share"]
    assert share[6] > share[5], (share[6], share[5])
    assert share[6] > 0.10


@needs_corpus
def test_the_pre_chorus_hangs_on_the_dominant(cadence):
    """The strongest single cadence finding: the pre-chorus's textbook job --
    withhold resolution so the chorus can supply it -- falling out of a
    measurement that was not looking for it."""
    pc = cadence["byLabel"].get("Pre-Chorus")
    if not pc or pc["n"] < form.MIN_CADENCE_N:
        pytest.skip("too few pre-chorus phrases in this corpus")
    assert pc["share"][5] > pc["share"][1], \
        "pre-chorus phrases should land on 5 more often than on 1"
    assert pc["share"][5] >= 0.25


@needs_corpus
def test_the_chorus_closes_hardest(cadence):
    ch = cadence["byLabel"].get("Chorus")
    if not ch or ch["n"] < form.MIN_CADENCE_N:
        pytest.skip("too few chorus phrases")
    assert ch["share"][1] > cadence["byLabel"]["ALL"]["share"][1]


@needs_corpus
def test_cadence_targets_pool_a_thin_label(cadence):
    """A caller silently getting the pooled average when it asked for a Solo is
    the quiet substitution this repo keeps finding, so `source` reports it."""
    out = form.cadence_targets("Solo", cadence)
    assert out["source"] == "ALL"
    assert out["requested"] == "Solo"


@needs_corpus
def test_cadence_targets_use_the_label_when_it_is_thick_enough(cadence):
    out = form.cadence_targets("Verse", cadence)
    assert out["source"] == "Verse"
    assert out["n"] >= form.MIN_CADENCE_N


@needs_corpus
def test_cadence_weights_never_hard_prohibit_a_degree(cadence):
    """A target, not a filter. Some labels have a measured 0.0% on some degree
    from a 35-phrase sample; melody_gen's CADENCE_FLOOR is what stops that
    becoming a prohibition, and this pins that the weights themselves stay a
    distribution rather than a mask."""
    import melody_gen
    for lab in ("Verse", "Chorus", "Pre-Chorus"):
        w = form.cadence_targets(lab, cadence)["weights"]
        for d in range(1, 8):
            assert w[d] + melody_gen.CADENCE_FLOOR > 0


# ---------------------------------------------------------------------------
# 4. sample_form
# ---------------------------------------------------------------------------
@needs_corpus
def test_sample_form_is_deterministic_per_seed(lengths):
    a = form.sample_form(random.Random(3), lengths=lengths)
    b = form.sample_form(random.Random(3), lengths=lengths)
    assert a == b


@needs_corpus
def test_slots_tile_the_song_without_gaps_or_overlap(lengths):
    for seed in range(8):
        slots = form.sample_form(random.Random(seed), lengths=lengths)
        bar = 0
        for s in slots:
            assert s["startBar"] == bar, s
            bar += s["bars"]


@needs_corpus
def test_a_repeat_has_the_same_length_as_its_statement(lengths):
    """Without this a varied repeat one cell longer than its statement cannot
    be compared to it cell-for-cell, and the motivic-relation measurement has
    nothing to align."""
    for seed in range(8):
        for s in form.sample_form(random.Random(seed), lengths=lengths):
            if s["variant"] == 0:
                continue
            base = next(x for x in form.sample_form(random.Random(seed),
                                                    lengths=lengths)
                        if x["materialId"] == s["materialId"]
                        and x["variant"] == 0)
            assert s["bars"] == base["bars"]


@needs_corpus
def test_choruses_are_literal_and_verses_are_varied(lengths):
    slots = form.sample_form(random.Random(0), "verse-chorus", lengths=lengths)
    chorus = [s for s in slots if s["label"] == "Chorus"]
    verse = [s for s in slots if s["label"] == "Verse"]
    assert len(chorus) >= 2 and all(s["literal"] for s in chorus)
    assert len(verse) >= 2 and not any(s["literal"] for s in verse)


@needs_corpus
def test_every_template_repeats_its_chorus(lengths):
    """The Phase 4 exit criterion needs more than one chorus to be identical
    ACROSS. A template with a single chorus makes it unreachable."""
    for name in form.FORM_TEMPLATES:
        slots = form.sample_form(random.Random(0), name, lengths=lengths)
        n = sum(1 for s in slots if s["label"] == "Chorus")
        assert n >= 2, f"{name} has {n} chorus slots"


@needs_corpus
def test_variants_are_numbered_from_zero_per_material(lengths):
    for seed in range(5):
        slots = form.sample_form(random.Random(seed), lengths=lengths)
        by = {}
        for s in slots:
            by.setdefault(s["materialId"], []).append(s["variant"])
        for mid, vs in by.items():
            assert vs == list(range(len(vs))), (mid, vs)


def test_unknown_template_is_rejected_by_name():
    with pytest.raises(ValueError, match="unknown form template"):
        form.sample_form(random.Random(0), "no-such-form", lengths={})


def test_templates_declare_their_tier():
    """The order and the repeat counts are convention, and the table has to
    keep saying so -- that is the honesty this module trades on."""
    for name, (seq, tier, note) in form.FORM_TEMPLATES.items():
        assert tier == "convention", name
        assert note and len(note) > 20, name
        assert seq and all(isinstance(x, str) for x in seq)
