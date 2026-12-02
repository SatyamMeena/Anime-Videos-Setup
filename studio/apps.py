"""Start / stop Forge and the Chatterbox voice app for build_all.py (they can't run together on a 4 GB card).

Paths live in studio_config.json next to make_video.py (created with defaults on first use).
"""
import json
import os
import subprocess
import time

import requests

from .common import ROOT

CONFIG = os.path.join(ROOT, 'studio_config.json')
DEFAULTS = {
    'forge_dir': os.path.join(os.path.dirname(ROOT), 'forge-neo'),           # Forge Neo next to this folder
    'forge_args': '--uv-local-cache --api',
    'voice_app': os.path.join(ROOT, 'voice_app', 'voice_ui.py'),            # the Chatterbox voice app (included)
    'voice_python': 'python',
    'url': 'http://127.0.0.1:7860',
    'start_timeout_min': 20,
    'deliver_dir': '',                  # optional: copy finished files here, sorted into videos/subtitles/...
    'tvdb_apikey': '',                  # optional: TheTVDB API key for episode screenshots
    'tvdb_pin': '',
}


def config():
    if not os.path.exists(CONFIG):
        json.dump(DEFAULTS, open(CONFIG, 'w', encoding='utf-8'), indent=1)
    cfg = {**DEFAULTS, **json.load(open(CONFIG, encoding='utf-8'))}
    for k in ('forge_dir', 'voice_app', 'deliver_dir'):       # relative paths are relative to this folder
        if cfg.get(k) and not os.path.isabs(cfg[k]):
            cfg[k] = os.path.normpath(os.path.join(ROOT, cfg[k]))
    return cfg


def what_is_running(url):
    """'forge', 'voice', 'other' or None for whatever answers on the shared port."""
    try:
        requests.get(url, timeout=3)
    except requests.RequestException:
        return None
    try:
        if requests.get(url + '/sdapi/v1/sd-models', timeout=5).ok:
            return 'forge'
    except requests.RequestException:
        pass
    try:
        info = requests.get(url + '/gradio_api/info', timeout=5)
        if info.ok and 'generate' in info.text:
            return 'voice'
    except requests.RequestException:
        pass
    return 'other'


class App:
    """with App('forge'): ...   starts the app if needed, waits until it answers, stops it afterwards (if we started it)."""

    def __init__(self, kind, log_dir):
        self.kind, self.cfg, self.proc = kind, config(), None
        self.log = os.path.join(log_dir, f'{kind}.log')

    def __enter__(self):
        url = self.cfg['url']
        running = what_is_running(url)
        if running == self.kind:
            print(f'  {self.kind} is already running')
            return self
        if running:
            raise SystemExit(f'Something else ({running}) is using {url}. Close it and run again.')
        env = dict(os.environ, PYTHONUNBUFFERED='1', UV_HTTP_TIMEOUT='600', UV_HTTP_RETRIES='10')
        logf = open(self.log, 'w', encoding='utf-8', errors='replace')
        if self.kind == 'forge':
            d = self.cfg['forge_dir']
            env['COMMANDLINE_ARGS'] = self.cfg['forge_args']
            cmd, cwd = [os.path.join(d, 'venv', 'Scripts', 'python.exe'), 'launch.py'], d
        else:
            app = self.cfg['voice_app']
            cmd, cwd = [self.cfg['voice_python'], app], os.path.dirname(app)
        print(f'  starting {self.kind} (log: {self.log})...')
        self.proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=logf, stderr=subprocess.STDOUT,
                                     creationflags=getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
        t0 = time.time()
        while time.time() - t0 < self.cfg['start_timeout_min'] * 60:
            if self.proc.poll() is not None:
                raise SystemExit(f'{self.kind} stopped while starting; see {self.log}')
            if what_is_running(url) == self.kind:
                print(f'  {self.kind} ready after {time.time() - t0:.0f}s')
                return self
            time.sleep(5)
        self.stop()
        raise SystemExit(f'{self.kind} did not start within {self.cfg["start_timeout_min"]} min; see {self.log}')

    def stop(self):
        if self.proc and self.proc.poll() is None:
            subprocess.run(['taskkill', '/PID', str(self.proc.pid), '/T', '/F'], capture_output=True)
            self.proc.wait(timeout=60)
            print(f'  stopped {self.kind}')
        self.proc = None

    def __exit__(self, *exc):
        self.stop()
        for _ in range(30):                       # wait until the port is free for the next app
            if what_is_running(self.cfg['url']) is None:
                break
            time.sleep(1)
