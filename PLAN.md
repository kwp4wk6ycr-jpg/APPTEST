# PLAN.md — the phase board

**North star:** a composer. A system that generates original pop material from
corpus-derived models and can defend its output as *good*, not merely *legal*.

Founding thesis: **reward = predictability × one calibrated deviation.**

This file is the current state of the plan. It is short on purpose and is read
every session. `ROADMAP.md` holds the original per-phase plan text and the
reasoning; it is a **record of predictions**, not a status board. When the two
disagree, this file wins.

---

## Current focus

> **DOING: nothing.** Awaiting the user's pick from `BACKLOG.md`.
>
> Last completed: `#23` pitch-palette bias — **reverted**, canaries failed
> (`DECISIONS.md` §13.24, commit `c4fcd1c`).

**Rule: exactly one task may be `doing` at a time.** If this line says `nothing`,
ask which task to start. Do not choose one unilaterally.

---

## Phase board

| Phase | What it is | State |
|---|---|---|
| 0 | Stop the fitness function from lying | **done** |
| 1 | Collapse to one spine (one targets file, one composer path) | **done** |
| 2 | Make the scorer generation-grade | **done** |
| 3 | The generative core (PPM, melody, harmony, deviation engine) | **done, 1 item held** |
| 4 | Form and motif | **done** |
| 5 | Search (phrase-by-phrase beam) | **done, 3 residuals** |
| 6 | Validation that is not circular | **6.1 ✅ 6.2 ✅ 6.3 ✅ — iterating** |
| 7 | The app becomes a player, not a second engine | **todo** |

Phase 6 runs continuously rather than completing; 6.3 (blind A/B listening) is on
round 6 and is the loop currently producing work.

### Held / open, with sources

- **3.1 full-corpus PPM model — measured and deliberately NOT shipped.**
  +0.9 bits better as a predictor, but makes the *music* worse: the full
  Hooktheory dump is 4.4% chromatic where the 30 QC songs are clean, so it breaks
  band membership. Needs a large *clean* pop corpus, which this repo does not
  have. (`ROADMAP.md` "Still open in Phase 3"; `DECISIONS.md` §13.21)
- **Phase 5 residuals (3).** Chiefly: the search's own instrumentation reports its
  output as *more predictable than real songs are*, and no metric here can
  adjudicate whether that is bad. (`DECISIONS.md` §12)
- **Phase 7 not started.** Deleting the JS scorer is an open human judgment call.
  (`ROADMAP.md` "Open judgment calls" #1)

### Open judgment calls — these need the user, not Claude

1. Delete the JS scorer (Phase 7)? Recommended in ROADMAP, but it is real work
   and irreversible in spirit.
2. Drop vs. redefine `chromatic_chord_share` and the other unfalsifiable metrics.
   Redefinition changes what the project claims to measure.
3. `tests/fixtures/app_export_track_v8.json` is a stale pre-fix export. Swapping a
   golden fixture is a human call; moot if Phase 7 lands.
4. Should the 1,144-song historical corpus (1958–2022) ever feed target bands, or
   only the PPM grammar? Current assumption: grammar only.

---

## Task states

`todo` → `doing` → `done`. A task is `done` only when its verification command has
been run and its real output pasted into `STATUS.md` or the commit message.
Nothing is `done` on the strength of a claim.
