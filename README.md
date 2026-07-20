# Gen Z Hit-Song Quantification — Project Handoff

## What this project is
Quantify what makes music maximally attractive to Gen Z listeners — **strictly
melody, rhythm, and harmony; strictly quantitative** (no qualitative/lyrical/
production analysis) — then **compose original material to those specs** and
score it. Everything reduces to one principle discovered early and validated
repeatedly:

> **reward = predictability × one calibrated deviation.**
> Common melodic contour + one rare interval. On-grid rhythmic backbone +
> medium syncopation. Familiar chorus loop + one surprising verse chord.
> Fast payoff + dense hook recurrence. Each musical layer sits near the peak
> of an inverted-U, and only one layer "surprises" at a time.

## Current state (as of handoff)
- **Measurement framework: DONE and validated.** `hitmetrics.py` scores any MIDI
  on 15–18 metrics across melody/rhythm/harmony/structure.
- **Composition: DONE.** `compose_v4.py` generates originals and iterates to
  composite >= 0.95. Canonical output = `track_v3.mid` (scores in-range on all
  literature targets).
- **Interactive app: DONE.** `app/hit-lab.jsx` — a React artifact that ports the
  full scoring + generation loop to client-side JS, with piano roll, live
  scorecard, Web Audio playback, and candidate families.
- **Corpus calibration: REJECTED — do not use.** Two rounds of transcription
  (auto-transcription of full mixes; then Demucs+pYIN) both produced
  contaminated melody data. **All corpus-derived numbers have been purged.**
  Current targets in `targets_v4.py` are literature/metadata-only.

## The one open problem
Getting **clean vocal-topline MIDI transcriptions** of 30–40 current hits, all
digital (no manual transcription). Both prior methods failed QC. Until this is
solved, the six **melody-shape** metrics (contour, interval size, repetition,
leap count, arch, range) rest entirely on published research and have never
been calibrated to the 2023–2025 era. Everything else (tempo, duration,
structure) is literature + public-metadata grounded and in good shape.

## Trust tiers for the current targets (targets_v4.py)
- **Solid:** tempo (99–122), duration (150–220) — confirmed by 3 independent
  public-metadata sources.
- **Literature-only, untested for this era:** all melody-shape metrics,
  syncopation, chord surprise, chord vocabulary. Defensible but unvalidated.
- **Never trust the old corpus.** If you find corpus-derived values anywhere,
  they are stale — `targets_v4.py` is the source of truth.

---

## Files

### scripts/
- **hitmetrics.py** — core scorer. `python hitmetrics.py song.mid [--json out]`.
  Computes all metrics, scores vs `TARGETS` dict at top of file, prints report.
  Melody-track auto-detection, Krumhansl key finding, LHL syncopation,
  chord-surprise in bits, n-gram hook detection.
- **corpus_stats.py** — batch analysis + target recalibration. Two modes:
  `--midi-dir DIR` (full recalibration from MIDIs) or `--csv FILE` (partial,
  from tempo/duration/mode metadata). Emits a new TARGETS dict at [p20,p80].
- **compose_v4.py** — parametric composer. Builds an arrangement to spec
  (cold-open hook, verse/pre/chorus/bridge, I–V–vi–IV chorus, surprise verse
  chord, medium syncopation), scores it, prints per-metric pass/fail.
- **extract_pipeline.py** — the all-digital extraction attempt (Demucs +
  librosa pYIN + QC gates). Works but was too slow / low-yield on real songs.
  Kept for reference and as a base to improve. See "Next steps."
- **targets_v4.py** — CURRENT canonical targets (corpus purged). Use this.
- **targets_v2.py / targets_v3.py** — historical, corpus-contaminated. Kept only
  to show what was rejected and why (provenance comments inside). DO NOT load.

### data/
- **track_v3.mid** — canonical composition, passes all literature targets.
- **track_v4.mid** — variant with corpus-tuned syncopation (now out-of-spec
  under purged targets; kept for comparison).
- **test_song.mid** — synthetic validation track for the scorer.
- **full40_clean.json** — output of the rejected corpus run. Evidence of the
  contamination (melody ranges of 19–30 semitones). Reference only.
- **seed_corpus_metadata.csv** — factual tempo/duration/mode for ~24 hits from
  public databases. This data is CLEAN (it's metadata, not transcription) and
  fed the "solid" tempo/duration targets. Extend it freely.

### app/
- **hit-lab.jsx** — React artifact. Self-contained; paste into a Claude artifact
  or any React environment. `TARGETS` object at top mirrors targets_v4.py — edit
  there to recalibrate the whole tool. Only one song plays at a time.

---

## How to pick up the work

### If continuing composition / analysis:
```
python scripts/hitmetrics.py data/track_v3.mid          # see canonical score
python scripts/compose_v4.py                            # generate a new one
```
Dependencies: `pip install pretty_midi mido numpy --break-system-packages`

### If solving the transcription problem (the real blocker):
The binding constraint is speed + quality of vocal→MIDI. Prior findings:
- Full-mix transcription → melody polluted by instruments. Rejected.
- Demucs (htdemucs) + pYIN → only 3/40 passed QC; Demucs too slow (60–140s/song,
  fought command timeouts).
Recommended next attempt (untested, designed but not yet run):
- **audio-separator** (UVR MDX-Net ONNX, CPU-fast) OR **spleeter** for vocal
  isolation → **Spotify basic-pitch** for note extraction. Target <=60s/song.
- **Pin Python 3.10/3.11** — basic-pitch and several separators fail to build on
  3.12 (verified failure in the sandbox).
- Keep the **QC gates** from extract_pipeline.py, fail closed: melody range
  <=19 st; 1.5–3.5 notes/sec; >=55% stepwise; >=60 notes; two tempo estimators
  agreeing within 8% octave-folded.
- **Verify by ear**: print the first 20 recovered chorus notes and compare to
  the real melody. Gate metrics can pass on confidently-wrong notes — a
  ground-truth spot check is the only real safeguard. Both prior corpora died
  from skipping this.

### When clean transcriptions finally exist:
```
python scripts/corpus_stats.py --midi-dir ./validated_midis --out targets_v5.py
```
Then diff targets_v5.py against targets_v4.py — especially the six melody-shape
metrics, which get real calibration for the first time. Update the `TARGETS`
object in app/hit-lab.jsx to match. Then regenerate the candidate family.

## Guardrails / lessons learned
1. **Validate transcriptions before trusting them.** Every metric a corpus
   changed, verify it changed for a real reason, not a transcription artifact.
2. **Never widen a target to make a composition pass** — fix the composition.
3. **Every number carries provenance:** corpus / literature / metadata /
   assumption. Label it.
4. **A small validated corpus beats a large contaminated one.** 15 QC-passing
   songs > 40 that don't.
5. Melody-shape is the scientifically central layer AND the hardest to
   transcribe cleanly. That tension is the whole project's critical path.

## Where the vision goes next (beyond transcription)
Once targets are corpus-calibrated: generate a 12–18 member candidate family
across tempo/hook/harmony space, produce the top 3–4 into rough demos, then
validate against **real attention data** — 15-second hook-clip retention / skip
rates as paid social or organic posts. That replaces chart-proxy calibration
with the actual dependent variable (attention), which is the strongest data
the project could possibly use.
