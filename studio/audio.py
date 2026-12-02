"""Audio: load clips, clean TTS artefacts, sound effects, background music, lip-sync curve."""
import json
import math
import os
import re
import subprocess
import wave

import numpy as np

SR = 24000


def split_sentences(text):
    """Split a line into sentences so the voice model never has to say too much at once."""
    return [p.strip() for p in re.findall(r'[^।!?.]+[।!?.]?', text) if p.strip()]


def load_wav(path, tempo=1.0, denoise=True):
    af = []
    if denoise:
        af.append('afftdn=nf=-30')
    if abs(tempo - 1) > 0.01:
        af.append(f'atempo={tempo}')
    cmd = ['ffmpeg', '-v', 'error', '-i', path]
    if af:
        cmd += ['-af', ','.join(af)]
    cmd += ['-ac', '1', '-ar', str(SR), '-f', 's16le', '-']
    o = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(o, np.int16).astype(np.float32) / 32768


def _level(x, win):
    """Scale factor that brings the loud parts of a clip to a standard level (so thresholds work for any voice)."""
    k = len(x) // win
    if k == 0:
        return 1.0
    r = np.sqrt((x[:k * win].reshape(k, win) ** 2).mean(1))
    p = float(np.percentile(r, 90))
    return 0.25 / p if p > 1e-4 else 1.0


def strip_artifacts(x, name='', verbose=True):
    """Remove TTS junk after the sentence: hum after digital silence, and hiss/breath bursts at the end."""
    win = int(SR * 0.05)
    k = len(x) // win
    if k < 6:
        return x
    fr = x[:k * win].reshape(k, win) * _level(x, win)
    rms = np.sqrt((fr ** 2).mean(1))
    S = np.abs(np.fft.rfft(fr * np.hanning(win), axis=1)) + 1e-9
    flat = np.exp(np.log(S).mean(1)) / S.mean(1)
    end = k
    for i in range(max(int(k * 0.25), 20), k - 1):
        if rms[i] < 0.004 and rms[i + 1] < 0.004:
            tail_speech = int(((rms[i:] > 0.2) & (flat[i:] < 0.06)).sum())
            if tail_speech < 3:
                end = i
                break
    j = end
    while j > 0 and (flat[j - 1] > 0.22 or rms[j - 1] < 0.03):
        j -= 1
    if (end - j) >= 4:
        end = j + 1
    if verbose and end < k:
        print(f'    cleaned {name}: removed {(k - end) * 0.05:.2f}s of noise')
    return x[:end * win]


def tighten(x, thr=0.06, keep=0.18):
    """Trim silence at both ends and shrink long pauses inside the line."""
    win = int(SR * 0.02)
    nwin = len(x) // win
    if nwin == 0:
        return x
    rms = np.sqrt(np.mean(x[:nwin * win].reshape(nwin, win) ** 2, axis=1)) * _level(x, int(SR * 0.05))
    loud = rms > thr
    if not loud.any():
        return x
    first, last = int(np.argmax(loud)), nwin - 1 - int(np.argmax(loud[::-1]))
    out, quiet, maxq = [], 0, int(keep / 0.02)
    for i in range(max(0, first - 2), min(nwin, last + 7)):
        if loud[i]:
            quiet = 0
            out.append(x[i * win:(i + 1) * win])
        else:
            quiet += 1
            if quiet <= maxq:
                out.append(x[i * win:(i + 1) * win])
    return np.concatenate(out)


def _speech_segments(x, thr=0.02):
    """(start, end) in seconds of the voiced parts; gaps shorter than 0.1 s are merged."""
    win = int(SR * 0.02)
    n = len(x) // win
    if n == 0:
        return []
    on = np.sqrt((x[:n * win].reshape(n, win) ** 2).mean(1)) > thr
    segs, i = [], 0
    while i < n:
        if on[i]:
            j = i
            while j < n and (on[j] or on[j:j + 5].any()):
                j += 1
            segs.append((i * 0.02, j * 0.02))
            i = j
        else:
            i += 1
    return segs


def fit_to_text(x, text, name='', verbose=True):
    """Cut what the voice model adds after the sentence: a tiny blip at the very end ("L" sounds) or extra
    made-up words when the clip is much longer than the sentence should take."""
    segs = _speech_segments(x)
    if not segs:
        return x
    why = []
    if len(segs) > 1 and segs[-1][1] - segs[-1][0] <= 0.1:
        segs = segs[:-1]
        why.append('end blip')
    if text:
        expected = 0.07 * len(text) + 0.6          # Hindi at normal speed, plus room for comma pauses
        if segs[-1][1] > expected * 1.1:
            keep = [g for g in segs if g[1] <= expected]
            if keep:
                segs = keep
                why.append('extra words')
    end = min(len(x), int((segs[-1][1] + 0.08) * SR))
    if why:
        if verbose:
            print(f'    fixed {name}: {", ".join(why)} (cut {len(x) / SR - end / SR:.2f}s)')
        x = x[:end].copy()
    fade = min(len(x), int(SR * 0.04))           # soft ending, no click
    x[len(x) - fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return x


def _texts_for(path):
    f = os.path.join(os.path.dirname(path), 'texts.json')
    try:
        return json.load(open(f, encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def join_pieces(paths, tempo=1.0, gap=0.12, clean=True):
    parts = []
    for p in paths:
        x = load_wav(p, tempo)
        if clean:
            name = os.path.basename(p)
            x = tighten(strip_artifacts(x, name))
            x = fit_to_text(x, _texts_for(p).get(name, ''), name)
        parts.append(x)
    g = np.zeros(int(SR * gap), np.float32)
    out = []
    for i, p in enumerate(parts):
        if i:
            out.append(g)
        out.append(p)
    return np.concatenate(out) if out else np.zeros(1, np.float32)


# ---------------- sound effects ----------------
_rng = np.random.default_rng(5)


def tone(f, d, v=0.2, dec=8):
    t = np.arange(int(SR * d)) / SR
    return v * np.sin(2 * np.pi * f * t) * np.exp(-dec * t)


def whoosh(d=0.35, v=0.1):
    n = int(SR * d)
    y = np.convolve(_rng.standard_normal(n), np.ones(14) / 14, 'same')
    return v * y * np.sin(np.linspace(0, np.pi, n)) ** 2


def boom(v=0.38):
    t = np.arange(int(SR * 0.65)) / SR
    return v * np.sin(2 * np.pi * (115 - 55 * t) * t) * np.exp(-5.5 * t)


def pop():
    t = np.arange(int(SR * 0.09)) / SR
    return 0.16 * np.sin(2 * np.pi * (930 - 4000 * t) * t) * np.exp(-30 * t)


def tick():
    return tone(1900, 0.05, 0.16, 60)


def chime():
    a = tone(1046, 1.0, 0.16, 4) + tone(1318, 1.0, 0.13, 4) + tone(1568, 1.0, 0.11, 4)
    b = np.pad(tone(2093, 0.92, 0.1, 5), (int(SR * 0.08), 0))[:len(a)]
    return a + b


def music(total, volume=1.0):
    """Soft synthwave bed (pad chords + kick), kept low under the voice."""
    n = int(SR * total)
    t = np.arange(n) / SR
    out = np.zeros(n, np.float32)
    beat = 60 / 96
    bar = beat * 4
    chords = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (130.81, 164.81, 196.0), (196.0, 246.94, 293.66)]
    for i in range(int(total / bar) + 1):
        a, b = int(i * bar * SR), min(n, int((i + 1) * bar * SR))
        if a >= n:
            break
        tt = t[a:b] - t[a]
        env = np.minimum(1, tt / 0.4) * np.minimum(1, (bar - tt) / 0.4)
        for fr in chords[i % 4]:
            out[a:b] += 0.018 * env * (np.sin(2 * np.pi * fr * tt) + 0.3 * np.sin(2 * np.pi * fr * 2.003 * tt))
        out[a:b] += 0.03 * env * np.sin(2 * np.pi * chords[i % 4][0] / 2 * tt)
    k = boom() * 0.35
    for j in range(int(total / beat)):
        s = int(j * beat * SR)
        out[s:s + len(k)] += k[:max(0, n - s)]
    return out * volume


def music_upbeat(total, volume=1.0, bpm=128):
    """Energetic quiz/game-show bed: four-on-the-floor kick, offbeat hats, claps, bass and a plucky arpeggio (A minor)."""
    n = int(SR * total)
    out = np.zeros(n, np.float32)
    rng = np.random.default_rng(3)
    beat = 60 / bpm
    step = beat / 4                                            # 16th notes
    prog = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (261.63, 329.63, 392.0), (196.0, 246.94, 293.66)]
    bars = int(total / (beat * 4)) + 1

    def add(sig, at):
        i0 = int(at * SR)
        if i0 < n:
            out[i0:i0 + len(sig)] += sig[:n - i0]

    def env(d, dec):
        t = np.arange(int(SR * d)) / SR
        return t, np.exp(-t * dec)

    t, e = env(0.25, 18)
    kick = (np.sin(2 * np.pi * (50 + 90 * np.exp(-t * 30)) * t) * e * 0.55).astype(np.float32)
    t, e = env(0.05, 90)
    hat = (rng.standard_normal(len(t)) * e * 0.06).astype(np.float32)
    hat = np.diff(hat, prepend=0).astype(np.float32)          # brighter
    t, e = env(0.18, 22)
    clap = (rng.standard_normal(len(t)) * e * 0.16).astype(np.float32)
    for b in range(bars):
        chord = prog[b % 4]
        for q in range(4):
            at = (b * 4 + q) * beat
            add(kick, at)
            add(hat, at + beat / 2)
            if q in (1, 3):
                add(clap, at)
            # bass: root, 8th notes
            for h in (0, 0.5):
                tt, ee = env(beat / 2, 6)
                f = chord[0] / 2
                add((np.sign(np.sin(2 * np.pi * f * tt)) * 0.035 + np.sin(2 * np.pi * f * tt) * 0.05).astype(np.float32) * ee,
                    at + h * beat)
        for k in range(16):                                    # arpeggio pluck on 16ths
            f = chord[k % 3] * (2 if k % 8 >= 4 else 1)
            tt, ee = env(step * 0.9, 14)
            add((np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * f * 2 * tt)).astype(np.float32) * ee * 0.035,
                (b * 16 + k) * step)
    return out * 0.3 * volume                                  # sits under the voice like the old bed (rms ~0.03)


# ---------------- music tracks + ducking ----------------
MUSIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'music')
MOODS = ('epic', 'sad', 'calm', 'fun')
_music_choice = {'spec': None, 'seed': ''}


def set_music(spec, seed=''):
    """Called by make_video: spec = a mood ("epic", "sad", "calm", "fun"), a file path, "none", or None (generated)."""
    _music_choice.update(spec=spec, seed=seed)


def _load_any(path):
    """Any audio file (mp3/wav/ogg/m4a) as mono float32 at SR, via ffmpeg."""
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def _pick_track(spec, seed):
    if not spec or spec == 'generated':
        return None
    if os.path.isfile(spec):
        return spec
    folder = os.path.join(MUSIC_DIR, str(spec).lower())
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith(('.mp3', '.wav', '.ogg', '.m4a', '.flac')))         if os.path.isdir(folder) else []
    if not files:
        if str(spec).lower() not in ('upbeat', 'energetic', 'quiz'):
            print(f"  (no music files in assets/music/{spec}/, using the generated music)")
        return None
    return os.path.join(folder, files[sum(map(ord, seed)) % len(files)])       # same project = same track


def background_music(total, volume):
    """The project's music bed for `total` seconds: a mood track (looped, faded) or the generated one."""
    spec = _music_choice['spec']
    if spec == 'none' or volume <= 0:
        return np.zeros(int(SR * total), np.float32)
    track = _pick_track(spec, _music_choice['seed'])
    if track is None:
        return music_upbeat(total, volume) if str(spec).lower() in ('upbeat', 'energetic', 'quiz') else music(total, volume)
    x = _load_any(track)
    n = int(SR * total)
    if len(x) < n:
        x = np.tile(x, n // max(1, len(x)) + 1)
    x = x[:n]
    fade = np.ones(n, np.float32)
    fi, fo = min(n, int(SR * 1.0)), min(n, int(SR * 2.5))
    fade[:fi] = np.linspace(0, 1, fi)
    fade[n - fo:] *= np.linspace(1, 0, fo)
    peak = float(np.percentile(np.abs(x), 99.5)) or 1.0
    print(f'  music: {os.path.basename(track)}')
    return (x / peak * 0.16 * volume * fade).astype(np.float32)


def duck(mus, voice, amount=0.65, attack=0.05, release=0.45):
    """Lower the music while the voice speaks (smooth: quick dip, slow recovery)."""
    hop = SR // 100                                            # 10 ms steps
    m = len(voice) // hop
    env = np.sqrt(np.mean(voice[:m * hop].reshape(m, hop) ** 2, axis=1)) if m else np.zeros(0)
    on = (env > 0.02).astype(np.float32)
    g = np.ones(m, np.float32)
    level = 0.0
    ka, kr = 1 - math.exp(-0.01 / attack), 1 - math.exp(-0.01 / release)
    for i in range(m):
        level += (on[i] - level) * (ka if on[i] > level else kr)
        g[i] = 1 - amount * level
    gain = np.interp(np.arange(len(mus)) / hop, np.arange(m), g) if m else np.ones(len(mus))
    return (mus * gain).astype(np.float32)


# ---------------- timeline ----------------
class Timeline:
    """Collects voice + sfx at times and builds the mix and the lip-sync curve."""

    def __init__(self):
        self.t = 0.0
        self.segs = []
        self.track = []

    def seg(self, kind, dur, **kw):
        self.segs.append(dict(kind=kind, st=self.t, en=self.t + dur, **kw))
        self.t += dur

    def sfx(self, a, at=None):
        self.track.append(((self.t if at is None else at), a, False))

    def say(self, a, at=None):
        self.track.append(((self.t if at is None else at), a, True))

    def build(self, out_wav, fps, music_volume=0.0):
        total = self.t
        n = int(SR * (total + 1))
        bed = background_music(total + 1, music_volume)[:n]
        bed = np.pad(bed, (0, n - len(bed)))
        mix = np.zeros(n, np.float32)
        vo = np.zeros(n, np.float32)
        for st, a, isv in self.track:
            i0 = int(st * SR)
            a = a[:max(0, n - i0)]
            mix[i0:i0 + len(a)] += a
            if isv:
                vo[i0:i0 + len(a)] += a
        mix = np.clip(mix + duck(bed, vo), -1, 1)
        with wave.open(out_wav, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((mix * 32767).astype(np.int16).tobytes())
        nf = int(total * fps) + 1
        hop = SR // fps
        lv = np.array([math.sqrt(float(np.mean(vo[f * hop:(f + 1) * hop] ** 2))) if f * hop < n else 0 for f in range(nf)])
        lv = np.clip(lv * 6, 0, 1)
        mouth = np.zeros(nf)
        for f in range(1, nf):
            mouth[f] = mouth[f - 1] + (lv[f] - mouth[f - 1]) * 0.6
        return nf, mouth
