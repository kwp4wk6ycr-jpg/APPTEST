#!/usr/bin/env python3
"""
extract_pipeline.py — All-digital topline + grid extraction with QC gates.
Replaces the rejected auto-transcription corpus. No manual transcription.

WHY THE OLD DATA FAILED (and what this fixes):
  1. Full-mix transcription -> melody stems polluted by instruments/harmonies.
     FIX: source separation FIRST (Demucs), then monophonic F0 tracking
     (pYIN) on the isolated vocal. Monophonic pitch tracking on a clean vocal
     is a solved problem; polyphonic transcription of a full mix is not.
  2. Wrong tempo grids silently poisoned syncopation both directions.
     FIX: two independent tempo estimators must agree (octave-folded) or the
     song is FLAGGED, not used.
  3. No quality gates -> garbage entered the percentiles.
     FIX: hard QC gates; songs fail closed. A 25-song validated corpus beats
     a 40-song contaminated one.

USAGE (run locally, needs ffmpeg + pip install demucs librosa soundfile pretty_midi):
  1) python -m demucs --two-stems=vocals -o stems/ song.mp3
  2) python extract_pipeline.py stems/htdemucs/song/vocals.wav song.mp3 out_dir/
     (arg1 = isolated vocal, arg2 = full mix for beat/chord analysis)
Outputs: out_dir/<song>.mid (melody/chords tracks) + <song>_qc.json
Only songs with qc["pass"] == true should enter corpus_stats.py.
"""

import json, os, sys
import numpy as np
import librosa
import pretty_midi

FMIN, FMAX = librosa.note_to_hz("F2"), librosa.note_to_hz("C6")  # vocal band

def f0_to_notes(f0, voiced, times, min_dur=0.09):
    """Segment a frame-level F0 track into discrete notes.
    Split on unvoiced gaps or sustained pitch moves > 0.6 semitone."""
    midi = librosa.hz_to_midi(np.where(f0 > 0, f0, np.nan))
    notes, cur = [], None
    for i, t in enumerate(times):
        if not voiced[i] or np.isnan(midi[i]):
            if cur: notes.append(cur); cur = None
            continue
        p = midi[i]
        if cur is None:
            cur = {"start": t, "end": t, "pitches": [p]}
        elif abs(p - np.median(cur["pitches"])) > 0.6:
            notes.append(cur); cur = {"start": t, "end": t, "pitches": [p]}
        else:
            cur["end"] = t; cur["pitches"].append(p)
    if cur: notes.append(cur)
    out = []
    for n in notes:
        if n["end"] - n["start"] >= min_dur:
            out.append((int(round(np.median(n["pitches"]))), n["start"], n["end"]))
    return out

def dual_tempo(y, sr):
    """Two independent tempo estimates; octave-fold into [70,140)."""
    t1 = float(np.atleast_1d(librosa.beat.beat_track(y=y, sr=sr)[0])[0])
    oenv = librosa.onset.onset_strength(y=y, sr=sr)
    t2 = float(librosa.feature.tempo(onset_envelope=oenv, sr=sr,
                                     aggregate=np.median)[0])
    def fold(t):
        while t >= 140: t /= 2
        while t < 70: t *= 2
        return t
    return fold(t1), fold(t2)

def run(vocal_path, mix_path, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    name = os.path.splitext(os.path.basename(mix_path))[0]
    yv, sr = librosa.load(vocal_path, sr=22050, mono=True)
    ym, _ = librosa.load(mix_path, sr=22050, mono=True)

    # ---- topline: pYIN on the isolated vocal ----
    f0, vflag, vprob = librosa.pyin(yv, fmin=FMIN, fmax=FMAX, sr=sr,
                                    frame_length=2048)
    times = librosa.times_like(f0, sr=sr)
    notes = f0_to_notes(f0, vflag & (vprob > 0.5), times)
    # re-split merged repeated notes at onset transients in the vocal
    ons = librosa.onset.onset_detect(y=yv, sr=sr, units="time", backtrack=True)
    rms = librosa.feature.rms(y=yv)[0]
    rt = librosa.times_like(rms, sr=sr)
    med_rms = np.median(rms[rms > 0.01])
    def has_dip(o):  # energy dip within 80 ms before the onset
        m = (rt > o - 0.12) & (rt <= o + 0.02)
        return m.any() and rms[m].min() < 0.8 * med_rms
    resplit = []
    for p, s, e in notes:
        cuts = [o for o in ons if s + 0.06 < o < e - 0.06 and has_dip(o)]
        edges = [s] + cuts + [e]
        for a, b in zip(edges[:-1], edges[1:]):
            if b - a >= 0.06: resplit.append((p, a, b))
    notes = resplit

    # ---- grid: beats from the full mix, dual-estimator ----
    t1, t2 = dual_tempo(ym, sr)
    tempo, beats = librosa.beat.beat_track(y=ym, sr=sr, units="time")
    tempo = float(np.atleast_1d(tempo)[0])

    # ---- QC GATES (fail closed) ----
    pitches = [p for p, _, _ in notes]
    voiced_frac = float(np.mean(vflag & (vprob > 0.5)))
    grid_res = None
    if len(beats) > 8 and notes:
        six = np.median(np.diff(beats)) / 4
        grid = np.arange(beats[0], times[-1], six)
        grid_res = float(np.median([np.min(np.abs(grid - s)) for _, s, _ in notes]))
    qc = {
        "song": name,
        "tempo_estimates": [round(t1, 1), round(t2, 1)],
        "tempo_agree": abs(t1 - t2) / max(t1, t2) < 0.08,
        "voiced_fraction": round(voiced_frac, 3),
        "voiced_ok": voiced_frac > 0.25,
        "n_notes": len(notes),
        "notes_ok": len(notes) >= 60,
        "range_semitones": (max(pitches) - min(pitches)) if pitches else None,
        "range_ok": bool(pitches) and (max(pitches) - min(pitches)) <= 19,
        "grid_residual_s": round(grid_res, 4) if grid_res else None,
        "grid_ok": grid_res is not None and grid_res < 0.035,
    }
    qc["pass"] = all([qc["tempo_agree"], qc["voiced_ok"], qc["notes_ok"],
                      qc["range_ok"], qc["grid_ok"]])

    # ---- write MIDI (melody + coarse chroma-derived chords) ----
    pm = pretty_midi.PrettyMIDI(initial_tempo=tempo)
    mel = pretty_midi.Instrument(80, name="melody")
    for p, s, e in notes:
        mel.notes.append(pretty_midi.Note(90, p, float(s), float(e)))
    pm.instruments.append(mel)
    # chords: per-bar chroma template match on the full mix
    pno = pretty_midi.Instrument(0, name="chords")
    if len(beats) > 8:
        chroma = librosa.feature.chroma_cqt(y=ym, sr=sr)
        ctimes = librosa.times_like(chroma[0], sr=sr)
        downs = beats[::4]
        for i in range(len(downs) - 1):
            m = (ctimes >= downs[i]) & (ctimes < downs[i + 1])
            if not m.any(): continue
            v = chroma[:, m].mean(axis=1)
            best, bs = None, -1
            for r in range(12):
                for tpl in ({r, (r+4)%12, (r+7)%12}, {r, (r+3)%12, (r+7)%12}):
                    sc = sum(v[p] for p in tpl)
                    if sc > bs: bs, best = sc, sorted(tpl)
            for pc in best:
                pno.notes.append(pretty_midi.Note(70, 48 + pc,
                                 float(downs[i]), float(downs[i+1]) - 0.02))
    pm.instruments.append(pno)
    midi_path = os.path.join(out_dir, name + ".mid")
    pm.write(midi_path)
    with open(os.path.join(out_dir, name + "_qc.json"), "w") as fh:
        json.dump(qc, fh, indent=2)
    print(json.dumps(qc, indent=2))
    return qc, midi_path

if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "extracted/")
