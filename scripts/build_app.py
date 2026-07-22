#!/usr/bin/env python3
"""
build_app.py — generate the standalone Hit Lab app from the project itself.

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
  ~/Library/Application Support/Hit Lab/hit-lab.html (what "Hit Lab.app" opens)

The install copy exists because macOS TCC blocks a Finder-launched unsigned
app from reading anything under ~/Desktop (verified: `ls` and `head` both
return EPERM with no permission prompt). ~/Library/Application Support is not
TCC-protected, so the app opens reliably from there. This script is run from
a normal shell, which *does* have Desktop permission, so it can do the copy.
"""

import argparse
import ast
import datetime
import json
import os
import re
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO, "scripts")
TEMPLATE = os.path.join(REPO, "app", "hit-lab.template.html")
OUT_HTML = os.path.join(REPO, "app", "hit-lab.html")
INSTALL_DIR = os.path.expanduser("~/Library/Application Support/Hit Lab")

TARGET_FILES = ["targets_v5.py", "targets_v6.py", "targets_v7.py"]
DEFAULT_SET = "targets_v7"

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


def load_from_hitmetrics():
    """WEIGHTS, DIATONIC_MAJOR, and the chord-template-match constants, read
    as source (not imported) so this script stays runnable without
    numpy/pretty_midi installed. The three CHORD_TEMPLATE_* constants feed
    the app's JS port of voice_leading.py's identity-preservation gate
    (vlBestTemplateMatch in the template), which re-runs hitmetrics.py's own
    best-template-match formula -- these constants must come from
    hitmetrics.py itself, not be re-guessed in the template, or the gate
    could silently drift out of sync with what actually scores a rendered
    MIDI."""
    with open(os.path.join(SCRIPTS, "hitmetrics.py")) as fh:
        src = fh.read()
    tree = ast.parse(src)
    weights, diatonic = None, None
    mismatch = missing = presence = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            name = getattr(node.targets[0], "id", None)
            if name == "WEIGHTS":
                weights = ast.literal_eval(node.value)
            elif name == "DIATONIC_MAJOR":
                diatonic = ast.literal_eval(node.value)
            elif name == "CHORD_TEMPLATE_MISMATCH_PENALTY":
                mismatch = ast.literal_eval(node.value)
            elif name == "CHORD_TEMPLATE_MISSING_PENALTY":
                missing = ast.literal_eval(node.value)
            elif name == "CHORD_TONE_PRESENCE_FRACTION":
                presence = ast.literal_eval(node.value)
    if weights is None:
        raise SystemExit("No WEIGHTS dict found in hitmetrics.py")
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
    / load_from_hitmetrics(), this one actually IMPORTS targets_v8_dispersion
    rather than AST-parsing it as a literal: DISPERSION is itself computed
    (TARGETS[k][1] - TARGETS[k][0]) rather than hardcoded, specifically so it
    can't drift from targets_v8.TARGETS -- see that file's header. Both
    targets_v8.py and targets_v8_dispersion.py are pure data/arithmetic (no
    numpy/pretty_midi), so importing them keeps this script's
    no-heavy-deps property intact. Feeds the app's riff-centered
    melody-analysis mode: the width to put around a riff's own measured
    value, taken from the same corpus statistic that produced TARGETS
    itself."""
    sys.path.insert(0, SCRIPTS)
    import targets_v8_dispersion
    return dict(targets_v8_dispersion.DISPERSION)


def load_chord_prior():
    path = os.path.join(REPO, "data", "chord_prior_2020s.json")
    with open(path) as fh:
        data = json.load(fh)
    prior = data["unigram"] if "unigram" in data else data
    meta = data.get("_meta", {})
    return {k: round(float(v), 6) for k, v in prior.items()}, meta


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
    print(f"  [ok] hitmetrics.py: {len(weights)} weights")
    print(f"  [ok] chord_prior_2020s.json: {len(prior)} chords "
          f"(n={prior_meta.get('n_songs_final', '?')} songs)")
    print(f"  [ok] targets_v8_dispersion.py: {len(dispersion)} dispersion widths")

    # Metric display order = the default target set's own key order.
    metric_order = list(target_sets[DEFAULT_SET].keys())
    metric_info = {
        k: {"provenance": provenance.get(k, "unknown"), "desc": METRIC_DESC.get(k, "")}
        for k in metric_order
    }

    corpus_n = prior_meta.get("n_songs_final")
    provenance_line = (
        f"{DEFAULT_SET}.py · 22-song Hooktheory-Theorytab corpus · "
        f"empirical chord prior ({corpus_n:,} songs)" if corpus_n else
        f"{DEFAULT_SET}.py · 22-song Hooktheory-Theorytab corpus"
    )

    payload = {
        "built_at": datetime.date.today().isoformat(),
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
    }

    with open(TEMPLATE) as fh:
        html = fh.read()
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
