# Corpus expansion from the local SheetSage/Hooktheory dataset

**TL;DR.** The "n=22 corpus, blocked on hand-adding songs + live fetching"
framing was wrong. `data/sheetsage/Hooktheory.json` (26,175 crowd-sourced
Hooktheory annotations, already on disk) supports a **1,144-song Billboard-hit
corpus spanning 1958-2022**, built with the same sampling method
`reports/era_contrast.md` documents for its 141-song 2016-2020 set, applied
uniformly and recorded in a manifest. No scraping or live fetching was needed
to grow the corpus ~50x. **The 2023-2025 target era is NOT reachable from this
local dataset** — the dataset was released in 2022 and its crowd coverage of
2021 is already thin (11 songs) and 2022 near-empty (2 songs). Reaching
2023-2025 still requires the live Theorytab path.

Everything here is reproducible from local data in ~1 minute (Billboard
wikitext is cached on disk; see "Regenerating" below).

## Licence (propagates to every output listed here)

`Hooktheory.json` and all MIDI derived from it are **CC BY-NC-SA 3.0**:
non-commercial use only, share-alike, attribution required. Cite Donahue,
Thickstun & Liang, *"Melody transcription via generative pre-training,"* ISMIR
2022. **Do not redistribute the derived MIDI outside that licence.** Billboard
chart rankings are factual chart data sourced from Wikipedia year-end pages
(text CC BY-SA 4.0).

## The sampling frame (every rule stated; applied uniformly)

Built by `scripts/expand_corpus.py`. Each filter is a mechanical rule, not a
per-song judgement call.

| id | rule | effect on the 26,175-entry universe |
|----|------|-------------------------------------|
| F0 | universe = every entry in Hooktheory.json | 26,175 |
| F1 | require tags `AUDIO_AVAILABLE` + `MELODY` + `HARMONY` | 20,084 |
| F2 | reject `TEMPO_CHANGES` (per dataset card) | 19,955 |
| F3 | require `REFINED_ALIGNMENT` with usable beats[]/times[] | **16,266** |
| F4 | require ≥1 melody note and ≥1 harmony chord | 16,266 |
| F5 | require `num_beats` ≥ 16 (≈4 bars) — a completeness floor in **beats**, not a notes/sec density floor | 16,227 |
| F6 | artist+title must match a Billboard Year-End Hot 100 entry (1958-2022) under the normalisation rules below | 1,145 chart songs |
| F7 | where several annotations match one chart song, keep the one with the most melody notes (tie-break: most beats, then id); dedupe so one annotation is used once | **1,144 songs** |

**F3 reproduces the documented 16,266 exactly**, confirming the frame matches
the method `era_contrast.md` describes. My 2016-2020 bucket yields **147**
songs vs. the report's 141 — the small difference is from my explicit F5 span
floor and slightly more permissive artist normalisation; the two are the same
method, not a different one.

**Deliberately NOT applied: `qc_theorytab.py`'s gates.** Its 1.5 notes/s
density floor rejects ballads and half-time R&B as a class and its
section-name regex rejects rap, so gating on it would bake genre bias into the
frame. Instead, every field a downstream gate needs (melody-note count, beats,
seconds, notes/sec) is emitted as a manifest column so gates can be applied
*after* the frame, once that de-biasing work (in flight elsewhere) lands.
For reference, **110/1144 (9.6%)** of matched songs currently fall below the
1.5 notes/s floor — they are recorded, not dropped.

### Matching rules (F6), stated for audit

Both sides reduce to ASCII slugs (NFKD accent-strip, `&`→`and`, `$`→`s`,
lowercase, non-alphanumerics→`-`). Multiple variants per side are generated and
a match on any variant pair counts, with the fired rule recorded per row:

- **title variants:** full slug; parentheses/brackets removed; trailing
  `feat/ft/with X` removed; leading `the-` removed; punctuation-free compact
  form.
- **artist compatibility:** the Billboard artist string is split into credited
  acts on `featuring|feat|ft|with|&|and|,|x|vs`. A Hooktheory artist slug is
  compatible if, for any credited act, the non-stopword token sets are equal
  (`artist_exact`), or one is a subset of the other
  (`artist_billboard_subset` / `artist_hooktheory_subset`), or the
  punctuation-free forms are equal (`artist_compact`, catches `R.E.M.`↔`rem`,
  `OneRepublic`↔`one-republic`, `Jung Kook`↔`jungkook`). A non-empty
  non-stopword token intersection is required in every branch, so generic
  tokens alone can never match.
- **variant rejection:** a Hooktheory title carrying a
  remix/live/cover/acoustic/instrumental/karaoke/demo/mashup/sped-up/8-bit
  marker absent from the Billboard title is excluded (keep the original, drop
  covers/remixes).

Rule distribution over the 1,144 matches: `artist_exact` 1049, `billboard_
subset` 66 (feature bundled into HT slug), `hooktheory_subset` 18 (HT names
lead act of a duo), `compact` 10, `union_subset` 1. The looser rules were spot-
audited — all are correct (`Ben E. King`↔`ben-e-king`, `Hall & Oates`↔`hall-
and-oates`, `M.I.A.`↔`mia`, etc.).

## Corpus size, segregated by era

Eras are kept in separate directories/manifest buckets — **not merged** — so
eras can be compared and a validation set held out. The hold-out flag is a
deterministic SHA1(song_key)%100 < 20 split (stable across re-runs, ~20%).

| era | n | fit | holdout | MIDI dir |
|-----|---|-----|---------|----------|
| 1958_1969 | 82 | 63 | 19 | `data/sheetsage/corpus/1958_1969/` |
| 1970_1979 | 117 | 86 | 31 | `data/sheetsage/corpus/1970_1979/` |
| 1980_1989 | 160 | 133 | 27 | `data/sheetsage/corpus/1980_1989/` |
| 1990_1999 | 128 | 100 | 28 | `data/sheetsage/corpus/1990_1999/` |
| 2000_2009 | 221 | 179 | 42 | `data/sheetsage/corpus/2000_2009/` |
| 2010_2015 | 276 | 230 | 46 | `data/sheetsage/corpus/2010_2015/` |
| 2016_2020 | 147 | 117 | 30 | `data/sheetsage/corpus/2016_2020/` |
| 2021_2022 | 13 | 10 | 3 | `data/sheetsage/corpus/2021_2022/` |
| **total** | **1144** | **918** | **226** | |

The old 2016-2020 set (`data/sheetsage/midis_2016_2020/`, n=141) is left in
place untouched; this run regenerates an equivalent 2016-2020 bucket (n=147)
alongside seven other eras.

## Match rate and what it implies

**1,144 / 6,138 distinct Billboard year-end songs matched = 18.7%.** That rate
is the coverage of the Hooktheory crowd, *conditioned on being a chart hit* —
i.e. of songs that were real hits, hobbyists have transcribed a usable melody+
harmony annotation for about one in five. The rate is not uniform; its shape
is the dataset's bias fingerprint.

## Known biases (quantified)

**1. Chart-rank skew — hobbyists transcribe famous songs.** Match rate falls
monotonically with year-end rank:

| rank band | matched | slots | match rate |
|-----------|---------|-------|-----------|
| 1-10 | 233 | 644 | 36.2% |
| 11-20 | 166 | 643 | 25.8% |
| 21-30 | 145 | 646 | 22.4% |
| 31-40 | 143 | 649 | 22.0% |
| 41-50 | 94 | 649 | 14.5% |
| 51-60 | 89 | 640 | 13.9% |
| 61-70 | 65 | 637 | 10.2% |
| 71-80 | 79 | 637 | 12.4% |
| 81-90 | 66 | 640 | 10.3% |
| 91-100 | 64 | 637 | 10.0% |

A #1-10 hit is ~3.6x more likely to be in the corpus than a #91-100 hit. Any
metric target learned from this corpus is weighted toward the *biggest* hits of
each year, which is arguably desirable for a "hit-song" target but should be
stated, not assumed.

**2. Temporal skew — coverage peaks 2011-2016, then collapses.** Per-year match
rate rises from ~5-15% in the 1960s-90s to a plateau of **40-58% across
2011-2016** (2013 peaks at 57.6%), then declines sharply: 2020 = 17%, 2021 =
11%, 2022 = 2%. This is a dataset-vintage artifact — Hooktheory contributors
had years to transcribe 2010s hits before the 2022 dataset snapshot, but the
crowd had barely started on 2021-2022 when the data was frozen. **This is the
core reason 2023-2025 is unreachable here** (see below).

**3. Annotation-fragment bias (inherited, unchanged).** Matched annotations
have a median of 52 melody notes over 36 beats / ~22.5 real seconds — these are
verse-or-chorus fragments, not full songs, exactly as `era_contrast.md`
caveat 2 warns. Duration-anchored metrics (`duration_s`,
`time_to_first_hook_s`, `hook_occurrences`) remain unreliable for this corpus;
melody-shape, rhythm-density, and harmony metrics are the trustworthy ones.

**4. `tempo_bpm` is meaningless (inherited).** `sheetsage_to_midi.py` writes a
flat 120 bpm and encodes real timing only via note onset seconds, so every file
reports 120 bpm regardless of true tempo. Ignore `tempo_bpm` for this corpus.

**5. Genre skew is present but NOT filtered in.** Because F5 gates on beats not
density, sparse styles survive the frame (the 9.6% below the 1.5 notes/s floor
are retained). Residual genre skew is therefore the crowd's *transcription*
preference, not an artifact of my gates — Theorytab historically skews toward
melodic pop/rock/EDM over rap and sparse R&B.

## Is 2023-2025 reachable from local data? No.

Direct probes of the dataset for known 2021-2025 hits confirm the cliff:
`the-kid-laroi/stay`, `glass-animals/heat-waves`, `harry-styles/as-it-was`,
`steve-lacy/bad-habit`, `taylor-swift/anti-hero`, `miley-cyrus/flowers`,
`sza/kill-bill`, `olivia-rodrigo/vampire` are **all absent**. The dataset holds
13 songs for 2021-2022 combined and **zero for 2023-2025**. The project's
target Gen Z era cannot be built from `Hooktheory.json`; it still requires the
live `fetch_theorytab.py`/`hookpad_to_midi.py` path (which is what the existing
n=22 `data/corpus_songlist.csv` already uses for 2023-2025). The value of this
local corpus is a large, rigorously-sampled **historical baseline** (1958-2022,
n=1144) to contrast the small live 2023-2025 set against — not a replacement
for it.

## Files produced

Manifests / frame (tracked, plain text, ~1.4 MB total):
- `data/corpus_songlist_sheetsage.csv` — **the manifest**: 1 row per corpus
  song with entry id, chart year/rank, era, fit/holdout split, match rule,
  filters passed, include reason, competing-annotation ids, completeness
  fields, and the target MIDI path. (1144 rows, 552 KB)
- `data/corpus_songlist_sheetsage_rejects.csv` — every unmatched Billboard slot
  with its exclusion reason (4990 rows, 544 KB).
- `data/billboard_yearend_hot100.csv` — parsed Billboard year-end Hot 100,
  1958-2022, 6422 slots (264 KB).

Derived / regenerable (under `data/sheetsage/`, which is **gitignored** — will
not bloat the repo):
- `data/sheetsage/corpus/<era>/*.mid` — 1144 MIDI files, **4.5 MB total**.
- `data/sheetsage/corpus_ids/<era>.json` — per-era id lists (converter input).
- `data/sheetsage/hooktheory_index.json` — cached dataset index post F1-F5
  (6.9 MB).
- `data/sheetsage/billboard_cache/<year>.wikitext` — cached Wikipedia wikitext
  (820 KB), so re-runs need no network.

Code:
- `scripts/expand_corpus.py` — the pipeline (`fetch-billboard`, `index`,
  `match`, `convert`, `stats`, or `all`). Does **not** modify
  `sheetsage_to_midi.py`; invokes it as a subprocess.
- `tests/test_expand_corpus.py` — 41 unit tests (slug/variant normalisation,
  artist rules, both Billboard row layouts, the F1-F5 funnel, matching +
  dedupe, era + hold-out). All pass.

## Regenerating (cheap, deterministic, offline after first fetch)

```
.venv/bin/python scripts/expand_corpus.py all
```

`fetch-billboard` reuses the on-disk wikitext cache, so a full rebuild is
network-free and ~1 minute. **Re-run after the two coordinated fixes land**:
(a) the `syncopation_index` sheetsage-vs-hookpad MIDI anomaly, and (b) the
`qc_theorytab.py` gate de-biasing — this corpus will inherit (a), and the
manifest deliberately keeps the raw completeness fields so (b) can be applied
downstream without re-running the frame.

## Test status

`.venv/bin/python -m pytest tests/ -q` → **190 passed, 1 xfailed, 1 failed**.
The single failure is `test_app_parity_js.py::test_syncopation_halfgrid_parity`
— a pre-existing `XPASS(strict)` for the exact Python-round-half-to-even vs
JS-round-half-up syncopation bug the coordination notes flag as under active
investigation by another agent. It is in a file this task does not own, fails
identically in isolation, and is independent of `expand_corpus.py` (which
touches none of that code path). All 41 new tests pass.
