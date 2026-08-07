#!/usr/bin/env python3
"""
tests/test_hitmetrics_footguns.py -- pins the DOCUMENTED footguns and
silent-fallback behaviour of scripts/hitmetrics.py.

These are not "this is how it should work" tests. Several of the behaviours
pinned here are arguably wrong (see the per-test comments); the point is to
make them VISIBLE and to fail loudly the moment they silently change, rather
than to enforce a "correct" contract. A future deliberate fix to
hitmetrics.py should show up as a red test here, not as silent drift.

Do not edit scripts/hitmetrics.py from this file.
"""
import builtins
import json
import os
import sys
from unittest.mock import mock_open, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import hitmetrics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from midi_helpers import make_pm, add_track, seq_notes, write_midi_to


# ===========================================================================
# FOOTGUN 1 -- pick_melody_track() trusts a literal name "melody"
# unconditionally (hitmetrics.py:206-225): the `named` branch has NO
# note-count floor and NO is_drum check, both of which apply only to the
# heuristic fallback path.
# ===========================================================================

def test_named_single_note_beats_unnamed_thirty_note_track():
    # hitmetrics.py:211-213 -- `named = [i for i in pm.instruments if
    # i.name == "melody"]; if named: return named[0]` runs before the >=8
    # note floor is ever checked. A 1-note "melody" track beats a
    # well-formed 30-note unnamed track purely on the name string.
    pm = make_pm()
    named = add_track(pm, "melody", [(60, 0.0, 0.2)])
    add_track(pm, "", seq_notes([64] * 30, step=0.25))
    result = hitmetrics.pick_melody_track(pm)
    assert result is named
    assert len(result.notes) == 1


def test_named_melody_drum_track_still_returned():
    # hitmetrics.py:211-213 -- the `named` list comprehension has no
    # `is_drum` filter at all (unlike the heuristic branch's `if
    # inst.is_drum or len(inst.notes) < 8: continue`). A drum-flagged
    # track literally named "melody" is returned as-is.
    pm = make_pm()
    named = add_track(pm, "melody", [(60, 0.0, 0.2)], is_drum=True)
    result = hitmetrics.pick_melody_track(pm)
    assert result is named
    assert result.is_drum is True


def test_named_melody_zero_notes_still_returned_and_melody_metrics_survives():
    # hitmetrics.py:211-213 again -- an empty "melody" track passes
    # straight through pick_melody_track with no note-count check at all
    # (0 < 8, yet the floor never applies on the named path). Downstream,
    # melody_metrics() must not raise on an empty note list: pitches/onsets
    # become empty arrays, the interval block is skipped, and the arch-score
    # phrase loop's `bounds` degenerates to `[0]` with no segment long
    # enough to score.
    #
    # This test used to pin an ALL-ZERO dict and its own comment called that
    # the footgun -- "it quietly returns an all-zero dict instead of ever
    # surfacing 'there was no melody here'". The five interval metrics are
    # now OMITTED rather than zeroed, which is what surfacing it looks like:
    # search_objective.band_hinge skips absent metrics by contract and scores
    # fake ones, so on a one-note fragment the old placeholder was 71% of the
    # whole objective (10.216 of 14.335). See melody_metrics' own comment.
    #
    # What survives unchanged, and is what this test is really for: an empty
    # melody must not RAISE, and n_melody_notes must still say 0 rather than
    # the caller having to infer it from an absence.
    pm = make_pm()
    named = add_track(pm, "melody", [])
    result = hitmetrics.pick_melody_track(pm)
    assert result is named
    assert len(result.notes) == 0

    metrics, mono = hitmetrics.melody_metrics(result)
    assert mono == []
    assert metrics == {
        "n_melody_notes": 0,
        "pct_articulate_notes": 0.0,
        "arch_score": 0.0,
    }
    for absent in ("pct_stepwise_or_repeat", "pct_repeated_notes",
                   "pitch_range_semitones", "mean_abs_interval",
                   "leap_anomaly_count"):
        assert absent not in metrics, (
            f"{absent} came back for a melody with no notes; an absent metric "
            f"is skipped by band_hinge and a fake one is scored")


def test_heuristic_picks_highest_mean_pitch_excluding_short_and_drum_tracks():
    # hitmetrics.py:214-225 -- when no track is named "melody", the
    # heuristic applies: highest mean pitch among non-drum tracks with
    # >= 8 notes wins (`cands.sort(key=lambda c: (-mean_pitch, -count))`).
    # This track deliberately gives the highest-pitched candidates a
    # disqualifying property each, to prove both filters are actually
    # applied rather than the sort just happening to pick correctly:
    #   - `seven` has the single highest pitch (90) but only 7 notes (<8 floor)
    #   - `drum` has an even higher pitch (100) and 10 notes, but is_drum=True
    #   - `high` (pitch 80) is the correct winner among ELIGIBLE candidates
    #   - `low` (pitch 50) is eligible but loses on mean pitch
    pm = make_pm()
    low = add_track(pm, "", seq_notes([50] * 10, step=0.25))
    high = add_track(pm, "", seq_notes([80] * 10, step=0.25))
    seven = add_track(pm, "", seq_notes([90] * 7, step=0.25))
    drum = add_track(pm, "", seq_notes([100] * 10, step=0.25), is_drum=True)

    result = hitmetrics.pick_melody_track(pm)
    assert result is high
    assert result is not low
    assert result is not seven
    assert result is not drum


def test_no_eligible_tracks_returns_none_and_analyze_raises_systemexit(tmp_path):
    # hitmetrics.py:220-221 -- `if not cands: return None`, and
    # analyze() (hitmetrics.py:764-766) turns that None into a raw
    # SystemExit with a fixed, documented message rather than a typed
    # exception -- callers of analyze() (e.g. any script driving this as
    # a library, not just the CLI) get a SystemExit propagating out of
    # ordinary function-call code.
    pm = make_pm()
    add_track(pm, "", seq_notes([60] * 3, step=0.25))  # 3 notes, below the 8 floor
    assert hitmetrics.pick_melody_track(pm) is None

    path = write_midi_to(pm, tmp_path, "no_melody.mid")
    with pytest.raises(SystemExit, match=r"No suitable melody track found"):
        hitmetrics.analyze(path)


def test_capital_m_melody_falls_through_to_heuristic():
    # hitmetrics.py:211 -- `i.name == "melody"` is a case-sensitive exact
    # match. "Melody" (capital M) does NOT hit the named fast-path at all
    # and falls through to the heuristic, where its lone note also fails
    # the >=8 note floor -- so it loses to an unnamed, eligible track. This
    # is a real sharp edge: a near-miss track name silently gets no special
    # treatment whatsoever.
    pm = make_pm()
    almost_named = add_track(pm, "Melody", [(60, 0.0, 0.2)])
    heuristic_winner = add_track(pm, "", seq_notes([80] * 10, step=0.25))

    result = hitmetrics.pick_melody_track(pm)
    assert result is heuristic_winner
    assert result is not almost_named


# ===========================================================================
# FOOTGUN 2 -- the `override` index has NO bounds check
# (hitmetrics.py:206-208: `if override is not None: return
# pm.instruments[override]`).
# ===========================================================================

def test_override_wins_even_over_a_track_named_melody():
    # hitmetrics.py:207-208 -- override short-circuits before the "melody"
    # name check is ever reached, so an explicit --melody-track index wins
    # even when some other track is literally named "melody".
    pm = make_pm()
    add_track(pm, "melody", [(60, 0.0, 0.2)])
    other = add_track(pm, "other", seq_notes([70] * 10, step=0.25))

    result = hitmetrics.pick_melody_track(pm, override=1)
    assert result is other


def test_override_out_of_range_raises_raw_indexerror():
    # hitmetrics.py:208 -- `pm.instruments[override]` is a bare list
    # index with no bounds check and no friendly error message. An
    # out-of-range --melody-track value crashes with a raw, unhandled
    # IndexError instead of a clear "no such track" message.
    pm = make_pm()
    add_track(pm, "x", [(60, 0.0, 0.2)])
    with pytest.raises(IndexError):
        hitmetrics.pick_melody_track(pm, override=5)


def test_negative_override_silently_wraps_to_last_instrument():
    # hitmetrics.py:208 -- because this is plain Python list indexing,
    # a negative override (e.g. a typo'd --melody-track -1, or an off-
    # by-one computed elsewhere) does NOT error at all: it silently
    # selects from the end of the instrument list. This is the sharp
    # edge worth pinning -- "invalid" input degrades into a different
    # valid-looking selection with zero signal that anything was wrong.
    pm = make_pm()
    add_track(pm, "first", [(60, 0.0, 0.2)])
    last = add_track(pm, "last", [(61, 0.0, 0.2)])

    result = hitmetrics.pick_melody_track(pm, override=-1)
    assert result is last


# ===========================================================================
# FOOTGUN 3 -- silent broad-except fallbacks with no signal in the output
# about which data path was used.
# ===========================================================================

def test_default_chord_prior_oserror_falls_back_LOUDLY():
    # FOOTGUN FIXED by B-11 batch item B-7. _load_default_chord_prior() still
    # catches (OSError, json.JSONDecodeError, KeyError) and returns
    # `dict(HAND_GUESSED_CHORD_PRIOR)` -- the fallback itself is correct -- but
    # it now emits a RuntimeWarning first. The SILENCE was the footgun: a
    # checkout that lost data/chord_prior_2020s.json would score every song
    # against hand guesses while every report read "corpus-backed". The returned
    # dict still carries no provenance marker, so the WARNING is the only signal
    # -- which is exactly why it must fire. Simulating a filesystem-level failure
    # here (rather than deleting the real data file) to avoid touching repo state.
    with patch("builtins.open", side_effect=OSError("simulated read failure")):
        with pytest.warns(RuntimeWarning, match="HAND_GUESSED_CHORD_PRIOR"):
            result = hitmetrics._load_default_chord_prior()
    assert result == hitmetrics.HAND_GUESSED_CHORD_PRIOR
    # No provenance marker in the dict -- the loud warning is the only signal.
    assert set(result.keys()) == set(hitmetrics.HAND_GUESSED_CHORD_PRIOR.keys())
    assert "_meta" not in result
    assert "provenance" not in result
    assert "source" not in result


def test_default_chord_prior_malformed_json_falls_back_LOUDLY():
    # Same loud-fallback contract (B-7), this time via the json.JSONDecodeError
    # branch of the except tuple rather than OSError.
    m = mock_open(read_data="this is not valid json{")
    with patch("builtins.open", m):
        with pytest.warns(RuntimeWarning, match="Regenerate with"):
            result = hitmetrics._load_default_chord_prior()
    assert result == hitmetrics.HAND_GUESSED_CHORD_PRIOR


def test_default_chord_prior_real_file_is_the_empirical_prior_not_the_fallback():
    # Sanity check on the "good" path: hitmetrics.py:136-144's whole stated
    # rationale is that CHORD_PRIOR should be the empirical
    # data/chord_prior_2020s.json prior, not the hand-guessed dict, when
    # the file is present. Confirms the fallback tests above are actually
    # exercising the exceptional path and not just the only path available.
    data_path = os.path.join(
        os.path.dirname(os.path.abspath(hitmetrics.__file__)), "..",
        "data", "chord_prior_2020s.json")
    if not os.path.exists(data_path):
        pytest.skip("data/chord_prior_2020s.json not present in this checkout")
    # And the good path must be SILENT (B-7): the loud warning is reserved for
    # the exceptional fallback, or it would cry wolf on every normal run.
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # any warning here fails the test
        result = hitmetrics._load_default_chord_prior()
    assert result != hitmetrics.HAND_GUESSED_CHORD_PRIOR


def test_section_labels_none_when_no_sidecar(tmp_path):
    # hitmetrics.py:466-468 -- no `<midi>.sections.json` sidecar file at
    # all -> None, silently (no exception, no log).
    pm = make_pm()
    add_track(pm, "melody", seq_notes([60] * 10, step=0.25))
    path = write_midi_to(pm, tmp_path, "sec.mid")
    assert hitmetrics.load_section_labels(path) is None


def test_section_labels_none_for_malformed_json(tmp_path):
    # hitmetrics.py:469-473 -- `except (OSError, json.JSONDecodeError):
    # return None` swallows a malformed sidecar with no signal distinguishing
    # "sidecar absent" from "sidecar present but broken".
    pm = make_pm()
    add_track(pm, "melody", seq_notes([60] * 10, step=0.25))
    path = write_midi_to(pm, tmp_path, "sec.mid")
    with open(path + ".sections.json", "w") as fh:
        fh.write("{not valid json")
    assert hitmetrics.load_section_labels(path) is None


def test_section_labels_none_when_rows_lack_timing_fields(tmp_path):
    # hitmetrics.py:474-483 -- a syntactically valid JSON list whose rows
    # are missing start_beat_global_s/end_beat_global_s all get `continue`d
    # out of `out`, so `return out or None` degrades to None -- same return
    # value as "no sidecar" and "malformed JSON", again with nothing to
    # distinguish the three cases.
    pm = make_pm()
    add_track(pm, "melody", seq_notes([60] * 10, step=0.25))
    path = write_midi_to(pm, tmp_path, "sec.mid")
    with open(path + ".sections.json", "w") as fh:
        json.dump([{"file": "artist__song__Chorus1__abc.json"}], fh)
    assert hitmetrics.load_section_labels(path) is None


def test_section_labels_parses_wellformed_sidecar_and_section_type_regex(tmp_path):
    # hitmetrics.py:453 (SECTION_TYPE_RE) + 480-482 -- proves the
    # section-type token recovery: "Chorus" -> "chorus", "Pre-Chorus1"
    # -> "prechorus" (hyphen stripped, lowercased, trailing digit
    # consumed by \d*), and an unrecognised token -> "other".
    pm = make_pm()
    add_track(pm, "melody", seq_notes([60] * 10, step=0.25))
    path = write_midi_to(pm, tmp_path, "sec.mid")
    rows = [
        {"start_beat_global_s": 0.0, "end_beat_global_s": 10.0,
         "file": "artist__song__Chorus__abc123.json"},
        {"start_beat_global_s": 10.0, "end_beat_global_s": 20.0,
         "file": "artist__song__Pre-Chorus1__abc123.json"},
        {"start_beat_global_s": 20.0, "end_beat_global_s": 30.0,
         "file": "artist__song__Weird__abc123.json"},
    ]
    with open(path + ".sections.json", "w") as fh:
        json.dump(rows, fh)

    labels = hitmetrics.load_section_labels(path)
    assert labels == [
        (0.0, 10.0, "chorus"),
        (10.0, 20.0, "prechorus"),
        (20.0, 30.0, "other"),
    ]


def test_chord_ground_truth_none_when_no_sidecar(tmp_path):
    # hitmetrics.py:606-608 -- no `<midi>.chords.json` sidecar -> None.
    pm = make_pm()
    add_track(pm, "melody", seq_notes([60] * 10, step=0.25))
    path = write_midi_to(pm, tmp_path, "cg.mid")
    assert hitmetrics.load_chord_ground_truth(path) is None


def test_chord_ground_truth_none_for_malformed_json(tmp_path):
    # hitmetrics.py:609-613 -- `except (OSError, json.JSONDecodeError):
    # return None` again collapses "broken sidecar" into the same return
    # value as "no sidecar at all".
    pm = make_pm()
    add_track(pm, "melody", seq_notes([60] * 10, step=0.25))
    path = write_midi_to(pm, tmp_path, "cg.mid")
    with open(path + ".chords.json", "w") as fh:
        fh.write("not json{")
    assert hitmetrics.load_chord_ground_truth(path) is None


def test_chord_ground_truth_skips_non_positive_duration_rows(tmp_path):
    # hitmetrics.py:614-617 -- `r["end_s"] > r["start_s"]` filters out any
    # row where the segment is zero-length or inverted; only the valid row
    # survives.
    pm = make_pm()
    add_track(pm, "melody", seq_notes([60] * 10, step=0.25))
    path = write_midi_to(pm, tmp_path, "cg.mid")
    rows = [
        {"start_s": 1.0, "end_s": 0.5},   # inverted -- skipped
        {"start_s": 2.0, "end_s": 2.0},   # zero-length -- skipped
        {"start_s": 0.0, "end_s": 2.0},   # valid -- kept
    ]
    with open(path + ".chords.json", "w") as fh:
        json.dump(rows, fh)
    assert hitmetrics.load_chord_ground_truth(path) == [(0.0, 2.0)]


def test_chord_ground_truth_accepts_bare_list_and_dict_shapes(tmp_path):
    # hitmetrics.py:614 -- `rows = data if isinstance(data, list) else
    # data.get("chords", [])` accepts either a bare JSON list of rows or a
    # {"chords": [...]} wrapper dict; both must parse to the same segments.
    pm = make_pm()
    add_track(pm, "melody", seq_notes([60] * 10, step=0.25))
    path_list = write_midi_to(pm, tmp_path, "cg_list.mid")
    with open(path_list + ".chords.json", "w") as fh:
        json.dump([{"start_s": 0.0, "end_s": 2.0}], fh)
    assert hitmetrics.load_chord_ground_truth(path_list) == [(0.0, 2.0)]

    path_dict = write_midi_to(pm, tmp_path, "cg_dict.mid")
    with open(path_dict + ".chords.json", "w") as fh:
        json.dump({"chords": [{"start_s": 0.0, "end_s": 2.0}]}, fh)
    assert hitmetrics.load_chord_ground_truth(path_dict) == [(0.0, 2.0)]


def _find_provenance_keys(d, prefix=""):
    """Recursively scan a dict for any key whose name hints at chord-
    segmentation provenance (sidecar/ground_truth/provenance/source)."""
    hits = []
    tokens = ("sidecar", "ground_truth", "provenance", "source")
    for k, v in d.items():
        name = f"{prefix}{k}"
        if any(tok in k.lower() for tok in tokens):
            hits.append(name)
        if isinstance(v, dict):
            hits.extend(_find_provenance_keys(v, name + "."))
    return hits


def test_analyze_gives_no_signal_about_which_chord_path_was_used(tmp_path):
    # hitmetrics.py:775-776 (analyze()) + 591-617 (load_chord_ground_truth)
    # -- the documented observability gap: analyze() silently swaps between
    # ground-truth sidecar segments and bar-per-downbeat segmentation
    # depending on whether a `.chords.json` sidecar exists, and NOTHING in
    # the returned result dict (top-level, "metrics", or "scores") names
    # which path was taken. Here the same underlying chord content
    # (a sub-bar chord change from C-major to G-major within bar 1) is
    # scored two different ways -- WITH a sidecar that captures the
    # sub-bar change, and WITHOUT one (falling back to one segment per bar,
    # which blends the two chords together) -- and the two runs really do
    # differ (both in chord_sequence length/content and in
    # mean_chord_surprise), with no field anywhere saying why.
    def build():
        pm = make_pm()
        add_track(pm, "melody", seq_notes([60, 62, 64, 65, 67, 65, 64, 62] * 4, step=0.25))
        add_track(pm, "chords", [
            (48, 0.0, 1.0), (52, 0.0, 1.0), (55, 0.0, 1.0),   # C major, 0-1s
            (43, 1.0, 1.0), (47, 1.0, 1.0), (50, 1.0, 1.0),   # G major, 1-2s
            (48, 2.0, 2.0), (52, 2.0, 2.0), (55, 2.0, 2.0),   # C major, 2-4s
        ])
        return pm

    sidecar_rows = [
        {"start_s": 0.0, "end_s": 1.0},
        {"start_s": 1.0, "end_s": 2.0},
        {"start_s": 2.0, "end_s": 4.0},
    ]
    path_with = write_midi_to(build(), tmp_path, "with.mid",
                               sidecars={".chords.json": sidecar_rows})
    path_without = write_midi_to(build(), tmp_path, "without.mid")

    res_with = hitmetrics.analyze(path_with)
    res_without = hitmetrics.analyze(path_without)

    # The two runs demonstrably differ -- proving this isn't a no-op path.
    # Deliberately NOT pinning the two absolute surprise values: they depend
    # on CHORD_PRIOR, which is rebuilt from corpus data. The finding is that
    # the paths DIVERGE while being indistinguishable in the output, so the
    # divergence itself is what gets asserted.
    assert res_with["chord_sequence"] != res_without["chord_sequence"]
    # sidecar timing captures the sub-bar C->G->C change (3 segments);
    # the fallback collapses bar 1 into a single blended segment.
    assert len(res_with["chord_sequence"]) > len(res_without["chord_sequence"])
    assert res_with["metrics"]["mean_chord_surprise"] != pytest.approx(
        res_without["metrics"]["mean_chord_surprise"], abs=1e-9)

    # ...yet neither result carries any key, at any level, that names the
    # chord-segmentation path used.
    assert _find_provenance_keys(res_with) == []
    assert _find_provenance_keys(res_without) == []
    assert _find_provenance_keys(res_with["metrics"]) == []
    assert _find_provenance_keys(res_without["metrics"]) == []
    assert _find_provenance_keys(res_with["scores"]) == []
    assert _find_provenance_keys(res_without["scores"]) == []
