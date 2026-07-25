"""Tests for scripts/expand_corpus.py -- the SheetSage/Billboard corpus builder.

These exercise the pure, deterministic pieces of the sampling frame (slug
normalisation, title/artist variant generation, the artist-compatibility rules,
variant-marker rejection, the Billboard wikitext parser for both row layouts,
the dataset filter funnel, and the matching + dedupe logic). No network and no
full Hooktheory.json load is required -- matching is tested against a tiny
synthetic index.
"""

import importlib.util
import os

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "expand_corpus", os.path.join(REPO, "scripts", "expand_corpus.py"))
ec = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ec)


# --------------------------------------------------------------------------
# normalisation
# --------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("Levitating", "levitating"),
    ("FourFiveSeconds", "fourfiveseconds"),
    ("Beyoncé", "beyonce"),
    ("Sam Smith & Normani", "sam-smith-and-normani"),
    ("Ke$ha", "kesha"),
    ("  Don't Stop  ", "don-t-stop"),
    ("R.E.M.", "r-e-m"),
])
def test_slugify(raw, expected):
    assert ec.slugify(raw) == expected


def test_compact_collapses_hyphens():
    assert ec.compact("jung-kook") == "jungkook"
    assert ec.compact(ec.slugify("Jung Kook")) == "jungkook"


def test_strip_parens_nested():
    assert ec.strip_parens("A Bar Song (Tipsy)") == "A Bar Song"
    assert ec.strip_parens("Mood (24kGoldn song)") == "Mood"


def test_title_variants_drops_parens_and_feat():
    v = ec.title_variants('"Wiggle (feat. Snoop Dogg)"')
    assert "wiggle" in v


def test_title_variants_slug_side_drops_feat_tail():
    v = ec.title_variants("right-round-feat-kesha", is_slug=True)
    assert "right-round" in v


def test_title_variants_leading_the():
    v = ec.title_variants("The Middle")
    assert "middle" in v


# --------------------------------------------------------------------------
# artist compatibility (F6)
# --------------------------------------------------------------------------

def test_artist_exact():
    assert ec.artist_compatible("madonna", "Madonna") == "artist_exact"


def test_artist_billboard_subset_featuring():
    # Hooktheory bundles the feature into its artist slug; Billboard names the
    # lead act -> lead act's tokens are a subset of the Hooktheory tokens.
    rule = ec.artist_compatible("jason-derulo-feat-snoop-dogg",
                                "Jason Derulo featuring Snoop Dogg")
    assert rule is not None


def test_artist_hooktheory_subset():
    # Hooktheory names only the lead act; Billboard credits a duo. The lead
    # act's tokens equal the Hooktheory tokens -> exact on that act.
    rule = ec.artist_compatible("the-weeknd", "The Weeknd and Ariana Grande")
    assert rule == "artist_exact"


def test_artist_hooktheory_subset_true():
    # genuine subset: Hooktheory tokens are a strict subset of one credited act
    rule = ec.artist_compatible("gaga", "Lady Gaga")
    assert rule == "artist_hooktheory_subset"


def test_artist_compact_dotted_initialisms():
    assert ec.artist_compatible("rem", "R.E.M.") == "artist_compact"
    assert ec.artist_compatible("one-republic", "OneRepublic") == "artist_compact"


def test_artist_no_false_positive_generic_tokens():
    # completely different artists must not match even though both are people
    assert ec.artist_compatible("taylor-swift", "Kanye West") is None


def test_artist_stopwords_alone_do_not_match():
    assert ec.artist_compatible("the-band", "The Weeknd") is None


# --------------------------------------------------------------------------
# variant-marker rejection
# --------------------------------------------------------------------------

def test_rejects_remix_when_chart_is_original():
    assert ec.has_foreign_variant_marker("levitating-remix", "Levitating")


def test_keeps_song_when_marker_absent():
    assert not ec.has_foreign_variant_marker("levitating", "Levitating")


def test_keeps_marker_present_on_both_sides():
    # if the chart song itself is a "live" version, don't reject the live slug
    assert not ec.has_foreign_variant_marker("song-live", "Song (Live)")


# --------------------------------------------------------------------------
# Billboard wikitext parsing -- both row layouts
# --------------------------------------------------------------------------

OLD_LAYOUT = """
{| class="wikitable sortable"
|-
! No. !! Title !! Artist(s)
|-
|1 || "[[Old Town Road]]" || [[Lil Nas X]] featuring [[Billy Ray Cyrus]]
|-
|2 || "[[Bad Guy (Billie Eilish song)|Bad Guy]]" || [[Billie Eilish]]
|}
"""

NEW_LAYOUT = """
{| class="wikitable sortable"
|-
! scope="col" | No.
! scope="col" | Title
! scope="col" | Artist(s)
|-
| scope="row" | 1
| "[[Levitating (song)|Levitating]]" || [[Dua Lipa]]<!-- note -->
|-
| scope="row" | 2
| "[[Save Your Tears]]" || [[The Weeknd]] and [[Ariana Grande]]
|}
"""


def test_parse_old_layout():
    rows = ec.parse_yearend(OLD_LAYOUT, 2019)
    assert [r["rank"] for r in rows] == [1, 2]
    assert rows[0]["title"] == "Old Town Road"
    assert rows[0]["artist"].startswith("Lil Nas X")
    assert rows[1]["title"] == "Bad Guy"


def test_parse_new_layout():
    rows = ec.parse_yearend(NEW_LAYOUT, 2021)
    assert [r["rank"] for r in rows] == [1, 2]
    assert rows[0]["title"] == "Levitating"
    assert rows[0]["artist"] == "Dua Lipa"
    assert rows[1]["title"] == "Save Your Tears"


def test_parse_strips_cell_attributes():
    wt = ('{|\n|-\n| scope="row" | 1\n'
          '| "[[Stand by Me]]" || rowspan="2"| [[Ben E. King]]\n|}\n')
    rows = ec.parse_yearend(wt, 1961)
    assert rows[0]["artist"] == "Ben E. King"


# --------------------------------------------------------------------------
# dataset filter funnel (F1-F5)
# --------------------------------------------------------------------------

def _entry(tags, melody=3, harmony=2, num_beats=32, refined=True):
    beats = [0, 8, 16, 24, 32]
    times = [0.0, 4.0, 8.0, 12.0, 16.0]
    e = {
        "tags": list(tags),
        "split": "TRAIN",
        "hooktheory": {"artist": "x", "song": "y",
                       "urls": {"song": "u"}, "annotators": ["a"]},
        "youtube": {"duration": 100.0},
        "alignment": {"swing": "STRAIGHT"},
        "annotations": {
            "num_beats": num_beats,
            "meters": [{"beat": 0, "beats_per_bar": 4, "beat_unit": 4}],
            "keys": [{"beat": 0}],
            "melody": [{"onset": i, "offset": i + 1, "octave": 0,
                        "pitch_class": 0} for i in range(melody)],
            "harmony": [{"onset": 0, "offset": 4, "root_pitch_class": 0,
                         "root_position_intervals": [4, 3], "inversion": 0}
                        for _ in range(harmony)],
        },
    }
    if refined:
        e["alignment"]["refined"] = {"beats": beats, "times": times}
    return e


FULL_TAGS = ["AUDIO_AVAILABLE", "MELODY", "HARMONY", "REFINED_ALIGNMENT"]


def test_index_accepts_clean_entry():
    idx, counts = ec.build_index.__wrapped__ if False else (None, None)  # noqa
    data = {"good": _entry(FULL_TAGS)}
    index, counts = _build(data)
    assert "good" in index
    assert counts["F5_span"] == 1


def _build(data, tmp=None):
    """Run build_index against an in-memory dataset via a temp file."""
    import json
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(data, fh)
    try:
        return ec.build_index(path)
    finally:
        os.unlink(path)


def test_index_rejects_missing_tags():
    data = {"nomel": _entry(["AUDIO_AVAILABLE", "HARMONY", "REFINED_ALIGNMENT"])}
    index, counts = _build(data)
    assert index == {}
    assert counts["F1_tags"] == 0


def test_index_rejects_tempo_changes():
    data = {"tc": _entry(FULL_TAGS + ["TEMPO_CHANGES"])}
    index, counts = _build(data)
    assert index == {}


def test_index_rejects_short_span():
    data = {"short": _entry(FULL_TAGS, num_beats=8)}
    index, counts = _build(data)
    assert index == {}
    assert counts["F4_nonempty"] == 1
    assert counts["F5_span"] == 0


def test_index_rejects_missing_refined():
    data = {"nr": _entry(["AUDIO_AVAILABLE", "MELODY", "HARMONY"],
                         refined=False)}
    index, counts = _build(data)
    assert index == {}


def test_index_computes_notes_per_second():
    data = {"g": _entry(FULL_TAGS, melody=8)}
    index, _ = _build(data)
    ent = index["g"]
    assert ent["seconds"] == pytest.approx(16.0)
    assert ent["notes_per_second"] == pytest.approx(0.5)


# --------------------------------------------------------------------------
# matching + dedupe (F6/F7)
# --------------------------------------------------------------------------

def _idx_entry(eid, artist, song, notes, beats=32):
    return {
        "id": eid, "artist_slug": artist, "song_slug": song,
        "split": "TRAIN", "n_melody_notes": notes, "n_harmony_chords": 3,
        "num_beats": beats, "seconds": 20.0, "notes_per_second": 1.0,
        "beats_per_bar": 4, "n_meter_changes": 0, "n_key_changes": 0,
        "swing": "STRAIGHT", "n_annotators": 1, "youtube_duration": 100.0,
        "song_url": "u",
    }


def test_match_keeps_most_melody_notes_on_ties():
    index = {
        "a": _idx_entry("a", "dua-lipa", "levitating", notes=10),
        "b": _idx_entry("b", "dua-lipa", "levitating", notes=40),
    }
    chart = [{"year": 2021, "rank": 1, "title": "Levitating",
              "artist": "Dua Lipa"}]
    matched, unmatched, songs = ec.match_corpus(index, chart)
    assert len(matched) == 1
    assert matched[0]["entry"]["id"] == "b"          # more melody notes wins
    assert matched[0]["n_competing"] == 2


def test_match_records_unmatched():
    index = {"a": _idx_entry("a", "some-band", "obscure-b-side", notes=20)}
    chart = [{"year": 2021, "rank": 1, "title": "Levitating",
              "artist": "Dua Lipa"}]
    matched, unmatched, _ = ec.match_corpus(index, chart)
    assert matched == []
    assert len(unmatched) == 1


def test_match_dedupes_same_entry_across_chart_records():
    # one annotation, two chart-song records (different artist creditings)
    index = {"a": _idx_entry("a", "nsync", "song", notes=30)}
    chart = [
        {"year": 1999, "rank": 5, "title": "Song", "artist": "NSYNC"},
        {"year": 1999, "rank": 60, "title": "Song", "artist": "Alabama and NSYNC"},
    ]
    matched, _, _ = ec.match_corpus(index, chart)
    ids = [m["entry"]["id"] for m in matched]
    assert ids.count("a") == 1                       # deduped
    assert matched[0]["chart_rank"] == 5             # best rank kept


def test_match_rejects_variant_marker():
    index = {"a": _idx_entry("a", "dua-lipa", "levitating-remix", notes=30)}
    chart = [{"year": 2021, "rank": 1, "title": "Levitating",
              "artist": "Dua Lipa"}]
    matched, unmatched, _ = ec.match_corpus(index, chart)
    assert matched == []
    assert len(unmatched) == 1


# --------------------------------------------------------------------------
# era assignment + deterministic hold-out
# --------------------------------------------------------------------------

@pytest.mark.parametrize("year,era", [
    (1958, "1958_1969"), (1975, "1970_1979"), (1999, "1990_1999"),
    (2018, "2016_2020"), (2022, "2021_2022"),
])
def test_era_for(year, era):
    assert ec.era_for(year) == era


def test_holdout_is_deterministic_and_partitions():
    key = "levitating|dua-lipa"
    assert ec.holdout_split(key) == ec.holdout_split(key)
    assert ec.holdout_split(key) in ("fit", "holdout")
