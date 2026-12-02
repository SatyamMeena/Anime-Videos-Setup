"""STORY / EXPLAINER template: title, then scenes (picture or emoji + captions) narrated by your avatar. Any length."""
import math
import os

from PIL import Image

from .. import audio as A
from ..captions import Sync
from ..common import FPS, LEX, OSW, ease_back, ease_out, emoji, lerp, paste_c, tc, write_video
from ..effects import FX, impact_times, kinds_of
from ..parallax import Parallax
from ._base import GREY, INK, WHITE, YELLOW, Stage, cover, karaoke, rounded_mask


def voice_lines(cfg):
    v = cfg['voice']
    lines = {'intro': v['intro']}
    for i, sc in enumerate(cfg['scenes']):
        lines[f's{i + 1:02d}'] = sc['voice']
    lines['outro'] = v['outro']
    return lines


def render(cfg, voice_paths, out_path, work_dir, project_dir='.'):
    SC = cfg['scenes']
    intro = cfg.get('intro_screen', {})
    outro = cfg.get('outro_screen', {})

    V = {k: A.join_pieces(p) for k, p in voice_paths.items()}
    dv = lambda k: len(V[k]) / A.SR
    tl = A.Timeline()
    tl.say(V['intro'], 0.2)
    tl.seg('intro', dv('intro') + 0.6)
    for i, sc in enumerate(SC):
        if sc.get('chapter'):
            tl.sfx(A.whoosh())
            tl.sfx(A.boom(0.25), tl.t + 0.1)
            tl.seg('chapter', 1.2, si=i)
        else:
            tl.sfx(A.whoosh(0.3, 0.06))
        k = f's{i + 1:02d}'
        st0 = tl.t
        tl.say(V[k], st0 + 0.25)
        tl.seg('scene', dv(k) + 0.5, si=i)
        for a in impact_times(sc):
            tl.sfx(A.boom(0.42), st0 + a)
    tl.sfx(A.whoosh())
    tl.say(V['outro'], tl.t + 0.25)
    tl.seg('outro', max(dv('outro') + 1.0, 4.5))
    mix = os.path.join(work_dir, '_mix.wav')
    NF, mouth = tl.build(mix, FPS, cfg.get('music_volume', 0.5))
    SY = Sync(tl, V, voice_lines(cfg), cfg, out_path, A.SR)      # real word timing + .srt subtitles
    segs = tl.segs

    S = Stage(cfg)
    W, H = S.W, S.H
    x0, y0, x1, y1 = S.content
    CW, CH = x1 - x0, y1 - y0
    k = CH / 804
    acc = S.accent
    imgs = {}
    for i, sc in enumerate(SC):
        p = sc.get('image')
        if p:
            p = p if os.path.isabs(p) else os.path.join(project_dir, p)
            if os.path.exists(p):
                imgs[i] = Image.open(p).convert('RGB')

    PX = Parallax(cfg)
    PX.warm(imgs, {i: sc.get('motion') for i, sc in enumerate(SC)})
    FXX = FX(S.accent, S.bg)

    m_top, m_bot = y0 + int(0.06 * CH), y0 + int(0.62 * CH)
    c_top, c_bot = y0 + int(0.66 * CH), y1 - int(0.02 * CH)
    n_scenes = len(SC)

    def progress(d, i):
        yb = y0 - int(18 * k)
        segw = (CW - (n_scenes - 1) * 4) / n_scenes
        for n in range(n_scenes):
            xa = x0 + n * (segw + 4)
            d.rounded_rectangle((xa, yb, xa + segw, yb + 6), 3, fill=acc if n < i else (WHITE if n == i else lerp(S.card, (0, 0, 0), 0.1)))

    def media(im, d, i, s, dur):
        sc = SC[i]
        mw, mh = CW, m_bot - m_top
        fade = ease_out(s / 0.35)
        if i in imgs:
            z = 1.0 + 0.10 * (s / max(dur, 0.1))
            pic = PX.frame(i, imgs[i], mw, mh, s, dur, sc.get('motion')) or cover(imgs[i], mw, mh, z)
            if 'aura' in kinds_of(sc):
                pic = FXX.aura(pic, s, PX.last_alpha)
            mask = rounded_mask(mw, mh, int(26 * k)).point(lambda v: int(v * fade))
            im.paste(pic, (x0, m_top), mask)
        else:
            d.rounded_rectangle((x0, m_top, x1, m_bot), int(26 * k), fill=lerp(S.bg, lerp(S.card, acc, 0.25), fade))
            bob = 6 * math.sin(s * 2.2)
            paste_c(im, emoji(sc.get('emoji', '📖'), int(mh * 0.55)), (x0 + x1) / 2, (m_top + m_bot) / 2 + bob, ease_back(s / 0.5))
        FXX.overlay(im, kinds_of(sc), (x0, m_top, x1, m_bot), s, impact_times(sc))
        if sc.get('label'):
            f = OSW(int(28 * k))
            tw = d.textlength(sc['label'], font=f)
            d.rounded_rectangle((x0 + 16, m_top + 16, x0 + 16 + tw + 30, m_top + 16 + int(44 * k)), int(22 * k), fill=acc)
            d.text((x0 + 31, m_top + 16 + int(22 * k)), sc['label'], font=f, fill=INK, anchor='lm')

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
            tc(d, (cx, y0 + int(290 * k)), intro.get('line1', ''), OSW(int(50 * k * a) + 1), GREY)
            karaoke(d, intro.get('title', ''), (x0, y0 + int(320 * k), x1, y0 + int(520 * k)), OSW(int(72 * k)), 1, acc, fill=acc)
            b = ease_out((s - 0.9) / 0.4)
            if b > 0 and intro.get('sub'):
                tc(d, (cx, y0 + int(560 * k)), intro['sub'], LEX(int(30 * k)), lerp(S.bg, WHITE, b))
        elif kind == 'chapter':
            sc = SC[sg['si']]
            a = ease_back(s / 0.4)
            tc(d, (cx, y0 + CH * 0.34), cfg.get('chapter_word', 'CHAPTER') + f" {sum(1 for q in SC[:sg['si'] + 1] if q.get('chapter'))}",
               OSW(int(34 * k * a) + 1), acc)
            karaoke(d, sc['chapter'], (x0, y0 + CH * 0.38, x1, y0 + CH * 0.56), OSW(int(64 * k)), 1, acc)
        elif kind == 'scene':
            i = sg['si']
            dur = sg['en'] - sg['st']
            progress(d, i)
            media(im, d, i, s, dur)
            d.rounded_rectangle((x0, c_top, x1, c_bot), int(22 * k), fill=S.card)
            karaoke(d, SC[i]['caption'], (x0 + 10, c_top, x1 - 10, c_bot), LEX(int(32 * k), 600),
                    SY.prog(t, sg['st'], min(1, max(0, (s - 0.25) / max(0.1, dur - 0.6)))), acc)
            if SC[i].get('face'):
                S.face(im, SC[i]['face'], s - dur * 0.5, rot=-5 * math.sin(s * 3), scale=0.7)
        else:
            a = ease_back(s / 0.45)
            karaoke(d, outro.get('title', ''), (x0, y0 + int(150 * k), x1, y0 + int(380 * k)), OSW(int(64 * k)), 1, acc, fill=WHITE)
            b = ease_back((s - 0.8) / 0.4)
            if b > 0 and outro.get('cta'):
                d.rounded_rectangle((x0 + 40, y0 + int(430 * k), x1 - 40, y0 + int(510 * k)), int(40 * k), fill=acc)
                tc(d, (cx, y0 + int(470 * k)), outro['cta'], OSW(int(38 * k)), INK)
            S.face(im, 'smile', s - 0.6)
        out = S.finish(im, d, f, t, mouth[min(f, NF - 1)])
        if kind == 'scene':
            sc = SC[sg['si']]
            out = FX.apply_shake(out, *FXX.shake_offset(kinds_of(sc), s, impact_times(sc)))
        return out

    print(f'  video length {tl.t:.1f}s')
    write_video(out_path, NF, frame, mix, size=(W, H))
    return frame, segs
