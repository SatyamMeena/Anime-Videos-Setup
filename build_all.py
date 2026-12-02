"""One-click (overnight) build: pictures, voice, video, subtitles, thumbnail and upload pack for one or many projects.

    python build_all.py projects/naruto_story.json projects/rasengan_physics_v2.json
    python build_all.py projects/queue/*.json
    python build_all.py projects/x.json --both --teaser     (also a horizontal version and a teaser Short)
    (or drag project files onto build_all.bat)

It starts Forge only if some picture is missing, makes ALL pictures, closes Forge; then starts the voice app only if
some voice line is missing, records ALL voices (with the automatic Whisper check), closes it; then renders every video.
One failing project never stops the others; a summary is printed (and saved to output/_logs/build_summary.txt).
"""
import glob
import json
import os
import subprocess
import sys
import time

from studio import apps, forge, voice
from studio.common import ROOT
from make_video import TEMPLATES


def load(path):
    cfg = json.load(open(path, encoding='utf-8'))
    name = os.path.splitext(os.path.basename(path))[0]
    return cfg, name, os.path.dirname(os.path.abspath(path))


SORT = {'.mp4': 'videos', '.srt': 'subtitles', '.jpg': 'thumbnails', '.txt': 'upload_text'}


def deliver(project_file):
    """Copy the finished video, subtitles, thumbnails and upload text into deliver_dir/<videos|subtitles|...>."""
    import shutil
    dest = apps.config().get('deliver_dir')
    if not dest:
        return
    cfg, name, _ = load(project_file)
    stem = os.path.splitext(cfg.get('output', name + '.mp4'))[0]
    for f in glob.glob(os.path.join(ROOT, 'output', glob.escape(stem) + '*')):
        sub = SORT.get(os.path.splitext(f)[1].lower())
        rest = os.path.basename(f)[len(stem):]
        if sub and (rest == '' or rest[0] in '._'):            # this video's files only (not naruto_quiz_2 for naruto_quiz)
            os.makedirs(os.path.join(dest, sub), exist_ok=True)
            shutil.copy2(f, os.path.join(dest, sub, os.path.basename(f)))
    print(f'    delivered to {dest}')


def main():
    flags = [a for a in sys.argv[1:] if a in ('--both', '--teaser')]      # passed on to make_video.py
    files = []
    for a in (x for x in sys.argv[1:] if not x.startswith('--')):
        files += sorted(glob.glob(a)) or [a]
    files = [f for f in files if f.endswith('.json') and os.path.exists(f)]
    if not files:
        sys.exit(__doc__)
    log_dir = os.path.join(ROOT, 'output', '_logs')
    os.makedirs(log_dir, exist_ok=True)
    t_all = time.time()
    status = {f: 'ok' for f in files}

    print(f'[1/3] Pictures for {len(files)} project(s)')
    need = {}
    for f in files:
        cfg, name, pdir = load(f)
        n = forge.make_images(cfg, pdir, name, dry=True)
        if n:
            need[f] = n
    if need:
        print(f'  {sum(need.values())} picture(s) to make')
        with apps.App('forge', log_dir):
            for f in need:
                cfg, name, pdir = load(f)
                print(f'  - {name}')
                try:
                    forge.make_images(cfg, pdir, name)
                except Exception as e:
                    status[f] = f'pictures failed: {e}'
    else:
        print('  all pictures already made')

    print('[2/3] Voice')
    need = []
    for f in files:
        cfg, name, pdir = load(f)
        tpl = TEMPLATES.get(cfg.get('template'))
        if tpl and voice.missing(tpl.voice_lines(cfg), os.path.join(pdir, f'{name}_voice')):
            need.append(f)
    if need:
        with apps.App('voice', log_dir):
            for f in need:
                cfg, name, pdir = load(f)
                tpl = TEMPLATES[cfg['template']]
                ref = cfg.setdefault('voice_settings', {}).get('reference', os.path.join('assets', 'voice', 'satyam_hi_1.wav'))
                cfg['voice_settings']['reference'] = ref if os.path.isabs(ref) else os.path.join(ROOT, ref)
                print(f'  - {name}')
                try:
                    voice.make_voice(tpl.voice_lines(cfg), os.path.join(pdir, f'{name}_voice'), cfg)
                except (Exception, SystemExit) as e:
                    status[f] = f'voice failed: {e}'
    else:
        print('  all voice lines already recorded')

    print('[3/3] Videos')
    for f in files:
        if status[f] != 'ok':
            continue
        name = os.path.splitext(os.path.basename(f))[0]
        log = os.path.join(log_dir, f'{name}.log')
        print(f'  - {name} ...', end=' ', flush=True)
        t = time.time()
        with open(log, 'w', encoding='utf-8', errors='replace') as lf:
            r = subprocess.run([sys.executable, os.path.join(ROOT, 'make_video.py'), f] + flags, stdout=lf, stderr=subprocess.STDOUT,
                               env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        print(f'{time.time() - t:.0f}s' + ('' if r.returncode == 0 else '  FAILED'))
        if r.returncode:
            status[f] = f'render failed, see {log}'
        else:
            deliver(f)

    lines = [f'{"OK " if s == "ok" else "ERR"} {os.path.basename(f)}' + ('' if s == 'ok' else f'  ({s})') for f, s in status.items()]
    for f in files:
        vc = os.path.join(load(f)[2], f'{os.path.splitext(os.path.basename(f))[0]}_voice', 'voice_check.txt')
        if os.path.exists(vc) and 'LOW' in open(vc, encoding='utf-8').read():
            lines.append(f'    listen: {vc}')
    summary = '\n'.join(lines) + f'\nTotal time: {(time.time() - t_all) / 60:.1f} min'
    open(os.path.join(log_dir, 'build_summary.txt'), 'w', encoding='utf-8').write(summary + '\n')
    print('\nSummary\n' + summary)


if __name__ == '__main__':
    main()
