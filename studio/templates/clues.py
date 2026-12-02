"""GUESS FROM CLUES template: each round reveals clues one by one (fewer clues = more points), then the answer."""
import math
import os
import random

from PIL import Image

from .. import audio as A
from ..captions import Sync
from ..common import FPS, LEX, OSW, canvas_size, ease_back, ease_out, emoji, lerp, paste_c, tc, write_video
from ._base import GREEN, GREY, INK, RED, WHITE, YELLOW, Stage, cover, karaoke, rounded_mask


def voice_lines(cfg):
    v = cfg['voice']
    lines = {'intro': v['intro']}
    for i, r in enumerate(cfg['rounds']):
        for j, c in enumerate(r['voice_clues']):
            lines[f'r{i + 1}c{j + 1}'] = c
        lines[f'r{i + 1}a'] = r['voice_answer']
    lines['outro'] = v['outro']
    return lines


def render(cfg, voice_paths, out_path, work_dir, project_dir='.'):
    R = cfg['rounds']
    NR = len(R)
    guess_s = float(cfg.get('guess_seconds', 2.5))
    final_s = float(cfg.get('final_seconds', 3))
    intro = cfg.get('intro_screen', {})
    outro = cfg.get('outro_screen', {})

    V = {k: A.join_pieces(p) for k, p in voice_paths.items()}
    dv = lambda k: len(V[k]) / A.SR
    tl = A.Timeline()
    tl.say(V['intro'], 0.15)
    tl.seg('intro', dv('intro') + 0.6)
    for i, r in enumerate(R):
        tl.sfx(A.whoosh())
        tl.sfx(A.boom(0.3), tl.t + 0.1)
        tl.seg('round', 1.1, ri=i)
        nclues = len(r['clues'])
        for j in range(nclues):
            k = f'r{i + 1}c{j + 1}'
            tl.sfx(A.pop(), tl.t + 0.05)
            tl.say(V[k], tl.t + 0.25)
            tl.seg('clue', dv(k) + 0.45, ri=i, cj=j)
            wait = final_s if j == nclues - 1 else guess_s
            for q in range(int(wait)):
                tl.sfx(A.tick(), tl.t + q)
            tl.seg('guess', wait, ri=i, cj=j)
        tl.sfx(A.chime())
        k = f'r{i + 1}a'
        tl.say(V[k], tl.t + 0.35)
        tl.seg('answer', dv(k) + 1.0, ri=i)
    tl.sfx(A.whoosh())
    tl.say(V['outro'], tl.t + 0.3)
    tl.seg('outro', max(dv('outro') + 1.2, 6.5))
    mix = os.path.join(work_dir, '_mix.wav')
    NF, mouth = tl.build(mix, FPS, cfg.get('music_volume', 0.0))
    SY = Sync(tl, V, voice_lines(cfg), cfg, out_path, A.SR)      # real word timing + .srt subtitles
    segs = tl.segs

    S = Stage(cfg)
    W, H = S.W, S.H
    x0, y0, x1, y1 = S.content
    CW, CH = x1 - x0, y1 - y0
    k = CH / 804
    acc = S.accent
    imgs = {}
    for i, r in enumerate(R):
        p = r.get('image')
        if p:
            p = p if os.path.isabs(p) else os.path.join(project_dir, p)
            if os.path.exists(p):
                imgs[i] = Image.open(p).convert('RGB')
    random.seed(4)
    conf = [(random.uniform(-1, 1), random.uniform(-1.2, -0.4), random.choice([acc, YELLOW, GREEN, (70, 170, 255), (255, 90, 140)]),
             random.uniform(6, 12), random.uniform(0, 6.28)) for _ in range(60)]

    box_top, box_bot = y0 + int(0.08 * CH), y0 + int(0.33 * CH)
    clue_top, clue_h = y0 + int(0.37 * CH), int(0.155 * CH)

    def header(d, i):
        f = OSW(int(28 * k))
        lab = f'ROUND {i + 1}/{NR}'
        tw = d.textlength(lab, font=f)
        d.rounded_rectangle((x0, y0, x0 + tw + 34, y0 + int(44 * k)), int(22 * k), fill=acc)
        d.text((x0 + 17, y0 + int(22 * k)), lab, font=f, fill=INK, anchor='lm')
        tc(d, (x1, y0 + int(22 * k)), cfg.get('points_label', 'Jaldi guess = zyada points'), LEX(int(20 * k), 600), GREY, 'rm')

    def mystery(im, d, i, s, cj_done):
        pulse = 1 + 0.03 * math.sin(s * 5)
        d.rounded_rectangle((x0, box_top, x1, box_bot), int(28 * k), fill=S.card, outline=acc, width=3)
        tc(d, ((x0 + x1) / 2, (box_top + box_bot) / 2 - int(14 * k)), '?', OSW(int(120 * k * pulse)), acc)
        tc(d, ((x0 + x1) / 2, box_bot - int(26 * k)), cfg.get('mystery_label', 'KAUN HAI YE?'), OSW(int(26 * k)), WHITE)

    def clue_card(im, d, i, j, s, active, prog):
        y = clue_top + j * (clue_h + int(12 * k))
        ap = ease_out(s / 0.3) if active else 1
        off = (1 - ap) * CW
        pts = len(R[i]['clues']) - j
        d.rounded_rectangle((x0 + off, y, x1 + off, y + clue_h), int(20 * k), fill=S.card)
        bx = x0 + off + int(16 * k)
        d.rounded_rectangle((bx, y + int(14 * k), bx + int(96 * k), y + clue_h - int(14 * k)), int(16 * k), fill=acc if active else lerp(S.card, acc, 0.45))
        tc(d, (bx + int(48 * k), y + clue_h / 2 - int(12 * k)), f'CLUE {j + 1}', OSW(int(20 * k)), INK)
        tc(d, (bx + int(48 * k), y + clue_h / 2 + int(16 * k)), f'{pts} pts', LEX(int(17 * k), 700), INK)
        karaoke(d, R[i]['clues'][j], (bx + int(104 * k), y, x1 + off - 10, y + clue_h), LEX(int(30 * k), 600), prog, acc,
                highlight=active)

    def timer(im, d, s, dur, final):
        frac = max(0, 1 - s / dur)
        y = y0 + int(0.92 * CH)
        label = cfg.get('final_prompt', 'Final answer? Comment karo!') if final else cfg.get('guess_prompt', 'Guess kiya? Comment karo!')
        tc(d, ((x0 + x1) / 2 - 18, y - int(26 * k)), label, LEX(int(25 * k)), YELLOW)
        paste_c(im, emoji('👇', int(28 * k)), (x0 + x1) / 2 + d.textlength(label, font=LEX(int(25 * k))) / 2 + 4, y - int(26 * k),
                1 + 0.15 * math.sin(s * 8))
        col = lerp(GREEN, YELLOW, min(1, (1 - frac) * 2)) if frac > 0.5 else lerp(YELLOW, RED, min(1, (0.5 - frac) * 2))
        d.rounded_rectangle((x0 + 20, y, x1 - 20, y + int(18 * k)), 9, fill=lerp(S.card, (0, 0, 0), 0.2))
        if frac > 0.01:
            d.rounded_rectangle((x0 + 20, y, x0 + 20 + (CW - 40) * frac, y + int(18 * k)), 9, fill=col)

    def answer(im, d, i, s):
        r = R[i]
        a = ease_back(s / 0.45)
        top, bot = box_top, y0 + int(0.80 * CH)
        cx = (x0 + x1) / 2
        h = (bot - top) * a
        t2 = top + ((bot - top) - h) / 2
        d.rounded_rectangle((x0, t2, x1, t2 + h), int(28 * k), fill=S.card, outline=GREEN, width=4)
        if a > 0.6:
            ih = int((bot - top) * 0.70)
            if i in imgs:
                pic = cover(imgs[i], CW - 40, ih, 1 + 0.05 * s)
                im.paste(pic, (x0 + 20, top + 20), rounded_mask(pic.width, pic.height, int(20 * k)))
            else:
                paste_c(im, emoji(r.get('emoji', '⭐'), int(ih * 0.75)), cx, top + 20 + ih / 2, ease_back((s - 0.1) / 0.4))
            tc(d, (cx, top + 20 + ih + (bot - top - ih - 20) / 2), r['answer'], OSW(int(66 * k)), WHITE, stroke=3)
        paste_c(im, emoji('✅', int(56 * k)), x1 - int(30 * k), top + int(30 * k), ease_back((s - 0.3) / 0.3))
        if s < 2.2:
            for vx, vy, c, sz, ph in conf:
                x = cx + vx * 420 * s
                y = top + 120 + vy * 900 * s + 1100 * s * s
                w_ = sz * abs(math.cos(ph + s * 9)) + 2
                d.rectangle((x - w_ / 2, y - sz * 0.3, x + w_ / 2, y + sz * 0.3), fill=c)
        if r.get('fact'):
            fp = ease_out((s - 0.9) / 0.4)
            if fp > 0:
                karaoke(d, r['fact'], (x0, bot + int(10 * k), x1, y1), LEX(int(25 * k), 600), 1, acc, fill=lerp(S.bg, YELLOW, fp))

    def frame(f):
        t = f / FPS
        sg = next((x for x in segs if x['st'] <= t < x['en']), segs[-1])
        kind, s = sg['kind'], t - sg['st']
        im, d = S.background(t)
        hop = 0
        cx = (x0 + x1) / 2
        if kind == 'intro':
            a = ease_back(s / 0.5)
            tc(d, (cx, y0 + int(80 * k)), intro.get('line1', ''), OSW(int(46 * k * a) + 1), GREY)
            tc(d, (cx, y0 + int(150 * k)), intro.get('line2', ''), OSW(int(82 * k * a) + 1), acc)
            tc(d, (cx, y0 + int(225 * k)), intro.get('line3', ''), OSW(int(46 * k * a) + 1), WHITE)
            for n, (e, txt) in enumerate(intro.get('rules', [])[:3]):
                ap = ease_out((s - 1.0 - n * 0.5) / 0.4)
                if ap <= 0:
                    continue
                y = y0 + int((310 + n * 92) * k)
                x = x0 + 30 - (1 - ap) * 300
                d.rounded_rectangle((x, y, x + CW - 60, y + int(72 * k)), 20, fill=S.card)
                paste_c(im, emoji(e, int(40 * k)), x + 44, y + int(36 * k))
                d.text((x + 84, y + int(36 * k)), txt, font=LEX(int(27 * k)), fill=WHITE, anchor='lm')
        elif kind == 'round':
            a = ease_back(s / 0.4)
            tc(d, (cx, y0 + CH * 0.36), f'ROUND {sg["ri"] + 1}', OSW(int(96 * k * a) + 1), WHITE, stroke=3)
            tc(d, (cx, y0 + CH * 0.48), f'{len(R[sg["ri"]]["clues"])} CLUES · 1 ANSWER', OSW(int(34 * k * a) + 1), acc)
        elif kind in ('clue', 'guess'):
            i, j = sg['ri'], sg['cj']
            header(d, i)
            mystery(im, d, i, t, j)
            for q in range(j + 1):
                active = (q == j)
                prog = SY.prog(t, sg['st'], s / (sg['en'] - sg['st'])) if (active and kind == 'clue') else 1
                clue_card(im, d, i, q, s if (active and kind == 'clue') else 9, active, prog)
            if kind == 'guess':
                timer(im, d, s, sg['en'] - sg['st'], j == len(R[i]['clues']) - 1)
                S.face(im, 'thinking', s, which=2, rot=6 * math.sin(s * 3))
        elif kind == 'answer':
            i = sg['ri']
            header(d, i)
            answer(im, d, i, s)
            hop = 16 * max(0, math.sin(min(1, s / 0.4) * math.pi))
            S.face(im, R[i].get('face', ['surprised', 'laugh', 'smile'][i % 3]), s - 0.2, rot=-6 * math.sin(s * 4))
        else:
            a = ease_back(s / 0.45)
            tc(d, (cx, y0 + int(40 * k)), outro.get('title1', 'TUMHARE'), OSW(int(44 * k)), GREY)
            tc(d, (cx, y0 + int(105 * k)), outro.get('title2', 'POINTS?'), OSW(int(80 * k * a) + 1), acc)
            for n, (sc_, nm, e) in enumerate(outro.get('ranks', [])[:5]):
                ap = ease_out((s - 0.4 - n * 0.3) / 0.4)
                if ap <= 0:
                    continue
                y = y0 + int((170 + n * 86) * k)
                x = x0 + 20 + (1 - ap) * 500
                d.rounded_rectangle((x, y, x + CW - 40, y + int(72 * k)), 22, fill=S.card)
                d.rounded_rectangle((x, y, x + int(110 * k), y + int(72 * k)), 22, fill=lerp(acc, GREEN, n / 4))
                tc(d, (x + int(55 * k), y + int(36 * k)), sc_, OSW(int(32 * k)), INK)
                d.text((x + int(130 * k), y + int(36 * k)), nm, font=LEX(int(30 * k)), fill=WHITE, anchor='lm')
                paste_c(im, emoji(e, int(44 * k)), x + CW - 40 - int(40 * k), y + int(36 * k))
            ap = ease_back((s - 2.2) / 0.5)
            if ap > 0 and outro.get('cta'):
                tc(d, (cx, y0 + int(640 * k)), outro['cta'], OSW(int(42 * k * ap) + 1), YELLOW)
            S.face(im, 'smile', s - 2.4)
        return S.finish(im, d, f, t, mouth[min(f, NF - 1)], hop)

    print(f'  video length {tl.t:.1f}s')
    write_video(out_path, NF, frame, mix, size=(W, H))
    return frame, segs
