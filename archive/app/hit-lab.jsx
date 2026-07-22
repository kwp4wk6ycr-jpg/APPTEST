import React, { useState, useRef, useCallback } from "react";

// ============================================================
// TARGETS — corpus-calibrated (targets_v6.py, 22-song Hooktheory-Theorytab
// corpus, n=22, [p20,p80] ranges — see reports/targets_v6_diff.md for
// per-metric confidence; tempo/density/hookLag/hookOcc/duration kept at
// v4 literature/csv values, see targets_v6.py header for why)
// ============================================================
const TARGETS = {
  pct_stepwise: { lo: 0.67, hi: 0.77, label: "Stepwise / repeat motion", unit: "%", fmt: v => (v * 100).toFixed(0) + "%" },
  pct_repeat: { lo: 0.24, hi: 0.43, label: "Repeated notes", unit: "%", fmt: v => (v * 100).toFixed(0) + "%" },
  range: { lo: 19, hi: 28, label: "Pitch range", unit: "st", fmt: v => v.toFixed(0) + " st" },
  meanIv: { lo: 1.83, hi: 2.41, label: "Mean interval size", unit: "st", fmt: v => v.toFixed(2) + " st" },
  leaps: { lo: 29, hi: 67, label: "Signature leaps (>=5st)", unit: "", fmt: v => v.toFixed(0) },
  arch: { lo: -0.12, hi: 0.27, label: "Arch contour score", unit: "", fmt: v => v.toFixed(2) },
  sync: { lo: 0.22, hi: 0.35, label: "Syncopation index", unit: "", fmt: v => v.toFixed(2) },
  tempo: { lo: 99, hi: 122, label: "Tempo", unit: "BPM", fmt: v => v.toFixed(0) + " bpm" },
  density: { lo: 1.5, hi: 5.0, label: "Melody density", unit: "/s", fmt: v => v.toFixed(2) + "/s" },
  surprise: { lo: 3.14, hi: 4.41, label: "Chord surprise", unit: "bits", fmt: v => v.toFixed(2) + " b" },
  chords: { lo: 4, hi: 6, label: "Unique chords", unit: "", fmt: v => v.toFixed(0) },
  chromatic: { lo: 0.00, hi: 0.89, label: "Chromatic share", unit: "%", fmt: v => (v * 100).toFixed(0) + "%" },
  hookLag: { lo: 0, hi: 15, label: "Time to first hook", unit: "s", fmt: v => v.toFixed(1) + "s" },
  hookOcc: { lo: 3, hi: 99, label: "Hook occurrences", unit: "", fmt: v => v.toFixed(0) },
  duration: { lo: 150, hi: 220, label: "Duration", unit: "s", fmt: v => (v / 60).toFixed(0) + ":" + String(Math.round(v % 60)).padStart(2, "0") },
};
const METRIC_ORDER = ["tempo", "duration", "pct_stepwise", "pct_repeat", "range", "meanIv", "leaps", "arch", "sync", "density", "surprise", "chords", "chromatic", "hookLag", "hookOcc"];

// Empirical prior (data/chord_prior_2020s.json unigram, 38,686-song
// Chordonomicon-derived; hitmetrics.py's CHORD_PRIOR default as of targets_v6),
// not a hand-guess -- see hitmetrics.py's _load_default_chord_prior() comment.
const CHORD_PRIOR = { I: 0.2192, V: 0.1814, IV: 0.0976, iii: 0.0727, i: 0.0687, vi: 0.0640, II: 0.0616, bIII: 0.0496, v: 0.0487, ii: 0.0372, bVI: 0.0289, bVII: 0.0282, iv: 0.0132, VII: 0.0112, other: 0.0098, III: 0.0082 };
const surpriseBits = c => -Math.log2(CHORD_PRIOR[c] ?? CHORD_PRIOR.other);
const DIATONIC = new Set(["I", "ii", "iii", "IV", "V", "vi"]);

const CHORD_TONES = {
  I: [0, 4, 7], ii: [2, 5, 9], iii: [4, 7, 11], IV: [5, 9, 0], V: [7, 11, 2],
  vi: [9, 0, 4], bVII: [10, 2, 5], iv: [5, 8, 0], bVI: [8, 0, 3], bIII: [3, 7, 10],
};
// Widened from 3->6 options each (was the main cause of every generated
// candidate sounding alike -- see below, root/hook-anchor were also fixed
// starting values, not randomized, which compounded it).
const CHORD_LOOPS = [
  ["I", "V", "vi", "IV"], ["vi", "IV", "I", "V"], ["I", "vi", "IV", "V"],
  ["vi", "V", "IV", "V"], ["I", "IV", "vi", "V"], ["I", "V", "IV", "V"],
];
const VERSE_LOOPS = [
  ["vi", "IV", "I", "bVII"], ["vi", "bVI", "I", "bVII"], ["ii", "IV", "I", "V"],
  ["I", "V", "ii", "IV"], ["vi", "ii", "IV", "V"], ["I", "bVII", "IV", "I"],
];
// pre-chorus and bridge loops -- previously hardcoded to one fixed
// progression each regardless of seed (see generateCandidate()).
const PRE_LOOPS = [
  ["IV", "IV", "V", "V"], ["ii", "ii", "V", "V"], ["vi", "IV", "V", "V"],
];
const BRIDGE_LOOPS = [
  ["iv", "bVII", "I", "V"], ["vi", "bVI", "bVII", "V"], ["ii", "iv", "I", "V"],
];

function seededRandom(seed) {
  let s = seed;
  return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
}

// ============================================================
// GENERATOR — parametric, literature-shaped
// ============================================================
// Common pop keys, root pitch classes within one octave of C4 -- was
// hardcoded to 60 (C4) always, so every candidate was in the same key
// regardless of seed. Purely a transposition set (chord/scale math below
// stays major-key-relative, matching hitmetrics.py's own mode-agnostic
// roman-numeral convention -- see data/chord_prior_2020s.json's _meta).
const ROOTS = [60, 62, 64, 65, 67, 69, 61, 63];

function generateCandidate(rng, tempo) {
  const root = ROOTS[Math.floor(rng() * ROOTS.length)];
  const chorusLoop = CHORD_LOOPS[Math.floor(rng() * CHORD_LOOPS.length)];
  const verseLoop = VERSE_LOOPS[Math.floor(rng() * VERSE_LOOPS.length)];
  // pre/bridge loops were hardcoded (every candidate used the identical
  // ["IV","IV","V","V"] pre-chorus and ["iv","bVII","I","V"] bridge,
  // regardless of seed) -- same sameness bug as the fixed root/hookAnchor
  // above, one layer over. Now picked from small pools like chorus/verse.
  const preLoop = PRE_LOOPS[Math.floor(rng() * PRE_LOOPS.length)];
  const bridgeLoop = BRIDGE_LOOPS[Math.floor(rng() * BRIDGE_LOOPS.length)];
  const sections = [
    { name: "chorus_open", bars: 8, loop: chorusLoop, isHook: true },
    { name: "verse1", bars: 8, loop: verseLoop, isHook: false },
    { name: "pre1", bars: 4, loop: preLoop, isHook: false },
    { name: "chorus1", bars: 8, loop: chorusLoop, isHook: true },
    { name: "verse2", bars: 8, loop: verseLoop, isHook: false },
    { name: "pre2", bars: 4, loop: preLoop, isHook: false },
    { name: "chorus2", bars: 8, loop: chorusLoop, isHook: true },
    { name: "bridge", bars: 8, loop: bridgeLoop, isHook: false },
    { name: "chorus3", bars: 8, loop: chorusLoop, isHook: true },
  ];

  // hook: arch contour, mostly stepwise, one signature leap
  const scale = [0, 2, 4, 5, 7, 9, 11];
  const leapSize = [5, 7][Math.floor(rng() * 2)];
  const leapAt = 3 + Math.floor(rng() * 2);
  const hookLen = 8 + Math.floor(rng() * 4);
  // hook starting scale degree -- was hardcoded to 7 (the 5th) always, the
  // other big contributor to every candidate sounding the same regardless
  // of seed. Now picked from a few common hook-opening degrees (root,
  // third, fifth, sixth).
  const hookAnchor = [0, 4, 7, 9][Math.floor(rng() * 4)];
  let deg = hookAnchor;
  const hookDegs = [deg];
  for (let i = 1; i < hookLen; i++) {
    if (i === leapAt) deg += leapSize === 7 ? 4 : 3;
    else if (i > hookLen * 0.55) deg -= rng() < 0.75 ? 1 : 0;
    else deg += rng() < 0.7 ? (rng() < 0.5 ? 1 : 0) : (rng() < 0.5 ? -1 : 2);
    hookDegs.push(deg);
  }
  const degToPitch = d => {
    const oct = Math.floor(d / 7), idx = ((d % 7) + 7) % 7;
    return root + scale[idx] + oct * 12;
  };
  const beatUnit = 60 / tempo;
  const rhythmOffsets = [];
  let t = 0;
  for (let i = 0; i < hookLen; i++) {
    rhythmOffsets.push(t);
    t += rng() < 0.3 ? 0.75 : rng() < 0.5 ? 0.5 : 1.0;
  }
  const hookPhrase = hookDegs.map((d, i) => ({ pitch: degToPitch(d), beat: rhythmOffsets[i] }));

  // verse: low, on-grid, stepwise -- start degree was hardcoded to 0
  // (tonic) always, same fix as hookAnchor above.
  let vdeg = [-1, 0, 2][Math.floor(rng() * 3)];
  const verseDegs = [vdeg];
  for (let i = 1; i < hookLen; i++) {
    vdeg += rng() < 0.75 ? (rng() < 0.5 ? 1 : -1) : 0;
    vdeg = Math.max(-2, Math.min(3, vdeg));
    verseDegs.push(vdeg);
  }
  const versePhrase = verseDegs.map((d, i) => ({ pitch: degToPitch(d), beat: rhythmOffsets[i] * 0.9 }));

  // pre-chorus and bridge previously had NO melody at all -- every
  // generated candidate was instrumental (chords only) for those sections,
  // regardless of seed, because the section-building loop below only ever
  // wrote notes for isHook/verse sections. pre: rising build (tension into
  // the chorus, mirrors scripts/compose_v6.py's PRE design intent).
  let pdeg = hookAnchor - 3;
  const preDegs = [pdeg];
  for (let i = 1; i < hookLen; i++) {
    pdeg += rng() < 0.8 ? 1 : 0;
    preDegs.push(pdeg);
  }
  const prePhrase = preDegs.map((d, i) => ({ pitch: degToPitch(d), beat: rhythmOffsets[i] * 0.9 }));

  // bridge: dips low then climbs back -- distinct color from hook/verse,
  // mirrors compose_v6.py's BRIDGE dip-then-rise design intent.
  let bdeg = -2;
  const bridgeDegs = [bdeg];
  for (let i = 1; i < hookLen; i++) {
    if (i < hookLen * 0.4) bdeg -= rng() < 0.6 ? 1 : 0;
    else bdeg += rng() < 0.7 ? 1 : 0;
    bridgeDegs.push(bdeg);
  }
  const bridgePhrase = bridgeDegs.map((d, i) => ({ pitch: degToPitch(d), beat: rhythmOffsets[i] }));

  // build melody + chord events
  const melody = [], chords = [];
  let barI = 0;
  for (const sec of sections) {
    for (let b = 0; b < sec.bars; b++) {
      const barStart = (barI + b) * 4 * beatUnit;
      const chordName = sec.loop[b % sec.loop.length];
      chords.push({ start: barStart, end: barStart + 4 * beatUnit, chord: chordName, section: sec.name });
    }
    if (sec.isHook || sec.name.startsWith("verse") || sec.name.startsWith("pre") || sec.name === "bridge") {
      const phrase = sec.isHook ? hookPhrase
        : sec.name.startsWith("verse") ? versePhrase
        : sec.name.startsWith("pre") ? prePhrase
        : bridgePhrase;
      const repeats = Math.floor(sec.bars / 2);
      for (let r = 0; r < repeats; r++) {
        const t0 = (barI + r * 2) * 4 * beatUnit;
        for (const n of phrase) {
          melody.push({ pitch: n.pitch, start: t0 + n.beat * beatUnit, dur: 0.3, section: sec.name, isHook: sec.isHook });
        }
      }
    }
    barI += sec.bars;
  }
  const duration = barI * 4 * beatUnit;
  return { melody, chords, tempo, duration, hookLeapSize: leapSize };
}

// ============================================================
// SCORER
// ============================================================
function scoreCandidate(cand) {
  const { melody, chords, tempo, duration } = cand;
  const mel = [...melody].sort((a, b) => a.start - b.start);
  const ivs = [];
  for (let i = 1; i < mel.length; i++) ivs.push(mel[i].pitch - mel[i - 1].pitch);
  const absIv = ivs.map(Math.abs);
  const pitches = mel.map(n => n.pitch);

  const pct_stepwise = absIv.length ? absIv.filter(v => v <= 2).length / absIv.length : 0;
  const pct_repeat = absIv.length ? absIv.filter(v => v === 0).length / absIv.length : 0;
  const range = pitches.length ? Math.max(...pitches) - Math.min(...pitches) : 0;
  const meanIv = absIv.length ? absIv.reduce((a, b) => a + b, 0) / absIv.length : 0;
  const leaps = new Set(absIv.filter(v => v >= 5)).size;

  // arch score across hook phrases only
  const hookNotes = mel.filter(n => n.isHook);
  let archSum = 0, archCount = 0;
  let phraseStart = 0;
  for (let i = 1; i <= hookNotes.length; i++) {
    if (i === hookNotes.length || hookNotes[i].start - hookNotes[i - 1].start > 1.0) {
      const seg = hookNotes.slice(phraseStart, i);
      if (seg.length >= 4) {
        const mid = Math.floor(seg.length / 2);
        const rise = seg[mid].pitch - seg[0].pitch, fall = seg[seg.length - 1].pitch - seg[mid].pitch;
        archSum += rise > 0 && fall < 0 ? 1 : rise < 0 && fall > 0 ? -1 : 0;
        archCount++;
      }
      phraseStart = i;
    }
  }
  const arch = archCount ? archSum / archCount : 0;

  // syncopation: LHL-style weighted, 16th grid
  const W = [4, 0, 1, 0, 2, 0, 1, 0, 3, 0, 1, 0, 2, 0, 1, 0];
  const beatLen = 60 / tempo, six = beatLen / 4;
  const onsetPositions = new Set(mel.map(n => Math.round(n.start / six)));
  let syncEvents = 0;
  for (const pos of onsetPositions) {
    const w = W[((pos % 16) + 16) % 16];
    if (w >= 4) continue;
    let nxt = pos + 1, found = false;
    for (let k = 1; k <= 16; k++) {
      if (W[((pos + k) % 16 + 16) % 16] > w) { nxt = pos + k; found = true; break; }
    }
    if (found && !onsetPositions.has(nxt)) syncEvents += (4 - w) / 4;
  }
  const sync = onsetPositions.size ? syncEvents / onsetPositions.size : 0;

  const density = duration ? mel.length / duration : 0;

  const surprises = chords.map(c => surpriseBits(c.chord));
  const surprise = surprises.length ? surprises.reduce((a, b) => a + b, 0) / surprises.length : 0;
  const uniqueChords = new Set(chords.map(c => c.chord)).size;
  const chromatic = chords.length ? chords.filter(c => !DIATONIC.has(c.chord)).length / chords.length : 0;

  // hook detection: most-repeated 5-gram of intervals
  let hookLag = duration, hookOcc = 0;
  if (mel.length >= 8) {
    const grams = new Map();
    for (let i = 0; i < ivs.length - 4; i++) {
      const key = ivs.slice(i, i + 5).join(",");
      if (!grams.has(key)) grams.set(key, []);
      grams.get(key).push(mel[i].start);
    }
    let best = null, bestCount = -1;
    for (const [key, times] of grams) {
      const dedup = [];
      for (const t of [...times].sort((a, b) => a - b)) {
        if (!dedup.length || t - dedup[dedup.length - 1] >= 2.0) dedup.push(t);
      }
      if (dedup.length > bestCount || (dedup.length === bestCount && dedup[0] < (best?.[0] ?? Infinity))) {
        bestCount = dedup.length; best = dedup;
      }
    }
    if (best) { hookLag = best[0]; hookOcc = best.length; }
  }

  const values = { pct_stepwise, pct_repeat, range, meanIv, leaps, arch, sync, tempo, density, surprise, chords: uniqueChords, chromatic, hookLag, hookOcc, duration };
  const scores = {};
  for (const k of METRIC_ORDER) {
    const t = TARGETS[k], v = values[k];
    if (v >= t.lo && v <= t.hi) scores[k] = 1;
    else {
      const span = t.hi > t.lo ? t.hi - t.lo : 1;
      const dist = v < t.lo ? t.lo - v : v - t.hi;
      scores[k] = Math.max(0, 1 - dist / span);
    }
  }
  const composite = METRIC_ORDER.reduce((a, k) => a + scores[k], 0) / METRIC_ORDER.length;
  return { values, scores, composite };
}

// ============================================================
// AUDIO PLAYBACK
// ============================================================
function playCandidate(cand, audioCtxRef, oscListRef) {
  if (!audioCtxRef.current) audioCtxRef.current = new (window.AudioContext || window.webkitAudioContext)();
  const ctx = audioCtxRef.current;

  // stop all currently playing oscillators
  if (oscListRef.current) {
    for (const osc of oscListRef.current) {
      try { osc.stop(); } catch (e) {}
    }
  }
  oscListRef.current = [];

  const now = ctx.currentTime;
  const gainMaster = ctx.createGain();
  gainMaster.gain.value = 0.18;
  gainMaster.connect(ctx.destination);

  const midiToFreq = m => 440 * Math.pow(2, (m - 69) / 12);
  for (const n of cand.melody) {
    const osc = ctx.createOscillator(), g = ctx.createGain();
    osc.type = "triangle";
    osc.frequency.value = midiToFreq(n.pitch);
    g.gain.setValueAtTime(0, now + n.start);
    g.gain.linearRampToValueAtTime(0.9, now + n.start + 0.02);
    g.gain.exponentialRampToValueAtTime(0.001, now + n.start + n.dur);
    osc.connect(g); g.connect(gainMaster);
    osc.start(now + n.start); osc.stop(now + n.start + n.dur + 0.05);
    oscListRef.current.push(osc);
  }
  for (const c of cand.chords) {
    for (const semi of CHORD_TONES[c.chord]) {
      const osc = ctx.createOscillator(), g = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = midiToFreq(48 + semi);
      g.gain.setValueAtTime(0, now + c.start);
      g.gain.linearRampToValueAtTime(0.12, now + c.start + 0.05);
      g.gain.exponentialRampToValueAtTime(0.001, now + c.end - 0.02);
      osc.connect(g); g.connect(gainMaster);
      osc.start(now + c.start); osc.stop(now + c.end);
      oscListRef.current.push(osc);
    }
  }
}

// ============================================================
// PIANO ROLL
// ============================================================
function PianoRoll({ candidate }) {
  if (!candidate) return null;
  const { melody, chords, duration } = candidate;
  const pitches = melody.map(n => n.pitch);
  const minP = pitches.length ? Math.min(...pitches) - 2 : 60;
  const maxP = pitches.length ? Math.max(...pitches) + 2 : 72;
  const W = 900, H = 220, padL = 4;
  const xScale = t => padL + (t / duration) * (W - padL * 2);
  const yScale = p => H - ((p - minP) / (maxP - minP)) * H;
  const rowH = H / (maxP - minP);

  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: "block", background: "#0a0a09", borderRadius: 6 }}>
      {chords.map((c, i) => (
        <rect key={i} x={xScale(c.start)} y={0} width={xScale(c.end) - xScale(c.start)} height={H}
          fill={i % 2 === 0 ? "rgba(92,255,158,0.03)" : "rgba(92,255,158,0.06)"} />
      ))}
      {chords.filter((c, i) => i === 0 || c.chord !== chords[i - 1].chord).map((c, i) => (
        <text key={i} x={xScale(c.start) + 3} y={12} fontSize="9" fill="#5a5a54" fontFamily="JetBrains Mono, monospace">{c.chord}</text>
      ))}
      {melody.map((n, i) => (
        <rect key={i} x={xScale(n.start)} y={yScale(n.pitch)} width={Math.max(2, xScale(n.start + n.dur) - xScale(n.start) - 1)}
          height={Math.max(2, rowH - 1)} rx="1.5"
          fill={n.isHook ? "#5CFF9E" : "#8a8880"} opacity={n.isHook ? 1 : 0.65} />
      ))}
    </svg>
  );
}

// ============================================================
// MAIN APP
// ============================================================
export default function HitLab() {
  const [candidates, setCandidates] = useState([]);
  const [selected, setSelected] = useState(0);
  const [seed, setSeed] = useState(1);
  const [status, setStatus] = useState("idle");
  const [maxIter, setMaxIter] = useState(60);
  const audioCtxRef = useRef(null);
  const oscListRef = useRef([]);

  const generate = useCallback(() => {
    setStatus("generating");
    setTimeout(() => {
      const rng = seededRandom(seed);
      let best = null, bestScore = -1, tries = 0;
      const results = [];
      while (tries < maxIter) {
        const tempo = 99 + Math.floor(rng() * 23);
        const cand = generateCandidate(rng, tempo);
        const scored = scoreCandidate(cand);
        tries++;
        if (scored.composite > bestScore) { bestScore = scored.composite; best = { ...cand, ...scored, tries }; }
        if (scored.composite >= 0.98) { best = { ...cand, ...scored, tries }; break; }
      }
      results.push(best);
      // generate a small family: 4 more variants seeded differently, each also refined
      for (let f = 1; f <= 4; f++) {
        const rng2 = seededRandom(seed + f * 7919);
        let fBest = null, fScore = -1;
        for (let i = 0; i < Math.floor(maxIter / 3); i++) {
          const tempo = 99 + Math.floor(rng2() * 23);
          const cand = generateCandidate(rng2, tempo);
          const scored = scoreCandidate(cand);
          if (scored.composite > fScore) { fScore = scored.composite; fBest = { ...cand, ...scored, tries: i + 1 }; }
          if (scored.composite >= 0.98) break;
        }
        results.push(fBest);
      }
      results.sort((a, b) => b.composite - a.composite);
      setCandidates(results);
      setSelected(0);
      setStatus("done");
    }, 50);
  }, [seed, maxIter]);

  const current = candidates[selected];

  return (
    <div style={{ fontFamily: "Inter, -apple-system, sans-serif", color: "#F2F0EA", background: "transparent", padding: "0.5rem 0", maxWidth: 980 }}>
      <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", marginBottom: "1.25rem", flexWrap: "wrap", gap: 8 }}>
        <div>
          <div style={{ fontSize: 11, letterSpacing: "0.08em", color: "#7a7870", textTransform: "uppercase", fontFamily: "JetBrains Mono, monospace" }}>Hit-song composition lab</div>
          <div style={{ fontSize: 13, color: "#9a9890", marginTop: 2 }}>targets_v6.py · 22-song Hooktheory-Theorytab corpus + literature/csv</div>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <label style={{ fontSize: 12, color: "#9a9890" }}>seed</label>
          <input type="number" value={seed} onChange={e => setSeed(parseInt(e.target.value) || 1)}
            style={{ width: 60, background: "#1a1a18", border: "0.5px solid #3a3a36", borderRadius: 4, color: "#F2F0EA", padding: "4px 6px", fontSize: 12, fontFamily: "JetBrains Mono, monospace" }} />
          <label style={{ fontSize: 12, color: "#9a9890" }}>max iter</label>
          <input type="number" value={maxIter} onChange={e => setMaxIter(parseInt(e.target.value) || 30)}
            style={{ width: 60, background: "#1a1a18", border: "0.5px solid #3a3a36", borderRadius: 4, color: "#F2F0EA", padding: "4px 6px", fontSize: 12, fontFamily: "JetBrains Mono, monospace" }} />
          <button onClick={generate} disabled={status === "generating"}
            style={{ background: "#5CFF9E", color: "#0a2015", border: "none", borderRadius: 4, padding: "7px 16px", fontSize: 12, fontWeight: 500, cursor: "pointer", fontFamily: "Inter, sans-serif" }}>
            {status === "generating" ? "generating..." : "generate + refine"}
          </button>
        </div>
      </div>

      {candidates.length > 0 && (
        <div style={{ display: "flex", gap: 6, marginBottom: 16, flexWrap: "wrap" }}>
          {candidates.map((c, i) => (
            <button key={i} onClick={() => setSelected(i)}
              style={{
                padding: "6px 12px", borderRadius: 4, fontSize: 12, cursor: "pointer", fontFamily: "JetBrains Mono, monospace",
                background: i === selected ? "#5CFF9E" : "#1a1a18",
                color: i === selected ? "#0a2015" : c.composite >= 0.95 ? "#5CFF9E" : "#FFB238",
                border: i === selected ? "none" : "0.5px solid #3a3a36",
              }}>
              #{i + 1} {(c.composite * 100).toFixed(0)}%
            </button>
          ))}
        </div>
      )}

      {!current && status === "idle" && (
        <div style={{ padding: "3rem 1rem", textAlign: "center", color: "#7a7870", border: "0.5px dashed #3a3a36", borderRadius: 8 }}>
          Press generate to produce candidates and refine them against 15 targets until they clear the bar.
        </div>
      )}

      {current && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 280px", gap: 20 }}>
          <div>
            <PianoRoll candidate={current} />
            <div style={{ display: "flex", gap: 8, marginTop: 10, alignItems: "center" }}>
              <button onClick={() => playCandidate(current, audioCtxRef, oscListRef)}
                style={{ background: "#1a1a18", border: "0.5px solid #3a3a36", borderRadius: 4, color: "#F2F0EA", padding: "6px 14px", fontSize: 12, cursor: "pointer", display: "flex", alignItems: "center", gap: 6 }}>
                <i className="ti ti-player-play" style={{ fontSize: 14 }} aria-hidden="true"></i>play
              </button>
              <span style={{ fontSize: 11, color: "#7a7870", fontFamily: "JetBrains Mono, monospace" }}>
                resolved in {current.tries} tries · {(current.duration).toFixed(0)}s · {current.tempo} bpm
              </span>
            </div>
            <div style={{ marginTop: 20, fontSize: 12, color: "#9a9890", lineHeight: 1.7 }}>
              Bright bars in the roll are the hook (repeated melodic figure); dim bars are verse/pre material.
              Background bands mark chord changes, labeled at each change.
            </div>
          </div>

          <div>
            <div style={{ fontSize: 32, fontFamily: "JetBrains Mono, monospace", fontWeight: 500, color: current.composite >= 0.95 ? "#5CFF9E" : "#FFB238" }}>
              {(current.composite * 100).toFixed(0)}%
            </div>
            <div style={{ fontSize: 11, color: "#7a7870", marginBottom: 14 }}>composite, {METRIC_ORDER.length} metrics</div>
            <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
              {METRIC_ORDER.map(k => {
                const t = TARGETS[k], v = current.values[k], s = current.scores[k];
                const pos = Math.max(0, Math.min(1, (v - t.lo) / (t.hi - t.lo || 1)));
                return (
                  <div key={k} style={{ fontSize: 11 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", color: "#9a9890", marginBottom: 2 }}>
                      <span>{t.label}</span>
                      <span style={{ fontFamily: "JetBrains Mono, monospace", color: s >= 0.999 ? "#5CFF9E" : "#FFB238" }}>{t.fmt(v)}</span>
                    </div>
                    <div style={{ position: "relative", height: 4, background: "#1a1a18", borderRadius: 2 }}>
                      <div style={{ position: "absolute", left: "0%", width: "100%", height: "100%", borderRadius: 2, background: "#26261f" }} />
                      <div style={{ position: "absolute", left: `${pos * 100}%`, top: -2, width: 2, height: 8, background: s >= 0.999 ? "#5CFF9E" : "#FFB238", borderRadius: 1 }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
