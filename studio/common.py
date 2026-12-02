"""Shared drawing helpers: fonts, emoji, easing, text, video writer."""
import math
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, 'assets')
W, H, FPS = 720, 1280, 30


def asset(*p):
    return os.path.join(ASSETS, *p)


def hex2rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------------- fonts ----------------
_fc = {}


def _vfont(path, size, wght):
    f = ImageFont.truetype(path, size)
    try:
        f.set_variation_by_axes([wght])
    except Exception:
        pass
    return f


def OSW(size):
    k = ('o', size)
    if k not in _fc:
        _fc[k] = _vfont(asset('fonts', 'Oswald.ttf'), size, 700)
    return _fc[k]


def LEX(size, w=700):
    k = ('l', size, w)
    if k not in _fc:
        _fc[k] = _vfont(asset('fonts', 'Lexend.ttf'), size, w)
    return _fc[k]


# ---------------- emoji ----------------
_EF = None
_ec = {}


def emoji(ch, size):
    """Colour emoji as an RGBA image, longest side = size."""
    global _EF
    if _EF is None:
        _EF = ImageFont.truetype(asset('fonts', 'NotoColorEmoji.ttf'), 109)
    k = (ch, size)
    if k not in _ec:
        im = Image.new('RGBA', (180, 180))
        ImageDraw.Draw(im).text((10, 10), ch, font=_EF, embedded_color=True)
        bb = im.getbbox() or (0, 0, 1, 1)
        im = im.crop(bb)
        r = size / max(im.size)
        _ec[k] = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
    return _ec[k]


# ---------------- easing / colour ----------------
def ease_out(x):
    x = min(1, max(0, x))
    return 1 - (1 - x) ** 3


def ease_back(x):
    x = min(1, max(0, x))
    c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def lerp(a, b, x):
    return tuple(int(a[i] + (b[i] - a[i]) * x) for i in range(3))


# ---------------- drawing ----------------
def paste_c(base, im, cx, cy, sc=1.0):
    """Paste RGBA image centred at (cx, cy) with scale sc."""
    if sc <= 0.02:
        return
    if abs(sc - 1) > 0.01:
        im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.BILINEAR)
    base.paste(im, (int(cx - im.width / 2), int(cy - im.height / 2)), im)


def tc(d, xy, s, f, fill, anchor='mm', stroke=0, stroke_fill=(20, 12, 28)):
    d.text(xy, s, font=f, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=stroke_fill)


def wrap(d, words, f, maxw):
    lines, cur = [], []
    for w_ in words:
        if cur and d.textlength(' '.join(cur + [w_]), font=f) > maxw:
            lines.append(cur)
            cur = [w_]
        else:
            cur.append(w_)
    if cur:
        lines.append(cur)
    return lines


# ---------------- video writer ----------------
def canvas_size(cfg):
    """(width, height): 'vertical' = 720x1280 (Shorts/Reels), 'horizontal' = 1280x720 (normal YouTube)."""
    return (1280, 720) if str(cfg.get('orientation', 'vertical')).lower().startswith('h') else (720, 1280)


def write_video(out_path, n_frames, frame_fn, audio_wav, progress=True, size=None):
    """Pipe RGB frames into ffmpeg and mux with audio. Output is WhatsApp/YouTube friendly."""
    w, h = size or (W, H)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', str(FPS), '-i', '-',
           '-i', audio_wav, '-c:v', 'libx264', '-profile:v', 'main', '-level', '3.1', '-preset', 'veryfast', '-crf', '21',
           '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-ar', '44100', '-ac', '2', '-movflags', '+faststart',
           '-shortest', out_path]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    step = max(1, n_frames // 20)
    for f in range(n_frames):
        p.stdin.write(frame_fn(f).tobytes())
        if progress and f % step == 0:
            print(f'  rendering {100 * f // n_frames}%', end='\r', flush=True)
    p.stdin.close()
    p.wait()
    if progress:
        print('  rendering 100%   ')
    if p.returncode != 0:
        raise RuntimeError('ffmpeg failed - is ffmpeg installed and on PATH?')


class Landscape:
    """Turns a vertical (720x1280) template frame into a 1280x720 frame:
    big presenter on the left, the template's content panel on the right."""

    def __init__(self, presenter_cls, content_h=900):
        self.content_h = content_h
        self.presenter = presenter_cls(width_px=500)

    def compose(self, vert, f, t, mouth_level, hop=0.0):
        out = vert.resize((48, 86), Image.BILINEAR).resize((1280, 2276), Image.BILINEAR).crop((0, 778, 1280, 1498))
        out = Image.eval(out, lambda v: int(v * 0.55))
        panel = vert.crop((0, 0, 720, self.content_h))
        ph = 700
        pw = int(720 * ph / self.content_h)
        panel = panel.resize((pw, ph), Image.LANCZOS)
        x = 1280 - pw - 30
        d = ImageDraw.Draw(out)
        d.rounded_rectangle((x - 6, 4, x + pw + 6, 716), 18, outline=(255, 255, 255), width=2)
        out.paste(panel, (x, 10))
        self.presenter.draw(out, f, t, mouth_level, hop, cx=(x - 10) // 2)
        return out
