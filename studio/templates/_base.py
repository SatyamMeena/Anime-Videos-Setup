"""Shared stage for the newer templates: works in vertical (720x1280) and horizontal (1280x720)."""
import math
import random

from PIL import Image, ImageDraw, ImageFilter

from ..avatar import Presenter, face_stickers
from ..common import LEX, OSW, canvas_size, ease_back, hex2rgb, lerp, paste_c, tc, wrap

WHITE = (246, 246, 242)
GREY = (150, 156, 170)
YELLOW = (255, 205, 80)
GREEN = (46, 191, 113)
RED = (226, 72, 72)
INK = (18, 16, 24)


class Stage:
    def __init__(self, cfg):
        self.W, self.H = canvas_size(cfg)
        self.vertical = self.H > self.W
        self.accent = hex2rgb(cfg.get('accent', '#FF8C28'))
        self.bg = hex2rgb(cfg.get('background', '#12141B'))
        self.card = lerp(self.bg, (255, 255, 255), 0.09)
        self.handle = cfg.get('handle', '')
        if self.vertical:
            self.content = (32, 76, self.W - 32, 880)           # where templates draw
            self.presenter = Presenter(width_px=330, motion=cfg.get('avatar_motion', 1.0))
            self.p_cx = self.W // 2
            self.sticker_xy = (self.W - 110, 1040)
            self.sticker2_xy = (110, 1040)
        else:
            self.content = (470, 50, self.W - 30, self.H - 24)
            self.presenter = Presenter(width_px=420, motion=cfg.get('avatar_motion', 1.0))
            self.p_cx = 230
            self.sticker_xy = (385, 115)
            self.sticker2_xy = (75, 115)
        self.faces = face_stickers(ring=self.accent)
        self._bgimg = self._make_bg()
        random.seed(11)
        self.dots = [(random.uniform(0, self.W), random.uniform(0, self.H), random.uniform(1, 3), random.uniform(6, 20), random.uniform(0, 6))
                     for _ in range(40)]

    def _make_bg(self):
        im = Image.new('RGB', (self.W, self.H), self.bg)
        d = ImageDraw.Draw(im)
        r0 = max(self.W, self.H) * 0.6
        for r in range(int(r0), 0, -10):
            k = (1 - r / r0) ** 1.6
            d.ellipse((self.W * 0.5 - r, -r * 0.7, self.W * 0.5 + r, r * 0.9), fill=lerp(self.bg, lerp(self.bg, self.accent, 0.35), k))
        return im.filter(ImageFilter.GaussianBlur(28))

    def background(self, t):
        im = self._bgimg.copy()
        d = ImageDraw.Draw(im)
        for x, y, r, sp, ph in self.dots:
            yy = (y - t * sp) % (self.H + 20) - 10
            a = 0.5 + 0.5 * math.sin(t * 1.5 + ph)
            d.ellipse((x - r, yy - r, x + r, yy + r), fill=lerp(self.bg, (255, 255, 255), 0.15 + 0.25 * a))
        return im, d

    def finish(self, im, d, f, t, mouth, hop=0.0):
        self.presenter.draw(im, f, t, mouth, hop, cx=self.p_cx)
        if self.handle:
            tc(d, (self.W / 2 if self.vertical else self.p_cx, 16), self.handle, LEX(16, 500), (160, 165, 175))
        return im

    def face(self, im, key, s, which=1, rot=0, scale=0.8):
        if key not in self.faces:
            return
        sc = ease_back(s / 0.35)
        if sc <= 0.02:
            return
        img = self.faces[key].rotate(rot, expand=True, resample=Image.BICUBIC) if rot else self.faces[key]
        x, y = self.sticker_xy if which == 1 else self.sticker2_xy
        paste_c(im, img, x, y, sc * scale)


def karaoke(d, text, box, font, prog, accent, fill=WHITE, dim=GREY, line_h=None, highlight=True):
    """Centred, wrapped text; the current word (by prog 0..1) gets an accent box. prog>=1 shows all plain."""
    x0, y0, x1, y1 = box
    words = text.split()
    lines = wrap(d, words, font, x1 - x0 - 20)
    lh = line_h or int(font.size * 1.38)
    cur = min(len(words) - 1, int(prog * len(words))) if (highlight and prog < 1) else None
    y = (y0 + y1) / 2 - len(lines) * lh / 2
    idx = 0
    sp = d.textlength(' ', font=font)
    for ln in lines:
        ws = [d.textlength(w_, font=font) for w_ in ln]
        x = (x0 + x1) / 2 - (sum(ws) + sp * (len(ln) - 1)) / 2
        for w_, wd in zip(ln, ws):
            col = fill
            if cur is not None:
                if idx == cur:
                    d.rounded_rectangle((x - 5, y - 2, x + wd + 5, y + font.size * 1.25), 8, fill=accent)
                    col = INK
                elif idx > cur:
                    col = dim
            d.text((x, y), w_, font=font, fill=col)
            x += wd + sp
            idx += 1
        y += lh


def cover(img, w, h, zoom=1.0):
    """Resize+crop an image to fill w x h (with optional zoom for a slow Ken Burns move)."""
    s = max(w / img.width, h / img.height) * zoom
    r = img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.BILINEAR)
    return r.crop(((r.width - w) // 2, (r.height - h) // 2, (r.width - w) // 2 + w, (r.height - h) // 2 + h))


def rounded_mask(w, h, rad):
    m = Image.new('L', (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), rad * 2, fill=255)
    return m.resize((w, h), Image.LANCZOS)
