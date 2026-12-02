"""YouTube thumbnail (1280x720 JPG) for a project: picture + huge outlined text + your avatar's face sticker.

Made automatically after every render (output/<name>_thumb.jpg), or alone:
    python make_thumbnail.py projects/naruto_story.json

Optional project settings:
    "thumbnail": {
        "text": "RASENGAN ASLI MEIN?",       # default: the intro title (short is better: 2-5 words)
        "highlight": ["RASENGAN"],             # words drawn in your accent colour (default: the last line)
        "face": "surprised",                   # neutral, smile, angry, surprised, sad, laugh, thinking
        "scene": 0,                            # which scene/step/event/item picture to use (default: the first)
        "image": "my_pic.png",                 # or your own picture
        "image_prompt": "..."                  # or a Forge picture made just for the thumbnail
    }
"""
import os

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from .avatar import face_stickers
from .common import OSW, hex2rgb

TW, TH = 1280, 720
LISTS = ('scenes', 'steps', 'events', 'items', 'rounds', 'questions')


def _pictures(cfg, project_dir):
    out = []
    for key in LISTS:
        for it in cfg.get(key, []):
            if isinstance(it, dict) and it.get('image'):
                p = it['image'] if os.path.isabs(it['image']) else os.path.join(project_dir, it['image'])
                if os.path.exists(p):
                    out.append(p)
    return out


def _cover(img, w, h):
    s = max(w / img.width, h / img.height)
    r = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    x, y = (r.width - w) // 2, int((r.height - h) * 0.3)
    return r.crop((x, y, x + w, y + h))


def _fit_lines(d, words, max_w, max_h, max_lines=3):
    """Largest font size where the words wrap into <= max_lines lines that fit the box."""
    for size in range(230, 50, -6):
        f = OSW(size)
        lines, cur = [], []
        for w in words:
            if cur and d.textlength(' '.join(cur + [w]), font=f) > max_w:
                lines.append(cur)
                cur = [w]
            else:
                cur.append(w)
        if cur:
            lines.append(cur)
        if len(lines) <= max_lines and len(lines) * size * 1.05 <= max_h and \
                all(d.textlength(' '.join(l), font=f) <= max_w for l in lines):
            return f, lines
    return OSW(50), [words]


def _simple(cfg, project_dir, out_path, background=None, vertical=False):
    """The older plain style ("thumbnail": {"style": "simple"}): picture + big text + face sticker."""
    th = cfg.get('thumbnail', {})
    acc = hex2rgb(cfg.get('accent', '#FF8C28'))
    W, H = (1080, 1920) if vertical else (TW, TH)
    pics = _pictures(cfg, project_dir)
    pic = background
    if pic is None and th.get('image'):
        p = th['image'] if os.path.isabs(th['image']) else os.path.join(project_dir, th['image'])
        pic = p if os.path.exists(p) else None
    if pic is None and pics:
        pic = pics[min(int(th.get('scene', 0)), len(pics) - 1)]
    if pic:
        bg = _cover(Image.open(pic).convert('RGB'), W, H)
        bg = ImageEnhance.Contrast(ImageEnhance.Color(bg).enhance(1.25)).enhance(1.12)
    else:                                                     # no picture: accent-coloured glow on dark
        bg = Image.new('RGB', (W, H), (14, 14, 20))
        glow = Image.new('L', (W, H), 0)
        ImageDraw.Draw(glow).ellipse((-W * 0.3, H * 0.25, W * 1.3, H * 1.1), fill=255)
        bg = Image.composite(Image.new('RGB', (W, H), tuple(int(c * 0.45) for c in acc)), bg,
                             glow.filter(ImageFilter.GaussianBlur(W * 0.18)))
    # dark gradient behind the text (left side for 16:9, top for 9:16) so it always reads
    shade = Image.new('L', (W, H), 0)
    sd = ImageDraw.Draw(shade)
    if vertical:
        for y in range(H):
            sd.line((0, y, W, y), fill=int(190 * max(0.0, 1 - y / (H * 0.62)) ** 1.2))
    else:
        for x in range(W):
            sd.line((x, 0, x, H), fill=int(200 * max(0.0, 1 - x / (W * 0.72)) ** 1.3))
    bg = Image.composite(Image.new('RGB', (W, H), (8, 8, 12)), bg, shade)

    d = ImageDraw.Draw(bg)
    intro = cfg.get('intro_screen', {})
    title = intro.get('title', '')
    if title and intro.get('sub') and len((title + ' ' + intro['sub']).split()) <= 6:
        title += ' ' + intro['sub']                               # short title: add the subtitle (GTA 6 KI 8 BADI ENDINGS)
    text = th.get('text') or title or ' '.join(str(intro.get(k, '')) for k in ('line1', 'line2')).strip() or cfg.get('title', '')
    words = text.upper().split()
    if vertical:
        font, lines = _fit_lines(d, words, W * 0.9, H * 0.42, max_lines=4)
        y = H * 0.1
    else:
        font, lines = _fit_lines(d, words, W * 0.6, H * 0.78)
        y = (H - len(lines) * font.size * 1.05) / 2
    hi = {w.upper().strip('?!.,') for w in th.get('highlight', [])}
    for n, line in enumerate(lines):
        lw = d.textlength(' '.join(line), font=font)
        x = (W - lw) / 2 if vertical else 48
        for w in line:
            key = w.strip('?!.,')
            col = acc if (key in hi if hi else n == len(lines) - 1) else (255, 255, 255)
            d.text((x, y), w, font=font, fill=col, stroke_width=max(6, font.size // 14), stroke_fill=(0, 0, 0))
            x += d.textlength(w + ' ', font=font)
        y += font.size * 1.05

    face = face_stickers(ring=acc, size=560 if vertical else 330).get(th.get('face', 'surprised'))
    if face:
        face = face.rotate(-6, expand=True, resample=Image.BICUBIC)
        sh = Image.new('RGBA', face.size, (0, 0, 0, 0))
        sh.putalpha(face.split()[3].filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.6)))
        if vertical:
            fx, fy = (W - face.width) // 2, int(max(y + 40, H * 0.58))
        else:
            fx, fy = W - face.width - 28, H - face.height - 20
        bg.paste((0, 0, 0), (fx + 10, fy + 14), sh)
        bg.paste(face, (fx, fy), face)
    d.rectangle((0, H - 18, W, H), fill=acc)
    bg.save(out_path, quality=92)
    print(f'  thumbnail: {out_path}')
    return out_path


# ======================= HOOK style (default) =======================
# A designed poster like a pro Shorts cover: sunburst background, 3-tier headline, a big "challenge" box,
# chips, your full avatar cut-out, a face sticker, a call-to-action pill and your handle.
#
#   "thumbnail": {"top": "SIRF ASLI", "main": "NARUTO FANS", "bottom": "KAR PAYENGE",
#                 "big": "10/10?", "big_emojis": ["🍥", "😤"], "chips": ["GENIN", "CHUNIN"],
#                 "sub": "10 SAWAAL • TUMHARA NINJA RANK?", "cta": "SCORE BATAO!", "face": "angry",
#                 "scene": 0}            (every key optional: good defaults come from the project)
#   "thumbnail": {"style": "simple"}     the older plain style
import math

from .avatar import CFG as AV, cutout
from .common import LEX, emoji

YELLOW = (255, 216, 74)
INK = (22, 16, 14)


def make(cfg, project_dir, out_path, background=None, vertical=False):
    if cfg.get('thumbnail', {}).get('style') == 'simple':
        return _simple(cfg, project_dir, out_path, background, vertical)
    return hook(cfg, project_dir, out_path, vertical)


def _defaults(cfg):
    """Headline, box, chips, sub-line and call to action that suit each format."""
    t = cfg.get('template')
    intro = cfg.get('intro_screen', {})
    lines = [str(intro[k]) for k in ('line1', 'line2', 'line3') if intro.get(k)]
    d = {'face': 'surprised', 'big_emojis': [intro.get('emoji', '🔥'), '😱']}
    if t == 'quiz':
        n = len(cfg.get('questions', []))
        levels = []
        for q in cfg.get('questions', []):
            if q.get('level') and q['level'] not in levels:
                levels.append(q['level'])
        d.update(top=lines[0] if lines else 'SIRF ASLI', main=lines[1] if len(lines) > 1 else 'FANS',
                 bottom=(lines[2] if len(lines) > 2 else 'KAR PAYENGE').replace('10/10', '').strip(' !') or 'KAR PAYENGE',
                 big=f'{n}/{n}?', chips=levels[:4], sub=f'{n} SAWAAL • TUMHARA NINJA RANK?', cta='SCORE BATAO!',
                 face='angry')
    else:
        title = intro.get('title') or ' '.join(lines) or cfg.get('title', '')
        words = title.upper().split()
        cut = max(1, len(words) // 3)
        top = intro.get('line1') or ' '.join(words[:cut])
        main = ' '.join(words[cut:]) if intro.get('line1') is None else title
        d.update(top=top, main=main, bottom=intro.get('sub', ''), big=None, picture=True)
        if t == 'story':
            d.update(chips=[s['chapter'] for s in cfg.get('scenes', []) if s.get('chapter')][:4], cta='POORI KAHANI!', face='sad')
        elif t == 'explainer':
            d.update(cta='SACH JAANO!', face='thinking')
        elif t == 'ranking':
            d.update(cta='#1 KAUN?', face='surprised')
        elif t == 'timeline':
            d.update(cta='POORI TIMELINE!', face='surprised')
        else:
            d.update(cta='DEKHO!')
    return d


def _rays(W, H, base, cx, cy, n=28):
    """Sunburst background in the accent colour, darker toward the bottom."""
    light = tuple(min(255, int(c * 1.05 + 18)) for c in base)
    dark = tuple(int(c * 0.6) for c in base)
    im = Image.new('RGB', (W, H), dark)
    d = ImageDraw.Draw(im)
    R = math.hypot(W, H)
    for i in range(n):
        a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 0.5) / n
        d.polygon([(cx, cy), (cx + R * math.cos(a0), cy + R * math.sin(a0)), (cx + R * math.cos(a1), cy + R * math.sin(a1))], fill=light)
    glow = Image.new('L', (W, H), 0)
    ImageDraw.Draw(glow).ellipse((cx - W * 0.5, cy - W * 0.5, cx + W * 0.5, cy + W * 0.5), fill=110)
    im = Image.composite(Image.new('RGB', (W, H), tuple(min(255, c + 35) for c in light)), im, glow.filter(ImageFilter.GaussianBlur(W * 0.2)))
    shade = Image.new('L', (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for y in range(H):
        sd.line((0, y, W, y), fill=int(150 * max(0.0, (y / H - 0.45) / 0.55) ** 1.3))
    return Image.composite(Image.new('RGB', (W, H), (40, 12, 6)), im, shade)


def _text(im, xy, s, font, fill, anchor='mm', stroke=None, shadow=True):
    """Poster text: thick dark outline + soft drop shadow."""
    sw = stroke if stroke is not None else max(4, font.size // 11)
    if shadow:
        sh = Image.new('L', im.size, 0)
        ImageDraw.Draw(sh).text((xy[0] + font.size * 0.05, xy[1] + font.size * 0.07), s, font=font, fill=200, anchor=anchor,
                                stroke_width=sw, stroke_fill=200)
        im.paste((0, 0, 0), (0, 0), sh.filter(ImageFilter.GaussianBlur(font.size * 0.08)))
    ImageDraw.Draw(im).text(xy, s, font=font, fill=fill, anchor=anchor, stroke_width=sw, stroke_fill=INK)


def _fit(d, s, max_w, start, lo=30):
    size = start
    while size > lo and d.textlength(s, font=OSW(size)) > max_w:
        size -= 4
    return OSW(size)


def _main_lines(d, s, max_w, start):
    """The big headline: one line if it stays big, otherwise two balanced lines (stays huge)."""
    f = _fit(d, s, max_w, start)
    words = s.split()
    if f.size >= start * 0.62 or len(words) < 2:
        return [(s, f)]
    best = min(range(1, len(words)), key=lambda i: abs(d.textlength(' '.join(words[:i]), font=f) - d.textlength(' '.join(words[i:]), font=f)))
    a, b = ' '.join(words[:best]), ' '.join(words[best:])
    f = _fit(d, a if d.textlength(a, font=f) > d.textlength(b, font=f) else b, max_w, start)
    return [(a, f), (b, f)]


def _avatar_body(height):
    box = AV['crop_box']
    rgba = cutout(Image.open(os.path.join(os.path.dirname(__file__), '..', 'assets', 'avatar', AV['front_image'])))
    im = Image.fromarray(rgba).crop(box)
    return im.resize((int(im.width * height / im.height), height), Image.LANCZOS)


def _box(im, rect, acc, content=None, text=None, emojis=()):
    """The big 'challenge' box: dark card with a yellow frame, holding big text or the key picture."""
    x0, y0, x1, y1 = (int(v) for v in rect)
    r = int((y1 - y0) * 0.09)
    sh = Image.new('L', im.size, 0)
    ImageDraw.Draw(sh).rounded_rectangle((x0 + 10, y0 + 16, x1 + 10, y1 + 16), r, fill=170)
    im.paste((0, 0, 0), (0, 0), sh.filter(ImageFilter.GaussianBlur(16)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((x0, y0, x1, y1), r, fill=YELLOW)
    b = max(8, (y1 - y0) // 40)
    if content is not None:
        w, h = x1 - x0 - 2 * b, y1 - y0 - 2 * b
        pic = _cover(content, w, h)
        pic = ImageEnhance.Contrast(ImageEnhance.Color(pic).enhance(1.25)).enhance(1.1)
        m = Image.new('L', (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r - b, fill=255)
        im.paste(pic, (x0 + b, y0 + b), m)
    else:
        d.rounded_rectangle((x0 + b, y0 + b, x1 - b, y1 - b), r - b, fill=INK)
        if text:
            f = _fit(d, text, (x1 - x0) * 0.85, int((y1 - y0) * 0.62))
            _text(im, ((x0 + x1) / 2, (y0 + y1) / 2 + f.size * 0.03), text, f, YELLOW, shadow=False, stroke=0)
    es = int((y1 - y0) * 0.3)
    for e, (ex, ey) in zip(emojis, ((x0 + es * 0.1, y0 - es * 0.15), (x1 - es * 0.9, y0 - es * 0.15))):
        try:
            em = emoji(e, es).rotate(-12 if ex < (x0 + x1) / 2 else 12, expand=True, resample=Image.BICUBIC)
            im.paste(em, (int(ex), int(ey)), em)
        except Exception:
            pass


def _chips(im, chips, cy, x0, x1, cols, size):
    d = ImageDraw.Draw(im)
    n = len(chips)
    gap = size * 0.5
    w = (x1 - x0 - gap * (n - 1)) / n
    for i, (c, col) in enumerate(zip(chips, cols)):
        a = x0 + i * (w + gap)
        d.rounded_rectangle((a, cy - size * 0.7, a + w, cy + size * 0.7), int(size * 0.35), fill=col, outline=(255, 255, 255), width=4)
        f = _fit(d, c.upper(), w * 0.85, size)
        _text(im, (a + w / 2, cy), c.upper(), f, (255, 255, 255), stroke=max(3, f.size // 14), shadow=False)
        if i < n - 1:
            ax = a + w + gap / 2
            d.polygon([(ax - size * 0.12, cy - size * 0.22), (ax + size * 0.16, cy), (ax - size * 0.12, cy + size * 0.22)], fill=(255, 255, 255))


def _pill(im, rect, text, font):
    x0, y0, x1, y1 = rect
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(rect, int((y1 - y0) / 2), fill=INK)
    _text(im, ((x0 + x1) / 2, (y0 + y1) / 2), text, font, YELLOW, stroke=0, shadow=False)


def _card(path, w, h, tilt):
    """Tilted photo card (white frame + shadow) for the character pictures around the challenge box."""
    im = Image.open(path).convert('RGB')
    s_ = max(w / im.width, h / im.height)
    im = im.resize((max(w, round(im.width * s_)), max(h, round(im.height * s_))), Image.LANCZOS)
    im = im.crop(((im.width - w) // 2, 0, (im.width - w) // 2 + w, h))
    b = max(6, w // 22)
    card = Image.new('RGBA', (w + 2 * b, h + 2 * b), (255, 255, 255, 255))
    m = Image.new('L', (w + 2 * b, h + 2 * b), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w + 2 * b - 1, h + 2 * b - 1), b * 2, fill=255)
    card.paste(im, (b, b))
    card.putalpha(m)
    out = Image.new('RGBA', (card.width + 40, card.height + 40), (0, 0, 0, 0))
    out.paste((0, 0, 0, 160), (26, 30), m)
    out = out.filter(ImageFilter.GaussianBlur(10))
    out.paste(card, (14, 14), card)
    return out.rotate(tilt, expand=True, resample=Image.BICUBIC)


def _resolve_cards(th, project_dir, series):
    out = []
    for c in th.get('cards', [])[:4]:
        try:
            if ':' in c and not os.path.exists(c) and not (len(c) > 2 and c[1] == ':'):
                from .anime_images import fetch
                c = fetch(c, series)[0]                                  # "character: Kakashi Hatake"
            p = c if os.path.isabs(c) else os.path.join(project_dir, c)
            if os.path.exists(p):
                out.append(p)
        except Exception as e:
            print(f'  (thumbnail card skipped: {c}: {e})')
    return out


def hook(cfg, project_dir, out_path, vertical=True):
    th = {**_defaults(cfg), **cfg.get('thumbnail', {})}
    acc = hex2rgb(th.get('accent') or cfg.get('accent', '#FF8C28'))     # "thumbnail": {"accent": "#E24848"} = only the cover
    W, H = (1080, 1920) if vertical else (1280, 720)
    pic = None
    if th.get('picture') or th.get('image'):
        src = th.get('image')
        if src:
            src = src if os.path.isabs(src) else os.path.join(project_dir, src)
        else:
            pics = _pictures(cfg, project_dir)
            src = pics[min(int(th.get('scene', 0)), len(pics) - 1)] if pics else None
        if src and os.path.exists(src):
            pic = Image.open(src).convert('RGB')
    lvl = cfg.get('level_colors', {})
    palette = [(70, 170, 255), (46, 191, 113), (230, 120, 30), (226, 72, 72)]
    chips = [c for c in th.get('chips', []) if c][:4]
    if any(len(c) > 10 for c in chips) and 'chips' not in cfg.get('thumbnail', {}):
        chips = []                                           # long names would be unreadable as chips
    cols = [hex2rgb(lvl[c]) if c in lvl else palette[i % 4] for i, c in enumerate(chips)]
    face = face_stickers(ring=YELLOW, size=int(H * (0.12 if vertical else 0.3))).get(th.get('face', 'surprised'))

    if vertical:
        im = _rays(W, H, acc, W / 2, H * 0.36)
        d = ImageDraw.Draw(im)
        y = H * 0.07
        if th.get('top'):
            f = _fit(d, th['top'].upper(), W * 0.8, 120)
            _text(im, (W / 2, y), th['top'].upper(), f, (255, 255, 255)); y += f.size * 1.0
        for ln, f in _main_lines(d, th['main'].upper(), W * 0.94, 190):
            _text(im, (W / 2, y + f.size * 0.45), ln, f, YELLOW, stroke=max(8, f.size // 9)); y += f.size * 1.0
        if th.get('bottom'):
            f = _fit(d, th['bottom'].upper(), W * 0.8, 115)
            _text(im, (W / 2, y + f.size * 0.4), th['bottom'].upper(), f, (255, 255, 255)); y += f.size * 1.05
        bh = H * (0.2 if pic is None else 0.24)
        cards = _resolve_cards(th, project_dir, cfg.get('anime_series'))
        by0 = y + 50
        bx0, bx1 = (W * 0.22, W * 0.78) if pic is None else (W * 0.12, W * 0.88)
        if cards:                                   # character cards fan out around a narrower box
            bx0, bx1 = (W * 0.29, W * 0.71) if pic is None else (W * 0.26, W * 0.74)
            cw, ch = int(W * 0.2), int(W * 0.27)
            spots = [(0.025, -0.14, 8), (0.735, -0.14, -8), (0.045, 0.46, -5), (0.715, 0.46, 5)]
            for path, (fx, fy, tl) in zip(cards, spots):
                c_ = _card(path, cw, ch, tl)
                im.paste(c_, (int(W * fx), int(by0 + bh * fy)), c_)
        _box(im, (bx0, by0, bx1, by0 + bh), acc, content=pic, text=th.get('big'), emojis=th.get('big_emojis', []))
        y += 50 + bh + (110 if len(cards) > 2 else 40)
        if chips:
            _chips(im, chips, y + 55, W * 0.055, W * 0.945, cols, 62); y += 150
        if th.get('sub'):
            f = _fit(d, th['sub'].upper(), W * 0.85, 58)
            _text(im, (W / 2, y + 20), th['sub'].upper(), f, (255, 255, 255), stroke=5); y += 70
        body = _avatar_body(int(H - y - 10))
        bx = int(W * 0.66 - body.width / 2)
        im.paste(body, (bx, H - body.height), body)
        cta_y = H * 0.835
        if face:                                        # sticker + call to action stack under the text, left side
            fy = int(min(max(y + 20, H * 0.6), H - 150 - 40 - face.height - 30))
            im.paste(face, (int(W * 0.06), fy), face)
            cta_y = fy + face.height + 30
        if th.get('cta'):
            f = OSW(70)
            tw = d.textlength(th['cta'], font=f)
            _pill(im, (W * 0.05, cta_y, W * 0.05 + tw + 90, cta_y + 120), th['cta'], f)
        if cfg.get('handle'):
            _text(im, (W / 2, H - 38), cfg['handle'], LEX(40, 700), (255, 255, 255), stroke=3, shadow=False)
    else:
        im = _rays(W, H, acc, W * 0.36, H * 0.45, n=24)
        d = ImageDraw.Draw(im)
        colw = W * 0.6
        cx = W * 0.32
        y = H * 0.06
        if th.get('top'):
            f = _fit(d, th['top'].upper(), colw * 0.85, 70)
            _text(im, (cx, y + f.size * 0.4), th['top'].upper(), f, (255, 255, 255)); y += f.size * 0.95
        for ln, f in _main_lines(d, th['main'].upper(), colw, 120):
            _text(im, (cx, y + f.size * 0.45), ln, f, YELLOW, stroke=max(6, f.size // 9)); y += f.size * 0.98
        if th.get('bottom'):
            f = _fit(d, th['bottom'].upper(), colw * 0.85, 64)
            _text(im, (cx, y + f.size * 0.4), th['bottom'].upper(), f, (255, 255, 255)); y += f.size * 0.95
        bh = H - y - (110 if chips else 50)
        bw = min(colw * 0.8, bh * (1.6 if pic is not None else 1.9))
        cards = _resolve_cards(th, project_dir, cfg.get('anime_series'))
        if cards:
            bw = min(bw, colw * 0.55)
            cw, ch = int(H * 0.25), int(H * 0.33)
            for path, (fx, tl) in zip(cards[:2], ((cx - bw / 2 - cw * 0.85, 8), (cx + bw / 2 - cw * 0.25, -8))):
                c_ = _card(path, cw, ch, tl)
                im.paste(c_, (int(fx), int(y + 22 + bh * 0.05)), c_)
        _box(im, (cx - bw / 2, y + 22, cx + bw / 2, y + 22 + bh * 0.82), acc, content=pic, text=th.get('big'),
             emojis=th.get('big_emojis', []))
        if chips:
            _chips(im, chips, H - 48, W * 0.03, W * 0.57, cols, 34)
        body = _avatar_body(int(H * 0.95))
        im.paste(body, (int(W * 0.8 - body.width / 2), H - body.height), body)
        if th.get('cta'):
            f = OSW(44)
            tw = d.textlength(th['cta'], font=f)
            _pill(im, (W * 0.99 - tw - 60, H * 0.82, W * 0.99, H * 0.82 + 74), th['cta'], f)
    im.save(out_path, quality=93)
    print(f'  thumbnail: {out_path}')
    return out_path
