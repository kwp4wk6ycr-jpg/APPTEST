# Theory-first melody analysis: design survey and architecture

*(Research write-up behind the v9 "quirk profile" effort — the remake of the app's
melody-analysis mode into a music-theory-based analyzer. Written 2026-07-22,
before implementation. The task decomposition lives at the end.)*

## 1. What the tool this replaces actually was

The v8-era analyzer is harmony-blind and theory-free. `extractMotifs` counts
chromatic-interval n-grams and IOI ratios — it knows a riff contains
`[0,-3,5,3,-5]` but not that this is 5̂–3̂–6̂–1̂–5̂ sung over a I–V–vi progression,
landing a chordal 9th on the downbeat. The fingerprint card compares global
aggregates (mean interval, syncopation index) against target ranges, so it can
only say "this riff is leapier than the norm" — never "this riff's leaps are
chord-arpeggiations of the underlying 7th chords" or "the b7 keeps appearing
over the I chord." The harmony overlay is a first-order Markov chain over roman
numerals with no melody linkage at all. The single biggest structural gap:
melody and harmony are analyzed as two unrelated streams, when the entire
question "what intervals over what chords" lives in their interaction.

## 2. The decisive data finding

The repo retains `data/theorytab_raw/` (109 section files; 6,724 note events of
which 142 are rests → 6,582 sounded notes; 1,430 chords), and the raw Theorytab
JSON is already a music-theory annotation, not audio-derived guesswork:

- Melody notes stored as **scale degrees relative to the key** — including
  chromatic inflections: `1–7` plus `b6` (31×), `#7` (8), `#5` (6), `b3` (6),
  `#3` (6), `#1` (3), `b5` (3), `b1` (2), `#4` (1), `#2` (1). Explicit rests.
- Chords stored structurally: root scale degree, type (5=triad, 7, 9, 11, 13),
  inversion, applied dominants (30 `applied:5` chords), borrowed-mode
  annotations (`major` 33, `minor` 14, `dorian` 9, `harmonicMinor` 3,
  `phrygianDominant` 1), sus2/sus4, add9/add4/add6.
- Explicit key/scale per section, meter (incl. 6/8- and 12/8-family meters),
  tempo, and `swingFactor` (11 sections carry real swing values, 0.51–0.66).

The pre-v9 pipeline flattened all of this to MIDI pitches before analysis. The
architecture below inverts that: **the norm model is built from the
scale-degree/roman-numeral layer directly**, and imported MIDI riffs are lifted
*into* that representation (key-finding → scale-degree annotation → chord
alignment) rather than the corpus being flattened *out* of it. This mirrors how
Temperley & de Clercq's rock-corpus statistics were computed — the canonical
precedent for the approach.

## 3. Methods surveyed, by musical dimension

### A. Melody-over-harmony conditionals (the core)

- **Scale-degree-given-chord distributions** `P(sd | chord)`: the foundational
  object. Deviation lives in specific cells — b7 over I (Mixolydian), #4 over
  IV (Lydian), b3 over I (blues), 4̂ held over V. Quirks come out in theory
  vocabulary with evidence counts, not opaque feature deltas. Precedent:
  Temperley & de Clercq (JNMR 2013; Popular Music 2011).
- **Non-chord-tone taxonomy and treatment**: every note against its sounding
  chord is a chord tone (with factor: root/3rd/5th/7th/9th/…) or a *named* NCT
  — passing, neighbor, appoggiatura, escape, suspension/retardation,
  anticipation, pedal — defined by approach/resolution intervals and metrical
  placement. Rule-based classifiers are established (ISMIR 2018 automated
  harmonic analysis; DNN variants exist but are black boxes and were ruled
  out). The genre signal is the *treatment profile* — including **unresolved**
  tensions as a first-class category (much current pop leaves 4ths/9ths
  hanging).
- **Modal inflection detection**: aggregate chromatic scale-degree usage +
  borrowed-chord vocabulary into a mode inference (Mixolydian, Dorian,
  harmonic-minor, Phrygian, blues inflections). The corpus's `borrowed` field
  gives the harmonic side for free.

### B. Quantifying deviation-from-norm (expectancy)

- **IDyOM / multiple-viewpoint modeling** (Pearce; Conklin & Witten 1995): the
  strongest single framework. Variable-order Markov (PPM) models over *linked*
  viewpoints (`sd × chordFunction`, `interval × metricalPosition`, contour, IOI
  class), trained on the corpus, output per-note **information content**
  (surprisal, bits) — literally "how unexpected is this note given the norm,"
  localized to exact notes, with the responsible viewpoint identifying the
  quirk *type*. The same machinery generates in a style (Conklin 2003), so
  analysis and generation share one model.
- **Narmour / Schellenberg / Huron principles** (post-skip reversal, gap-fill,
  step inertia): weaker than IDyOM but each violation has a *name* — good UI
  material.

### C. Structural reduction

- **GTTM / Schenkerian-lite**: per-note structural weight (metrical weight +
  chord-tone status + duration) splits every quirk into **skeleton quirks**
  (the underlying line is unusual) vs **surface quirks** (ornamentation habits
  over a normal skeleton). This distinction is the difference between imitating
  a style and copying a melody.
- **Contour typology**: per-phrase arch classes / Parsons statistics vs corpus
  phrase-shape frequencies (upgrade over the single whole-track `arch_score`).

### D. Rhythm (beyond one syncopation number)

- **Metrical-position histograms**: onset probability per 16th-grid position
  (Palmer & Krumhansl hierarchy), conditioned by phrase position; per-cell
  riff-vs-norm comparison localizes *where in the bar* the style lives.
- **Syncopation battery, typed**: Longuet-Higgins & Lee *and* Weighted
  Note-to-Beat Distance (they disagree informatively); each syncopation event
  typed **anticipation** (early, tied over the beat) vs **hesitation** (late) —
  more genre-diagnostic than the amount.
- **Nearly-even grouping templates**: tresillo 3+3+2 (the rhythmic signature of
  the last decade of pop — SMC 2024 Billboard corpus study), son clave, dembow,
  3+3+3+3+2+2, matched by IOI-template similarity, reported by *name*.
- **Harmonic anticipation, swing, cross-rhythm**: onset-vs-chord-change offset
  distribution; swing norm from the corpus `swingFactor` field; onset
  autocorrelation for 3-against-2.

### E. Idiom/schema mining

Gjerdingen's galant schemata as the model: genre competence is a vocabulary of
stock scale-degree/harmony frames with characteristic metrical placement. The
pop analog: mine recurring `(sd sequence, chord context, metrical position)`
frames from the corpus; report which frames a riff uses — or conspicuously
avoids. This is the theory-grounded upgrade of `extractMotifs`: same n-gram
machinery over scale-degree-with-harmony tuples instead of chromatic intervals,
which auto-merges transposed/reharmonized statements and separates identical
intervals over different harmony. FANTASTIC's m-type "second-order features"
(Müllensiefen) formalize the corpus-referenced statistics.

### F. Ruled out

Deep-learning analyzers (AnalysisGNN etc.) — black boxes, no training data
here, violate the project's explainability rule. jSymbolic-style mega feature
sets — global aggregates without the conditional structure that answers "over
what chords."

## 4. The statistics of "quirk," done honestly (n=22)

Dirichlet-smoothed conditional distributions with hierarchical backoff
(sd-given-chord-quality backs off to sd-given-anything); deviations reported as
**log-odds ratios with confidence intervals**, surfaced only above both a
significance and an effect-size floor; every quirk carries its evidence counts
(`b7-over-I: 12/31 riff notes vs 41/2210 corpus — log-odds +3.2`). Same
discipline as `targets_v8_dispersion.py`: no invented constants, provenance on
every number.

## 5. Analysis → generation mapping

| Quirk type | Generation mechanism |
|---|---|
| sd-over-chord cell (b7 over I) | Bias degree choice when that chord sounds |
| NCT treatment habit (unresolved 9ths) | NCT insertion/resolution rules in phrase construction |
| Modal inflection (Dorian 6) | Scale substitution + borrowed-chord unlock |
| Rhythm template (tresillo) | Onset-grid template for phrase rhythms |
| Syncopation type (anticipation-heavy) | Pre-beat onset shifting with tie-over |
| Schema/motif frame | Quote machinery lifted to scale-degree space |
| Contour signature | Leap-continuation bias in phrase building |

Each quirk becomes a toggleable, weighted control (the theory-level analog of
the detected-motifs panel), scored via quirk-conditional soft targets (a
conditional generalization of `blendTargets`), with the dual
universal-vs-styled readout preserved.

## 6. Tiering

1. **Tier 1** (prerequisite for everything): corpus alignment from
   `theorytab_raw`, riff lifting, NCT classification, sd-over-chord
   conditionals with honest statistics.
2. **Tier 2**: rhythm battery + typed syncopation + named templates;
   scale-degree-space schema mining replacing chromatic n-grams.
3. **Tier 3**: multiple-viewpoint PPM surprisal curves; structural-vs-surface
   quirk splitting via reduction.

## Key sources

- Pearce, IDyOM — http://mtpearce.github.io/idyom/ ; Topics in Cognitive
  Science 2012 — https://onlinelibrary.wiley.com/doi/10.1111/j.1756-8765.2012.01214.x ;
  IDyOMpy — https://www.sciencedirect.com/science/article/abs/pii/S0165027024002929
- Conklin & Witten 1995, multiple viewpoints —
  https://www.ehu.eus/cs-ikerbasque/conklin/papers/jnmr95.pdf ; Conklin 2003,
  generation — https://www.ehu.eus/cs-ikerbasque/conklin/papers/aisb03.pdf
- Temperley & de Clercq — JNMR 2013
  https://www.tandfonline.com/doi/full/10.1080/09298215.2013.788039 ; Popular
  Music 2011 https://davidtemperley.com/wp-content/uploads/2015/11/declercq-temperley-pm11.pdf
- Gómez et al., syncopation measures —
  https://research.cs.queensu.ca/home/daver/Pubs/MyPDF/MeasureSycopa.pdf ;
  comparison study —
  https://www.researchgate.net/publication/279235158 ; SynPy toolkit —
  https://www.researchgate.net/publication/344730580
- SMC 2024 tresillo Billboard study —
  https://www.lsv.uni-saarland.de/wp-content/uploads/2025/07/SMC2024_Tresillo.pdf
- ISMIR 2018 automated harmonic analysis (NCT labeling) —
  https://archives.ismir.net/ismir2018/paper/000283.pdf
- FANTASTIC (Müllensiefen) —
  https://studylib.net/doc/9769474/fantastic--a-feature-analysis-toolbox-for-corpus ;
  modern Python reimplementation — https://libraries.io/pypi/melody-features
- Galant schemata (Gjerdingen; Rabinovitch & Carter-Enyi) —
  https://viva.pressbooks.pub/openmusictheory/chapter/galant-schemas/ ;
  https://mtosmt.org/issues/mto.24.30.1/mto.24.30.1.rabinovitch_carter-enyi.html

## The pinned aligned-record contract (all modules consume this)

```
{ sd, inflection,        // diatonic degree 1-7 + chromatic alteration in semitones (b6 -> sd 6, inflection -1)
  pc, octave, bar, beatInBar, durBeats, isRest,
  chordRootSd, chordType, chordInversion, chordBorrowed, chordApplied,   // sounding chord at onset
  intervalAboveChordRoot,        // melody degree relative to chord root
  isChordTone, chordFactor }     // root/3rd/5th/7th/9th... or NCT (filled by nct_classify)
```

## Task decomposition

Wave 1 (parallel, Python): T1 `corpus_align.py`, T2 `riff_lift.py`,
T3 `nct_classify.py`. Wave 2: T4 `norm_model.py` (conditionals + deviation
engine), T5 `rhythm_analysis.py`, T6 `schema_mine.py`. Wave 3: T7
`ppm_surprisal.py`, T8 `reduction.py`. Wave 4: T9 `quirk_profile.py` (unified
schema). Wave 5: T10 build-injection, T11 JS port, T12 UI, T13 generation
wiring (template edits serialized, not parallel). Wave 6: parity extension +
live-browser verification + docs + commit.
