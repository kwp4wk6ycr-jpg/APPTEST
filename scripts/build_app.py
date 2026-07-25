#!/usr/bin/env python3
"""
build_app.py — generate the standalone Music Generation Lab app from the project itself.

WHY THIS EXISTS: app/hit-lab.jsx used to hand-copy its TARGETS/CHORD_PRIOR
from whichever targets_vN.py was current, which meant it silently went stale
every time the project recalibrated (the eagle-eye audit flagged exactly this
as a drift risk, and the app did in fact end up pinned to targets_v6 while
the project moved to v7). This script removes the possibility: the app is
GENERATED from scripts/targets_*.py, scripts/hitmetrics.py and
data/chord_prior_2020s.json, so "the app is out of date" becomes a rebuild,
not a bug.

    python scripts/build_app.py            # build + install
    python scripts/build_app.py --no-install

Outputs:
  app/hit-lab.html                                  (self-contained, no CDN, no fetch)
  ~/Library/Application Support/Music Generation Lab/hit-lab.html (what "Music Generation Lab.app" opens)

The install copy exists because macOS TCC blocks a Finder-launched unsigned
app from reading anything under ~/Desktop (verified: `ls` and `head` both
return EPERM with no permission prompt). ~/Library/Application Support is not
TCC-protected, so the app opens reliably from there. This script is run from
a normal shell, which *does* have Desktop permission, so it can do the copy.
"""

import argparse
import ast
import glob
import hashlib
import json
import os
import re
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO, "scripts")
TEMPLATE = os.path.join(REPO, "app", "hit-lab.template.html")
OUT_HTML = os.path.join(REPO, "app", "hit-lab.html")
INSTALL_DIR = os.path.expanduser("~/Library/Application Support/Music Generation Lab")

# ONE target set, the project's canonical one. Phase 1 collapsed ten
# targets_v*.py modules into a single generated `targets.py`, which is a
# LITERAL dict -- so load_targets()'s ast path reads it natively and the app
# can no longer ship a different set of numbers than the rest of the project.
#
# The app used to be pinned to targets_v7 while the project moved on to v8,
# v9 and v10. That is the drift this script exists to prevent; it had merely
# relocated from "hand-copied constants" into "hardcoded TARGET_FILES list".
# Deriving the list from one canonical file removes the place drift can live.
#
# Note the app's JS scorer implements a SUBSET of targets.py's 28 metrics
# (it has no dynamics/velocity port). renderTargets() skips any metric absent
# from the injected set, and the composite renormalises over what it actually
# scored, exactly as hitmetrics.analyze() does -- so the subset is safe, it
# just means the app reports on fewer metrics than the Python CLI.
TARGET_FILES = ["targets.py"]
DEFAULT_SET = "targets"

# Per-metric plain-English descriptions for the app's Targets tab. Provenance
# is parsed from each target file's own trailing comments (below), NOT
# hardcoded here -- so relabeling a metric in the project relabels it in the app.
METRIC_DESC = {
    "pct_stepwise_or_repeat": "Share of melodic intervals <= 2 semitones (steps and repeats).",
    "pct_repeated_notes": "Share of intervals that are exact unisons (the repetition figure).",
    "pitch_range_semitones": "Distance from the melody's lowest to highest note.",
    "mean_abs_interval": "Average absolute melodic interval size.",
    "leap_anomaly_count": "Count of DISTINCT leap sizes >= 5 semitones ('the one anomaly').",
    "arch_score": "Phrase rise-then-fall tendency, -1..1, from per-half regression slopes.",
    "syncopation_index": "Normalised LHL-style syncopation of the melody; medium is the inverted-U peak.",
    "tempo_bpm": "Tempo.",
    "onset_density": "Melody note onsets per second.",
    "mean_chord_surprise": "Average -log2(p) of each chord under the chord prior, in bits.",
    "n_unique_chords": "Number of distinct chords used.",
    "chromatic_chord_share": "Share of chords outside the diatonic major set.",
    "time_to_first_hook_s": "When the most-repeated melodic figure first lands.",
    "hook_occurrences": "How many times that figure recurs.",
    "duration_s": "Total length.",
    "kicks_per_bar": "Kick-drum hits per bar.",
    "snare_backbeat_score": "Share of snares landing on beats 2 and 4.",
    "hihat_regularity": "Share of hi-hat gaps matching the modal subdivision.",
    "drum_syncopation_index": "Syncopation of the kick+snare backbone (kept well below the melody's).",
}

# Roman numeral -> semitone offsets from the major tonic, for playback / MIDI
# export. Mirrors the roman numerals hitmetrics.chord_metrics() emits.
CHORD_TONES = {
    "I": [0, 4, 7], "ii": [2, 5, 9], "iii": [4, 7, 11], "IV": [5, 9, 0],
    "V": [7, 11, 2], "vi": [9, 0, 4], "VII": [11, 3, 6],
    "bVII": [10, 2, 5], "bIII": [3, 7, 10], "bVI": [8, 0, 3],
    "i": [0, 3, 7], "iv": [5, 8, 0], "v": [7, 10, 2],
    "II": [2, 6, 9], "III": [4, 8, 11], "other": [0, 4, 7],
}


def load_targets(path):
    """Read a targets_vN.py's TARGETS dict plus each entry's trailing
    provenance comment, without importing it (these files are data, and
    importing them would drag in whatever else happens to be at module
    scope)."""
    with open(path) as fh:
        src = fh.read()
    tree = ast.parse(src)
    targets = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", None) == "TARGETS" for t in node.targets):
            targets = ast.literal_eval(node.value)
            break
    if targets is None:
        raise SystemExit(f"No TARGETS dict found in {path}")

    prov = {}
    for line in src.splitlines():
        m = re.match(r'\s*"([a-z_]+)":\s*\([^)]*\),\s*#\s*(.+)', line)
        if m:
            key, comment = m.group(1), m.group(2).strip()
            token = comment.split("(")[0].split(";")[0].strip().lower()
            if token.startswith("corpus-hooktheory"):
                prov[key] = "corpus-hooktheory"
            elif token.startswith("literature/convention"):
                prov[key] = "literature-convention"
            elif token.startswith("literature"):
                prov[key] = "literature"
            elif token.startswith("csv"):
                prov[key] = "csv"
            else:
                prov[key] = token[:26] or "unknown"
    return {k: list(v) for k, v in targets.items()}, prov


def _literal_assign(path, names):
    """Read top-level literal assignments out of a module by AST, without
    importing it -- so this script stays runnable without numpy/pretty_midi."""
    with open(path) as fh:
        tree = ast.parse(fh.read())
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            name = getattr(node.targets[0], "id", None)
            if name in names:
                found[name] = ast.literal_eval(node.value)
    return found


def load_from_hitmetrics():
    """WEIGHTS, DIATONIC_MAJOR, and the chord-template-match constants, read
    as source (not imported) so this script stays runnable without
    numpy/pretty_midi installed. The three CHORD_TEMPLATE_* constants feed
    the app's JS port of voice_leading.py's identity-preservation gate
    (vlBestTemplateMatch in the template), which re-runs hitmetrics.py's own
    best-template-match formula -- these constants must come from
    hitmetrics.py itself, not be re-guessed in the template, or the gate
    could silently drift out of sync with what actually scores a rendered
    MIDI.

    WEIGHTS now comes from targets.py, not hitmetrics.py: Phase 2.4 made it
    derived output (1/prec per metric) rather than 28 hand floats, so it is
    generated alongside the bands. Reading it from hitmetrics.py used to work
    only because it was hand-written there; after the move that lookup found
    nothing and this raised. It is the same one-source-of-truth argument as the
    bands themselves -- and note WEIGHTS is now the app's only signal of which
    metrics are SCORED, since constraints and reported-only metrics carry no
    weight by construction."""
    hm = _literal_assign(
        os.path.join(SCRIPTS, "hitmetrics.py"),
        {"DIATONIC_MAJOR", "CHORD_TEMPLATE_MISMATCH_PENALTY",
         "CHORD_TEMPLATE_MISSING_PENALTY", "CHORD_TONE_PRESENCE_FRACTION"})
    diatonic = hm.get("DIATONIC_MAJOR")
    mismatch = hm.get("CHORD_TEMPLATE_MISMATCH_PENALTY")
    missing = hm.get("CHORD_TEMPLATE_MISSING_PENALTY")
    presence = hm.get("CHORD_TONE_PRESENCE_FRACTION")

    weights = _literal_assign(os.path.join(SCRIPTS, "targets.py"),
                              {"WEIGHTS"}).get("WEIGHTS")
    if weights is None:
        raise SystemExit("No WEIGHTS dict found in targets.py -- regenerate it "
                         "with `python scripts/derive_targets.py`")
    if mismatch is None or missing is None or presence is None:
        raise SystemExit("Missing one of the CHORD_TEMPLATE_* / CHORD_TONE_PRESENCE_FRACTION "
                          "constants in hitmetrics.py")
    chord_template_constants = {
        "mismatch_penalty": mismatch,
        "missing_penalty": missing,
        "presence_fraction": presence,
    }
    return weights, sorted(diatonic or []), chord_template_constants


def load_dispersion():
    """DISPERSION (per-metric corpus [p20, p80] spread). Unlike load_targets()
    / load_from_hitmetrics(), this one IMPORTS rather than AST-parsing:
    DISPERSION is computed (TARGETS[k][1] - TARGETS[k][0]) rather than
    hardcoded, specifically so it can't drift from the bands it describes.
    targets.py is pure data (no numpy/pretty_midi), so importing it keeps
    this script's no-heavy-deps property intact. Feeds the app's
    riff-centered melody-analysis mode: the width to put around a riff's own
    measured value, taken from the same corpus statistic that produced
    TARGETS itself. Was targets_v8_dispersion.py, a whole module that existed
    only to compute this one dict comprehension."""
    sys.path.insert(0, SCRIPTS)
    import targets
    return dict(targets.DISPERSION)


def load_chord_prior():
    path = os.path.join(REPO, "data", "chord_prior_2020s.json")
    with open(path) as fh:
        data = json.load(fh)
    prior = data["unigram"] if "unigram" in data else data
    meta = data.get("_meta", {})
    return {k: round(float(v), 6) for k, v in prior.items()}, meta


# --- v9 theory-analysis corpus models (Waves 1-4) --------------------------
# The Python analysis engine builds three corpus caches (norm_model.json,
# schema_frames.json, ppm_model.json). The app must stay a single
# self-contained HTML, so we cannot dump all three in wholesale: schema_frames
# is 4.7 MB (17k frames) and ppm_model is 3.1 MB. The reductions below keep
# the injected payload small while preserving what the in-app per-riff
# analysis needs.

SCHEMA_FRAMES_TOP_K = 400  # keep the K most spread-weighted-salient corpus
# schemata. K chosen so the injected table is ~90 KB (verified at build time);
# these are the frames the app checks a riff's usage/avoidance against. The
# long tail (16.7k rare frames, mostly count<=2) is irrelevant to
# "does this riff use / conspicuously avoid the genre's stock schemata."


def load_norm_model():
    """The melody-over-harmony conditional norm + deviation-engine corpus side
    (scripts/norm_model.py's data/norm_model.json, ~38 KB). Small enough to
    inject whole -- it is the P(scale-degree | chord, metrical-position)
    backoff table plus the NCT-treatment and modal-inflection corpus rates the
    app's deviation scoring reads. Built from QC-passed sections only, matching
    how targets_v7/v8 were calibrated."""
    path = os.path.join(REPO, "data", "norm_model.json")
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        return json.load(fh)


def load_schema_frames():
    """Top-K corpus schemata by spread-weighted salience (from
    scripts/schema_mine.py's data/schema_frames.json). We drop each frame's
    per-song name list (the bulk of the size) but keep its integer `spread`,
    so the app can still weight cross-song currency and compute
    conspicuous-avoidance expected counts. totalWindowsByLen + params are kept
    verbatim (the avoidance math needs the corpus window totals)."""
    path = os.path.join(REPO, "data", "schema_frames.json")
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        full = json.load(fh)
    frames = full.get("frames", {})
    ranked = sorted(frames.items(),
                    key=lambda kv: kv[1].get("salience", 0.0), reverse=True)
    top = {}
    for key, f in ranked[:SCHEMA_FRAMES_TOP_K]:
        slim = {k: v for k, v in f.items() if k != "songs"}
        top[key] = slim
    return {
        "params": full.get("params", {}),
        "nSongs": full.get("nSongs"),
        "nSections": full.get("nSections"),
        "totalWindowsByLen": full.get("totalWindowsByLen", {}),
        "topK": SCHEMA_FRAMES_TOP_K,
        "nFramesTotal": len(frames),
        "frames": top,
    }


def load_rhythm_norms():
    """Corpus rhythm norms (scripts/rhythm_analysis.py's rhythm_norms() over the
    QC-passed sections). Unlike norm_model/schema_frames, rhythm_analysis has NO
    on-disk cache (its own module docstring documents this: the norms are
    computed from data/corpus_aligned.json at call time), so the T11 JS port
    would have no corpus side to compare a riff's rhythm against. We compute the
    norm summary HERE at build time and inject it, following the same
    inject-a-corpus-model pattern as load_norm_model()/load_schema_frames()
    above -- the faithful choice documented in the T11 handoff. rhythm_analysis
    imports only the stdlib at module scope (its pretty_midi/riff_lift import is
    deferred into main()), so importing it keeps build_app.py's no-heavy-deps
    property intact. The payload is small (a 16-cell histogram, per-section
    LHL/WNBD distributions of ~84 floats each, four template rates, and the
    swing values) -- exactly what rhythm_analysis.rhythm_deviation() reads."""
    corpus_path = os.path.join(REPO, "data", "corpus_aligned.json")
    if not os.path.exists(corpus_path):
        return None
    sys.path.insert(0, SCRIPTS)
    import rhythm_analysis
    sections = rhythm_analysis.load_corpus_sections(corpus_path)
    return rhythm_analysis.rhythm_norms(sections)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-install", action="store_true",
                    help="write app/hit-lab.html but don't copy to Application Support")
    args = ap.parse_args()

    target_sets, provenance = {}, {}
    for fn in TARGET_FILES:
        path = os.path.join(SCRIPTS, fn)
        if not os.path.exists(path):
            print(f"  [skip] {fn} not found")
            continue
        name = fn[:-3]
        target_sets[name], prov = load_targets(path)
        if name == DEFAULT_SET:
            provenance = prov
        print(f"  [ok] {fn}: {len(target_sets[name])} targets")

    if DEFAULT_SET not in target_sets:
        raise SystemExit(f"{DEFAULT_SET}.py is required but missing")

    weights, diatonic, chord_template_constants = load_from_hitmetrics()
    prior, prior_meta = load_chord_prior()
    dispersion = load_dispersion()
    print(f"  [ok] targets.py: {len(weights)} scored-metric weights")
    print(f"  [ok] chord_prior_2020s.json: {len(prior)} chords "
          f"(n={prior_meta.get('n_songs_final', '?')} songs)")
    print(f"  [ok] targets.py DISPERSION: {len(dispersion)} band widths")

    norm_model = load_norm_model()
    schema_frames = load_schema_frames()
    rhythm_norms = load_rhythm_norms()
    if norm_model is not None:
        lv = norm_model.get("levels", {})
        print(f"  [ok] norm_model.json: {len(lv)} backoff levels, "
              f"{len(norm_model.get('treatment', {}))} treatment stats")
    else:
        print("  [skip] norm_model.json not found (run norm_model.py --build)")
    if schema_frames is not None:
        print(f"  [ok] schema_frames.json: top-{schema_frames['topK']} of "
              f"{schema_frames['nFramesTotal']} frames injected")
    else:
        print("  [skip] schema_frames.json not found (run schema_mine.py --build)")
    if rhythm_norms is not None:
        print(f"  [ok] rhythm_norms: computed from corpus_aligned.json "
              f"({rhythm_norms['nSections']} QC sections, "
              f"{rhythm_norms['histogram16']['nOnsets']} 4/4 onsets)")
    else:
        print("  [skip] rhythm_norms: corpus_aligned.json not found")

    # Metric display order = the default target set's own key order.
    metric_order = list(target_sets[DEFAULT_SET].keys())
    metric_info = {
        k: {"provenance": provenance.get(k, "unknown"), "desc": METRIC_DESC.get(k, "")}
        for k in metric_order
    }

    corpus_n = prior_meta.get("n_songs_final")
    # Counted, not hardcoded. This string said "22-song" long after the QC
    # de-bias pass took the validated corpus to 30.
    validated_n = len(glob.glob(os.path.join(REPO, "data", "validated_midis", "*.mid")))
    corpus_desc = (f"{validated_n}-song Hooktheory-Theorytab corpus"
                   if validated_n else "Hooktheory-Theorytab corpus")
    provenance_line = (
        f"{DEFAULT_SET}.py · {corpus_desc} · "
        f"empirical chord prior ({corpus_n:,} songs)" if corpus_n else
        f"{DEFAULT_SET}.py · {corpus_desc}"
    )

    payload = {
        # A CONTENT DIGEST, not a timestamp. This was date.today(), which made
        # the generated app/hit-lab.html change every single day regardless of
        # whether any input had -- so a "rebuild is a no-op" CI guard would
        # have gone red the day after it was committed, and more importantly
        # a genuinely stale app was indistinguishable from a freshly rebuilt
        # one. A digest answers the question actually being asked ("does this
        # app match the project?") instead of "when did someone run a script?".
        # Filled in below, once the rest of the payload exists.
        "built_digest": None,
        "built_from": TARGET_FILES + ["hitmetrics.py", "chord_prior_2020s.json"],
        "default_target_set": DEFAULT_SET,
        "target_sets": target_sets,
        "weights": weights,
        "dispersion": dispersion,
        "chord_prior": prior,
        "diatonic_major": diatonic,
        "chord_tones": CHORD_TONES,
        "chord_template_constants": chord_template_constants,
        "metric_order": metric_order,
        "metric_info": metric_info,
        "provenance_line": provenance_line,
        # v9 theory-analysis corpus models (norm + schemata). The PPM
        # expectancy model is intentionally NOT injected (3.1 MB; its
        # melody-over-harmony signal overlaps the norm deviation engine, which
        # IS injected) -- the in-app analysis covers the melody_harmony,
        # rhythm, and schema dimensions.
        "norm_model": norm_model,
        "schema_frames": schema_frames,
        # Corpus rhythm norms, computed at build time (rhythm_analysis has no
        # on-disk cache) -- the corpus side of the T11 in-app rhythm deviation.
        "rhythm_norms": rhythm_norms,
    }

    # Digest every injected input (and the template itself), so the stamp
    # changes if and only if something that affects the app actually changed.
    with open(TEMPLATE) as fh:
        template_src = fh.read()
    digest_src = json.dumps({k: v for k, v in payload.items() if k != "built_digest"},
                            sort_keys=True) + template_src
    payload["built_digest"] = hashlib.sha256(digest_src.encode()).hexdigest()[:12]

    html = template_src
    if "/*__PROJECT_DATA__*/" not in html:
        raise SystemExit("Template is missing the /*__PROJECT_DATA__*/ marker")
    html = html.replace("/*__PROJECT_DATA__*/", json.dumps(payload, indent=1))

    with open(OUT_HTML, "w") as fh:
        fh.write(html)
    size_kb = os.path.getsize(OUT_HTML) / 1024
    print(f"\nWrote {os.path.relpath(OUT_HTML, REPO)} ({size_kb:.0f} KB, self-contained)")

    if not args.no_install:
        os.makedirs(INSTALL_DIR, exist_ok=True)
        dest = os.path.join(INSTALL_DIR, "hit-lab.html")
        shutil.copy2(OUT_HTML, dest)
        print(f"Installed to {dest}")
        print("  (Application Support is not TCC-protected, so the .app can read it;")
        print("   ~/Desktop is, which is why the app must not serve from the repo.)")


if __name__ == "__main__":
    main()
