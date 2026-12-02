"""QUIZ template: hook intro, level-ups, A/B/C/D questions with countdown, reveals, half-time, rank chart."""
import math
import os
import random

from PIL import Image, ImageDraw, ImageFilter

from .. import audio as A
from ..captions import Sync
from ..avatar import Presenter, face_stickers
from ..common import (Landscape, canvas_size, FPS, H, LEX, OSW, W, emoji, ease_back, ease_out, hex2rgb, lerp, paste_c, tc, wrap, write_video)

BG = (18, 20, 27)
CARD = (34, 38, 50)
OPT = (42, 47, 61)
YELLOW = (255, 205, 80)
WHITE = (246, 246, 242)
GREY = (125, 131, 145)
GREEN = (46, 191, 113)
RED = (226, 72, 72)
OPT_COL = [(255, 140, 40), (70, 170, 255), (190, 110, 255), (255, 90, 140)]
LEVEL_PALETTE = [(70, 170, 255), (46, 191, 113), (255, 140, 40), (226, 72, 72), (190, 110, 255)]
DEFAULT_STICKERS = ['🔥', '🤯', '💯', '😱', '👏', '😎', '⚡', '🧠', '🎯', '👑']
DEFAULT_REACT = ['Easy tha na?', 'Pakka pata tha!', 'Asli fan!', 'Ye tricky tha', 'Score +1 kiya?', 'Wah!',
                 'Kitno ne galat kiya?', 'Bohot hard tha!', 'Big brain', 'Legend ho tum!']
REVEAL_FACES = ['smile', 'laugh', 'surprised']


def voice_lines(cfg):
    v = cfg['voice']
    lines = {'intro': v['intro']}
    for i, q in enumerate(cfg['questions']):
        lines[f'q{i + 1:02d}'] = q['voice_q']
        lines[f'a{i + 1:02d}'] = q['voice_a']
    if v.get('half'):
        lines['half'] = v['half']
    lines['outro'] = v['outro']
    return lines


def render(cfg, voice_paths, out_path, work_dir, project_dir='.'):
    Q = cfg['questions']
    NQ = len(Q)
    accent = hex2rgb(cfg.get('accent', '#FF8C28'))
    handle = cfg.get('handle', '')
    think = float(cfg.get('countdown_seconds', 4))
    fast = cfg.get('pace') == 'fast'          # "pace": "fast" trims every pause (animations still have time to play)
    half_after = cfg.get('half_after', NQ // 2 if cfg['voice'].get('half') else 0)
    levels = []
    for q in Q:
        if q['level'] not in levels:
            levels.append(q['level'])
    lvl_col = {l: hex2rgb(cfg.get('level_colors', {}).get(l)) if cfg.get('level_colors', {}).get(l) else LEVEL_PALETTE[i % 5]
               for i, l in enumerate(levels)}
    lvl_sub = cfg.get('level_subtitles', {})
    intro = cfg.get('intro_screen', {})
    half = cfg.get('half_screen', {})
    outro = cfg.get('outro_screen', {})

    # ---------- audio timeline ----------
    V = {k: A.join_pieces(p) for k, p in voice_paths.items()}
    dv = lambda k: len(V[k]) / A.SR
    tl = A.Timeline()
    tl.say(V['intro'], 0.15)
    tl.seg('intro', dv('intro') + (0.2 if fast else 0.5))
    prev = None
    for i, q in enumerate(Q):
        if q['level'] != prev:
            tl.sfx(A.whoosh())
            tl.sfx(A.boom(), tl.t + 0.15)
            tl.seg('level', 0.9 if fast else 1.3, qi=i)
            prev = q['level']
        tl.sfx(A.whoosh(0.25, 0.08))
        k = f'q{i + 1:02d}'
        tl.say(V[k], tl.t + 0.25)
        d = max(dv(k) + 0.3, 2.0) if fast else max(dv(k) + 0.4, 2.6)
        for j in range(len(q['options'])):
            tl.sfx(A.pop(), tl.t + 0.25 + d * 0.45 + j * 0.18)
        tl.seg('ask', d, qi=i)
        for j in range(int(think)):
            tl.sfx(A.tick(), tl.t + j)
        tl.seg('think', think, qi=i)
        tl.sfx(A.chime())
        k = f'a{i + 1:02d}'
        tl.say(V[k], tl.t + (0.2 if fast else 0.35))
        tl.seg('reveal', dv(k) + (0.5 if fast else 0.9), qi=i)
        if half_after and i + 1 == half_after and 'half' in V:
            tl.sfx(A.whoosh())
            tl.say(V['half'], tl.t + 0.3)
            tl.seg('half', dv('half') + 0.8)
    tl.sfx(A.whoosh())
    tl.say(V['outro'], tl.t + 0.3)
    tl.seg('outro', max(dv('outro') + 1.0, 5.5) if fast else max(dv('outro') + 1.2, 7.0))
    mix = os.path.join(work_dir, '_mix.wav')
    NF, mouth = tl.build(mix, FPS, cfg.get('music_volume', 0.0))
    SY = Sync(tl, V, voice_lines(cfg), cfg, out_path, A.SR)      # real word timing + .srt subtitles
    segs = tl.segs

    am = cfg.get('avatar_motion', 1.0)
    presenter = Presenter(width_px=344, motion=am)
    land = Landscape(lambda **kw: Presenter(motion=am, **kw)) if canvas_size(cfg)[0] > canvas_size(cfg)[1] else None
    faces = face_stickers()

    # ---------- optional picture cards: "image" (question subject) and "answer_image" (shown on the reveal) ----------
    def _load(p):
        if not p:
            return None
        p = p if os.path.isabs(p) else os.path.join(project_dir, p)
        return Image.open(p).convert('RGB') if os.path.exists(p) else None

    def make_card(img, frame_col, label=None, w=184, h=236):
        pic = img.copy()
        s_ = max(w / pic.width, h / pic.height)
        pic = pic.resize((max(w, round(pic.width * s_)), max(h, round(pic.height * s_))), Image.LANCZOS)
        pic = pic.crop(((pic.width - w) // 2, 0, (pic.width - w) // 2 + w, h))          # keep the top (faces)
        lab_h = 44 if label else 0
        card = Image.new('RGBA', (w + 16, h + 16 + lab_h), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle((0, 0, card.width - 1, card.height - 1), 16, fill=frame_col + (255,))
        m = Image.new('L', (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), 10, fill=255)
        card.paste(pic, (8, 8), m)
        if label:
            f_ = OSW(28)
            while f_.size > 16 and cd.textlength(label, font=f_) > w:
                f_ = OSW(f_.size - 2)
            cd.text((card.width / 2, h + 8 + lab_h / 2 + 2), label, font=f_, fill=(20, 20, 25), anchor='mm')
        sh = Image.new('RGBA', (card.width + 30, card.height + 30), (0, 0, 0, 0))
        sh.paste((0, 0, 0, 150), (18, 22), card.split()[3])
        sh = sh.filter(ImageFilter.GaussianBlur(8))
        sh.paste(card, (6, 6), card)
        return sh

    q_cards, a_cards = {}, {}
    for i_, q in enumerate(Q):
        qi_img, ai_img = _load(q.get('image')), _load(q.get('answer_image'))
        if qi_img is not None:
            q_cards[i_] = make_card(qi_img, (255, 255, 255))
        if ai_img is not None:
            a_cards[i_] = make_card(ai_img, GREEN, q['options'][q['answer']])

    def show_card(im, card, cx, cy, s, tilt):
        sc = ease_back(s / 0.4)
        if sc <= 0.02:
            return
        paste_c(im, card.rotate(tilt + 2 * math.sin(s * 2.5), expand=True, resample=Image.BICUBIC), cx, cy, sc)

    # ---------- background ----------
    random.seed(7)
    stars = [(random.uniform(0, W), random.uniform(0, H), random.uniform(14, 34), random.uniform(-1, 1), random.uniform(8, 22)) for _ in range(14)]
    glow = Image.new('RGB', (W, H), BG)
    gd = ImageDraw.Draw(glow)
    for r in range(520, 0, -8):
        gd.ellipse((W / 2 - r, -260 - r * 0.4, W / 2 + r, -260 + r * 1.4), fill=lerp(BG, lerp(BG, accent, 0.35), (1 - r / 520) ** 1.6))
    glow = glow.filter(ImageFilter.GaussianBlur(30))
    conf = [(random.uniform(-1, 1), random.uniform(-1.2, -0.4), random.choice([accent, YELLOW, GREEN, (70, 170, 255), (255, 90, 140)]),
             random.uniform(6, 12), random.uniform(0, 6.28)) for _ in range(70)]

    def background(t):
        im = glow.copy()
        d = ImageDraw.Draw(im)
        for x, y, r, spin, sp in stars:
            yy = (y - t * sp) % (H + 80) - 40
            pts = []
            for k in range(8):
                rr = r if k % 2 == 0 else r * 0.32
                a = t * spin + k * math.pi / 4
                pts.append((x + rr * math.cos(a), yy + rr * math.sin(a)))
            d.polygon(pts, fill=(30, 33, 43))
        return im, d

    def confetti(d, x0, y0, s):
        if s > 2.2:
            return
        for vx, vy, c, sz, ph in conf:
            x = x0 + vx * 420 * s
            y = y0 + vy * 900 * s + 1100 * s * s
            a = ph + s * 9
            w_, h_ = sz * abs(math.cos(a)) + 2, sz * 0.6
            d.rectangle((x - w_ / 2, y - h_ / 2, x + w_ / 2, y + h_ / 2), fill=c)

    def header(d, qi):
        lvl = Q[qi]['level']
        f = OSW(28)
        tw = d.textlength(lvl + ' LEVEL', font=f)
        d.rounded_rectangle((36, 34, 36 + tw + 36, 80), 23, fill=lvl_col[lvl])
        d.text((54, 57), lvl + ' LEVEL', font=f, fill=(15, 15, 20), anchor='lm')
        tc(d, (W - 40, 57), f'Q {qi + 1}/{NQ}', OSW(32), WHITE, 'rm')
        x0, x1 = 36, W - 36
        sw = (x1 - x0 - (NQ - 1) * 6) / NQ
        for k in range(NQ):
            c = lvl_col[Q[k]['level']] if k < qi else (WHITE if k == qi else (48, 52, 64))
            xa = x0 + k * (sw + 6)
            d.rounded_rectangle((xa, 100, xa + sw, 108), 4, fill=c)

    def question_card(d, qi, kind, s, prog):
        off = int((1 - (ease_out(s / 0.35) if kind == 'ask' else 1)) * 700)
        y0, y1 = 140, 330
        d.rounded_rectangle((32 + off, y0, W - 32 + off, y1), 26, fill=CARD)
        f = LEX(36)
        words = Q[qi]['q'].split()
        lines = wrap(d, words, f, 600)
        cur = min(len(words) - 1, int(prog * len(words))) if (kind == 'ask' and prog < 1) else None
        lh = 50
        y = (y0 + y1) / 2 - len(lines) * lh / 2 + 2
        idx = 0
        for ln in lines:
            ws = [d.textlength(w_, font=f) for w_ in ln]
            sp = d.textlength(' ', font=f)
            x = (W - (sum(ws) + sp * (len(ln) - 1))) / 2 + off
            for w_, wd in zip(ln, ws):
                col = WHITE
                if cur is not None:
                    if idx == cur:
                        d.rounded_rectangle((x - 6, y - 2, x + wd + 6, y + 46), 9, fill=accent)
                        col = (20, 20, 25)
                    elif idx > cur:
                        col = GREY
                d.text((x, y), w_, font=f, fill=col)
                x += wd + sp
                idx += 1
            y += lh

    def options(im, d, qi, kind, s, ad):
        opts, ans = Q[qi]['options'], Q[qi]['answer']
        y0, h, gap = 356, 76, 14
        for k, o in enumerate(opts[:4]):
            y = y0 + k * (h + gap)
            sc = 1
            if kind == 'ask':
                ap = (s - (0.25 + ad * 0.45 + k * 0.18)) / 0.3
                if ap <= 0:
                    continue
                sc = ease_back(ap)
            cx = W / 2
            x0, x1 = cx - (W / 2 - 40) * sc, cx + (W / 2 - 40) * sc
            fill, txt, circ = OPT, WHITE, OPT_COL[k]
            right = kind == 'reveal' and k == ans
            if kind == 'reveal':
                if right:
                    pulse = 1 + 0.04 * math.sin(min(1, s / 0.5) * math.pi)
                    x0, x1 = cx - (W / 2 - 40) * pulse, cx + (W / 2 - 40) * pulse
                    fill, circ = GREEN, (255, 255, 255)
                else:
                    fill, txt, circ = (30, 33, 42), (90, 95, 108), (70, 74, 88)
            d.rounded_rectangle((x0, y, x1, y + h), 22, fill=fill)
            if sc > 0.6:
                d.ellipse((x0 + 14, y + 13, x0 + 64, y + 63), fill=circ)
                tc(d, (x0 + 39, y + 39), 'ABCD'[k], OSW(30), GREEN if right else (20, 20, 25))
                d.text((x0 + 84, y + h / 2), o, font=LEX(31), fill=(255, 255, 255) if right else txt, anchor='lm')
                if right:
                    paste_c(im, emoji('✅', 44), x1 - 44, y + h / 2, ease_back(s / 0.35))
        return y0, h, gap

    def timer(im, d, s):
        frac = 1 - s / think
        y = 770
        tc(d, (W / 2, y - 30), cfg.get('comment_prompt', 'Comment karo: A, B, C ya D?'), LEX(26), YELLOW)
        paste_c(im, emoji('👇', 30), W / 2 + 230, y - 30, 1 + 0.15 * math.sin(s * 8))
        d.rounded_rectangle((60, y, W - 60, y + 22), 11, fill=(40, 44, 56))
        col = lerp(GREEN, YELLOW, min(1, (1 - frac) * 2)) if frac > 0.5 else lerp(YELLOW, RED, min(1, (0.5 - frac) * 2))
        if frac > 0.01:
            d.rounded_rectangle((60, y, 60 + (W - 120) * frac, y + 22), 11, fill=col)
        tc(d, (W / 2, y + 60), str(max(1, math.ceil(think - s))), OSW(54), col)

    def sticker_face(im, key, cx, cy, s, rot=0):
        sc = ease_back(s / 0.35)
        if sc <= 0.02 or key not in faces:
            return
        fimg = faces[key].rotate(rot, expand=True, resample=Image.BICUBIC) if rot else faces[key]
        paste_c(im, fimg, cx, cy, sc * 0.82)

    def frame(f):
        t = f / FPS
        sg = next((x for x in segs if x['st'] <= t < x['en']), segs[-1])
        kind, s, qi = sg['kind'], t - sg['st'], sg.get('qi')
        im, d = background(t)
        hop = 0
        if kind == 'intro':
            a = ease_back(s / 0.5)
            tc(d, (W / 2, 150), intro.get('line1', ''), OSW(int(46 * a) + 1), GREY)
            tc(d, (W / 2, 220), intro.get('line2', ''), OSW(int(86 * a) + 1), accent)
            tc(d, (W / 2, 300), intro.get('line3', ''), OSW(int(52 * a) + 1), WHITE)
            if intro.get('emoji'):
                paste_c(im, emoji(intro['emoji'], 70), W / 2 + 250, 300, ease_back((s - 0.5) / 0.4))
            for k, (e, r) in enumerate(intro.get('rules', [])[:3]):
                ap = ease_out((s - 1.2 - k * 0.6) / 0.4)
                if ap <= 0:
                    continue
                y = 410 + k * 92
                x = 70 - (1 - ap) * 300
                d.rounded_rectangle((x, y, x + W - 140, y + 72), 20, fill=CARD)
                paste_c(im, emoji(e, 40), x + 44, y + 36)
                d.text((x + 84, y + 36), r, font=LEX(28), fill=WHITE, anchor='lm')
        elif kind == 'level':
            lvl = Q[qi]['level']
            a = ease_back(s / 0.45)
            shake = int(8 * math.sin(s * 60) * max(0, 0.3 - s) / 0.3)
            tc(d, (W / 2 + shake, 300), 'LEVEL UP!' if qi else 'START!', OSW(int(60 * a) + 1), WHITE)
            d.rounded_rectangle((W / 2 - 220 * a, 360, W / 2 + 220 * a, 470), 30, fill=lvl_col[lvl])
            tc(d, (W / 2 + shake, 415), lvl, OSW(int(76 * a) + 1), (15, 15, 20))
            paste_c(im, emoji('⚡', 70), W / 2 - 270, 415, a)
            paste_c(im, emoji('⚡', 70), W / 2 + 270, 415, a)
            if lvl_sub.get(lvl):
                tc(d, (W / 2, 530), lvl_sub[lvl], LEX(30), GREY)
        elif kind in ('ask', 'think', 'reveal'):
            header(d, qi)
            ask = next(x for x in segs if x['kind'] == 'ask' and x.get('qi') == qi)
            ad = ask['en'] - ask['st']
            question_card(d, qi, kind, s, s / ad if kind == 'ask' else 1)
            y0, h, gap = options(im, d, qi, kind, s, ad)
            if kind == 'think':
                timer(im, d, s)
            if kind == 'reveal':
                q = Q[qi]
                ya = y0 + q['answer'] * (h + gap)
                hop = 18 * max(0, math.sin(min(1, s / 0.4) * math.pi))
                confetti(d, W / 2, 360, s)
                st_ = emoji(q.get('sticker', DEFAULT_STICKERS[qi % 10]), 96)
                paste_c(im, st_.rotate(12 * math.sin(s * 5), expand=True, resample=Image.BICUBIC), W - 90, ya - 40, ease_back((s - 0.15) / 0.4))
                ap = ease_out((s - 0.4) / 0.4)
                if ap > 0:
                    txt = q.get('react', DEFAULT_REACT[qi % 10])
                    fr = LEX(30)
                    tw = d.textlength(txt, font=fr)
                    yb = 765 + (1 - ap) * 40
                    d.rounded_rectangle((W / 2 - tw / 2 - 28, yb, W / 2 + tw / 2 + 28, yb + 58), 29, fill=YELLOW)
                    tc(d, (W / 2, yb + 29), txt, fr, (25, 22, 15))
        elif kind == 'half':
            a = ease_back(s / 0.5)
            tc(d, (W / 2, 230), half.get('title', 'HALF TIME!'), OSW(int(96 * a) + 1), YELLOW)
            paste_c(im, emoji(half.get('emoji', '🔥'), 90), W / 2, 360, a)
            tc(d, (W / 2, 470), half.get('sub', ''), OSW(int(54 * a) + 1), WHITE)
            ap = ease_out((s - 0.8) / 0.4)
            if ap > 0 and half.get('cta'):
                d.rounded_rectangle((90, 540, W - 90, 640), 30, fill=accent)
                tc(d, (W / 2, 590), half['cta'], OSW(46), (20, 20, 25))
        elif kind == 'outro':
            tc(d, (W / 2, 120), outro.get('title1', 'TUMHARA'), OSW(44), GREY)
            tc(d, (W / 2, 185), outro.get('title2', 'RANK'), OSW(80), accent)
            rank_cols = [GREY] + [lvl_col[l] for l in levels] + [YELLOW]
            ranks = outro.get('ranks', [])
            for k, (sc_, nm, e) in enumerate(ranks[:5]):
                ap = ease_out((s - 0.4 - k * 0.35) / 0.4)
                if ap <= 0:
                    continue
                y = 260 + k * 88
                x = 50 + (1 - ap) * 500
                col = YELLOW if k == len(ranks) - 1 else rank_cols[min(k, len(rank_cols) - 1)]
                d.rounded_rectangle((x, y, x + W - 100, y + 74), 22, fill=CARD)
                d.rounded_rectangle((x, y, x + 110, y + 74), 22, fill=col)
                tc(d, (x + 55, y + 37), sc_, OSW(36), (20, 20, 25))
                d.text((x + 134, y + 37), nm, font=LEX(32), fill=WHITE, anchor='lm')
                paste_c(im, emoji(e, 46), x + W - 150, y + 37)
            ap = ease_back((s - 2.4) / 0.5)
            if ap > 0:
                tc(d, (W / 2, 735), outro.get('cta', 'Apna score comment karo!'), OSW(int(44 * ap) + 1), YELLOW)
                paste_c(im, emoji('👇', 50), W / 2, 790, ap * (1 + 0.1 * math.sin(s * 6)))
        if not land:
            presenter.draw(im, f, t, mouth[min(f, NF - 1)], hop)
        if kind in ('ask', 'think') and qi in q_cards:          # question subject: bottom-right
            ask_s = s if kind == 'ask' else s + 99
            show_card(im, q_cards[qi], W - 118, 1030, ask_s - 0.3, 7)
        if kind == 'reveal' and qi in a_cards:                  # answer character: bottom-left
            show_card(im, a_cards[qi], 118, 1020, s - 0.2, -7)
        if kind == 'think':
            sticker_face(im, 'thinking', 120, 1050, s, 6 * math.sin(s * 3))
        elif kind == 'reveal':
            sticker_face(im, Q[qi].get('face', REVEAL_FACES[qi % 3]), W - 120, 1050, s - 0.1, -6 * math.sin(s * 4))
        elif kind == 'half':
            sticker_face(im, 'laugh', W - 120, 1050, s - 0.6, -5)
        elif kind == 'outro':
            sticker_face(im, 'smile', 120, 1050, s - 2.6, 5)
        if handle:
            tc(d, (W / 2, 16), handle, LEX(16, 500), (150, 155, 165))
        return land.compose(im, f, t, mouth[min(f, NF - 1)], hop) if land else im

    print(f'  video length {tl.t:.1f}s')
    write_video(out_path, NF, frame, mix, size=canvas_size(cfg))
    return frame, segs
