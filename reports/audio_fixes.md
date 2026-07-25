# Audio-engineering fixes: compose_v8 → compose_v9

**Bottom line: the composite went DOWN, from 1.000 to 0.960, and the audio got
substantially better.** That is the correct outcome. compose_v8.py's perfect
1.000 was hiding five defects that no metric in the 27-metric suite could see.
Four of them I fixed without moving a single metric; the fifth (chorus
recurrence) moved exactly one metric, `arch_score`, and it moved it *out* of
its target band precisely *because* the fix worked. Details below.

Scored with `.venv/bin/python scripts/hitmetrics.py data/track_v9.mid --targets targets_v8`.

---

## The five defects

### Defect 1 — 17% of melody notes were 22-millisecond clicks

**Before:** 67 of 392 melody notes in `data/track_v8.mid` had duration
0.0227s — inaudible. **After:** 0 notes under 50ms; minimum duration 0.2576s.

Mechanism, confirmed: every composer emitted a fixed `st + 0.30` note length.
At 108 BPM an eighth note is 0.278s, so on a **same-pitch retrigger** the first
note's note-off at `t+0.30` landed *after* the second note-on at `t+0.278` and
killed it. 63 of the 67 short notes (94%) were preceded by an overlapping
same-pitch note.

Fixed **in place** across the historical versions, since it is a plain bug:

| file | line |
|---|---|
| `scripts/compose_v4.py` | 102 |
| `scripts/compose_v5.py` | 131 |
| `scripts/compose_v6.py` | 156 |
| `scripts/compose_v7.py` | 186 |
| `scripts/compose_v8.py` | 235 |

plus `_clamp_same_pitch_retriggers()` in `scripts/compose_v9.py:307`. Each note's
end is clamped to just before the next onset of the *same pitch*, with a 20ms
release gap. Different-pitch legato overlap is deliberately left alone.

> **The finding that matters:** rebuilding `compose_v8.py` with this fix and
> rescoring gives a composite of **exactly 1.000, unchanged**. Repairing 17% of
> the melody moved *no metric at all*. `melody_metrics()` reduces to
> monophony by **onset**, and durations only reach the scorer through
> `detect_key()`'s duration-weighted histogram. The suite is structurally
> blind to note length.

I did **not** regenerate `data/track_v4..v8.mid` — those remain each version's
documented artifact (repo convention, and they are outside my ownership). They
are therefore now one bug-fix ahead of their scripts; regenerating them changes
no score but should be a deliberate decision.

### Defect 2 — every chord voiced D2–D3 with thirds at the bottom

**Before:** first chords `[40,43,48] [38,43,47] [40,45,48] [41,46,50]` — E2-G2-C3,
a minor third at ~82 Hz. Mean chord pitch **44.1**, bass mean **39.9**, and
**64 of 80** voicings sat below the low-interval limit for their own interval.
**After:** `[52,55,60] [50,55,59] [52,57,60] [50,53,58]` — mean chord pitch
**53.5**, bass mean **49.2**, **3 of 92** voicings below limit (and those only
marginally, from a soft penalty).

Two root causes in `scripts/voice_leading.py`, both fixed:

1. **No register attractor.** `W_REGISTER` only fires *outside*
   `BASS_LO=36 .. UPPER_HI=84` — a four-octave dead zone. Inside it the DP
   objective was pure movement minimisation, which is **octave-invariant**:
   transposing the whole progression down an octave costs exactly the same. So
   the DP sank it, for free, even though the input chords were written at C4.
   Added `REGISTER_CENTER = 60` / `W_REGISTER_CENTER = 0.6` (cost term 7b,
   `voice_leading.py:375`) plus a soft `CHORD_BASS_FLOOR = 48` (term 7c).
   Deliberately weighted *below* `W_MOVEMENT` so smooth voice leading still
   wins locally, but it accumulates so a whole progression can't drift off
   centre for free.
2. **Off-by-one at the low-interval limit.** `LOW_INTERVAL_LIMIT_MIDI = 40` was
   tested with a strict `<`, so a bass at exactly 40 escaped the penalty
   entirely; and one flat threshold for all interval sizes is far too
   permissive. Replaced with the interval-size-indexed `LOW_INTERVAL_LIMITS`
   table (Adler's low-interval-limit chart), penalised **linearly in semitones
   below the limit** — so the boundary is continuous and there is no `<`/`<=`
   cliff left to get wrong.

Voice-leading quality was *not* sacrificed. On `tests/test_voice_leading.py`'s
own yardstick, versus flat root-position chords:

| | mean movement | common-tone retention |
|---|---|---|
| root-position baseline | 2.93 | 66.67% |
| after the fix | **1.71** | **100.00%** |

Harmony identity is still preserved by construction — `tests/test_voice_leading.py`
reports `mean_chord_surprise`, `n_unique_chords`, `chromatic_chord_share`, the
roman-numeral sequence and the **full metrics dict** all byte-identical before
and after re-voicing.

### Defect 3 — there was no bass instrument

**Before:** melody + chords + drums. The lowest chord tone was doing the bass's
job, which is *why* the DP sank the voicing.
**After:** a real `bass` track, 206 notes, range MIDI 33–48, mean 39.7.

`_add_bass()` (`compose_v9.py:265`) plays chord roots locked to the two kicks
(downbeat and the and-of-3), an octave reinforcement, and a walking approach
tone into each chord change.

One subtlety worth recording: `hitmetrics.chord_metrics()` weights the pitch
classes of any track named `bass` alongside `chords`. My first version used a
**chromatic** approach tone, and a 0.12s chromatic E under a G–B–D bar
*completed an Em7 template* and relabelled the chord `V` → `iii`, inflating
`n_unique_chords` to 7. The fix is musical rather than a fudge: draw the
approach tone from the **current chord's own tones** (standard walking-bass
practice — you walk through the harmony you are still on). That cannot
introduce a pitch class the chord doesn't already contain. Verified:
`test_bass_lands_on_chord_roots_on_downbeats` shows **206/206** bass notes are
chord tones.

### Defect 4 — the drums were a metronome

| | before (v8) | after (v9) |
|---|---|---|
| distinct drum sounds | 3 (36/38/42) | **11** (kick, snare, closed+open hat, crash, 6 toms) |
| distinct velocities | 4 | **68** |
| velocity range | 64–102 | **34–122** |
| hi-hat velocities | **1** (constant 64 for all 640 hits) | **30** |
| fills / crashes / ghosts | none | tom fills into all 11 section changes, crash on every section entry, ghost snares |

`_add_drums()` (`compose_v9.py:188`) adds metrical velocity accents, ghost
snares, open hi-hats on the and-of-4, a crash on each section entry, a
descending 16th-note tom fill across the back half of every section's last bar,
and deterministic seeded humanisation (±6ms hats, ±10ms kick/snare, ±6 velocity).

**Two honest tradeoffs, both reported rather than reverted:**

- `hihat_regularity` fell **1.00 → 0.98**. That rigidity *was* the defect. It
  stays comfortably inside its 0.85–1.0 band, so it costs nothing — but note
  the metric is nearly **insensitive** to humanisation: at 108 BPM the median
  8th interval is 0.278s and the metric's tolerance is ~0.042s, so ±6ms of
  jitter is ~5σ inside it. **This metric cannot distinguish a metronome from a
  humanised groove.** Only a gross subdivision change moves it. It scored a
  perfect 1.00 on a dead-rigid part, which is exactly backwards.
- `snare_backbeat_score` fell **1.00 → 0.94** (still in band). Ghost notes are
  genuine snare hits placed off the backbeat, and the metric counts *every*
  snare onset regardless of velocity, so any ghost note is penalised. I kept
  ghosts sparse (every 8th bar) to stay in band, and voiced the **fills on
  toms** — which is both what a real drummer does and what avoids diluting the
  metric. **Recommended change to `hitmetrics.py` (not mine to edit):
  `snare_backbeat_score` should weight snare onsets by velocity**, so a ghost
  at velocity 34 doesn't count the same as a backbeat at 108. As written, the
  metric actively penalises idiomatic drumming.

### Defect 5 — choruses didn't repeat

**Before:** sections named Chorus appeared 5× but `HOOK_A`/`HOOK_B`/`HOOK_C`
were three different melodies. **After:** one `CHORUS_HOOK` used by every
chorus, with variation confined to the final chorus's tail.

Chorus-to-chorus note-set similarity (identical measurement method on both files):

| pair | v8 Jaccard | v9 Jaccard |
|---|---|---|
| chorus_open vs chorus1 | 0.66 | **0.96** |
| chorus_open vs chorus2 | 0.54 | **0.96** |
| chorus_open vs chorus3 | 0.65 | **0.93** |
| chorus_open vs chorus_out | 0.54 | **0.83** (tail varies by design) |

(The residual 2 notes at 0.96 are float section-boundary artifacts of the
measurement, not melodic differences — `chorus1`'s note set is a strict subset
of `chorus_open`'s. The phrase arrays are identical by construction.)

`CHORUS_HOOK_OUT` shares its first 8 notes byte-identically with `CHORUS_HOOK`
and varies only the last 3 — an end-of-song ad-lib lift, which is the one place
real pop varies a repeated chorus.

**Harmonic acceleration** was also added: v8 was exactly 1 chord/bar for all 80
bars. `_bar_chords()` (`compose_v9.py:320`) splits each section's final bar into
two half-bar chords, landing a cadential dominant into the next section (the
last section resolves home to I). This required emitting a `.chords.json`
sidecar so `hitmetrics.load_chord_ground_truth()` segments on true chord
timing — without it the default one-chord-per-downbeat window blends the two
half-bar chords and mis-labels the cadence (observed: spurious minor `v` and
`iii`, `n_unique_chords` inflated to 8). The sidecar supplies **timing only**;
root and quality are still re-derived by hitmetrics from rendered pitch content,
so it cannot fake the harmony.

---

## Metric deltas, v8 → v9

Only **one** score changed:

| metric | v8 | v9 | score v8 | score v9 |
|---|---|---|---|---|
| `arch_score` | 0.04 | **0.57** | 1.00 | **0.00** |
| `snare_backbeat_score` | 1.00 | 0.94 | 1.00 | 1.00 |
| `hihat_regularity` | 1.00 | 0.98 | 1.00 | 1.00 |
| *(all other 24 metrics)* | — | — | 1.00 | 1.00 |
| **composite** | **1.000** | **0.960** | | |

### Why I did not "fix" `arch_score`

`arch_score` (target −0.06 to 0.18) measures how often phrases rise then fall.
The entire 0.04 → 0.57 move is a **direct consequence of fixing Defect 5**:

| | phrases scored +1 (arch) | 0 (neutral) | −1 (valley) |
|---|---|---|---|
| v8 | 4 | **21** | 3 |
| v9 | **19** | 6 | 3 |

In v8, 21 of 28 phrases scored *neutral* because three different chorus
melodies had halves that cancelled out. v8 landed dead-centre in the target band
**because the choruses didn't repeat.** In v9 the one recurrent, arch-shaped
chorus hook occupies every chorus, so 19 of 28 phrases are genuine arches.

Getting `arch_score` back in band would mean de-arching the hook or
reintroducing three different chorus melodies — i.e. undoing the fix to chase
the number. That is exactly the circular hand-tuning that produced these defects,
so I left it. Note also that `MEMORY.md` already records that these n=22
Hooktheory bands are 2–3× too narrow versus 141 real Billboard hits; an
arch-shaped pop chorus scoring 0 is more likely a target-calibration problem
than a melody problem.

---

## Verification

- `.venv/bin/python -m pytest tests/ -q` → **304 passed, 1 skipped, 1 xfailed**
  (no regressions; includes 14 new `tests/test_compose_v9.py` and 9 new
  `tests/test_voice_leading_register.py`).
- `.venv/bin/python tests/test_voice_leading.py` → **PASS**, harmony identity
  fully preserved (full metrics dict identical before/after re-voicing).
- `.venv/bin/python scripts/verify_app_parity.py <export> --targets targets_v8`
  → **PASS**. The JS port of the register fix in `app/hit-lab.template.html`
  was verified against the Python under JavaScriptCore on the same input:
  **70/70 voicings byte-identical**, mean movement 1.232 vs 1.232, retention
  100% vs 100%. App rebuilt with `scripts/build_app.py`.

### One thing for the human to decide

`tests/fixtures/app_export_track_v8.json` is a **pre-fix** app export: its
stored `chords_voiced` came from the old sunken-register engine (mean pitch
50.49, bass min 42; the re-voiced version is 53.28 / 47). It still *passes*
`verify_app_parity.py` because the gate compares voicing *quality* within
tolerance (movement diff 0.135 vs tol 0.5), not absolute register. Nothing is
broken, but the fixture no longer reflects what the app now produces. Refreshing
it needs an edit to an existing file under `tests/`, which is outside my
ownership — a regenerated export is at
`…/scratchpad/app_export_v9_revoiced.json` if you want to drop it in.

## Consolidation note (not done, deliberately)

`compose_v4`–`v9` remain ~80% duplicated and `TAG` is still defined-and-dead in
v4–v8. I did **not** extract a `compose_core.py`: the Defect-1 fix is 12 self-
contained lines and coupling five frozen historical artifacts to a new shared
module — where a later edit could silently change what `compose_v7.py` means to
someone diffing against the README — seemed a worse trade than the duplication.
compose_v9.py is self-contained. Worth revisiting if a v10 is planned.
