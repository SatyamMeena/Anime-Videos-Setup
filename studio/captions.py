"""Word timing from your real voice (faster-whisper), for karaoke captions in sync and a YouTube .srt file.

Whisper listens to each voice line once (on the CPU, cached in cache/words/) and finds when every word is spoken.
  - The on-screen karaoke highlight then follows the real voice: it waits in pauses and keeps up with fast parts.
  - A Hindi subtitle file (<video>.srt) is saved next to the MP4: your exact script text with Whisper's timings.
    Upload it on YouTube (Subtitles > Upload file) for better reach and accessibility.

Project settings (optional):
    "word_sync": false      karaoke goes back to an even sweep (no Whisper)
    "subtitles": false      don't write the .srt file
If faster-whisper or its model is missing, everything still works the old way.
"""
import hashlib
import json
import os
import re

import numpy as np

from .common import ROOT

MODEL_DIR = os.path.join(ROOT, 'models', 'whisper-small')
CACHE_DIR = os.path.join(ROOT, 'cache', 'words')

_model = None          # None = not loaded yet, False = unavailable


def _load():
    global _model
    if _model is None:
        try:
            from faster_whisper import WhisperModel
            if not os.path.exists(os.path.join(MODEL_DIR, 'model.bin')):
                from huggingface_hub import snapshot_download
                print('  downloading the Whisper model (about 480 MB, one time only)...')
                snapshot_download('Systran/faster-whisper-small', local_dir=MODEL_DIR,
                                  allow_patterns=['config.json', 'model.bin', 'tokenizer.json', 'vocabulary.*'])
            _model = WhisperModel(MODEL_DIR, device='cpu', compute_type='int8')
        except Exception as e:
            print(f'  (word timing unavailable, captions use an even sweep: {e})')
            _model = False
    return _model or None


def _resample(a, sr, to=16000):
    n = int(len(a) * to / sr)
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)


def word_times(audio, sr, language='hi'):
    """[(start, end), ...] in seconds for each spoken word of a voice clip. Cached on disk. None if unavailable."""
    key = hashlib.sha1(audio.tobytes() + f'{sr}{language}'.encode()).hexdigest()[:20]
    path = os.path.join(CACHE_DIR, key + '.json')
    if os.path.exists(path):
        return json.load(open(path, encoding='utf-8'))
    m = _load()
    if m is None:
        return None
    segs, _ = m.transcribe(_resample(audio, sr), language=language, word_timestamps=True, beam_size=1,
                           condition_on_previous_text=False)
    words = [(round(w.start, 3), round(w.end, 3)) for s in segs for w in (s.words or []) if w.end > w.start]
    os.makedirs(CACHE_DIR, exist_ok=True)
    json.dump(words, open(path, 'w', encoding='utf-8'))
    return words


def _srt_time(t):
    ms = int(round(t * 1000))
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}'


class Sync:
    """Built by a template after tl.build(): knows when every voice line is spoken, word by word.

        SY = Sync(tl, V, voice_lines(cfg), cfg, out_path, sr)
        prog = SY.prog(t, since=segment_start, fallback=old_linear_prog)
    """

    def __init__(self, tl, V, texts, cfg, out_path, sr):
        self.clips = []                               # (start, end, key, words)
        if not cfg.get('word_sync', True) and not cfg.get('subtitles', True):
            return
        lang = cfg.get('voice_settings', {}).get('language', 'hi')
        key_of = {id(a): k for k, a in V.items()}
        said = [(st, a) for st, a, isv in tl.track if isv]
        todo = [(st, a, key_of.get(id(a))) for st, a in said]
        uncached = sum(1 for _, a, _ in todo if not os.path.exists(os.path.join(
            CACHE_DIR, hashlib.sha1(a.tobytes() + f'{sr}{lang}'.encode()).hexdigest()[:20] + '.json')))
        if uncached:
            print(f'  word timing: listening to {uncached} voice line(s) with Whisper...')
        for n, (st, a, k) in enumerate(todo):
            words = word_times(a, sr, lang)
            if words is None:
                self.clips = []
                return
            self.clips.append((st, st + len(a) / sr, k, words))
        self.clips.sort(key=lambda c: c[0])
        self.use_sync = cfg.get('word_sync', True)
        if cfg.get('subtitles', True) and out_path:
            self.write_srt(os.path.splitext(out_path)[0] + '.srt', texts)

    def prog(self, t, since=0.0, fallback=0.0):
        """0..1: how much of the voice line that started in this segment (at/after `since`) has been spoken at time t."""
        if not self.clips or not getattr(self, 'use_sync', False):
            return fallback
        clip = None
        for c in self.clips:
            if since - 0.01 <= c[0] <= t:
                clip = c
        if clip is None:
            return 0.0 if any(c[0] >= since - 0.01 for c in self.clips) else fallback
        st, en, k, words = clip
        if not words:
            return fallback
        tau = t - st
        n = len(words)
        if tau <= words[0][0]:
            return 0.0
        for i, (a, b) in enumerate(words):
            if tau < b:
                return min(1.0, (i + max(0.0, (tau - a) / (b - a))) / n) if tau >= a else i / n
        return 1.0

    def write_srt(self, path, texts):
        """Subtitles in the script's own words (from the voice lines), timed by Whisper."""
        cues = []
        for st, en, k, words in self.clips:
            text = texts.get(k, '') if k else ''
            if not text or not words:
                continue
            script = text.split()
            M, N = len(script), len(words)

            def at(x):           # time at a fractional spoken-word position (Whisper may count words differently)
                i = min(N - 1, int(x))
                a, b = words[i]
                return a + (b - a) * min(1.0, x - i)

            # script word j spans the matching share of the spoken words, smoothly interpolated
            times = [(at(j * N / M), words[-1][1] if j == M - 1 else at((j + 1) * N / M)) for j in range(M)]
            chunk = []
            for j, w in enumerate(script):
                chunk.append(j)
                end_here = (len(chunk) >= 6 or j == M - 1 or (len(chunk) >= 2 and re.search(r'[।!?.,]$', w))
                            or times[chunk[-1]][1] - times[chunk[0]][0] > 2.8)
                if end_here:
                    cues.append((st + times[chunk[0]][0], st + times[chunk[-1]][1], ' '.join(script[i] for i in chunk)))
                    chunk = []
        cues.sort(key=lambda c: c[0])
        merged = []                                          # no overlaps, nothing shorter than 0.5 s
        for a, b, s in cues:
            if merged and (a < merged[-1][0] + 0.5 or merged[-1][1] - merged[-1][0] < 0.5) and a - merged[-1][1] < 0.3:
                pa, pb, ps = merged[-1]
                merged[-1] = (pa, max(pb, b), ps + ' ' + s)
            else:
                merged.append((a, max(b, a + 0.5), s))
        for i in range(len(merged) - 1):
            a, b, s = merged[i]
            merged[i] = (a, max(a + 0.3, min(b, merged[i + 1][0] - 0.02)), s)
        cues = merged
        with open(path, 'w', encoding='utf-8') as fh:
            for n, (a, b, s) in enumerate(cues, 1):
                fh.write(f'{n}\n{_srt_time(a)} --> {_srt_time(b)}\n{s}\n\n')
        print(f'  subtitles: {path}')
