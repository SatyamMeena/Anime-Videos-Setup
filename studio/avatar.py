"""Animated presenter: background cut-out, lip-sync mouth states, blinks, round expression stickers.
All positions come from assets/avatar/avatar.json."""
import json
import os
import math
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .common import asset

CFG = json.load(open(asset('avatar', 'avatar.json'), encoding='utf-8'))
MC = np.array(CFG['mouth_center'], dtype=float)
ANG = math.radians(CFG['mouth_angle_deg'])
UH = np.array([math.cos(ANG), math.sin(ANG)])
VH = np.array([-math.sin(ANG), math.cos(ANG)])
HALF_W = float(CFG['mouth_half_width'])
EYES = {k: dict(up=[tuple(p) for p in v['up']], lo=[tuple(p) for p in v['lo']]) for k, v in CFG['eyes'].items()}


def cutout(img):
    a = np.array(img.convert('RGB')).astype(np.int16)
    white = (a.min(axis=2) > 232).astype(np.uint8)
    h, w = white.shape
    mask = np.zeros((h + 2, w + 2), np.uint8)
    flood = white.copy()
    for x in range(0, w, 8):
        for y in (0, h - 1):
            if flood[y, x] == 1:
                cv2.floodFill(flood, mask, (x, y), 2)
    for y in range(0, h, 8):
        for x in (0, w - 1):
            if flood[y, x] == 1:
                cv2.floodFill(flood, mask, (x, y), 2)
    bg = (flood == 2).astype(np.uint8)
    pure = ((a.min(axis=2) > 244) & (bg == 0)).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(pure, 8)
    for i in range(1, n):
        x, y, ww, hh, area = stats[i]
        cx, cy = x + ww / 2, y + hh / 2
        ex0, ey0, ex1, ey1 = CFG['eye_region']
        in_eyes = ex0 < cx < ex1 and ey0 < cy < ey1
        if area >= 6 and not in_eyes:
            bg[lab == i] = 1
    bg = cv2.dilate(bg, np.ones((2, 2), np.uint8))
    alpha = (1 - bg) * 255
    alpha = cv2.GaussianBlur(alpha.astype(np.float32), (3, 3), 0).astype(np.uint8)
    rgba = np.dstack([a.astype(np.uint8), alpha])
    return rgba

def open_mouth(rgba, d):
    """d = opening in px (0..10)."""
    if d < 0.3:
        return rgba
    out = rgba.copy()
    x0, y0, x1, y1 = CFG['mouth_region']
    ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    px, py = xs - MC[0], ys - MC[1]
    u = px * UH[0] + py * UH[1]
    v = px * VH[0] + py * VH[1]
    fu = np.where(np.abs(u) < HALF_W + 8, np.cos(np.clip(np.abs(u) / (HALF_W + 8), 0, 1) * math.pi / 2) ** 1.2, 0)
    fv = np.where(v < 0, 0, np.where(v < 16, 1.0, np.clip(1 - (v - 16) / 26, 0, 1)))
    D = d * fu * fv
    sx = xs - D * VH[0]
    sy = ys - D * VH[1]
    patch = cv2.remap(rgba, sx.astype(np.float32), sy.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    open_d = d * fu  # opening height at this u
    inside = (v >= -0.5) & (v < open_d) & (np.abs(u) < HALF_W)
    # interior colour: dark, slightly lighter in the middle
    t = np.clip(v / np.maximum(open_d, 1e-3), 0, 1)
    base = np.stack([40 + 30 * (1 - np.abs(u) / HALF_W), 14 + 6 * (1 - t), 16 + 6 * (1 - t)], -1)
    teeth = inside & (v < np.minimum(3.2, open_d * 0.38)) & (np.abs(u) < HALF_W * 0.72) & (d > 3.5)
    col = np.where(teeth[..., None], np.array([236, 228, 218], np.float32), base)
    p = patch.astype(np.float32)
    m = inside.astype(np.float32)
    m = cv2.GaussianBlur(m, (3, 3), 0)[..., None]
    p[..., :3] = p[..., :3] * (1 - m) + col * m
    # darker lip edge on the lower lip
    edge = (v >= open_d - 0.2) & (v < open_d + 1.6) & (np.abs(u) < HALF_W - 2) & (open_d > 1)
    p[..., :3] = np.where(edge[..., None], p[..., :3] * 0.55, p[..., :3])
    out[y0:y1, x0:x1] = np.clip(p, 0, 255).astype(np.uint8)
    return out

def _interp(a, b, k):
    return [(ax + (bx - ax) * k, ay + (by - ay) * k) for (ax, ay), (bx, by) in zip(a, b)]

def blink(rgba, amount):
    """amount 0 = open, 1 = closed. Drawn at 4x and downsampled for clean lines."""
    if amount <= 0.05:
        return rgba
    out = rgba.copy()
    S = 4
    for e in EYES.values():
        up = e['up']; lo = list(reversed(e['lo']))
        xs = [p[0] for p in up + lo]; ys = [p[1] for p in up + lo]
        bx0, by0, bx1, by1 = int(min(xs)) - 6, int(min(ys)) - 8, int(max(xs)) + 6, int(max(ys)) + 8
        region = Image.fromarray(rgba[by0:by1, bx0:bx1]).resize(((bx1 - bx0) * S, (by1 - by0) * S), Image.BICUBIC)
        loc = lambda pts: [((x - bx0) * S, (y - by0) * S) for x, y in pts]
        lid_edge = _interp(up, lo, min(1, amount * 0.95))
        # lid colour: blend of skin just above the lid and just below the eye
        above = [rgba[int(y) - 9, int(x), :3] for x, y in up[1:-1]]
        below = [rgba[int(y) + 8, int(x), :3] for x, y in lo[1:-1]]
        skin = (np.mean(above, 0) * 0.55 + np.mean(below, 0) * 0.45).astype(int)
        mask = Image.new('L', region.size, 0)
        ImageDraw.Draw(mask).polygon(loc(up + list(reversed(lid_edge))), fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(S * 0.6))
        region.paste(Image.new('RGBA', region.size, tuple(int(c) for c in skin) + (255,)), (0, 0), mask)
        dr = ImageDraw.Draw(region)
        dr.line(loc(lid_edge), fill=(28, 20, 18, 255), width=int(S * (2.2 if amount > 0.7 else 1.6)), joint='curve')
        if amount > 0.6:
            crease = [(x, y - 3.5) for x, y in _interp(up, lid_edge, 0.3)][1:-1]
            dr.line(loc(crease), fill=tuple(int(c * 0.8) for c in skin) + (255,), width=S, joint='curve')
        small = region.resize((bx1 - bx0, by1 - by0), Image.LANCZOS)
        out[by0:by1, bx0:bx1] = np.array(small)
    return out

def build_states(levels=7):
    base = cutout(Image.open(asset('avatar', CFG['front_image'])))
    states = {}
    for m in range(levels):
        mo = open_mouth(base, m * CFG['mouth_max_open'] / (levels - 1))
        for b, amt in (('o', 0), ('h', 0.55), ('c', 1)):
            states[(m, b)] = blink(mo, amt)
    return base, states


PAD = 18     # transparent room above the head so tilts never cut the hair off


class Presenter:
    """Lip-synced, blinking presenter pinned to the bottom of the frame.

    With motion > 0 the head drifts slowly and irregularly (a bit more while talking), the body breathes very
    subtly, and emphasised (sudden loud) words get a small, smooth head dip. motion 0 = still, 1 = normal, 1.5 = livelier.
    """

    def __init__(self, width_px=313, levels=7, motion=1.0):
        _, st = build_states(levels)
        box = CFG['crop_box']
        sc = width_px / (box[2] - box[0])
        self.levels = levels
        size = (int((box[2] - box[0]) * sc), int((box[3] - box[1]) * sc))
        self.frames = {k: Image.fromarray(v).crop(box).resize(size, Image.LANCZOS) for k, v in st.items()}
        self.blinks = set(range(50, 100000, 97)) | set(range(140, 100000, 211))
        self.motion = float(motion)
        if self.motion > 0:
            self.arr = {k: np.pad(np.asarray(v), ((PAD, 0), (0, 0), (0, 0))) for k, v in self.frames.items()}
            fh, fw = size[1] + PAD, size[0]
            ys, xs = np.mgrid[0:fh, 0:fw].astype(np.float32)
            self.xs, self.ys = xs, ys
            nx, ny = CFG.get('neck', [(box[0] + box[2]) / 2, box[1] + (box[3] - box[1]) * 0.6])
            self.nx, self.ny = (nx - box[0]) * sc, (ny - box[1]) * sc + PAD
            w = np.clip((self.ny - ys) / (CFG.get('neck_blend', 70) * sc), 0, 1)
            self.head = (w * w * (3 - 2 * w)).astype(np.float32)      # 0 = body (stays still) .. 1 = head
            self.ax, self.ay = fw / 2, fh                              # breathing pivot: bottom centre
        self._last_f = None

    def _react(self, f, level):
        """Follows the voice level frame by frame: talking energy and emphasis kicks."""
        if self._last_f is None or f != self._last_f + 1:        # new video or jumped (preview): start fresh
            self._talk, self._pulse, self._cool, self._side, self._e1, self._kick = level, 0, 0, 1, 0.0, 0.0
        self._last_f = f
        onset = level - self._talk                     # how much louder than the recent speaking level
        self._talk += (level - self._talk) * 0.05
        self._cool = max(0, self._cool - 1)
        # tuned on real voice lines: about one emphasis every ~3 s, mostly on the strong first word of a sentence
        if onset > 0.4 and level > 0.8 and self._cool == 0:
            self._pulse, self._cool, self._side = 4, 45, -self._side
        target = 1.0 if self._pulse > 0 else 0.0
        self._pulse = max(0, self._pulse - 1)
        # two gentle smoothing stages: the dip eases in (~0.15 s) and settles back slowly (~0.5 s), no snapping
        self._e1 += (target - self._e1) * 0.3
        self._kick += (self._e1 - self._kick) * 0.15

    def draw(self, im, f, t, mouth_level, hop=0.0, cx=None):
        m = int(round(mouth_level * (self.levels - 1)))
        b = 'o'
        for k in range(6):
            if (f - k) in self.blinks:
                b = ['h', 'c', 'c', 'h', 'h', 'o'][k]
                break
        W, H = im.size
        if self.motion <= 0:
            av = self.frames[(m, b)]
            x = (W - av.width) // 2 if cx is None else int(cx - av.width / 2)
            im.paste(av, (x, H - av.height + 6 + int(3 * math.sin(t * 2.2) - hop)), av)
            return
        self._react(f, mouth_level)
        M, kick, talk = self.motion, self._kick, self._talk
        # real heads mostly hold still: slow, irregular drift (3 unrelated slow waves), a bit more while talking
        drift = 0.9 * math.sin(t * 0.41) + 0.6 * math.sin(t * 0.97 + 1.3) + 0.3 * math.sin(t * 1.83 + 2.1)
        tilt = math.radians(M * ((0.45 + 0.55 * talk) * drift * 0.8 + 0.7 * kick * self._side))
        nod = M * 3.0 * kick                                       # small dip on emphasised words
        breath = 0.004 * M * math.sin(t * 1.5)                     # slow, barely visible breathing
        X = self.xs
        Y = self.ay + (self.ys - self.ay) / (1 + breath)
        a = -tilt * self.head                                      # turn only the head, around the neck
        dx, dy = X - self.nx, Y - self.ny
        sx = self.nx + dx * (1 - a * a / 2) - dy * a
        sy = self.ny + dx * a + dy * (1 - a * a / 2) - nod * self.head
        sx, sy = sx.astype(np.float32, copy=False), sy.astype(np.float32, copy=False)
        av = Image.fromarray(cv2.remap(self.arr[(m, b)], sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                                       borderValue=(0, 0, 0, 0)))
        x = (W - av.width) // 2 if cx is None else int(cx - av.width / 2)
        im.paste(av, (x, H - av.height + 6 - int(round(hop))), av)      # no whole-pixel bob: it looked jittery


def face_stickers(ring=(255, 255, 255), r=92, size=180):
    """Round stickers of each expression from the character sheet."""
    sheet = Image.open(asset('avatar', CFG['sheet_image'])).convert('RGB')
    out = {}
    for name, (cx, cy) in CFG['faces'].items():
        c = sheet.crop((cx - r, cy - r, cx + r, cy + r)).resize((size, size), Image.LANCZOS)
        m = Image.new('L', (size * 4, size * 4), 0)
        ImageDraw.Draw(m).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
        st = Image.new('RGBA', (size + 16, size + 16), (0, 0, 0, 0))
        rg = Image.new('L', ((size + 16) * 4,) * 2, 0)
        ImageDraw.Draw(rg).ellipse((0, 0, (size + 16) * 4 - 1, (size + 16) * 4 - 1), fill=255)
        st.paste(tuple(ring) + (255,), (0, 0), rg.resize((size + 16, size + 16), Image.LANCZOS))
        st.paste(c, (8, 8), m.resize((size, size), Image.LANCZOS))
        out[name] = st
    return out
