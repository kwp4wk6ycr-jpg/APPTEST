#!/usr/bin/env python3
"""
compose.py -- the whole song: form, then material, then development.

ROADMAP Phase 4.  Everything below this file already worked on ONE section.
melody_gen.py samples a rhythm and pitches it against the corpus models;
harmony_gen.py picks the chord loop; ic_profile.py shapes where the surprise
goes.  None of them has any representation of a SECOND section, so nothing in
the stack could state -- let alone honour -- "this chorus is the same tune as
the last one".  That is the gap Phase 4 exists to close, and it is the gap
between "generated" and "composed".

THE ARCHITECTURE, AND THE ONE IDEA IN IT
========================================
    form.sample_form()   ->  slots: what sections, how long, what repeats
    harmony_gen          ->  one chord loop per distinct material
    melody_gen           ->  the variant-0 statement of each material
    motif.develop()      ->  every later slot, derived from that statement

The single idea is that a repeat is not a regeneration.  A slot with
`variant == 0` is sampled; every other slot is a FUNCTION of it.  A chorus is
`motif.retime()`d, so it is the same notes at a new bar offset -- identical by
construction, not by a similarity threshold that happened to pass.  A verse
repeat is developed cell by cell through the transformations motif.py measured
this corpus to actually use.

WHY THE CHORD LOOP RESTARTS PER SECTION
=======================================
Sections are whole numbers of 2-bar cells but not of 4-bar loops -- the corpus's
median chorus is 14 bars -- so a loop indexed on the ABSOLUTE bar would arrive at
each chorus rotated by a different amount, and a retimed melody would meet
chords it was not written against.  The melody would still be legal (the NCT
constraint was satisfied against the original chords) but it would no longer be
TRUE: the generator's own harmonic guarantee would be describing a chord
progression that is not the one playing.  Loops therefore restart at each
section's own bar 0, which is also what pop actually does.

WHAT IS ASSERTED AND WHAT IS MEASURED
=====================================
The Phase 4 exit criteria are "measurable motivic relation between sections and
identical hooks across choruses, without hand-authoring".  Both are checked by
re-deriving from the OUTPUT, never from the code path taken:

  hook identity     `hitmetrics.hook_metrics()` -- the shipped scorer -- run over
                    the rendered MIDI, counting occurrences of the most frequent
                    interval+rhythm 5-gram. It knows nothing about slots.
  motivic relation  `motif.relation()` and `motif.similarity()` over the cells
                    of A and A', re-derived from the notes.

`measure()` returns both.  A test asserting "we called retime()" would pass on a
retime() that did nothing; these do not.

RECORD CONVENTION
=================
0-based bar/beatInBar, absolute across the whole song. Section-local records are
retimed by `startBar` exactly once, at the point they are placed.
"""
import argparse
import collections
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import form
import harmony_gen
import melody_gen
import motif

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LOOP_BARS = 4
# Chord loops are 4 bars. harmony_gen.corpus_loops() mines the QC corpus at this
# length and it is where the corpus has the most distinct loops to choose from.

SECTION_ATTEMPTS = 12
# Rejection-sampling attempts per variant-0 section, through
# melody_gen.generate_best(). Lower than melody_gen's own 24 default because a
# song has 3-5 distinct materials rather than one, and the per-section band gate
# is the same gate either way -- this trades a little tiebreak quality for a
# whole-song runtime that stays interactive.

DEVELOP_ATTEMPTS = 6
# Attempts per developed cell. A cell is 2 bars, so there is much less to get
# wrong than in a whole section and the acceptance rate is correspondingly high.


# ---------------------------------------------------------------------------
# Chord plan
# ---------------------------------------------------------------------------
def section_loops(rng, slots, mode="major", loops=None, prior=None,
                  prefer=None):
    """One chord loop per distinct material, sampled from the corpus.

    Keyed by materialId rather than by slot, so a literal chorus repeat gets the
    same harmony as well as the same melody -- otherwise "identical" would hold
    for the notes and quietly fail for the thing under them.

    `prefer` overrides the per-section default below for every NON-bridge
    section, which is the axis a Phase 5 candidate family varies harmony along.
    The bridge keeps its own rule either way: making a whole song 'surprise'
    would apply song-wide the very pattern DECISIONS 10.3 measured the corpus
    refusing to apply.
    """
    loops = loops if loops is not None else harmony_gen.corpus_loops(
        bars=LOOP_BARS, mode=mode)
    prior = prior or harmony_gen.load_prior()
    out = {}
    for s in slots:
        if s["materialId"] in out:
            continue
        # The bridge is where the founding thesis's "one surprise chord" belongs
        # if it belongs anywhere: it is the section whose job is contrast, and
        # DECISIONS 10.3 measured that the corpus does NOT isolate deviations
        # everywhere, so applying it song-wide would be asserting a pattern the
        # corpus refused.
        want = ("surprise" if s["label"] == "Bridge"
                else (prefer or "idiomatic"))
        out[s["materialId"]] = harmony_gen.sample_loop(
            rng, bars=LOOP_BARS, loops=loops, prior=prior, prefer=want,
            mode=mode)
    return out


# ---------------------------------------------------------------------------
# Development
# ---------------------------------------------------------------------------
def _resampler(rng, chord_at, model, scale, cadence, temperature):
    """The `resample(onsets, prefix)` callback motif.develop() asks for.

    motif.py deliberately does not import melody_gen -- the algebra has to be
    testable against a stub, and the dependency has to run one way. This is the
    adapter that supplies the real sampler on the composer's side of that line.
    """
    def resample(onsets, prefix):
        if not onsets:
            return []
        recs, _diag = melody_gen.sample_pitches(
            rng, onsets, chord_at, model, scale=scale, section=True,
            temperature=temperature, cadence=cadence, prefix=prefix or None)
        return recs
    return resample


def develop_section(rng, base, slot, chord_at, model, scale, cadence,
                    temperature=melody_gen.SAMPLING_TEMPERATURE,
                    weights=None):
    """A varied repeat: develop `base` cell by cell into a new section.

    Transformations are sampled from motif.CORPUS_TRANSFORM_WEIGHTS, so the mix
    of devices reproduces the corpus's own mix rather than an even split over
    whatever happens to be implemented. A cell that cannot be developed (a
    resample that raises because no pitch is admissible) falls back to the
    literal cell, which is the corpus's most common relation anyway -- and the
    fallback is counted, because a development layer that silently degrades to
    copying is indistinguishable from one that works.
    """
    weights = weights or motif.CORPUS_TRANSFORM_WEIGHTS
    # min_notes=1, NOT motif's default of 3. windows() drops sparse cells
    # because a two-note cell's similarity to anything is 0, 0.5 or 1 and
    # carries no information -- correct for MEASURING, silently destructive
    # here, where anything the loop does not iterate over never reaches the
    # output. On the current dense generated rhythms no cell is that sparse and
    # nothing was being lost, but a ballad-density section would have dropped
    # notes with no error and no diagnostic. Sparse cells are passed through
    # literally instead: developing a two-note cell is not meaningful either.
    cells = motif.windows(base, beats_per_bar=4, bars=motif.WINDOW_BARS,
                          min_notes=1)
    kinds = list(weights)
    wts = [weights[k] for k in kinds]
    out, applied, fallbacks, sparse = [], [], 0, 0
    for _key, cell in cells:
        if len(cell) < motif.MIN_CELL_NOTES:
            out.extend(motif.retime(cell, 0))
            applied.append("literal")
            sparse += 1
            continue
        kind = rng.choices(kinds, weights=wts, k=1)[0]
        steps = rng.choice([-2, -1, 1, 2]) if kind == "transposed" else 0
        try:
            dev = motif.develop(
                cell, kind, bar_offset=0, steps=steps,
                resample=_resampler(rng, chord_at, model, scale, cadence,
                                    temperature))
        except (RuntimeError, ValueError):
            dev, kind, fallbacks = motif.retime(cell, 0), "literal", fallbacks + 1
        out.extend(dev)
        applied.append(kind)

    # A varied slot that comes out note-identical is not a variation, it is a
    # literal repeat the form did not ask for -- and with literal at 0.426 per
    # cell, an all-literal draw is ordinary rather than rare (0.426**4 = 3.3% for
    # a 4-cell section). The form's contract is honoured explicitly rather than
    # left to the dice: redevelop the LAST cell, which is where the corpus puts
    # its tail variations and where a listener expects the change.
    forced = False
    if out and _same_notes_local(base, out) and cells:
        idx = len(cells) - 1
        _key, cell = cells[idx]
        if len(cell) >= motif.MIN_CELL_NOTES:
            head = [r for k, (_kk, c) in enumerate(cells) if k < idx
                    for r in motif.retime(c, 0)]
            try:
                dev = motif.develop(
                    cell, "tail_varied", bar_offset=0,
                    resample=_resampler(rng, chord_at, model, scale, cadence,
                                        temperature))
                out, applied[idx], forced = head + dev, "tail_varied", True
            except (RuntimeError, ValueError):
                pass

    n_in = len([r for r in base if not r.get("isRest")])
    if len(out) != n_in:
        raise RuntimeError(
            f"development changed the note count {n_in} -> {len(out)}; every "
            f"transformation in the algebra is one-record-per-onset, so this "
            f"means a cell was dropped rather than developed")
    return out, {"applied": applied, "fallbacks": fallbacks,
                 "nCells": len(cells), "sparseCells": sparse,
                 "forcedVariation": forced}


def _same_notes_local(a, b):
    """_same_notes() on section-local records, used before placement."""
    return _same_notes(a, b)


# ---------------------------------------------------------------------------
# The composer
# ---------------------------------------------------------------------------
def compose(seed=0, template=None, bpm=108, scale="major", model=None,
            temperature=melody_gen.SAMPLING_TEMPERATURE,
            attempts=SECTION_ATTEMPTS, cadence_on=True, jitter=True,
            swing=None, pickup_rate=None, section_generator=None,
            loops=None, prefer=None):
    """Compose a whole song. Returns (records, info).

    Records are absolute-bar, sorted by onset. info carries the form, the chord
    plan, the per-section diagnostics and the development log, so every choice
    is inspectable after the fact.

    `swing` is None/'straight' (the default), a float ratio, or 'corpus' to
    sample at the measured corpus rate. It is a RENDER property -- the records
    stay straight -- so it is carried in info and applied by render().
    Straight is the default because swing is a minority feel (10.7% of QC
    sections) and because at ratio 0.66 it moves one section in ten out of the
    dur_cv band, which the straight path guarantees by construction.

    `section_generator` replaces melody_gen.generate_best for the variant-0
    statement of each material -- the seam ROADMAP Phase 5's beam search plugs
    into (see search.py). It takes and returns exactly what generate_best does,
    so the composer never learns which search is under it, and the Phase 4 exit
    criteria are re-measured from Phase 5 output by the same unchanged code.
    Defaulting to None rather than to the function keeps this module importable
    without deciding anything about search.

    `loops` and `prefer` are passed through to section_loops(): a candidate
    FAMILY needs to vary its harmony deliberately rather than by redrawing the
    seed and hoping, and `prefer` is the axis harmony_gen already has.
    """
    rng = random.Random(seed)
    model = model or melody_gen.load_model()
    slots = form.sample_form(rng, template, jitter=jitter,
                             pickup_rate=pickup_rate)
    swing_ratio = _resolve_swing(rng, swing)
    lengths_note = form.FORM_TEMPLATES[template or form.DEFAULT_TEMPLATE][1]
    section_generator = section_generator or melody_gen.generate_best
    loops = section_loops(rng, slots, mode=scale, loops=loops, prefer=prefer)
    cad_profile = form.corpus_cadence_profile() if cadence_on else None

    material = {}       # materialId -> the variant-0 records, section-local
    placed, sec_info = [], []
    for s in slots:
        mid = s["materialId"]
        loop = loops[mid]["loop"]
        quality = loops[mid].get("quality")
        schedule = loops[mid].get("schedule")
        borrowed = loops[mid].get("borrowed")
        chord_at = harmony_gen.chord_at_for_loop(loop, quality, schedule)
        cadence = (form.cadence_targets(s["cadence"], cad_profile)
                   if cadence_on else None)

        # A pickup bar shifts the section's harmonic downbeat to bar 1: bar 0
        # holds only the anacrusis, and the loop starts under the arrival. The
        # offset is applied to chord_at rather than to the records, so the
        # section's bar numbering (which the form, the motif cells and the
        # placement all share) is untouched.
        #
        # THE SHIFT MUST REACH THE ACCOMPANIMENT TOO. It did not: chord_at was
        # rotated here and render()'s voice_loop() went on playing the loop from
        # bar 0, so on every pickup section the melody was written against
        # IV-I-V-vi while vi-IV-I-V sounded underneath it -- a different chord in
        # every bar. `harmonyOffset` is recorded on the section so the two
        # cannot drift apart again; there is now no path that rotates one
        # without the other.
        harmony_offset = -1 if s["pickup"] else 0
        if harmony_offset:
            base_chord_at = chord_at
            chord_at = lambda bar, beat, _f=base_chord_at, _o=harmony_offset: (
                _f(bar + _o, beat))

        if s["variant"] == 0:
            recs, info = section_generator(
                attempts=attempts, n_bars=s["bars"], bpm=bpm, scale=scale,
                chord_at=chord_at, model=model, section=True,
                temperature=temperature, cadence=cadence,
                pickup_cells=(melody_gen.PICKUP_CELLS_DEFAULT
                              if s["pickup"] else 0),
                seed=rng.randrange(1 << 30))
            material[mid] = recs
            dev = {"kind": "statement", "score": info.get("score", {}).get(
                "total"), "outOfBand": info.get("score", {}).get(
                    "n_metrics_out_of_band")}
        elif s["literal"]:
            recs = motif.retime(material[mid], 0)
            dev = {"kind": "literal"}
        else:
            recs, log = develop_section(rng, material[mid], s, chord_at, model,
                                        scale, cadence, temperature)
            dev = {"kind": "developed", **log}

        placed.extend(motif.retime(recs, s["startBar"]))
        sec_info.append({**s, "loop": loop, "quality": quality,
                         "schedule": schedule, "borrowed": borrowed,
                         "nBorrowed": loops[mid].get("nBorrowed", 0),
                         "harmonyOffset": harmony_offset,
                         "nSplitBars": loops[mid].get("nSplitBars", 0),
                         "meanBits": loops[mid]["meanBits"],
                         "dev": dev, "nNotes": len(recs)})

    placed.sort(key=lambda r: (r["bar"] * 4 + r["beatInBar"]))
    return placed, {
        "seed": seed, "bpm": bpm, "scale": scale,
        "template": template or form.DEFAULT_TEMPLATE,
        "templateTier": lengths_note,
        "nBars": sum(s["bars"] for s in slots), "sections": sec_info,
        "cadence": bool(cadence_on), "temperature": temperature,
        "swing": swing_ratio,
        "nPickupSections": sum(1 for s in slots if s["pickup"]),
    }


def _resolve_swing(rng, swing):
    """None/'straight' -> None; 'corpus' -> sampled at the measured rate; a
    float -> itself. Returns the ratio or None."""
    if swing in (None, "straight"):
        return None
    if swing == "corpus":
        p = form.corpus_swing_profile()
        if rng.random() >= p["swingRate"] or not p["swungValues"]:
            return None
        return rng.choice(p["swungValues"])
    ratio = float(swing)
    if not (melody_gen.SWING_STRAIGHT < ratio < 1.0):
        raise ValueError(
            f"swing ratio {ratio} must be in ({melody_gen.SWING_STRAIGHT}, 1.0)"
            f"; it is the share of the beat the first eighth of a pair takes")
    return ratio


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def render(records, info, tonic_midi=60, with_chords=True):
    """Melody (+ voice-led chords) as a pretty_midi object."""
    import pretty_midi
    swing = info.get("swing")
    pm = melody_gen.records_to_pretty_midi(
        records, info["bpm"], tonic_midi=tonic_midi, scale=info["scale"],
        swing=swing)
    if not with_chords:
        return pm
    spb = 60.0 / info["bpm"]
    chords = pretty_midi.Instrument(program=48, name="chords")
    for s in info["sections"]:
        local = [r for r in records
                 if s["startBar"] <= r["bar"] < s["startBar"] + s["bars"]]
        local = [{**r, "bar": r["bar"] - s["startBar"]} for r in local]
        voiced = harmony_gen.voice_loop(
            s["loop"], local, bpm=info["bpm"], tonic_midi=tonic_midi,
            scale=info["scale"], bars=s["bars"], qualities=s.get("quality"),
            schedule=s.get("schedule"), offset=s.get("harmonyOffset", 0))
        off = s["startBar"] * 4 * spb
        for start, end, pitches in voiced:
            for p in pitches:
                chords.notes.append(pretty_midi.Note(
                    velocity=64, pitch=int(p), start=start + off, end=end + off))
    pm.instruments.append(chords)
    return pm


# ---------------------------------------------------------------------------
# The exit-criteria measurement
# ---------------------------------------------------------------------------
def measure(records, info, tonic_midi=60):
    """Re-derive the Phase 4 exit criteria from the OUTPUT.

    Nothing here consults info['sections'][...]['dev'] to decide whether
    something worked -- that would be asking the generator to grade its own
    homework. The hook count comes from the shipped scorer and the motivic
    relations come from the notes.
    """
    from hitmetrics import hook_metrics, melody_metrics
    pm = render(records, info, tonic_midi=tonic_midi, with_chords=False)
    _metrics, mono = melody_metrics(pm.instruments[0])
    hooks = hook_metrics(mono, pm.get_end_time())

    by_material = collections.defaultdict(list)
    for s in info["sections"]:
        by_material[s["materialId"]].append(s)

    literal_ok, literal_checked = 0, 0
    varied = []
    for mid, group in by_material.items():
        base = next((g for g in group if g["variant"] == 0), None)
        if base is None:
            continue
        base_recs = _slot_records(records, base)
        for g in group:
            if g["variant"] == 0:
                continue
            recs = _slot_records(records, g)
            if g["literal"]:
                literal_checked += 1
                literal_ok += int(_same_notes(base_recs, recs))
            else:
                comb, cont = _section_similarity(base_recs, recs)
                varied.append({
                    "label": g["label"], "variant": g["variant"],
                    "similarity": comb, "contourSimilarity": cont,
                    "identical": _same_notes(base_recs, recs),
                    "relations": _cell_relations(base_recs, recs),
                })

    # The hook lives in whichever material recurs LITERALLY the most times --
    # derived from the form's own `literal` flag, not from the label "Chorus".
    # The criterion is about material that repeats note-for-note; that it is
    # usually the chorus is a fact about FORM_TEMPLATES, and hardcoding the
    # label here would silently stop measuring anything for a template whose
    # repeated material is named something else.
    n_hook = max((sum(1 for s in g) for mid, g in by_material.items()
                  if any(x["literal"] for x in g)), default=0)
    return {
        "hookOccurrences": hooks["hook_occurrences"],
        "hookOnsetFraction": hooks["hook_onset_fraction"],
        "nHookSlots": n_hook,
        "hookCoversRepeats": hooks["hook_occurrences"] >= n_hook,
        "literalRepeatsIdentical": (literal_ok, literal_checked),
        "varied": varied,
        "repetition": motif.repetition_cost(records, beats_per_bar=4),
        "nNotes": len(records), "nBars": info["nBars"],
    }


def _slot_records(records, slot):
    """A slot's records, shifted back to section-local bar 0."""
    lo, hi = slot["startBar"], slot["startBar"] + slot["bars"]
    return [{**r, "bar": r["bar"] - lo} for r in records if lo <= r["bar"] < hi]


def _same_notes(a, b):
    """Byte-identical melodic content at section-local time.

    Compares the fields that define the tune -- when, how long, which pitch --
    and not the whole dict, because chord-context fields legitimately differ
    when the same melody sits over a re-derived chord record.
    """
    key = lambda rs: [(r["bar"], round(r["beatInBar"], 6),
                       round(r["durBeats"], 6), r["sd"],
                       r.get("inflection") or 0, r.get("octave") or 0)
                      for r in sorted(rs, key=lambda x: (x["bar"], x["beatInBar"]))]
    return key(a) == key(b)


def _cells(recs):
    return [c for _k, c in motif.windows(recs, beats_per_bar=4)]


def _section_similarity(a, b):
    """(combined, contour) mean similarity over aligned cells of two sections.

    The contour term is returned separately because every transformation in the
    algebra preserves the rhythm, so the rhythm half of `combined` is 1.0 by
    construction and `combined` cannot fall below IOI_WEIGHT (0.5) no matter how
    unrelated the pitches are. Reporting only the combined number would show
    0.5+ as evidence of motivic relation in the exact case where there is none.
    """
    ca, cb = _cells(a), _cells(b)
    n = min(len(ca), len(cb))
    if not n:
        return None, None
    fa = [motif.cell_features(c) for c in ca[:n]]
    fb = [motif.cell_features(c) for c in cb[:n]]
    comb = [motif.similarity(fa[i], fb[i]) for i in range(n)]
    cont = [motif._seq_sim(fa[i]["steps"], fb[i]["steps"]) for i in range(n)]
    return sum(comb) / n, sum(cont) / n


def _cell_relations(a, b):
    ca, cb = _cells(a), _cells(b)
    n = min(len(ca), len(cb))
    return collections.Counter(motif.relation(ca[i], cb[i]) for i in range(n))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def report(records, info, m):
    feel = ("straight" if not info.get("swing")
            else f"swing {info['swing']:.2f}")
    out = [f"{info['template']} / seed {info['seed']} / {info['bpm']} bpm / "
           f"{info['scale']} / {feel}  --  {info['nBars']} bars, "
           f"{len(records)} notes, {info.get('nPickupSections', 0)} pickup"]
    out.append("")
    for s in info["sections"]:
        d = s["dev"]
        extra = ""
        if d["kind"] == "developed":
            counts = collections.Counter(d["applied"])
            extra = "  " + " ".join(f"{k}x{v}" for k, v in counts.most_common())
            if d["fallbacks"]:
                extra += f"  ({d['fallbacks']} fallback)"
        elif d["kind"] == "statement" and d.get("outOfBand") is not None:
            extra = f"  {d['outOfBand']} metrics out of band"
        pu = "^" if s.get("pickup") else " "
        q = s.get("quality") or []
        sched = s.get("schedule")
        if sched:
            # Render the schedule, not the loop, or a split bar is invisible in
            # the report while being audible in the MIDI.
            per_bar = collections.defaultdict(list)
            for e in sched:
                per_bar[e["bar"]].append(e)
            # '|' is the bar line and ' ' separates chords inside a bar. Using
            # '-' for both (as the loop-only rendering does) makes 'IV V V-V'
            # unreadable the moment a bar splits.
            shown = "|".join(
                " ".join(e["label"] + ("7" if e["quality"] == harmony_gen.SEVENTH
                                       else "")
                         for e in sorted(per_bar[b], key=lambda e: e["beat"]))
                for b in sorted(per_bar))
        else:
            shown = "-".join(
                lbl + ("7" if i < len(q) and q[i] == harmony_gen.SEVENTH else "")
                for i, lbl in enumerate(s["loop"]))
        out.append(f"  bar {s['startBar']:3d}{pu} {s['label']:<12} {s['bars']:2d}b  "
                   f"{shown:<26} {d['kind']:<10}{extra}")
    out.append("")
    ok, tot = m["literalRepeatsIdentical"]
    out.append(f"EXIT CRITERIA")
    out.append(f"  literal repeats note-identical   {ok}/{tot}"
               f"   {'PASS' if tot and ok == tot else 'FAIL' if tot else 'n/a'}")
    out.append(f"  hook occurrences (shipped scorer) {m['hookOccurrences']}"
               f"  vs {m['nHookSlots']} literal-repeat slots"
               f"   {'PASS' if m['hookCoversRepeats'] else 'FAIL'}")
    for v in m["varied"]:
        rel = " ".join(f"{k}x{c}" for k, c in v["relations"].most_common())
        sim = "n/a" if v["similarity"] is None else f"{v['similarity']:.3f}"
        con = ("n/a" if v["contourSimilarity"] is None
               else f"{v['contourSimilarity']:.3f}")
        flag = "  <- IDENTICAL, not a variation" if v["identical"] else ""
        out.append(f"  {v['label']} variant {v['variant']}: similarity {sim} "
                   f"(contour {con})   cells: {rel}{flag}")
    r = m["repetition"]
    if r["cost"] is not None:
        out.append(f"  section repetition  max {r['max']:.3f} mean {r['mean']:.3f}"
                   f"  cost {r['cost']:.3f}")
    return "\n".join(out)


def landing_degrees(records, beats_per_bar=4):
    """The scale degree each phrase of a finished song ends on.

    Uses ic_profile.phrases_of -- the project's one phrase definition -- so this
    counts the same events form.corpus_cadence_profile() counted in the corpus.
    Measuring generated landings with a different phrase rule than the target
    was derived under would compare two different things and look like a result.
    """
    from ic_profile import phrases_of
    sounded = sorted([r for r in records if not r.get("isRest")],
                     key=lambda r: (r["bar"] * beats_per_bar + r["beatInBar"]))
    out = collections.Counter()
    for p in phrases_of(sounded, beats_per_bar):
        if p:
            out[sounded[p[-1]]["sd"]] += 1
    return out


def measure_cadence(seeds=12, attempts=3, **kw):
    """Generated phrase-landing distribution with and against the corpus target.

    The comparison that says whether ROADMAP 4.3 is implemented or merely
    present: total variation distance from the corpus distribution, cadence
    targeting on versus off, on the same seeds.
    """
    target = form.corpus_cadence_profile()["byLabel"]["ALL"]["share"]
    out = {}
    for on in (False, True):
        got = collections.Counter()
        for s in range(seeds):
            recs, _info = compose(seed=s, attempts=attempts, cadence_on=on, **kw)
            got.update(landing_degrees(recs))
        n = sum(got.values()) or 1
        share = {d: got.get(d, 0) / n for d in range(1, 8)}
        tvd = 0.5 * sum(abs(share[d] - target[d]) for d in range(1, 8))
        out["on" if on else "off"] = {"share": share, "n": n, "tvd": tvd}
    return {"target": target, **out, "seeds": seeds}


def report_cadence(c):
    lines = ["PHRASE-LANDING DISTRIBUTION vs the corpus target "
             f"({c['seeds']} songs per arm)", ""]
    lines.append("  %-22s %5s  %s" % ("", "n", "  ".join(
        f"  {d}  " for d in range(1, 8))))
    for name, row in (("corpus target", {"share": c["target"], "n": "-"}),
                      ("generated, 4.3 OFF", c["off"]),
                      ("generated, 4.3 ON", c["on"])):
        cells = "  ".join("%5.1f%%" % (100 * row["share"][d])
                          for d in range(1, 8))
        lines.append("  %-22s %5s  %s" % (name, row["n"], cells))
    lines.append("")
    lines.append(f"  total variation distance from corpus:"
                 f"  OFF {c['off']['tvd']:.3f}   ON {c['on']['tvd']:.3f}"
                 f"   ({'closer' if c['on']['tvd'] < c['off']['tvd'] else 'WORSE'}"
                 f" with targeting)")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="compose a whole song")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--template", default=form.DEFAULT_TEMPLATE,
                    choices=sorted(form.FORM_TEMPLATES))
    ap.add_argument("--bpm", type=int, default=108)
    ap.add_argument("--scale", default="major", choices=("major", "minor"))
    ap.add_argument("--attempts", type=int, default=SECTION_ATTEMPTS)
    ap.add_argument("--no-cadence", action="store_true",
                    help="disable ROADMAP 4.3 cadence targeting")
    ap.add_argument("--swing", default=None,
                    help="'corpus' to sample at the measured 10.7%% rate, or a "
                         "ratio in (0.5, 1.0); default straight")
    ap.add_argument("--pickup-rate", type=float, default=None,
                    help="override the measured 13.1%% anacrusis rate")
    ap.add_argument("--out", help="write MIDI here")
    ap.add_argument("--json", help="write the info+measurement JSON here")
    ap.add_argument("--measure-cadence", type=int, metavar="SEEDS",
                    help="compare generated phrase landings against the corpus "
                         "with 4.3 targeting on and off")
    a = ap.parse_args(argv)

    if a.measure_cadence:
        print(report_cadence(measure_cadence(seeds=a.measure_cadence,
                                             attempts=a.attempts,
                                             template=a.template, bpm=a.bpm,
                                             scale=a.scale)))
        return 0

    records, info = compose(seed=a.seed, template=a.template, bpm=a.bpm,
                            scale=a.scale, attempts=a.attempts,
                            cadence_on=not a.no_cadence, swing=a.swing,
                            pickup_rate=a.pickup_rate)
    m = measure(records, info)
    print(report(records, info, m))
    if a.out:
        render(records, info).write(a.out)
        print(f"\nwrote {a.out}")
    if a.json:
        with open(a.json, "w") as fh:
            json.dump({"info": info, "measurement": _jsonable(m)}, fh, indent=2)
        print(f"wrote {a.json}")
    return 0


def _jsonable(m):
    out = dict(m)
    out["varied"] = [{**v, "relations": dict(v["relations"])}
                     for v in m["varied"]]
    return out


if __name__ == "__main__":
    sys.exit(main())
