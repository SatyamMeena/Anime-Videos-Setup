"""Generate voice lines with your local Chatterbox app (Gradio) and cache them as WAV files."""
import difflib
import json
import os
import re
import time
import unicodedata

import numpy as np
import requests

from .audio import split_sentences


def _safe(name):
    return re.sub(r'[^A-Za-z0-9_#-]', '_', name)


class ChatterboxClient:
    def __init__(self, url='http://127.0.0.1:7860', endpoint='generate', language='hi', exaggeration=0.5, cfg_weight=0.5):
        self.url = url.rstrip('/')
        self.endpoint = endpoint.strip('/')
        self.language = language
        self.exaggeration = exaggeration
        self.cfg_weight = cfg_weight
        self._ref = None

    def check(self):
        try:
            requests.get(self.url, timeout=5)
            return True
        except requests.RequestException:
            return False

    def upload_ref(self, path):
        with open(path, 'rb') as f:
            r = requests.post(f'{self.url}/gradio_api/upload', files={'files': (os.path.basename(path), f, 'audio/wav')}, timeout=120)
        r.raise_for_status()
        self._ref = {'path': r.json()[0], 'meta': {'_type': 'gradio.FileData'}}

    def tts(self, text, out_path):
        data = [text, self._ref, self.language, self.exaggeration, self.cfg_weight]
        r = requests.post(f'{self.url}/gradio_api/call/{self.endpoint}', json={'data': data}, timeout=60)
        r.raise_for_status()
        event_id = r.json()['event_id']
        res = requests.get(f'{self.url}/gradio_api/call/{self.endpoint}/{event_id}', timeout=1800).text
        m = re.search(r'event: complete\s*data: (.*)', res)
        if not m:
            raise RuntimeError(f'Voice app returned an error for: {text}\n{res[-400:]}')
        out = json.loads(m.group(1))[0]
        url = out.get('url') or f"{self.url}/gradio_api/file={out['path']}"
        audio = requests.get(url, timeout=120)
        audio.raise_for_status()
        with open(out_path, 'wb') as f:
            f.write(audio.content)


def make_voice(lines, voice_dir, cfg):
    """lines: {key: text}. Returns {key: [wav paths of its sentences]}. Existing files are reused."""
    os.makedirs(voice_dir, exist_ok=True)
    plan = {}
    todo = []
    for key, text in lines.items():
        paths = []
        for i, sent in enumerate(split_sentences(text)):
            p = os.path.join(voice_dir, f'{_safe(key)}#{i}.wav')
            paths.append(p)
            if not os.path.exists(p):
                todo.append((p, sent))
        plan[key] = paths
    tf = os.path.join(voice_dir, 'texts.json')
    try:
        texts = json.load(open(tf, encoding='utf-8'))
    except (OSError, ValueError):
        texts = {}
    for key, text in lines.items():
        for i, sent in enumerate(split_sentences(text)):
            texts[f'{_safe(key)}#{i}.wav'] = sent
    json.dump(texts, open(tf, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if todo:
        vc = cfg.get('voice_settings', {})
        client = ChatterboxClient(vc.get('url', 'http://127.0.0.1:7860'), vc.get('endpoint', 'generate'),
                                  vc.get('language', 'hi'), vc.get('exaggeration', 0.5), vc.get('cfg_weight', 0.5))
        if not client.check():
            raise SystemExit(f'Cannot reach your voice app at {client.url}. Start Chatterbox first, then run again.')
        ref = vc.get('reference', os.path.join('assets', 'voice', 'satyam_hi_1.wav'))
        client.upload_ref(ref)
        print(f'  generating {len(todo)} voice clips (this can take a while on CPU)...')
        for n, (p, sent) in enumerate(todo, 1):
            t0 = time.time()
            client.tts(sent, p)
            print(f'    [{n}/{len(todo)}] {os.path.basename(p)}  {time.time() - t0:.0f}s')
        if cfg.get('voice_check', True):
            check_voice([(p, sent) for p, sent in todo], voice_dir, cfg, client)
    return plan


# ---------------- automatic voice check ----------------
PASS = 0.75          # script-vs-heard similarity; good lines score 0.75-1.0, garbled words fall below
RETRIES = 2          # extra takes for a line that fails


NUM_WORDS = r'\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|' \
            r'sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|' \
            r'thousand|million|billion|and)\b'


def _norm(s):
    s = s.lower().replace('tonnes', 'tons')
    s = re.sub(r'[0-9,]+', ' ', s)                                       # "23,000" vs "twenty-three thousand":
    s = re.sub(NUM_WORDS, ' ', re.sub(r'(\w)-(\w)', r'\1 \2', s))        # numbers are compared as neither
    s = unicodedata.normalize('NFD', s).replace('़', '')          # ignore nukta
    s = re.sub('[ँं]', '', s)                                 # and chandrabindu / anusvara
    return re.sub('[^ऀ-ॿa-z0-9]', '', s.lower())             # keep only Devanagari letters and a-z 0-9


def score_clip(path, text, lang='hi'):
    """How well the clip matches its script (0..1), and what Whisper heard. None if Whisper is unavailable."""
    from . import audio as A
    from .captions import _load, _resample
    m = _load()
    if m is None:
        return None, ''
    a = A.load_wav(path)
    pad = np.zeros(int(0.5 * A.SR), np.float32)          # silence around short clips stops Whisper inventing words
    segs, _ = m.transcribe(_resample(np.concatenate([pad, a, pad]), A.SR), language=lang, beam_size=5,
                           condition_on_previous_text=False)
    heard = ' '.join(s.text.strip() for s in segs)
    a_, b_ = _norm(text), _norm(heard)
    score = difflib.SequenceMatcher(None, a_, b_).ratio()
    if a_ and len(b_) > 1.25 * len(a_) + 3:        # extra babble the voice model added (often at the end of a clip)
        score = min(score, 0.5)
        heard += '   [extra speech not in the script]'
    return score, heard


def check_voice(clips, voice_dir, cfg, client=None):
    """Listen back to clips [(path, text)]; re-record weak ones (if the voice app is up) and keep the best take."""
    lang = cfg.get('voice_settings', {}).get('language', 'hi')
    print(f'  checking {len(clips)} voice clip(s) with Whisper...')
    report = []
    for p, text in clips:
        sc, heard = score_clip(p, text, lang)
        if sc is None:
            print('  (voice check skipped: Whisper unavailable)')
            return
        tries = 0
        while sc < PASS and client is not None and tries < RETRIES:
            tries += 1
            alt = p[:-4] + f'.take{tries}.wav'
            client.tts(text, alt)
            sc2, heard2 = score_clip(alt, text, lang)
            print(f'    {os.path.basename(p)}: {sc:.2f} -> new take {sc2:.2f}')
            if sc2 > sc:
                os.replace(alt, p)
                sc, heard = sc2, heard2
            else:
                os.remove(alt)
        mark = 'OK ' if sc >= PASS else 'LOW'
        report.append(f'{mark} {sc:.2f}  {os.path.basename(p)}\n      script: {text}\n      heard : {heard}')
        if sc < PASS:
            print(f'    LISTEN: {os.path.basename(p)} still unclear ({sc:.2f}); heard "{heard}"')
    with open(os.path.join(voice_dir, 'voice_check.txt'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(report) + '\n')
    low = sum(r.startswith('LOW') for r in report)
    print(f'  voice check: {len(report) - low}/{len(report)} clear' + (f', {low} to listen to (see voice_check.txt)' if low else ''))


def check_project(lines, voice_dir, cfg):
    """--check-voice: score every existing clip; re-record weak ones if the voice app is running, else just report."""
    clips = []
    for key, text in lines.items():
        for i, sent in enumerate(split_sentences(text)):
            p = os.path.join(voice_dir, f'{_safe(key)}#{i}.wav')
            if os.path.exists(p):
                clips.append((p, sent))
    vc = cfg.get('voice_settings', {})
    client = ChatterboxClient(vc.get('url', 'http://127.0.0.1:7860'), vc.get('endpoint', 'generate'),
                              vc.get('language', 'hi'), vc.get('exaggeration', 0.5), vc.get('cfg_weight', 0.5))
    if client.check():
        try:
            client.upload_ref(vc.get('reference', os.path.join('assets', 'voice', 'satyam_hi_1.wav')))
        except Exception:
            client = None
    else:
        print('  (voice app not running: weak lines are only reported, not re-recorded)')
        client = None
    check_voice(clips, voice_dir, cfg, client)


def missing(lines, voice_dir):
    """How many voice clips still have to be recorded (used by build_all.py)."""
    return sum(1 for key, text in lines.items() for i, _ in enumerate(split_sentences(text))
               if not os.path.exists(os.path.join(voice_dir, f'{_safe(key)}#{i}.wav')))
