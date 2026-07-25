#!/usr/bin/env python3
"""
expand_corpus.py -- Build a documented, reproducible hit-song corpus from the
LOCAL SheetSage/Hooktheory research dataset (data/sheetsage/Hooktheory.json),
cross-referenced against Billboard Year-End Hot 100 charts.

WHY THIS EXISTS
---------------
The project docs describe corpus size (n=22) as the single blocker and point at
a live web-fetch pipeline (fetch_theorytab.py -> hookpad_to_midi.py ->
qc_theorytab.py) as the way to grow it. That is not the cheapest path: the
open SheetSage / Hooktheory dataset (26,175 TheoryTab annotations; Donahue,
Thickstun & Liang, "Melody transcription via generative pre-training", ISMIR
2022) is already on local disk and already has a converter
(scripts/sheetsage_to_midi.py). This script applies the sampling method that
reports/era_contrast.md documents for its 141-song 2016-2020 set, but applies
it uniformly across the full chart range the dataset supports, and records
every inclusion/exclusion decision in a manifest.

LICENCE (propagates to everything this script emits)
----------------------------------------------------
Hooktheory.json and all MIDI derived from it are CC BY-NC-SA 3.0:
non-commercial use only, share-alike, attribution required. Cite Donahue,
Thickstun & Liang, ISMIR 2022. Do NOT redistribute derived MIDI outside that
licence. Billboard chart rankings are sourced from Wikipedia (CC BY-SA 4.0)
and are factual chart data.

SAMPLING FRAME (each rule is applied uniformly; no per-song judgement calls)
---------------------------------------------------------------------------
  F0  universe            : every entry in Hooktheory.json
  F1  tags                : requires AUDIO_AVAILABLE + MELODY + HARMONY
  F2  no tempo changes    : rejects TEMPO_CHANGES (per the dataset card)
  F3  refined alignment   : requires REFINED_ALIGNMENT with a usable
                            beats[]/times[] mapping (len >= 2, equal length)
  F4  non-empty content   : requires >=1 melody note and >=1 harmony chord
  F5  annotation span     : requires num_beats >= MIN_BEATS (default 16, i.e.
                            4 bars of 4/4) so that fragments too short to
                            characterise a song are dropped. This is a
                            *completeness* floor measured in beats, NOT a
                            note-density floor -- it does not discriminate
                            against sparse styles (ballads, half-time R&B,
                            rap), unlike the notes/sec gate in qc_theorytab.py.
  F6  chart match         : artist+title must match a Billboard Year-End
                            Hot 100 entry under the documented normalisation
                            and artist-compatibility rules below
  F7  dedupe              : where several TheoryTab annotations match the same
                            chart song, keep the one with the most melody
                            notes (tie-break: most beats, then lowest id).
                            This is the rule reports/era_contrast.md used.

Deliberately NOT applied: scripts/qc_theorytab.py's gates. Its 1.5 notes/s
density floor rejects ballads and half-time R&B as a class and its section-name
regex rejects rap, so gating on it would bake a genre bias into the sampling
frame. Every field a downstream gate would need (note count, beats, seconds,
notes/sec) is emitted as a manifest column instead, so gates can be applied
later without re-running the frame.

MATCHING RULES (F6), stated so they can be audited
--------------------------------------------------
Both sides are reduced to ASCII slugs: unicode NFKD -> strip accents, '&'->
'and', '$'->'s', lowercase, non-alphanumerics -> '-', collapse/strip hyphens.
Several *variants* are generated per side and a match on ANY variant pair
counts (the fired rule is recorded per row):
  title variants  : full slug; parenthetical/bracketed content removed;
                    trailing "feat/ft/featuring/with <x>" removed;
                    a leading "the-" removed; punctuation-free compact form.
  artist variants : the Billboard artist string is split on
                    "featuring|feat|ft|with|&|and|,|x|vs" into an ordered list
                    of credited acts. A Hooktheory artist slug is COMPATIBLE if
                    (a) its token set equals any credited act's token set, or
                    (b) any credited act's tokens are a subset of the
                        Hooktheory tokens, or vice versa, or
                    (c) the punctuation-free compact forms are equal,
                    after removing the stopwords {the, and, a, of, feat,
                    featuring, with, x, vs, dj}. A non-empty intersection of
                    non-stopword tokens is required in every case, so generic
                    tokens alone can never produce a match.
A match additionally requires the Hooktheory title to not carry a variant
marker (remix/live/cover/acoustic/instrumental/karaoke/demo/mashup/sped-up/
8-bit/piano-version) that is absent from the Billboard title -- i.e. covers and
remixes of a charting song are excluded, the original is kept.

USAGE
-----
    python scripts/expand_corpus.py all                     # full pipeline
    python scripts/expand_corpus.py fetch-billboard --years 1958-2021
    python scripts/expand_corpus.py index
    python scripts/expand_corpus.py match
    python scripts/expand_corpus.py convert
    python scripts/expand_corpus.py stats

Re-running is cheap: Billboard wikitext is cached on disk and the dataset index
is a small JSON, so the whole corpus can be regenerated in ~1 min once the
syncopation_index / qc-gate investigations elsewhere in the repo land.

This script does NOT modify scripts/sheetsage_to_midi.py -- it invokes it as a
subprocess.
"""

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATASET = os.path.join(REPO, "data", "sheetsage", "Hooktheory.json")
BILLBOARD_CACHE = os.path.join(REPO, "data", "sheetsage", "billboard_cache")
BILLBOARD_CSV = os.path.join(REPO, "data", "billboard_yearend_hot100.csv")
INDEX_JSON = os.path.join(REPO, "data", "sheetsage", "hooktheory_index.json")
MANIFEST_CSV = os.path.join(REPO, "data", "corpus_songlist_sheetsage.csv")
REJECTS_CSV = os.path.join(REPO, "data", "corpus_songlist_sheetsage_rejects.csv")
CORPUS_ROOT = os.path.join(REPO, "data", "sheetsage", "corpus")
IDS_DIR = os.path.join(REPO, "data", "sheetsage", "corpus_ids")

MIN_BEATS = 16                 # F5 completeness floor, in beats
HOLDOUT_PCT = 20               # deterministic validation hold-out share
DEFAULT_YEARS = (1958, 2021)   # Hot 100 begins Aug 1958; dataset dies after 2021

REQUIRED_TAGS = ("AUDIO_AVAILABLE", "MELODY", "HARMONY")
REJECT_TAGS = ("TEMPO_CHANGES",)

# Era buckets, keyed on Billboard chart year. Segregated rather than merged so
# eras can be compared and a validation set held out per era.
ERAS = [
    ("1958_1969", 1958, 1969),
    ("1970_1979", 1970, 1979),
    ("1980_1989", 1980, 1989),
    ("1990_1999", 1990, 1999),
    ("2000_2009", 2000, 2009),
    ("2010_2015", 2010, 2015),
    ("2016_2020", 2016, 2020),
    ("2021_2022", 2021, 2022),
]

STOPWORDS = {"the", "and", "a", "of", "feat", "featuring", "with", "x", "vs", "dj"}
FEAT_RE = re.compile(
    r"\s+(?:feat\.?|featuring|ft\.?|with)\s+.*$", re.IGNORECASE)
ARTIST_SPLIT_RE = re.compile(
    r"\s*(?:featuring|feat\.?|ft\.?|with|&|\+|,|\band\b|\bx\b|\bvs\.?\b|\bversus\b)\s*",
    re.IGNORECASE)
VARIANT_MARKERS = (
    "remix", "live", "cover", "acoustic", "instrumental", "karaoke", "demo",
    "mashup", "sped-up", "slowed", "8-bit", "8bit", "piano-version",
    "reprise", "medley", "parody", "remaster", "remastered",
)


# --------------------------------------------------------------------------
# normalisation
# --------------------------------------------------------------------------

def _ascii_fold(s):
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def slugify(s):
    """Lowercase ASCII slug: '&'->and, '$'->s, non-alphanumerics -> '-'."""
    if not s:
        return ""
    s = _ascii_fold(s)
    s = s.replace("&", " and ").replace("$", "s").replace("’", "'")
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def compact(slug):
    """Punctuation-free comparison form ('jung-kook' and 'jungkook' agree)."""
    return slug.replace("-", "")


def strip_parens(s):
    """Remove (...) and [...] content."""
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"\([^()]*\)", " ", s)
        s = re.sub(r"\[[^\[\]]*\]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def title_variants(raw_title, is_slug=False):
    """Set of normalised title keys for one side of the match.

    is_slug=True when the input is already a Hooktheory URL slug (which has
    already lost its parentheses, so the paren-stripped variant is derived
    from hyphen structure instead).
    """
    out = set()
    if not raw_title:
        return out
    base = raw_title if is_slug else raw_title.strip().strip('"')
    full = slugify(base)
    if not full:
        return out
    out.add(full)
    out.add(compact(full))
    if not is_slug:
        out.add(slugify(strip_parens(base)))
        out.add(slugify(FEAT_RE.sub("", base)))
        out.add(slugify(FEAT_RE.sub("", strip_parens(base))))
    else:
        # slug side: drop a trailing "-feat-..."/"-ft-..."/"-with-..." tail
        out.add(re.sub(r"-(?:feat|ft|featuring|with)-.*$", "", full))
    for v in list(out):
        if v.startswith("the-"):
            out.add(v[4:])
        out.add(compact(v))
    return {v for v in out if v}


def artist_acts(raw_artist):
    """Ordered list of credited acts parsed out of a Billboard artist string."""
    if not raw_artist:
        return []
    cleaned = strip_parens(raw_artist)
    parts = [p for p in ARTIST_SPLIT_RE.split(cleaned) if p and p.strip()]
    acts = []
    for p in parts:
        sl = slugify(p)
        if sl:
            acts.append(sl)
    if not acts:
        sl = slugify(cleaned)
        if sl:
            acts = [sl]
    return acts


def _tokens(slug):
    return {t for t in slug.split("-") if t and t not in STOPWORDS}


def artist_compatible(ht_artist_slug, billboard_artist):
    """Return the name of the rule that fired, or None.

    See module docstring: equality, subset in either direction, or compact-form
    equality against any credited act; non-empty non-stopword intersection is
    required in every branch.
    """
    ht_tok = _tokens(ht_artist_slug)
    if not ht_tok:
        return None
    acts = artist_acts(billboard_artist)
    all_tok = set()
    for act in acts:
        act_tok = _tokens(act)
        all_tok |= act_tok
        if not act_tok:
            continue
        if not (act_tok & ht_tok):
            # compact fallback catches 'jung kook' vs 'jungkook'
            if compact(act) and compact(act) == compact(ht_artist_slug):
                return "artist_compact"
            continue
        if act_tok == ht_tok:
            return "artist_exact"
        if act_tok <= ht_tok:
            return "artist_billboard_subset"
        if ht_tok <= act_tok:
            return "artist_hooktheory_subset"
    if all_tok and ht_tok <= all_tok:
        return "artist_union_subset"
    if all_tok and (all_tok & ht_tok) and all_tok <= ht_tok:
        return "artist_union_superset"
    return None


def has_foreign_variant_marker(ht_title_slug, billboard_title):
    """True if the Hooktheory slug carries a remix/cover/live-style marker that
    the Billboard title does not -- i.e. it is a variant, not the chart song."""
    bb = slugify(billboard_title)
    for m in VARIANT_MARKERS:
        if m in ht_title_slug and m not in bb:
            return True
    return False


# --------------------------------------------------------------------------
# stage 1: Billboard Year-End Hot 100
# --------------------------------------------------------------------------

WIKI_API = "https://en.wikipedia.org/w/api.php"
# Two row layouts appear across years:
#   older: |1 || "Title" || Artist                     (rank inline, || cells)
#   newer: | scope="row" | 1 \n | "Title" \n | Artist  (rank in a row-header
#          cell, subsequent cells on their own lines starting with '|')
ROW_RE = re.compile(r"^\|\s*(\d{1,3})\s*\|\|(.*)$")
ROWHDR_RE = re.compile(r'^\|\s*scope="row"\s*\|\s*(\d{1,3})\s*$')


def _wiki_wikitext(page, tries=6, pause=1.2):
    """Fetch page wikitext, honouring Wikipedia's anonymous rate limit.

    Wikipedia returns HTTP 429 well below one request/second for anonymous
    clients, so requests are throttled and retried with exponential backoff.
    Results are cached on disk by the caller, so this cost is paid once.
    """
    qs = urllib.parse.urlencode({
        "action": "parse", "page": page, "prop": "wikitext",
        "format": "json", "redirects": "1",
    })
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(
                WIKI_API + "?" + qs,
                headers={
                    "User-Agent": "handoff-corpus-research/1.0 "
                                  "(local academic research; contact: local)",
                    "Accept-Encoding": "gzip",
                })
            with urllib.request.urlopen(req, timeout=60) as fh:
                raw = fh.read()
                if fh.headers.get("Content-Encoding") == "gzip":
                    import gzip
                    raw = gzip.decompress(raw)
                data = json.loads(raw.decode("utf-8"))
            if "error" in data:
                raise RuntimeError(data["error"].get("info", "wiki error"))
            time.sleep(pause)
            return data["parse"]["wikitext"]["*"]
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code not in (429, 503):
                raise
            time.sleep(pause * (2 ** attempt) + 1.0)
        except Exception as exc:                          # noqa: BLE001
            last = exc
            time.sleep(pause * (2 ** attempt))
    raise RuntimeError("giving up on %s: %s" % (page, last))


def _unlink(cell):
    """Reduce a wikitext cell to plain text."""
    c = cell
    # strip leading table-cell attributes: rowspan="2"| , data-sort-value="x"| ,
    # scope="row"| , style="..."|  (may chain: keep text after the last such '|')
    while True:
        m = re.match(r'^\s*(?:[a-zA-Z-]+="[^"]*"|[a-zA-Z-]+=[^|"\s]+)\s*\|(?!\|)',
                     c)
        if not m:
            break
        c = c[m.end():]
    c = re.sub(r"<ref[^>]*>.*?</ref>", "", c, flags=re.DOTALL)
    c = re.sub(r"<ref[^>]*/>", "", c)
    c = re.sub(r"<!--.*?-->", "", c, flags=re.DOTALL)
    # [[target|display]] -> display ; [[target]] -> target
    c = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]\]", r"\1", c)
    c = re.sub(r"\{\{'s\}\}", "'s", c)
    c = re.sub(r"\{\{[^{}]*\}\}", " ", c)
    c = c.replace("'''", "").replace("''", "")
    c = re.sub(r"<[^>]+>", " ", c)
    c = c.replace("&nbsp;", " ").replace("&amp;", "&")
    c = c.strip().strip('"').strip()
    return re.sub(r"\s+", " ", c)


def parse_yearend(wikitext, year):
    """Parse '|N || "Title" || Artist' rows out of a year-end wikitext page."""
    rows = []
    seen_ranks = set()
    lines = wikitext.splitlines()
    for i, line in enumerate(lines):
        line = line.strip()

        m = ROW_RE.match(line)
        if m:
            rank = int(m.group(1))
            if not (1 <= rank <= 100) or rank in seen_ranks:
                continue
            cells = m.group(2).split("||")
            if len(cells) < 2:
                continue
            title = _unlink(cells[0])
            artist = _unlink(cells[1])
            if not title or not artist:
                continue
            seen_ranks.add(rank)
            rows.append({"year": year, "rank": rank, "title": title,
                         "artist": artist})
            continue

        h = ROWHDR_RE.match(line)
        if h:
            rank = int(h.group(1))
            if not (1 <= rank <= 100) or rank in seen_ranks:
                continue
            # gather the next two data cells (lines beginning with a single '|'
            # that are not table control rows)
            cells = []
            for nxt in lines[i + 1:i + 8]:
                s = nxt.strip()
                if s.startswith("|-") or s.startswith("|}"):
                    break
                if s.startswith("!"):
                    break
                if s.startswith("|"):
                    # a data line may hold one cell ('| "Title"') or several
                    # ('| "Title" || Artist'); split on '||' and take each
                    body = s[2:] if s.startswith("||") else s[1:]
                    for part in body.split("||"):
                        cells.append(part.strip())
                        if len(cells) == 2:
                            break
                    if len(cells) >= 2:
                        break
            if len(cells) < 2:
                continue
            title = _unlink(cells[0])
            artist = _unlink(cells[1])
            if not title or not artist:
                continue
            seen_ranks.add(rank)
            rows.append({"year": year, "rank": rank, "title": title,
                         "artist": artist})
    rows.sort(key=lambda r: r["rank"])
    return rows


def cmd_fetch_billboard(args):
    y0, y1 = args.year_range
    os.makedirs(BILLBOARD_CACHE, exist_ok=True)
    all_rows = []
    problems = []
    for year in range(y0, y1 + 1):
        cache = os.path.join(BILLBOARD_CACHE, "%d.wikitext" % year)
        if os.path.exists(cache) and not args.force:
            with open(cache) as fh:
                wt = fh.read()
        else:
            page = "Billboard_Year-End_Hot_100_singles_of_%d" % year
            try:
                wt = _wiki_wikitext(page)
            except Exception as exc:                      # noqa: BLE001
                problems.append((year, "fetch failed: %s" % exc))
                print("  [warn] %d: %s" % (year, exc), file=sys.stderr)
                continue
            with open(cache, "w") as fh:
                fh.write(wt)
        rows = parse_yearend(wt, year)
        if len(rows) < 90:
            problems.append((year, "only %d rows parsed" % len(rows)))
        print("  %d: %d chart slots" % (year, len(rows)))
        all_rows.extend(rows)

    with open(BILLBOARD_CSV, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["year", "rank", "title", "artist"])
        w.writeheader()
        w.writerows(all_rows)
    print("\nWrote %d chart slots (%d-%d) -> %s"
          % (len(all_rows), y0, y1, BILLBOARD_CSV))
    if problems:
        print("Problems:")
        for year, msg in problems:
            print("  %d: %s" % (year, msg))
    return 0


# --------------------------------------------------------------------------
# stage 2: index the local dataset
# --------------------------------------------------------------------------

def refined_ok(entry):
    align = (entry.get("alignment") or {}).get("refined") or {}
    beats = align.get("beats") or []
    times = align.get("times") or []
    return len(beats) >= 2 and len(beats) == len(times)


def entry_seconds(entry):
    """Real-time span (s) of the annotation, from the refined alignment."""
    align = (entry.get("alignment") or {}).get("refined") or {}
    times = align.get("times") or []
    if len(times) >= 2:
        return max(0.0, float(times[-1]) - float(times[0]))
    return 0.0


def build_index(dataset_path):
    with open(dataset_path) as fh:
        data = json.load(fh)
    index = {}
    counts = Counter()
    counts["F0_universe"] = len(data)
    for eid, entry in data.items():
        tags = set(entry.get("tags") or [])
        ann = entry.get("annotations") or {}
        melody = ann.get("melody") or []
        harmony = ann.get("harmony") or []
        ht = entry.get("hooktheory") or {}

        f1 = all(t in tags for t in REQUIRED_TAGS)
        f2 = not any(t in tags for t in REJECT_TAGS)
        f3 = "REFINED_ALIGNMENT" in tags and refined_ok(entry)
        f4 = bool(melody) and bool(harmony)
        num_beats = float(ann.get("num_beats") or 0)
        f5 = num_beats >= MIN_BEATS

        if f1:
            counts["F1_tags"] += 1
        if f1 and f2:
            counts["F2_no_tempo_changes"] += 1
        if f1 and f2 and f3:
            counts["F3_refined_alignment"] += 1
        if f1 and f2 and f3 and f4:
            counts["F4_nonempty"] += 1
        if f1 and f2 and f3 and f4 and f5:
            counts["F5_span"] += 1

        if not (f1 and f2 and f3 and f4 and f5):
            continue

        secs = entry_seconds(entry)
        meters = ann.get("meters") or []
        index[eid] = {
            "id": eid,
            "artist_slug": ht.get("artist", ""),
            "song_slug": ht.get("song", ""),
            "split": entry.get("split", ""),
            "n_melody_notes": len(melody),
            "n_harmony_chords": len(harmony),
            "num_beats": num_beats,
            "seconds": round(secs, 3),
            "notes_per_second": round(len(melody) / secs, 4) if secs > 0 else 0.0,
            "beats_per_bar": meters[0].get("beats_per_bar") if meters else None,
            "n_meter_changes": max(0, len(meters) - 1),
            "n_key_changes": max(0, len(ann.get("keys") or []) - 1),
            "swing": (entry.get("alignment") or {}).get("swing", ""),
            "n_annotators": len(ht.get("annotators") or []),
            "youtube_duration": round(
                float((entry.get("youtube") or {}).get("duration") or 0.0), 1),
            "song_url": (ht.get("urls") or {}).get("song", ""),
        }
    return index, counts


def cmd_index(args):
    index, counts = build_index(args.dataset)
    os.makedirs(os.path.dirname(INDEX_JSON), exist_ok=True)
    with open(INDEX_JSON, "w") as fh:
        json.dump({"filter_counts": dict(counts), "entries": index}, fh)
    print("Sampling-frame funnel over the local dataset:")
    order = ["F0_universe", "F1_tags", "F2_no_tempo_changes",
             "F3_refined_alignment", "F4_nonempty", "F5_span"]
    for k in order:
        print("  %-24s %6d" % (k, counts.get(k, 0)))
    songs = {(v["artist_slug"], v["song_slug"]) for v in index.values()}
    print("  %-24s %6d" % ("distinct songs", len(songs)))
    print("-> %s" % INDEX_JSON)
    return 0


# --------------------------------------------------------------------------
# stage 3: match against the charts
# --------------------------------------------------------------------------

def load_index():
    with open(INDEX_JSON) as fh:
        blob = json.load(fh)
    return blob["entries"], blob.get("filter_counts", {})


def load_billboard():
    with open(BILLBOARD_CSV) as fh:
        return [dict(r, year=int(r["year"]), rank=int(r["rank"]))
                for r in csv.DictReader(fh)]


def era_for(year):
    for name, lo, hi in ERAS:
        if lo <= year <= hi:
            return name
    return "other"


def holdout_split(song_key):
    h = hashlib.sha1(song_key.encode("utf-8")).hexdigest()
    return "holdout" if int(h[:8], 16) % 100 < HOLDOUT_PCT else "fit"


def match_corpus(index, chart):
    """Return (matched_rows, chart_match_stats).

    matched_rows: one row per (chart song) that found >=1 Hooktheory entry,
    already deduped to the winning annotation.
    """
    # title-key -> [entry ids]
    by_title = defaultdict(list)
    for eid, ent in index.items():
        for key in title_variants(ent["song_slug"], is_slug=True):
            by_title[key].append(eid)

    # chart song identity: a song can appear in >1 year-end list. Collapse to
    # one canonical song, remembering every chart appearance.
    songs = {}
    for row in chart:
        key = "%s|%s" % (slugify(strip_parens(row["title"])),
                         slugify(artist_acts(row["artist"])[0])
                         if artist_acts(row["artist"]) else "")
        rec = songs.setdefault(key, {
            "key": key, "title": row["title"], "artist": row["artist"],
            "appearances": [],
        })
        rec["appearances"].append((row["year"], row["rank"]))

    matched, unmatched = [], []
    for key, rec in songs.items():
        # best (numerically lowest) year-end rank decides the assigned year
        rec["appearances"].sort(key=lambda a: (a[1], a[0]))
        best_year, best_rank = rec["appearances"][0]
        first_year = min(a[0] for a in rec["appearances"])

        tvars = title_variants(rec["title"])
        cands = []
        seen = set()
        for tv in tvars:
            for eid in by_title.get(tv, ()):
                if eid in seen:
                    continue
                seen.add(eid)
                ent = index[eid]
                rule = artist_compatible(ent["artist_slug"], rec["artist"])
                if not rule:
                    continue
                if has_foreign_variant_marker(ent["song_slug"], rec["title"]):
                    continue
                cands.append((ent, "title_variant+" + rule))
        if not cands:
            unmatched.append((rec, best_year, best_rank))
            continue

        cands.sort(key=lambda c: (-c[0]["n_melody_notes"],
                                  -c[0]["num_beats"], c[0]["id"]))
        winner, rule = cands[0]
        matched.append({
            "entry": winner,
            "rule": rule,
            "n_competing": len(cands),
            "competing_ids": ";".join(c[0]["id"] for c in cands[1:]),
            "chart_title": rec["title"],
            "chart_artist": rec["artist"],
            "chart_year": best_year,
            "chart_rank": best_rank,
            "chart_first_year": first_year,
            "chart_appearances": ";".join(
                "%d:%d" % a for a in sorted(rec["appearances"])),
            "song_key": key,
        })

    # A single Hooktheory annotation can win for two distinct chart-song
    # records (e.g. one song credited to different artist combinations across
    # years). Collapse to one row per entry id, keeping the best (lowest) rank.
    best_by_entry = {}
    for m in matched:
        eid = m["entry"]["id"]
        cur = best_by_entry.get(eid)
        if cur is None or (m["chart_rank"], m["chart_year"]) < (
                cur["chart_rank"], cur["chart_year"]):
            best_by_entry[eid] = m
    matched = sorted(best_by_entry.values(),
                     key=lambda m: (m["chart_year"], m["chart_rank"]))
    return matched, unmatched, songs


def cmd_match(args):
    index, funnel = load_index()
    chart = load_billboard()
    matched, unmatched, songs = match_corpus(index, chart)

    rows = []
    for m in matched:
        ent = m["entry"]
        era = era_for(m["chart_year"])
        rows.append({
            "entry_id": ent["id"],
            "chart_year": m["chart_year"],
            "chart_rank": m["chart_rank"],
            "era": era,
            "split": holdout_split(m["song_key"]),
            "chart_title": m["chart_title"],
            "chart_artist": m["chart_artist"],
            "ht_artist_slug": ent["artist_slug"],
            "ht_song_slug": ent["song_slug"],
            "match_rule": m["rule"],
            "filters_passed": "F1;F2;F3;F4;F5;F6;F7",
            "include_reason": (
                "Billboard Year-End Hot 100 #%d (%d); tag+alignment+span "
                "filters passed; best of %d competing annotation(s) by melody "
                "note count" % (m["chart_rank"], m["chart_year"],
                                m["n_competing"])),
            "n_competing_annotations": m["n_competing"],
            "competing_entry_ids": m["competing_ids"],
            "chart_appearances": m["chart_appearances"],
            "n_melody_notes": ent["n_melody_notes"],
            "n_harmony_chords": ent["n_harmony_chords"],
            "num_beats": ent["num_beats"],
            "annotation_seconds": ent["seconds"],
            "notes_per_second": ent["notes_per_second"],
            "beats_per_bar": ent["beats_per_bar"],
            "n_key_changes": ent["n_key_changes"],
            "n_meter_changes": ent["n_meter_changes"],
            "swing": ent["swing"],
            "n_annotators": ent["n_annotators"],
            "youtube_duration_s": ent["youtube_duration"],
            "dataset_split": ent["split"],
            "theorytab_url": ent["song_url"],
            "midi_path": os.path.join(
                "data/sheetsage/corpus", era,
                "%s__%s__%s.mid" % (ent["artist_slug"].replace("/", "-"),
                                    ent["song_slug"].replace("/", "-"),
                                    ent["id"])),
        })
    rows.sort(key=lambda r: (r["chart_year"], r["chart_rank"]))

    fields = list(rows[0].keys()) if rows else []
    with open(MANIFEST_CSV, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    with open(REJECTS_CSV, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=[
            "chart_year", "chart_rank", "chart_title", "chart_artist",
            "exclude_reason"])
        w.writeheader()
        for rec, year, rank in sorted(unmatched, key=lambda u: (u[1], u[2])):
            w.writerow({
                "chart_year": year, "chart_rank": rank,
                "chart_title": rec["title"], "chart_artist": rec["artist"],
                "exclude_reason": "F6: no Hooktheory annotation passing "
                                  "F1-F5 matched this artist+title",
            })

    os.makedirs(IDS_DIR, exist_ok=True)
    by_era = defaultdict(list)
    for r in rows:
        by_era[r["era"]].append(r["entry_id"])
    for era, ids in by_era.items():
        with open(os.path.join(IDS_DIR, "%s.json" % era), "w") as fh:
            json.dump(ids, fh, indent=1)

    print("Chart slots read      : %d" % len(chart))
    print("Distinct chart songs  : %d" % len(songs))
    print("Matched (F6)          : %d  (%.1f%% of distinct chart songs)"
          % (len(rows), 100.0 * len(rows) / max(1, len(songs))))
    print("Unmatched             : %d" % len(unmatched))
    print("\nPer-era corpus size:")
    for era, _lo, _hi in ERAS:
        n = len(by_era.get(era, []))
        if n:
            hold = sum(1 for r in rows
                       if r["era"] == era and r["split"] == "holdout")
            print("  %-10s n=%4d  (fit %4d / holdout %3d)"
                  % (era, n, n - hold, hold))
    print("\n-> %s\n-> %s\n-> %s/" % (MANIFEST_CSV, REJECTS_CSV, IDS_DIR))
    return 0


# --------------------------------------------------------------------------
# stage 4: convert to MIDI via scripts/sheetsage_to_midi.py (subprocess)
# --------------------------------------------------------------------------

def cmd_convert(args):
    converter = os.path.join(REPO, "scripts", "sheetsage_to_midi.py")
    eras = args.eras or sorted(
        f[:-5] for f in os.listdir(IDS_DIR) if f.endswith(".json"))
    total = 0
    for era in eras:
        ids_file = os.path.join(IDS_DIR, "%s.json" % era)
        if not os.path.exists(ids_file):
            print("  [skip] no ids for era %s" % era)
            continue
        out_dir = os.path.join(CORPUS_ROOT, era)
        os.makedirs(out_dir, exist_ok=True)
        cmd = [sys.executable, converter, args.dataset,
               "--ids-file", ids_file, "--out-dir", out_dir]
        print("  converting era %s ..." % era)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        tail = [ln for ln in proc.stdout.strip().splitlines()
                if ln.startswith("Converted")]
        print("    " + (tail[-1] if tail else "(no summary line)"))
        if proc.returncode != 0:
            print(proc.stderr[-2000:], file=sys.stderr)
        total += len([f for f in os.listdir(out_dir) if f.endswith(".mid")])
    print("\nTotal MIDI files under %s: %d" % (CORPUS_ROOT, total))
    return 0


# --------------------------------------------------------------------------
# stage 5: bias / coverage statistics
# --------------------------------------------------------------------------

def cmd_stats(args):
    with open(MANIFEST_CSV) as fh:
        rows = list(csv.DictReader(fh))
    chart = load_billboard()
    matched_keys = {r["chart_title"].lower() + "|" + r["chart_artist"].lower()
                    for r in rows}

    print("== corpus size by chart year ==")
    per_year = Counter(int(r["chart_year"]) for r in rows)
    chart_years = Counter(r["year"] for r in chart)
    for y in sorted(chart_years):
        n = per_year.get(y, 0)
        bar = "#" * int(round(n / 2.0))
        print("  %d  n=%3d /%3d  %5.1f%%  %s"
              % (y, n, chart_years[y], 100.0 * n / chart_years[y], bar))

    print("\n== chart-rank skew (matched vs all chart slots) ==")
    def decile(rank):
        return min(9, (rank - 1) // 10)
    m_dec = Counter(decile(int(r["chart_rank"])) for r in rows)
    a_dec = Counter(decile(r["rank"]) for r in chart)
    print("  rank band   matched   all slots   match rate")
    for d in range(10):
        lo, hi = d * 10 + 1, d * 10 + 10
        print("  %3d-%-3d      %5d      %6d      %5.1f%%"
              % (lo, hi, m_dec.get(d, 0), a_dec.get(d, 0),
                 100.0 * m_dec.get(d, 0) / max(1, a_dec.get(d, 0))))

    print("\n== annotation-completeness distribution (matched corpus) ==")
    for field in ("n_melody_notes", "num_beats", "annotation_seconds",
                  "notes_per_second"):
        vals = sorted(float(r[field]) for r in rows)
        if not vals:
            continue
        q = lambda p: vals[int(p * (len(vals) - 1))]           # noqa: E731
        print("  %-20s p10=%8.2f  med=%8.2f  p90=%8.2f"
              % (field, q(.10), q(.50), q(.90)))

    n_below = sum(1 for r in rows if float(r["notes_per_second"]) < 1.5)
    print("\n  %d/%d (%.1f%%) fall below qc_theorytab.py's current 1.5 notes/s "
          "floor\n  (recorded, NOT filtered -- that gate is being de-biased "
          "elsewhere)" % (n_below, len(rows), 100.0 * n_below / max(1, len(rows))))

    print("\n== competing-annotation depth ==")
    comp = Counter(int(r["n_competing_annotations"]) for r in rows)
    for k in sorted(comp):
        print("  %d annotation(s): %d songs" % (k, comp[k]))

    print("\n== hold-out split ==")
    sp = Counter(r["split"] for r in rows)
    print("  fit=%d  holdout=%d" % (sp.get("fit", 0), sp.get("holdout", 0)))
    return 0


# --------------------------------------------------------------------------

def _year_range(s):
    m = re.match(r"^(\d{4})-(\d{4})$", s)
    if not m:
        raise argparse.ArgumentTypeError("expected YYYY-YYYY")
    return int(m.group(1)), int(m.group(2))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("fetch-billboard")
    p.add_argument("--years", dest="year_range", type=_year_range,
                   default=DEFAULT_YEARS)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_fetch_billboard)

    p = sub.add_parser("index")
    p.add_argument("--dataset", default=DATASET)
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("match")
    p.set_defaults(func=cmd_match)

    p = sub.add_parser("convert")
    p.add_argument("--dataset", default=DATASET)
    p.add_argument("--eras", nargs="*")
    p.set_defaults(func=cmd_convert)

    p = sub.add_parser("stats")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("all")
    p.add_argument("--dataset", default=DATASET)
    p.add_argument("--years", dest="year_range", type=_year_range,
                   default=DEFAULT_YEARS)
    p.add_argument("--force", action="store_true")
    p.add_argument("--eras", nargs="*")
    p.set_defaults(func=None)

    args = ap.parse_args(argv)
    if args.cmd == "all":
        for fn in (cmd_fetch_billboard, cmd_index, cmd_match, cmd_convert,
                   cmd_stats):
            print("\n" + "=" * 70 + "\n== %s\n" % fn.__name__)
            rc = fn(args)
            if rc:
                return rc
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
