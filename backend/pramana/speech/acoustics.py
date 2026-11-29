"""Acoustic features of one spoken utterance, from 16-bit WAV, with numpy only.

Gnani Prisma returns a transcript but no timestamps or confidences, so how a student *sounds* is measured here:

    voiced_secs, speech_ratio      how much of the utterance is speech
    pauses, long_pauses, mean_pause_secs   silences inside speech (>= 0.3 s, and >= 1 s)
    pitch_median_hz, pitch_sd_st, pitch_range_st   intonation, in semitones so it is fair to every voice
    loudness_sd_db                 variation in loudness while speaking (emphasis)
    loudness_db                    speaking level relative to full scale
    snr_db                         speech level over the room's noise floor
    clipped                        share of samples at full scale (mic too close / shouting)

Pitch is found by normalised autocorrelation on 40 ms frames (75-400 Hz covers children and adults); a frame
counts as voiced only when it is loud enough and periodic enough, so noise does not become fake intonation.
"""
from __future__ import annotations

import io
import wave

import numpy as np

HOP = 0.02
WIN = 0.04


def read_wav(data: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(data)) as w:
        rate, n, width, ch = w.getframerate(), w.getnframes(), w.getsampwidth(), w.getnchannels()
        raw = w.readframes(n)
    if width != 2:
        raise ValueError("expected 16-bit PCM WAV")
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return x, rate


def _frames(x: np.ndarray, rate: int, win: float = WIN, hop: float = HOP) -> np.ndarray:
    w, h = int(rate * win), int(rate * hop)
    if len(x) < w:
        return np.zeros((0, w), dtype=np.float32)
    n = 1 + (len(x) - w) // h
    idx = np.arange(w)[None, :] + h * np.arange(n)[:, None]
    return x[idx]


def frame_rms(x: np.ndarray, rate: int) -> np.ndarray:
    f = _frames(x, rate, HOP, HOP)
    return np.sqrt((f ** 2).mean(axis=1)) if len(f) else np.zeros(0)


def _pitch(frames: np.ndarray, rate: int, voiced: np.ndarray) -> np.ndarray:
    """F0 per frame in Hz (0 where unvoiced)."""
    out = np.zeros(len(frames))
    if not voiced.any():
        return out
    f = frames[voiced] * np.hanning(frames.shape[1])[None, :]
    f = f - f.mean(axis=1, keepdims=True)
    n = 2 ** int(np.ceil(np.log2(2 * f.shape[1])))
    spec = np.fft.rfft(f, n=n, axis=1)
    ac = np.fft.irfft(np.abs(spec) ** 2, n=n, axis=1)[:, : f.shape[1]]
    ac = ac / (ac[:, :1] + 1e-9)
    lo, hi = int(rate / 400), int(rate / 75)
    hi = min(hi, ac.shape[1] - 1)
    seg = ac[:, lo:hi]
    lag = seg.argmax(axis=1) + lo
    peak = seg.max(axis=1)
    f0 = np.where(peak > 0.35, rate / lag, 0.0)
    out[np.where(voiced)[0]] = f0
    return out


def features(data: bytes) -> dict:
    x, rate = read_wav(data)
    return features_from_samples(x, rate)


def features_from_samples(x: np.ndarray, rate: int) -> dict:
    dur = len(x) / rate if rate else 0.0
    rms = frame_rms(x, rate)
    if len(rms) < 5:
        return {"duration_secs": round(dur, 2), "voiced_secs": 0.0, "speech_ratio": 0.0}
    floor = float(np.percentile(rms, 10)) + 1e-5
    thr = max(floor * 3.0, 0.008)
    speech = rms > thr
    # smooth: a single quiet frame inside a word is not a pause
    speech = np.convolve(speech.astype(float), np.ones(3) / 3, mode="same") > 0.34
    on = np.where(speech)[0]
    if not len(on):
        return {"duration_secs": round(dur, 2), "voiced_secs": 0.0, "speech_ratio": 0.0,
                "snr_db": 0.0, "loudness_db": round(float(20 * np.log10(rms.mean() + 1e-9)), 1)}
    first, last = on[0], on[-1]
    inner = speech[first:last + 1]
    # pauses: runs of silence inside speech
    pauses, run = [], 0
    for s in inner:
        if not s:
            run += 1
        else:
            if run:
                pauses.append(run * HOP)
            run = 0
    pauses = [p for p in pauses if p >= 0.3]
    voiced_secs = float(speech.sum() * HOP)
    span = float((last - first + 1) * HOP)

    frames = _frames(x, rate)
    m = min(len(frames), len(speech))
    fr_rms = np.sqrt((frames[:m] ** 2).mean(axis=1))
    f0 = _pitch(frames[:m], rate, (fr_rms > thr * 1.2))
    f0 = f0[f0 > 0]
    pitch = {}
    if len(f0) >= 8:
        st = 12 * np.log2(f0 / np.median(f0))
        st = st[np.abs(st) < 12]                     # octave errors are not intonation
        if len(st) >= 8:
            pitch = {"pitch_median_hz": round(float(np.median(f0)), 1), "pitch_sd_st": round(float(st.std()), 2),
                     "pitch_range_st": round(float(np.percentile(st, 95) - np.percentile(st, 5)), 2)}
    loud = 20 * np.log10(rms[speech] + 1e-9)
    return {
        "duration_secs": round(dur, 2),
        "voiced_secs": round(voiced_secs, 2),
        "speaking_span_secs": round(span, 2),
        "speech_ratio": round(voiced_secs / span, 3) if span else 0.0,
        "pauses": len(pauses),
        "long_pauses": sum(1 for p in pauses if p >= 1.0),
        "mean_pause_secs": round(float(np.mean(pauses)), 2) if pauses else 0.0,
        "loudness_db": round(float(np.median(loud)), 1),
        "loudness_sd_db": round(float(loud.std()), 2),
        "snr_db": round(float(20 * np.log10(np.percentile(rms[speech], 90) / floor)), 1),
        "clipped": round(float((np.abs(x) > 0.985).mean()), 4),
        **pitch,
    }
