"""Meta-tests: guard the test suite against silently shrinking.

`tests/test_voice_leading.py` sat in this directory for its entire existence
defining only `main()` under `if __name__ == "__main__"`. `pytest tests/`
collected ZERO tests from it and reported no error, because a file with no
test functions is not a failure — it is just a quiet file. It was the
acceptance gate for voice_leading.py's core invariant, and it never ran once,
locally or in CI.

The ROADMAP suggested guarding this with a floor on total collected tests.
That is brittle: the number needs bumping on every real addition, so it
decays into noise and gets raised without thought. This asserts the actual
invariant instead — **every test module must contribute at least one test** —
which catches the real failure mode with no magic number to maintain.
"""

import glob
import importlib.util
import inspect
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))

# Support modules: helpers and harnesses that legitimately define no tests.
NON_TEST_MODULES = {"jsengine.py", "midi_helpers.py", "conftest.py"}


def _test_modules():
    return sorted(p for p in glob.glob(os.path.join(HERE, "*.py"))
                  if os.path.basename(p) not in NON_TEST_MODULES
                  and os.path.basename(p).startswith("test_"))


def test_there_are_test_modules():
    assert _test_modules(), "no test modules found — is the glob right?"


@pytest.mark.parametrize("path", _test_modules(), ids=lambda p: os.path.basename(p))
def test_module_defines_at_least_one_test(path):
    """A test_*.py that defines no test_* function is dead weight that looks
    like coverage. Either give it tests or delete it."""
    name = os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(f"_integrity_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as e:  # import-time skip guards etc. are fine
        pytest.skip(f"{name} not importable standalone: {type(e).__name__}: {e}")

    funcs = [n for n, obj in vars(mod).items()
             if n.startswith("test_") and (inspect.isfunction(obj) or inspect.isclass(obj))]
    assert funcs, (
        f"{os.path.basename(path)} defines no test_* functions, so `pytest tests/` "
        f"collects nothing from it and reports no error. This is exactly how "
        f"test_voice_leading.py went unrun for its whole existence. Add real "
        f"pytest functions or delete the file.")
