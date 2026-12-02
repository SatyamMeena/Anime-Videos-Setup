"""TIMELINE template: a scrolling year ruler with event badges (e.g. "1 WAR"), a picture per era and captions.
Like the "Naruto complete timeline in 1 minute" shorts. Works vertical and horizontal.

Each event: {"year": "1000 BC", "badge": "1 WAR", "title": "Sage of Six Paths", "caption": "...", "voice": "...",
             "image": "projects/x/1.png" (optional), "emoji": "⚔️" (used when no image), "face": "surprised" (optional)}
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

SCROLL = 0.7      # seconds the ruler takes to slide to the next event


def voice_lines(cfg):
    v = cfg['voice']
    lines = {'intro': v['intro']}
    for i, ev in enumerate(cfg['events']):
        lines[f'e{i + 1:02d}'] = ev['voice']
    lines['outro'] = v['outro']
    return lines


def render(cfg, voice_paths, out_path, work_dir, project_dir='.'):
    EV = cfg['events']
    intro = cfg.get('intro_screen', {})
    outro = cfg.get('outro_screen', {})

    V = {k: A.join_pieces(p) for k, p in voice_paths.items()}
    dv = lambda k: len(V[k]) / A.SR
    tl = A.Timeline()
    tl.say(V['intro'], 0.2)
    tl.seg('intro', dv('intro') + 0.6)
    for i, ev in enumerate(EV):
        tl.sfx(A.whoosh(0.45, 0.08))
        if ev.get('badge'):
            tl.sfx(A.boom(0.22), tl.t + SCROLL - 0.05)
        else:
            tl.sfx(A.tick(), tl.t + SCROLL - 0.05)
        k = f'e{i + 1:02d}'
        st0 = tl.t
        tl.say(V[k], st0 + SCROLL + 0.1)
        tl.seg('event', SCROLL + dv(k) + 0.45, ei=i)
        for a in impact_times(ev):
            tl.sfx(A.boom(0.42), st0 + SCROLL + a)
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
    for i, ev in enumerate(EV):
        p = ev.get('image')
        if p:
            p = p if os.path.isabs(p) else os.path.join(project_dir, p)
            if os.path.exists(p):
                imgs[i] = Image.open(p).convert('RGB')

    PX = Parallax(cfg)
    PX.warm(imgs, {i: ev.get('motion') for i, ev in enumerate(EV)})
    FXX = FX(S.accent, S.bg)
    hits = lambda ev: [SCROLL + a for a in impact_times(ev)]      # impacts count from when the event has scrolled in

    # layout: ruler strip on the left, picture + caption on the right
    rw = int(210 * k)
    rx0, rx1 = x0, x0 + rw
    mx0, mx1 = rx1 + int(14 * k), x1
    m_top, m_bot = y0, y0 + int(0.66 * CH)
    c_top, c_bot = m_bot + int(12 * k), y1
    spacing = int(250 * k)            # ruler pixels between two events
    r_mid = (y0 + y1) / 2

    def scroll_pos(i, s):
        if i == 0:
            return -0.6 + 0.6 * ease_out(s / SCROLL)
        return (i - 1) + ease_out(s / SCROLL)

    def ruler(d, u, cur):
        d.rounded_rectangle((rx0, y0, rx1, y1), int(22 * k), fill=lerp(S.bg, (0, 0, 0), 0.35))
        ax = rx0 + int(34 * k)                       # the axis line
        d.line((ax, y0 + 10, ax, y1 - 10), fill=lerp(S.bg, WHITE, 0.25), width=3)
        ypos = lambda idx: r_mid + (idx - u) * spacing
        # minor ticks between events
        for idx in range(-1, len(EV) + 1):
            for m in range(1, 5):
                yy = ypos(idx + m / 5)
                if y0 + 12 < yy < y1 - 12:
                    d.line((ax - 6, yy, ax + 6, yy), fill=lerp(S.bg, WHITE, 0.3), width=2)
        # events
        for idx, ev in enumerate(EV):
            yy = ypos(idx)
            if not (y0 + 14 < yy < y1 - 14):
                continue
            on = idx <= cur
            col = acc if idx == cur else (lerp(S.bg, WHITE, 0.75) if on else lerp(S.bg, WHITE, 0.3))
            d.line((ax - 14, yy, ax + 14, yy), fill=col, width=4)
            d.ellipse((ax - 7, yy - 7, ax + 7, yy + 7), fill=col)
            fs = int(22 * k)
            while fs > 12 and d.textlength(ev.get('year', ''), font=OSW(fs)) > rx1 - ax - 26:
                fs -= 1
            tc(d, (ax + 20, yy - int(14 * k)), ev.get('year', ''), OSW(fs), col, anchor='lm')
            if ev.get('badge') and on:
                f = OSW(int(19 * k))
                bw = min(rx1 - ax - 24, d.textlength(ev['badge'], font=f) + 16)
                bx = ax + 18
                d.rounded_rectangle((bx, yy + int(2 * k), bx + bw, yy + int(30 * k)), int(8 * k),
                                    fill=acc if idx == cur else lerp(S.bg, WHITE, 0.2))
                tc(d, (bx + bw / 2, yy + int(16 * k)), ev['badge'], f, INK if idx == cur else WHITE)
        # pointer at the middle
        d.polygon([(rx1 - 2, r_mid - 10), (rx1 - 2, r_mid + 10), (rx1 - 14, r_mid)], fill=acc)

    def media(im, d, i, s, dur):
        ev = EV[i]
        mw, mh = mx1 - mx0, m_bot - m_top
        fade = ease_out((s - SCROLL * 0.5) / 0.35)
        if i in imgs:
            z = 1.04 + 0.10 * (s / max(dur, 0.1))
            pic = PX.frame(i, imgs[i], mw, mh, s, dur, ev.get('motion')) or cover(imgs[i], mw, mh, z)
            if 'aura' in kinds_of(ev):
                pic = FXX.aura(pic, s, PX.last_alpha)
            mask = rounded_mask(mw, mh, int(24 * k)).point(lambda v: int(v * max(0.0, fade)))
            im.paste(pic, (mx0, m_top), mask)
        else:
            d.rounded_rectangle((mx0, m_top, mx1, m_bot), int(24 * k), fill=lerp(S.bg, lerp(S.card, acc, 0.22), max(0, fade)))
            if fade > 0:
                paste_c(im, emoji(ev.get('emoji', '📜'), int(mh * 0.42)), (mx0 + mx1) / 2,
                        m_top + mh * 0.55 + 6 * math.sin(s * 2), ease_back((s - SCROLL * 0.5) / 0.5))
        if s > SCROLL * 0.5:
            FXX.overlay(im, kinds_of(ev), (mx0, m_top, mx1, m_bot), s, hits(ev))
        # year + title banner across the top of the picture
        a = ease_back((s - SCROLL) / 0.4)
        if a > 0:
            fsz = int(46 * k)
            while fsz > 20 and d.textlength(ev.get('year', ''), font=OSW(fsz)) > mx1 - mx0 - 70:
                fsz -= 2
            fy = OSW(int(fsz * a) + 1)
            d.rounded_rectangle((mx0 + 14, m_top + 14, mx0 + 14 + d.textlength(ev.get('year', ''), font=fy) + 28,
                                 m_top + 14 + int(62 * k)), int(14 * k), fill=acc)
            tc(d, (mx0 + 28, m_top + 14 + int(31 * k)), ev.get('year', ''), fy, INK, anchor='lm')
            if ev.get('title'):
                tc(d, ((mx0 + mx1) / 2, m_bot - int(34 * k)), ev['title'], OSW(int(36 * k)), WHITE, stroke=4)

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
        elif kind == 'event':
            i = sg['ei']
            dur = sg['en'] - sg['st']
            ruler(d, scroll_pos(i, s), i if s > SCROLL * 0.6 else i - 1)
            media(im, d, i, s, dur)
            d.rounded_rectangle((mx0, c_top, mx1, c_bot), int(20 * k), fill=S.card)
            karaoke(d, EV[i]['caption'], (mx0 + 6, c_top, mx1 - 6, c_bot), LEX(int(29 * k), 600),
                    SY.prog(t, sg['st'], min(1, max(0, (s - SCROLL - 0.1) / max(0.1, dur - SCROLL - 0.5)))), acc)
            if EV[i].get('face'):
                S.face(im, EV[i]['face'], s - dur * 0.45, rot=-5 * math.sin(s * 3), scale=0.7)
        else:
            ruler(d, len(EV) - 1 - 0.3 * ease_out(s / 1.5), len(EV) - 1)
            karaoke(d, outro.get('title', ''), (mx0, y0 + int(150 * k), mx1, y0 + int(380 * k)), OSW(int(58 * k)), 1, acc, fill=WHITE)
            b = ease_back((s - 0.8) / 0.4)
            if b > 0 and outro.get('cta'):
                d.rounded_rectangle((mx0 + 30, y0 + int(430 * k), mx1 - 30, y0 + int(510 * k)), int(40 * k), fill=acc)
                tc(d, ((mx0 + mx1) / 2, y0 + int(470 * k)), outro['cta'], OSW(int(36 * k)), INK)
            S.face(im, 'smile', s - 0.6)
        out = S.finish(im, d, f, t, mouth[min(f, NF - 1)])
        if kind == 'event':
            ev = EV[sg['ei']]
            out = FX.apply_shake(out, *FXX.shake_offset(kinds_of(ev), s, hits(ev)))
        return out

    print(f'  video length {tl.t:.1f}s')
    write_video(out_path, NF, frame, mix, size=(S.W, S.H))
    return frame, segs
