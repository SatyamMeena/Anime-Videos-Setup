"""RANKING template: hook + grid, spoiler alert, key decisions, countdown of ranked items with image, steps, meter."""
import math
import os
import random

from PIL import Image, ImageDraw

from .. import audio as A
from ..captions import Sync
from ..avatar import Presenter, face_stickers
from ..parallax import Parallax
from ..common import (Landscape, canvas_size, FPS, H, LEX, OSW, W, emoji, ease_back, ease_out, hex2rgb, lerp, paste_c, tc, write_video)

PINK, YELLOW, CYAN = (255, 70, 140), (255, 214, 90), (60, 220, 255)
WHITE, INK, GREY = (250, 248, 252), (22, 12, 30), (190, 170, 205)
CARD = (40, 18, 58)


def voice_lines(cfg):
    v = cfg['voice']
    lines = {'intro': v['intro']}
    if cfg.get('spoiler') and v.get('spoiler'):
        lines['spoiler'] = v['spoiler']
    if cfg.get('steps') and v.get('steps'):
        lines['steps'] = v['steps']
    for it in cfg['items']:
        lines[f"item{it['rank']}"] = it['voice']
    lines['outro'] = v['outro']
    return lines


def mood_col(m):
    return lerp((235, 60, 70), (60, 210, 120), m)


def render(cfg, voice_paths, out_path, work_dir, project_dir='.'):
    items = cfg['items']
    N = len(items)
    handle = cfg.get('handle', '')
    intro = cfg.get('intro_screen', {})
    outro = cfg.get('outro_screen', {})
    steps = cfg.get('steps')
    accent = hex2rgb(cfg.get('accent', '#FF468C'))

    # ---------- audio ----------
    V = {}
    for k, p in voice_paths.items():
        V[k] = A.join_pieces(p, tempo=1.15 if k == 'spoiler' else 1.0)
    dv = lambda k: len(V[k]) / A.SR
    tl = A.Timeline()
    tl.say(V['intro'], 0.1)
    tl.seg('intro', dv('intro') + 0.6)
    if 'spoiler' in V:
        tl.sfx(A.whoosh())
        tl.sfx(A.tone(880, 0.4, 0.12, 6), tl.t + 0.1)
        tl.say(V['spoiler'], tl.t + 0.1)
        tl.seg('spoiler', dv('spoiler') + 0.15)
    if 'steps' in V:
        tl.sfx(A.whoosh())
        tl.say(V['steps'], tl.t + 0.2)
        tl.seg('steps', dv('steps') + 0.45)
    for it in items:
        k = f"item{it['rank']}"
        tl.sfx(A.whoosh(0.3, 0.09))
        tl.sfx(A.boom(), tl.t + 0.12)
        tl.say(V[k], tl.t + 0.3)
        for j in range(len(it.get('chips', []))):
            tl.sfx(A.pop(), tl.t + 0.3 + dv(k) * (0.35 + j * 0.15))
        tl.seg('item', dv(k) + 0.55, it=it)
    tl.sfx(A.whoosh())
    tl.say(V['outro'], tl.t + 0.2)
    tl.seg('outro', max(dv('outro') + 1.2, 5.0))
    mix = os.path.join(work_dir, '_mix.wav')
    NF, mouth = tl.build(mix, FPS, cfg.get('music_volume', 1.0))
    SY = Sync(tl, V, voice_lines(cfg), cfg, out_path, A.SR)      # real word timing + .srt subtitles
    segs = tl.segs

    am = cfg.get('avatar_motion', 1.0)
    presenter = Presenter(width_px=313, motion=am)
    land = Landscape(lambda **kw: Presenter(motion=am, **kw)) if canvas_size(cfg)[0] > canvas_size(cfg)[1] else None
    faces = face_stickers(ring=PINK)

    # ---------- background: sunset ----------
    bgi = Image.new('RGB', (W, H))
    bd = ImageDraw.Draw(bgi)
    top, mid, low = hex2rgb(cfg.get('bg_top', '#16082A')), hex2rgb(cfg.get('bg_mid', '#461050')), hex2rgb(cfg.get('bg_low', '#FF5F78'))
    for y in range(H):
        k = y / H
        c = lerp(top, mid, min(1, k / 0.55)) if k < 0.55 else lerp(mid, low, (k - 0.55) / 0.45)
        bd.line((0, y, W, y), fill=c)
    if cfg.get('sun', True):
        sc_, R = (W // 2, 1040), 250
        sun = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sun)
        for yy in range(sc_[1] - R, sc_[1] + R):
            k = (yy - (sc_[1] - R)) / (2 * R)
            half = math.sqrt(max(0, R * R - (yy - sc_[1]) ** 2))
            if not (k > 0.45 and int((yy - sc_[1]) / 14) % 2 == 0):
                sd.line((sc_[0] - half, yy, sc_[0] + half, yy), fill=lerp((255, 220, 90), (255, 60, 140), k) + (255,))
        bgi.paste(sun, (0, 0), sun)
    bd.rectangle((0, 1220, W, H), fill=top)
    random.seed(2)
    stars = [(random.uniform(0, W), random.uniform(0, 620), random.uniform(0.6, 2.2), random.uniform(0, 6)) for _ in range(70)]

    shots = {}
    for it in items:
        p = it.get('image')
        if p:
            p = p if os.path.isabs(p) else os.path.join(project_dir, p)
            if os.path.exists(p):
                shots[it['rank']] = Image.open(p).convert('RGB')
            else:
                print(f"  (image not found, using emoji card instead): {p}")
    PX = Parallax(cfg)
    PX.warm(shots, {it['rank']: it.get('motion') for it in items})
    grad = Image.new('L', (W, 430), 255)
    gd = ImageDraw.Draw(grad)
    for y in range(430):
        gd.line((0, y, W, y), fill=int(255 * min(1, (430 - y) / 150)))

    def background(t):
        im = bgi.copy()
        d = ImageDraw.Draw(im)
        for x, y, r, ph in stars:
            a = 0.5 + 0.5 * math.sin(t * 2 + ph)
            d.ellipse((x - r, y - r, x + r, y + r), fill=lerp((60, 30, 80), (255, 255, 255), a * 0.8))
        return im, d

    def header(d, label):
        if handle:
            tc(d, (W / 2, 18), handle, LEX(16, 500), GREY)
        if label:
            tc(d, (W / 2, 52), label, OSW(26), YELLOW)

    def card(d, x, y, w, h, it, sc):
        if sc <= 0.05:
            return
        cx, cy = x + w / 2, y + h / 2
        w2, h2 = w * sc / 2, h * sc / 2
        mc = mood_col(it.get('mood', 0.5))
        d.rounded_rectangle((cx - w2, cy - h2, cx + w2, cy + h2), 16, fill=CARD, outline=mc, width=3)
        if sc > 0.7:
            tc(d, (cx - w2 + 34, cy), str(it['rank']), OSW(38), YELLOW)
            t = it['title'] if len(it['title']) < 16 else it['title'][:15] + '…'
            d.text((cx - w2 + 64, cy - 15), t, font=OSW(20), fill=WHITE, anchor='lm')
            tag = it.get('tag', '')
            if tag:
                d.rounded_rectangle((cx - w2 + 64, cy + 3, cx - w2 + 64 + d.textlength(tag, font=LEX(13)) + 16, cy + 25), 11, fill=mc)
                d.text((cx - w2 + 72, cy + 14), tag, font=LEX(13), fill=INK, anchor='lm')

    def grid(d, s, y0=330, stagger=0.15):
        order = sorted(items, key=lambda e: e['rank'])[:10]
        for i, it in enumerate(order):
            card(d, 40 + (i % 2) * 330, y0 + (i // 2) * 92, 310, 80, it, ease_back((s - 0.3 - i * stagger) / 0.35))

    def frame(f):
        t = f / FPS
        sg = next((x for x in segs if x['st'] <= t < x['en']), segs[-1])
        kind, s = sg['kind'], t - sg['st']
        im, d = background(t)
        hop = 0
        if kind == 'intro':
            header(d, None)
            a = ease_back(s / 0.5)
            tc(d, (W / 2, 120), intro.get('title', ''), OSW(int(96 * a) + 1), WHITE, stroke=4, stroke_fill=accent)
            tc(d, (W / 2, 210), intro.get('sub', ''), OSW(int(58 * a) + 1), YELLOW, stroke=3)
            b = ease_back((s - 1.0) / 0.4)
            if b > 0 and intro.get('hook'):
                tc(d, (W / 2 - 20, 280), intro['hook'], OSW(int(40 * b) + 1), WHITE, stroke=2)
                if intro.get('hook_emoji'):
                    tw = d.textlength(intro['hook'], font=OSW(40))
                    paste_c(im, emoji(intro['hook_emoji'], 50), W / 2 + tw / 2 + 15, 280, b)
            grid(d, s - 0.8)
        elif kind == 'spoiler':
            header(d, None)
            a = ease_back(s / 0.25)
            shake = int(10 * math.sin(s * 50) * max(0, 0.3 - s) / 0.3)
            band = Image.new('RGB', (W + 200, 120), (255, 210, 40))
            bdd = ImageDraw.Draw(band)
            o = (s * 120) % 80
            for k in range(-2, 20):
                bdd.polygon([(k * 80 - o, 0), (k * 80 + 40 - o, 0), (k * 80 - o, 120), (k * 80 - 40 - o, 120)], fill=(20, 20, 20))
            band = band.rotate(-6, expand=True, resample=Image.BICUBIC, fillcolor=(0, 0, 0))
            im.paste(band, (-100, 360), band.convert('L').point(lambda v: 255 if v > 0 else 0))
            paste_c(im, emoji('⚠️', 120), W / 2, 250 + shake, a)
            tc(d, (W / 2 + shake, 590), 'SPOILER ALERT!', OSW(int(76 * a) + 1), YELLOW, stroke=4)
            b = ease_out((s - 0.35) / 0.25)
            if b > 0:
                tc(d, (W / 2, 680), cfg.get('spoiler_line1', 'Game khatam nahi kiya?'), LEX(32), WHITE)
                tc(d, (W / 2, 726), cfg.get('spoiler_line2', 'Yahin ruk jao!'), LEX(32), PINK)
        elif kind == 'steps':
            header(d, steps.get('header', ''))
            nodes = steps.get('nodes', [])[:3]
            dur = sg['en'] - sg['st']
            for i, (e_, lab) in enumerate(nodes):
                y = 200 + i * 190
                ap = ease_back((s - 0.6 - i * dur * 0.18) / 0.4)
                if i and ap > 0:
                    d.line((W / 2, y - 120, W / 2, y - 70), fill=CYAN, width=6)
                if ap <= 0:
                    continue
                d.rounded_rectangle((W / 2 - 200 * ap, y - 65 * ap, W / 2 + 200 * ap, y + 65 * ap), 30, fill=CARD, outline=CYAN, width=4)
                paste_c(im, emoji(e_, 70), W / 2 - 120, y, ap)
                tc(d, (W / 2 + 40, y), lab, OSW(int(56 * ap) + 1), WHITE)
            paste_c(im, faces['thinking'], W - 105, 900, ease_back((s - 1) / 0.4) * 0.8)
        elif kind == 'item':
            it = sg['it']
            rank, mood = it['rank'], it.get('mood', 0.5)
            dur = sg['en'] - sg['st']
            header(d, f"{cfg.get('item_label', 'RANK')} #{rank}  ·  {items.index(it) + 1}/{N}")
            if rank in shots:
                shot = shots[rank]
                z = 1.0 + 0.08 * (s / dur)
                sw, sh = int(W * z), int(W * z * shot.height / shot.width)
                if sh < 430:
                    sh, sw = int(430 * z), int(430 * z * shot.width / shot.height)
                img = PX.frame(rank, shot, W, 430, s, dur, it.get('motion')) or \
                    shot.resize((sw, sh), Image.BILINEAR).crop(((sw - W) // 2, (sh - 430) // 2, (sw - W) // 2 + W, (sh - 430) // 2 + 430))
                fade = ease_out(s / 0.35)
                im.paste(img, (0, 78), grad.point(lambda v: int(v * fade)))
            else:
                paste_c(im, emoji(it.get('emoji', '⭐'), 200), W / 2, 270, ease_back(s / 0.5))
            a = ease_back(s / 0.4)
            d.ellipse((70 - 52 * a, 150 - 52 * a, 70 + 52 * a, 150 + 52 * a), fill=mood_col(mood), outline=WHITE, width=3)
            tc(d, (70, 148), f'#{rank}', OSW(int(52 * a) + 1), WHITE, stroke=2)
            if rank in shots and it.get('emoji'):
                paste_c(im, emoji(it['emoji'], 74).rotate(10 * math.sin(s * 4), expand=True, resample=Image.BICUBIC), W - 70, 150, ease_back((s - 0.5) / 0.4))
            b = ease_out((s - 0.25) / 0.35)
            off = (1 - b) * 600
            title = it['title']
            tc(d, (W / 2 + off, 475), title, OSW(54 if len(title) < 15 else 44), WHITE, stroke=4)
            tag = it.get('tag', '')
            if tag:
                tw = d.textlength(tag, font=LEX(22)) + 36
                d.rounded_rectangle((W / 2 - tw / 2 + off, 512, W / 2 + tw / 2 + off, 550), 19, fill=mood_col(mood))
                tc(d, (W / 2 + off, 531), tag, LEX(22), INK)
            chips = it.get('chips', [])[:3]
            if chips:
                d.text((50, 566), cfg.get('chips_label', 'KAISE MILEGA?'), font=OSW(24), fill=CYAN)
            for k, (lab, val) in enumerate(chips):
                cp = ease_back((s - dur * (0.35 + k * 0.15)) / 0.3)
                if cp <= 0:
                    continue
                y = 602 + k * 56
                x0 = 50 - (1 - cp) * 400
                lw = d.textlength(lab, font=OSW(21)) + 26
                d.rounded_rectangle((x0, y, x0 + W - 100, y + 46), 23, fill=CARD)
                d.rounded_rectangle((x0, y, x0 + lw, y + 46), 23, fill=PINK)
                tc(d, (x0 + lw / 2, y + 23), lab, OSW(21), WHITE)
                d.text((x0 + lw + 16, y + 23), val, font=LEX(24), fill=WHITE, anchor='lm')
            sy = 602 + len(chips) * 56 + 8
            c = ease_out((s - dur * 0.55) / 0.4)
            if c > 0 and it.get('story'):
                d.polygon([(52, sy + 5), (52, sy + 25), (70, sy + 15)], fill=YELLOW)
                d.text((84, sy), it['story'], font=LEX(23, 600), fill=lerp((40, 14, 58), YELLOW, c), stroke_width=3, stroke_fill=INK)
            if cfg.get('meter', True):
                my = 838
                for i in range(20):
                    x = 140 + i * 22
                    d.rounded_rectangle((x, my, x + 17, my + 13), 4, fill=mood_col(i / 19) if i / 19 <= mood + 0.001 else (60, 40, 75))
                paste_c(im, emoji('😭', 30), 112, my + 6)
                paste_c(im, emoji('😄', 30), 610, my + 6)
            fc = it.get('face', 'neutral')
            if fc in faces:
                paste_c(im, faces[fc], 105, 1010, ease_back((s - dur * 0.6) / 0.4) * 0.74)
            if mood >= 0.95 and s > dur * 0.6:
                hop = 14 * max(0, math.sin(min(1, (s - dur * 0.6) / 0.5) * math.pi))
        else:
            header(d, None)
            a = ease_back(s / 0.45)
            tc(d, (W / 2, 110), outro.get('title1', ''), OSW(int(56 * a) + 1), WHITE, stroke=3)
            tc(d, (W / 2, 180), outro.get('title2', ''), OSW(int(70 * a) + 1), YELLOW, stroke=3)
            grid(d, s + 0.2, y0=260, stagger=0.08)
            b = ease_back((s - 1.6) / 0.4)
            if b > 0 and outro.get('cta'):
                d.rounded_rectangle((90, 650, W - 90, 720), 35, fill=PINK)
                tc(d, (W / 2 - 18, 685), outro['cta'], OSW(36), WHITE)
                paste_c(im, emoji('👇', 44), W - 125, 685, b)
            paste_c(im, faces['smile'], W - 105, 920, ease_back((s - 0.8) / 0.4) * 0.78)
        if not land:
            presenter.draw(im, f, t, mouth[min(f, NF - 1)], hop)
        return land.compose(im, f, t, mouth[min(f, NF - 1)], hop) if land else im

    print(f'  video length {tl.t:.1f}s')
    write_video(out_path, NF, frame, mix, size=canvas_size(cfg))
    return frame, segs
