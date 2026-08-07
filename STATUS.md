# STATUS.md — verified state

Updated at the **end of every session**. Every number here was produced by a
command that was actually run, with the command shown. If you cannot show the
command, it does not go in this file.

---

## As of 2026-08-07 (B-15) — hygiene batch complete

**Branch:** `roadmap-phase-0` · **HEAD:** `f1656c9` + uncommitted B-15

**B-15 done — one composer in `scripts/`, and the defect gate split by what
ships.** The two hand-authored forks (`compose_v8.py`, `compose_v9.py`) moved to
a new top-level `legacy/`; `scripts/` now holds exactly one `compose*.py`.
Investigating the audit's "repoint the gate onto compose.py" found it impossible
as written: `compose.py` emits only melody + chords (no bass, no drums — the
B-11 fact), so defects 3 (bass) and 4 (drums) test instruments it never produces.
**User decision: split the gate.** New `tests/test_compose_defects.py` guards the
3 defects the shipped composer CAN regress (clicks, chord register/low-thirds,
chorus-repeat) against its rendered MIDI; defects 3+4 stay in `test_compose_v9.py`
as compose_v9 *prototype* coverage (Phase 8 material), docstring reframed. Fork
`sys.path` + importing tests repointed; provenance citations in 8 scripts updated.
`DECISIONS.md` §13.27.

### Verified now

```bash
scripts/check.sh
# ✓ all six steps · test suite 718 passed, 2 skipped in 123.40s
# GATE GREEN — safe to commit.
```

718 vs 712 = +5 new defect tests + 1 new `test_suite_integrity` per-module case.
Empirically confirmed compose.py passes the 3 guarded defects (0 clicks, chord
mean pitch 62.1 / min 50, 0 low-thirds, chorus Jaccard 1.00) — a real guard, not
a green-by-construction stub.

### The hygiene batch is complete

B-11 · B-13 · B-7 · B-14 · B-15 — all done, each gate-green, one commit apiece.
6 commits unpushed on `roadmap-phase-0`. **Next recommended: Phase 6.4 (B-10)**,
the powered over-predictability canary — needs a user pick to start.

---

## As of 2026-08-07 (B-14)

**Branch:** `roadmap-phase-0` · **HEAD:** `8257e92` + uncommitted B-14

**B-14 done — the `numpy<2` mandate is retired; one stack, pinned and shared.**
User decision (2026-08-07): retire the mandate, pin a modern set, lock it. Three
disagreeing sources (requirements.txt `numpy>=1.24`, CI `numpy<2`, venv 2.4.6)
collapse to one `constraints.txt` (numpy==2.4.6, pretty_midi==0.2.11,
mido==1.3.3, pytest==9.1.1) that **both CI and the venv install with `-c`**. CI
drops its hand-pin; requirements.txt points at constraints as the authority;
CLAUDE.md retires the mandate and gives the "how to move the stack" recipe.
`DECISIONS.md` §13.26.

### Verified now

```bash
python scripts/derive_targets.py --check   # bit-identity gate
# OK: targets.py matches the corpus.   (a no-op on numpy 2.4.6 against
#                                       bands originally cut under numpy<2)

pip install --dry-run -c constraints.txt pretty_midi mido numpy pytest
# resolves cleanly (all already satisfied at the pinned versions)

scripts/check.sh
# ✓ all six steps · test suite 712 passed, 2 skipped in 124.24s
# GATE GREEN — safe to commit.
```

The `--check` no-op is the reproducibility evidence: it re-derives every corpus
band by running the whole `analyze()` pipeline; a single differing float would
shift a percentile edge and fail it. It passes on numpy 2.4.6, so the published
bands are bit-stable across the 1.x→2.x boundary. (This is now the CURRENT
verified stack — supersedes the earlier notes that flagged numpy 2.x as
"drifted".)

### Next

**B-15** (last hygiene item): relocate `compose_v8/v9.py` forks; repoint the
five-defect regression gate onto the shipped `compose.py`. Then Phase 6.4 (B-10).

---

## As of 2026-08-07 (B-7)

**Branch:** `roadmap-phase-0` · **HEAD:** `7c21d9c` + uncommitted B-7

**B-7 done — the corpus chord prior is regenerable, and its fallback is loud.**
`build_chord_prior.py` wrote a hardcoded `~/Desktop/handoff/...` path (prior was
non-regenerable off one machine); now writes repo-relative `DEFAULT_OUT`
(`data/chord_prior_2020s.json` from `__file__`) with an optional `--out`.
`hitmetrics._load_default_chord_prior()` silently fell back to
`HAND_GUESSED_CHORD_PRIOR` when the JSON was missing — a fresh clone would score
on guesses while reading as corpus-backed. Now it emits a loud `RuntimeWarning`
naming the path + regenerate command. Discovered `test_hitmetrics_footguns.py`
already PINNED the silent behavior as a footgun; updated those two tests to
assert the loud warning (renamed `..._LOUDLY`) and made the good-path test
assert the normal load is silent.

### Verified now

```bash
scripts/check.sh
# ✓ all six steps · test suite 712 passed, 2 skipped in 123.80s (no warning leaks)
# GATE GREEN — safe to commit.
```

`DEFAULT_OUT` resolves to the repo `data/` dir and the file exists; script
byte-compiles; no `Desktop/handoff` write path remains. **Not run:** the full
`build_chord_prior.py` HuggingFace re-download — it would overwrite the committed
prior and needs network; the path fix is verified structurally.

### Next

Hygiene batch: **B-14** (environment single-source-of-truth + numpy mandate
decision) → B-15 → Phase 6.4 (B-10). Note B-14 needs a **user decision** (pin
`numpy<2` + lockfile, or retire the mandate) — an open judgment call.

---

## As of 2026-08-07 (B-13)

**Branch:** `roadmap-phase-0` · **HEAD:** `f2e8a9e` + uncommitted B-13

**B-13 done — the app-parity scoring test now drives production, not a copy.**
`test_app_parity_js.py::test_score_metric_parity` asserted against a test-local
`_score` guarded by `if False`, so the app's `scoreMetric` was never checked
against `hitmetrics`'s real formula. Factored the band-scoring formula out of
`score_metric(name, value)` into `hitmetrics.score_band(value, lo, hi)`; the test
now asserts JS against `score_band`. **Mutation-checked:** flipping `score_band`'s
in-band return to 0.5 fails 3 parametrised cases — the test has teeth the old
tautology lacked.

### Verified now

```bash
scripts/check.sh
# ✓ all six steps · test suite 712 passed, 2 skipped in 123.62s
# GATE GREEN — safe to commit.
```

### Next

Hygiene batch: **B-7** (hardcoded path + silent fallback in build_chord_prior.py)
→ B-14 → B-15 → Phase 6.4 (B-10).

---

## As of 2026-08-07 (B-11)

**Branch:** `roadmap-phase-0` · **HEAD:** `798442c` + uncommitted B-11 (about to
commit)

**B-11 done — the composite is now honest about what the composer produces.**
The 12 drum/velocity metrics (dimensions the generator structurally cannot emit)
were demoted from `scored` to a new fourth role, **`aspirational`**: they keep
their literature bands (new `ASPIRATIONAL` dict in `targets.py`) but carry no
`WEIGHTS` entry, so they are out of the composite. Before this, 33.8% of the
composite's *declared* weight rode on axes no generated song can populate — the
composite VALUE was always right (renormalised over present metrics), but the
stated weighting lied. WEIGHTS renormalised over the surviving 16 scored metrics
by a pure rescale, so every composite score is bit-identical. `DECISIONS.md`
§13.25; THEORY.md gap #4 updated; stale `hitmetrics.py` comment (referencing the
defunct `targets_v8_dynamics.py`) rewritten; app regenerated.

### Verified now

```bash
scripts/check.sh
# ✓ test suite            712 passed, 2 skipped in 122.44s
# ✓ targets.py freshness
# ✓ generated app freshness
# ✓ compose end to end
# ✓ app scorer parity
# ✓ theory-analysis parity
# GATE GREEN — safe to commit.
```

Run 2026-08-07 under the local venv (`numpy 2.4.6`, `pytest 9.1.1` — the drifted
stack, see B-14). **712 vs the prior 722** is fully accounted for: −12
parametrised cases in `test_bands_are_ordered_and_finite` (its `TARGETS` param
source shrank 30→18 as the 12 left the banded-and-scored set) and +2 new tier
tests (`test_aspirational_iff_declared_and_never_scored`,
`test_aspirational_covers_exactly_the_unproducible_dimensions`). Zero failures.

Measured side effect (honest direction): `validate_holdout.py`'s `weight_share`
rose 0.50 → 0.827 — the holdout's corpus metrics now cover a larger share of the
*scored* weight because the dead weight left the denominator. The 58% calibration
coverage headline is unchanged (band-membership, independent of WEIGHTS).

### Next

Hygiene batch continues: **B-13** (tautological `if False` parity test) → B-7 →
B-14 → B-15 → then Phase 6.4 (B-10).

---

## As of 2026-08-07 (audit)

**Branch:** `roadmap-phase-0` · **HEAD:** `c4fcd1c` (no code committed this
session — audit + roadmap docs only)

Whole-project strength audit; findings and the weakness→resolution map are in
`AUDIT_2026-08-07.md`, tracked as backlog `B-9`…`B-17`. No composer/scorer code
was changed.

### Verified now

```bash
.venv/bin/python -m pytest tests/ -q
# 722 passed, 2 skipped in 120.44s
```

Run 2026-08-07. **Important:** this ran under the *drifted* local venv —
`numpy 2.4.6`, `pretty_midi 0.2.11`, `mido 1.3.3`, `pytest 9.1.1` — NOT the pinned
CI stack (`numpy<2` / `pretty_midi 0.2.10` / `mido 1.3.2` / `pytest 8.3.4`). The
count matches the pinned baseline exactly and no deprecated numpy APIs are used,
so the `numpy<2` mandate appears stale rather than protective (does not prove
bit-identical metric values). `requirements.txt` does not enforce the pin — see
`B-14`. (The venv also needed `xattr -dr com.apple.quarantine .venv` + ad-hoc
re-sign to load at all — a synced-Desktop issue.)

Verified by direct read (file:line in `AUDIT_2026-08-07.md`): the PPM is a real
multiple-viewpoint model with a hand-computed test; roman-quality-by-third,
Adler low-interval limits, and the NCT taxonomy are correct; `validate_holdout.py`
is genuinely out-of-sample; the composite renormalizes over present metrics; the
Phase 5 beam is not the shipped composer; the "app scorer parity" gate does not
run JS; `build_chord_prior.py:288` hardcodes an absolute path.

### Not verified this session

- `scripts/check.sh` full gate was NOT re-run (only the pytest suite). Parity
  harnesses not exercised.
- The multi-agent audit was cut off by a weekly usage limit after 2 of 6 finders;
  four lenses remain un-audited (`B-17`).

### Next

Nothing is `doing`. Recommended order in `PLAN.md` Current focus: honesty/hygiene
batch (B-11, B-13, B-7, B-14, B-15) → Phase 6.4 (B-10) → Phase 7 → B-9 + Phase 8.

### Open questions for the user

1. The seven Open Judgment Calls in `PLAN.md` (three new from this audit: beam
   wiring, dynamics demote-vs-build, numpy mandate).
2. Still 39 commits unpushed; CI does not trigger on this branch.

---

## As of 2026-08-06

**Branch:** `roadmap-phase-0` (name is stale — the work is Phase 6.3 / §13.24;
see gap G7)
**HEAD:** `c4fcd1c` — *DECISIONS 13.23 + 13.24: the loop-boundary hold is moot,
the palette bias trips the canaries*

### Verified now

```bash
python -m pytest tests/ -q
# 722 passed, 2 skipped in 185.92s
```

Run 2026-08-06 in a clean Python 3.11.3 venv with the CI pin set
(`pretty_midi==0.2.10 mido==1.3.2 'numpy<2' pytest==8.3.4`).

> Note: `ROADMAP.md`'s banner still says `667 passed, 2 skipped` (2026-08-02) and
> `README.md` quotes `634 passed, 2 skipped`. Both are stale. **722/2 is current.**

```bash
scripts/check.sh
# ✓ test suite
# ✓ targets.py freshness
# ✓ generated app freshness
# ✓ compose end to end
# ✓ app scorer parity
# ✓ theory-analysis parity
# GATE GREEN — safe to commit.
```

All six gate steps ran, including both parity harnesses (a JS runtime was
present, so neither skipped).

### Not verified this session

- `scripts/validate_holdout.py --headline` — not re-run; README's 58% coverage
  figure is inherited, not re-measured today.
- Nothing has been pushed. **37 commits are unpushed**; the remote's newest
  commit is `584b9d4` from 2026-07-26.

### Last completed work

`#23`, the pitch half of §13.22 — pitch-class palette re-weighting. **Reverted.**
It hit its target metric (top-5 pitch-class share 0.84 → 0.96) but failed the
§12.10 held-out canaries (`pct_repeated_notes` |z| 0.323 → 0.484, past the 1.25×
bound) and broke `test_cadence_targeting_changes_what_is_sung`. The real fix is
per-section *scale* restriction, not a re-weight toward already-sung notes —
direction recorded in `DECISIONS.md` §13.24.

### Next

Nothing is `doing`. `PLAN.md`'s Current focus is empty pending the user's pick
from `BACKLOG.md`.

### Open questions for the user

1. The four Open Judgment Calls in `PLAN.md` are all still unanswered.
2. Should the 37 unpushed commits go up as-is, or be PR'd into `main` so CI runs?
   CI does not trigger on this branch.

---

## Template for the next entry

```markdown
## As of YYYY-MM-DD

**Branch:** … **HEAD:** `sha` — subject

### Verified now
<command>
<real pasted output>

### Not verified this session
- …

### Last completed work
Task #N — what changed, what the measurement said.

### Next
Task #N, or "nothing — awaiting a pick".

### Open questions for the user
- …
```
