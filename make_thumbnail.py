"""Make (or remake) just the YouTube thumbnail for a project, without rendering the video.

    python make_thumbnail.py projects/naruto_story.json
Settings: see the "thumbnail" section in studio/thumbnail.py.
"""
import json
import os
import sys

from studio import anime_images, forge, thumbnail
from studio.common import ROOT

if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    proj = os.path.abspath(sys.argv[1])
    cfg = json.load(open(proj, encoding='utf-8'))
    name = os.path.splitext(os.path.basename(proj))[0]
    anime_images.fill_project(cfg)
    forge.make_images(cfg, os.path.dirname(proj), name)
    out = os.path.join(ROOT, 'output', os.path.splitext(cfg.get('output', name + '.mp4'))[0] + '_thumb.jpg')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    thumbnail.make(cfg, os.path.dirname(proj), out)
    thumbnail.make(cfg, os.path.dirname(proj), out.replace('_thumb.jpg', '_thumb_9x16.jpg'), vertical=True)
