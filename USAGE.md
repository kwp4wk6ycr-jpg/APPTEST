# USAGE.md — running this project from the macOS terminal

For Jonathan. Two halves: **how to run the project**, and **how to run Claude
Code on it without the drift.**

---

# Part 1 — Setup, once

## 1. The venv will not survive the airdrop

A Python venv stores **absolute paths** and does not survive being copied
between machines *or moved to a different folder on the same machine*. The
committed `.venv` was built at `/Users/jonathanwright/Desktop/handoff/.venv`. If
the repo now lives anywhere else, rebuild it:

```bash
cd /path/to/APPTEST
rm -rf .venv
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Check it:

```bash
.venv/bin/python -c "import pretty_midi, mido, numpy; print('ok')"
```

**Python 3.11 is the recommended version, and `numpy` must stay `<2`** —
`pretty_midi` is the constraint. Do not "helpfully" upgrade numpy.

**Always run from the repo root.** Scripts use `sys.path.insert` to reach
`scripts/`; a different cwd fails in confusing ways.

## 2. Node

`scripts/check.sh` runs two parity harnesses that need a JS runtime (node, deno
or bun). Without one they **skip loudly** rather than silently — but a gate with
skipped parity checks is not a full gate. You already have node and bun.

---

# Part 2 — Running the project

## The gate — before every commit

```bash
scripts/check.sh
```

Six steps, ~4 minutes: suite → targets freshness → generated-app freshness →
compose end-to-end → app scorer parity → theory parity. It prints
`GATE GREEN — safe to commit.` or lists exactly what failed.

**This is new, and it matters more than it looks.** CI only triggers on `main`
and pull requests. All 37 of your unpushed commits are on a feature branch, so
**CI has never run on any of them.** Until you push and PR, this script is the
only guardrail you have.

Mid-work, a single area is fine:

```bash
.venv/bin/python -m pytest tests/test_search.py -q
```

## The things you actually run

```bash
# Score a MIDI against the corpus bands
.venv/bin/python scripts/hitmetrics.py data/track_v9.mid

# The headline number (coverage against 147 held-out songs)
.venv/bin/python scripts/validate_holdout.py --headline

# Compose a whole song: form, harmony, melody, development
.venv/bin/python scripts/compose.py --seed 0 --out /tmp/song.mid

# The beam search — emits a family of 12 candidates
.venv/bin/python scripts/search.py --family 12 --out-dir /tmp/family

# Generate just a melody
.venv/bin/python scripts/melody_gen.py --bars 8 --seed 3 --out-midi /tmp/mel.mid

# Which chord loops does the corpus actually use?
.venv/bin/python scripts/harmony_gen.py --bars 4

# How a riff deviates from corpus norms, ranked and evidence-scored
.venv/bin/python scripts/quirk_profile.py data/track_v8.mid

# Rebuild the Mac app (targets.py + hitmetrics constants -> hit-lab.html)
.venv/bin/python scripts/build_app.py
```

`open "Music Generation Lab.app"` launches the standalone app. It reads a copy
installed under `~/Library/Application Support/` — no server, no CDN.

---

# Part 3 — Claude Code, and why the terminal fixes the drift

## Start a session

```bash
cd /path/to/APPTEST
claude
```

`CLAUDE.md` loads **automatically** on every session. That is the whole fix. In
the Claude app you were re-explaining the project every conversation and it was
reconstructing your rules from memory — badly. Now the rules arrive before your
first word, identically, every time.

Claude will read `PLAN.md` → `STATUS.md` → `BACKLOG.md` → `THEORY.md` (~15 KB
total) and **restate the current focus in one line**. If it doesn't, that's your
signal something is wrong — say `read CLAUDE.md and restate the current focus`.

## The one habit that matters most

**Start each session by naming the task, and end it by making Claude update
STATUS.md.**

```
> Work on B-1 from BACKLOG.md. Mark it doing in PLAN.md first.
```

```
> Update STATUS.md with what we verified, append to DECISIONS.md if we
> decided anything, then show me what would be pushed.
```

That closes the loop. Every session starts from the last session's verified
state instead of from a summary of a summary.

## Why the drift was happening — the mechanical cause

Your `DECISIONS.md` closes "Task #17" and "Task #23". **No file in the repo has
ever contained that numbered list.** It lived only inside a Claude conversation.
When the conversation ended or its context was compacted, the backlog vanished —
so the next session had no idea what #1–#23 were or which were still open, and
filled the gap by inventing work. That is not a model failing to reason; it is a
model with no memory being asked to remember. `BACKLOG.md` is now that file.

Same shape, three more times:
- `ROADMAP.md`'s header still says "Phase 6 is the next unstarted phase" while
  6.1–6.3 have shipped. A session that reads it believes something false.
- It cites `667 passed`; the README cites `634`. Actual: **722 passed, 2 skipped.**
- The suite is 3 minutes and 275 KB of docs sit at the root, so a session that
  reads everything has burned its context before writing a line.

`CLAUDE.md` fixes the last one by telling Claude what **not** to read.

## Useful in the CLI

| What | How |
|---|---|
| Resume the last session | `claude --continue` |
| Pick an older session | `claude --resume` |
| Plan before editing | Press **Shift+Tab** twice → plan mode. Good for anything touching the generator. |
| Undo | `/rewind` — restores code *and* conversation to a checkpoint |
| Context left | `/context` |
| Compact early | `/compact` — better than letting it auto-compact mid-task |
| Fresh start | `/clear` between unrelated tasks — cheaper than a polluted thread |
| Run a command yourself | prefix with `!`, e.g. `!git log --oneline -5` |
| Add a file to context | `@scripts/search.py` |

**Long research runs:** press **Ctrl+B** to background a command (the 3-minute
suite, a `--family 12` search) and keep working while it runs.

## When it goes wrong

`CLAUDE.md` has a recovery protocol: **two failed fixes to a self-created
problem = STOP**, re-read the docs, propose 2–3 options, ask. Enforce it. If
Claude is on its third patch, don't let it try a fourth:

```
> Stop. Recovery protocol. What is actually failing, and what are the options?
```

Then `/clear` and start fresh. A new session reading `PLAN.md` and `STATUS.md`
beats a long thread that has talked itself into a corner. This is the single
biggest practical difference — and in the app you had no `/clear` that preserved
state, because the state lived in the thread.

## Push discipline

Nothing has gone to GitHub since **2026-07-26** — 37 commits. All of Phases 4, 5
and 6, the entire A/B listening programme, and every DECISIONS entry from §11
onward exist **on this laptop only**. One disk failure and the project is gone.

Claude will ask before pushing and show you:

```bash
git log --oneline origin/roadmap-phase-0..HEAD
git diff --stat origin/roadmap-phase-0..HEAD
```

Push when you've seen it. To get CI running on this work, PR it into `main` —
the workflow doesn't trigger on feature branches.
