# CLAUDE.md — read this first, every session

This file loads automatically in Claude Code. It is deliberately short. Its job
is to tell you **what to read, in what order, and when to stop reading** — this
repo has ~275 KB of documentation and reading all of it burns the context window
before any work starts. That is itself a cause of drift.

## What this project is

A symbolic-music system that quantifies what makes pop music attractive
(melody/rhythm/harmony only, strictly quantitative) and then **composes original
material to those specs**. Founding thesis:

> reward = predictability × one calibrated deviation.

The end goal is a composer, not a scorer. `README.md` has the headline numbers.

## Read order at session start

Read these four, in this order. They total ~15 KB and are the whole current
world model:

1. **`PLAN.md`** — the phase board and the single `Current focus` line.
2. **`STATUS.md`** — verified state as of the last session: what passes, what's next.
3. **`BACKLOG.md`** — the numbered task list. `#17`, `#23` etc. refer to *this file*.
4. **`THEORY.md`** — the music-theory invariants that must not be violated.

Then restate the current focus back to the user in one line before doing anything.

**Do NOT read these at session start.** They are reference, opened by search only
when a specific question needs them:

| File | Size | Open it when |
|---|---|---|
| `DECISIONS.md` | 163 KB | Before "fixing" anything. Search it first — many obvious improvements were tried and were wrong. Cite the § you relied on. |
| `ROADMAP.md` | 82 KB | You need a phase's original plan text or its exit criteria. It is a **record of predictions**, not current state — see the warning below. |
| `README.md` | 28 KB | You need the public-facing numbers or Quickstart. |
| `SCHEMA.md` / `DATA_CARD.md` / `GLOSSARY.md` | small | Touching data formats, corpus provenance, or naming. |
| `USAGE.md` | small | The user asks how to run something, or how to drive Claude Code here. |
| `justin-updates.md` | small | **Read once, at the first session after 2026-08-06.** Explains where these docs came from and lists the open items handed over. After that it is history. |

> **`ROADMAP.md` banners go stale.** Its header currently claims Phase 6 is "the
> next unstarted phase" while 6.1–6.3 shipped, and cites a suite count three
> phases old. `PLAN.md` + `STATUS.md` are the current state; ROADMAP is history.
> If they disagree, PLAN/STATUS win, and fix the ROADMAP banner in the same commit.

## How to work here (the anti-drift protocol)

1. **Restate the focus.** One line, before acting. If `PLAN.md` has no task marked
   `doing`, ask which one to start — do not pick one yourself.
2. **One task at a time.** Never start a second task while one is `doing`. Finish,
   verify, mark `done`, update `STATUS.md`, then pick the next.
3. **Verify, never assert.** After any change, run the relevant script or test and
   paste the *real* output. Never write "done", "this works", or "should be fixed"
   without pasted evidence. For anything that changes audio, render the MIDI and
   report the metric + validator results.
4. **Small steps.** If a task cannot be verified in one change, split it until each
   piece is independently testable. Never stack unverified layers.
5. **Consistency check before adding.** Confirm the change does not contradict
   `DECISIONS.md` or `THEORY.md`. If it does, **stop and flag it** — do not quietly
   diverge. To change course, append a new dated DECISIONS entry that references
   and supersedes the old one. Never edit or delete a past entry.
6. **Recovery protocol.** If two fixes to a problem you created have both failed:
   **STOP.** Re-read `PLAN.md` + `BACKLOG.md`, write down what is actually failing
   and why, propose 2–3 options with tradeoffs, and ask. Do not keep patching.
   A fresh session re-reading these docs beats grinding a polluted thread.
7. **Watch the canaries.** This project's characteristic failure is a knob that
   improves the metric it aims at while degrading a corpus-measured property it
   was not aiming at (`DECISIONS.md` §10.5, §12.10, §13.24). Before shipping any
   tuning knob, run the held-out canaries. If they fail, revert — do not widen
   the bound.

## The gate — nothing advances on a red suite

```bash
scripts/check.sh          # full gate: suite + targets freshness + app parity + compose
```

Run it before every commit. The suite takes ~3 minutes. If you changed only one
area, `python -m pytest tests/test_<area>.py -q` is fine mid-work, but the full
gate must pass before the commit lands.

## Commit and push discipline

- **Commit after every verified step**, not at the end of a session. One task =
  one commit. The gate must be green first.
- Commit message: what changed and *why*, in the style already in `git log` — a
  finding, not a label.
- **At the end of every session:** update `STATUS.md`, append to `DECISIONS.md` if
  a real decision was made, then **ask the user before pushing**. Show them
  `git log --oneline origin/<branch>..HEAD` and `git diff --stat origin/<branch>..HEAD`
  so they can see exactly what is going up. Never push without asking.
- The remote is private. CI (`.github/workflows/tests.yml`) currently runs only on
  `main` and pull requests — work on a feature branch does **not** trigger it, so
  the local gate is the only guardrail until the branch is pushed and PR'd.

## Environment

Python 3.10/3.11 (3.11 recommended). Exact versions are pinned in
`constraints.txt` — the one stack CI and the venv share. **The old `numpy<2`
mandate is retired (B-14, `DECISIONS.md` §13.26):** the suite and the
target-band `derive_targets.py --check` are green on numpy 2.4.6, and that
`--check` no-op is direct evidence the bands are bit-stable across the 1.x→2.x
boundary. To move the stack, bump a pin in `constraints.txt`, recreate the venv,
run `scripts/check.sh`, and record it in `STATUS.md`. Use the repo `.venv`. If it
is missing or broken (e.g. after moving machines, since a venv stores absolute
paths and does not survive a copy):

```bash
python3.11 -m venv .venv && .venv/bin/pip install -c constraints.txt -r requirements.txt
```

Run everything from the repo root. Scripts use `sys.path.insert` to reach
`scripts/`, so a different cwd will fail in confusing ways.
