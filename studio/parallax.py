"""2.5D parallax ("moving photo"): turns a still picture into a slow 3D camera shot.

How it works: a small AI model (Depth Anything V2 Small, runs on the CPU in ~1-2 s per picture) guesses how far
away every pixel is. Each frame, near pixels move and zoom more than far ones, so the picture looks like a real
camera is moving through the scene. Depth maps are cached in cache/depth/, so each picture is analysed only once.

Project file:
    "motion": "parallax"            every picture gets a camera move (moves rotate scene by scene)
    "parallax_strength": 1.0        0.5 = subtle, 1.5 = strong
Per scene / step / event / item (optional, overrides the project setting):
    "motion": "push" | "pull" | "pan_left" | "pan_right" | "rise" | "orbit" | "parallax" (auto) | "zoom" (old flat zoom) | "none"

Test on any picture (saves a depth map and a preview MP4 showing every move):
    python -m studio.parallax "path/to/picture.png"
    python -m studio.parallax "path/to/picture.png" --move orbit --size 720x1280
"""
import hashlib
import math
import os
import subprocess

import cv2
import numpy as np
from PIL import Image

from .common import ROOT

MODEL_URL = 'https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx'
MODEL_PATH = os.path.join(ROOT, 'models', 'depth_anything_v2_small.onnx')
CACHE_DIR = os.path.join(ROOT, 'cache', 'depth')

MOVES = ['push', 'pan_right', 'orbit', 'pan_left', 'rise', 'pull']
AUTO = ('parallax', 'auto', '2.5d', '3d')
FLAT = ('zoom', '', 'off', 'kenburns')
MARGIN = 1.12                  # the picture is prepared 12% bigger so camera moves never show an empty edge
FG_SMOOTH = 0.08               # how solid the subject moves (bigger = more like a flat cut-out)
TOP_BIAS = 0.2                 # where to crop tall pictures when no subject is found: 0 = top edge, 0.5 = centre

_sess = None                   # None = not loaded yet, False = unavailable (use the simple fallback depth)


# ---------------- depth ----------------
def _download_model():
    import requests
    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    print('  downloading the depth model (99 MB, one time only)...')
    tmp = MODEL_PATH + '.part'
    with requests.get(MODEL_URL, stream=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get('content-length', 0)) or 1
        done = 0
        with open(tmp, 'wb') as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
                done += len(chunk)
                print(f'  depth model {100 * done // total}%', end='\r', flush=True)
    os.replace(tmp, MODEL_PATH)
    print('  depth model ready      ')


def _session():
    global _sess
    if _sess is None:
        try:
            import onnxruntime as ort
            if not os.path.exists(MODEL_PATH):
                _download_model()
            _sess = ort.InferenceSession(MODEL_PATH, providers=['CPUExecutionProvider'])
        except Exception as e:      # no onnxruntime / no internet: still works, with a simpler depth guess
            print(f'  (depth model unavailable, using a simple depth guess instead: {e})')
            _sess = False
    return _sess or None


def _fallback_depth(h, w):
    """No model: assume the bottom and centre of the picture are nearer than the top and edges."""
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(-1, 1, w, dtype=np.float32)[None, :]
    return np.clip(0.2 + 0.55 * y + 0.25 * np.exp(-(x ** 2) / 0.35) * np.exp(-((y - 0.6) ** 2) / 0.2), 0, 1)


def _model_depth(sess, img):
    """Depth Anything V2: returns HxW float32 at the model's resolution, 1 = nearest."""
    w0, h0 = img.size
    s = 518 / min(w0, h0)
    if max(w0, h0) * s > 1036:                       # keep very wide/tall pictures fast
        s = 1036 / max(w0, h0)
    mw, mh = max(14, round(w0 * s / 14) * 14), max(14, round(h0 * s / 14) * 14)
    x = np.asarray(img.resize((mw, mh), Image.BICUBIC), dtype=np.float32) / 255.0
    x = (x - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)
    x = x.transpose(2, 0, 1)[None].astype(np.float32)
    d = sess.run(None, {'pixel_values': x})[0][0]
    lo, hi = np.percentile(d, 2), np.percentile(d, 98)
    return np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1).astype(np.float32)


def _read_png16(path):
    a = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)   # unicode-safe on Windows
    return None if a is None else a.astype(np.float32) / 65535.0


def _write_png(path, arr01):
    ok, buf = cv2.imencode('.png', (np.clip(arr01, 0, 1) * 65535).astype(np.uint16))
    if ok:
        buf.tofile(path)


def depth_map(img):
    """Depth for a PIL RGB image (float32, image size, 0 = far, 1 = near). Cached on disk by picture content."""
    key = hashlib.sha1(img.tobytes() + str(img.size).encode()).hexdigest()[:20]
    path = os.path.join(CACHE_DIR, key + '.png')
    d = _read_png16(path) if os.path.exists(path) else None
    if d is None:
        sess = _session()
        if sess is not None:
            d = _model_depth(sess, img)
            os.makedirs(CACHE_DIR, exist_ok=True)
            _write_png(path, d)
        else:
            d = _fallback_depth(256, max(1, int(256 * img.width / img.height)))
    return cv2.resize(d, img.size, interpolation=cv2.INTER_CUBIC)


# ---------------- camera ----------------
def _cover_np(a, w, h, interp, ay=0.5):
    """Resize + crop to fill w x h. ay = where to crop vertically (0 top .. 1 bottom)."""
    ih, iw = a.shape[:2]
    s = max(w / iw, h / ih)
    rw, rh = max(w, round(iw * s)), max(h, round(ih * s))
    r = cv2.resize(a, (rw, rh), interpolation=interp)
    x, y = (rw - w) // 2, int((rh - h) * ay)
    return r[y:y + h, x:x + w]


def _crop_anchor(depth, w, h):
    """Tall picture in a wide box: crop so the top of the nearest subject (usually a head) sits near the top."""
    dh, dw = depth.shape
    if dh / dw <= h / w * 1.02:
        return 0.5                                           # nothing to crop vertically
    thr, lo = _split(depth)
    n, _, stats, _ = cv2.connectedComponentsWithStats((depth > lo).astype(np.uint8))
    if n < 2:
        return TOP_BIAS
    main = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))  # the biggest near region = the main subject
    rh = dh * w / dw                                         # picture height once its width fills the box
    excess = rh - h
    top = stats[main, cv2.CC_STAT_TOP] / dh * rh - 0.06 * h  # a little headroom above the subject
    return float(np.clip(top / excess, 0, 1))


def _split(dep):
    """Depth thresholds: thr = foreground/background split (Otsu), lo = a looser one that also catches hair etc."""
    thr = cv2.threshold((dep * 255).astype(np.uint8), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0] / 255.0
    far = dep[dep <= thr]
    lo = (thr + float(far.mean())) / 2 if far.size else thr
    return thr, lo


def _guided(I, p, r, eps=1e-3):
    """Guided filter (He et al.): makes the soft mask p follow the real edges of the grey image I."""
    m = lambda x: cv2.boxFilter(x, -1, (r, r))
    mI, mp = m(I), m(p)
    a = (m(I * p) - mI * mp) / (m(I * I) - mI * mI + eps)
    b = mp - a * mI
    return m(a) * I + m(b)


def _smooth(e):
    e = min(1.0, max(0.0, e))
    return e * e * (3 - 2 * e)


def _fill(values, known, sigma):
    """Fill the unknown pixels with a smooth average of the nearest known ones (normalised blur, growing radius)."""
    k = known.astype(np.float32)
    out = values.copy()
    todo = ~known
    for s in (sigma, sigma * 4, sigma * 16):
        if not todo.any():
            break
        num = cv2.GaussianBlur(values * k, (0, 0), s)
        den = cv2.GaussianBlur(k, (0, 0), s)
        ok = todo & (den > 0.02)
        out[ok] = num[ok] / den[ok]
        todo &= ~ok
    if todo.any():
        out[todo] = float(values[known].mean()) if known.any() else 0.5
    return out


class _Layer:
    """One picture prepared for one on-screen size.

    The depth map splits the picture into a foreground layer (characters, objects) and a background layer. The
    background behind the foreground is filled in (inpainted), and each layer moves with its own smooth depth, so
    near objects stay solid instead of smearing, and moving them reveals background instead of a hole.
    """

    def __init__(self, img, depth, w, h):
        W2, H2 = int(math.ceil(w * MARGIN)), int(math.ceil(h * MARGIN))
        big = img.width * img.height > W2 * H2
        ay = _crop_anchor(depth, W2, H2)
        src = np.ascontiguousarray(_cover_np(np.asarray(img), W2, H2, cv2.INTER_AREA if big else cv2.INTER_CUBIC, ay))
        dep = _cover_np(depth, W2, H2, cv2.INTER_LINEAR, ay).astype(np.float32)
        S = min(W2, H2)
        ox, oy = (W2 - w) // 2, (H2 - h) // 2
        focus = float(np.median(dep[oy:oy + h, ox:ox + w]))

        # foreground = the whole subject: everything nearer than a loose split of the depth
        thr, lo = _split(dep)
        cut = lo
        fg = dep > cut
        area = fg.mean()
        self.layered = 0.02 < area < 0.85 and (dep[fg].mean() - dep[~fg].mean()) > 0.2
        if self.layered:
            # subject mask from depth, then snapped to the picture's real edges (depth maps are a bit blurry)
            a = np.clip((dep - cut) / 0.03 + 0.5, 0, 1).astype(np.float32)
            gray = cv2.cvtColor(src, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
            g = _guided(gray, a, max(3, int(S * 0.02)))
            core = cv2.erode(a, np.ones((3, 3), np.uint8))       # inside of the subject always stays fully solid
            band = cv2.dilate(a, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, int(S * 0.012) | 1),) * 2))
            g = np.minimum(np.clip((g - 0.5) * 1.6 + 0.5, 0, 1), band)   # snapping may only move the edge a little
            self.alpha = np.maximum(g, core).astype(np.float32)
            # background: paint over the subject (at half size, it's mostly hidden behind the subject anyway).
            # The fill is computed with a generous mask (so hair/edge colours don't leak into it) but only used
            # where the subject really covers the background; everywhere else the background keeps its real pixels.
            ell = lambda r: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, int(S * r) | 1),) * 2)
            hole = cv2.dilate((fg | (self.alpha > 0.03)).astype(np.uint8), ell(0.03))
            use = cv2.dilate(self.alpha, ell(0.006))[..., None]     # how much the subject covers each pixel
            hs = cv2.resize(hole, (W2 // 2, H2 // 2), interpolation=cv2.INTER_NEAREST)
            small = cv2.inpaint(cv2.resize(src, (W2 // 2, H2 // 2), interpolation=cv2.INTER_AREA), hs, 5, cv2.INPAINT_TELEA)
            big_fill = cv2.resize(small, (W2, H2), interpolation=cv2.INTER_CUBIC)
            self.bg = (src * (1 - use) + big_fill * use).astype(np.uint8)
            self.fg = src
            bgd = _fill(dep, hole == 0, S * 0.03)
            fgd = _fill(dep, fg, S * 0.03)
            self.Rbg = cv2.GaussianBlur(bgd, (0, 0), S * 0.02)[oy:oy + h, ox:ox + w] - focus
            # very smooth depth inside the subject: it moves almost like one solid cut-out, so faces never squeeze
            self.Rfg = cv2.GaussianBlur(fgd, (0, 0), S * FG_SMOOTH)[oy:oy + h, ox:ox + w] - focus
        else:
            self.bg = src
            self.Rbg = cv2.GaussianBlur(dep, (0, 0), S * 0.02)[oy:oy + h, ox:ox + w] - focus
        self.u, self.v = np.meshgrid(np.arange(w, dtype=np.float32) - w / 2 + 0.5,
                                     np.arange(h, dtype=np.float32) - h / 2 + 0.5)
        self.cx, self.cy = W2 / 2 - 0.5, H2 / 2 - 0.5
        self.w, self.h = w, h

    def _maps(self, R, z, dz, tx, ty):
        scale = z * (1.0 + dz * R)
        return self.cx + self.u / scale - tx * R, self.cy + self.v / scale - ty * R

    def render(self, p, move, strength=1.0):
        e = _smooth(p)
        q = 2 * e - 1
        A = 0.04 * self.w * strength          # how far near and far layers slide apart (pixels)
        tx = ty = 0.0
        z, dz = 1.0, 0.0
        if move == 'push':
            z, dz, ty = 1.0 + 0.05 * e, 0.16 * e, -0.15 * A * q
        elif move == 'pull':
            z, dz, ty = 1.05 - 0.05 * e, 0.16 * (1 - e), 0.15 * A * q
        elif move == 'pan_right':
            tx, z, dz = A * q, 1.03 + 0.02 * e, 0.04
        elif move == 'pan_left':
            tx, z, dz = -A * q, 1.03 + 0.02 * e, 0.04
        elif move == 'rise':
            ty, z, dz = 0.75 * A * q, 1.03 + 0.02 * e, 0.05
        elif move == 'orbit':
            a = math.pi * (e - 0.5)
            tx, ty, z, dz = A * math.sin(a), 0.5 * A * (math.cos(a) - 0.8), 1.03 + 0.03 * e, 0.08 * e
        dz *= strength
        sx, sy = self._maps(self.Rbg, z, dz, tx, ty)
        out = cv2.remap(self.bg, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        self.last_alpha = None
        if self.layered:
            fx, fy = self._maps(self.Rfg, z, dz, tx, ty)
            fgc = cv2.remap(self.fg, fx, fy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            a = cv2.remap(self.alpha, fx, fy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            self.last_alpha = a                      # where the subject is in this frame (used for the aura effect)
            a = a[..., None]
            out = (fgc * a + out * (1 - a)).astype(np.uint8)
        return Image.fromarray(out)


class Parallax:
    """Per-video helper used by the templates.

    pic = PX.frame(key, img, w, h, s, dur, scene.get('motion'))
    Returns a w x h PIL image, or None when this picture should keep the template's normal flat zoom.
    """

    def __init__(self, cfg):
        self.mode = str(cfg.get('motion', 'zoom')).strip().lower()
        self.strength = float(cfg.get('parallax_strength', 1.0))
        self._depth = {}
        self._layers = {}
        self._warned = set()
        self.last_alpha = None        # subject mask of the last frame() picture, or None

    def move_for(self, key, move=None):
        m = str(move if move else self.mode).strip().lower()
        if m in FLAT:
            return None
        if m == 'none':
            return 'none'
        if m not in MOVES:
            if m not in AUTO and m not in self._warned:
                self._warned.add(m)
                print(f"  (unknown motion '{m}', using auto. Options: {', '.join(MOVES)}, parallax, zoom, none)")
            n = key if isinstance(key, int) else int(hashlib.md5(str(key).encode()).hexdigest(), 16)
            m = MOVES[n % len(MOVES)]
        return m

    def warm(self, imgs, moves=None):
        """Work out depth for every picture that will move, before rendering starts (shows progress)."""
        todo = [k for k in imgs if self.move_for(k, (moves or {}).get(k)) not in (None, 'none')]
        for n, k in enumerate(todo):
            print(f'  depth maps {n + 1}/{len(todo)}', end='\r', flush=True)
            self._get_depth(k, imgs[k])
        if todo:
            print(f'  depth maps {len(todo)}/{len(todo)} done')

    def _get_depth(self, key, img):
        if key not in self._depth:
            self._depth[key] = depth_map(img)
        return self._depth[key]

    def frame(self, key, img, w, h, s, dur, move=None):
        m = self.move_for(key, move)
        self.last_alpha = None
        if m is None:
            return None
        lk = (key, w, h)
        if lk not in self._layers:
            self._layers[lk] = _Layer(img, self._get_depth(key, img) if m != 'none' else
                                      np.zeros((img.height, img.width), np.float32), w, h)
        L = self._layers[lk]
        pic = L.render(0.0, 'none') if m == 'none' else L.render(s / max(dur, 0.1), m, self.strength)
        self.last_alpha = L.last_alpha
        return pic


# ---------------- quick test from the command line ----------------
def _main():
    import argparse
    ap = argparse.ArgumentParser(description='Preview the 2.5D parallax moves on one picture.')
    ap.add_argument('image')
    ap.add_argument('--move', default='all', help=f"one of {', '.join(MOVES)} or all")
    ap.add_argument('--size', default='1280x720', help='WIDTHxHEIGHT, e.g. 720x1280 for Shorts')
    ap.add_argument('--seconds', type=float, default=3.0, help='length of each move')
    ap.add_argument('--strength', type=float, default=1.0)
    ap.add_argument('--out', help='output .mp4 (default: output/<name>_parallax.mp4)')
    a = ap.parse_args()

    w, h = (int(v) for v in a.size.lower().split('x'))
    img = Image.open(a.image).convert('RGB')
    name = os.path.splitext(os.path.basename(a.image))[0]
    out_dir = os.path.join(ROOT, 'output')
    os.makedirs(out_dir, exist_ok=True)
    out = a.out or os.path.join(out_dir, f'{name}_parallax.mp4')

    d = depth_map(img)
    dpath = os.path.join(out_dir, f'{name}_depth.png')
    Image.fromarray((d * 255).astype(np.uint8)).save(dpath)
    print('  depth map (white = near):', dpath)

    moves = MOVES if a.move == 'all' else [a.move]
    layer = _Layer(img, d, w, h)
    fps, n = 30, int(a.seconds * 30)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', str(fps), '-i', '-',
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for m in moves:
        print('  move:', m)
        for f in range(n):
            p.stdin.write(layer.render(f / (n - 1), m, a.strength).tobytes())
    p.stdin.close()
    p.wait()
    print('  preview:', out)


if __name__ == '__main__':
    _main()
