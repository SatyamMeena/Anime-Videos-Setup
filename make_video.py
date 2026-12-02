"""Make a video from a project file.

    python make_video.py projects/naruto_quiz.json
    python make_video.py projects/gta6_endings.json --preview     (quick still images instead of the full video)
    python make_video.py projects/itachi_story.json --motion parallax   (2.5D camera moves on every picture)
    python make_video.py projects/itachi_story.json --images-only       (just make the AI pictures, to check them)

Steps: 1) AI pictures for every "image_prompt" via local Forge (cached)  2) your voice via local Chatterbox (cached)
       3) clean audio  4) render MP4.
"""
import argparse
import json
import os
import sys

from studio import anime_images, audio, forge, publish, thumbnail, voice
from studio.common import FPS, ROOT
from studio.templates import clues, explainer, quiz, ranking, story, thisorthat, timeline

TEMPLATES = {'quiz': quiz, 'ranking': ranking, 'clues': clues, 'thisorthat': thisorthat, 'story': story,
             'timeline': timeline, 'explainer': explainer}


def main():
    ap = argparse.ArgumentParser(description='Make a video from a project JSON file.')
    ap.add_argument('project')
    ap.add_argument('--preview', action='store_true', help='save a few still frames (needs the voice to exist)')
    ap.add_argument('--out', help='output .mp4 path')
    ap.add_argument('--both', action='store_true', help='render a vertical (Shorts) AND a horizontal (YouTube) version')
    ap.add_argument('--teaser', action='store_true', help='also cut a ~20 s teaser Short with an end card')
    ap.add_argument('--check-voice', action='store_true', help='listen back to every voice line; re-record unclear ones')
    ap.add_argument('--images-only', action='store_true', help='only make the AI pictures (image_prompt) and stop')
    ap.add_argument('--motion', help='picture motion for the whole video: parallax (2.5D camera moves) or zoom (flat)')
    args = ap.parse_args()

    proj_path = os.path.abspath(args.project)
    proj_dir = os.path.dirname(proj_path)
    cfg = json.load(open(proj_path, encoding='utf-8'))
    name = os.path.splitext(os.path.basename(proj_path))[0]
    if args.motion:
        cfg['motion'] = args.motion
    audio.set_music(cfg.get('music'), name)
    tpl = TEMPLATES.get(cfg.get('template'))
    if not tpl:
        sys.exit(f"Unknown template '{cfg.get('template')}'. Use one of: {', '.join(TEMPLATES)}")

    vs = cfg.setdefault('voice_settings', {})
    ref = vs.get('reference', os.path.join('assets', 'voice', 'satyam_hi_1.wav'))
    vs['reference'] = ref if os.path.isabs(ref) else os.path.join(ROOT, ref)

    voice_dir = os.path.join(proj_dir, f'{name}_voice')
    out_dir = os.path.join(ROOT, 'output')
    os.makedirs(out_dir, exist_ok=True)
    work_dir = os.path.join(out_dir, '_work', name)      # own temp folder per video, so videos never share audio
    os.makedirs(work_dir, exist_ok=True)
    out = args.out or os.path.join(out_dir, cfg.get('output', f'{name}.mp4'))

    print('[1/4] Pictures')
    anime_images.fill_project(cfg)
    forge.make_images(cfg, proj_dir, name)
    if args.images_only:
        return

    print(f'[2/4] Voice -> {voice_dir}')
    paths = voice.make_voice(tpl.voice_lines(cfg), voice_dir, cfg)
    if args.check_voice:
        voice.check_project(tpl.voice_lines(cfg), voice_dir, cfg)

    print('[3/4] Cleaning audio and building timeline')
    if args.preview:
        def capture(out_path, n, frame_fn, wav, progress=True, size=None):
            pass
        saved = tpl.write_video
        tpl.write_video = capture
        frame_fn, segs = tpl.render(cfg, paths, out, work_dir, project_dir=proj_dir)
        tpl.write_video = saved
        kinds = []
        for sg in segs:
            if sg['kind'] not in [k for k, _ in kinds]:
                kinds.append((sg['kind'], sg))
        for kind, sg in kinds:
            f = int((sg['st'] + (sg['en'] - sg['st']) * 0.85) * FPS)
            p = os.path.join(out_dir, f'{name}_preview_{kind}.png')
            frame_fn(f).save(p)
            print('  saved', p)
        return

    renders = [(cfg.get('orientation', 'vertical'), out)]
    if args.both:
        base, ext = os.path.splitext(out)
        renders = [('vertical', base + '_shorts' + ext), ('horizontal', base + '_long' + ext)]
    for orient, o in renders:
        c = dict(cfg, orientation=orient)
        print(f'[4/4] Rendering ({orient}) -> {o}')
        _, segs = tpl.render(c, paths, o, work_dir, project_dir=proj_dir)
        publish.write_pack(c, segs, o)
        if args.teaser and orient == 'vertical':
            publish.make_teaser(o, segs, c, os.path.splitext(o)[0] + '_teaser.mp4')
    thumbnail.make(cfg, proj_dir, os.path.splitext(out)[0] + '_thumb.jpg')
    if any(o == 'vertical' for o, _ in renders):
        thumbnail.make(cfg, proj_dir, os.path.splitext(out)[0] + '_thumb_9x16.jpg', vertical=True)
    print(f'Done! {", ".join(o for _, o in renders)}')


if __name__ == '__main__':
    main()
