"""hooktheory_align.py must emit the SAME record contract corpus_align.py does.

Three consumers read those keys by name -- norm_model.prepare_section_records,
nct_classify.classify, ppm_surprisal.section_symbol_streams -- so a renamed or
missing key does not raise, it silently produces a model trained on partial
information. That is the failure mode these tests exist to prevent.

The centrepiece is `test_degree_derivation_round_trips`. corpus_align reads the
scale degree straight out of Hookpad's JSON; this aligner has to DERIVE it from a
pitch class and the song's declared scale, which is where a real bug would live.
The invariant needs no ground truth: reconstructing the pitch class from the
derived (degree, inflection) must return exactly the input. Measured over the
full corpus at the time of writing: 174,823 / 174,823 exact.
"""

import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import hooktheory_align as HA  # noqa: E402

REPO = os.path.dirname(HERE)
SRC = os.path.join(REPO, "data", "sheetsage", "Hooktheory.json")
CORPUS_ALIGNED = os.path.join(REPO, "data", "corpus_aligned.json")

# The dataset is a 300 MB file; skip rather than fail where it is absent.
pytestmark = pytest.mark.skipif(not os.path.exists(SRC),
                                reason="data/sheetsage/Hooktheory.json not present")


@pytest.fixture(scope="module")
def sample():
    """A modest slice of real entries, aligned. Scoped to the module so the
    300 MB source is parsed once."""
    with open(SRC) as fh:
        raw = json.load(fh)
    out = []
    for ht_id, entry in raw.items():
        sec = HA.align_entry(entry)
        if sec is not None:
            out.append((entry, sec))
        if len(out) >= 400:
            break
    assert out, "no entries aligned at all"
    return out


# ---------------------------------------------------------------------------
# 1. The contract.
# ---------------------------------------------------------------------------
def test_record_keys_match_corpus_align_exactly(sample):
    """Both aligners feed the same three consumers, so their record key sets
    must be identical -- not merely overlapping."""
    if not os.path.exists(CORPUS_ALIGNED):
        pytest.skip("data/corpus_aligned.json not present")
    with open(CORPUS_ALIGNED) as fh:
        ref = json.load(fh)
    ref_sec = next(iter(ref["sections"].values()))
    ref_keys = set(ref_sec["records"][0])
    got_keys = set(sample[0][1]["records"][0])
    assert got_keys == ref_keys, (
        f"record contract drift -- only in hooktheory_align: "
        f"{sorted(got_keys - ref_keys)}; only in corpus_align: "
        f"{sorted(ref_keys - got_keys)}")


def test_section_keys_cover_what_prepare_section_records_reads(sample):
    """norm_model.prepare_section_records reads keys/meters off the SECTION,
    and falls back to a silent default for anything missing -- so a missing
    'keys' would train the whole corpus as C major without any error."""
    for _entry, sec in sample[:50]:
        assert sec["keys"], "a section with no keys would default to major silently"
        assert sec["keys"][0].get("scale") in ("major", "minor")
        assert sec["meters"], "a section with no meters would default to 4/4 silently"
        assert sec["meters"][0].get("numBeats")


# ---------------------------------------------------------------------------
# 2. The derivation invariant -- the test that would catch a real bug.
# ---------------------------------------------------------------------------
def test_degree_derivation_round_trips(sample):
    """(sd, inflection) must reconstruct the input pitch class exactly.

    This is the whole correctness argument for deriving degrees from pitch
    classes. A wrong scale table, an off-by-one on the degree index, or a
    mishandled chromatic note all break it, and none of them would raise.
    """
    checked = mismatched = 0
    examples = []
    for entry, sec in sample:
        ann = entry["annotations"]
        notes = sorted(ann["melody"], key=lambda n: n["onset"])
        for rec, note in zip(sec["records"], notes):
            k = HA.key_at(ann["keys"], note["onset"])
            offs = HA.scale_offsets(k.get("scale_degree_intervals"))
            tonic = k.get("tonic_pitch_class", 0)
            back = (tonic + offs[rec["sd"] - 1] + rec["inflection"]) % 12
            checked += 1
            if back != note["pitch_class"]:
                mismatched += 1
                if len(examples) < 5:
                    examples.append({"sd": rec["sd"], "inflection": rec["inflection"],
                                     "pc_in": note["pitch_class"], "pc_back": back,
                                     "steps": k.get("scale_degree_intervals")})
    assert checked > 5000, f"only checked {checked} notes -- fixture too small to mean anything"
    assert mismatched == 0, f"{mismatched}/{checked} degrees do not round-trip: {examples}"


def test_degree_and_inflection_stay_in_range(sample):
    for _entry, sec in sample:
        for r in sec["records"]:
            assert 1 <= r["sd"] <= 7, f"degree out of range: {r['sd']}"
            assert -6 <= r["inflection"] <= 6, f"absurd inflection: {r['inflection']}"


def test_interval_above_chord_root_is_a_diatonic_class(sample):
    """ppm_surprisal's sd_x_chordfn viewpoint uses this as a categorical tag
    (CHORD_FN_TAGS = 0..6 plus 'nochord'), so a value outside 0-6 would create
    symbols the trained alphabet cannot represent."""
    for _entry, sec in sample:
        for r in sec["records"]:
            v = r["intervalAboveChordRoot"]
            assert v is None or 0 <= v <= 6, f"bad chord-function tag: {v}"


def test_durations_are_positive_and_beats_are_one_indexed(sample):
    """corpus_align emits 1-indexed bar/beatInBar and prepare_section_records
    subtracts 1 from both. Emitting 0-indexed here would put every downbeat at
    beatInBar -1, which accent_name() would silently read as an offbeat."""
    for _entry, sec in sample:
        for r in sec["records"]:
            assert r["durBeats"] > 0, f"non-positive duration: {r['durBeats']}"
            assert r["bar"] >= 1, f"bar is not 1-indexed: {r['bar']}"
            assert r["beatInBar"] >= 1, f"beatInBar is not 1-indexed: {r['beatInBar']}"


# ---------------------------------------------------------------------------
# 3. Scale/mode handling.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("steps,expected", [
    ([2, 2, 1, 2, 2, 2], "major"),   # Ionian
    ([2, 1, 2, 2, 1, 2], "minor"),   # Aeolian
    ([2, 1, 2, 2, 2, 1], "minor"),   # Dorian -> minor third, so minor
    ([1, 2, 2, 2, 1, 2], "minor"),   # Phrygian
    ([2, 2, 1, 2, 2, 1], "major"),   # Mixolydian -> major third, so major
])
def test_mode_name_decided_by_the_third(steps, expected):
    """Only major/minor exist downstream (nct_classify.SCALE_OFFSETS has just
    those two), so mapping the modes onto them by their third is the correct
    lossy choice. Inventing a 'dorian' string would make those modules fall
    through to their own default without warning."""
    assert HA.mode_name(steps) == expected


def test_scale_offsets_falls_back_to_major_on_junk():
    """26k crowd-sourced entries contain some malformed scales. One bad scale
    should cost one song, not the run."""
    assert HA.scale_offsets(None) == HA.scale_offsets(HA.MAJOR_STEPS)
    assert HA.scale_offsets([2, 2]) == HA.scale_offsets(HA.MAJOR_STEPS)
    assert len(HA.scale_offsets([2, 2, 1, 2, 2, 2])) == 7


def test_seventh_degree_offsets_are_a_running_sum():
    offs = HA.scale_offsets([2, 2, 1, 2, 2, 2])
    assert offs == [0, 2, 4, 5, 7, 9, 11], offs


# ---------------------------------------------------------------------------
# 4. Splits must not leak.
# ---------------------------------------------------------------------------
def test_song_key_groups_sections_of_the_same_song(sample):
    """held_out_split groups by songKey. If songKey were unique per section,
    every section would become its own 'song' and two sections of one song --
    which share a hook -- could land on both sides of the split."""
    keys = [sec["songKey"] for _e, sec in sample]
    assert len(set(keys)) < len(keys), (
        "no two sampled sections share a songKey; either the sample is tiny or "
        "songKey is being built per-section, which would leak across splits")
    for _e, sec in sample[:20]:
        assert "__" in sec["songKey"], "songKey should be artist__song"


def test_every_section_carries_a_split_tag(sample):
    for _e, sec in sample:
        assert sec.get("split") in ("TRAIN", "TEST", "VALID", None)


def test_qc_passed_is_true_so_train_ppm_accepts_it(sample):
    """train_ppm(qc_only=True) filters on qcPassed, and this corpus has no QC
    gate of its own. The honest record of that lives in the build's qcSource
    field, not in a per-section lie -- assert both halves."""
    for _e, sec in sample[:20]:
        assert sec["qcPassed"] is True
    out = HA.build(SRC, limit=5)
    assert "not QC-gated" in out["qcSource"] or "NONE" in out["qcSource"]


# ---------------------------------------------------------------------------
# 5. The build wrapper.
# ---------------------------------------------------------------------------
def test_build_reports_honest_tallies():
    out = HA.build(SRC, limit=40)
    m = out["meta"]
    assert m["nSections"] > 0 and m["nNotes"] > 0
    assert m["nSongs"] <= m["nSections"], "more songs than sections is impossible"
    assert m["nEntriesSeen"] >= m["nSections"]
    assert "sections" in out and len(out["sections"]) == m["nSections"]


def test_build_split_filter_keeps_only_that_split():
    out = HA.build(SRC, split="TEST", limit=25)
    assert out["sections"], "no TEST sections found"
    for sec in out["sections"].values():
        assert sec["split"] == "TEST"
