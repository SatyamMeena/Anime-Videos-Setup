"""THIS OR THAT template: two options side by side, viewers comment A or B, then your pick."""
import math
import os

from PIL import Image

from .. import audio as A
from ..captions import Sync
from ..common import FPS, LEX, OSW, ease_back, ease_out, emoji, lerp, paste_c, tc, write_video
from ._base import GREEN, GREY, INK, RED, WHITE, YELLOW, Stage, cover, karaoke, rounded_mask

SIDE_COL = [(255, 120, 60), (70, 170, 255)]


def voice_lines(cfg):
    v = cfg['voice']
    lines = {'intro': v['intro']}
    for i, p in enumerate(cfg['pairs']):
        lines[f'p{i + 1}q'] = p['voice_q']
        if p.get('voice_pick'):
            lines[f'p{i + 1}pick'] = p['voice_pick']
    lines['outro'] = v['outro']
    return lines


def render(cfg, voice_paths, out_path, work_dir, project_dir='.'):
    P = cfg['pairs']
    NP = len(P)
    think = float(cfg.get('countdown_seconds', 3))
    intro = cfg.get('intro_screen', {})
    outro = cfg.get('outro_screen', {})

    V = {k: A.join_pieces(p) for k, p in voice_paths.items()}
    dv = lambda k: len(V[k]) / A.SR
    tl = A.Timeline()
    tl.say(V['intro'], 0.15)
    tl.seg('intro', dv('intro') + 0.6)
    for i, p in enumerate(P):
        tl.sfx(A.whoosh())
        tl.sfx(A.boom(0.32), tl.t + 0.35)
        k = f'p{i + 1}q'
        tl.say(V[k], tl.t + 0.3)
        tl.seg('ask', max(dv(k) + 0.5, 2.0), pi=i)
        for q in range(int(think)):
            tl.sfx(A.tick(), tl.t + q)
        tl.seg('vote', think, pi=i)
        k = f'p{i + 1}pick'
        if k in V:
            tl.sfx(A.chime())
            tl.say(V[k], tl.t + 0.3)
            tl.seg('pick', dv(k) + 0.8, pi=i)
    tl.sfx(A.whoosh())
    tl.say(V['outro'], tl.t + 0.3)
    tl.seg('outro', max(dv('outro') + 1.2, 5.0))
    mix = os.path.join(work_dir, '_mix.wav')
    NF, mouth = tl.build(mix, FPS, cfg.get('music_volume', 0.6))
    SY = Sync(tl, V, voice_lines(cfg), cfg, out_path, A.SR)      # real word timing + .srt subtitles
    segs = tl.segs

    S = Stage(cfg)
    W, H = S.W, S.H
    x0, y0, x1, y1 = S.content
    CW, CH = x1 - x0, y1 - y0
    k = CH / 804
    acc = S.accent
    imgs = {}
    for i, p in enumerate(P):
        for side in ('a', 'b'):
            path = p[side].get('image')
            if path:
                path = path if os.path.isabs(path) else os.path.join(project_dir, path)
                if os.path.exists(path):
                    imgs[(i, side)] = Image.open(path).convert('RGB')

    q_top, q_bot = y0 + int(0.07 * CH), y0 + int(0.24 * CH)
    c_top, c_bot = y0 + int(0.28 * CH), y0 + int(0.84 * CH)
    cw = (CW - int(24 * k)) // 2

    def header(d, i):
        f = OSW(int(26 * k))
        lab = f'ROUND {i + 1}/{NP}'
        tw = d.textlength(lab, font=f)
        d.rounded_rectangle((x0, y0 - int(8 * k), x0 + tw + 32, y0 + int(32 * k)), int(20 * k), fill=acc)
        d.text((x0 + 16, y0 + int(12 * k)), lab, font=f, fill=INK, anchor='lm')
        tc(d, (x1, y0 + int(12 * k)), cfg.get('top_label', 'THIS or THAT'), OSW(int(26 * k)), WHITE, 'rm')

    def side_card(im, d, i, side, s, state):
        n = 0 if side == 'a' else 1
        opt = P[i][side]
        ap = ease_out(s / 0.35) if state == 'in' else 1
        bx = x0 + n * (cw + int(24 * k))
        off = (-1 if n == 0 else 1) * (1 - ap) * (CW / 2 + 50)
        grow = 1.0
        dim = False
        if state == 'pick':
            mine = P[i].get('pick') == side
            grow = 1 + 0.04 * math.sin(min(1, s / 0.4) * math.pi) if mine else 1
            dim = not mine
        cx_, cy_ = bx + cw / 2 + off, (c_top + c_bot) / 2
        w2, h2 = cw / 2 * grow, (c_bot - c_top) / 2 * grow
        col = SIDE_COL[n]
        box = (cx_ - w2, cy_ - h2, cx_ + w2, cy_ + h2)
        outline = GREEN if (state == 'pick' and not dim) else col
        d.rounded_rectangle(box, int(26 * k), fill=S.card, outline=outline, width=5 if outline == GREEN else 3)
        ih = int((c_bot - c_top) * 0.68)
        iw = int(cw - 24)
        if (i, side) in imgs:
            pic = cover(imgs[(i, side)], iw, ih, 1 + 0.04 * (s if state != 'in' else 0))
            if dim:
                pic = Image.eval(pic, lambda v: int(v * 0.4))
            im.paste(pic, (int(box[0] + 12), int(box[1] + 12)), rounded_mask(iw, ih, int(18 * k)))
        else:
            em = emoji(opt.get('emoji', '⭐'), int(ih * 0.62))
            if dim:
                em = Image.eval(em.convert('RGBA'), lambda v: v)
                em.putalpha(em.getchannel('A').point(lambda v: int(v * 0.35)))
            paste_c(im, em, cx_, box[1] + 12 + ih / 2)
        d.ellipse((box[0] + 14, box[1] + 14, box[0] + 14 + int(58 * k), box[1] + 14 + int(58 * k)), fill=col)
        tc(d, (box[0] + 14 + int(29 * k), box[1] + 14 + int(29 * k)), side.upper(), OSW(int(36 * k)), INK)
        karaoke(d, opt['label'], (box[0] + 6, box[1] + 12 + ih, box[2] - 6, box[3] - 6), OSW(int(38 * k)), 1, acc,
                fill=(120, 120, 130) if dim else WHITE)
        if state == 'pick' and not dim:
            rb = ease_back((s - 0.2) / 0.35)
            if rb > 0:
                lab = cfg.get('pick_label', 'MERA PICK')
                f = OSW(int(28 * k))
                tw = d.textlength(lab, font=f)
                d.rounded_rectangle((cx_ - tw / 2 - 18, box[1] - int(22 * k), cx_ + tw / 2 + 18, box[1] + int(20 * k)), int(20 * k), fill=GREEN)
                tc(d, (cx_, box[1] - 1), lab, f, (255, 255, 255))
                paste_c(im, emoji(P[i].get('sticker', '🔥'), int(80 * k)).rotate(10 * math.sin(s * 4), expand=True, resample=Image.BICUBIC),
                        box[2] - int(20 * k), box[1] + int(30 * k), rb)

    def vs(im, d, s, state):
        a = ease_back((s - 0.25) / 0.3) if state == 'in' else 1
        if a <= 0:
            return
        cx_, cy_ = (x0 + x1) / 2, (c_top + c_bot) / 2
        r = int(48 * k * a)
        d.ellipse((cx_ - r, cy_ - r, cx_ + r, cy_ + r), fill=YELLOW, outline=INK, width=4)
        tc(d, (cx_, cy_ - 2), 'VS', OSW(max(1, int(44 * k * a))), INK)

    def frame(f):
        t = f / FPS
        sg = next((x for x in segs if x['st'] <= t < x['en']), segs[-1])
        kind, s = sg['kind'], t - sg['st']
        im, d = S.background(t)
        hop = 0
        cx = (x0 + x1) / 2
        if kind == 'intro':
            a = ease_back(s / 0.5)
            tc(d, (cx, y0 + int(110 * k)), intro.get('line1', 'THIS'), OSW(int(110 * k * a) + 1), SIDE_COL[0], stroke=3)
            tc(d, (cx, y0 + int(205 * k)), 'or', OSW(int(50 * k * a) + 1), WHITE)
            tc(d, (cx, y0 + int(300 * k)), intro.get('line2', 'THAT'), OSW(int(110 * k * a) + 1), SIDE_COL[1], stroke=3)
            b = ease_out((s - 0.9) / 0.4)
            if b > 0:
                tc(d, (cx, y0 + int(410 * k)), intro.get('line3', ''), OSW(int(44 * k)), lerp(S.bg, YELLOW, b))
                tc(d, (cx, y0 + int(470 * k)), intro.get('line4', 'Comment karo A ya B!'), LEX(int(30 * k)), lerp(S.bg, WHITE, b))
        elif kind in ('ask', 'vote', 'pick'):
            i = sg['pi']
            header(d, i)
            prog = SY.prog(t, sg['st'], s / (sg['en'] - sg['st'])) if kind == 'ask' else 1
            d.rounded_rectangle((x0, q_top, x1, q_bot), int(22 * k), fill=S.card)
            karaoke(d, P[i]['q'], (x0, q_top, x1, q_bot), LEX(int(33 * k)), prog, acc)
            state = 'in' if kind == 'ask' else ('pick' if kind == 'pick' else 'vote')
            side_card(im, d, i, 'a', s, state)
            side_card(im, d, i, 'b', s, state)
            if kind != 'pick':
                vs(im, d, s, state)
            if kind == 'vote':
                y = y0 + int(0.92 * CH)
                frac = max(0, 1 - s / think)
                lab = cfg.get('vote_prompt', 'Comment karo: A ya B?')
                tc(d, (cx - 18, y - int(26 * k)), lab, LEX(int(27 * k)), YELLOW)
                paste_c(im, emoji('👇', int(30 * k)), cx + d.textlength(lab, font=LEX(int(27 * k))) / 2 + 4, y - int(26 * k), 1 + 0.15 * math.sin(s * 8))
                col = lerp(GREEN, RED, 1 - frac)
                d.rounded_rectangle((x0 + 20, y, x1 - 20, y + int(18 * k)), 9, fill=lerp(S.card, (0, 0, 0), 0.2))
                if frac > 0.01:
                    d.rounded_rectangle((x0 + 20, y, x0 + 20 + (CW - 40) * frac, y + int(18 * k)), 9, fill=col)
                S.face(im, 'thinking', s, which=2, rot=6 * math.sin(s * 3))
            if kind == 'pick':
                hop = 14 * max(0, math.sin(min(1, s / 0.4) * math.pi))
                S.face(im, P[i].get('face', 'smile'), s - 0.2, rot=-6 * math.sin(s * 4))
        else:
            a = ease_back(s / 0.45)
            tc(d, (cx, y0 + int(120 * k)), outro.get('title1', 'TUMHARE'), OSW(int(48 * k * a) + 1), GREY)
            tc(d, (cx, y0 + int(200 * k)), outro.get('title2', 'KITNE SAME THE?'), OSW(int(70 * k * a) + 1), acc)
            for n, p in enumerate(P[:6]):
                ap = ease_out((s - 0.5 - n * 0.2) / 0.35)
                if ap <= 0:
                    continue
                y = y0 + int((270 + n * 62) * k)
                pk = p.get('pick')
                txt = f"{p['a']['label']}  vs  {p['b']['label']}"
                d.rounded_rectangle((x0 + 20, y, x1 - 20, y + int(52 * k)), 16, fill=S.card)
                d.text((x0 + 40, y + int(26 * k)), txt, font=LEX(int(23 * k), 600), fill=WHITE, anchor='lm')
                if pk:
                    tc(d, (x1 - 40, y + int(26 * k)), pk.upper(), OSW(int(28 * k)), SIDE_COL[0 if pk == 'a' else 1], 'rm')
            b = ease_back((s - 1.8) / 0.4)
            if b > 0 and outro.get('cta'):
                tc(d, (cx, y0 + int(700 * k)), outro['cta'], OSW(int(40 * k * b) + 1), YELLOW)
            S.face(im, 'laugh', s - 1.0)
        return S.finish(im, d, f, t, mouth[min(f, NF - 1)], hop)

    print(f'  video length {tl.t:.1f}s')
    write_video(out_path, NF, frame, mix, size=(W, H))
    return frame, segs
