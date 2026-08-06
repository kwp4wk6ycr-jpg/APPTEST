# DATA_CARD.md — corpus provenance

Where the data came from, what it does and does not contain, and which numbers
are allowed to be derived from which population.

> **Read `GLOSSARY.md` § "Corpus populations" alongside this.** Four different
> song counts circulate in this project — **30, 22, 147, 1,144, 13,994** — and
> quoting one for another is a recurring error. This file is the authority on
> which is which.

---

## Corpus A — the QC corpus (bands come from here, and only here)

| | |
|---|---|
| **Source** | Hooktheory **Theorytab** public API — crowd-authored melody+chord transcriptions |
| **Unit** | one tab per song **section**, never a whole song |
| **Size** | **30 songs / 109 labelled sections** |
| **HARD PASS subset** | **22 songs** (`qcPassedSongs`) — the shipped PPM model's training set |
| **Era** | current pop (2023–2025 chart material) |
| **On disk** | `data/validated_midis/*.mid` + `.mid.sections.json` sidecars (**committed**); `data/theorytab_raw/` (**gitignored**) |
| **Aligned form** | `data/corpus_aligned.json` |
| **Licence** | crowd-sourced Hooktheory content; raw JSON not redistributed |

**Pipeline:** `fetch_theorytab.py` → `hookpad_to_midi.py` → `qc_theorytab.py`
(→ `data/qc_report.md`) → `corpus_align.py` → `derive_targets.py`.

**Why this source at all:** two attempts at audio transcription were abandoned —
full-mix pitch tracking, then Demucs source separation + pYIN monophonic F0.
Both produced contaminated melody data, with "ranges" of 19–30 semitones that
were tracking accompaniment and harmonics rather than the vocal. Theorytab
sidesteps transcription entirely.

### What it structurally cannot contain

- **No drum data. No velocity/dynamics data.** Not "missing" — impossible in this
  format. Every drum and dynamics target in `targets.py` is
  **literature/convention, not corpus-derived** (see `LITERATURE_BANDS` in
  `derive_targets.py` for each citation and its stated weakness). That is
  **12 of 34 metrics with no corpus grounding at all.**
- **No section repetition.** 0 of 30 songs repeats a section label, because
  Theorytab publishes one tab per distinct section. Form-level repetition can be
  imposed but cannot be learned here.

### QC gates

`qc_theorytab.py`. One gate worth knowing: the original hard-rejected anything
outside **1.5–5.0 notes/second** — a constant with no provenance that rejected
**ballads as a class**. That was a genre filter wearing a quality-gate costume,
and it was removed.

### Verification status

**6 of 30 songs have been listened to.** The six lowest-confidence
transcriptions came back *"pretty right, no obvious systematic transcription
errors"* — which retires the worst version of the risk without retiring the risk:
one listener, one pass, one section per song, not a note-level audit. **24 songs
remain unheard**, and a regression test pins `UNVERIFIED BY EAR` in
`data/qc_report.md` because it is still true.

> **Every automated QC gate cross-checks Hooktheory's published stats against a
> transcription derived from the same crowd source.** Agreement there is *not*
> independent evidence about the recording. `qc_theorytab.py:809-816` says so itself.

---

## Corpus B — the holdout (coverage is measured here)

| | |
|---|---|
| **Size** | **147 songs**, 2016–2020 |
| **Role** | out-of-sample validation. **No band in `targets.py` was derived from it.** |
| **On disk** | `data/sheetsage/midis_2016_2020` (**gitignored**); scores committed as `reports/holdout_2016_2020_persong.json` |
| **Coverage** | **58%** against a nominal **60%**, calibration error **12 points**, over 13 corpus-grounded metrics = **55% of scored weight** |

```bash
python scripts/validate_holdout.py --headline
```

**Caveats that must travel with the number:**
- It covers **55% of the weight, not all of it** — the 12 drum/dynamics metrics
  have no corpus data, and 3 more are excluded as length-confounded (single-section
  excerpts scored against a corpus of full songs).
- Worst-calibrated band: **`tempo_bpm` at 27%** — `(99, 122)` contains barely a
  quarter of real 2016–2020 chart songs. A finding about the band, not the songs.
- The aggregate alone is a weak guard: mutation-checked, **breaking one band
  entirely moves mean coverage only 0.577 → 0.541.** A test pins that `tempo_bpm`
  is the *only* band more than 25 points off nominal.
- It was once **226 songs** in the docs. It has always been 147.
- The stored scoring was once **stale** — scored by a `hitmetrics` predating five
  metrics, so validation silently summarised 9 metrics and called it a headline.
  Re-scored and committed so the number reproduces from a clean clone.

---

## Corpus C — the historical corpus (grammar only, never bands)

| | |
|---|---|
| **Source** | local **SheetSage** research release |
| **Licence** | **CC BY-NC-SA 3.0** — non-commercial, share-alike |
| **Full dump** | **13,994 songs / 23,833 sections / 1,214,348 notes** (`data/corpus_aligned_full.json`, **gitignored**) |
| **Billboard-matched subset** | **1,144 songs, 1958–2022**, 80/20 fit/holdout (`data/corpus_songlist_sheetsage.csv`) |
| **Splits** | SheetSage's own TRAIN/TEST/VALID respected as shipped: **19,348 / 2,518 / 1,967** sections |
| **Split level** | **song-level** (`songKey` = `artist__song`) — a section-level split would leak |
| **Skipped** | 2,342 entries; 221 sections without harmony |

> ⚠️ **These are two different populations and the docs conflate them.**
> `DECISIONS.md` §1 describes "1,144 Billboard songs"; `corpus_aligned_full.json`
> holds 13,994. The first is the Billboard-matched subset, the second the full
> dump. Logged as a gap.

**Rejections are clean:** its 4,989 rejects are **100% "no annotation found"**,
not quality failures — so rejection is uncorrelated with the metrics being
measured. But **match rate falls with chart rank** (36% at #1–10 vs 10% at
#91–100), so the matched subset skews toward bigger hits.

### The standing rule, and why

**Corpus C feeds the PPM grammar only. It never feeds a target band.** It is
1958–2022, not Gen-Z-current; pooling it with Hooktheory would need an explicit
lower evidence tier, not silent merging. This is an open judgment call in
`ROADMAP.md`.

**And it is measurably dirtier: 53,642 / 1,214,348 notes = 4.42% chromatic**,
where the 30 QC songs are clean. This is exactly why the full-corpus PPM model —
**+0.9 bits better as a predictor** — is deliberately **not shipped**: it
generates messier melodies (pitch-class count 8–10 vs the corpus's 6, wider
range) and breaks band membership. Lower IC on a crowd-sourced dump is a
*different objective* than matching clean pop. (`DECISIONS.md` §13.21)

---

## Reproducibility — honest status

| Requirement | Status |
|---|---|
| One `prepare_data.py` entry point | ❌ **No.** The pipeline is 5 scripts run by hand. |
| Pinned dataset revision/hash | ❌ **No.** `fetch_theorytab.py` crawls a live API; nothing pins a revision. Re-running it today could return different transcriptions — they are crowd-edited. `data/fetch_manifest.csv` records what *was* fetched. |
| Parquet via pyarrow | ❌ **No**, and it is not needed — the corpus is 30 MIDIs and a 109-entry JSON. `pyarrow`/`datasets` are in `requirements.txt` for the one-off `build_chord_prior.py` only. |
| Seeds recorded | ⚠️ **Partial.** Generation takes `--seed` (CI uses `--seed 0`) and is reproducible. Corpus *construction* has no seed record. |
| Regeneration is checked | ✅ **Yes**, for the derived artifacts: `derive_targets.py --check` and `build_app.py` rebuild-is-a-no-op both run in CI. |

**The honest summary:** derived artifacts are reproducible from the committed
corpus; **the corpus itself is not reproducible from its source**, because the
source is a live crowd-edited API with no pinned revision. The mitigation is that
`data/validated_midis/` is **committed**, so the corpus is preserved as data even
though it could not be rebuilt identically.

---

## Gaps

1. **No pinned upstream revision** for Theorytab (above) — the largest
   reproducibility hole.
2. **1,144 vs 13,994** conflated in `DECISIONS.md` §1.
3. **32 tracked `.sections.json` files embed absolute build-machine paths**
   (`/Users/jonathanwright/Desktop/handoff/…`) in their `file` field.
4. **CC BY-NC-SA 3.0 on Corpus C is share-alike and non-commercial.** If anything
   derived from it is ever published, that licence has to be honoured. Nothing in
   the repo currently tracks which artifacts are downstream of Corpus C.
