"""Make scene pictures with your local Forge (Stable Diffusion WebUI Forge Neo) and save them next to the project.

In a project file, give any scene / step / event / item / round / pair side an "image_prompt" instead of an "image":
    {"caption": "...", "voice": "...", "image_prompt": "{character}, standing in the rain at night, sad"}
    (optional per scene: "image_negative": "mask" to keep something OUT of that one picture)

Optional project settings (all have good defaults for MeinaMix on a 4 GB card):
    "forge": {
        "url": "http://127.0.0.1:7860",
        "character": "1boy, young indian man, short messy black hair, light beard, black overshirt, white t-shirt",
        "style": "masterpiece, best quality, anime style, detailed background, cinematic lighting",
        "negative": "(worst quality, low quality:1.4), bad anatomy, extra fingers, blurry, watermark, text",
        "size": "768x512",            # or "512x768"; per scene: "image_size"
        "steps": 25, "cfg": 7, "sampler": "DPM++ 2M", "scheduler": "Karras", "clip_skip": 2,
        "seed": 1000,                 # per scene: "image_seed"; same seed + prompt = same picture
        "reference": "hero.png",      # a picture of your main character: all scenes follow its look (per scene:
                                      # "image_reference": "other.png" or false; strength: "reference_weight": 0.6)
        "upscale": 2                  # sharper pictures (Real-ESRGAN anime upscaler in Forge); per scene: "image_upscale"
    }
"{character}" inside a prompt is replaced by the "character" text, so your hero looks the same in every scene.

Pictures are saved in projects/<name>_images/. A picture is only made once: change its prompt (or delete the file)
to get a new one. An "image" you set yourself always wins over "image_prompt".
"""
import base64
import hashlib
import json
import os
import re
import time

import requests

DEFAULTS = {
    'url': 'http://127.0.0.1:7860',
    'character': '',
    'style': 'masterpiece, best quality, anime style, detailed background, cinematic lighting',
    'negative': '(worst quality, low quality:1.4), bad anatomy, bad hands, extra fingers, blurry, watermark, text, signature',
    'size': '768x512',
    'steps': 25,
    'cfg': 7,
    'sampler': 'DPM++ 2M',
    'scheduler': 'Karras',
    'clip_skip': 2,
    'seed': 1000,
    'model': '',
    'reference': '',                    # picture of your character: every scene follows its look (IP-Adapter)
    'reference_weight': 0.6,            # 0.3 = loose, 0.8 = strong (too strong copies the whole picture)
    'upscale': 1,                       # 2 = sharpen every picture 2x with Real-ESRGAN (adds ~5-10 s each)
    'upscaler': 'RealESRGAN_x4plus_anime_6B',   # model file in forge-neo/models/ESRGAN
}


def _wanted(node, path='', out=None):
    """Every dict in the project that has an image_prompt and no image of its own, with a readable name."""
    if out is None:
        out = []
    if isinstance(node, dict):
        for k in [k for k in node if k.endswith('image_prompt')]:      # image_prompt -> image, answer_image_prompt -> answer_image
            dst = k[:-len('_prompt')]
            if node.get(k) and not node.get(dst):
                out.append(((path or 'item') + ('' if k == 'image_prompt' else '_' + k[:-len('_image_prompt')]), node, k, dst))
        for k, v in node.items():
            _wanted(v, f'{path}.{k}' if path else k, out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _wanted(v, f'{path}{i + 1:02d}', out)
    return out


def _slug(s):
    return re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')[:40] or 'img'


def make_images(cfg, project_dir, name, dry=False):
    """Fill in "image" for every item that has an "image_prompt". Returns how many pictures are in use.
    dry=True: make nothing, just return how many pictures are still missing (used by build_all.py)."""
    todo = _wanted({k: v for k, v in cfg.items() if k not in ('voice_settings', 'forge')})
    if not todo:
        return 0
    s = {**DEFAULTS, **cfg.get('forge', {})}
    out_dir = os.path.join(project_dir, f'{name}_images')
    os.makedirs(out_dir, exist_ok=True)

    jobs = []
    for label, node, src_key, dst_key in todo:
        w, h = (int(v) for v in str(node.get('image_size', s['size'])).lower().split('x'))
        prompt = node[src_key].replace('{character}', s['character']).strip(' ,')
        prompt = ', '.join(p for p in (s['style'], prompt) if p)
        seed = int(node.get('image_seed', s['seed']))
        negative = ', '.join(p for p in (s['negative'], node.get('image_negative', '')) if p)
        payload = {
            'prompt': prompt, 'negative_prompt': negative, 'width': w, 'height': h, 'seed': seed,
            'steps': int(s['steps']), 'cfg_scale': float(s['cfg']), 'sampler_name': s['sampler'], 'scheduler': s['scheduler'],
            'override_settings': {'CLIP_stop_at_last_layers': int(s['clip_skip']),
                                  **({'sd_model_checkpoint': s['model']} if s['model'] else {})},
            'override_settings_restore_afterwards': False,
        }
        ref = node.get('image_reference', s['reference'])
        if ref:
            refp = ref if os.path.isabs(ref) else os.path.join(project_dir, ref)
            if os.path.exists(refp):
                payload['alwayson_scripts'] = {'ControlNet': {'args': [{
                    'enabled': True, 'module': 'CLIP-ViT-H (IPAdapter)', 'model': '{ipadapter}',
                    'weight': float(node.get('image_reference_weight', s['reference_weight'])),
                    'image': base64.b64encode(open(refp, 'rb').read()).decode(), 'resize_mode': 'Crop and Resize',
                    'control_mode': 'Balanced', 'pixel_perfect': True}]}}
            else:
                print(f'  (reference picture not found: {refp})')
        up = float(node.get('image_upscale', s['upscale']) or 1)
        key = hashlib.sha1((json.dumps(payload, sort_keys=True) + (f'up{up}' if up > 1 else '')).encode()).hexdigest()[:8]
        path = os.path.join(out_dir, f'{_slug(label)}_{key}.png')
        jobs.append((label, node, payload, path, up, dst_key))

    missing = [j for j in jobs if not os.path.exists(j[3])]
    if dry:
        return len(missing)
    if missing:
        try:
            requests.get(s['url'] + '/sdapi/v1/sd-models', timeout=10).raise_for_status()
        except Exception:
            print(f"  Forge is not running at {s['url']}, so {len(missing)} picture(s) can't be made now.\n"
                  f"  Start it with D:\\Learning\\YT\\forge-neo\\webui-user.bat (wait for 'Running on local URL'),\n"
                  f"  then run again. For now those scenes use their emoji.")
            missing = []
            jobs = [j for j in jobs if os.path.exists(j[3])]
        ipa = None
        for n, (label, node, payload, path, up, dst_key) in enumerate(missing):
            if 'alwayson_scripts' in payload:                 # fill in the IP-Adapter model name Forge knows
                if ipa is None:
                    names = requests.get(s['url'] + '/controlnet/model_list', timeout=30).json().get('model_list', [])
                    ipa = next((m for m in names if 'ip-adapter' in m.lower() and 'sd15' in m.lower()), '')
                    if not ipa:
                        print('  (no IP-Adapter model in forge-neo/models/ControlNet: reference ignored)')
                if ipa:
                    payload['alwayson_scripts']['ControlNet']['args'][0]['model'] = ipa
                else:
                    payload.pop('alwayson_scripts')
            print(f'  picture {n + 1}/{len(missing)}: {label} ...', end=' ', flush=True)
            t = time.time()
            r = requests.post(s['url'] + '/sdapi/v1/txt2img', json=payload, timeout=1800)
            r.raise_for_status()
            b64 = r.json()['images'][0]
            if up > 1:                       # sharpen with Forge's built-in anime upscaler (Real-ESRGAN)
                r = requests.post(s['url'] + '/sdapi/v1/extra-single-image', timeout=1800,
                                  json={'image': b64, 'upscaling_resize': up, 'upscaler_1': s['upscaler']})
                r.raise_for_status()
                b64 = r.json()['image']
            with open(path, 'wb') as fh:
                fh.write(base64.b64decode(b64))
            print(f'{time.time() - t:.0f}s')
    for label, node, payload, path, up, dst_key in jobs:
        if os.path.exists(path):
            node[dst_key] = path
    if jobs:
        print(f'  {len(jobs)} AI picture(s) ready in {out_dir}')
    return len(jobs)
