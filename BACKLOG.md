# BACKLOG.md — the numbered task list

**This file did not exist before 2026-08-06, and its absence is the single
biggest mechanical cause of drift in this project.** `DECISIONS.md` §13.23 and
§13.24 close "Task #17" and "Task #23" — but no file in the repo has ever held
that numbered list. It lived only in a Claude session's working memory. When the
session ended or its context was compacted, the backlog evaporated, and the next
session had no way to know what #1–#23 were, which were closed, or what was next.
So it invented work instead.

> **ACTION REQUIRED FROM JONATHAN:** the original numbering is **not
> recoverable** from the repo. Only #17 and #23 are named anywhere. The entries
> below are reconstructed from `ROADMAP.md` and `DECISIONS.md` and given **new
> `B-` numbers** to avoid colliding with the old scheme. If you still have the
> old list in a Claude conversation, paste it in and we will reconcile. Otherwise
> `B-` numbering becomes the scheme from here on.

**Every task must have:** a verification command, and a `Source:` line pointing
at the ROADMAP section or DECISIONS § that justifies it. A task with no source is
invented work — delete it.

---

## Open

### B-1 — Per-section scale palette (the real fix for pitch concentration)
The corpus is both concentrated (0.96 top-5 pitch-class share) *and* inside its
`pct_repeated_notes` band, so concentration without extra repetition is
achievable. The mechanism is **not** re-weighting toward already-sung notes
(tried, reverted, §13.24). It is restricting the phrase's *scale* — dropping the
one or two degrees a pentatonic/hexatonic melody omits — then letting the line
move freely inside the smaller palette. Lowers class count directly without
rewarding returns. Interacts with chord tones; this is a design change, not a knob.
- **Verify:** top-5 share ≥ 0.93 AND §12.10 canaries all inside 1.25×, AND
  `test_cadence_targeting_changes_what_is_sung` passes.
- **Source:** `DECISIONS.md` §13.24 ("WHAT A REAL FIX LOOKS LIKE"). Successor to #23.
- **Size:** M. **State:** todo

### B-2 — Phase 6.3 round 7 (blind A/B)
Round 6 closed the harmony tell. The melody pitch-class tell was logged and not
chased — B-1 is that work. Next round needs a fresh cut once B-1 lands, or it
re-tests the same material.
- **Verify:** `scripts/ear_check.py` / `scripts/listen_ab.py` kit builds; record
  verdict + p-value in `DECISIONS.md`.
- **Source:** `DECISIONS.md` §13.20; `ROADMAP.md` Phase 6.3.
- **Size:** S per round. **State:** todo (blocked on B-1)

### B-3 — Phase 7: the app becomes a player, not a second engine
The JS scorer in `app/hit-lab.html` is a parallel implementation kept in sync by
two parity harnesses. ROADMAP recommends deleting it and making the app a player.
- **Verify:** parity harnesses removed *and* app still renders; or, if kept, both
  parity scripts green.
- **Source:** `ROADMAP.md` Phase 7 + Open judgment call #1. **Needs a human decision first.**
- **Size:** L. **State:** todo, blocked on decision

### B-4 — Ear-check the remaining 24 corpus songs
6 of 30 heard. `qc_report.md` still carries `UNVERIFIED BY EAR` for the rest, and
a regression test pins that string because it is still true.
- **Verify:** `scripts/ear_check.py`; update `data/qc_report.md`.
- **Source:** `ROADMAP.md` Phase 6.2. **Size:** M. **State:** todo

### B-5 — A large *clean* pop corpus (unblocks the held PPM model)
The full-corpus PPM model is +0.9 bits better as a predictor but ships worse
music: the Hooktheory dump is 4.4% chromatic vs the clean 30. Shipping it breaks
band membership. The blocker is corpus quality, not model size or file size.
- **Verify:** `test_generate_best_lands_in_every_band` passes with the full model.
- **Source:** `DECISIONS.md` §13.21; `ROADMAP.md` Phase 3.1. **Size:** L. **State:** todo

### B-6 — Phase 5's three residuals
Chiefly: the beam's own instrumentation reports its output as *more predictable
than real songs are*, and no metric in this repo can adjudicate whether that is
bad. This is a measurement-design problem, not a tuning problem.
- **Source:** `DECISIONS.md` §12 banner. **Size:** M. **State:** todo

### B-7 — Hardcoded absolute path in `build_chord_prior.py`
`scripts/build_chord_prior.py:288` writes to a hardcoded
`/Users/.../Desktop/handoff/data/chord_prior_2020s.json`. Breaks on any other
machine or any other checkout location.
- **Verify:** script writes relative to repo root; run it and confirm output path.
- **Source:** found in the 2026-08-06 audit. **Size:** XS. **State:** todo

### B-8 — Stale doc banners — ✅ **done 2026-08-06**
`ROADMAP.md` header said Phase 6 was "the next unstarted phase" (6.1–6.3 had all
shipped) and cited `667 passed`; `README.md` cited `667 passed`; ROADMAP's
appendix cited `634 passed`. Actual: **722 passed, 2 skipped**. Stale banners are
read by Claude as current state and are a direct drift source.
- **Fixed:** ROADMAP's status banner now says Phase 6 is under way and Phase 7 is
  next-unstarted, carries `722 passed, 2 skipped`, and opens with a pointer to
  `PLAN.md`/`STATUS.md` as the authority. README's Quickstart count corrected and
  `scripts/check.sh` added to it. The appendix's stale-warning count corrected.
- **Deliberately NOT touched:** the dated per-phase `EXECUTED` banners
  (`335 passed`, `375`, `634`, `653`) and `DECISIONS.md` §12's `652`. Those are
  historical records of what was true on a date, and ROADMAP says in its own text
  that the plan under each banner is left unedited on purpose.
- **Source:** 2026-08-06 audit. **Size:** XS. **State:** done

---

## Closed (recovered from DECISIONS.md)

| Old # | What | Outcome |
|---|---|---|
| #17 | Chord loop-boundary hold | **Closed measured-not-worth-it.** The hold requires a loop whose last chord equals its first; over 300 sampled loops that happens 0 times. Remaining gap is 0.7% of chord events. §13.23 |
| #23 | Pitch-class palette bias | **Closed reverted.** Hit its target, failed the §12.10 canaries. Successor is B-1. §13.24 |

---

## Rules

1. One task `doing` at a time. Mirror it into `PLAN.md`'s Current focus line.
2. A task moves to `done` only with pasted verification output.
3. Closing a task as *not worth doing* is a real outcome — record it with the
   measurement that justified it, as #17 was.
4. New task → give it a source. No source, no task.
