# SCHEMA.md — data representation

The canonical formats moving through this repo, and where they lose information.

> **Scope correction, stated up front.** The generic spec this document was
> requested from assumed a neural-token pipeline: "exact MIDI↔token mapping,
> vocabulary, special tokens". **This project has no token vocabulary and no
> neural model.** It is a symbolic pipeline: Theorytab JSON → MIDI → measured
> feature vectors, with an n-gram PPM model over musical viewpoints. Inventing a
> token vocabulary here would be documenting a system that does not exist. What
> follows is the schema that *is* real.

---

## The pipeline

```
Hooktheory Theorytab API (JSON, one tab per song SECTION)
  └─ scripts/fetch_theorytab.py     → data/theorytab_raw/*.json      [gitignored]
     └─ scripts/hookpad_to_midi.py  → data/validated_midis/*.mid
        └─ scripts/qc_theorytab.py  → data/qc_report.md  (HARD PASS set)
           └─ scripts/corpus_align.py → data/corpus_aligned.json
              ├─ scripts/derive_targets.py → scripts/targets.py     [GENERATED]
              ├─ scripts/ppm_surprisal.py  → data/ppm_model.json
              └─ scripts/build_chord_prior.py → data/chord_prior_2020s.json
```

Generation and measurement:

```
scripts/compose.py  ──▶ .mid  ──▶ scripts/hitmetrics.py ──▶ 34 metrics vs targets.py
scripts/search.py   ──▶ family of 12 candidates (beam over phrase slots)
scripts/validate_holdout.py ──▶ coverage / calibration vs 147 held-out songs
```

## 1. `data/theorytab_raw/*.json` — the source

Filename: `{artist}__{song}__{Section}__{sectionId}.json`, e.g.
`hozier__too-sweet__Verse__LAgQbbRZexy.json`. **Gitignored** (crawled, not
redistributable). One file = **one song section**, never a whole song.

## 2. `data/validated_midis/*.mid` — the corpus

**30 QC-validated songs, 109 labelled sections.** Melody + chords only.

**Sidecar:** `{stem}.mid.sections.json`, a JSON **list** of section objects:

```json
{
  "name": "Too Sweet",
  "file": "…/theorytab_raw/hozier__too-sweet__Verse__LAgQbbRZexy.json",
  "start_beat_global_s": 0.0,
  "end_beat_global_s": 32.821,
  "local_end_beat": 65,
  "n_melody_notes": 87,
  "tempo_bpm": 117
}
```

> ⚠️ **`file` holds an absolute path from the machine that built the corpus.**
> All 32 files carry `/Users/jonathanwright/Desktop/handoff/…`. Nothing reads it
> today, but it is a portability landmine — treat it as provenance metadata only,
> never resolve it.

Section labels are parsed by `SECTION_TYPE_RE` in `hitmetrics.py:743`:
`Verse | Pre-Chorus | Chorus | Bridge | Intro | Outro`, optionally numbered.

## 3. `data/corpus_aligned.json` — the aligned corpus

Top-level keys:

| Key | Type | Contents |
|---|---|---|
| `generator` | str | `scripts/corpus_align.py` |
| `source` | str | `data/theorytab_raw` (Hooktheory Theorytab public API JSON) |
| `qcSource` | str | `data/validated_midis/*.mid` stems = HARD PASS set of `data/qc_report.md` |
| `qcPassedSongs` | list | **22** song keys |
| `skippedFiles` | list | empty |
| `sections` | dict | **109** entries, keyed `{artist}__{song}__{Section}__{id}` |

Each section value carries `songKey`, `artist`, `songTitle`, `section`,
`sectionId`, `qcPassed`, and the musical arrays `keys` (`{beat, scale, tonic}`),
`meters` (`{beat, numBeats, beatUnit}`), `tempos` (`{beat, bpm}`), plus melody
and chord events.

> **The 30 / 22 distinction is load-bearing and easy to get wrong.**
> `data/validated_midis/` holds **30** songs. `qcPassedSongs` holds **22** — the
> HARD PASS subset. Bands in `targets.py` are derived from the 30-song corpus;
> `qcPassed` is a per-section flag and is `false` on plenty of the 109. Check
> which population a number refers to before quoting it.

`data/corpus_aligned_full.json` is the same shape over the large historical
corpus (**1,144 Billboard songs, 1958–2022**, from a local SheetSage research
release, CC BY-NC-SA 3.0) and adds a `splitPolicy` key. **Gitignored.** It feeds
the PPM grammar only — never the target bands. See `DATA_CARD.md`.

## 4. `scripts/targets.py` — GENERATED, do not edit by hand

```bash
python scripts/derive_targets.py          # regenerate
python scripts/derive_targets.py --check  # CI: regeneration must be a no-op
```

Four structures:

- **`METRIC_ROLE[metric]`** — `scored` (28) | `constraint` (2) | `reported` (4).
  Read this first. The invariant *role == "scored" iff the metric carries a
  `WEIGHTS` entry* is asserted in CI.
- **`TARGETS[metric] = (lo, hi)`** — bands for scored and constraint metrics.
  Constraint bands are degenerate on purpose: `pct_articulate_notes: (1, 1)`,
  `mono_overlap_share: (0, 0)`.
- **`REPORTED`** — the 4 metrics computed and printed but deliberately unscored,
  each with the reason the evidence cannot support a band.
- **`TARGET_META[metric]['prec']`** = mean(edge-CI width) / band width.
  **`< 0.50` usable · `0.50–1.0` weak · `≥ 1.00` decorative** — at that n the
  band cannot be resolved. **Read `prec` before trusting any band.**

All rationale, citations and judgement calls live in `derive_targets.py`, not in
the generated file. `targets.py` imports nothing so `hitmetrics.py` can import it
without a cycle.

## 5. `data/ppm_model.json` — the grammar

PPM n-gram model over musical viewpoints, used for surprisal / information
content. **The shipped model is trained on the 22-song set.** A full-corpus model
exists, is **+0.9 bits better as a predictor**, and is deliberately **not
shipped** — the full dump is 4.4% chromatic where the QC songs are clean, so it
generates messier melodies and breaks band membership (`DECISIONS.md` §13.21).

For generation, viewpoints must be **conditioned** on the known chord and
metrical tag — *not* marginalised over, as `marginal_sd_distribution()` does.
`combine_sd_distributions()` is the right entry point.

## 6. `data/chord_prior_2020s.json`

Unigram + bigram chord priors with add-k smoothing, plus a `diatonic_major` set,
built by `build_chord_prior.py` from Chordonomicon.

> ⚠️ **`scripts/build_chord_prior.py:288` writes to a hardcoded absolute path**
> (`/Users/jonathanwright/Desktop/handoff/data/chord_prior_2020s.json`). It will
> fail or write outside the repo on any other machine. Logged as **B-7**.

## 7. `app/hit-lab.html` — GENERATED

Built from `app/hit-lab.template.html` plus constants read out of `targets.py`
and `hitmetrics.py`. **Both files are committed**, and CI asserts a rebuild is a
no-op:

```bash
python scripts/build_app.py --no-install && git diff --exit-code -- app/hit-lab.html
```

Hand-editing the 13k-line generated file is a silent-drift bug: `tests/jsengine.py`
always reads the **template**, never the built file.

---

## Known lossy edges

1. **No drum data. No velocity data. Anywhere.** Theorytab transcribes melody and
   chords only, and structurally cannot carry more. Every drum and dynamics
   target in `targets.py` is literature/convention — see `LITERATURE_BANDS` in
   `derive_targets.py` for each citation and its honest weakness.
2. **Corpus durations are quantised**, so a generated line can be rhythmically
   "more correct" than any real performance (`DECISIONS.md` §13.12).
3. **One tab per section means no song ever repeats a section label** — 0 of 30.
   Form-level repetition cannot be learned from this corpus, only imposed.
4. **The 147-song holdout is single-section excerpts** scored against a corpus of
   full songs. Three metrics are excluded from coverage as length-confounded.
5. **Audio transcription was abandoned twice** (full-mix pitch tracking; Demucs +
   pYIN). Both produced melody "ranges" of 19–30 semitones that were tracking
   accompaniment and harmonics. Recoverable from git history only.
6. **Absolute build-machine paths are embedded** in 32 tracked `.sections.json`
   files (see §2).
