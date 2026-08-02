#!/usr/bin/env python3
"""
ear_check.py -- make ROADMAP Phase 6.2 small enough that it actually happens.

    python scripts/ear_check.py --build          # cut the clips, print the sheet
    python scripts/ear_check.py --build --audio  # also render them (macOS only)

WHY THIS SCRIPT EXISTS
======================
The ear check has been open across every handoff this repo has had. It is the
one gate that is not circular -- every automated check in the project compares
our render against Hooktheory's published stats for the SAME community
transcription, so agreement there says the conversion pipeline is faithful and
says nothing whatever about whether the transcription matches the record. A
transcriber who heard the chorus a third low produces a tab whose published
stats agree with our render perfectly.

It has stayed open because it was never made runnable. `data/qc_report.md`
records the previous attempt in its own words: 434 per-note checkboxes were
emitted, described as MANDATORY, and all 434 were left unchecked. An
un-actionable 434-row checklist is how you get a permanently-unmet gate.

So this cuts the corpus down to the few minutes of audio that carry the most
information, and nothing else. The queue is the SIX lowest-confidence songs;
the clip is ONE section each, the one the automated flag is actually about; and
the question per song is a single yes/no a listener can answer in 30 seconds
without a score in front of them.

WHAT IS DERIVED AND WHAT IS NOT
===============================
The queue is derived, ranked by `confidence` in `data/qc_crossval.json`, not
copied from the prose table in `data/qc_report.md`. Those two agreed when this
was written and the point is that they cannot drift: re-run the QC and the queue
re-ranks itself. The per-song "what to listen for" is generated from the same
record's own flags -- which check disagreed, and by how much -- rather than
being editorial.

Which SECTION to clip is a judgement and is labelled as one (`_section_for`).

WHAT THE RESULT MEANS
=====================
A song that passes is one song verified, not a verified corpus. `qc_report.md`
says this and it stays true: reviewing the six lowest-confidence songs does not
clear the other 24. What it does is put a floor under the corpus -- if the worst
six are faithful, a systematic transcription failure is unlikely; if any one of
them is not, every target in `targets.py` is built partly on fiction and that is
worth knowing before Phase 6.1 makes holdout coverage the headline number.
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIDIS = os.path.join(ROOT, "data", "validated_midis")
CROSSVAL = os.path.join(ROOT, "data", "qc_crossval.json")

QUEUE_SIZE = 6
# ROADMAP 6.2: "6 songs x 30 seconds, one sitting". The number is a budget, not
# a statistic -- it is chosen to be small enough to survive contact with a
# human, which is the only property that has ever mattered here.

CLIP_SECONDS = 32.0
# Long enough for a chorus to state itself and repeat once at pop tempi, short
# enough that six of them plus six YouTube seeks is under fifteen minutes.


def load_queue(path=CROSSVAL, n=QUEUE_SIZE):
    """The n lowest-confidence songs, worst first. Derived, never typed out."""
    with open(path) as fh:
        rows = json.load(fh)
    rows = [r for r in rows if r.get("confidence") is not None]
    rows.sort(key=lambda r: (r["confidence"], r["song"]))
    return rows[:n]


def slug_for(row):
    """`data/validated_midis/` basename for a crossval row.

    Matched on the artist+song slug rather than stored, because the crossval
    record predates the validated set and the two were built by different
    scripts -- so a lookup that silently missed would drop a song from the queue
    and look like the queue was short.
    """
    def norm(s):
        return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-")
    want = f"{norm(row['artist'])}__{norm(row['song'])}"
    cand = [f for f in os.listdir(MIDIS) if f.endswith(".mid")]
    for f in cand:
        if f[:-4] == want:
            return f[:-4]
    # Fall back to a song-slug match; artists differ in punctuation more often
    # than titles do (HUNTR/X, Tate McRae).
    song = norm(row["song"])
    hits = [f[:-4] for f in cand if f[:-4].split("__", 1)[-1] == song]
    return hits[0] if len(hits) == 1 else None


def sections_of(slug):
    """[(label, start_s, end_s, n_notes)] from the .sections.json sidecar."""
    path = os.path.join(MIDIS, f"{slug}.mid.sections.json")
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        raw = json.load(fh)
    out = []
    for s in raw:
        # The section TYPE lives in the source filename (…__Chorus__ID.json);
        # the "name" field is the song title for every entry.
        parts = os.path.basename(s.get("file", "")).split("__")
        label = parts[2] if len(parts) > 2 else "?"
        out.append((label, float(s["start_beat_global_s"]),
                    float(s["end_beat_global_s"]), s.get("n_melody_notes")))
    return out


def _section_for(sections):
    """Which section to clip. A JUDGEMENT, and labelled as one.

    The chorus, when there is one: it is the most-heard part of the record, the
    part a listener can check against memory without a score, and the part every
    hook metric in the project is about. Otherwise the longest section, which is
    the most transcription per second of listening.
    """
    if not sections:
        return None
    chorus = [s for s in sections if s[0].lower().startswith("chorus")]
    pool = chorus or sections
    return max(pool, key=lambda s: s[2] - s[1])


def what_to_listen_for(row):
    """Generated from the row's own failing checks, not written by hand."""
    x, s = row.get("xval_detail", {}), row.get("sanity_detail", {})
    out = []
    if (x.get("duration_unbinned_pct") or 0) > 20:
        out.append(f"RHYTHM: {x['duration_unbinned_pct']:.0f}% of notes have "
                   f"off-grid durations. Does the rhythm you hear match the "
                   f"rhythm of the record, or has it been squared up / smeared?")
    if abs(x.get("spacing_off") or 0) > 0.10:
        out.append(f"MISSING OR EXTRA NOTES: note spacing is "
                   f"{abs(x['spacing_off']):.0%} off Hooktheory's own figure. "
                   f"Count nothing -- just ask whether the tune has holes in it "
                   f"or notes the record does not sing.")
    if abs(x.get("note_count_off") or 0) > 0.10:
        out.append(f"EXTRA SECTIONS: we render {x.get('our_n_notes')} notes "
                   f"against {x.get('pub_n_notes')} published. Does every "
                   f"section in the list below actually belong to this song?")
    if abs(x.get("range_off") or 0) > 0.02:
        out.append(f"REGISTER: melody range disagrees by "
                   f"{abs(x['range_off']):.0%}. Is anything an octave (or a "
                   f"third) away from where the record puts it?")
    if (row.get("n_contrib") or 0) <= 1:
        out.append("NO SECOND OPINION: one contributor, so nobody has ever "
                   "checked this transcription but its author. Listen for "
                   "anything at all that is simply wrong.")
    if row.get("bpm_status") == "mismatch":
        out.append(f"TEMPO: the external-metadata BPM check MISMATCHED "
                   f"({row.get('bpm_reason', '')}). Does it feel like the "
                   f"record's speed, or half/double it?")
    # "skip" is NOT a finding: it means the check did not run for want of
    # external metadata, and qc_theorytab.py only ever treats "mismatch" as a
    # failure (:547, :843). It is 14 of 30 songs and 5 of these 6, so surfacing
    # it as a concern would have put a line nobody can act on under almost every
    # heading -- which is how the previous 434-checkbox version of this gate
    # became unreadable and then unread.
    return out or ["Nothing specific flagged -- listen for gross errors: wrong "
                   "key, wrong register, wrong rhythm."]


def clip(slug, start, end, out_path):
    """Write [start, end) of a MIDI, shifted to t=0, keeping every track."""
    import pretty_midi
    src = pretty_midi.PrettyMIDI(os.path.join(MIDIS, f"{slug}.mid"))
    dst = pretty_midi.PrettyMIDI(initial_tempo=_tempo_of(src))
    for inst in src.instruments:
        keep = pretty_midi.Instrument(program=inst.program, is_drum=inst.is_drum,
                                      name=inst.name)
        for n in inst.notes:
            if n.start >= end or n.end <= start:
                continue
            keep.notes.append(pretty_midi.Note(
                velocity=n.velocity, pitch=n.pitch,
                start=max(0.0, n.start - start),
                end=min(end, n.end) - start))
        if keep.notes:
            dst.instruments.append(keep)
    dst.write(out_path)
    return out_path


def _tempo_of(pm):
    tempi = pm.get_tempo_changes()[1]
    return float(tempi[0]) if len(tempi) else 120.0


def _ensure_renderer():
    """Compile the AVFoundation renderer if it is not already built.

    Source is tracked, the 62 KB Mach-O binary is not -- it is a build artefact
    for one platform and git is not a bucket for those. Returns the path or None
    on anything other than a mac with the command-line tools.
    """
    exe = os.path.join(ROOT, "scripts", "_midirender")
    src = exe + ".swift"
    if os.path.exists(exe):
        return exe
    if sys.platform != "darwin" or not os.path.exists(src):
        return None
    try:
        subprocess.run(["swiftc", "-O", src, "-o", exe], check=True,
                       capture_output=True, timeout=300)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
            FileNotFoundError, OSError):
        return None
    return exe if os.path.exists(exe) else None


def render_audio(midi_path, out_path, renderer=None):
    """Best effort, macOS only. Returns the path or None.

    Optional on purpose: the clips are the deliverable and any DAW opens them.
    CI is Linux and must never depend on this.
    """
    renderer = renderer or _ensure_renderer()
    if not renderer or not os.path.exists(renderer):
        return None
    aif = out_path + ".aif"
    try:
        subprocess.run([renderer, midi_path, aif], check=True,
                       capture_output=True, timeout=120)
        subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", aif, out_path],
                       check=True, capture_output=True, timeout=120)
        os.remove(aif)
        return out_path
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
            FileNotFoundError, OSError):
        return None


def build(out_dir, audio=False, n=QUEUE_SIZE):
    os.makedirs(out_dir, exist_ok=True)
    rows, sheet = load_queue(n=n), []
    for i, row in enumerate(rows, 1):
        slug = slug_for(row)
        entry = {"rank": i, "song": row["song"], "artist": row["artist"],
                 "confidence": row["confidence"], "slug": slug,
                 "listenFor": what_to_listen_for(row), "clip": None,
                 "audio": None, "sections": [], "section": None}
        if slug:
            secs = sections_of(slug)
            entry["sections"] = [{"label": l, "start": a, "end": b, "notes": k}
                                 for l, a, b, k in secs]
            pick = _section_for(secs)
            if pick:
                label, a, b, _k = pick
                b = min(b, a + CLIP_SECONDS)
                path = os.path.join(out_dir, f"{i:02d}_{slug}__{label}.mid")
                clip(slug, a, b, path)
                entry["clip"] = path
                entry["section"] = {"label": label, "start": a, "end": b}
                if audio:
                    entry["audio"] = render_audio(path, path[:-4] + ".m4a")
        sheet.append(entry)
    return sheet


def report(sheet, out_dir):
    L = ["# Ear check — the 6 lowest-confidence songs", "",
         "One sitting. Per song: play the clip, then the record at the linked",
         "timestamp, then answer the question. You are not checking that it",
         "sounds *good* — the clip is melody and chords on a stock synth with no",
         "drums, no vocal, no production, and it is supposed to sound thin.",
         "You are checking that it is the RIGHT NOTES.", "",
         "**Write the answer down in `data/qc_report.md` under the ear-check",
         "heading.** A verdict nobody recorded is the 434 unchecked boxes again.",
         ""]
    for e in sheet:
        L.append(f"## {e['rank']}. {e['song']} — {e['artist']}")
        L.append("")
        L.append(f"- confidence **{e['confidence']:.2f}** (lower = the machine "
                 f"checks are weakest or disagree here)")
        if e["clip"]:
            L.append(f"- clip: `{os.path.relpath(e['clip'], ROOT)}`"
                     + (f"  ·  audio: `{os.path.relpath(e['audio'], ROOT)}`"
                        if e.get("audio") else ""))
            s = e["section"]
            L.append(f"- section: **{s['label']}**, "
                     f"{s['start']:.0f}s–{s['end']:.0f}s of the full render")
        else:
            L.append("- **no clip built** — MIDI or sidecar not found")
        L.append("")
        L.append("**Listen for:**")
        for w in e["listenFor"]:
            L.append(f"- {w}")
        L.append("")
        if e["sections"]:
            names = ", ".join(f"{x['label']}({x['notes']})" for x in e["sections"])
            L.append(f"<sub>all sections in our render: {names}</sub>")
            L.append("")
        L.append("**Verdict:** ☐ faithful  ☐ wrong — what: ______________")
        L.append("")
    L.append("---")
    L.append("")
    L.append("If any song comes back *wrong*, that is not a small finding: "
             "`targets.py` is derived from these 30 files, so every band in the "
             "project inherits it. Say which song and what was wrong, and stop "
             "before re-deriving anything.")
    path = os.path.join(out_dir, "LISTEN.md")
    with open(path, "w") as fh:
        fh.write("\n".join(L))
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--build", action="store_true", help="cut the clips")
    ap.add_argument("--audio", action="store_true",
                    help="also render m4a (macOS; needs scripts/_midirender)")
    ap.add_argument("--n", type=int, default=QUEUE_SIZE)
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "ear_check"))
    a = ap.parse_args(argv)

    if not a.build:
        for r in load_queue(n=a.n):
            print(f"  {r['confidence']:.2f}  {r['song']} — {r['artist']}")
        return 0
    sheet = build(a.out, audio=a.audio, n=a.n)
    path = report(sheet, a.out)
    built = sum(1 for e in sheet if e["clip"])
    print(f"built {built}/{len(sheet)} clips in {a.out}")
    if a.audio:
        print(f"rendered {sum(1 for e in sheet if e.get('audio'))} audio files")
    print(f"read {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
