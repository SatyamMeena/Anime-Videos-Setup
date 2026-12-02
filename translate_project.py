"""Make an English version of a project with the local AI (Ollama): same pictures, English screen text and voice.

    python translate_project.py projects/naruto_story.json
    -> projects/naruto_story_en.json   (check it, then: make_video.py / build_all.py on that file)

Translates every caption, title and voice line; keeps names (Naruto, Konoha...), pictures, colours and settings.
The English voice uses assets/voice/satyam_en_1.wav (your English sample) as the voice to copy.
"""
import argparse
import copy
import json
import os

from draft_script import ask_ollama

LISTS = ('scenes', 'steps', 'events', 'items', 'rounds', 'questions', 'pairs')
from studio import forge

SKIP_KEYS = {'template', 'orientation', 'output', 'handle', 'accent', 'background', 'image', 'image_prompt',
             'image_negative', 'image_size', 'motion', 'fx', 'url', 'endpoint', 'language', 'reference', 'emoji',
             'face', 'music', 'forge', 'voice_settings', 'thumbnail_image', 'hook_emoji', 'answer'}


def _collect(node, path, out):
    """All translatable strings in the project: {id: text}, with where they live."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k not in SKIP_KEYS:
                _collect(v, path + [k], out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _collect(v, path + [i], out)
    elif isinstance(node, str) and node.strip() and any(c.isalpha() for c in node):
        out[str(len(out))] = (path, node)


def _set(cfg, path, value):
    for p in path[:-1]:
        cfg = cfg[p]
    cfg[path[-1]] = value


PROMPT = ("Translate each value of this JSON object into simple, natural spoken English for a YouTube video. "
          "The texts are Hindi (Devanagari) or Hinglish (Hindi in English letters). Translate each value on its own: "
          "never move words between values. Keep names (characters, places, techniques) as they are, keep numbers "
          "and emojis, keep it short and punchy. Every output must be English only (no Devanagari). "
          "Return ONLY a JSON object with exactly the same keys.\n")


def _bad(src, out):
    """Translation missing, still Hindi script, or unchanged (short labels like "STEP 1" may stay the same)."""
    if not isinstance(out, str) or not out.strip():
        return True
    if any('ऀ' <= c <= 'ॿ' for c in out):
        return True
    return out.strip() == src.strip() and len(src.split()) > 3


def translate(src, model='qwen2.5:7b', url='http://127.0.0.1:11434', batch=8):
    cfg = json.load(open(src, encoding='utf-8'))
    name = os.path.splitext(os.path.basename(src))[0]
    pdir = os.path.dirname(os.path.abspath(src))
    forge.make_images(cfg, pdir, name)                 # resolve the existing pictures so they are reused as-is
    out = copy.deepcopy(cfg)
    items = {}
    _collect(cfg, [], items)
    groups = {}                                        # one scene / screen at a time: its texts give each other context
    for k, (path, text) in items.items():
        groups.setdefault(tuple(path[:2]) if path and path[0] in LISTS else tuple(path[:1]), []).append(k)
    print(f'  translating {len(items)} texts in {len(groups)} groups with {model}...')
    for n, keys in enumerate(groups.values(), 1):
        chunk = {k: items[k][1] for k in keys}
        res = ask_ollama(PROMPT + json.dumps(chunk, ensure_ascii=False), model, url)
        for k in chunk:
            txt = res.get(k)
            for _ in range(2):                         # bad result: translate that one text alone (up to 2 tries)
                if not _bad(chunk[k], txt):
                    break
                txt = ask_ollama(PROMPT + json.dumps({'0': chunk[k]}, ensure_ascii=False), model, url).get('0')
            if _bad(chunk[k], txt):
                print(f'    (could not translate, kept original: {chunk[k][:50]})')
            else:
                _set(out, items[k][0], txt.strip())
        print(f'    {n}/{len(groups)}')
    vs = out.setdefault('voice_settings', {})
    vs['language'] = 'en'
    vs['reference'] = 'assets/voice/satyam_en_1.wav'
    out['output'] = os.path.splitext(cfg.get('output', name + '.mp4'))[0] + '_en.mp4'
    def reuse(node):                                   # pictures already exist: point straight at the files
        if isinstance(node, dict):
            if node.get('image') and os.path.exists(node['image']):
                node.pop('image_prompt', None)
            for v in node.values():
                reuse(v)
        elif isinstance(node, list):
            for v in node:
                reuse(v)
    reuse(out)
    dst = os.path.join(pdir, name + '_en.json')
    json.dump(out, open(dst, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return dst


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('project')
    ap.add_argument('--model', default='qwen2.5:7b')
    a = ap.parse_args()
    dst = translate(a.project, a.model)
    print(f'Saved {dst}\nRead it through (names, facts), then: python make_video.py {dst}')
