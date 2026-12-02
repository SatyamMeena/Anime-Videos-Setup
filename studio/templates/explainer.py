"""EXPLAINER template ("anime physics" style): each step has a picture (or emoji), an effect animation,
and pop-in info graphics: a label card, a number counter, comparison bars and an arrow. Captions highlight word by word.

Each step (all graphics optional):
  {"caption": "...", "voice": "...", "image": "...", "emoji": "🌊", "label": "STEP 1",
   "fx": "ripple" | "sparks" | "speed" | "glow" | "impact" | "shake" | "aura"  (or a list; see studio/effects.py),
   "card": {"title": "WATER PUSHES BACK", "value": "ALMOST ZERO"},
   "counter": {"from": 0, "to": 10, "prefix": "", "suffix": "x", "label": "zyada taakat"},
   "bars": [{"label": "Paani", "value": 20, "suffix": "%"}, {"label": "Chattan", "value": 95}],   ("suffix" optional)
   "arrow": {"from": [0.2, 0.8], "to": [0.75, 0.3], "text": "force"},     (positions 0..1 inside the picture)
   "face": "surprised"}
"""
import math
import os

from PIL import Image

from .. import audio as A
from ..captions import Sync
from ..common import FPS, LEX, OSW, ease_back, ease_out, emoji, lerp, paste_c, tc, write_video
from ..effects import FX, impact_times, kinds_of
from ..parallax import Parallax
from ._base import GREY, INK, WHITE, Stage, cover, karaoke, rounded_mask


def voice_lines(cfg):
    v = cfg['voice']
    lines = {'intro': v['intro']}
    for i, st in enumerate(cfg['steps']):
        lines[f'x{i + 1:02d}'] = st['voice']
    lines['outro'] = v['outro']
    return lines


def render(cfg, voice_paths, out_path, work_dir, project_dir='.'):
    ST = cfg['steps']
    intro = cfg.get('intro_screen', {})
    outro = cfg.get('outro_screen', {})

    V = {k: A.join_pieces(p) for k, p in voice_paths.items()}
    dv = lambda k: len(V[k]) / A.SR
    tl = A.Timeline()
    tl.say(V['intro'], 0.2)
    tl.seg('intro', dv('intro') + 0.6)
    for i, st in enumerate(ST):
        tl.sfx(A.whoosh(0.3, 0.06))
        k = f'x{i + 1:02d}'
        start = tl.t
        tl.say(V[k], start + 0.25)
        dur = dv(k) + 0.6
        if st.get('card'):
            tl.sfx(A.pop(), start + dur * 0.35)
        if st.get('counter'):
            tl.sfx(A.chime(), start + dur * 0.35 + 1.0)
        if st.get('bars'):
            tl.sfx(A.whoosh(0.25, 0.04), start + dur * 0.3)
        tl.seg('step', dur, si=i)
        for a in impact_times(st):
            tl.sfx(A.boom(0.42), start + a)
    tl.sfx(A.whoosh())
    tl.say(V['outro'], tl.t + 0.25)
    tl.seg('outro', max(dv('outro') + 1.0, 4.5))
    mix = os.path.join(work_dir, '_mix.wav')
    NF, mouth = tl.build(mix, FPS, cfg.get('music_volume', 0.5))
    SY = Sync(tl, V, voice_lines(cfg), cfg, out_path, A.SR)      # real word timing + .srt subtitles
    segs = tl.segs

    S = Stage(cfg)
    x0, y0, x1, y1 = S.content
    CW, CH = x1 - x0, y1 - y0
    k = CH / 804
    acc = S.accent
    imgs = {}
    for i, st in enumerate(ST):
        p = st.get('image')
        if p:
            p = p if os.path.isabs(p) else os.path.join(project_dir, p)
            if os.path.exists(p):
                imgs[i] = Image.open(p).convert('RGB')
    PX = Parallax(cfg)
    PX.warm(imgs, {i: st.get('motion') for i, st in enumerate(ST)})
    m_top, m_bot = y0, y0 + int(0.64 * CH)
    c_top, c_bot = m_bot + int(12 * k), y1
    MW, MH = CW, m_bot - m_top
    FXX = FX(S.accent, S.bg)
    P = lambda fx, fy: (x0 + fx * MW, m_top + fy * MH)

    def arrow(d, ar, prog):
        (ax, ay), (bx, by) = P(*ar['from']), P(*ar['to'])
        ex, ey = ax + (bx - ax) * prog, ay + (by - ay) * prog
        d.line((ax, ay, ex, ey), fill=acc, width=int(9 * k))
        ang = math.atan2(ey - ay, ex - ax)
        hs = 26 * k
        d.polygon([(ex + math.cos(ang) * hs, ey + math.sin(ang) * hs),
                   (ex + math.cos(ang + 2.4) * hs, ey + math.sin(ang + 2.4) * hs),
                   (ex + math.cos(ang - 2.4) * hs, ey + math.sin(ang - 2.4) * hs)], fill=acc)
        if ar.get('text') and prog > 0.9:
            tc(d, ((ax + bx) / 2, (ay + by) / 2 - 30 * k), ar['text'], OSW(int(30 * k)), WHITE, stroke=4)

    def card(d, c, a):
        f1, f2 = LEX(int(22 * k), 700), OSW(int(46 * k * max(a, 0.05)))
        w = max(d.textlength(c.get('title', ''), font=f1), d.textlength(c.get('value', ''), font=f2)) + 44
        bx, by = x0 + 18, m_bot - int(130 * k)
        d.rounded_rectangle((bx, by, bx + w, by + int(112 * k)), int(16 * k), fill=WHITE)
        d.rounded_rectangle((bx, by, bx + 10, by + int(112 * k)), 5, fill=acc)
        d.text((bx + 24, by + int(14 * k)), c.get('title', ''), font=f1, fill=lerp(INK, GREY, 0.5))
        d.text((bx + 24, by + int(44 * k)), c.get('value', ''), font=f2, fill=INK)

    def counter(d, c, prog):
        a0 = c.get('from', 0)
        v = a0 + (c['to'] - a0) * ease_out(min(1, prog))
        val = f"{c.get('prefix', '')}{v:.0f}{c.get('suffix', '')}" if abs(c['to']) >= 10 or float(c['to']).is_integer() \
            else f"{c.get('prefix', '')}{v:.1f}{c.get('suffix', '')}"
        cx, cy = P(0.8, 0.22)
        r = 78 * k
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=INK, outline=acc, width=int(6 * k))
        tc(d, (cx, cy - 8 * k), val, OSW(int(52 * k)), acc)
        if c.get('label'):
            tc(d, (cx, cy + 36 * k), c['label'], LEX(int(17 * k), 600), WHITE)

    def bars(d, bs, prog):
        top = max(b['value'] for b in bs) or 1
        bx0, bx1 = x0 + int(40 * k), x1 - int(40 * k)
        h = int(min(70 * k, (MH - 80 * k) / len(bs) - 20 * k))
        yy = m_top + (MH - len(bs) * (h + 22 * k)) / 2
        lw = max(d.textlength(b['label'], font=OSW(int(30 * k))) for b in bs) + 20
        for n, b in enumerate(bs):
            p = ease_out(prog * 1.5 - n * 0.25)
            tc(d, (bx0, yy + h / 2), b['label'], OSW(int(30 * k)), WHITE, anchor='lm')
            full = bx1 - bx0 - lw
            d.rounded_rectangle((bx0 + lw, yy, bx1, yy + h), int(h / 2), fill=lerp(S.bg, WHITE, 0.08))
            ww = max(h, full * b['value'] / top * p)
            d.rounded_rectangle((bx0 + lw, yy, bx0 + lw + ww, yy + h), int(h / 2), fill=acc if n == len(bs) - 1 else lerp(acc, WHITE, 0.45))
            num = f"{round(b['value'] * p)}{b.get('suffix', '')}"
            fn = OSW(int(26 * k))
            if d.textlength(num, font=fn) + 28 < ww:          # fits inside the bar
                tc(d, (bx0 + lw + ww - 14, yy + h / 2), num, fn, INK, anchor='rm')
            else:                                              # short bar: write the number just after it
                tc(d, (bx0 + lw + ww + 10, yy + h / 2), num, fn, WHITE, anchor='lm')
            yy += h + 22 * k

    def frame(f):
        t = f / FPS
        sg = next((x for x in segs if x['st'] <= t < x['en']), segs[-1])
        kind, s = sg['kind'], t - sg['st']
        im, d = S.background(t)
        cx = (x0 + x1) / 2
        if kind == 'intro':
            a = ease_back(s / 0.5)
            if intro.get('emoji'):
                paste_c(im, emoji(intro['emoji'], int(150 * k)), cx, y0 + int(140 * k), a)
            tc(d, (cx, y0 + int(290 * k)), intro.get('line1', ''), OSW(int(46 * k * a) + 1), GREY)
            karaoke(d, intro.get('title', ''), (x0, y0 + int(320 * k), x1, y0 + int(520 * k)), OSW(int(70 * k)), 1, acc, fill=acc)
            b = ease_out((s - 0.9) / 0.4)
            if b > 0 and intro.get('sub'):
                tc(d, (cx, y0 + int(560 * k)), intro['sub'], LEX(int(30 * k)), lerp(S.bg, WHITE, b))
        elif kind == 'step':
            i = sg['si']
            st = ST[i]
            dur = sg['en'] - sg['st']
            fade = ease_out(s / 0.35)
            g0 = dur * 0.3                                     # when the graphics start popping in
            if st.get('bars'):
                d.rounded_rectangle((x0, m_top, x1, m_bot), int(24 * k), fill=lerp(S.bg, S.card, fade))
                bars(d, st['bars'], max(0, (s - g0) / 1.2))
            elif i in imgs:
                pic = PX.frame(i, imgs[i], MW, MH, s, dur, st.get('motion')) or cover(imgs[i], MW, MH, 1.03 + 0.08 * s / max(dur, 0.1))
                if 'aura' in kinds_of(st):
                    pic = FXX.aura(pic, s, PX.last_alpha)
                im.paste(pic, (x0, m_top), rounded_mask(MW, MH, int(24 * k)).point(lambda v: int(v * fade)))
            else:
                d.rounded_rectangle((x0, m_top, x1, m_bot), int(24 * k), fill=lerp(S.bg, lerp(S.card, acc, 0.2), fade))
            if not st.get('bars'):
                FXX.overlay(im, kinds_of(st), (x0, m_top, x1, m_bot), s, impact_times(st))
                if i not in imgs:
                    paste_c(im, emoji(st.get('emoji', '💡'), int(MH * (0.36 if st.get('card') else 0.42))), *P(0.5, (0.42 if st.get('card') else 0.55) + 0.015 * math.sin(s * 2.4)), ease_back(s / 0.5))
                if st.get('arrow'):
                    pa = ease_out((s - g0 + 0.3) / 0.6)
                    if pa > 0:
                        arrow(d, st['arrow'], pa)
                if st.get('counter') and s > g0:
                    counter(d, st['counter'], (s - g0) / 1.2)
                if st.get('card'):
                    a = ease_back((s - g0) / 0.4)
                    if a > 0:
                        card(d, st['card'], a)
            if st.get('label'):
                f_ = OSW(int(26 * k))
                tw = d.textlength(st['label'], font=f_)
                d.rounded_rectangle((x1 - tw - 46, m_top + 16, x1 - 16, m_top + 16 + int(42 * k)), int(21 * k), fill=acc)
                d.text((x1 - tw - 31, m_top + 16 + int(21 * k)), st['label'], font=f_, fill=INK, anchor='lm')
            d.rounded_rectangle((x0, c_top, x1, c_bot), int(20 * k), fill=S.card)
            karaoke(d, st['caption'], (x0 + 10, c_top, x1 - 10, c_bot), LEX(int(31 * k), 600),
                    SY.prog(t, sg['st'], min(1, max(0, (s - 0.25) / max(0.1, dur - 0.6)))), acc)
            if st.get('face'):
                S.face(im, st['face'], s - dur * 0.5, rot=-5 * math.sin(s * 3), scale=0.7)
        else:
            karaoke(d, outro.get('title', ''), (x0, y0 + int(150 * k), x1, y0 + int(380 * k)), OSW(int(62 * k)), 1, acc, fill=WHITE)
            b = ease_back((s - 0.8) / 0.4)
            if b > 0 and outro.get('cta'):
                d.rounded_rectangle((x0 + 40, y0 + int(430 * k), x1 - 40, y0 + int(510 * k)), int(40 * k), fill=acc)
                tc(d, (cx, y0 + int(470 * k)), outro['cta'], OSW(int(38 * k)), INK)
            S.face(im, 'smile', s - 0.6)
        out = S.finish(im, d, f, t, mouth[min(f, NF - 1)])
        if kind == 'step':
            st = ST[sg['si']]
            out = FX.apply_shake(out, *FXX.shake_offset(kinds_of(st), s, impact_times(st)))
        return out

    print(f'  video length {tl.t:.1f}s')
    write_video(out_path, NF, frame, mix, size=(S.W, S.H))
    return frame, segs
