#!/usr/bin/env python3
"""
targets_v10.py — regenerate targets_v9's bands on the CORRECTED 30-song
corpus (data/validated_midis/), after two upstream fixes landed:

  1. The corpus grew 22 -> 30 songs (see reports/corpus_expansion.md,
     reports/qc_gate_audit.md).
  2. A tempo-map bug in hookpad_to_midi.py was fixed, correcting
     syncopation_index for 10 of the 30 songs (syncopation_index was
     PROVISIONAL/degenerate-(0,0) in targets_v9 specifically because of
     this bug -- see targets_v9.py's TARGETS comment on that key).

It follows the EXACT method targets_v9.py / corpus_stats.py / holdout
validation established (see reports/holdout_validation.md); it does not
change the method, only the corpus it is applied to:

  - TARGETS: full-song unit, CI-band [p20 CI-lower, p80 CI-upper],
    B=10000 nonparametric percentile bootstrap, MIN_N=20 (same as v9).
  - SECTION_TARGETS: same 30 songs exploded into their labelled sections
    via the `.sections.json` sidecars (same technique load_section_labels()
    + dynamics_metrics() already use elsewhere in hitmetrics.py), each
    section re-analyzed as its own standalone MIDI slice, then the same
    corpus_stats.summarize() CI-band pipeline applied at the section unit.
    This is the unit that matches the 141-song Billboard holdout (single
    sections) and the one that was actually out-of-sample validated for v9.

Run this file directly to regenerate + print both dicts; it also writes
nothing on import (import gives you TARGETS / SECTION_TARGETS, same
interface as targets_v9).
"""

import copy
import glob
import os
import sys
import tempfile

import pretty_midi

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hitmetrics import TARGETS as _METRIC_KEYS, analyze, load_section_labels  # noqa: E402
from corpus_stats import summarize  # noqa: E402
from targets_v8_dynamics import DYNAMICS_TARGETS  # noqa: E402

CORPUS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "..", "data", "validated_midis")

# Full-song metrics not derivable per-section / intentionally held at their
# v9 values (same set v9 excludes from SECTION_TARGETS): csv metadata,
# drum/velocity lit-convention (no corpus data), and the still-provisional
# syncopation full-song band (kept provisional pending re-check below).
NON_SECTION_KEYS = {
    "tempo_bpm", "duration_s",
    "kicks_per_bar", "snare_backbeat_score", "hihat_regularity",
    "drum_syncopation_index",
}

# Full-song metrics v9 deliberately kept at their csv/literature value instead
# of the corpus CI-band, because the corpus MIDI (still section
# concatenations in v10, same as v9) systematically under-represent true
# full-TRACK length/tempo metadata. Same rationale still applies at n=30, so
# v10 preserves the same two carve-outs rather than silently overriding them
# with a corpus artefact (see targets_v9.py's TARGETS comments on these keys).
KEEP_LITERATURE_FULL_SONG = {"tempo_bpm", "duration_s"}
from targets_v9 import TARGETS as _V9_TARGETS  # noqa: E402


def _slice_origin(pm, start_s):
    """Snap a section's start back to the latest downbeat at or before it.

    PHASE half of the tempo-bug fix. Re-zeroing a slice to an arbitrary
    second puts hitmetrics' 16th-note grid at the wrong PHASE, which is one
    of the two defects reports/syncopation_investigation.md found (and which
    it showed INTERACT rather than add -- fixing only the rate looks like it
    barely helped). Sections are metrically aligned events, so the correct
    origin is a bar line, not the annotation's exact timestamp."""
    downbeats = pm.get_downbeats()
    prior = [d for d in downbeats if d <= start_s + 1e-6]
    return float(prior[-1]) if len(prior) else float(start_s)


def _sliced_tick_scales(pm, origin_s, end_s, resolution):
    """Copy pm's tempo map over [origin_s, end_s), rebased so origin_s is
    tick 0, as pretty_midi `_tick_scales` (tick, seconds-per-tick) pairs.

    RATE half of the fix. 10 of the 30 corpus songs carry real multi-tempo
    maps, several of them musically significant half-time/double-time
    section changes (beautiful-things 140->70, vampire 68->137), so taking
    only the first tempo would reproduce exactly the hookpad_to_midi.py bug
    this function exists to avoid. Same `_tick_scales` technique
    sheetsage_to_midi.py's apply_tempo_map() uses -- pretty_midi has no
    public API for a multi-tempo file."""
    times, tempi = pm.get_tempo_changes()
    current = float(tempi[0]) if len(tempi) else 120.0
    knots = []
    for t, bpm in zip(times, tempi):
        if float(t) <= origin_s + 1e-9:
            current = float(bpm)          # tempo still in effect at the origin
        elif float(t) < end_s:
            knots.append((float(t) - origin_s, float(bpm)))
    knots.insert(0, (0.0, current))

    scales = []
    tick = 0.0
    prev_t, prev_bpm = knots[0]
    scales.append((0, 60.0 / (prev_bpm * resolution)))
    for t, bpm in knots[1:]:
        sec_per_tick = 60.0 / (prev_bpm * resolution)
        tick += (t - prev_t) / sec_per_tick
        itick = int(round(tick))
        pair = (itick, 60.0 / (bpm * resolution))
        if scales and scales[-1][0] == itick:
            scales[-1] = pair
        else:
            scales.append(pair)
        prev_t, prev_bpm = t, bpm
    return scales


def slice_midi_to_tempfile(pm, start_s, end_s):
    """Slice a PrettyMIDI object to [start_s, end_s), re-zeroed to the
    section's bar line, and write it to a temp .mid file. Mirrors the
    technique hitmetrics.py's dynamics_metrics() uses to select notes within
    a section window, but materializes an actual standalone MIDI so the full
    analyze() pipeline (key detection, chord metrics, hook metrics, etc.) can
    run on just that section, matching the holdout's single-section unit.

    This used to build the slice as `PrettyMIDI(initial_tempo=120)` while
    copying note times in SECONDS from the source -- the same defect
    reports/syncopation_investigation.md diagnosed in both MIDI converters,
    reintroduced here. Measured across 85 corpus sections it inflated
    syncopation_index by a paired median of +0.359 (as-shipped med 0.603 vs
    tempo-preserved 0.229), which is what made SECTION_TARGETS' band
    (0.47, 0.75) DISJOINT from the full-song band (0.1, 0.4) for a
    length-normalised metric -- an impossibility that is the cheapest
    available tell for this bug. See tests/test_section_slicing.py."""
    origin_s = _slice_origin(pm, start_s)
    sliced = pretty_midi.PrettyMIDI(resolution=pm.resolution)
    sliced._tick_scales = _sliced_tick_scales(pm, origin_s, end_s, pm.resolution)

    for inst in pm.instruments:
        new_inst = pretty_midi.Instrument(program=inst.program, is_drum=inst.is_drum,
                                          name=inst.name)
        for n in inst.notes:
            if n.start >= start_s and n.start < end_s:
                new_inst.notes.append(pretty_midi.Note(
                    velocity=n.velocity, pitch=n.pitch,
                    start=n.start - origin_s,
                    end=max(n.end - origin_s, n.start - origin_s + 0.05)))
        if new_inst.notes:
            sliced.instruments.append(new_inst)
    if not sliced.instruments:
        return None

    span = max((n.end for i in sliced.instruments for n in i.notes), default=0.0)
    last_tick, last_spt = sliced._tick_scales[-1]
    sliced._update_tick_to_time(int(last_tick + span / last_spt) + 1)

    fd, path = tempfile.mkstemp(suffix=".mid")
    os.close(fd)
    sliced.write(path)
    return path


def run_full_song(midi_dir=CORPUS_DIR):
    files = sorted(glob.glob(os.path.join(midi_dir, "*.mid")))
    vals = {k: [] for k in _METRIC_KEYS}
    per_song = []
    for f in files:
        try:
            res = analyze(f)
        except Exception as e:
            print(f"  [skip full-song] {os.path.basename(f)}: {e}")
            continue
        per_song.append(res)
        for k in _METRIC_KEYS:
            vals[k].append(res["metrics"].get(k))
    return vals, per_song


def run_sections(midi_dir=CORPUS_DIR):
    files = sorted(glob.glob(os.path.join(midi_dir, "*.mid")))
    vals = {k: [] for k in _METRIC_KEYS if k not in NON_SECTION_KEYS}
    n_sections = 0
    for f in files:
        labels = load_section_labels(f)
        if not labels:
            continue
        try:
            pm = pretty_midi.PrettyMIDI(f)
        except Exception as e:
            print(f"  [skip sections] {os.path.basename(f)}: {e}")
            continue
        for start_s, end_s, _type in labels:
            tmp = slice_midi_to_tempfile(pm, start_s, end_s)
            if tmp is None:
                continue
            try:
                res = analyze(tmp)
                n_sections += 1
                for k in vals:
                    vals[k].append(res["metrics"].get(k))
            except Exception:
                pass  # section too sparse/short for a full metric pass; skip
            finally:
                os.remove(tmp)
    print(f"  [sections] {n_sections} labelled sections analyzed from {len(files)} songs")
    return vals


def build_targets(midi_dir=CORPUS_DIR, min_n=20):
    print(f"Deriving v10 TARGETS (full-song) from {midi_dir} ...")
    full_vals, per_song = run_full_song(midi_dir)
    full_rows, full_point, full_ci = summarize(full_vals, min_n=min_n)

    print(f"Deriving v10 SECTION_TARGETS from labelled sections ...")
    sec_vals = run_sections(midi_dir)
    sec_rows, sec_point, sec_ci = summarize(sec_vals, min_n=min_n)

    targets = dict(_METRIC_KEYS)
    targets.update(full_ci)
    for k in KEEP_LITERATURE_FULL_SONG:
        if k in _V9_TARGETS:
            targets[k] = _V9_TARGETS[k]
    targets.update(DYNAMICS_TARGETS)

    section_targets = dict(full_ci)  # start from full-song fallbacks
    section_targets.update(sec_ci)
    for k in NON_SECTION_KEYS:
        section_targets.pop(k, None)

    return targets, section_targets, full_rows, sec_rows, per_song


TARGETS, SECTION_TARGETS, _FULL_ROWS, _SEC_ROWS, _PER_SONG = build_targets()


if __name__ == "__main__":
    print("\n=== TARGETS (full-song, n=%d) ===" % len(glob.glob(os.path.join(CORPUS_DIR, "*.mid"))))
    for k, v in TARGETS.items():
        r = _FULL_ROWS.get(k)
        tag = f"n={r['n']} prec={r.get('precision')}" if r else "default"
        print(f"  {k:26} {v}  # {tag}")
    print("\n=== SECTION_TARGETS ===")
    for k, v in SECTION_TARGETS.items():
        r = _SEC_ROWS.get(k)
        tag = f"n={r['n']} prec={r.get('precision')}" if r else "(full-song fallback, not section-derivable at min_n)"
        print(f"  {k:26} {v}  # {tag}")
