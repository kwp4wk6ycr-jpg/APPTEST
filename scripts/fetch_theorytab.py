#!/usr/bin/env python3
"""Fetch Hooktheory Theorytab section data + page stats for the corpus songlist.

Reads data/corpus_songlist.csv, processes status=ok rows only, and for each
song's Theorytab page:
  - extracts per-section IDs + names
  - fetches each section's raw JSON from the public Hooktheory API
  - saves raw JSON to data/theorytab_raw/
  - scrapes page-level precomputed stats into data/theorytab_pagestats.json
  - writes data/fetch_manifest.csv summarizing everything fetched

Resume-safe: existing files under data/theorytab_raw/ are not re-fetched.
Throttled to 1 request/second (sleep before AND after every request to
hooktheory.com / api.hooktheory.com), with exponential backoff retries.
"""

import csv
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "corpus_songlist.csv"
RAW_DIR = ROOT / "data" / "theorytab_raw"
PAGESTATS_PATH = ROOT / "data" / "theorytab_pagestats.json"
MANIFEST_PATH = ROOT / "data" / "fetch_manifest.csv"

USER_AGENT = "Mozilla/5.0"
THROTTLE_SECONDS = 1.0
MAX_RETRIES = 3

SECTION_ID_RE = re.compile(r'pushToPendingTheoryTabs\("tab-([A-Za-z0-9_-]+)"')
TAB_NAME_RE = re.compile(
    r'class="tb-section-tab(?:\s+active)?"[^>]*>\s*(?:<[^>]+>\s*)*([A-Za-z0-9\-\s]+?)\s*</a>',
    re.DOTALL,
)
MELODY_LABELS_RE = re.compile(r'labels:\s*\[((?:"[^"]*",?\s*)+)\]')
MELODY_RANGE_RE = re.compile(
    r'>\s*([A-G][#b]?-?\d)\s*[–‑-]\s*([A-G][#b]?-?\d)\s*</div>\s*'
    r'<div class="tb-card-text"[^>]*>Melody range across'
)
BEATS_PER_NOTE_RE = re.compile(r'([\d.]+)\s*beats/note')
PERCENTILE_METRIC_RE = re.compile(
    r'text-align: right; white-space: nowrap;">([^<]+)</div>[\s\S]*?Percentile:\s*(\d+)/100',
)
INTERVALS_CHART_RE = re.compile(
    r"function initIntervalsChart[\s\S]*?labels:\s*(\[[^\]]*\])[\s\S]*?data:\s*(\[[^\]]*\])",
)
DURATIONS_CHART_RE = re.compile(
    r"function initDurationsChart[\s\S]*?labels:\s*(\[[^\]]*\])[\s\S]*?data:\s*(\[[^\]]*\])",
)
SYNCOPATION_CHART_RE = re.compile(
    r"function initSyncopationChart[\s\S]*?labels:\s*(\[[^\]]*\])[\s\S]*?data:\s*(\[[^\]]*\])",
)


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "unknown"


def sanitize_section_name(name):
    name = name.strip()
    name = re.sub(r"[^A-Za-z0-9\-]+", "-", name)
    name = re.sub(r"-+", "-", name).strip("-")
    return name or "section"


def throttled_get(url, label):
    """Fetch a URL from hooktheory.com/api.hooktheory.com with 1s throttle
    before and after every request, and exponential backoff retries."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        time.sleep(THROTTLE_SECONDS)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read()
            time.sleep(THROTTLE_SECONDS)
            return body
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as e:
            last_err = e
            time.sleep(THROTTLE_SECONDS)
            wait = 2 ** attempt
            print(f"  [retry {attempt}/{MAX_RETRIES}] {label} failed ({e}); backing off {wait}s")
            if attempt < MAX_RETRIES:
                time.sleep(wait)
    raise RuntimeError(f"Failed to fetch {label} after {MAX_RETRIES} attempts: {last_err}")


def extract_sections(html):
    """Return list of (section_id, section_name) in document order."""
    ids = SECTION_ID_RE.findall(html)
    if not ids:
        return []

    names = None
    m = MELODY_LABELS_RE.search(html)
    if m:
        try:
            candidate = json.loads("[" + m.group(1).rstrip(", ") + "]")
            if len(candidate) == len(ids):
                names = candidate
        except json.JSONDecodeError:
            pass

    if names is None:
        tab_names = TAB_NAME_RE.findall(html)
        tab_names = [t.strip() for t in tab_names if t.strip()]
        if len(tab_names) == len(ids):
            names = tab_names

    if names is None:
        names = [f"Section{i+1}" for i in range(len(ids))]

    return list(zip(ids, names))


def extract_pagestats(html):
    stats = {}

    m = MELODY_RANGE_RE.search(html)
    if m:
        stats["melody_range"] = f"{m.group(1)} – {m.group(2)}"

    m = BEATS_PER_NOTE_RE.search(html)
    if m:
        stats["beats_per_note"] = float(m.group(1))

    percentiles = {}
    for name, val in PERCENTILE_METRIC_RE.findall(html):
        key = name.strip()
        if key and key not in percentiles:
            percentiles[key] = int(val)
    if percentiles:
        stats["percentiles"] = percentiles

    charts = {}
    m = INTERVALS_CHART_RE.search(html)
    if m:
        try:
            charts["intervals"] = {
                "labels": json.loads(m.group(1)),
                "data": json.loads(m.group(2)),
            }
        except json.JSONDecodeError:
            pass
    m = DURATIONS_CHART_RE.search(html)
    if m:
        try:
            charts["note_durations"] = {
                "labels": json.loads(m.group(1)),
                "data": json.loads(m.group(2)),
            }
        except json.JSONDecodeError:
            pass
    m = SYNCOPATION_CHART_RE.search(html)
    if m:
        try:
            charts["syncopation"] = {
                "labels": json.loads(m.group(1)),
                "data": json.loads(m.group(2)),
            }
        except json.JSONDecodeError:
            pass
    if charts:
        stats["charts"] = charts

    return stats


def count_notes_chords(json_data_str):
    n_notes = None
    n_chords = None
    bpm = None
    key = None
    has_youtube = False
    try:
        data = json.loads(json_data_str) if json_data_str else {}
    except json.JSONDecodeError:
        return n_notes, n_chords, bpm, key, has_youtube

    notes = data.get("notes")
    if isinstance(notes, list):
        n_notes = len(notes)
    chords = data.get("chords")
    if isinstance(chords, list):
        n_chords = len(chords)

    tempos = data.get("tempos")
    if isinstance(tempos, list) and tempos:
        first = tempos[0]
        if isinstance(first, dict):
            bpm = first.get("bpm")

    keys = data.get("keys")
    if isinstance(keys, list) and keys:
        first_key = keys[0]
        if isinstance(first_key, dict):
            tonic = first_key.get("tonic")
            scale = first_key.get("scale")
            if tonic and scale:
                key = f"{tonic} {scale}"
            else:
                key = tonic or scale
                if key is None:
                    key = json.dumps(first_key)

    yt = data.get("youtube")
    has_youtube = yt is not None

    return n_notes, n_chords, bpm, key, has_youtube


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    with CSV_PATH.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    ok_rows = [r for r in rows if r.get("status") == "ok"]
    print(f"Found {len(ok_rows)} status=ok rows to process (of {len(rows)} total).")

    pagestats = {}
    if PAGESTATS_PATH.exists():
        try:
            pagestats = json.loads(PAGESTATS_PATH.read_text())
        except json.JSONDecodeError:
            pagestats = {}

    manifest_rows = []
    successes = []
    failures = []

    for i, row in enumerate(ok_rows, 1):
        title = row["title"]
        artist = row["artist"]
        url = row["theorytab_url"]
        artist_slug = slugify(artist)
        song_slug = slugify(title)
        pagekey = f"{artist_slug}/{song_slug}"

        print(f"[{i}/{len(ok_rows)}] {artist} - {title} ({url})")

        try:
            html_bytes = throttled_get(url, f"page {url}")
        except RuntimeError as e:
            print(f"  FAILED to fetch page: {e}")
            failures.append((title, artist, f"page fetch failed: {e}"))
            continue

        html = html_bytes.decode("utf-8", errors="replace")

        sections = extract_sections(html)
        if not sections:
            print("  FAILED: no sections found on page")
            failures.append((title, artist, "no sections found on page"))
            continue

        stats = extract_pagestats(html)
        if stats:
            pagestats[pagekey] = stats
            # Persist incrementally so partial runs aren't lost.
            PAGESTATS_PATH.write_text(json.dumps(pagestats, indent=2))

        song_ok_sections = 0
        for section_id, section_name in sections:
            safe_name = sanitize_section_name(section_name)
            fname = f"{artist_slug}__{song_slug}__{safe_name}__{section_id}.json"
            fpath = RAW_DIR / fname

            if fpath.exists():
                print(f"  [skip, exists] {fname}")
                raw_text = fpath.read_text()
            else:
                api_url = (
                    f"https://api.hooktheory.com/v1/songs/public/{section_id}"
                    f"?fields=ID,xmlData,song,jsonData"
                )
                try:
                    body = throttled_get(api_url, f"section {section_id}")
                except RuntimeError as e:
                    print(f"    FAILED section {section_id}: {e}")
                    manifest_rows.append({
                        "song": title, "artist": artist, "section_name": section_name,
                        "section_id": section_id, "json_path": "", "n_notes": "",
                        "n_chords": "", "bpm": "", "key": "", "has_youtube_sync": "",
                    })
                    continue
                raw_text = body.decode("utf-8", errors="replace")
                fpath.write_text(raw_text)
                print(f"    saved {fname}")

            try:
                outer = json.loads(raw_text)
            except json.JSONDecodeError:
                outer = {}
            json_data_str = outer.get("jsonData")
            n_notes, n_chords, bpm, key, has_yt = count_notes_chords(json_data_str)

            manifest_rows.append({
                "song": title,
                "artist": artist,
                "section_name": section_name,
                "section_id": section_id,
                "json_path": str(fpath.relative_to(ROOT)),
                "n_notes": n_notes if n_notes is not None else "",
                "n_chords": n_chords if n_chords is not None else "",
                "bpm": bpm if bpm is not None else "",
                "key": key if key is not None else "",
                "has_youtube_sync": "true" if has_yt else "false",
            })
            song_ok_sections += 1

        if song_ok_sections >= 2:
            successes.append((title, artist, song_ok_sections))
        else:
            failures.append((title, artist, f"only {song_ok_sections} sections fetched successfully"))

    with MANIFEST_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "song", "artist", "section_name", "section_id", "json_path",
                "n_notes", "n_chords", "bpm", "key", "has_youtube_sync",
            ],
        )
        writer.writeheader()
        writer.writerows(manifest_rows)

    PAGESTATS_PATH.write_text(json.dumps(pagestats, indent=2))

    print("\n=== SUMMARY ===")
    print(f"Succeeded ({len(successes)}):")
    for title, artist, n in successes:
        print(f"  OK  {artist} - {title}: {n} sections")
    print(f"Failed ({len(failures)}):")
    for title, artist, reason in failures:
        print(f"  FAIL  {artist} - {title}: {reason}")


if __name__ == "__main__":
    main()
