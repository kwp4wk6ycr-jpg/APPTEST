# STATUS.md — verified state

Updated at the **end of every session**. Every number here was produced by a
command that was actually run, with the command shown. If you cannot show the
command, it does not go in this file.

---

## As of 2026-08-07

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
