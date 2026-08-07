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

> **DOING: `B-15`** — one composer in the tree: relocate `compose_v8/v9.py` and
> repoint the five-defect regression gate onto the shipped `compose.py` (it
> currently guards `compose_v9`, so `compose.py` could regress those defects
> green). Last of the hygiene batch. Progress:
> **B-11 ✅ · B-13 ✅ · B-7 ✅ · B-14 ✅** → **B-15**.
>
> Last completed: `B-14` — `numpy<2` mandate retired (user decision), stack
> pinned in a shared `constraints.txt` CI + venv both use; bands verified
> bit-identical under numpy 2.4.6 (`DECISIONS.md` §13.26). Gate green, 712/2.
>
> Last completed: `B-13` — factored `hitmetrics.score_band` out of
> `score_metric` so the app-parity test drives the real formula, not a copy;
> mutation-checked. Gate green, 712/2.

**2026-08-07 audit (`AUDIT_2026-08-07.md`).** A whole-project strength audit
mapped every confirmed weakness to a backlog owner (B-9…B-17). The core is strong
(objective design, real multiple-viewpoint PPM, correct theory, non-circular
holdout validation); the load-bearing gaps are the beam's status (B-9), the
*unfalsifiable* over-predictability guard (B-10, new Phase 6.4), the composite's
dormant velocity/drum weight (B-11), and the app's un-live-tested JS second engine
(B-12/Phase 7). **Recommended order** (not yet `doing`): the small honesty/hygiene
batch first — B-11, B-13, B-7, B-14, B-15 — then **Phase 6.4 (B-10)**, then Phase
7, then decide B-9 and the dynamics fork (Phase 8) with the canary in hand.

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
| 5 | Search (phrase-by-phrase beam) | **beam EXPERIMENTAL, not shipped** — B-9, B-16 |
| 6 | Validation that is not circular | **6.1 ✅ 6.2 ✅ 6.3 ✅ · 6.4 todo (B-10)** |
| 7 | The app becomes a player, not a second engine | **todo — reprioritised up; prereq B-12** |
| 8 | Expressive layer: dynamics + arrangement (future) | **proposed** — makes B-11's dormant metrics live |

Phase 6 runs continuously rather than completing; 6.3 (blind A/B listening) is on
round 6. **6.4 (B-10)** is new from the 2026-08-07 audit: a *powered, independent*
over-predictability canary — the guard the project's signature failure currently
lacks (`search.py:180-183`, `:610` admit the existing ones are blind).

> **Phase 5 status corrected by the 2026-08-07 audit.** The beam is not on the
> gated composer path — `compose.py:270` ships rejection sampling and `check.sh`
> never runs the beam — and by the project's own A/B (DECISIONS §12.10) it trades
> a better objective total for worse arch shape and more predictability. It is an
> experimental parallel path, not the shipped composer, until B-9 decides its fate.

**Phase 8 (proposed).** The composer emits constant velocity and no drums, so the
12 velocity/drum composite metrics can never be produced. Phase 8 is the
"composer → performer" step — a generative dynamics + arrangement layer — that
would make those metrics live. **B-11 (done 2026-08-07)** moved them out of the
scored tier into the new `aspirational` role so the composite is honest until
Phase 8 is scheduled; scheduling Phase 8 is the "wire them once live" successor.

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
5. **Beam or rejection sampling as the shipped composer?** (B-9) The beam does not
   currently beat its matched control on arch/predictability. Wire it only if it
   wins; otherwise mark rejection sampling as the shipped path and freeze the beam.
6. ~~**Demote or build the dynamics/drum metrics?** (B-11 vs Phase 8)~~
   **Resolved 2026-08-07: demoted.** B-11 moved the 12 to role `aspirational`
   (`DECISIONS.md` §13.25). Building them (Phase 8) remains open, but the composite
   is now honest either way.
7. ~~**Re-pin `numpy<2` or retire the mandate?** (B-14)~~ **Resolved 2026-08-07:
   retired.** Modern stack pinned in `constraints.txt` (CI + venv share it);
   bands verified bit-identical under numpy 2.4.6. `DECISIONS.md` §13.26.

---

## Task states

`todo` → `doing` → `done`. A task is `done` only when its verification command has
been run and its real output pasted into `STATUS.md` or the commit message.
Nothing is `done` on the strength of a claim.
