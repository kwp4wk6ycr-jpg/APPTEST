"""
Tests for scripts/hookpad_to_midi.py.

Fetches (or uses a cached fixture of) the Espresso verse section
("RPxe-ylGLxb") from the Hooktheory public API, converts it, and checks the
resulting MIDI against known ground truth for that section.
"""
import json
import os
import sys
import time
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
FIXTURE_PATH = os.path.join(ROOT, "tests", "fixtures", "espresso_verse_raw.json")
SECTION_ID = "RPxe-ylGLxb"
API_URL = (
    f"https://api.hooktheory.com/v1/songs/public/{SECTION_ID}"
    "?fields=ID,xmlData,song,jsonData"
)

import hookpad_to_midi  # noqa: E402
import pretty_midi  # noqa: E402

sys.path.insert(0, os.path.join(ROOT, "scripts"))
import hitmetrics  # noqa: E402


def ensure_fixture():
    if os.path.exists(FIXTURE_PATH):
        return FIXTURE_PATH
    os.makedirs(os.path.dirname(FIXTURE_PATH), exist_ok=True)
    try:
        time.sleep(1)
        req = urllib.request.Request(API_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = resp.read()
        time.sleep(1)
        with open(FIXTURE_PATH, "wb") as f:
            f.write(data)
    except Exception as e:
        pytest.skip(f"could not fetch fixture and none cached: {e}")
    return FIXTURE_PATH


@pytest.fixture(scope="module")
def converted(tmp_path_factory):
    fixture = ensure_fixture()
    out_dir = tmp_path_factory.mktemp("hookpad_out")
    out_path = str(out_dir / "espresso_verse.mid")
    pm, sections, chords = hookpad_to_midi.convert([fixture], out_path)
    return pm, out_path


def test_melody_note_count(converted):
    pm, _ = converted
    mel = next(i for i in pm.instruments if i.name == "melody")
    non_rest = [n for n in mel.notes if n.end > n.start]
    assert len(non_rest) == 40


def test_pitch_range(converted):
    pm, _ = converted
    mel = next(i for i in pm.instruments if i.name == "melody")
    pitches = [n.pitch for n in mel.notes]
    assert max(pitches) - min(pitches) == 14


def test_key_and_tempo_via_hitmetrics(converted):
    pm, out_path = converted
    res = hitmetrics.analyze(out_path)
    assert res["detected_key"] == "A minor"
    assert abs(res["metrics"]["tempo_bpm"] - 104) < 0.5


def test_hitmetrics_runs_without_crashing(converted):
    _, out_path = converted
    res = hitmetrics.analyze(out_path)
    assert "composite_score" in res
    assert res["metrics"]["n_melody_notes"] == 40


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
