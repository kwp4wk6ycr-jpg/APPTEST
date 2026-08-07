#!/usr/bin/env python3
"""
verify_app_parity.py — prove the app's JS engine agrees with hitmetrics.py.

The app (app/hit-lab.html) reimplements the scorer in JavaScript so it can run
with no Python, no server and no install. That reimplementation is exactly the
kind of thing the eagle-eye audit flagged as a drift risk (finding #9: "app and
Python score chords by different methods"), so it needs to be *checked*, not
trusted.

How it works: the app can export a candidate as JSON (its raw melody / chord /
drum events plus the metrics its own JS engine computed). This script rebuilds
that identical music as a pretty_midi object, scores it with the real
scripts/hitmetrics.py, and diffs the two metric sets.

    # in the app: generate, then "export analysis"  (or use --candidate)
    .venv/bin/python scripts/verify_app_parity.py /path/to/candidate.json

The candidate JSON must contain: tempo, melody [[pitch,start,dur]...],
chords [[roman,start,end]...], drums [[kind,start]...], root, and js_metrics.

Known-acceptable divergence: `mean_chord_surprise` / `chromatic_chord_share`
can differ slightly. The app knows its chord symbols exactly; hitmetrics.py
re-derives them from pitch content per bar (or per ground-truth chord segment
for corpus songs). Identical chords therefore land on the same labels but can
be *counted* a different number of times when one chord sustains across bars.
Everything else must match to within tolerance.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pretty_midi  # noqa: E402
import hitmetrics as h  # noqa: E402
import voice_leading  # noqa: E402 -- the Python DP voicer being checked for parity

# Roman numeral -> semitone offsets above the tonic. Must stay in sync with
# build_app.py's CHORD_TONES (the app voices chords from the same table).
CHORD_TONES = {
    "I": [0, 4, 7], "ii": [2, 5, 9], "iii": [4, 7, 11], "IV": [5, 9, 0],
    "V": [7, 11, 2], "vi": [9, 0, 4], "VII": [11, 3, 6],
    "bVII": [10, 2, 5], "bIII": [3, 7, 10], "bVI": [8, 0, 3],
    "i": [0, 3, 7], "iv": [5, 8, 0], "v": [7, 10, 2],
    "II": [2, 6, 9], "III": [4, 8, 11], "other": [0, 4, 7],
}
DRUM_PITCH = {"kick": 36, "snare": 38, "hat": 42}


def voice_chord(name):
    """Root-position voicing. The table lists the root first, but later tones
    can have a smaller pitch-class number (vi = [9,0,4]); rendering those
    literally puts the wrong note in the bass. Must match the app's
    voiceChord()."""
    tones = CHORD_TONES.get(name, [0, 4, 7])
    out = [tones[0]]
    for t in tones[1:]:
        while t < out[-1]:
            t += 12
        out.append(t)
    return out

# Metrics whose definition legitimately differs (see module docstring).
SOFT = {"mean_chord_surprise", "chromatic_chord_share"}


# Section-name prefix -> Theorytab-style token, mirroring legacy/compose_v8.py's
# own TOKEN dict, so hitmetrics.load_section_labels()'s `__Token__` regex
# recognizes the sidecar this script writes for a rebuilt app MIDI.
SECTION_TOKEN = {
    "chorus": "Chorus", "verse": "Verse", "pre": "PreChorus", "bridge": "Bridge",
}


def _section_token(name):
    for prefix, token in SECTION_TOKEN.items():
        if name.startswith(prefix):
            return token
    return None


def rebuild_midi(d, out_path, use_voiced_chords=True):
    """Rebuild the app's exported candidate as a pretty_midi object.

    use_voiced_chords=True (default): render the chords track from the
    app's own `chords_voiced` (its DP-voiced pitches -- the actual output
    of its voice_progression port), so hitmetrics.py scores exactly what
    the app produces. use_voiced_chords=False renders the OLD flat
    root-position voice_chord() rendering instead -- used as the "before"
    baseline for the harmony-identity-preservation check.
    """
    tempo = d["tempo"]
    root_pc = int(d.get("root", 60)) % 12
    pm = pretty_midi.PrettyMIDI(initial_tempo=tempo)
    mel = pretty_midi.Instrument(80, name="melody")
    ch = pretty_midi.Instrument(0, name="chords")
    dr = pretty_midi.Instrument(0, is_drum=True, name="drums")

    # melody velocity: the app's own shaped per-note velocity (see
    # phraseVelocities() in the template) when present, flat 92 fallback
    # for older exports that don't carry a 4th element.
    for note in d["melody"]:
        pitch, start, dur = note[0], note[1], note[2]
        vel = int(note[3]) if len(note) > 3 else 92
        mel.notes.append(pretty_midi.Note(vel, int(pitch), float(start), float(start) + float(dur)))

    # Each chord gets its own note events, ending slightly early so MIDI tick
    # rounding can't bleed one chord's tones into the next chord's analysis
    # window (compose_v6/v7.py guard the same way with `BAR - 0.02`). Without
    # this, a segment picks up its neighbours' pitch classes and the
    # triad-template match lands on the wrong roman numeral.
    GAP = 0.03
    if use_voiced_chords and "chords_voiced" in d:
        for s, e, pitches in d["chords_voiced"]:
            s, e = float(s), float(e)
            end = max(s + 0.05, e - GAP)
            for p in pitches:
                ch.notes.append(pretty_midi.Note(70, int(p), s, end))
    else:
        for name, s, e in d["chords"]:
            s, e = float(s), float(e)
            end = max(s + 0.05, e - GAP)
            for semi in voice_chord(name):
                ch.notes.append(pretty_midi.Note(70, 48 + root_pc + semi, s, end))

    for kind, s in d["drums"]:
        vel = 64 if kind == "hat" else 100
        dr.notes.append(pretty_midi.Note(vel, DRUM_PITCH[kind], float(s), float(s) + 0.05))

    pm.instruments += [mel, ch, dr]
    pm.write(out_path)

    # Section-label sidecar (same shape hookpad_to_midi.py / legacy/compose_v8.py
    # write) so hitmetrics.py's section-dependent dynamics metrics
    # (chorus_vs_verse_velocity_delta, final_chorus_velocity_lift) are
    # computable on this rebuilt file too, not silently skipped.
    if d.get("sections"):
        sidecar = []
        for sec in d["sections"]:
            token = _section_token(sec["name"])
            fname = f"__{token}__" if token else "__Other__"
            sidecar.append({"start_beat_global_s": sec["start"],
                             "end_beat_global_s": sec["end"], "file": fname})
        with open(out_path + ".sections.json", "w") as fh:
            json.dump(sidecar, fh, indent=2)

    return pm


def merged_chord_events(d, root_pc):
    """Reconstruct the same merged (consecutive-same-name) chord_events the
    app's buildChordEvents() produces, as [start, end, pitches] with
    pitches = root-position voice_chord() rendering -- the shape
    voice_leading.voice_progression() expects, matching legacy/compose_v8.py's own
    CH-dict convention (pitches[0] == root)."""
    events = []
    for name, s, e in d["chords"]:
        if events and events[-1][3] == name:
            events[-1][1] = e
            continue
        pitches = [48 + root_pc + semi for semi in voice_chord(name)]
        events.append([s, e, pitches, name])
    return [[s, e, pitches] for s, e, pitches, _name in events]


def voicing_quality(chord_events):
    """Mean |semitone movement| per voice per transition, and common-tone
    retention rate -- identical definition to tests/test_voice_leading.py's
    own voicing_quality(), reused here so the app's numbers are judged by
    the exact same yardstick as the Python module's own acceptance test."""
    moves, retained, retainable = [], 0, 0
    for i in range(1, len(chord_events)):
        prev = sorted(chord_events[i - 1][2])
        curr = sorted(chord_events[i][2])
        n = min(len(prev), len(curr))
        moves.extend(abs(curr[k] - prev[k]) for k in range(n))
        prev_pcs = set(p % 12 for p in prev)
        curr_pcs = set(p % 12 for p in curr)
        shared = prev_pcs & curr_pcs
        for k in range(n):
            if curr[k] % 12 in shared and prev[k] % 12 in shared:
                retainable += 1
                if curr[k] == prev[k]:
                    retained += 1
    mean_move = sum(moves) / len(moves) if moves else 0.0
    retention = retained / retainable if retainable else 0.0
    return mean_move, retention


# --- tolerances for the NEW checks (voice-leading voicing quality, and
# melody dynamics/velocity shaping) -- separate from --tol (the existing
# relative-tolerance for the 19 shared scalar metrics), because these
# compare a DIFFERENT kind of quantity (aggregate voice-leading statistics
# over a whole progression, and per-note velocity behaviour), not a single
# scalar metric value.
#
# VOICE_MOVEMENT_TOL (semitones): the JS port (app/hit-lab.template.html's
# voiceProgression()) and the Python original (voice_leading.py) run the
# EXACT SAME DP over the EXACT SAME candidate set for the exact same input
# -- same candidate generation, same cost terms, same weights -- so in
# principle they should produce byte-identical output. The one place they
# can legitimately diverge is COST TIES: both languages pick the
# first-encountered minimum with a strict `<` comparison, but "first
# encountered" depends on candidate iteration order, and while this
# implementation mirrors Python's dict/list insertion order deliberately
# (see VL_TEMPLATES' construction and _candidate_voicings' de-dup sort),
# floating-point summation order in the two languages is not guaranteed
# bit-identical, so an exact tie in one language can resolve a hair
# differently in the other and pick a different (but equally-costed)
# candidate at that one step, which can cascade through the DP's
# back-pointers for later chords. A single tie-break flip changes at most
# one or two transitions' worth of movement out of ~70 in a real
# progression, so 0.5 semitones of mean-movement tolerance (a fraction of
# one single-voice step) comfortably covers "a rare tie broke the other
# way" while still catching a genuinely different (non-parity) algorithm.
VOICE_MOVEMENT_TOL = 0.5
# RETENTION_TOL (fraction, 0-1): same tie-break reasoning, expressed as
# allowed drift in the common-tone retention rate -- 5 percentage points
# is roughly one flipped transition's worth of retainable voices in a
# ~70-chord progression.
RETENTION_TOL = 0.05


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidate", help="JSON exported from the app")
    ap.add_argument("--targets", default="targets",
                    help="target module to score against (default: the canonical targets.py)")
    ap.add_argument("--tol", type=float, default=0.02, help="relative tolerance")
    args = ap.parse_args()

    with open(args.candidate) as fh:
        d = json.load(fh)
    if "js_metrics" not in d:
        raise SystemExit("candidate JSON has no 'js_metrics' block")

    targets = __import__(args.targets).TARGETS
    h.TARGETS = targets

    tmp = os.path.join("/tmp", "app_parity_check.mid")
    rebuild_midi(d, tmp, use_voiced_chords=True)
    res = h.analyze(tmp)
    py, js = res["metrics"], d["js_metrics"]

    print(f"{'metric':30}{'app (JS)':>12}{'hitmetrics.py':>15}   verdict")
    print("-" * 74)
    hard_fail = []
    for k in targets:
        if k not in js or k not in py:
            continue
        a, b = float(js[k]), float(py[k])
        tol = max(args.tol * max(abs(a), abs(b)), args.tol)
        ok = abs(a - b) <= tol
        if ok:
            verdict = "match"
        elif k in SOFT:
            verdict = "differs (expected)"
        else:
            verdict = "MISMATCH"
            hard_fail.append(k)
        print(f"{k:30}{a:>12.3f}{b:>15.3f}   {verdict}")
    print("-" * 74)

    # =========================================================================
    # NEW CHECK (a): chord-voicing parity -- voice_leading.voice_progression()
    # vs. the app's own JS port (voiceProgression() in the template), on the
    # SAME chord progression + melody. Compares voice-leading QUALITY
    # (mean movement, common-tone retention -- the same yardstick
    # tests/test_voice_leading.py itself uses), not byte-identical output.
    # =========================================================================
    voicing_ok = True
    if "chords_voiced" in d:
        root_pc = int(d.get("root", 60)) % 12
        chord_events = merged_chord_events(d, root_pc)
        melody_notes = [(float(n[1]), float(n[1]) + float(n[2]), int(n[0])) for n in d["melody"]]
        py_voiced = voice_leading.voice_progression(chord_events, melody_notes)
        py_voiced_events = [[s, e, pitches] for s, e, pitches in py_voiced]
        app_voiced_events = [[s, e, pitches] for s, e, pitches in d["chords_voiced"]]

        mv_py, ret_py = voicing_quality(py_voiced_events)
        mv_app, ret_app = voicing_quality(app_voiced_events)
        mv_root, ret_root = voicing_quality(chord_events)  # old flat root-position baseline

        print("\n=== NEW: chord-voicing quality parity (voice_leading.py vs. app JS port) ===")
        print(f"  root-position baseline:  mean movement={mv_root:.3f}  retention={ret_root:.2%}")
        print(f"  Python voice_leading.py: mean movement={mv_py:.3f}  retention={ret_py:.2%}")
        print(f"  App JS voiceProgression: mean movement={mv_app:.3f}  retention={ret_app:.2%}")
        mv_diff, ret_diff = abs(mv_py - mv_app), abs(ret_py - ret_app)
        voicing_ok = mv_diff <= VOICE_MOVEMENT_TOL and ret_diff <= RETENTION_TOL
        print(f"  |mean movement diff|={mv_diff:.3f}  (tol {VOICE_MOVEMENT_TOL})   "
              f"|retention diff|={ret_diff:.3f}  (tol {RETENTION_TOL})   "
              f"{'match' if voicing_ok else 'MISMATCH'}")
        # both must also genuinely improve on the old flat root-position
        # rendering -- otherwise "parity" would be trivially satisfied by two
        # engines that both do nothing.
        improved = mv_py < mv_root and mv_app < mv_root
        print(f"  both engines improve on root-position baseline: {'yes' if improved else 'NO'}")
        voicing_ok = voicing_ok and improved
    else:
        print("\n=== NEW: chord-voicing quality parity ===\n  SKIPPED -- candidate JSON has no 'chords_voiced' "
              "(export from an app build that predates the voice-leading port)")
        voicing_ok = False

    # =========================================================================
    # NEW CHECK (b): melody dynamics/velocity shaping is genuinely non-flat,
    # and hitmetrics.py's dynamics metrics (added in targets_v8) are
    # COMPUTABLE (not skipped as degenerate/constant velocity), mirroring
    # what legacy/compose_v8.py demonstrated in Python.
    # =========================================================================
    dyn_keys = ["downbeat_vs_weakbeat_velocity_delta", "phrase_velocity_arc_range",
                "melody_velocity_range_full_track", "melody_velocity_std_dev",
                "chorus_vs_verse_velocity_delta", "final_chorus_velocity_lift"]
    print("\n=== NEW: melody dynamics (velocity) non-degenerate check ===")
    vels = [n[3] for n in d["melody"] if len(n) > 3]
    vel_flat = (len(set(vels)) <= 1) if vels else True
    print(f"  exported note count with velocity data: {len(vels)}/{len(d['melody'])}  "
          f"distinct velocity values: {len(set(vels)) if vels else 0}  "
          f"{'FLAT (degenerate)' if vel_flat else 'varied'}")
    dyn_ok = not vel_flat
    computed, skipped = [], []
    for k in dyn_keys:
        (computed if k in py else skipped).append(k)
    print(f"  hitmetrics.py dynamics metrics computed: {', '.join(computed) if computed else '(none)'}")
    if skipped:
        print(f"  hitmetrics.py dynamics metrics SKIPPED: {', '.join(skipped)}")
    for k in computed:
        print(f"    {k:38}{py[k]:>10.3f}")
    dyn_ok = dyn_ok and len(computed) >= 4  # section-dependent ones need >=2 chorus/verse spans; expect most present
    print(f"  {'PASS' if dyn_ok else 'FAIL'} -- dynamics are non-flat and metrics are computable, not skipped.")

    print()
    if hard_fail:
        print(f"FAIL — {len(hard_fail)} shared-definition metric(s) diverge: {', '.join(hard_fail)}")
        return 1
    if not voicing_ok:
        print("FAIL — chord-voicing quality parity check failed (see above).")
        return 1
    if not dyn_ok:
        print("FAIL — melody dynamics/velocity check failed (see above).")
        return 1
    print("PASS — the app's engine agrees with hitmetrics.py on every metric whose definition is shared, "
          "its chord voicing matches voice_leading.py's quality within tolerance, and melody dynamics are "
          "non-degenerate and scoreable.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
