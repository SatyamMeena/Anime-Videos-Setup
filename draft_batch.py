"""Script queue: draft several video projects on one theme with the local AI (Ollama), ready to fact-check and batch-build.

    python draft_batch.py story "Naruto ke sabse dukhi characters" --count 5
    python draft_batch.py explainer "Anime powers ki science" --count 4
    -> projects/queue/<topic>.json  + projects/queue/CHECKLIST.txt
Then check every fact (local AIs make mistakes!), and build them all overnight:
    build_all.bat projects\\queue\\*.json
"""
import argparse
import os
import re

from draft_script import EXAMPLES, ask_ollama, draft

HERE = os.path.dirname(os.path.abspath(__file__))


def topics_for(template, theme, count, model):
    prompt = (f"Suggest {count} different, specific topics for short Hindi YouTube videos (format: {template}) "
              f"on the theme: {theme}. Each topic is one short line in Hinglish (Hindi written in English letters), "
              f"exciting for anime fans, and must be about real facts from the show. "
              f'Return ONLY JSON: {{"topics": ["...", "..."]}}')
    res = ask_ollama(prompt, model)
    return [t for t in res.get('topics', []) if isinstance(t, str)][:count]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('template', choices=list(EXAMPLES))
    ap.add_argument('theme')
    ap.add_argument('--count', type=int, default=5)
    ap.add_argument('--model', default='qwen2.5:7b')
    a = ap.parse_args()
    qdir = os.path.join(HERE, 'projects', 'queue')
    os.makedirs(qdir, exist_ok=True)
    print(f'Asking {a.model} for {a.count} topics...')
    topics = topics_for(a.template, a.theme, a.count, a.model)
    made = []
    for n, topic in enumerate(topics, 1):
        slug = re.sub(r'[^a-z0-9]+', '_', topic.lower()).strip('_')[:40] or f'video_{n}'
        out = os.path.join(qdir, f'{slug}.json')
        print(f'  [{n}/{len(topics)}] {topic}')
        try:
            draft(a.template, topic, out, a.model)
            made.append((topic, out))
        except Exception as e:
            print(f'    failed: {e}')
    with open(os.path.join(qdir, 'CHECKLIST.txt'), 'a', encoding='utf-8') as fh:
        for topic, out in made:
            fh.write(f'[ ] {os.path.basename(out)}  -  {topic}\n'
                     f'    check: facts, names, Hindi voice lines, image prompts (describe looks, not names)\n')
    print(f'\n{len(made)} draft(s) in {qdir}. Check them (CHECKLIST.txt), then:  build_all.bat projects\\queue\\*.json')


if __name__ == '__main__':
    main()
