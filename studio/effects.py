"""Anime-style effects for a scene's picture, shared by the story, timeline and explainer templates.

In a scene / event / step:
    "fx": "impact"                       one effect, or a list: "fx": ["aura", "speed"]
    "fx_at": 1.2                         when an "impact" hits, in seconds after the scene starts (default 0.35);
                                         a list hits several times: "fx_at": [0.4, 2.0]

Effects:
    impact   white flash + anime focus lines + a hard screen shake, with a boom sound (big reveals, punches, deaths)
    shake    a steady rumble for the whole scene (earthquakes, explosions, giant monsters)
    aura     a flickering energy glow around the character (power-ups); needs "motion": "parallax" to find the
             character, otherwise the picture's edges glow instead
    speed    speed lines across the picture          sparks   bursting sparks
    ripple   rings spreading out                     glow     pulsing rings in the middle
"""
import math
import random

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .common import lerp

WHITE = (246, 246, 242)
KINDS = ('impact', 'shake', 'aura', 'speed', 'sparks', 'ripple', 'glow')
IMPACT_LEN = 0.6        # seconds the flash + focus lines last
SHAKE_PX = 16           # biggest shake offset on an impact


def kinds_of(item):
    fx = item.get('fx') or []
    fx = [fx] if isinstance(fx, str) else list(fx)
    return [k for k in (str(x).strip().lower() for x in fx) if k]


def impact_times(item):
    if 'impact' not in kinds_of(item):
        return []
    at = item.get('fx_at', 0.35)
    return [float(a) for a in (at if isinstance(at, (list, tuple)) else [at])]


class FX:
    def __init__(self, accent, bg):
        self.acc = tuple(accent)
        self.bg = tuple(bg)
        rnd = random.Random(5)
        self.sparks = [(rnd.uniform(0, 1), rnd.uniform(0, 1), rnd.uniform(0.6, 1.6), rnd.uniform(0, 6)) for _ in range(26)]
        self.lines = [(rnd.uniform(0, 1), rnd.uniform(0.2, 0.6), rnd.uniform(0, 1)) for _ in range(14)]
        self.rays = [(rnd.uniform(0, 2 * math.pi), rnd.uniform(0.004, 0.012), rnd.uniform(0.55, 0.85)) for _ in range(70)]
        self.noise = {}

    # ---------- timing ----------
    def _hit(self, s, times):
        """Seconds since the latest impact (or None)."""
        past = [s - a for a in times if s >= a]
        return min(past) if past else None

    def shake_offset(self, kinds, s, times):
        dx = dy = 0.0
        u = self._hit(s, times)
        if u is not None and u < 0.7:
            amp = SHAKE_PX * math.exp(-u * 6)
            dx += amp * math.sin(u * 83)
            dy += amp * math.cos(u * 61)
        if 'shake' in kinds:
            dx += 4 * math.sin(s * 37) + 2 * math.sin(s * 71)
            dy += 3 * math.cos(s * 43)
        return dx, dy

    @staticmethod
    def apply_shake(im, dx, dy):
        """Shift the whole frame; zoomed in slightly so no empty edge shows."""
        if abs(dx) < 0.3 and abs(dy) < 0.3:
            return im
        z = 1.0 + 2.2 * max(abs(dx), abs(dy)) / min(im.size)
        w, h = im.size
        cx, cy = w / 2, h / 2
        return im.transform(im.size, Image.AFFINE, (1 / z, 0, cx - cx / z - dx / z, 0, 1 / z, cy - cy / z - dy / z),
                            resample=Image.BILINEAR)

    # ---------- aura (drawn into the picture before it is placed) ----------
    def _noise(self, h, w):
        if (h, w) not in self.noise:
            rnd = np.random.default_rng(7)
            n = cv2.resize(rnd.random((h // 24 + 2, w // 24 + 2)).astype(np.float32), (w, h * 2), interpolation=cv2.INTER_CUBIC)
            self.noise[(h, w)] = np.vstack([n, n])
        return self.noise[(h, w)]

    def aura(self, pic, s, mask=None):
        """Flickering energy glow around the character (mask from parallax) or around the picture's edges."""
        a = np.asarray(pic).astype(np.float32)
        h, w = a.shape[:2]
        S = min(h, w)
        if mask is not None and mask.shape == (h, w) and mask.max() > 0.5:
            m = mask.astype(np.float32)
            big = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(S * 0.05) | 1,) * 2))
            ring = np.clip(cv2.GaussianBlur(big, (0, 0), S * 0.03) * 1.6 - m * 1.2, 0, 1)
        else:
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            edge = np.minimum(np.minimum(xx, w - 1 - xx), np.minimum(yy, h - 1 - yy)) / (S * 0.12)
            ring = np.clip(1 - edge, 0, 1) ** 1.5
        n = self._noise(h, w)
        off = int((s * 90) % h)                          # flames drift upward
        flick = n[off:off + h] * 0.9 + 0.35 + 0.15 * math.sin(s * 9)
        e = (ring * flick)[..., None]
        core = np.array(lerp(self.acc, (255, 240, 170), 0.6), np.float32)
        edge_col = np.array(self.acc, np.float32)
        col = edge_col + (core - edge_col) * np.clip(e * 1.5, 0, 1)
        out = a + col * e * 1.1
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))

    # ---------- overlays (drawn on the frame, inside the picture box) ----------
    def overlay(self, im, kinds, box, s, times=()):
        x0, y0, x1, y1 = box
        MW, MH = x1 - x0, y1 - y0
        P = lambda fx, fy: (x0 + fx * MW, y0 + fy * MH)
        d = ImageDraw.Draw(im)
        cx, cy = P(0.5, 0.55)
        light = lerp(self.acc, WHITE, 0.55)
        if 'ripple' in kinds:
            for n in range(4):
                r = ((s * 0.6 + n / 4) % 1) * MW * 0.45
                a = 1 - r / (MW * 0.45)
                d.ellipse((cx - r, cy - r * 0.35, cx + r, cy + r * 0.35), outline=lerp(self.bg, light, a), width=max(1, int(5 * a)))
        if 'sparks' in kinds:
            for sx, sy, sp, ph in self.sparks:
                tt = (s * sp + ph) % 1
                px, py = P(0.5 + (sx - 0.5) * tt * 1.1, 0.55 + (sy - 0.5) * tt * 1.1)
                r = 6 * (1 - tt) + 1
                d.ellipse((px - r, py - r, px + r, py + r), fill=lerp(WHITE, self.acc, tt))
        if 'speed' in kinds:
            for ly, ln, ph in self.lines:
                xx = ((s * 1.6 + ph) % 1.4 - 0.2)
                u0, u1 = max(0.02, 1 - xx), min(0.98, 1 - xx + ln * 0.5)
                if u1 > u0:
                    d.line((P(u0, 0.1 + ly * 0.8), P(u1, 0.1 + ly * 0.8)), fill=lerp(self.acc, WHITE, 0.7), width=3)
        if 'glow' in kinds:
            pul = 0.5 + 0.5 * math.sin(s * 4)
            for n in range(5, 0, -1):
                r = MW * (0.12 + 0.05 * n) * (0.9 + 0.1 * pul)
                d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=lerp(self.bg, self.acc, 0.25 + 0.12 * (5 - n)), width=3)
        u = self._hit(s, times)
        if u is not None and u < IMPACT_LEN:
            self._impact(im, box, u)

    def _impact(self, im, box, u):
        """Focus lines rushing in from the edges + a white flash that fades out."""
        x0, y0, x1, y1 = (int(v) for v in box)
        w, h = x1 - x0, y1 - y0
        layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        cx, cy = w / 2, h * 0.5
        R = math.hypot(w, h) / 2
        fade = 1 - u / IMPACT_LEN
        for ang, width, inner in self.rays:
            jitter = 0.04 * math.sin(u * 50 + ang * 7)
            r0 = R * (inner + jitter)
            a0, a1 = ang - width, ang + width
            pts = [(cx + math.cos(ang) * r0, cy + math.sin(ang) * r0),
                   (cx + math.cos(a0) * R * 1.2, cy + math.sin(a0) * R * 1.2),
                   (cx + math.cos(a1) * R * 1.2, cy + math.sin(a1) * R * 1.2)]
            d.polygon(pts, fill=(255, 255, 255, int(220 * fade)))
        flash = max(0.0, 1 - u / 0.16)
        if flash > 0:
            d.rectangle((0, 0, w, h), fill=(255, 255, 255, int(235 * flash)))
        region = im.crop((x0, y0, x1, y1)).convert('RGBA')
        im.paste(Image.alpha_composite(region, layer).convert('RGB'), (x0, y0))
