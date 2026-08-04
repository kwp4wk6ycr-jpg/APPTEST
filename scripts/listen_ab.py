#!/usr/bin/env python3
"""
listen_ab.py -- ROADMAP 6.3: blind A/B of generated material against real songs.

    python scripts/listen_ab.py --build --audio     # cut the pairs, print the sheet
    python scripts/listen_ab.py --score A B A A B A # grade your answers

WHY THIS IS THE ONLY GATE THAT COUNTS
=====================================
Every other number in this project is a metric, and metrics are what a search
Goodharts. Phase 5 demonstrated that in one run: the beam improved its objective
while drifting away from the corpus on a metric it could not see. Phase 6.1's
holdout coverage is honest calibration and still says nothing about quality -- a
perfectly calibrated band file describes music it was not built from and cannot
tell you whether any of it is worth hearing.

So the question "is the generated material any good" has exactly one instrument
left, and it is a person. The forced choice below is the cheapest version of it
that still yields a number: if a listener cannot pick the human-written song out
of a pair better than chance, the generator is indistinguishable on the axis
this project actually cares about. If they pick it every time, it is not, and
the *reasons* they give are the roadmap for what to fix.

THE RENDERING MUST NOT BE THE TELL, AND IT WAS
==============================================
Measured before building anything. The two sides ship completely different
instrumentation:

    corpus  data/validated_midis/*.mid   bass(33) + chords(0, piano)  + melody(53, voice)
    beam    compose.render()             chords(48, strings) + melody(80, synth lead)

A listener identifies the synth lead against a voice patch in about one second,
using no musical judgement whatever, and the whole exercise measures General MIDI
program numbers. So both sides are normalised to identical rendering before
anything is cut: same two tracks, same programs, same constant velocities, same
clip length.

What that normalisation costs is stated rather than hidden. It strips the bass
line from the corpus side, because the generator does not write one -- so this
compares melody and harmony, which is what the generator claims to produce, and
not arrangement, which it does not. A listener who would have used the bass to
judge the real song is deprived of it. That is the correct trade: an unfair
advantage removed from the corpus side is better than a free tell handed to it.

WHAT A RESULT MEANS
===================
n=6 pairs, forced choice, chance is 50%. Getting all six right has an exact
binomial p of 1/64 = 0.016, so six pairs is enough to detect an obvious
difference and nowhere near enough to establish indistinguishability -- 3/6 is
not evidence of parity, it is evidence of a small sample. The number to report
is the count and its p-value, never "the generator passed".
"""
import argparse
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import compose
import ear_check
import melody_gen
import search

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIDIS = os.path.join(ROOT, "data", "validated_midis")

N_PAIRS = 6
CLIP_SECONDS = 30.0

MELODY_PROGRAM = 53      # Voice Oohs -- what the corpus MIDIs already use
CHORD_PROGRAM = 0        # Acoustic Grand -- likewise
MELODY_VELOCITY = 100    # the corpus's own constant; generated writes 92
CHORD_VELOCITY = 64
# Both sides get all four. The values are the corpus's, so the corpus side is
# unchanged by the normalisation and only the generated side moves -- which is
# the safer direction: it cannot make a real song sound synthetic.

KEEP_TRACKS = ("melody", "chords")
# Bass is dropped from the corpus side because the generator has none. See the
# module docstring on what that costs.


def normalise(pm):
    """Force both sides onto identical rendering. Returns a new PrettyMIDI."""
    import pretty_midi
    out = pretty_midi.PrettyMIDI(initial_tempo=_tempo_of(pm))
    for want in KEEP_TRACKS:
        src = next((i for i in pm.instruments
                    if (i.name or "").lower().startswith(want)), None)
        if src is None:
            continue
        prog = MELODY_PROGRAM if want == "melody" else CHORD_PROGRAM
        vel = MELODY_VELOCITY if want == "melody" else CHORD_VELOCITY
        inst = pretty_midi.Instrument(program=prog, name=want)
        for n in src.notes:
            inst.notes.append(pretty_midi.Note(
                velocity=vel, pitch=n.pitch, start=n.start, end=n.end))
        out.instruments.append(inst)
    return out


def _tempo_of(pm):
    tempi = pm.get_tempo_changes()[1]
    return float(tempi[0]) if len(tempi) else 120.0


def _trim(pm, seconds):
    """Keep the first `seconds`, dropping notes that start after it."""
    import pretty_midi
    out = pretty_midi.PrettyMIDI(initial_tempo=_tempo_of(pm))
    for inst in pm.instruments:
        keep = pretty_midi.Instrument(program=inst.program, name=inst.name)
        for n in inst.notes:
            if n.start >= seconds:
                continue
            keep.notes.append(pretty_midi.Note(
                velocity=n.velocity, pitch=n.pitch, start=n.start,
                end=min(n.end, seconds)))
        if keep.notes:
            out.instruments.append(keep)
    return out


# ---------------------------------------------------------------------------
# The two sides
# ---------------------------------------------------------------------------
def corpus_clip(slug, seconds=CLIP_SECONDS):
    """A real song's chorus, normalised. Reuses ear_check's section logic so
    there is one definition of "which section" in the project."""
    import pretty_midi
    secs = ear_check.sections_of(slug)
    pick = ear_check._section_for(secs)
    if pick is None:
        return None
    _label, a, b = pick[0], pick[1], pick[2]
    src = pretty_midi.PrettyMIDI(os.path.join(MIDIS, f"{slug}.mid"))
    cut = pretty_midi.PrettyMIDI(initial_tempo=_tempo_of(src))
    for inst in src.instruments:
        keep = pretty_midi.Instrument(program=inst.program, name=inst.name)
        for n in inst.notes:
            if n.start >= b or n.end <= a:
                continue
            keep.notes.append(pretty_midi.Note(
                velocity=n.velocity, pitch=n.pitch,
                start=max(0.0, n.start - a), end=min(b, n.end) - a))
        if keep.notes:
            cut.instruments.append(keep)
    return _trim(normalise(cut), seconds)


def generated_clip(records, info, seconds=CLIP_SECONDS):
    """A generated song's hook material, normalised the same way.

    THE SECTION MUST BE RETIMED TO BAR 0 AND THAT IS NOT A DETAIL.
    search._hook_records() returns SECTION-LOCAL records, while compose.render()
    selects each section's notes by ABSOLUTE bar (`startBar <= bar < startBar +
    bars`) in order to voice its chords. Handing it local records alongside a
    section that still says startBar=14 makes the chord voicer look for notes in
    bars 14-28, find none, and emit a melody with NO HARMONY UNDER IT.
    Measured: 1 of 6 generated clips came out melody-only, which in a blind test
    against real songs is not a subtle artefact -- it is the answer, printed.
    """
    hook, section = _hook_section(records, info)
    if not hook or section is None:
        return None
    pm = compose.render(hook, {**info, "sections": [{**section, "startBar": 0}]})
    return _trim(normalise(pm), seconds)


def _hook_section(records, info):
    """(section-local records, the section dict) for the most-repeated material.

    Derived from the form's own `literal` flag, the same rule compose.measure()
    and search._hook_records() use, so all three agree on what the hook is.
    """
    groups = {}
    for s in info["sections"]:
        groups.setdefault(s["materialId"], []).append(s)
    best, n = None, -1
    for _mid, group in groups.items():
        if any(g["literal"] for g in group) and len(group) > n:
            best, n = group, len(group)
    if best is None:
        return [], None
    first = next((s for s in best if s["variant"] == 0), best[0])
    return compose._slot_records(records, first), first


def corpus_slugs():
    return sorted(f[:-4] for f in os.listdir(MIDIS) if f.endswith(".mid"))


# ---------------------------------------------------------------------------
# Building the test
# ---------------------------------------------------------------------------
def build(out_dir, n_pairs=N_PAIRS, seed=0, audio=False, model=None):
    os.makedirs(out_dir, exist_ok=True)
    rng = random.Random(seed)
    model = model or melody_gen.load_model()

    songs = corpus_slugs()
    rng.shuffle(songs)
    fam = search.family(n=n_pairs, seed=seed, model=model,
                        width=search.BEAM_WIDTH, proposals=search.PROPOSALS_PER_SLOT)

    pairs, key, ci = [], [], 0
    for i, member in enumerate(fam["members"][:n_pairs], 1):
        gen = generated_clip(member["records"], member["info"])
        real = None
        while real is None and ci < len(songs):
            real = corpus_clip(songs[ci])
            ci += 1
        if gen is None or real is None:
            continue
        # EQUALISE LENGTH WITHIN THE PAIR. A generated 14-bar chorus at 122 BPM
        # runs 27.5 s while a corpus clip is trimmed to a full 30, and that
        # difference survives into the audio: measured, three of six generated
        # m4a files came out 210-306 KB against 356-373 KB for every real one,
        # so sorting the directory by file size scored better than listening.
        # Cross-pair length may vary -- a forced choice only ever compares the
        # two clips in front of it -- but within a pair they must match.
        span = min(gen.get_end_time(), real.get_end_time())
        gen, real = _trim(gen, span), _trim(real, span)
        # Blind: which of A/B is the real song is a coin flip per pair, and the
        # answer goes in a file the listener is told not to open.
        gen_is_a = rng.random() < 0.5
        a, b = (gen, real) if gen_is_a else (real, gen)
        pa = os.path.join(out_dir, f"pair{i:02d}_A.mid")
        pb = os.path.join(out_dir, f"pair{i:02d}_B.mid")
        a.write(pa)
        b.write(pb)
        entry = {"pair": i, "real": "B" if gen_is_a else "A",
                 "corpusSong": songs[ci - 1], "generatedSeed": member["seed"],
                 "generatedBpm": member["bpm"], "A": pa, "B": pb,
                 "audioA": None, "audioB": None}
        if audio:
            entry["audioA"] = ear_check.render_audio(pa, pa[:-4] + ".m4a")
            entry["audioB"] = ear_check.render_audio(pb, pb[:-4] + ".m4a")
        pairs.append(entry)
        key.append(entry["real"])

    with open(os.path.join(out_dir, "ANSWERS.json"), "w") as fh:
        json.dump({"key": key, "pairs": pairs, "seed": seed}, fh, indent=2)
    return pairs


def sheet(pairs, out_dir):
    L = ["# Blind A/B — generated material against real songs", "",
         f"{len(pairs)} pairs. In each pair one clip is a real charting song and",
         "one was generated by this repo. Both are melody + chords only, same",
         "instruments, same velocities, same length — the rendering carries no",
         "information, deliberately (it used to: the generator shipped a synth",
         "lead against the corpus's voice patch, which gave the answer away in a",
         "second).", "",
         "**Do not open `ANSWERS.json` until you have written all your answers down.**",
         "",
         "For each pair, answer three things:", "",
         "1. **Which is the real song, A or B?** Force a choice even when unsure.",
         "2. **How sure?** guess / fairly / certain.",
         "3. **What gave it away?** One phrase. This is the most useful field on",
         "   the sheet — it is the only place the project learns *how* the",
         "   generated material fails, rather than that it does.", "",
         "Then: `python scripts/listen_ab.py --score <your answers>`", "",
         "e.g. `python scripts/listen_ab.py --score A B B A A B`", "", "---", ""]
    for p in pairs:
        L.append(f"## Pair {p['pair']}")
        L.append("")
        a_aud = f" · `{os.path.relpath(p['audioA'], ROOT)}`" if p.get("audioA") else ""
        b_aud = f" · `{os.path.relpath(p['audioB'], ROOT)}`" if p.get("audioB") else ""
        L.append(f"- **A** — `{os.path.relpath(p['A'], ROOT)}`{a_aud}")
        L.append(f"- **B** — `{os.path.relpath(p['B'], ROOT)}`{b_aud}")
        L.append("")
        L.append("real = ☐ A  ☐ B     sure = ☐ guess ☐ fairly ☐ certain")
        L.append("")
        L.append("gave it away: ________________________________________")
        L.append("")
    L.append("---")
    L.append("")
    L.append("**Six pairs cannot establish that the generator passes.** Chance is")
    L.append("50%, so 3/6 is what a coin does and is not evidence of parity — it")
    L.append("is evidence of a small sample. What six pairs CAN do is detect an")
    L.append("obvious difference: 6/6 has an exact binomial p of 1/64 = 0.016.")
    path = os.path.join(out_dir, "LISTEN_AB.md")
    with open(path, "w") as fh:
        fh.write("\n".join(L))
    return path


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------
def binomial_p(correct, n, p=0.5):
    """P(>= `correct` successes | chance). Exact, two-sided not needed: the
    hypothesis of interest is one-tailed (the listener does better than chance)."""
    def c(n, k):
        return math.factorial(n) // (math.factorial(k) * math.factorial(n - k))
    return sum(c(n, k) * (p ** k) * ((1 - p) ** (n - k))
               for k in range(correct, n + 1))


def score(answers, out_dir):
    with open(os.path.join(out_dir, "ANSWERS.json")) as fh:
        data = json.load(fh)
    key = data["key"]
    answers = [a.strip().upper() for a in answers]
    if len(answers) > len(key):
        raise SystemExit(f"expected at most {len(key)} answers, "
                         f"got {len(answers)}")
    # A short sheet is scored at the length actually answered, NOT padded out to
    # len(key). Padding would either invent answers or count unheard pairs as
    # wrong, and both corrupt the p-value in the direction that flatters the
    # test. n is what the listener heard; the unanswered pairs are reported as
    # unanswered and excluded from the denominator.
    key = key[:len(answers)]
    hits = [a == k for a, k in zip(answers, key)]
    n, correct = len(key), sum(hits)
    return {"n": n, "correct": correct, "accuracy": correct / n,
            "unanswered": len(data["key"]) - n,
            "p": binomial_p(correct, n), "detail": [
                {"pair": d["pair"], "answered": a, "real": k, "correct": h,
                 "corpusSong": d["corpusSong"], "generatedSeed": d["generatedSeed"]}
                for d, a, k, h in zip(data["pairs"], answers, key, hits)]}


def report_score(s):
    L = [f"BLIND A/B RESULT   {s['correct']} of {s['n']} correct "
         f"({s['accuracy']:.0%}; chance is 50%)",
         f"  exact binomial p = {s['p']:.3f}  "
         f"(P of doing this well or better by guessing)", ""]
    if s.get("unanswered"):
        L.insert(2, f"  {s['unanswered']} pair(s) unanswered and excluded -- "
                    f"a shorter sheet is a weaker test, not a cleaner one.")
    for d in s["detail"]:
        mark = "correct" if d["correct"] else "WRONG"
        L.append(f"  pair {d['pair']}: said {d['answered']}, real was "
                 f"{d['real']} -- {mark}   "
                 f"(real: {d['corpusSong']}, generated: seed {d['generatedSeed']})")
    L.append("")
    if s["p"] < 0.05:
        L.append("  The listener told them apart. That is the expected result and")
        L.append("  the useful content is in the 'gave it away' column, not here.")
    elif s["correct"] == s["n"]:
        # A perfect score that misses p<0.05 is NOT the same event as a
        # near-chance score that misses it, and reporting them with one
        # sentence reads as "no difference found" when the listener in fact
        # made no mistakes. The floor at n is 0.5**n, so n=4 cannot clear 0.05
        # however well anyone listens: this is the sheet being too short, not
        # the generator being close.
        L.append("  Perfect score, but %d pairs cannot reach p<0.05 -- the floor"
                 % s["n"])
        L.append("  at n=%d is %.3f. The listener made no mistakes; the SHEET is"
                 % (s["n"], 0.5 ** s["n"]))
        L.append("  too short to prove it. Do not read this as parity. Five")
        L.append("  answered pairs would have cleared it (0.031).")
    else:
        L.append("  Not distinguishable at this sample size. Read that as 'no")
        L.append("  obvious difference was detected in n=%d pairs', NOT as parity"
                 % s["n"])
        L.append("  -- see the sheet's closing note on what six pairs cannot do.")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--audio", action="store_true")
    ap.add_argument("--score", nargs="*", metavar="ANSWER")
    ap.add_argument("--pairs", type=int, default=N_PAIRS)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "listen_ab"))
    a = ap.parse_args(argv)

    if a.score:
        print(report_score(score(a.score, a.out)))
        return 0
    if not a.build:
        ap.print_help()
        return 0
    pairs = build(a.out, n_pairs=a.pairs, seed=a.seed, audio=a.audio)
    path = sheet(pairs, a.out)
    print(f"built {len(pairs)} pairs in {a.out}")
    print(f"read {path}  --  do NOT open ANSWERS.json first")
    return 0


if __name__ == "__main__":
    sys.exit(main())
