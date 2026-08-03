"""Tests for scripts/qc_theorytab.py — the corpus QC gates.

The governing property under test is the one stated in qc_theorytab.py's module
docstring and audited in reports/qc_gate_audit.md:

    A hard gate may only detect a TRANSCRIPTION ARTIFACT.
    A hard gate may NOT encode MUSICAL TASTE.

So alongside ordinary unit tests, several tests below are explicitly
*anti-regression tests for genre bias*: they assert that sparse ballads, rap
with no sung chorus, and songs whose transcriber used unusual section names are
admissible, because those were the exact failure modes of the previous gates.
"""

import json
import os
import sys

import pretty_midi
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))

import qc_theorytab as qc  # noqa: E402


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def make_melody(pitches_starts, dur=0.4):
    inst = pretty_midi.Instrument(program=53, name="melody")
    for p, s in pitches_starts:
        inst.notes.append(pretty_midi.Note(velocity=100, pitch=p, start=s, end=s + dur))
    return inst


def make_sections(spans):
    return [{"start_beat_global_s": a, "end_beat_global_s": b} for a, b in spans]


def write_tab(tmp_path, name, onsets, bpm=120, num_beats=4, beat_unit=1, dur=0.5):
    """Minimal unwrapped Hookpad JSON with melody onsets on a beat grid."""
    jd = {
        "tempos": [{"beat": 1, "bpm": bpm}],
        "meters": [{"beat": 1, "numBeats": num_beats, "beatUnit": beat_unit}],
        "keys": [{"beat": 1, "tonic": "C", "scale": "major"}],
        "notes": [{"sd": "1", "octave": 0, "beat": b, "duration": dur} for b in onsets],
        "chords": [],
        "endBeat": (max(onsets) + dur) if onsets else 1,
    }
    p = tmp_path / name
    p.write_text(json.dumps(jd))
    return str(p)


# ---------------------------------------------------------------------------
# bpm_gate — advisory, meter-aware
# ---------------------------------------------------------------------------
def test_bpm_gate_skips_without_metadata():
    status, reason, meta = qc.bpm_gate([120.0], "")
    assert status == "skip" and meta is None
    assert qc.bpm_gate([120.0], None)[0] == "skip"
    assert qc.bpm_gate([120.0], "not-a-number")[0] == "skip"


def test_bpm_gate_matches_exact_and_binary_folds():
    assert qc.bpm_gate([120.0], "120")[0] == "match"
    assert qc.bpm_gate([240.0], "120")[0] == "match"   # double-time notation
    assert qc.bpm_gate([60.0], "120")[0] == "match"    # half-time notation


def test_bpm_gate_accepts_any_section_not_just_the_first():
    """A song with a genuine metric modulation must not fail because its FIRST
    section happens to be the one notated at the other tempo."""
    status, reason, _ = qc.bpm_gate([(200.0, False), (105.0, False)], "105")
    assert status == "match"


def test_bpm_gate_compound_meter_licenses_three_two_fold():
    """Beautiful Things regression: a 6/8 section notated at 70 dotted-beats is
    the same pulse as a published 105 BPM. The old gate only knew x2 / /2 folds
    and so called a correct transcription a tempo error."""
    status, reason, _ = qc.bpm_gate([(70.0, True)], "105")
    assert status == "match"
    assert "compound" in reason


def test_bpm_gate_does_not_license_three_two_for_simple_meter():
    """The compound fold must be conditioned on the meter, otherwise it would
    silently widen the check for ordinary 4/4 songs."""
    assert qc.bpm_gate([(70.0, False)], "105")[0] == "mismatch"


def test_bpm_gate_reports_mismatch_but_is_advisory_only():
    status, reason, _ = qc.bpm_gate([(133.0, False)], "105")
    assert status == "mismatch"
    assert "advisory" in reason
    # and the status vocabulary must never be the hard-gate word "fail"
    assert status != "fail"


# ---------------------------------------------------------------------------
# section_coverage_gate — vocabulary neutral
# ---------------------------------------------------------------------------
def test_section_coverage_accepts_rap_with_no_chorus_section():
    """Not Like Us regression: Intro + Verse, no sung chorus. The old gate
    required a section NAMED chorus and so excluded rap by construction."""
    rows = [{"section_name": "Intro"}, {"section_name": "Verse"}]
    mel = make_melody([(60, 0.5), (62, 1.0), (64, 5.0), (65, 6.0)])
    status, reason = qc.section_coverage_gate(rows, make_sections([(0, 4), (4, 8)]), mel)
    assert status == "pass"


def test_section_coverage_accepts_song_never_labelled_verse():
    """Exes regression: Pre-Chorus / Chorus / Chorus Lead-Out. Rejecting this
    was a labeling artifact — a transcriber's naming choice, not a musical fact."""
    rows = [{"section_name": "Pre-Chorus"}, {"section_name": "Chorus"},
            {"section_name": "Chorus Lead-Out"}]
    mel = make_melody([(60, 0.5), (62, 4.5), (64, 8.5)])
    status, _ = qc.section_coverage_gate(rows, make_sections([(0, 4), (4, 8), (8, 12)]), mel)
    assert status == "pass"


def test_section_coverage_is_indifferent_to_section_names():
    """Property: renaming every section must not change the verdict."""
    spans = make_sections([(0, 4), (4, 8)])
    mel = make_melody([(60, 0.5), (62, 5.0)])
    a = qc.section_coverage_gate(
        [{"section_name": "Verse"}, {"section_name": "Chorus"}], spans, mel)[0]
    b = qc.section_coverage_gate(
        [{"section_name": "Hook"}, {"section_name": "Zzzz"}], spans, mel)[0]
    c = qc.section_coverage_gate(
        [{"section_name": ""}, {"section_name": "サビ"}], spans, mel)[0]
    assert a == b == c == "pass"


def test_section_coverage_rejects_single_section_excerpt():
    """The gate's one legitimate purpose: an excerpt must be a multi-part song
    sample, not a single looped phrase."""
    rows = [{"section_name": "Chorus"}]
    mel = make_melody([(60, 0.5), (62, 1.0)])
    status, _ = qc.section_coverage_gate(rows, make_sections([(0, 4)]), mel)
    assert status == "fail"


def test_section_coverage_ignores_sections_with_no_melody():
    """A named-but-empty section is not structural coverage."""
    rows = [{"section_name": "Verse"}, {"section_name": "Instrumental"}]
    mel = make_melody([(60, 0.5), (62, 1.0)])   # all notes land in section 1
    status, _ = qc.section_coverage_gate(rows, make_sections([(0, 4), (4, 8)]), mel)
    assert status == "fail"


# ---------------------------------------------------------------------------
# spacing_gate — replaces the genre-selecting density floor
# ---------------------------------------------------------------------------
def test_spacing_gate_agrees_with_published_value(tmp_path):
    p = write_tab(tmp_path, "a.json", [1, 2, 3, 4, 5])      # 1.0 beats/note
    ok, reason, detail = qc.spacing_gate([p], {"beats_per_note": 1.0})
    assert ok and detail["our_bpn"] == pytest.approx(1.0)


def test_spacing_gate_catches_dropped_notes(tmp_path):
    """The real artifact mode: half the notes missing doubles the spacing."""
    p = write_tab(tmp_path, "a.json", [1, 3, 5, 7, 9])      # 2.0 beats/note
    ok, reason, _ = qc.spacing_gate([p], {"beats_per_note": 1.0})
    assert not ok and "off" in reason


def test_spacing_gate_catches_doubled_notes(tmp_path):
    p = write_tab(tmp_path, "a.json", [1, 1.5, 2, 2.5, 3])  # 0.5 beats/note
    assert not qc.spacing_gate([p], {"beats_per_note": 1.0})[0]


def test_spacing_gate_admits_a_slow_sparse_ballad(tmp_path):
    """THE central anti-genre-bias test. A ballad with one note every two beats
    at a slow tempo was rejected by the old `1.5-5.0 notes/s` floor. If
    Hooktheory's own published spacing agrees with ours, it is a faithful
    transcription and must be admitted regardless of how sparse it sounds."""
    p = write_tab(tmp_path, "ballad.json", [1, 3, 5, 7, 9, 11], bpm=60)
    ok, _, _ = qc.spacing_gate([p], {"beats_per_note": 2.0})
    assert ok


def test_spacing_gate_is_tempo_invariant(tmp_path):
    """Property: the gate works in the BEAT domain, so re-notating the identical
    music at a different tempo must not change the verdict. The old notes/second
    floor failed exactly this property, which is why it behaved as a genre filter."""
    slow = write_tab(tmp_path, "slow.json", [1, 2, 3, 4, 5], bpm=60)
    fast = write_tab(tmp_path, "fast.json", [1, 2, 3, 4, 5], bpm=180)
    ps = {"beats_per_note": 1.0}
    assert qc.spacing_gate([slow], ps)[0] == qc.spacing_gate([fast], ps)[0] is True


def test_spacing_gate_fallback_when_no_published_stat(tmp_path):
    p = write_tab(tmp_path, "a.json", [1, 2, 3, 4, 5])
    ok, reason, detail = qc.spacing_gate([p], None)
    assert ok and detail["pub_bpn"] is None
    assert "low-confidence" in reason


def test_spacing_gate_fallback_catches_degenerate_dump(tmp_path):
    """All onsets stacked on one beat -> zero spacing -> gross artifact."""
    p = write_tab(tmp_path, "a.json", [1, 1, 1, 1, 1])
    assert not qc.spacing_gate([p], None)[0]


def test_melody_ioi_beats_is_pooled_per_section(tmp_path):
    """Cross-section gaps must not be counted as inter-onset intervals."""
    a = write_tab(tmp_path, "a.json", [1, 2, 3])
    b = write_tab(tmp_path, "b.json", [1, 2, 3])
    assert qc.melody_ioi_beats([a, b]) == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# melody_sanity_gate
# ---------------------------------------------------------------------------
def test_melody_sanity_has_no_absolute_density_floor(tmp_path):
    """Regression guard for the audited bug. A sparse melody whose spacing and
    range both agree with Hooktheory must PASS, however low its notes/second."""
    onsets = [1 + 2 * i for i in range(60)]                 # 2.0 beats/note
    p = write_tab(tmp_path, "sparse.json", onsets, bpm=60)
    mel = make_melody([(60 + (i % 13), 2.0 * i) for i in range(60)])
    page = {"beats_per_note": 2.0, "melody_range": "C4 - C5"}
    status, reason, detail = qc.melody_sanity_gate(mel, [p], make_sections([(0, 120)]), page)
    assert status == "pass", reason
    assert detail["density"] < 1.5          # would have failed the old floor
    assert "density" not in reason.split("not gated")[0] or "not gated" in reason


def test_melody_sanity_rejects_too_few_notes(tmp_path):
    p = write_tab(tmp_path, "few.json", [1, 2, 3, 4, 5])
    mel = make_melody([(60, 0.5 * i) for i in range(5)])
    status, reason, _ = qc.melody_sanity_gate(mel, [p], make_sections([(0, 10)]),
                                              {"beats_per_note": 1.0, "melody_range": "C4 - C4"})
    assert status == "fail" and "n_notes" in reason


def test_melody_sanity_rejects_empty_melody(tmp_path):
    p = write_tab(tmp_path, "e.json", [])
    status, reason, _ = qc.melody_sanity_gate(make_melody([]), [p], make_sections([(0, 10)]), None)
    assert status == "fail" and "no melody notes" in reason


def test_melody_sanity_rejects_range_disagreeing_with_publisher(tmp_path):
    """An octave-error style artifact: our span is far wider than published."""
    onsets = [1 + i for i in range(60)]
    p = write_tab(tmp_path, "r.json", onsets)
    mel = make_melody([(40 + (i % 40), 0.5 * i) for i in range(60)])   # ~39st span
    status, reason, _ = qc.melody_sanity_gate(
        mel, [p], make_sections([(0, 30)]), {"beats_per_note": 1.0, "melody_range": "C4 - C5"})
    assert status == "fail" and "pitch_range" in reason


# ---------------------------------------------------------------------------
# confidence score
# ---------------------------------------------------------------------------
def test_confidence_perfect_agreement_scores_high():
    r = {"xval_detail": {"range_off": 0.0, "spacing_off": 0.0,
                         "interval_l1": 0.0, "duration_l1": 0.0},
         "n_contrib": 5, "trust_flag": False, "voice_flag": False, "bpm_status": "match"}
    assert qc.confidence_score(r) > 0.95


def test_confidence_penalises_single_contributor():
    base = {"xval_detail": {"range_off": 0.0, "spacing_off": 0.0,
                            "interval_l1": 0.0, "duration_l1": 0.0},
            "n_contrib": 3, "trust_flag": False, "voice_flag": False, "bpm_status": "match"}
    lone = dict(base, n_contrib=1, trust_flag=True)
    assert qc.confidence_score(lone) < qc.confidence_score(base)


def test_confidence_drops_as_disagreement_grows():
    def score(off):
        return qc.confidence_score({
            "xval_detail": {"range_off": off, "spacing_off": off,
                            "interval_l1": off, "duration_l1": off},
            "n_contrib": 3, "trust_flag": False, "voice_flag": False, "bpm_status": "match"})
    assert score(0.0) > score(0.05) > score(0.15) > score(0.5)


def test_confidence_is_bounded():
    r = {"xval_detail": {"range_off": 9.0, "spacing_off": 9.0,
                         "interval_l1": 9.0, "duration_l1": 9.0},
         "n_contrib": 1, "trust_flag": True, "voice_flag": True, "bpm_status": "mismatch"}
    assert 0.0 <= qc.confidence_score(r) <= 1.0


# ---------------------------------------------------------------------------
# end-to-end evidence: the shipped QC artifacts
# ---------------------------------------------------------------------------
CROSSVAL = os.path.join(REPO, "data", "qc_crossval.json")


@pytest.mark.skipif(not os.path.exists(CROSSVAL), reason="run scripts/qc_theorytab.py first")
def test_every_admitted_song_has_positive_independent_evidence():
    """No song may be admitted merely because a gate went quiet. Each one must
    carry an affirmative cross-check against Hooktheory's published stats."""
    for r in json.load(open(CROSSVAL)):
        if not r.get("hard_pass"):
            continue
        xv = r["xval_detail"]
        assert xv.get("range_off") is not None, f"{r['song']}: no published range cross-check"
        assert xv["range_off"] <= qc.CROSS_VAL_TOL, r["song"]
        assert r["sanity_detail"].get("pub_bpn"), f"{r['song']}: no published spacing cross-check"
        assert r["sanity_detail"]["spacing_off"] <= qc.SPACING_TOL, r["song"]
        assert r["sanity_detail"]["n_notes"] >= qc.MIN_NOTES, r["song"]


@pytest.mark.skipif(not os.path.exists(CROSSVAL), reason="run scripts/qc_theorytab.py first")
def test_previously_density_rejected_songs_are_admitted():
    """The six songs the old genre floor excluded as a class."""
    want = {"Beautiful Things", "Die with a Smile", "Ordinary",
            "End of Beginning", "What Was I Made For?", "Kill Bill"}
    got = {r["song"] for r in json.load(open(CROSSVAL)) if r.get("hard_pass")}
    assert want <= got, want - got


@pytest.mark.skipif(not os.path.exists(CROSSVAL), reason="run scripts/qc_theorytab.py first")
def test_previously_name_rejected_songs_are_admitted():
    want = {"Not Like Us", "Exes"}
    got = {r["song"] for r in json.load(open(CROSSVAL)) if r.get("hard_pass")}
    assert want <= got, want - got


@pytest.mark.skipif(not os.path.exists(CROSSVAL), reason="run scripts/qc_theorytab.py first")
def test_ear_check_boxes_are_not_silently_ticked():
    """Nothing in the pipeline may ever mark the corpus verified without a human
    actually listening.

    On 2026-08-02 a human actually listened -- to the six lowest-confidence
    songs, which is what `scripts/ear_check.py` cuts. So this guard now defends
    two things rather than one, and the second is the one that will rot:

    1. No ticked checkbox, ever. The 434-checkbox revision of this report is why
       the rule exists, and prose beats a checkbox for a verdict that needs a
       hedge in it.
    2. The report must still say the corpus is UNVERIFIED BY EAR, because 24 of
       its 30 songs have never been heard. Six reviewed songs is evidence about
       six songs. The failure this asserts against is the natural next edit:
       someone reads "ear check: done" in a commit log and promotes a partial
       review to a clean bill of health for the whole corpus.

    If the remaining 24 are ever reviewed, delete the second assertion and say
    so in DECISIONS.md -- do not weaken it to keep a green suite.
    """
    report = open(os.path.join(REPO, "data", "qc_report.md")).read()
    assert "[x]" not in report.lower()
    assert "UNVERIFIED BY EAR" in report
    # The recorded verdict must survive too: a later edit that drops it turns
    # the line above back into a claim nobody checked.
    assert "Recorded verdict" in report, (
        "the 2026-08-02 ear-check verdict has been removed from qc_report.md; "
        "it is the only direct evidence any of this corpus matches a recording")
