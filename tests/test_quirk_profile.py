#!/usr/bin/env python3
"""
tests/test_quirk_profile.py -- acceptance gate for scripts/quirk_profile.py
(Wave 4 of the v9 theory-first analyzer; reports/theory_analysis_design.md
section 5). quirk_profile.analyze_riff / analyze_midi_file unifies all five
analysis layers (norm_model deviations, rhythm_analysis, schema_mine,
ppm_surprisal, reduction) into ONE ranked quirk-profile object with a stable
JSON schema -- the contract the app (Wave 5) and generator consume.

Covers, each verified with real values (not self-reported claims):

  a) Full run on data/track_v8.mid: a coherent ranked profile drawing from
     ALL FOUR dimensions (melody_harmony / rhythm / schema / expectancy),
     with the b7 / 6-over-bVII signal that norm_model AND ppm_surprisal
     independently flag appearing near the top, and structural/surface
     tags attached where applicable.
  b) Determinism: the profile for track_v8 is byte-identical (JSON,
     sort_keys) across two independent runs.
  c) Schema round-trip: json.loads(json.dumps(profile)) == profile, and a
     documented schemaVersion is present.
  d) Every quirk maps to exactly one non-empty generationMechanism (one of
     the design-doc section-5 mechanisms).
  e) Riff-specificity: data/track_v3.mid yields a sensibly different top
     ranking -- the profile is riff-specific, not constant.
  f) Every quirk record carries the full contract field set.

Run: python3 tests/test_quirk_profile.py       (also collectable by pytest)
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
import quirk_profile as qp  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACK_V8 = os.path.join(ROOT, "data", "track_v8.mid")
TRACK_V3 = os.path.join(ROOT, "data", "track_v3.mid")

# The frozen contract: every quirk record carries these universal fields.
# ('detail' is an optional, dimension-specific enrichment -- currently only
# expectancy quirks add it -- so it is deliberately NOT in the required set.)
REQUIRED_QUIRK_FIELDS = {
    "id", "rank", "dimension", "name", "cell", "kind",
    "effectSize", "evidence", "significant", "structuralOrSurface",
    "generationMechanism", "sourceLayer",
}
DIMENSIONS = {"melody_harmony", "rhythm", "schema", "expectancy"}


def _profile_v8():
    return qp.analyze_midi_file(TRACK_V8)


def test_full_run_all_dimensions():
    """(a) A coherent ranked profile spanning all four dimensions, with the
    b7/6-over-bVII signal near the top."""
    p = _profile_v8()
    quirks = p["quirks"]
    assert quirks, "profile has no quirks"

    dims_present = {x["dimension"] for x in quirks}
    assert DIMENSIONS <= dims_present, (
        "missing dimensions: %s" % (DIMENSIONS - dims_present))

    # The b7 / 6-over-bVII melodic-harmony signal (independently flagged by
    # norm_model AND ppm_surprisal) must surface in the top slice.
    top = quirks[:15]
    names = " | ".join(x["name"].lower() for x in top)
    assert ("b7" in names) or ("bvii" in names), (
        "expected b7/bVII signal in top 15; got: %s" % names)

    # Structural/surface tagging is attached to note-mappable quirks.
    tags = {x["structuralOrSurface"] for x in quirks}
    assert {"structural", "surface"} & tags, (
        "no structural/surface tags present: %s" % tags)

    print("  (a) dimensions present:", sorted(dims_present))
    print("      total quirks:", len(quirks),
          "significant:", sum(1 for x in quirks if x["significant"]))
    print("      top 5:", [x["name"] for x in top[:5]])


def test_determinism():
    """(b) Byte-identical across two runs."""
    s1 = json.dumps(_profile_v8(), sort_keys=True)
    s2 = json.dumps(_profile_v8(), sort_keys=True)
    assert s1 == s2, "profile not deterministic across runs"
    print("  (b) determinism: identical (%d bytes)" % len(s1))


def test_schema_round_trip():
    """(c) json round-trip identity + a schemaVersion field."""
    p = _profile_v8()
    assert p.get("schemaVersion"), "missing schemaVersion"
    rt = json.loads(json.dumps(p))
    assert rt == p, "profile does not survive a JSON round-trip"
    print("  (c) schemaVersion:", p["schemaVersion"], "round-trip: OK")


def test_every_quirk_has_generation_mechanism():
    """(d) No quirk has an empty/unmapped generation mechanism."""
    p = _profile_v8()
    missing = [x for x in p["quirks"] if not x.get("generationMechanism")]
    assert not missing, "%d quirks lack a generationMechanism" % len(missing)
    mechs = sorted({x["generationMechanism"] for x in p["quirks"]})
    print("  (d) all %d quirks mapped; distinct mechanisms: %d"
          % (len(p["quirks"]), len(mechs)))


def test_quirk_record_fields():
    """(f) Every quirk carries the full contract field set."""
    p = _profile_v8()
    for x in p["quirks"]:
        assert REQUIRED_QUIRK_FIELDS <= set(x.keys()), (
            "quirk %r missing fields: %s"
            % (x.get("name"), REQUIRED_QUIRK_FIELDS - set(x.keys())))
        assert x["dimension"] in DIMENSIONS, "bad dimension %r" % x["dimension"]
    print("  (f) all quirk records carry the %d contract fields"
          % len(REQUIRED_QUIRK_FIELDS))


def test_riff_specificity():
    """(e) A different riff yields a sensibly different top ranking."""
    p8 = _profile_v8()
    p3 = qp.analyze_midi_file(TRACK_V3)
    t8 = [x["name"] for x in p8["quirks"][:5]]
    t3 = [x["name"] for x in p3["quirks"][:5]]
    assert t8 != t3, "track_v3 and track_v8 have identical top-5 quirks"
    print("  (e) track_v8 top5:", t8)
    print("      track_v3 top5:", t3)


def _run_all():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            print(name)
            fn()
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    _run_all()
