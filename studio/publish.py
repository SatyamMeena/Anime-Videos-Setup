"""YouTube upload pack: <video>_youtube.txt next to the MP4 with title, description (with chapters), tags.

Everything is filled in automatically from the project; override any part in the project file:
    "youtube": {"title": "...", "description": "...", "tags": ["naruto", "anime hindi"], "hashtags": ["#naruto"]}
Chapters come from the video itself (story chapters, explainer steps, timeline events, ranking items, quiz levels,
clue rounds). YouTube needs the first at 0:00, at least 3, each at least 10 s long, so short ones are merged.
"""
import os
import re
from collections import Counter

BASE_TAGS = ['anime', 'anime hindi', 'anime facts', 'hindi anime', 'anime explained']


def _seg_label(cfg, sg):
    k = sg['kind']
    if k == 'intro':
        return 'Intro'
    if k == 'outro':
        return 'Ending'
    try:
        if k == 'chapter':
            return cfg['scenes'][sg['si']]['chapter']
        if k == 'step':
            st = cfg['steps'][sg['si']]
            card = (st.get('card') or {}).get('value', '')
            return ' - '.join(x for x in (st.get('label', '').title(), card.title()) if x) or None
        if k == 'event':
            ev = cfg['events'][sg['ei']]
            return ' - '.join(x for x in (ev.get('year', ''), ev.get('title', '')) if x) or None
        if k == 'item':
            it = sg['it']
            return f"#{it['rank']} {it.get('title', '')}".strip()
        if k == 'level':
            return str(cfg['questions'][sg['qi']].get('level', '')).title() or None
        if k == 'round':
            return f"Round {sg['ri'] + 1}"
        if k == 'ask' and 'pi' in sg:
            p = cfg['pairs'][sg['pi']]
            return f"{p['a'].get('label', 'A')} vs {p['b'].get('label', 'B')}"
    except (KeyError, IndexError, TypeError):
        return None
    return None


def chapters(cfg, segs, min_len=10.0):
    marks = []
    for sg in segs:
        lab = _seg_label(cfg, sg)
        if lab and (not marks or marks[-1][1] != lab):
            marks.append((sg['st'], lab))
    if not marks:
        return []
    marks[0] = (0.0, marks[0][1])
    end = segs[-1]['en']
    out = []
    for i, (t, lab) in enumerate(marks):                      # drop chapters shorter than min_len (merge forward)
        nxt = marks[i + 1][0] if i + 1 < len(marks) else end
        if out and nxt - t < min_len:
            continue
        out.append((t, lab))
    # the previous merge can leave a short one before a long one; one more pass
    fixed = []
    for i, (t, lab) in enumerate(out):
        nxt = out[i + 1][0] if i + 1 < len(out) else end
        if fixed and nxt - t < min_len:
            continue
        fixed.append((t, lab))
    return fixed if len(fixed) >= 3 else []


def _ts(t):
    t = int(t)
    return f'{t // 60}:{t % 60:02d}'


def _texts(cfg):
    out = []
    for key in ('scenes', 'steps', 'events', 'items', 'questions', 'rounds', 'pairs'):
        for it in cfg.get(key, []):
            if not isinstance(it, dict):
                continue
            for f in ('caption', 'q', 'title', 'answer', 'fact', 'story'):
                if isinstance(it.get(f), str):
                    out.append(it[f])
    return out


def _auto_tags(cfg, title):
    words = Counter()
    for s in [title] + _texts(cfg):
        for w in re.findall(r"\b[A-Z][a-zA-Z0-9-]{2,}\b", s):            # names: Naruto, Konoha, Rasengan...
            words[w.lower()] += 1
    stop = {'the', 'and', 'par', 'aur', 'toh', 'phir', 'kya', 'yeh', 'jab', 'sab', 'asli', 'abhi', 'step', 'anime'}
    names = [w for w, n in words.most_common(12) if w not in stop and n >= 2]
    return list(dict.fromkeys(names[:8] + BASE_TAGS))


def write_pack(cfg, segs, out_mp4):
    yt = cfg.get('youtube', {})
    intro, outro = cfg.get('intro_screen', {}), cfg.get('outro_screen', {})
    vertical = str(cfg.get('orientation', 'vertical')).lower().startswith('v')
    headline = ' '.join(str(intro[k]) for k in ('line1', 'line2', 'line3', 'line4') if intro.get(k))
    title = yt.get('title') or ' | '.join(x for x in (intro.get('title') or cfg.get('title', ''), intro.get('sub', '')) if x) or headline
    title = title[:100]
    tags = yt.get('tags') or _auto_tags(cfg, title)
    hashtags = yt.get('hashtags') or (['#shorts'] if vertical else []) + ['#' + re.sub(r'\W', '', t) for t in tags[:3]]
    ch = chapters(cfg, segs)
    lines = []
    if yt.get('description'):
        lines.append(yt['description'])
    else:
        first = ' - '.join(x for x in (intro.get('title', ''), intro.get('sub', ''), intro.get('hook', '')) if x) or headline
        if first:
            lines.append(first)
        texts = _texts(cfg)
        if texts:
            lines.append(' '.join(texts[:2]))
        if outro.get('title'):
            lines.append(outro['title'] + (' ' + outro['cta'] if outro.get('cta') else ''))
    if ch:
        lines += ['', 'Chapters:'] + [f'{_ts(t)} {lab}' for t, lab in ch]
    if cfg.get('_image_credits'):
        from .anime_images import CREDITS
        lines += [''] + [CREDITS[c] for c in cfg['_image_credits'] if c in CREDITS]
    lines += ['', ' '.join(hashtags)]
    path = os.path.splitext(out_mp4)[0] + '_youtube.txt'
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('TITLE\n' + title + '\n\nDESCRIPTION\n' + '\n'.join(lines) + '\n\nTAGS\n' + ', '.join(tags) + '\n')
        if os.path.exists(os.path.splitext(out_mp4)[0] + '.srt'):
            fh.write('\nSUBTITLES\nUpload ' + os.path.basename(os.path.splitext(out_mp4)[0]) + '.srt (Subtitles > Upload file > With timing)\n')
    print(f'  upload pack: {path}')
    return path


def make_teaser(video, segs, cfg, out_path, seconds=None):
    """Short teaser: the video's opening up to ~20 s (ends on a scene boundary) + a 2 s end card."""
    import subprocess
    from PIL import Image, ImageDraw
    from .common import OSW, LEX, hex2rgb
    seconds = float(seconds or cfg.get('teaser_seconds', 20))
    ends = [sg['en'] for sg in segs if sg['en'] <= seconds and sg['kind'] != 'intro']
    cut = max(ends) if ends else min(seconds, segs[-1]['en'])
    probe = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height',
                            '-of', 'csv=p=0', video], capture_output=True, text=True).stdout.strip().split(',')
    w, h = int(probe[0]), int(probe[1])
    acc = hex2rgb(cfg.get('accent', '#FF8C28'))
    card = Image.new('RGB', (w, h), (14, 14, 20))
    d = ImageDraw.Draw(card)
    t1, t2 = cfg.get('teaser_text', 'Poori video channel par!'), cfg.get('handle', '')
    f1 = OSW(int(min(w, h) * 0.09))
    d.text((w / 2, h * 0.45), t1, font=f1, fill=acc, anchor='mm', stroke_width=4, stroke_fill=(0, 0, 0))
    if t2:
        d.text((w / 2, h * 0.45 + f1.size * 1.3), t2, font=LEX(int(min(w, h) * 0.04)), fill=(235, 235, 235), anchor='mm')
    card_png = os.path.splitext(out_path)[0] + '_card.png'
    card.save(card_png)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-t', f'{cut:.2f}', '-i', video, '-loop', '1', '-t', '2', '-i', card_png,
           '-f', 'lavfi', '-t', '2', '-i', 'anullsrc=r=44100:cl=stereo',
           '-filter_complex', f'[0:v]fps=30,format=yuv420p,setsar=1[a];[1:v]fps=30,format=yuv420p,setsar=1,scale={w}:{h}[b];'
                              f'[0:a]aresample=44100,afade=t=out:st={max(0, cut - 0.6):.2f}:d=0.6[x];[a][x][b][2:a]concat=n=2:v=1:a=1[v][au]',
           '-map', '[v]', '-map', '[au]', '-c:v', 'libx264', '-crf', '21', '-preset', 'veryfast', '-c:a', 'aac', '-b:a', '128k',
           '-movflags', '+faststart', out_path]
    subprocess.run(cmd, check=True)
    os.remove(card_png)
    print(f'  teaser ({cut + 2:.0f}s): {out_path}')
    return out_path
