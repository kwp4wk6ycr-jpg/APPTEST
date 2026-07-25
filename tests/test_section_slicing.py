"""Guards against the tempo-map bug family.

This defect has now appeared THREE times in this repo, in three different
files, and each time it masqueraded as a musical finding:

  1. sheetsage_to_midi.py  -- flat 120 BPM map + absolute excerpt offset.
     Presented as a 1958-2022 vs 2023-2025 "era difference" in
     syncopation_index. It was not; see reports/syncopation_investigation.md.
  2. hookpad_to_midi.py    -- wrote only the first section's tempo.
     Inflated 8 of the 22 calibration songs, so the published band was
     itself inflated.
  3. targets_v10.py        -- the section slicer built every slice as
     `PrettyMIDI(initial_tempo=120)` while copying note times in SECONDS.
     Inflated syncopation_index by a paired median of +0.359 across 85
     sections and made SECTION_TARGETS' band disjoint from the full-song
     band for a length-normalised metric.

The shape is always the same: a tempo map that disagrees with the frame the
note times were measured in. The tests below are the two cheapest detectors
for the whole class, and either one would have caught all three occurrences.
"""

import ast
import glob
import os
import sys

import pretty_midi
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import hitmetrics  # noqa: E402
import derive_targets  # noqa: E402
import targets  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO, "scripts")

# The one justified hardcoded tempo in scripts/: sheetsage_to_midi.py seeds a
# PrettyMIDI at 120 and then immediately overwrites the whole map via
# apply_tempo_map() before writing a single note. Any NEW entry here needs a
# human to confirm the note times are authored in that same tempo's frame.
ALLOWED_HARDCODED_TEMPO = {("sheetsage_to_midi.py", "seeded, then replaced by apply_tempo_map()")}

# Metrics that are ratios, means, or per-second rates. Their value must not
# depend on how much music you feed them, so a full-song band and a
# section-level band cut from the SAME corpus have to overlap. The rest
# (counts, ranges, absolute times) legitimately grow with duration.
LENGTH_NORMALISED = [
    "pct_stepwise_or_repeat",
    "pct_repeated_notes",
    "mean_abs_interval",
    "arch_score",
    "syncopation_index",
    "onset_density",
    "mean_chord_surprise",
    "chromatic_chord_share",
]


def _on_grid_midi(bpm, bars=8, path=None):
    """A melody sitting exactly on 8th notes at `bpm` -- zero syncopation by
    construction, at a tempo that is deliberately NOT 120."""
    pm = pretty_midi.PrettyMIDI(initial_tempo=bpm)
    beat = 60.0 / bpm
    mel = pretty_midi.Instrument(program=0, name="melody")
    for i in range(bars * 8):
        t = i * beat / 2.0
        mel.notes.append(pretty_midi.Note(velocity=100, pitch=60 + (i % 5),
                                          start=t, end=t + beat / 2.0 * 0.9))
    pm.instruments.append(mel)
    if path:
        pm.write(path)
    return pm


# ---------------------------------------------------------------------------
# Detector 1: the slicer must not change the frame the notes live in.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bpm", [90.0, 108.0, 143.0])
def test_slice_preserves_source_tempo(bpm):
    pm = _on_grid_midi(bpm)
    out = derive_targets.slice_midi_to_tempfile(pm, 0.0, 8 * 4 * 60.0 / bpm)
    assert out is not None
    try:
        sliced = pretty_midi.PrettyMIDI(out)
        assert float(sliced.get_tempo_changes()[1][0]) == pytest.approx(bpm, abs=0.5)
    finally:
        os.remove(out)


def test_slice_of_on_grid_music_stays_on_grid():
    """The decisive one. Music that is exactly on the 8th-note grid must read
    as unsyncopated after slicing. Under the old `initial_tempo=120` slicer a
    90 BPM on-grid melody landed between the 120 BPM grid slots and came back
    heavily syncopated -- pure measurement artifact, no note changed."""
    bpm = 90.0
    pm = _on_grid_midi(bpm)
    beat = 60.0 / bpm
    full = hitmetrics.syncopation_index(pm, hitmetrics.melody_metrics(pm.instruments[0])[1])

    out = derive_targets.slice_midi_to_tempfile(pm, 4 * beat, 20 * beat)
    assert out is not None
    try:
        sliced = pretty_midi.PrettyMIDI(out)
        mono = hitmetrics.melody_metrics(sliced.instruments[0])[1]
        assert hitmetrics.syncopation_index(sliced, mono) == pytest.approx(full, abs=0.05)
    finally:
        os.remove(out)


def test_slice_preserves_a_multi_tempo_map():
    """10 of the 30 corpus songs carry real tempo changes, several of them
    musical half-time/double-time moves. Taking only the first tempo would be
    exactly the hookpad_to_midi.py bug."""
    pm = pretty_midi.PrettyMIDI(initial_tempo=80.0)
    mel = pretty_midi.Instrument(program=0, name="melody")
    for i in range(64):
        t = i * 0.25
        mel.notes.append(pretty_midi.Note(velocity=100, pitch=60 + (i % 4), start=t, end=t + 0.2))
    pm.instruments.append(mel)
    # Force a second tempo region half way through.
    res = pm.resolution
    pm._tick_scales = [(0, 60.0 / (80.0 * res)), (res * 8, 60.0 / (160.0 * res))]
    pm._update_tick_to_time(res * 64)

    out = derive_targets.slice_midi_to_tempfile(pm, 0.0, 16.0)
    assert out is not None
    try:
        tempi = list(pretty_midi.PrettyMIDI(out).get_tempo_changes()[1])
        assert len(tempi) >= 2, f"multi-tempo map collapsed to {tempi}"
        assert float(tempi[0]) == pytest.approx(80.0, abs=0.5)
        assert any(abs(float(t) - 160.0) < 0.5 for t in tempi), tempi
    finally:
        os.remove(out)


def test_slice_origin_snaps_to_a_bar_line():
    """Phase half of the fix. Re-zeroing to an arbitrary second puts the 16th
    grid at the wrong phase; the investigation showed rate and phase INTERACT,
    so fixing only one looks like it barely helped."""
    bpm = 120.0
    pm = _on_grid_midi(bpm)
    bar = 4 * 60.0 / bpm
    # Ask for a window starting a 16th AFTER the bar line.
    assert derive_targets.slice_origin(pm, bar * 2 + 0.05) == pytest.approx(bar * 2, abs=1e-6)


# ---------------------------------------------------------------------------
# Detector 2: the unit-agreement invariant.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("metric", LENGTH_NORMALISED)
def test_normalised_bands_agree_across_units(metric):
    """A ratio/mean/rate cannot legitimately have a full-song band and a
    section band that do not overlap -- same corpus, same metric, and the
    metric does not scale with duration. Disjoint bands mean the two units
    were measured in different frames, which is this bug's signature.

    This is the cheapest available detector: it needs no ground truth, only
    internal consistency."""
    full = targets.TARGETS.get(metric)
    sec = targets.SECTION_TARGETS.get(metric)
    if full is None or sec is None:
        pytest.skip(f"{metric} not derived at both units")
    lo = max(full[0], sec[0])
    hi = min(full[1], sec[1])
    assert lo <= hi, (
        f"{metric}: full-song band {full} and section band {sec} are DISJOINT. "
        "For a length-normalised metric that is not a musical finding -- check "
        "the section slicer's tempo map and origin first."
    )


# ---------------------------------------------------------------------------
# Detector 3: static lint. Catches the bug before it can produce a number.
# ---------------------------------------------------------------------------
def test_no_unreviewed_hardcoded_initial_tempo_in_scripts():
    """Flags `PrettyMIDI(initial_tempo=<literal>)` anywhere in scripts/.

    A literal is only safe when the note times are authored in that same
    tempo's frame (compose_*.py) or when the map is replaced before any note
    is written (sheetsage_to_midi.py). Copying note times in SECONDS out of
    another file and pairing them with a literal is the bug, every time.
    Uses AST rather than grep so comments and docstrings -- which discuss this
    bug at length -- do not trip it."""
    offenders = []
    for path in sorted(glob.glob(os.path.join(SCRIPTS, "*.py"))):
        with open(path) as fh:
            src = fh.read()
        for node in ast.walk(ast.parse(src, filename=path)):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
            if name != "PrettyMIDI":
                continue
            for kw in node.keywords:
                if kw.arg == "initial_tempo" and isinstance(kw.value, ast.Constant) \
                        and isinstance(kw.value.value, (int, float)):
                    base = os.path.basename(path)
                    if not any(base == a for a, _ in ALLOWED_HARDCODED_TEMPO):
                        offenders.append(f"{base}:{node.lineno} initial_tempo={kw.value.value}")
    assert not offenders, (
        "Hardcoded PrettyMIDI tempo in scripts/: " + "; ".join(offenders) +
        ". If the note times come from another file they must carry that "
        "file's tempo map, not a literal. If it is genuinely safe, add it to "
        "ALLOWED_HARDCODED_TEMPO with a reason."
    )
