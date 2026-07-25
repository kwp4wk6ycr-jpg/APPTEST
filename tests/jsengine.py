#!/usr/bin/env python3
"""
tests/jsengine.py -- run the app's *actual* JavaScript against Python.

WHY THIS EXISTS
    app/hit-lab.template.html hand-ports ~204 JS functions from 8 Python
    modules. scripts/build_app.py re-injects CONSTANTS (TARGETS, WEIGHTS,
    chord tables, corpus caches) but never regenerates LOGIC, so changing a
    Python formula leaves the JS port silently stale. build_app.py's own
    docstring says it exists to stop exactly this drift; it only solved the
    constant half.

    This module closes the logic half by *executing the real JS*. It slices
    named functions straight out of the template (by NAME, never by line
    number -- the template is edited constantly) and runs them in a real JS
    engine, so a parity test compares two running implementations rather
    than two hashes.

EXTRACTION CONTRACT
    Every function this module extracts is a top-level `function NAME(...)`
    declaration beginning at column 0 of its own line, and ends at the next
    line beginning with `}` at column 0 (or on its own line, for one-liners).
    That is the template's uniform style throughout its single <script>
    block. extract_functions() raises if a requested name is missing or the
    body cannot be delimited -- a silent empty extraction would make parity
    tests pass vacuously, which is the exact failure mode this file exists
    to prevent.

RUNTIME
    Tries node / deno / bun / JavaScriptCore's `jsc` / `osascript -l
    JavaScript`, in that order. macOS always ships `jsc` and `osascript`, and
    GitHub Actions' ubuntu runners always ship node, so the parity tests run
    unskipped in both places. If none is found, has_js_runtime() returns
    False and callers skip.
"""
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "app", "hit-lab.template.html")
BUILT = os.path.join(ROOT, "app", "hit-lab.html")

_JSC = ("/System/Library/Frameworks/JavaScriptCore.framework/"
        "Versions/Current/Helpers/jsc")


def find_js_runtime():
    """Return (argv_prefix, kind) for the first available JS engine, or None."""
    for exe, kind in (("node", "node"), ("deno", "deno"), ("bun", "bun")):
        path = shutil.which(exe)
        if path:
            if kind == "deno":
                return ([path, "run", "--quiet"], kind)
            return ([path], kind)
    if os.path.exists(_JSC):
        return ([_JSC], "jsc")
    osa = shutil.which("osascript")
    if osa:
        return ([osa, "-l", "JavaScript"], "osascript")
    return None


def has_js_runtime():
    return find_js_runtime() is not None


def runtime_name():
    rt = find_js_runtime()
    return rt[1] if rt else "none"


# --- source slicing -------------------------------------------------------

def _script_lines(path=None):
    with open(path or TEMPLATE) as fh:
        return fh.read().split("\n")


def extract_functions(names, path=None):
    """Slice the named top-level `function NAME(...)` declarations out of the
    app template, in the order given. Raises KeyError if any is missing."""
    lines = _script_lines(path)
    out, missing = [], []
    for name in names:
        pat = re.compile(r"^function %s\s*\(" % re.escape(name))
        start = next((i for i, l in enumerate(lines) if pat.match(l)), None)
        if start is None:
            missing.append(name)
            continue
        if lines[start].count("{") and lines[start].count("{") == lines[start].count("}"):
            end = start  # one-liner
        else:
            end = next((j for j in range(start + 1, len(lines))
                        if lines[j].startswith("}")), None)
            if end is None:
                raise KeyError(
                    f"could not find the closing brace for JS function "
                    f"{name!r} in {path or TEMPLATE} -- the template's "
                    f"top-level-function style may have changed, which "
                    f"silently breaks JS/Python parity coverage")
        out.append("\n".join(lines[start:end + 1]))
    if missing:
        raise KeyError(
            f"JS function(s) {missing!r} not found in {path or TEMPLATE}. "
            f"Either they were renamed (update the parity test to match the "
            f"new name) or the port was deleted (which is itself the drift "
            f"this test exists to catch).")
    return "\n\n".join(out)


def extract_consts(names, path=None):
    """Slice single-line top-level `const NAME = ...;` declarations."""
    lines = _script_lines(path)
    out, missing = [], []
    for name in names:
        pat = re.compile(r"^const\s+%s\s*=" % re.escape(name))
        line = next((l for l in lines if pat.match(l)), None)
        if line is None:
            missing.append(name)
        else:
            out.append(line)
    if missing:
        raise KeyError(f"JS const(s) {missing!r} not found in {path or TEMPLATE}")
    return "\n".join(out)


# --- execution ------------------------------------------------------------

_EMIT = """
function __emit(v){
  var s = JSON.stringify(v);
  if (typeof print === 'function') { print(s); }
  else if (typeof console !== 'undefined' && console.log) { console.log(s); }
  return s;
}
"""


def run_js(body, prelude="", timeout=60):
    """Execute `prelude + body` in a JS engine. `body` must end by calling
    __emit(<value>) exactly once; the emitted JSON is parsed and returned."""
    rt = find_js_runtime()
    if rt is None:
        raise RuntimeError("no JavaScript runtime available")
    argv, kind = rt
    src = "\n".join([_EMIT, prelude, body])
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".js")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(src)
        proc = subprocess.run(argv + [path], capture_output=True, text=True,
                              timeout=timeout)
        if proc.returncode != 0:
            raise RuntimeError(
                f"{kind} exited {proc.returncode}\nstderr:\n{proc.stderr[:4000]}")
        out = proc.stdout.strip()
        if not out:
            raise RuntimeError(
                f"{kind} produced no stdout; stderr:\n{proc.stderr[:4000]}")
        return json.loads(out.split("\n")[-1])
    finally:
        os.unlink(path)


# --- the PROJECT payload the extracted JS closes over ---------------------

def project_stub():
    """Build the minimal `PROJECT` object the extracted scoring JS reads,
    sourcing every value from Python's own hitmetrics constants.

    Deliberate: build_app.py already guarantees constant parity, so feeding
    the JS Python's constants isolates the thing that is NOT guaranteed --
    the hand-ported LOGIC. If a parity test fails, it is a formula
    difference, not a stale table.
    """
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import hitmetrics  # noqa: E402
    try:
        import verify_app_parity  # noqa: E402 -- source of the roman->semitone table
        chord_tones = verify_app_parity.CHORD_TONES
    except Exception:
        chord_tones = {"I": [0, 4, 7], "V": [7, 11, 2], "vi": [9, 0, 4], "IV": [5, 9, 0]}
    return {
        "diatonic_major": sorted(hitmetrics.DIATONIC_MAJOR),
        "chord_tones": chord_tones,
        "chord_prior": hitmetrics.CHORD_PRIOR,
        "targets": {k: list(v) for k, v in hitmetrics.TARGETS.items()},
        "weights": dict(hitmetrics.WEIGHTS),
    }


def scoring_prelude():
    """Prelude that makes the app's extracted scoring functions runnable:
    the PROJECT payload, the module-level consts the functions close over,
    and the functions themselves."""
    consts = extract_consts(["DIATONIC", "ARCH_SLOPE_EPS", "MONO_CLUSTER_S",
                             "ARTICULATE_DURATION_FLOOR_S", "LHL_W",
                             # Phase 2.2 articulation metrics
                             "STACCATO_LEGATO_RATIO", "MONO_OVERLAP_TOLERANCE_S"])
    fns = extract_functions(["slope", "monoReduce", "articulationMetrics",
                             "melodyMetrics",
                             "syncFromOnsets", "chordMetrics", "hookMetrics",
                             "drumMetrics", "scoreMetric"])
    return ("const PROJECT = %s;\n" % json.dumps(project_stub())) + consts + "\n" + fns
