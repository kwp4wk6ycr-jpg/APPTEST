#!/usr/bin/env python3
"""
qc_theorytab.py — QC gate pipeline for the Hooktheory Theorytab corpus.

Reads data/fetch_manifest.csv, converts each song's sections (via
hookpad_to_midi.convert) into a concatenated MIDI, runs BPM / section
coverage / melody sanity / voice plausibility / cross-validation / trust
gates, writes passing songs to data/validated_midis/, and writes
data/qc_report.md with full detail + a mandatory ear-check section for
every song that passed.

Usage:
    .venv/bin/python scripts/qc_theorytab.py
"""

import csv
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
from collections import OrderedDict, defaultdict

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))

import pretty_midi  # noqa: E402
import hookpad_to_midi as h2m  # noqa: E402

MANIFEST = os.path.join(REPO, "data", "fetch_manifest.csv")
SONGLIST = os.path.join(REPO, "data", "corpus_songlist.csv")
SEED_META = os.path.join(REPO, "data", "seed_corpus_metadata.csv")
PAGESTATS = os.path.join(REPO, "data", "theorytab_pagestats.json")
OUT_DIR = os.path.join(REPO, "data", "validated_midis")
TMP_DIR = os.path.join(REPO, "data", "_qc_tmp")
REPORT = os.path.join(REPO, "data", "qc_report.md")

USER_AGENT = "Mozilla/5.0 (research corpus QC bot; contact jonathanwright2007@icloud.com)"

BPM_TOL = 0.08
VOICE_LO, VOICE_HI = 48, 81  # C3-A5
VOICE_BULK_FRAC = 0.80
CROSS_VAL_TOL = 0.15

os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(TMP_DIR, exist_ok=True)


def slug_of(json_path):
    base = os.path.basename(json_path)
    parts = base.split("__")
    return parts[0], parts[1]  # artist_slug, song_slug


def load_manifest():
    rows = list(csv.DictReader(open(MANIFEST)))
    songs = OrderedDict()
    for r in rows:
        key = (r["song"], r["artist"])
        songs.setdefault(key, []).append(r)
    return songs


def load_seed_meta():
    out = {}
    for r in csv.DictReader(open(SEED_META)):
        key = (r["title"], r["artist"])
        out[key] = r
    return out


def load_pagestats():
    return json.load(open(PAGESTATS))


def note_name(pitch):
    return pretty_midi.note_number_to_name(int(round(pitch)))


def bpm_gate(tab_bpm, meta_bpm_str):
    if not meta_bpm_str:
        return "skip", "no-metadata-bpm", None
    try:
        meta_bpm = float(meta_bpm_str)
    except ValueError:
        return "skip", "no-metadata-bpm", None
    candidates = [meta_bpm, meta_bpm * 2, meta_bpm / 2]
    for c in candidates:
        if abs(tab_bpm - c) <= BPM_TOL * c:
            return "pass", f"tab={tab_bpm} vs meta={meta_bpm} (matched {c:.1f})", meta_bpm
    return "fail", f"tab={tab_bpm} vs meta={meta_bpm}, no octave/tempo-fold match within {int(BPM_TOL*100)}%", meta_bpm


def section_coverage_gate(section_rows, sections_meta, melody_inst):
    """sections_meta: list of dicts from convert() with start/end seconds, in the
    same order as section_rows (manifest). NOTE: sections_meta[i]['name'] is the
    *song* title (a quirk of hookpad_to_midi.load_hookpad_json using the wrapped
    API response's 'song' field), not the section name — so we pair each
    sections_meta entry positionally with section_rows[i]['section_name'] instead."""
    has_verse = False
    has_chorus = False
    verse_notes = 0
    chorus_notes = 0
    for row, sm in zip(section_rows, sections_meta):
        name = row["section_name"]
        s, e = sm["start_beat_global_s"], sm["end_beat_global_s"]
        n_in = sum(1 for n in melody_inst.notes if s <= n.start < e)
        if re.search(r"verse", name, re.I):
            has_verse = has_verse or n_in > 0
            verse_notes += n_in
        if re.search(r"chorus", name, re.I):
            has_chorus = has_chorus or n_in > 0
            chorus_notes += n_in
    ok = has_verse and has_chorus
    reason = f"verse_notes={verse_notes} chorus_notes={chorus_notes}"
    return ("pass" if ok else "fail"), reason


def musical_seconds(sections_meta):
    """Sum of per-section durations (start->end), EXCLUDING the 1-bar silence
    gaps hookpad_to_midi.py inserts between sections. Using wall-clock span
    across the whole concatenated track would dilute density with silence and
    unfairly fail/flag songs that are just multi-section."""
    return sum(sm["end_beat_global_s"] - sm["start_beat_global_s"] for sm in sections_meta)


def range_plausibility_gate(computed_range, page_stat):
    """Is the computed pitch range a genuine wide vocal line, or a transcription
    artifact (octave error, wrong-track pickup)? A flat semitone cap can't tell
    the difference — modern pop toplines routinely exceed two octaves. Instead,
    cross-check against Hooktheory's own published melody_range for this song:
    agreement (within CROSS_VAL_TOL) means the width is real, regardless of how
    wide; disagreement means something in our pipeline mangled it.
    If Hooktheory publishes no range for this song, fall back to a generous
    absolute cap (3 octaves = 36 semitones) that only catches gross artifacts,
    not real-but-wide vocal lines — and flag the result as fallback/low-confidence."""
    mr = page_stat.get("melody_range") if page_stat else None
    if mr:
        m = re.match(r"\s*([A-G][#b]?-?\d+)\s*[–\-]\s*([A-G][#b]?-?\d+)", mr)
        if m:
            try:
                lo = pretty_midi.note_name_to_number(m.group(1).replace("♯", "#"))
                hi = pretty_midi.note_name_to_number(m.group(2).replace("♯", "#"))
                page_range = hi - lo
                if page_range > 0:
                    diff = abs(computed_range - page_range) / page_range
                    ok = diff <= CROSS_VAL_TOL
                    reason = (f"range={computed_range}st vs Hooktheory-published={page_range}st "
                              f"({diff*100:.0f}% off, tol={CROSS_VAL_TOL*100:.0f}%)")
                    return ok, reason
            except Exception:
                pass
    # no usable published range: fall back to a wide gross-artifact cap only
    ok = computed_range <= 36
    reason = f"range={computed_range}st (no Hooktheory range to cross-check; fallback cap 36st)"
    return ok, reason


def melody_sanity_gate(melody_inst, tab_bpm, sections_meta, page_stat=None):
    notes = sorted(melody_inst.notes, key=lambda n: n.start)
    n = len(notes)
    if n == 0:
        return "fail", "no melody notes", {}
    pitches = [nn.pitch for nn in notes]
    prange = max(pitches) - min(pitches)
    total_s = musical_seconds(sections_meta)
    density = n / total_s if total_s > 0 else 0
    reasons = []
    ok = True
    range_ok, range_reason = range_plausibility_gate(prange, page_stat)
    if not range_ok:
        ok = False
        reasons.append(f"pitch_range implausible: {range_reason}")
    if not (1.5 <= density <= 5.0):
        ok = False
        reasons.append(f"density={density:.2f} notes/s out of [1.5,5.0]")
    if n < 40:
        ok = False
        reasons.append(f"n_notes={n} < 40")
    detail = {"n_notes": n, "pitch_range": prange, "density": round(density, 3)}
    reason = "; ".join(reasons) if reasons else f"n={n} range={prange}st density={density:.2f}/s"
    return ("pass" if ok else "fail"), reason, detail


def voice_plausibility_gate(melody_inst):
    notes = melody_inst.notes
    if not notes:
        return True, 0.0
    in_band = sum(1 for nn in notes if VOICE_LO <= nn.pitch <= VOICE_HI)
    frac = in_band / len(notes)
    flagged = frac < VOICE_BULK_FRAC
    return flagged, frac


def cross_validation_gate(melody_inst, tab_bpm, page_stat, sections_meta):
    if not page_stat:
        return False, "no pagestats entry"
    mr = page_stat.get("melody_range")
    bpn = page_stat.get("beats_per_note")
    notes = sorted(melody_inst.notes, key=lambda n: n.start)
    if not notes:
        return False, "no notes to compare"
    computed_range = max(n.pitch for n in notes) - min(n.pitch for n in notes)
    msgs = []
    flagged = False
    # parse melody_range text like "A3 - F#5"
    if mr:
        m = re.match(r"\s*([A-G][#b]?-?\d+)\s*[–\-]\s*([A-G][#b]?-?\d+)", mr)
        if m:
            try:
                lo = pretty_midi.note_name_to_number(m.group(1).replace("♯", "#"))
                hi = pretty_midi.note_name_to_number(m.group(2).replace("♯", "#"))
                page_range = hi - lo
                if page_range > 0:
                    diff = abs(computed_range - page_range) / page_range
                    if diff > CROSS_VAL_TOL:
                        flagged = True
                        msgs.append(f"pitch range computed={computed_range}st vs page={page_range}st ({diff*100:.0f}% off)")
            except Exception as e:
                msgs.append(f"could not parse melody_range '{mr}': {e}")
    if bpn and bpn > 0 and tab_bpm:
        # beats_per_note -> notes/sec = 1/(beats_per_note * (60/bpm)) = bpm/(60*beats_per_note)
        page_density = tab_bpm / (60.0 * bpn)
        total_s = musical_seconds(sections_meta)
        computed_density = len(notes) / total_s if total_s > 0 else 0
        if page_density > 0:
            diff = abs(computed_density - page_density) / page_density
            if diff > CROSS_VAL_TOL:
                flagged = True
                msgs.append(f"density computed={computed_density:.2f}/s vs page={page_density:.2f}/s ({diff*100:.0f}% off)")
    return flagged, ("; ".join(msgs) if msgs else "within tolerance")


def fetch_contributor_count(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        r = urllib.request.urlopen(req, timeout=15)
        html = r.read().decode("utf-8", "ignore")
    except (urllib.error.URLError, TimeoutError) as e:
        return None, f"fetch error: {e}"
    users = re.findall(r"/user/profile/([\w\-]+)", html)
    uniq = sorted(set(users))
    return len(uniq), ",".join(uniq[:8])


def main():
    songs = load_manifest()
    seed_meta = load_seed_meta()
    pagestats = load_pagestats()

    results = []
    for (song, artist), rows in songs.items():
        print(f"=== {song} — {artist} ===", file=sys.stderr)
        json_paths = [os.path.join(REPO, r["json_path"]) if not os.path.isabs(r["json_path"]) else r["json_path"] for r in rows]
        artist_slug, song_slug = slug_of(rows[0]["json_path"])
        tab_bpm = float(rows[0]["bpm"])

        out_stub = os.path.join(TMP_DIR, f"{artist_slug}__{song_slug}.mid")
        try:
            pm, sections_meta, chords_gt = h2m.convert(json_paths, out_stub)
        except Exception as e:
            results.append({
                "song": song, "artist": artist, "artist_slug": artist_slug, "song_slug": song_slug,
                "error": f"conversion failed: {e}",
            })
            continue

        melody_inst = next(i for i in pm.instruments if i.name == "melody")

        # --- BPM gate ---
        meta_row = seed_meta.get((song, artist))
        meta_bpm_str = meta_row["tempo_bpm"] if meta_row else None
        bpm_status, bpm_reason, meta_bpm_val = bpm_gate(tab_bpm, meta_bpm_str)

        # --- section coverage gate ---
        sec_status, sec_reason = section_coverage_gate(rows, sections_meta, melody_inst)

        # --- melody sanity gate (range check cross-validated against Hooktheory) ---
        page_key = f"{artist_slug}/{song_slug}"
        page_stat = pagestats.get(page_key)
        sanity_status, sanity_reason, sanity_detail = melody_sanity_gate(melody_inst, tab_bpm, sections_meta, page_stat)

        # --- voice plausibility (soft) ---
        voice_flag, voice_frac = voice_plausibility_gate(melody_inst)

        # --- cross-validation (soft; range already hard-checked above, this also covers density) ---
        xval_flag, xval_msg = cross_validation_gate(melody_inst, tab_bpm, page_stat, sections_meta)

        # --- trust gate (soft, re-fetch) ---
        song_row = next((r for r in csv.DictReader(open(SONGLIST)) if r["title"] == song and r["artist"] == artist), None)
        url = song_row["theorytab_url"] if song_row else None
        n_contrib, contrib_names = (None, "")
        if url:
            n_contrib, contrib_names = fetch_contributor_count(url)
            time.sleep(1.0)
        trust_flag = (n_contrib is not None and n_contrib <= 1)

        hard_pass = (bpm_status in ("pass", "skip")) and (sec_status == "pass") and (sanity_status == "pass")

        # --- ear-check data: chorus section melody, first 20 notes ---
        chorus_pair = next(((row, sm) for row, sm in zip(rows, sections_meta)
                             if re.search(r"chorus", row["section_name"], re.I)), None)
        chorus_notes_fmt = []
        if chorus_pair:
            chorus_row, chorus_sm = chorus_pair
            s, e = chorus_sm["start_beat_global_s"], chorus_sm["end_beat_global_s"]
            bpm_for_beats = chorus_sm.get("tempo_bpm", tab_bpm) or tab_bpm
            spb = 60.0 / bpm_for_beats if bpm_for_beats else 0.5
            cn = sorted([n for n in melody_inst.notes if s <= n.start < e], key=lambda n: n.start)[:20]
            for n in cn:
                beat_pos = round((n.start - s) / spb + 1, 2) if spb else 0
                chorus_notes_fmt.append((note_name(n.pitch), beat_pos))

        youtube = None
        try:
            jd0, _ = h2m.load_hookpad_json(json_paths[0])
            youtube = jd0.get("youtube")
        except Exception:
            pass

        result = {
            "song": song, "artist": artist, "artist_slug": artist_slug, "song_slug": song_slug,
            "tab_bpm": tab_bpm, "meta_bpm": meta_bpm_val,
            "bpm_status": bpm_status, "bpm_reason": bpm_reason,
            "sec_status": sec_status, "sec_reason": sec_reason,
            "sanity_status": sanity_status, "sanity_reason": sanity_reason, "sanity_detail": sanity_detail,
            "voice_flag": voice_flag, "voice_frac": voice_frac,
            "xval_flag": xval_flag, "xval_msg": xval_msg,
            "n_contrib": n_contrib, "contrib_names": contrib_names, "trust_flag": trust_flag,
            "hard_pass": hard_pass,
            "chorus_notes": chorus_notes_fmt, "youtube": youtube,
            "out_stub": out_stub,
        }
        results.append(result)

        if hard_pass:
            for ext in ["", ".chords.json", ".sections.json"]:
                src = out_stub + ext
                dst = os.path.join(OUT_DIR, f"{artist_slug}__{song_slug}.mid" + ext)
                if os.path.exists(src):
                    with open(src, "rb") as fsrc, open(dst, "wb") as fdst:
                        fdst.write(fsrc.read())

    write_report(results)

    n_pass = sum(1 for r in results if r.get("hard_pass"))
    print(f"\n{n_pass}/{len(results)} passed all hard gates. Report: {REPORT}", file=sys.stderr)


def write_report(results):
    lines = []
    lines.append("# Theorytab Corpus QC Report\n")
    lines.append(f"Generated by `scripts/qc_theorytab.py`. {len(results)} songs evaluated.\n")

    lines.append("## Summary table\n")
    header = ("| Song | Artist | BPM gate | Section coverage | Melody sanity | Voice | Cross-val | Trust | HARD PASS |")
    sep = "|---|---|---|---|---|---|---|---|---|"
    lines.append(header)
    lines.append(sep)
    for r in results:
        if "error" in r:
            lines.append(f"| {r['song']} | {r['artist']} | ERROR | | | | | | FAIL — {r['error']} |")
            continue
        voice_cell = "OK" if not r["voice_flag"] else f"possible-instrumental-voice ({r['voice_frac']*100:.0f}% in band)"
        xval_cell = "OK" if not r["xval_flag"] else f"cross-validation-mismatch: {r['xval_msg']}"
        trust_cell = f"{r['n_contrib']} contrib" + (" — low-trust" if r["trust_flag"] else "")
        lines.append(
            f"| {r['song']} | {r['artist']} | {r['bpm_status']}: {r['bpm_reason']} | "
            f"{r['sec_status']}: {r['sec_reason']} | {r['sanity_status']}: {r['sanity_reason']} | "
            f"{voice_cell} | {xval_cell} | {trust_cell} | {'YES' if r['hard_pass'] else 'no'} |"
        )

    n_pass = sum(1 for r in results if r.get("hard_pass"))
    lines.append(f"\n**{n_pass}/{len(results)} passed all hard gates.**\n")

    lines.append("## Failed songs — detail\n")
    any_fail = False
    for r in results:
        if r.get("hard_pass") or "error" in r:
            continue
        any_fail = True
        lines.append(f"### {r['song']} — {r['artist']}")
        lines.append(f"- BPM gate: **{r['bpm_status']}** — {r['bpm_reason']}")
        lines.append(f"- Section coverage: **{r['sec_status']}** — {r['sec_reason']}")
        lines.append(f"- Melody sanity: **{r['sanity_status']}** — {r['sanity_reason']}")
        lines.append("")
    for r in results:
        if "error" in r:
            any_fail = True
            lines.append(f"### {r['song']} — {r['artist']} (conversion error)")
            lines.append(f"- {r['error']}\n")
    if not any_fail:
        lines.append("_None — all songs passed hard gates._\n")

    lines.append("## Ear-check (MANDATORY manual verification)\n")
    lines.append(
        "For every song that passed, verify by ear: open the YouTube link at the given sync "
        "offset and compare against the chorus notes listed below. Check the box only after "
        "listening.\n"
    )
    for r in results:
        if not r.get("hard_pass"):
            continue
        lines.append(f"### {r['song']} — {r['artist']}")
        yt = r.get("youtube")
        if yt:
            lines.append(f"- YouTube: {yt.get('id')}  (syncStart={yt.get('syncStart')}, syncEnd={yt.get('syncEnd')})")
        else:
            lines.append("- YouTube: none found in raw JSON")
        if r["voice_flag"]:
            lines.append(f"- ⚠ possible-instrumental-voice flag: only {r['voice_frac']*100:.0f}% of melody notes in C3-A5 band")
        if r["xval_flag"]:
            lines.append(f"- ⚠ cross-validation-mismatch: {r['xval_msg']}")
        if r["trust_flag"]:
            lines.append(f"- ⚠ low-trust: {r['n_contrib']} contributor(s) ({r['contrib_names']})")
        lines.append("")
        if r["chorus_notes"]:
            lines.append("| # | Note | Beat pos | verified by ear? |")
            lines.append("|---|---|---|---|")
            for i, (name, beat) in enumerate(r["chorus_notes"], 1):
                lines.append(f"| {i} | {name} | {beat} | [ ] |")
        else:
            lines.append("_No chorus section notes found for this song — ear-check not possible._")
        lines.append("")

    with open(REPORT, "w") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    main()
