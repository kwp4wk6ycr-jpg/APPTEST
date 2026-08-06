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

AND THE RENDERING WAS *STILL* THE TELL, IN A FOURTH WAY
=======================================================
Rounds 1 and 2 ran with the normalisation above and the listener scored 6/6 then
4/4. Auditing the round-2 kit afterwards found that no musical judgement was
needed for either: FIVE cheap statistics separated the two sides with no overlap
at all, and every one of them is a consequence of a single fact.

    compose.render(records, info, tonic_midi=60)

Every generated song is in C with its tonic pinned to middle C, and the melody
window is tonic-relative (+/- the measured pitch-range band around
TESSITURA_CENTRE_SEMITONES), so generated melody cannot go above 67 or below 50
BY CONSTRUCTION. The corpus is in its original keys: 10 distinct most-common
pitch classes across 30 songs, melody medians spanning 57-78. Measured on the
round-2 kit, real vs generated, six pairs, no overlap on any of these:

    melody top      68..74   vs  65..67      PERFECT separation
    chord top       63..76   vs  57..60      PERFECT
    chord bottom    46..51   vs  36..45      PERFECT
    melody median   62..69   vs  60..64      6/6 within-pair
    melody bottom   52..63   vs  50..52      6/6 within-pair

"Pick the higher-sounding one" scores 6/6 without hearing a phrase. So both
sides are now transposed to a common melody median (`transpose_to_median`) --
semitone-exact, and that precision is load-bearing: quantising the shift to
whole octaves was measured and leaves chord-top separating perfectly.

TWO TELLS SURVIVE TRANSPOSITION AND ARE NOT HARNESS BUGS
========================================================
They are properties of the generated music, so they are reported rather than
normalised away -- erasing them would be erasing the thing under test.

  * CHORD TOP RELATIVE TO MELODY: real +8..-2 semitones, generated 0..-5, 6/6.
    Real arrangements put the top of the voicing at or above the topline; this
    generator's voicer sits under it. An arrangement defect, not a key defect.
  * SHORTEST NOTE: real >= 0.11 s, generated <= 0.10 s, no overlap. The
    generator rides ARTICULATE_DURATION_FLOOR_S (60 ms) in a way no real
    transcription does.

THE AUDIT IS NOW PART OF THE BUILD
==================================
Four tells have been found by hand, one per round, each after the listener had
already scored. That is a bad rate and a worse method, so `tell_audit()` runs at
build time over every cheap statistic and prints any that separates the sides
with no overlap. It cannot prove a kit is clean -- a tell nobody thought to
compute is invisible to it, which is how all four of these survived -- but it
ends the specific failure of shipping a kit whose answer is in its own numbers.

RECOGNITION IS A SEPARATE PROBLEM AND --obscure IS ONLY A PARTIAL ANSWER
=======================================================================
Three of the listener's four round-2 reasons were "I recognise the melody",
which measures corpus fame, not generation quality: these are charting songs and
the clip was deliberately the chorus. `--obscure` clips a non-hook section
instead (verse, bridge, pre-chorus) on BOTH sides, so the comparison stays
like-for-like -- a generated chorus against a real verse would just be a
different free answer. It lowers recognition; it cannot eliminate it, and a
listener who names the song should still say so on the sheet.

WHAT A RESULT MEANS
===================
n=6 pairs, forced choice, chance is 50%. Getting all six right has an exact
binomial p of 1/64 = 0.016, so six pairs is enough to detect an obvious
difference and nowhere near enough to establish indistinguishability -- 3/6 is
not evidence of parity, it is evidence of a small sample. The number to report
is the count and its p-value, never "the generator passed".
"""
import argparse
import collections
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

NORMALISE_MEDIAN_PITCH = 62
# Where both sides' melody medians are moved to. The value is arbitrary and the
# EQUALITY is not: any common target removes register as a free answer. 62 (D4)
# is the corpus's own median-of-medians, so the corpus side moves least.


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


def _median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2]


def transpose_to_median(pm, target=NORMALISE_MEDIAN_PITCH):
    """Shift the whole clip so its melody's median pitch lands on `target`.

    ONE DELTA FOR EVERY TRACK. Moving melody and chords by different amounts
    would flatten the melody-against-harmony relationship, which is musical
    content and is precisely what the listener is being asked to judge. The
    only thing this removes is absolute key and register.

    SEMITONE-EXACT, NOT OCTAVE-QUANTISED, and that is measured rather than
    assumed. Rounding the shift to whole octaves preserves each clip's pitch
    class -- which sounds like the more conservative choice and is not: on the
    round-2 kit it left chord-top separating the two sides perfectly (real
    63..70 against generated 57..60), because the generated voicing sits at a
    fixed offset from a fixed tonic. The exact shift removes all five perfect
    separations; the octave shift removes three.

    Clips with no melody track are returned unchanged -- there is nothing to
    centre on, and inventing a delta from the chords would move the two sides
    by rules that differ.
    """
    import pretty_midi
    mel = next((i for i in pm.instruments
                if (i.name or "").lower().startswith("melody")), None)
    if mel is None or not mel.notes:
        return pm
    delta = int(target) - _median(n.pitch for n in mel.notes)
    if not delta:
        return pm
    out = pretty_midi.PrettyMIDI(initial_tempo=_tempo_of(pm))
    for inst in pm.instruments:
        keep = pretty_midi.Instrument(program=inst.program, name=inst.name)
        for n in inst.notes:
            # Clamped to the valid MIDI range. A clamp that fires is a silent
            # distortion of the clip, so it is counted and surfaced by
            # tell_audit rather than merely applied.
            keep.notes.append(pretty_midi.Note(
                velocity=n.velocity, pitch=max(0, min(127, n.pitch + delta)),
                start=n.start, end=n.end))
        out.instruments.append(keep)
    return out


def _trim(pm, seconds):
    """Keep the first `seconds`, dropping notes that start after it.

    A NOTE CLIPPED TO NOTHING IS DROPPED, NOT WRITTEN. Clipping at the boundary
    leaves fragments -- a note starting 3 ms before the cut becomes a 3 ms note
    -- and the first version wrote them. They are inaudible, so they are not
    part of what the listener hears; but they ARE part of every duration
    statistic computed over the clip, and `melody_shortest_note_s` is one of the
    tells tell_audit reports. Measured: an obscure-mode corpus clip came out
    with a shortest note of 0.0 s, which is not a fact about the song. The
    threshold is the CORPUS floor, not the metric's.

    IT USED TO BE hitmetrics' 0.06 s audibility floor -- the same conflation
    §13.7 names one layer down, surviving in the harness after the generator was
    fixed. MEASURED 2026-08-05, on the first kit cut after WRITE_DURATION_FLOOR_S
    landed: a generated clip reported a shortest note of 0.08 s. That is shorter
    than anything the generator writes (0.0934) and shorter than any note in the
    6582-note corpus (0.09375). Neither side plays it; the trim manufactured it,
    and it went straight into `melody_shortest_note_s`, which is one of the
    statistics tell_audit reports. A boundary fragment shorter than the shortest
    note the corpus contains is not a fact about either side.
    """
    import pretty_midi
    floor = melody_gen.WRITE_DURATION_FLOOR_S
    out = pretty_midi.PrettyMIDI(initial_tempo=_tempo_of(pm))
    for inst in pm.instruments:
        keep = pretty_midi.Instrument(program=inst.program, name=inst.name)
        for n in inst.notes:
            if n.start >= seconds or min(n.end, seconds) - n.start < floor:
                continue
            keep.notes.append(pretty_midi.Note(
                velocity=n.velocity, pitch=n.pitch, start=n.start,
                end=min(n.end, seconds)))
        if keep.notes:
            out.instruments.append(keep)
    return out


# ---------------------------------------------------------------------------
# The tell audit
# ---------------------------------------------------------------------------
def surface_stats(pm):
    """Cheap statistics a listener could use without musical judgement.

    Deliberately shallow. Anything requiring a key estimate or a chord analysis
    is not what this is for: the failure mode being guarded is a kit that can be
    solved with `min()` and `len()`, which is how the program-number, file-size
    and register tells all shipped.

    `chord_onsets` IS A COUNT AND SAYS NOTHING ABOUT SPACING. 17 statistics
    reported the round-3 kit clean and a human listener found the tell in one
    pass anyway: "no harmonic rhythm" -- four of six generated clips had exactly
    ONE distinct chord inter-onset interval, 4.0 beats, a chord attack on every
    downbeat and nowhere else. A clip with 8 evenly-spaced chord attacks and a
    clip with 8 unevenly-spaced ones produce the identical `chord_onsets`, so
    the audit was blind to the one difference the ear caught immediately. The
    `chord_ioi_*` statistics look at the gaps between onsets instead of merely
    counting them. This does NOT make the audit complete -- it still checks
    only the statistics someone thought to write down, and this is one more
    someone thought of late, after a listener had already heard it.
    """
    mel = next((i for i in pm.instruments
                if (i.name or "").lower().startswith("melody")), None)
    ch = next((i for i in pm.instruments
               if (i.name or "").lower().startswith("chords")), None)
    end = pm.get_end_time()
    out = {"seconds": end}
    if mel and mel.notes:
        p = sorted(n.pitch for n in mel.notes)
        d = [n.end - n.start for n in mel.notes]
        med = _median(p)
        out.update({"melody_notes": len(p), "melody_low": p[0],
                    "melody_high": p[-1], "melody_median": med,
                    "melody_range": p[-1] - p[0],
                    "melody_pitch_classes": len({x % 12 for x in p}),
                    "melody_shortest_note_s": min(d),
                    "melody_mean_duration_s": sum(d) / len(d),
                    "melody_notes_per_s": len(p) / end if end else 0.0})
        if ch and ch.notes:
            cp = sorted(n.pitch for n in ch.notes)
            onsets = {round(n.start, 3) for n in ch.notes}
            out.update({"chord_notes": len(cp), "chord_low": cp[0],
                        "chord_high": cp[-1], "chord_onsets": len(onsets),
                        "chord_voices_per_onset": len(cp) / len(onsets),
                        # Transposition-invariant by construction, so a
                        # separation here is about the music, not the key.
                        "chord_high_vs_melody_median": cp[-1] - med,
                        "chord_low_vs_melody_median": cp[0] - med})
            so = sorted(onsets)
            iois = [round(b - a, 3) for a, b in zip(so, so[1:])]
            if iois:
                out.update({"chord_ioi_distinct": len(set(iois)),
                            "chord_ioi_min_s": min(iois),
                            "chord_ioi_max_s": max(iois),
                            "chord_ioi_spread_s": round(max(iois) - min(iois), 3)})
            # ADJACENT-VOICE SPACING, the round-4 tell. tell_audit reported that
            # kit clean; a 6-lens sweep then separated all 8 pairs with no
            # overlap on this one statistic, and it reproduced on independent
            # recompute: real chord voicings are stacked thirds (adjacent gaps
            # almost purely 3-4 semitones, 2-3 distinct sizes), the generator's
            # voice-leading DP scatters them across 1-7 (mean >= 3.56 where the
            # corpus stays <= 3.51). It is transposition-invariant -- about the
            # intervals, not the key -- so the register normalisation cannot
            # hide it, and chord_high/low/spread above cannot see it because a
            # wide-but-low voicing and a close one can share both extremes.
            voiced = collections.defaultdict(list)
            for note in ch.notes:
                voiced[round(note.start, 3)].append(note.pitch)
            adj = []
            for pcs in voiced.values():
                ps = sorted(set(pcs))
                adj += [b - a for a, b in zip(ps, ps[1:])]
            if adj:
                out["chord_adj_spacing_mean"] = round(sum(adj) / len(adj), 3)
                out["chord_adj_spacing_distinct"] = len(set(adj))
    if mel and mel.notes:
        # LONGEST SILENCE IN THE MELODY, the other round-4 tell and the more
        # audible of the two. Every generated clip drops the melody for 3.1-4.7s
        # mid-clip while the chords keep sounding -- a phrase-length hole at a
        # section boundary -- where no real clip is silent longer than 1.83s.
        # Verified internal, not a trailing-trim artefact. seconds/notes_per_s
        # could not see it: a clip can be sparse on average and never go quiet,
        # or dense and still have one hole, and only this measures the hole.
        ns = sorted(mel.notes, key=lambda n: n.start)
        gaps = [ns[i + 1].start - ns[i].end for i in range(len(ns) - 1)]
        gaps = [g for g in gaps if g > 0]
        out["melody_max_gap_s"] = round(max(gaps), 3) if gaps else 0.0
        sounding = sum(n.end - n.start for n in mel.notes)
        out["melody_sounding_frac"] = round(sounding / end, 3) if end else 0.0
    return out


def tell_audit(pairs):
    """Which cheap statistics separate real from generated with NO overlap.

    A perfect separation is a free answer: the listener does not have to find it
    for the result to be worthless, they only have to have found it. Returns
    {"perfect": [...], "sign": [...]} ranked worst-first.

    WHAT THIS CANNOT DO. It checks the statistics someone thought to write down.
    All four tells this project has shipped were invisible to the audit that
    existed when they shipped, because the audit did not exist. A clean report
    means "not solvable by these", never "not solvable".

    TIES ARE NOT HITS. Scoring the sign test as max(up, n - up) reports a column
    of identical values as a perfect discriminator -- backwards, since a
    constant carries no information. The first version of this did exactly that
    and made the register normalisation look like it had introduced a new tell.
    """
    import pretty_midi
    real, gen = [], []
    for p in pairs:
        r = p["real"]
        real.append(surface_stats(pretty_midi.PrettyMIDI(p[r])))
        gen.append(surface_stats(pretty_midi.PrettyMIDI(p["A" if r == "B" else "B"])))
    n = len(pairs)
    perfect, sign, checked = [], [], 0
    for k in sorted(set().union(*[set(s) for s in real + gen]) if real else []):
        rv = [s[k] for s in real if k in s]
        gv = [s[k] for s in gen if k in s]
        if len(rv) != n or len(gv) != n:
            continue
        checked += 1
        up = sum(1 for a, b in zip(rv, gv) if a > b)
        dn = sum(1 for a, b in zip(rv, gv) if a < b)
        row = {"stat": k, "real": rv, "generated": gv,
               "best": max(up, dn), "n": n,
               "p": binomial_p(max(up, dn), n)}
        if min(rv) > max(gv) or max(rv) < min(gv):
            perfect.append(row)
        elif row["p"] < 0.05:
            sign.append(row)
    perfect.sort(key=lambda r: r["stat"])
    sign.sort(key=lambda r: (r["p"], r["stat"]))
    return {"perfect": perfect, "sign": sign, "n": n,
            "checked": checked, "chance": separation_by_chance(n),
            "expectedFalseAlarms": checked * separation_by_chance(n)}


def separation_by_chance(n):
    """P(one statistic separates perfectly | the two sides are exchangeable).

    Split 2n exchangeable values into two labelled groups of n: exactly 2 of the
    C(2n, n) splits are perfectly separated, one each way. So this is
    2 / C(2n, n) -- 0.100 at n=3, 0.0022 at n=6 -- and it is why a three-pair
    kit is not worth auditing: across ~17 statistics roughly two will separate
    perfectly having said nothing at all.
    """
    if n < 1:
        return 1.0
    return 2.0 * math.factorial(n) * math.factorial(n) / math.factorial(2 * n)


def report_audit(a):
    L = ["TELL AUDIT   %d pairs, %d statistic(s) separating with no overlap"
         % (a["n"], len(a["perfect"]))]
    # A FREE ANSWER IS CHEAP AT SMALL n AND THE REPORT MUST SAY SO. Otherwise
    # the audit becomes the thing it exists to prevent: a number that looks like
    # evidence because nobody stated its null.
    L.append("  %d statistics checked; each separates by chance with p=%.3f, so"
             % (a["checked"], a["chance"]))
    L.append("  %.1f false alarm(s) are expected here even with no real tell."
             % a["expectedFalseAlarms"])
    if a["expectedFalseAlarms"] >= 1.0:
        L.append("  THAT IS >= 1: this kit has too few pairs to audit. Treat a")
        L.append("  finding as a lead, and rebuild bigger before believing it.")
    if not a["perfect"] and not a["sign"]:
        L.append("  Nothing separates the sides on the statistics checked. That")
        L.append("  is not the same as 'no tell exists' -- see tell_audit's note.")
    for r in a["perfect"]:
        L.append("  FREE ANSWER  %-28s real=%s" % (r["stat"], _fmt(r["real"])))
        L.append("               %-28s gen =%s" % ("", _fmt(r["generated"])))
    for r in a["sign"]:
        L.append("  leans        %-28s %d/%d within-pair, p=%.3f"
                 % (r["stat"], r["best"], r["n"], r["p"]))
    return "\n".join(L)


def _fmt(v):
    return "[" + " ".join(("%.2f" % x if isinstance(x, float) else str(x))
                          for x in v) + "]"


# ---------------------------------------------------------------------------
# The two sides
# ---------------------------------------------------------------------------
def _corpus_section(slug, obscure=False):
    """Which section of a real song to clip.

    Default is ear_check._section_for -- the chorus -- so there is one
    definition of "which section" in the project. `obscure` picks the longest
    section carrying no chorus, which is the recognition lever: a listener who
    can name a song from four bars of its hook often cannot from its second
    verse.

    A SUBSTRING TEST, NOT A PREFIX TEST. Hooktheory's labels include
    "Chorus-Lead-Out" and "Pre-Chorus-and-Chorus", both of which carry hook
    material and both of which a `startswith("chorus")` test lets straight
    through. Measured: with the prefix test all 30 songs looked clean, which is
    how the first version of this got written -- and the first end-to-end run
    then produced a chorus.

    TWO TIERS, because the strict rule does not cover the corpus. Measured over
    all 30 songs: 29 have a section with no "chorus" anywhere in its label; one
    (tate-mcrae__exes: Pre-Chorus / Chorus / Chorus-Lead-Out) has only a bare
    Pre-Chorus, which is distinct material from the chorus and a fair second
    choice. Nothing else is accepted, so the compound labels stay out. The
    result is that no song is dropped; if one ever were, build() would simply
    take the next song from a pool of 30 for 6 pairs.
    """
    secs = ear_check.sections_of(slug)
    if not obscure:
        return ear_check._section_for(secs)
    for pool in ([s for s in secs if "chorus" not in s[0].lower()],
                 [s for s in secs if s[0].lower() == "pre-chorus"]):
        if pool:
            return max(pool, key=lambda s: s[2] - s[1])
    return None


def corpus_clip(slug, seconds=CLIP_SECONDS, obscure=False):
    """A real song's chorus (or non-hook section), normalised."""
    import pretty_midi
    pick = _corpus_section(slug, obscure=obscure)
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


def generated_clip(records, info, seconds=CLIP_SECONDS, obscure=False):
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
    hook, section = _hook_section(records, info, obscure=obscure)
    if not hook or section is None:
        return None
    pm = compose.render(hook, {**info, "sections": [{**section, "startBar": 0}]})
    return _trim(normalise(pm), seconds)


def _hook_section(records, info, obscure=False):
    """(section-local records, the section dict) for the most-repeated material.

    Derived from the form's own `literal` flag, the same rule compose.measure()
    and search._hook_records() use, so all three agree on what the hook is.

    `obscure` takes the largest material group that is NOT the hook, mirroring
    what _corpus_section does to the real side. Both sides have to move
    together: clipping a real verse against a generated chorus would replace
    the recognition tell with a structural one, and this project has now
    shipped four kits whose answer was in something other than the music.
    Falls back to the hook when the form has only one material group, because
    a clip is still better than a dropped pair -- the caller is told which it
    got via the returned section's own materialId.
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
    if obscure:
        hook_id = best[0]["materialId"]
        others = [g for mid, g in groups.items() if mid != hook_id]
        if others:
            best = max(others, key=lambda g: sum(s["bars"] for s in g))
    first = next((s for s in best if s["variant"] == 0), best[0])
    return compose._slot_records(records, first), first


def corpus_slugs():
    return sorted(f[:-4] for f in os.listdir(MIDIS) if f.endswith(".mid"))


# ---------------------------------------------------------------------------
# Building the test
# ---------------------------------------------------------------------------
def build(out_dir, n_pairs=N_PAIRS, seed=0, audio=False, model=None,
          obscure=False):
    os.makedirs(out_dir, exist_ok=True)
    rng = random.Random(seed)
    model = model or melody_gen.load_model()

    songs = corpus_slugs()
    rng.shuffle(songs)
    fam = search.family(n=n_pairs, seed=seed, model=model,
                        width=search.BEAM_WIDTH, proposals=search.PROPOSALS_PER_SLOT)

    pairs, key, ci = [], [], 0
    for i, member in enumerate(fam["members"][:n_pairs], 1):
        gen = generated_clip(member["records"], member["info"], obscure=obscure)
        real = None
        while real is None and ci < len(songs):
            real = corpus_clip(songs[ci], obscure=obscure)
            ci += 1
        if gen is None or real is None:
            continue
        # REGISTER LAST, AFTER BOTH SIDES ARE CUT. Centring before the cut would
        # centre on the whole song rather than on the clip the listener hears,
        # which is not the thing that has to match.
        gen, real = transpose_to_median(gen), transpose_to_median(real)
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

    audit = tell_audit(pairs)
    with open(os.path.join(out_dir, "ANSWERS.json"), "w") as fh:
        json.dump({"key": key, "pairs": pairs, "seed": seed,
                   "obscure": obscure, "audit": audit}, fh, indent=2)
    # The audit lives in ANSWERS.json, which the listener is told not to open,
    # and is printed at build time for whoever builds the kit. Those are the
    # same person here, so the honest arrangement is that they see it BEFORE
    # listening and can rebuild -- not that they discover it in the post-mortem,
    # which is how the previous four were found.
    return pairs


def sheet(pairs, out_dir, audit=None):
    """The listening sheet.

    IT CARRIES THE AUDIT, and that is not decoration. The build prints
    tell_audit's verdict to whoever cuts the kit, but the sheet is what survives
    into the post-mortem, and four rounds' worth of free answers were found by
    reading a result and then going looking. A kit that scores 6/6 while one
    statistic separates the sides means something different from a kit that
    scores 6/6 while none does, and the sheet is the only place those two are
    told apart at the time the number is written down.

    `audit` DEFAULTS TO COMPUTING ITSELF rather than to None, so the call site
    cannot omit it. Measured: with `audit=None` as the default, dropping
    `audit=` from main()'s call left the sheet silently verdict-free and every
    test still green, because the tests call sheet() directly and pass one. The
    guard was on the function while the defect was available at the call site.
    """
    if audit is None:
        audit = tell_audit(pairs)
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
    if audit is not None:
        n_perf = len(audit.get("perfect", []))
        n_sign = len(audit.get("sign", []))
        L.append("")
        L.append("## What the build-time audit found")
        L.append("")
        L.append(f"{audit.get('checked', 0)} cheap statistics were checked for")
        L.append("whether they answer the question without listening.")
        L.append("")
        if n_perf:
            L.append(f"**{n_perf} SEPARATE THE SIDES WITH NO OVERLAP.** A score on this")
            L.append("kit does not establish that the listener judged music:")
            for r in audit["perfect"]:
                L.append(f"- `{r['stat']}` — real {r['real']} vs generated {r['generated']}")
        else:
            L.append("**None separates the sides with no overlap.** That is not the")
            L.append("same as 'no tell exists' — the audit checks the statistics")
            L.append("someone thought to write down, and four of the five found so")
            L.append("far were found by hand after a listener had already scored.")
        if n_sign:
            L.append("")
            L.append("Leaning one way without separating (sign test, p < 0.05):")
            for r in audit["sign"]:
                L.append(f"- `{r['stat']}` — {r['best']}/{r['n']}, p = {r['p']:.3f}")
        L.append("")
        L.append("Write your answers before reading further into this section if you")
        L.append("would rather not know which statistics were examined.")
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
    ap.add_argument("--obscure", action="store_true",
                    help="clip a non-hook section on BOTH sides, so a "
                         "recognisable chorus is not the answer")
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "listen_ab"))
    a = ap.parse_args(argv)

    if a.score:
        print(report_score(score(a.score, a.out)))
        return 0
    if not a.build:
        ap.print_help()
        return 0
    pairs = build(a.out, n_pairs=a.pairs, seed=a.seed, audio=a.audio,
                  obscure=a.obscure)
    audit = tell_audit(pairs)
    path = sheet(pairs, a.out, audit=audit)
    print(f"built {len(pairs)} pairs in {a.out}")
    print(report_audit(audit))
    print(f"read {path}  --  do NOT open ANSWERS.json first")
    return 0


if __name__ == "__main__":
    sys.exit(main())
