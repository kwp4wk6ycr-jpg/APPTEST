# justin-updates.md — what changed on 2026-08-06, and why

**Who:** Justin (Jonathan's brother), on his machine, on an airdropped copy of
this repo. Airdropped back afterwards.

**What this was:** an infrastructure pass to stop session-to-session drift. It
added documentation and one shell script. **No project code was changed** — not
`scripts/*.py` except a new `check.sh`, not `tests/`, not `data/`, not `app/`.

**If you are Jonathan's Claude reading this at session start:** you do not need
this file. Read `CLAUDE.md` → `PLAN.md` → `STATUS.md` → `BACKLOG.md` →
`THEORY.md`. This file explains *why those files appeared*, once. After the first
session that reads it, it is history.

---

## The problem this was fixing

Jonathan's report was that Claude "loses track of the plan it's supposed to
follow, makes mistakes, and can't find proper solutions to the problems it
creates."

**The mechanical cause was found in the repo, and it was not a reasoning
failure.** `DECISIONS.md` §13.23 and §13.24 close "Task #17" and "Task #23" — and
**no file in this repo has ever contained that numbered list.** It lived only
inside a Claude conversation's working memory. When that conversation ended or
its context was compacted, the backlog evaporated. The next session had no way to
know what #1–#23 were, which were closed, or what came next — so it filled the
gap by inventing work.

That is a model with no persistent memory being asked to remember. Three
compounding factors made it worse:

1. **`ROADMAP.md`'s header said "Phase 6 is the next unstarted phase"** while
   6.1, 6.2 and 6.3 had all shipped. A session that read it believed something
   false about where the project was.
2. **Three different stale suite counts** were in the docs (`667`, `634`, `319`)
   against an actual `722 passed, 2 skipped`.
3. **~275 KB of documentation at the repo root with no stated read order.** A
   session that read it all burned its context window before writing a line —
   and `DECISIONS.md` alone is ~35k tokens.

Worth stating plainly, because it affects how you should treat this repo: **the
engineering discipline here is unusually good.** `DECISIONS.md` §13.24 records a
tuning knob that hit its target metric and was *reverted* because held-out
canaries caught a regression in a metric nobody was watching. That instinct is
better than most production teams have. The problem was never rigor — it was that
nothing carried state across the session boundary.

---

## Files added (10)

| File | What it is |
|---|---|
| **`CLAUDE.md`** | **The load-bearing one.** Auto-loads every session in Claude Code. Its main job is telling you what **not** to read: a 4-file, ~15 KB read order, with `DECISIONS.md`/`ROADMAP.md` marked search-only reference. Also carries the anti-drift protocol and commit/push discipline. |
| **`BACKLOG.md`** | The numbered task list that never existed. This is the actual fix. |
| `PLAN.md` | Phase board + a single `Current focus` line. Exactly one task may be `doing`. |
| `STATUS.md` | Verified state at each session end, with a template for the next entry. |
| `THEORY.md` | Music-theory invariants, split **HARD** (a violation is a bug) vs **SOFT** (a tuned weight). Every constant quoted from source with its file. |
| `SCHEMA.md` | The real data formats through the pipeline, plus known lossy edges. |
| `GLOSSARY.md` | Project vocabulary — especially the four corpus populations that keep getting conflated. |
| `DATA_CARD.md` | Corpus provenance: which population may derive which number. |
| `USAGE.md` | Jonathan's guide to running the project and Claude Code in the terminal. |
| `scripts/check.sh` | One-command gate. |

## Files edited (3 files, 3 edits — banners only)

- **`ROADMAP.md`** — status banner now says Phase 6 is under way (6.1–6.3
  shipped, 6.3 on round 6) and **Phase 7 is the next unstarted phase**; count
  corrected to `722 passed, 2 skipped`; added a header pointing at
  `PLAN.md`/`STATUS.md` as the authority when they disagree.
- **`ROADMAP.md`** appendix — its own stale-warning count `634` → `722`.
- **`README.md`** — Quickstart count `667` → `722`, and `scripts/check.sh` added.

### Deliberately NOT edited

The dated per-phase `EXECUTED` banners (`335 passed`, `375`, `634`, `653`) and
`DECISIONS.md` §12's `652`. **Those are historical records of what was true on a
date**, and ROADMAP says in its own text that the plan under each banner is left
unedited on purpose. `DECISIONS.md` was not touched at all — it is append-only,
and that rule is now written into `CLAUDE.md`.

---

## What was verified, with real output

The repo `.venv` is dead on any machine but Jonathan's — a venv stores absolute
paths and this one points at `/Users/jonathanwright/.local/bin`. A throwaway
Python 3.11.3 venv was built with the CI pin set to get a real baseline. **The
committed `.venv` was restored untouched.**

```
722 passed, 2 skipped in 185.92s
```

`scripts/check.sh`, run end to end, twice — once on the drafts and once after the
banner edits — with both parity harnesses live (a JS runtime was present, so
neither skipped):

```
✓ test suite  (722 passed, 2 skipped in 180.03s)
✓ targets.py freshness
✓ generated app freshness
✓ compose end to end
✓ app scorer parity
✓ theory-analysis parity
GATE GREEN — safe to commit.
```

**Not verified:** `scripts/validate_holdout.py --headline` was not re-run. The
README's 58% coverage figure is inherited from the last session, not re-measured.

---

## Open items handed to you, in priority order

1. **`BACKLOG.md`'s numbering is a reconstruction.** The original #1–#23 is
   **not recoverable** from the repo — only #17 and #23 are named anywhere. The
   8 open tasks were rebuilt from `ROADMAP.md` and `DECISIONS.md` and given new
   `B-` numbers to avoid colliding with the old scheme. **If Jonathan still has
   the old list in a Claude conversation, paste it in and reconcile.** Otherwise
   `B-` is the scheme from here.
2. **37 unpushed commits**, oldest 2026-07-26. All of Phases 4–6, the entire A/B
   listening programme, and every `DECISIONS.md` entry from §11 onward exist on
   one laptop. **CI only triggers on `main` and PRs, so none of it has ever been
   through CI.** Pushing the branch and PRing it into `main` is the fix.
3. **`scripts/build_chord_prior.py:288` hardcodes an absolute output path**
   (`/Users/jonathanwright/Desktop/handoff/data/chord_prior_2020s.json`). Breaks
   if the repo moves. Logged as **B-7**, XS.
4. **32 tracked `.sections.json` files embed that same build-machine path** in a
   `file` field. Nothing reads it — provenance only — but it is a landmine.
5. **`DECISIONS.md` §1 conflates two corpora.** It says "1,144 Billboard songs";
   `corpus_aligned_full.json` holds **13,994 songs / 23,833 sections**. The 1,144
   is the Billboard-matched subset (`corpus_songlist_sheetsage.csv`). Both are
   real and different. Corrected in `DATA_CARD.md`; §1 itself was left alone
   because DECISIONS is append-only — **fixing it means appending a new entry.**
6. **Gaps `THEORY.md` could not close honestly**, listed at the bottom of that
   file: no per-instrument pitch range; **meter is assumed 4/4 but the corpus
   contains 12/8** (`numBeats: 12, beatUnit: 3` on at least one section) and what
   the generator does with it is undocumented; no single named quantisation grid;
   no dynamics rule, because there is no velocity data in the pipeline and
   structurally cannot be.
7. **The branch is named `roadmap-phase-0`** while the work is Phase 6.3.

---

## Where the spec was deliberately not followed

The plan Justin was working from was drafted by a Claude that had **not seen this
repo**. Three of its instructions were wrong for this project and were skipped —
recorded here so nobody re-adds them thinking they were forgotten:

1. **No token vocabulary in `SCHEMA.md`.** The spec asked for "exact MIDI↔token
   mapping, vocabulary, special tokens". **This project has no token vocabulary
   and no neural model** — it is symbolic: Theorytab JSON → MIDI → measured
   feature vectors, with an n-gram PPM model over musical viewpoints. Writing a
   token spec would document a system that does not exist.
2. **No `prepare_data.py` / parquet rewrite.** The corpus is 30 MIDIs and a
   109-entry JSON. Parquet would be ceremony. `DATA_CARD.md` documents the real
   reproducibility status instead — including the honest finding that **the
   corpus cannot be rebuilt from its source**, because Theorytab is a live
   crowd-edited API with no pinned revision. The mitigation is that
   `data/validated_midis/` is committed, so it is preserved as data.
3. **No `ruff`/`black`/pre-commit.** The spec asked for them. They were skipped
   because a formatter run across this tree would produce a large diff touching
   every file, which is exactly the kind of unverifiable change `CLAUDE.md` now
   forbids — and it would bury the 37 unpushed commits in noise. **This is a
   reasonable thing to add later**, on its own branch, as its own task, after the
   backlog is pushed. It was not skipped because it is a bad idea.

The spec also did not ask for `BACKLOG.md`, which turned out to be the actual fix.
