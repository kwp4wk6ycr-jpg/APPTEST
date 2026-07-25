#!/usr/bin/env python3
"""derive_targets.py -- regenerate `scripts/targets.py`, the project's single
source of truth for target bands.

    python scripts/derive_targets.py            # rewrite scripts/targets.py
    python scripts/derive_targets.py --check    # fail if regeneration differs

WHY THIS EXISTS
===============
This replaces targets_v3/v5/v6/v7/v8/v8_dispersion/v8_dynamics/v9/v10 --
ten modules, of which four were imported by nothing and the newest computed
its bands AT IMPORT TIME. That last property is the one worth naming: it
made the project's source of truth invisible to `git diff` and able to
change silently whenever data/validated_midis/ changed. It also forced a
choice between reproducibility and auditability.

The split here gets both:

  - THIS FILE is hand-written. All rationale, citations and judgement calls
    live here, in the LITERATURE_BANDS block below.
  - `targets.py` is GENERATED and pure data -- literal dicts, no imports, no
    computation. A band change shows up as a readable diff, and CI asserts
    that regenerating is a no-op (tests/test_targets_generated.py), so the
    literal cannot drift from the corpus it claims to describe.

Because targets.py imports nothing, hitmetrics.py can import it directly
without a cycle. That retires the project's longest-standing footgun: the
bare `hitmetrics.py song.mid` CLI used to score against a stale built-in
preset dict rather than any targets file, so its numbers silently disagreed
with every documented figure unless you passed --targets.

METHOD (unchanged from targets_v10; only the plumbing changed)
==============================================================
  - TARGETS: full-song unit, CI-band [p20 CI-lower, p80 CI-upper],
    B=10000 nonparametric percentile bootstrap (seeded), MIN_N=20.
  - SECTION_TARGETS: the same songs exploded into their labelled sections
    via the `.sections.json` sidecars, each re-analyzed as a standalone MIDI
    slice. This is the unit that matches the Billboard holdout (single
    sections) and the one that was actually out-of-sample validated.
  - `prec` = mean(edge-CI width) / band width, carried per metric into
    TARGET_META. The honesty knob: <0.50 usable, 0.50-1.00 weak, >=1.00 the
    band is decorative. Read it before trusting any band.
"""

import argparse
import difflib
import glob
import os
import sys
import tempfile

import pretty_midi

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hitmetrics import analyze, load_section_labels  # noqa: E402
from corpus_stats import summarize  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS_DIR = os.path.join(REPO, "data", "validated_midis")
OUT_PATH = os.path.join(REPO, "scripts", "targets.py")
MIN_N = 20

# ---------------------------------------------------------------------------
# Bands that are NOT corpus-derived, with their provenance. Everything here is
# a judgement call and says so; the corpus cannot speak to any of it.
# ---------------------------------------------------------------------------
LITERATURE_BANDS = {
    # --- csv/metadata -------------------------------------------------------
    # Theorytab excerpts are section transcriptions, so they cannot ground
    # full-TRACK tempo or length: the corpus MIDIs' own duration_s covers only
    # 10% of this band by construction. Confirmed instead by three independent
    # public-metadata sources. Held as literature rather than being overridden
    # by a corpus artefact.
    "tempo_bpm": ((99, 122), "csv", "3 independent public-metadata sources"),
    "duration_s": ((150, 220), "csv", "3 independent public-metadata sources"),

    # --- degenerate in-corpus ----------------------------------------------
    # Every one of the 30 corpus songs scores exactly 1.0 here: hookpad_to_midi
    # writes clean fully-sustained durations, so the corpus contains zero
    # examples of the click/truncation failure mode this metric exists to
    # catch. A zero-variance sample cannot yield a CI band, so this stays a
    # reasoned placeholder rather than a fake band cut from all-1.0 data.
    "pct_articulate_notes": ((0.85, 1.0), "literature",
                             "reasoned placeholder; corpus is degenerate (all 1.0)"),

    # --- drums: literature/convention --------------------------------------
    # Hooktheory transcribes melody and chords only, so there is no drum data
    # in this pipeline at all and there structurally cannot be. General pop/EDM
    # production convention, weighted lower than corpus-backed metrics to
    # reflect that. NOTE two known design defects, unfixed as of Phase 1:
    # snare_backbeat_score counts every snare onset unweighted so it PENALISES
    # idiomatic ghost notes, and hihat_regularity awards a dead metronome a
    # perfect 1.00 and cannot detect humanisation at all. See ROADMAP Phase 2.3.
    "kicks_per_bar": ((2, 4), "literature/convention",
                      "backbeat-simple (2/bar) through four-on-floor (4/bar)"),
    "snare_backbeat_score": ((0.90, 1.0), "literature/convention",
                             "near-universal backbeat placement on beats 2 and 4"),
    "hihat_regularity": ((0.85, 1.0), "literature/convention",
                         "consistent straight subdivision"),
    "drum_syncopation_index": ((0.0, 0.15), "literature/convention",
                               "rhythm section is much less syncopated than melody"),

    # --- dynamics/velocity: literature/convention --------------------------
    # Same structural blocker as drums: Theorytab has no velocity field, and
    # hookpad_to_midi writes constant per-track velocities, so there is nothing
    # to calibrate against. dynamics_metrics() OMITS these keys for
    # constant-velocity MIDI, so they are inert against every corpus file and
    # only activate on material carrying real velocity variation.
    #
    # 1. Metrical accent hierarchy. The KTH performance rule system (Friberg,
    # Bresin & Sundberg, "Overview of the KTH rule system for musical
    # performance", 2006) quantifies a metrical-accent rule adding roughly
    # +/-3-6% to note intensity for strong vs weak metrical positions,
    # consistent with Clarke (1988). Off a mid-velocity vocal baseline (~85-95)
    # a 3-6% loudness delta maps to roughly a 3-8 velocity-unit bump. The
    # percentages are literature; the velocity conversion is convention.
    "downbeat_vs_weakbeat_velocity_delta": ((3, 8), "literature",
                                            "KTH rules (Friberg et al. 2006), converted to velocity units"),
    "metrical_accent_consistency": ((0.6, 1.0), "literature/convention",
                                    "fraction of downbeats following the accent direction"),

    # 2. Phrase-level dynamic arc. The "phrase arch" rule in the KTH system and
    # Todd's melodic phrase model (Music Perception, 1985; 1992 follow-up on
    # dynamics) model phrase loudness as a parabola peaking mid-to-late phrase.
    # Neither gives a universal velocity number -- it scales with piece and
    # performer -- so the range is a convention estimate: wide enough to read as
    # a clear arc, not so wide it reads as a dynamic-level change (mf->f).
    "phrase_velocity_arc_range": ((8, 20), "literature/convention",
                                  "Todd phrase-arch model + KTH phrase rule; no single cited number"),
    "phrase_arc_prevalence": ((0.5, 0.9), "literature/convention",
                              "inference from phrase-arch literature; no cited prevalence figure"),

    # 3. Overall dynamic range. Mixing-engineering convention (e.g. Izhaki,
    # "Mixing Audio") of keeping velocity in a musically usable ~40-90 working
    # range, avoiding both dead-flat quantisation and the unnatural 1-127
    # extremes, plus standard DAW/sample-library vocal presets. No published
    # empirical distribution of vocal-melody velocity was found.
    "melody_velocity_range_full_track": ((35, 100), "literature/convention",
                                         "production/mixing convention, e.g. Izhaki"),
    "melody_velocity_std_dev": ((8, 18), "literature/convention",
                                "typical spread for expressive, non-quantised velocity"),

    # 4. Chorus-vs-verse intensity. A widely documented arrangement convention.
    # Serra et al. ("Measuring the Evolution of Contemporary Western Popular
    # Music", Scientific Reports 2012) find overall loudness trending up across
    # decades but do not isolate a within-song verse->chorus delta; no study
    # found that does. Scaled off the accepted convention instead.
    "chorus_vs_verse_velocity_delta": ((5, 15), "literature/convention",
                                       "chorus-is-louder convention; no isolated cited delta"),

    # 5. Final-chorus lift. Well documented QUALITATIVELY in songwriting and
    # production pedagogy (Webb, "Tunesmith"; standard top-line guides on the
    # "lift"/"outro chorus") as more layers, higher register, added harmony --
    # but never, as far as this research found, quantified as a velocity or dB
    # increment. THE WEAKEST-GROUNDED TARGET IN THE PROJECT: a plausible but
    # wholly uncited estimate. Treat as a rough placeholder.
    "final_chorus_velocity_lift": ((5, 12), "convention",
                                   "NO cited number for the magnitude -- weakest-grounded target here"),
}

# Metrics that are meaningless at the section unit (whole-track metadata, plus
# the literature blocks above, which no unit of analysis can improve).
NON_SECTION_KEYS = {
    "tempo_bpm", "duration_s",
    "kicks_per_bar", "snare_backbeat_score", "hihat_regularity",
    "drum_syncopation_index",
}

# Display/emit order. Keeps the generated file readable and stable across runs.
METRIC_ORDER = [
    # melody
    "pct_stepwise_or_repeat", "pct_repeated_notes", "pitch_range_semitones",
    "mean_abs_interval", "leap_anomaly_count", "arch_score", "pct_articulate_notes",
    # rhythm
    "syncopation_index", "tempo_bpm", "onset_density",
    # harmony
    "mean_chord_surprise", "n_unique_chords", "chromatic_chord_share",
    # structure
    "time_to_first_hook_s", "hook_occurrences", "duration_s",
    # drums
    "kicks_per_bar", "snare_backbeat_score", "hihat_regularity", "drum_syncopation_index",
    # dynamics
    "downbeat_vs_weakbeat_velocity_delta", "metrical_accent_consistency",
    "phrase_velocity_arc_range", "phrase_arc_prevalence",
    "melody_velocity_range_full_track", "melody_velocity_std_dev",
    "chorus_vs_verse_velocity_delta", "final_chorus_velocity_lift",
]


# ---------------------------------------------------------------------------
# Section slicing. Carried over from targets_v10.py WITH its Phase 0.2 fix --
# see tests/test_section_slicing.py for why both halves matter.
# ---------------------------------------------------------------------------
def slice_origin(pm, start_s):
    """Snap a section's start back to the latest downbeat at or before it.

    PHASE half of the tempo fix. Re-zeroing to an arbitrary second puts the
    16th-note grid at the wrong phase; the syncopation investigation showed
    rate and phase INTERACT, so fixing only one looks like it barely helped."""
    downbeats = pm.get_downbeats()
    prior = [d for d in downbeats if d <= start_s + 1e-6]
    return float(prior[-1]) if len(prior) else float(start_s)


def sliced_tick_scales(pm, origin_s, end_s, resolution):
    """Copy pm's tempo map over [origin_s, end_s), rebased so origin_s is tick
    0, as pretty_midi `_tick_scales` pairs.

    RATE half of the fix. 10 of the 30 corpus songs carry real multi-tempo
    maps, several of them musical half-time/double-time moves (beautiful-things
    140->70, vampire 68->137), so a first-tempo shortcut would reproduce
    exactly the converter bug this exists to avoid."""
    times, tempi = pm.get_tempo_changes()
    current = float(tempi[0]) if len(tempi) else 120.0
    knots = []
    for t, bpm in zip(times, tempi):
        if float(t) <= origin_s + 1e-9:
            current = float(bpm)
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
    """Materialise [start_s, end_s) as a standalone MIDI so the full analyze()
    pipeline can run on just that section, matching the holdout's unit."""
    origin_s = slice_origin(pm, start_s)
    sliced = pretty_midi.PrettyMIDI(resolution=pm.resolution)
    sliced._tick_scales = sliced_tick_scales(pm, origin_s, end_s, pm.resolution)

    for inst in pm.instruments:
        new_inst = pretty_midi.Instrument(program=inst.program, is_drum=inst.is_drum,
                                          name=inst.name)
        for n in inst.notes:
            if start_s <= n.start < end_s:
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


# ---------------------------------------------------------------------------
def run_full_song(midi_dir=CORPUS_DIR):
    files = sorted(glob.glob(os.path.join(midi_dir, "*.mid")))
    vals = {k: [] for k in METRIC_ORDER}
    for f in files:
        try:
            res = analyze(f)
        except Exception as e:
            print(f"  [skip full-song] {os.path.basename(f)}: {e}")
            continue
        for k in METRIC_ORDER:
            if k in res["metrics"]:
                vals[k].append(res["metrics"][k])
    return vals, len(files)


def run_sections(midi_dir=CORPUS_DIR):
    files = sorted(glob.glob(os.path.join(midi_dir, "*.mid")))
    vals = {k: [] for k in METRIC_ORDER if k not in NON_SECTION_KEYS}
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
                    if k in res["metrics"]:
                        vals[k].append(res["metrics"][k])
            except Exception:
                pass  # too sparse/short for a full metric pass
            finally:
                os.remove(tmp)
    return vals, n_sections


def _fmt(band):
    lo, hi = band
    def one(v):
        if isinstance(v, float) and v.is_integer() and abs(v) < 1e6:
            return str(int(v)) if float(v) == int(v) else repr(v)
        return repr(v)
    return f"({one(lo)}, {one(hi)})"


def render(full_ci, full_rows, sec_ci, sec_rows, n_songs, n_sections):
    """Emit targets.py. Trailing provenance comments are formatted so
    build_app.py's existing regex parses them unchanged."""
    L = []
    A = L.append
    A('"""targets.py -- GENERATED. Do not edit by hand.')
    A("")
    A("Regenerate with:  python scripts/derive_targets.py")
    A("Check in CI with: python scripts/derive_targets.py --check")
    A("")
    A("The project's single source of truth for target bands. Pure data: this")
    A("module imports nothing, so hitmetrics.py can import it without a cycle.")
    A("All rationale, citations and judgement calls live in derive_targets.py.")
    A("")
    A(f"Corpus: {n_songs} QC-validated Hooktheory Theorytab songs")
    A(f"        ({n_sections} labelled sections for the section-unit bands).")
    A("")
    A("TARGET_META[metric]['prec'] = mean(edge-CI width) / band width.")
    A("  < 0.50   usable")
    A("  0.50-1.0 weak")
    A("  >= 1.00  decorative -- this n cannot resolve a band that narrow.")
    A("Read it before trusting any band.")
    A('"""')
    A("")
    A("# Full-song unit. Use for scoring a complete multi-section generation.")
    A("TARGETS = {")
    for k in METRIC_ORDER:
        if k in LITERATURE_BANDS:
            band, tier, note = LITERATURE_BANDS[k]
            A(f'    "{k}": {_fmt(band)},  # {tier} ({note})')
        elif k in full_ci:
            r = full_rows.get(k, {})
            A(f'    "{k}": {_fmt(full_ci[k])},  # corpus-hooktheory '
              f"(n={r.get('n')}, prec={r.get('precision')})")
    A("}")
    A("")
    A("# Section unit. Matches the Billboard holdout's unit (single sections)")
    A("# and is the band set that was actually out-of-sample validated.")
    A("SECTION_TARGETS = {")
    for k in METRIC_ORDER:
        if k in NON_SECTION_KEYS or k in LITERATURE_BANDS:
            continue
        if k in sec_ci:
            r = sec_rows.get(k, {})
            A(f'    "{k}": {_fmt(sec_ci[k])},  # corpus-hooktheory '
              f"(n={r.get('n')}, prec={r.get('precision')})")
    A("}")
    A("")
    A("# Evidence tier and precision per metric, at the full-song unit.")
    A("TARGET_META = {")
    for k in METRIC_ORDER:
        if k in LITERATURE_BANDS:
            _band, tier, note = LITERATURE_BANDS[k]
            A(f'    "{k}": {{"tier": "{tier}", "n": None, "prec": None, "note": "{note}"}},')
        elif k in full_ci:
            r = full_rows.get(k, {})
            A(f'    "{k}": {{"tier": "corpus-hooktheory", "n": {r.get("n")}, '
              f'"prec": {r.get("precision")}, "note": ""}},')
    A("}")
    A("")
    A("# Band width per corpus-derived metric. Was targets_v8_dispersion.py,")
    A("# which existed only to compute exactly this.")
    A("DISPERSION = {k: round(TARGETS[k][1] - TARGETS[k][0], 4)")
    A('               for k, m in TARGET_META.items() if m["tier"] == "corpus-hooktheory"}')
    A("")
    A("METRIC_ORDER = [")
    for k in METRIC_ORDER:
        A(f'    "{k}",')
    A("]")
    A("")
    return "\n".join(L)


def build(midi_dir=CORPUS_DIR, min_n=MIN_N):
    print(f"Deriving full-song bands from {midi_dir} ...")
    full_vals, n_songs = run_full_song(midi_dir)
    full_rows, _full_point, full_ci = summarize(full_vals, min_n=min_n)

    print("Deriving section bands ...")
    sec_vals, n_sections = run_sections(midi_dir)
    sec_rows, _sec_point, sec_ci = summarize(sec_vals, min_n=min_n)
    print(f"  {n_sections} labelled sections from {n_songs} songs")

    return render(full_ci, full_rows, sec_ci, sec_rows, n_songs, n_sections)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true",
                    help="exit 1 if regenerating would change targets.py")
    ap.add_argument("--corpus", default=CORPUS_DIR)
    ap.add_argument("--out", default=OUT_PATH)
    args = ap.parse_args()

    text = build(args.corpus)

    if args.check:
        if not os.path.exists(args.out):
            print(f"FAIL: {args.out} does not exist")
            return 1
        with open(args.out) as fh:
            current = fh.read()
        if current != text:
            print(f"FAIL: {os.path.basename(args.out)} is stale.\n")
            sys.stdout.writelines(difflib.unified_diff(
                current.splitlines(keepends=True), text.splitlines(keepends=True),
                fromfile="targets.py (committed)", tofile="targets.py (regenerated)"))
            print("\nRun: python scripts/derive_targets.py")
            return 1
        print(f"OK: {os.path.basename(args.out)} matches the corpus.")
        return 0

    with open(args.out, "w") as fh:
        fh.write(text)
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
