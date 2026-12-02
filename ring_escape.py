"""RING ESCAPE: satisfying Shorts video. Coloured balls bounce inside a circle wrapped in thousands of thin rotating
rings, each with a gap. A ball that hits a gap breaks that ring (the counter drops, the view zooms in one ring);
otherwise it bounces. Music plays underneath, with a soft tick on every break.

    python ring_escape.py --music "assets/music/epic/song.mp3"
    python ring_escape.py --music "assets/music/epic"            (a folder: one video per song)
    python ring_escape.py --rings 1500 --balls 3 --seconds 45 --title "Kya balls bahar nikal payengi?"
Without --music it uses the built-in upbeat track. Output: output/ring_escape_<song>.mp4 (720x1280, 30 fps).
Use music you have the rights to (YouTube Audio Library is safe).
"""
import argparse
import glob
import math
import os
import random
import wave

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from studio import audio as A
from studio.common import LEX, OSW, ROOT, write_video

W, H, FPS = 720, 1280, 30
CX, CY = W / 2, H * 0.515
R0 = 165                      # radius of the playfield (the dark disk)
PITCH = 2.0                   # screen pixels per ring
ANG = 2048                    # angular resolution of the ring raster
BALL_COLS = [(0, 255, 170), (255, 60, 130), (40, 160, 255), (255, 205, 40), (185, 90, 255), (0, 235, 255)]   # neon


def build(args, seed=7, gap_size=None):
    rnd = np.random.default_rng(seed)
    N = args.rings
    idx = np.arange(N)
    # gaps line up into jagged spirals: slow phase drift per ring + a little noise
    phase0 = idx * args.twist + 0.05 * np.sin(idx * 0.7) + rnd.normal(0, 0.02, N)
    g0 = args.gap if gap_size is None else gap_size
    gap = (g0 * (1 + rnd.normal(0, 0.12, N).clip(-0.3, 0.3))).clip(0.05, 6)
    # polar -> screen maps (computed once)
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
    dx, dy = xs - CX, ys - CY
    dist = np.sqrt(dx * dx + dy * dy)
    ang = (np.arctan2(dy, dx) % (2 * np.pi)).astype(np.float32)
    rmax = int(dist.max()) + 2
    rows = rmax - R0
    mapx = (ang / (2 * np.pi) * ANG).astype(np.float32)
    mapy = (dist - R0).astype(np.float32)
    inside = dist < R0
    shade = np.clip(1.15 - (np.arange(rows) / rows) * 0.75, 0.3, 1.15)[:, None]
    return dict(N=N, phase0=phase0.astype(np.float32), gap=gap.astype(np.float32), rows=rows, mapx=mapx, mapy=mapy,
                inside=inside, shade=shade, theta=np.linspace(0, 2 * np.pi, ANG, endpoint=False, dtype=np.float32))


def ring_layer(G, t, kf, omega, mult=1.0):
    """Polar raster of the visible rings -> screen image (3 x uint8)."""
    r = np.arange(G['rows'], dtype=np.float32)
    u = r / PITCH + kf                                       # ring position under each pixel row
    i = np.floor(u).astype(np.int64)
    frac = u - i
    alive = (i >= int(math.ceil(kf - 1e-6))) & (i < G['N'])
    ii = np.clip(i, 0, G['N'] - 1)
    ph = G['phase0'][ii] + omega * t * (1 + 0.03 * np.sin(ii * 0.013))
    rel = (G['theta'][None, :] - ph[:, None]) % (2 * np.pi)
    in_gap = rel < (G['gap'][ii] * mult)[:, None]
    line = np.clip(1 - np.abs(frac - 0.35) * 2.6, 0, 1)[:, None]                 # thin bright line per ring
    solid = alive[:, None] & ~in_gap
    lum = np.broadcast_to((52 + 150 * line) * G['shade'], solid.shape)
    cover = np.where(solid, 0.72 + 0.26 * np.broadcast_to(line, solid.shape), 0.0)   # rings solid, gaps show the video
    pol = np.stack([lum * 0.86, lum * 0.9, lum + 6, cover * 255], -1).clip(0, 255).astype(np.uint8)
    pol = np.concatenate([pol, pol[:, :1]], axis=1)                  # wrap column: no seam at 0 degrees
    img = cv2.remap(pol, G['mapx'], G['mapy'], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    return img


def in_gap(G, k, theta, t, omega, mult=1.0):
    if k >= G['N']:
        return True
    ph = G['phase0'][k] + omega * t * (1 + 0.03 * math.sin(k * 0.013))
    return ((theta - ph) % (2 * math.pi)) < G['gap'][k] * mult


def simulate(G, args):
    """Physics for the whole video: returns per-frame ball states, ring counts and break/bounce event times."""
    rnd = random.Random(args.seed)
    balls = []
    for b in range(args.balls):
        a = rnd.uniform(0, 2 * math.pi)
        sp = args.speed * rnd.uniform(0.9, 1.1)
        balls.append([rnd.uniform(-40, 40), rnd.uniform(-40, 40), sp * math.cos(a), sp * math.sin(a)])
    rb, k, sub = 7.0, 0, 6
    target = max(5.0, args.seconds - 3.5)          # pace controller: on schedule, then a final burst -> last ring ~3 s before the end
    mult = 1.0
    frames, breaks, bounces = [], [], []
    nf = int(args.seconds * FPS)
    dt = 1 / FPS / sub
    for f in range(nf):
        for s_ in range(sub):
            t = (f + s_ / sub) / FPS
            if k < G['N']:                         # gaps widen when behind schedule, narrow when ahead (smoothly)
                err = (G['N'] * min(1.0, t / target) - k) / G['N']
                goal = 7.0 if t > target else min(5.0, max(0.25, 1 + 20 * err))   # after the plan: a fast final burst
                mult += (goal - mult) * (0.03 if t > target else 0.01)
            for b in balls:
                b[0] += b[2] * dt
                b[1] += b[3] * dt
                d = math.hypot(b[0], b[1])
                if d + rb < R0:
                    continue
                th = math.atan2(b[1], b[0]) % (2 * math.pi)
                cap = max(1, min(60, int(3 * mult * mult)))     # burst size per escape attempt (pace controller)
                chain = 0
                while chain < cap and k < G['N'] and in_gap(G, k, th, t, args.omega, mult):
                    k += 1
                    chain += 1
                    breaks.append((t, th))
                if k >= G['N']:
                    continue                                   # last ring gone: the balls fly out
                nx, ny = b[0] / d, b[1] / d                     # bounce back for the next try (tiny random kick)
                dot = b[2] * nx + b[3] * ny
                if dot > 0:
                    b[2] -= 2 * dot * nx
                    b[3] -= 2 * dot * ny
                    a = math.atan2(b[3], b[2]) + rnd.uniform(-0.12, 0.12)
                    sp = math.hypot(b[2], b[3])
                    b[2], b[3] = sp * math.cos(a), sp * math.sin(a)
                    bounces.append(t)
                b[0], b[1] = nx * (R0 - rb - 0.5), ny * (R0 - rb - 0.5)
        frames.append(([tuple(b[:2]) for b in balls], k, mult))
    return frames, breaks, bounces


class Background:
    """Loops a video as the background: black bars cropped away, scaled to fill 720x1280, no audio used."""

    def __init__(self, path):
        import subprocess
        self.path, self.sp = path, subprocess
        crop = self._cropdetect()
        self.vf = (f'{crop + "," if crop else ""}scale=-2:{H},crop={W}:{H},fps={FPS}')
        self.proc = None

    def _cropdetect(self):
        out = self.sp.run(['ffmpeg', '-ss', '1', '-t', '8', '-i', self.path, '-an', '-vf', 'cropdetect=24:2:0', '-f', 'null', '-'],
                          capture_output=True, text=True, errors='replace').stderr
        import re as _re
        found = _re.findall(r'crop=\d+:\d+:\d+:\d+', out)
        return max(set(found), key=found.count) if found else ''

    def _open(self):
        self.proc = self.sp.Popen(['ffmpeg', '-v', 'quiet', '-i', self.path, '-an', '-vf', self.vf, '-f', 'rawvideo',
                                   '-pix_fmt', 'rgb24', '-'], stdout=self.sp.PIPE, stderr=self.sp.DEVNULL)

    def next(self):
        for _ in range(2):
            if self.proc is None:
                self._open()
            raw = self.proc.stdout.read(W * H * 3)
            if len(raw) == W * H * 3:
                return np.frombuffer(raw, np.uint8).reshape(H, W, 3)
            self.proc = None                                     # end of clip: loop
        return np.zeros((H, W, 3), np.uint8)


def energy(nf, breaks, bounces):
    """'Escape energy' per frame: jumps when a ball breaks through (small bump on a bounce), then fades (~0.3 s)."""
    hit = np.zeros(nf)
    for t, _ in breaks:
        f = int(t * FPS)
        if f < nf:
            hit[f] = max(hit[f], 1.0)
    for t in bounces:
        f = int(t * FPS)
        if f < nf:
            hit[f] = max(hit[f], 0.25)                        # an ordinary bounce: a small bump only
    e, out = 0.0, np.zeros(nf)
    for f in range(nf):
        e = max(hit[f], e * math.exp(-1 / (FPS * 0.3)))
        out[f] = e
    return np.convolve(out, np.ones(4) / 4, mode='same')            # soften the attack a little


def tick(freq, dur=0.07, vol=0.18):
    t = np.arange(int(A.SR * dur)) / A.SR
    return (np.sin(2 * np.pi * freq * t) * np.exp(-t * 55) * vol).astype(np.float32)


def soundtrack(path, seconds, breaks, bounces, out_wav, music_vol, start=0.0, env=None, quiet=0.25):
    n = int(A.SR * seconds)
    if path:
        m = A._load_any(path)[int(start * A.SR):]
        fi = min(len(m), int(A.SR * 0.4))                      # tiny fade-in when starting mid-song
        m[:fi] *= np.linspace(0, 1, fi)
        m = np.tile(m, n // max(1, len(m)) + 1)[:n] if len(m) < n else m[:n]
        peak = float(np.percentile(np.abs(m), 99.5)) or 1.0
        m = m / peak * 0.5 * music_vol
    else:
        m = A.music_upbeat(seconds + 1, 1.0)[:n] * 2.2 * music_vol
    if env is not None:                                        # quiet while the balls are inside, loud on escape attempts
        gain = quiet + (1 - quiet) * np.clip(env * 1.1, 0, 1)
        m = m * np.interp(np.arange(n) / A.SR, np.arange(len(env)) / FPS, gain).astype(np.float32)
    fo = min(n, int(A.SR * 2.5))
    m[n - fo:] *= np.linspace(1, 0, fo)
    mix = m.astype(np.float32).copy()
    last = -1
    scale = [880, 988, 1047, 1175, 1319, 1397, 1568, 1760]       # A major-ish pentatonic ticks
    for j, (t, th) in enumerate(breaks):
        if t - last < 0.035:                                   # don't machine-gun during long chains
            continue
        last = t
        s = tick(scale[int(th / (2 * math.pi) * len(scale)) % len(scale)])
        i0 = int(t * A.SR)
        mix[i0:i0 + len(s)] += s[:max(0, n - i0)]
    for t in bounces[::2]:
        s = tick(330, 0.05, 0.06)
        i0 = int(t * A.SR)
        mix[i0:i0 + len(s)] += s[:max(0, n - i0)]
    mix = np.clip(mix, -1, 1)
    with wave.open(out_wav, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(A.SR)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())


def render(args, music_path, out):
    G = build(args, seed=args.seed, gap_size=args.gap if args.gap > 0 else 1.1)
    frames, breaks, bounces = simulate(G, args)
    done = f', last one at {breaks[-1][0]:.1f}s' if len(breaks) >= G['N'] else ''
    print(f'  {args.rings} rings, {len(breaks)} broken in {args.seconds:.0f}s{done}')
    wav = os.path.splitext(out)[0] + '_mix.wav'
    env = energy(len(frames), breaks, bounces)
    print(f'  loud (escape attempts) {100 * float(np.mean(env > 0.35)):.0f}% of the time')
    soundtrack(music_path, args.seconds, breaks, bounces, wav, args.music_volume, args.start, env, args.quiet)
    bg = Background(args.bg) if args.bg else None

    disk = Image.new('L', (W, H), 0)
    ImageDraw.Draw(disk).ellipse((CX - R0, CY - R0, CX + R0, CY + R0), fill=255)
    rim = Image.new('L', (W, H), 0)
    ImageDraw.Draw(rim).ellipse((CX - R0 - 3, CY - R0 - 3, CX + R0 + 3, CY + R0 + 3), outline=255, width=4)
    rim = rim.filter(ImageFilter.GaussianBlur(3))
    font = LEX(64, 700)
    title_font = OSW(46)
    def _glow(col, size=72):
        g = Image.new('L', (size, size), 0)
        ImageDraw.Draw(g).ellipse((size * 0.3, size * 0.3, size * 0.7, size * 0.7), fill=170)
        g = g.filter(ImageFilter.GaussianBlur(size * 0.13))
        out = Image.new('RGBA', (size, size), col + (0,))
        out.putalpha(g)
        return out

    def _core(col, size=22):
        c = Image.new('RGBA', (size * 4, size * 4), (0, 0, 0, 0))
        cd = ImageDraw.Draw(c)
        cd.ellipse((4, 4, size * 4 - 4, size * 4 - 4), fill=col + (255,))
        cd.ellipse((size * 0.9, size * 0.7, size * 2.0, size * 1.7), fill=(255, 255, 255, 230))   # shiny highlight
        return c.resize((size, size), Image.LANCZOS)

    glow_spr = [_glow(c) for c in BALL_COLS]
    core_spr = [_core(c) for c in BALL_COLS]
    ripples, ri = [], [0]
    parts, trails, kf = [], [[] for _ in range(args.balls)], 0.0
    fin = [None]
    bi = 0

    def frame(f):
        nonlocal kf, bi
        t = f / FPS
        pos, k, mult = frames[min(f, len(frames) - 1)]
        kf += (k - kf) * 0.35                                  # smooth zoom when rings break
        rl = ring_layer(G, t, kf, args.omega, mult).astype(np.float32)
        if bg is not None:                                      # black & white, colour returns on escape attempts
            col = bg.next().astype(np.float32)
            gray = col @ np.array([0.299, 0.587, 0.114], np.float32)
            sat = float(min(1.0, env[min(f, len(env) - 1)] * 1.1)) ** args.bw     # higher --bw = more black & white
            base = gray[..., None] + (col - gray[..., None]) * sat
            base *= 0.72 + 0.28 * sat
        else:
            base = np.full((H, W, 3), (7, 7, 12), np.float32)
        a_ = rl[..., 3:4] / 255.0
        im = Image.fromarray((base * (1 - a_) + rl[..., :3] * a_).clip(0, 255).astype(np.uint8))
        flash = 0.0
        while bi < len(breaks) and breaks[bi][0] <= t:         # sparkles where rings broke
            _, th = breaks[bi]
            for _ in range(3):
                a = th + random.uniform(-0.15, 0.15)
                sp = random.uniform(40, 160)
                parts.append([CX + math.cos(a) * R0, CY + math.sin(a) * R0, math.cos(a) * sp, math.sin(a) * sp, 1.0])
            flash = 1.0
            bi += 1
        im.paste((10, 11, 20), (0, 0), disk.point(lambda v: int(v * (0.82 if bg is not None else 1))))
        glow = int(110 + 120 * min(1.0, flash))
        im.paste((glow, glow, min(255, glow + 20)), (0, 0), rim.point(lambda v: v * 0.9))
        d = ImageDraw.Draw(im)
        alive = []
        for p in parts:
            p[0] += p[2] / FPS
            p[1] += p[3] / FPS
            p[4] -= 1.6 / FPS
            if p[4] > 0:
                c = int(255 * p[4])
                d.ellipse((p[0] - 1.6, p[1] - 1.6, p[0] + 1.6, p[1] + 1.6), fill=(c, c, c))
                alive.append(p)
        parts[:] = alive[-900:]
        fx = Image.new('RGBA', (W, H), (0, 0, 0, 0))            # trails, glows and ripples, blended in one go
        fd = ImageDraw.Draw(fx)
        while ri[0] < len(breaks) and breaks[ri[0]][0] <= t:    # one ripple per burst (not per ring)
            bt, th = breaks[ri[0]]
            if not ripples or bt - ripples[-1][2] > 0.08:
                ripples.append((CX + math.cos(th) * R0, CY + math.sin(th) * R0, bt))
            ri[0] += 1
        live = []
        for rx, ry, rt in ripples:
            u = (t - rt) / 0.35
            if 0 <= u < 1:
                rr = 6 + 34 * u
                fd.ellipse((rx - rr, ry - rr, rx + rr, ry + rr), outline=(255, 255, 255, int(200 * (1 - u))), width=3)
                live.append((rx, ry, rt))
        ripples[:] = live
        for n, (x, y) in enumerate(pos):                        # balls: comet trail + glow + shiny core
            col = BALL_COLS[n % len(BALL_COLS)]
            tr = trails[n]
            tr.append((CX + x, CY + y))
            del tr[:-16]
            m = len(tr)
            for j in range(m - 1):
                a = (j + 1) / m
                w_ = max(1, int(1 + 10 * a))
                c2 = tuple(int(c + (255 - c) * a * 0.35) for c in col)
                fd.line((tr[j], tr[j + 1]), fill=c2 + (int(170 * a * a),), width=w_)
            bx, by = tr[-1]
            g = glow_spr[n % len(BALL_COLS)]
            fx.alpha_composite(g, (int(bx - g.width / 2), int(by - g.height / 2)))
            vx, vy = (tr[-1][0] - tr[-2][0], tr[-1][1] - tr[-2][1]) if m > 1 else (0, 0)
            sp = math.hypot(vx, vy)
            st = min(1.35, 1 + sp / 60)                         # stretch along the motion when fast
            bs = core_spr[n % len(BALL_COLS)].resize((int(22 * st), int(22 / st)), Image.BICUBIC)
            bs = bs.rotate(-math.degrees(math.atan2(vy, vx)) if sp > 0.5 else 0, expand=True, resample=Image.BICUBIC)
            fx.alpha_composite(bs, (int(bx - bs.width / 2), int(by - bs.height / 2)))
        im = Image.alpha_composite(im.convert('RGBA'), fx).convert('RGB')
        d = ImageDraw.Draw(im)
        d.text((CX, CY), str(G['N'] - k), font=font, fill=(245, 245, 250), anchor='mm')
        if k >= G['N'] and args.finale_text:                   # finale
            if fin[0] is None:
                fin[0] = t
            a = min(1.0, (t - fin[0]) / 0.4)
            fz = OSW(int(40 + 70 * a))
            d.text((CX, CY - R0 - 110), args.finale_text, font=fz, fill=(255, 216, 74), anchor='mm', stroke_width=6,
                   stroke_fill=(10, 10, 16))
        if args.title:
            d.text((W / 2, 120), args.title, font=title_font, fill=(245, 245, 250), anchor='mm', stroke_width=4,
                   stroke_fill=(10, 10, 16))
        return im

    write_video(out, len(frames), frame, wav, size=(W, H))
    os.remove(wav)
    print(f'  done: {out}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--music', help='song file, or a folder (one video per song); default: built-in upbeat track')
    ap.add_argument('--rings', type=int, default=2000)
    ap.add_argument('--balls', type=int, default=4)
    ap.add_argument('--seconds', type=float, help='length (default: the song length, max 60 s)')
    ap.add_argument('--speed', type=float, default=430, help='ball speed in px/s')
    ap.add_argument('--gap', type=float, default=0, help='starting gap size (default 1.1); a pace controller then keeps the last break ~3 s before the end')
    ap.add_argument('--twist', type=float, default=0.0006, help='how much the gaps spiral from ring to ring (0 = straight channels)')
    ap.add_argument('--omega', type=float, default=0.9, help='ring rotation speed (rad/s)')
    ap.add_argument('--music-volume', type=float, default=1.0)
    ap.add_argument('--bg', help='background video (black & white, colour on escape attempts); its audio is never used')
    ap.add_argument('--bw', type=float, default=2.5, help='how black & white the background stays (1 = colour on every escape, 3 = only big ones)')
    ap.add_argument('--finale-text', default='', help='text when the last ring breaks, e.g. "ESCAPED!" (default: none)')
    ap.add_argument('--quiet', type=float, default=0.25, help='music volume while the balls are inside (0-1)')
    ap.add_argument('--seed', type=int, help='change for a different ring pattern (default: from the song name)')
    ap.add_argument('--start', type=float, default=0.0, help='start the song at this many seconds (e.g. 36)')
    ap.add_argument('--title', default='', help='text at the top, e.g. "Kya balls bahar nikal payengi?"')
    a = ap.parse_args()
    songs = [None]
    if a.music:
        songs = sorted(p for p in glob.glob(os.path.join(a.music, '*')) if p.lower().endswith(('.mp3', '.wav', '.m4a', '.ogg', '.flac'))) \
            if os.path.isdir(a.music) else [a.music]
    os.makedirs(os.path.join(ROOT, 'output'), exist_ok=True)
    for song in songs:
        args = argparse.Namespace(**vars(a))
        if args.seconds is None:
            args.seconds = 60.0 if song is None else min(60.0, len(A._load_any(song)) / A.SR - args.start)
        name = 'builtin' if song is None else os.path.splitext(os.path.basename(song))[0]
        if args.seed is None:                                   # every song gets its own ring pattern and ball paths
            args.seed = sum(map(ord, name)) % 1000
        out = os.path.join(ROOT, 'output', f'ring_escape_{name}.mp4')
        print(f'Ring escape -> {out}')
        render(args, song, out)


if __name__ == '__main__':
    main()
