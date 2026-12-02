"""Official anime pictures from AniList (no key) and TheTVDB (needs a free API key), saved and cached locally.

In a project, give any scene / step / event / item / round an "anime_image" instead of an "image":
    "anime_image": "character: Itachi Uchiha"        AniList character portrait (tall, ~460 px)
    "anime_image": "cover: Naruto Shippuden"         AniList cover poster (tall, ~460x650)
    "anime_image": "banner: Naruto Shippuden"        AniList wide banner (~1900x400)
    "anime_image": "episode: Naruto | 1 | 5"         TheTVDB episode screenshot (season 1, episode 5)
    "anime_image": "background: Naruto"             TheTVDB wide fan-art / background
An "image" or "image_prompt" you set yourself always wins. Pictures are saved in cache/anime_images/ and reused.

Or from the command line (prints where the picture was saved):
    python get_anime_image.py "character: Itachi Uchiha"

TheTVDB needs a free API key (thetvdb.com > account > API keys) in studio_config.json:  "tvdb_apikey": "...",
and asks for attribution: the upload pack adds the credit line automatically when its pictures are used.

COPYRIGHT: the API terms only cover using the API. The pictures belong to the anime studios; in commentary /
quiz / explainer videos short official images are usually treated as fair use, but YouTube can still flag them.
Mix them with your own Forge pictures and keep them on screen briefly.
"""
import hashlib
import json
import os
import re
import time

import requests

from .common import ROOT

CACHE = os.path.join(ROOT, 'cache', 'anime_images')
ANILIST = 'https://graphql.anilist.co'
TVDB = 'https://api4.thetvdb.com/v4'
CREDITS = {
    'anilist': 'Anime images: AniList (https://anilist.co)',
    'tvdb': 'Metadata and images provided by TheTVDB. Please consider adding missing information or subscribing: https://thetvdb.com',
}
_last_call = [0.0]
_tvdb_token = [None]


def _get(url, path):
    if not os.path.exists(path):
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        with open(path + '.part', 'wb') as fh:
            fh.write(r.content)
        os.replace(path + '.part', path)
    return path


def _anilist(query, variables):
    wait = 2.1 - (time.time() - _last_call[0])               # stay under 30 requests / minute
    if wait > 0:
        time.sleep(wait)
    for attempt in range(3):
        r = requests.post(ANILIST, json={'query': query, 'variables': variables}, timeout=30)
        _last_call[0] = time.time()
        if r.status_code == 429:                              # rate limited: wait as told, then retry
            time.sleep(int(r.headers.get('Retry-After', 60)) + 1)
            continue
        r.raise_for_status()
        return r.json()['data']
    raise RuntimeError('AniList keeps rate-limiting; try again in a minute')


def _tvdb(path, params=None):
    from .apps import config
    key = config().get('tvdb_apikey')
    if not key:
        raise RuntimeError('TheTVDB needs an API key: add "tvdb_apikey": "..." to studio_config.json '
                           '(free at thetvdb.com > account > API keys)')
    if _tvdb_token[0] is None:
        body = {'apikey': key}
        if config().get('tvdb_pin'):
            body['pin'] = config()['tvdb_pin']
        r = requests.post(TVDB + '/login', json=body, timeout=30)
        r.raise_for_status()
        _tvdb_token[0] = r.json()['data']['token']
    r = requests.get(TVDB + path, params=params, headers={'Authorization': f'Bearer {_tvdb_token[0]}'}, timeout=30)
    r.raise_for_status()
    return r.json()['data']


def _tvdb_series(name):
    hits = _tvdb('/search', {'query': name, 'type': 'series'})
    if not hits:
        raise RuntimeError(f'TheTVDB: no series found for "{name}"')
    return hits[0]['tvdb_id']


def _in_series(char, series):
    titles = ' '.join(f"{(n['title'].get('romaji') or '')} {(n['title'].get('english') or '')}"
                      for n in (char.get('media') or {}).get('nodes', []))
    return series.lower() in titles.lower()


def fetch(spec, series=None):
    """'kind: query' -> (local file path, source). Results are cached, so the same spec never asks twice.
    series ("Naruto"): only accept characters from that anime ("character: Kurama | Naruto" does the same)."""
    kind, _, q = spec.partition(':')
    kind, q = kind.strip().lower(), q.strip()
    if kind == 'character' and '|' in q:
        q, series = (p.strip() for p in q.split('|', 1))
    if kind == 'character' and series:
        q = f'{q} | {series}'                                  # part of the cache key
    os.makedirs(CACHE, exist_ok=True)
    key = hashlib.sha1(f'{kind}:{q.lower()}'.encode()).hexdigest()[:12]
    meta_path = os.path.join(CACHE, key + '.json')
    if os.path.exists(meta_path):
        meta = json.load(open(meta_path, encoding='utf-8'))
        if os.path.exists(meta['path']):
            return meta['path'], meta['source']
    slug = re.sub(r'[^a-z0-9]+', '_', q.lower()).strip('_')[:40]

    if kind == 'character':
        name, _, ser = q.partition('|')
        name, ser = name.strip(), ser.strip()
        d = _anilist('query($s:String){Page(perPage:25){characters(search:$s,sort:FAVOURITES_DESC){name{full} image{large} '
                     'media(perPage:8){nodes{title{romaji english}}}}}}', {'s': name})
        hits = [c for c in d['Page']['characters'] if (c.get('image') or {}).get('large')]
        if ser:
            hits = [c for c in hits if _in_series(c, ser)]   # e.g. Kurama from Naruto, not from Yu Yu Hakusho
        if not hits:
            raise RuntimeError(f'AniList: no character "{name}"' + (f' in {ser}' if ser else ''))
        url, source = hits[0]['image']['large'], 'anilist'
    elif kind in ('cover', 'banner'):
        d = _anilist('query($s:String){Media(search:$s,type:ANIME){coverImage{extraLarge} bannerImage}}', {'s': q})
        m = d.get('Media') or {}
        url = (m.get('coverImage') or {}).get('extraLarge') if kind == 'cover' else m.get('bannerImage')
        if not url:
            raise RuntimeError(f'AniList: no {kind} found for "{q}"')
        source = 'anilist'
    elif kind == 'episode':
        parts = [p.strip() for p in q.split('|')]
        if len(parts) != 3:
            raise RuntimeError('episode format: "episode: Series name | season | episode"')
        sid = _tvdb_series(parts[0])
        eps = _tvdb(f'/series/{sid}/episodes/default', {'page': 0, 'season': int(parts[1]), 'episodeNumber': int(parts[2])})
        eps = [e for e in eps.get('episodes', []) if e.get('image')]
        if not eps:
            raise RuntimeError(f'TheTVDB: no screenshot for {q}')
        url, source = eps[0]['image'], 'tvdb'
    elif kind == 'background':
        sid = _tvdb_series(q)
        arts = _tvdb(f'/series/{sid}/artworks', {'type': 3})              # 3 = background / fan-art
        arts = sorted(arts.get('artworks', []), key=lambda a: -(a.get('score') or 0))
        if not arts:
            raise RuntimeError(f'TheTVDB: no background art for "{q}"')
        url, source = arts[0]['image'], 'tvdb'
    else:
        raise RuntimeError(f'unknown anime_image kind "{kind}": use character, cover, banner, episode or background')

    ext = os.path.splitext(url.split('?')[0])[1] or '.jpg'
    path = _get(url, os.path.join(CACHE, f'{kind}_{slug}_{key}{ext}'))
    json.dump({'path': path, 'source': source, 'url': url, 'spec': spec}, open(meta_path, 'w', encoding='utf-8'))
    return path, source


def fill_project(cfg):
    """Set "image" for every item with an "anime_image" (and no picture of its own). Returns the sources used."""
    used = set()

    def walk(node):
        if isinstance(node, dict):
            for k in [k for k in node if k.endswith('anime_image')]:
                target = k.replace('anime_image', 'image')            # answer_anime_image -> answer_image
                if node.get(k) and not node.get(target) and not (target == 'image' and node.get('image_prompt')):
                    try:
                        path, src = fetch(node[k], cfg.get('anime_series'))
                        node[target] = path
                        used.add(src)
                    except Exception as e:
                        print(f"  (anime image skipped: {node[k]}: {e})")
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk({k: v for k, v in cfg.items() if k not in ('voice_settings', 'forge')})
    if used:
        cfg.setdefault('_image_credits', sorted(used))
        print(f'  anime pictures from: {", ".join(sorted(used))}')
    return used
