"""OPTIONAL: draft a new project file with a free local AI (Ollama), then edit it and run make_video.py.

    python draft_script.py quiz "One Piece" projects/one_piece_quiz.json
    python draft_script.py ranking "Demon Slayer ke 8 sabse strong Hashira" projects/hashira.json
    python draft_script.py clues "One Piece characters" projects/op_guess.json
    python draft_script.py thisorthat "Anime food vs Indian food" projects/food_tot.json
    python draft_script.py story "Goku ki poori kahani" projects/goku_story.json

Needs Ollama (https://ollama.com) running with a model, e.g.:  ollama pull qwen2.5:7b
ALWAYS check the facts in the result before making the video - local AIs often get anime details wrong.
"""
import argparse
import json
import os

import requests

GUIDE = {
    'quiz': ("10 hard fan-level multiple-choice questions about the topic. Keep every field of the example. "
             "On-screen text (q, options, react, screens) in Hinglish (Hindi written in English letters). "
             "Voice lines (voice.intro/half/outro, voice_q, voice_a) in Hindi Devanagari, short sentences, "
             "names written in Devanagari. 'answer' is the 0-based index of the right option. Levels go easy to hard."),
    'ranking': ("A ranked countdown (highest number first, ending at #1) about the topic. Keep every field of the example. "
                "On-screen text in Hinglish; voice lines in Hindi Devanagari, two short sentences each. "
                "mood is 0 (sad/bad) to 1 (happy/best). face is one of: neutral, smile, angry, surprised, sad, laugh, thinking. "
                "Set image to an empty string."),
    'clues': ("5 rounds. Each round: an answer (CAPS), 3 clues from hard to easy (clue 1 hardest), voice_clues reading each clue, "
              "voice_answer. Screen text in Hinglish, voice in Hindi Devanagari. Set image to an empty string."),
    'thisorthat': ("5 pairs of fun choices (a and b, each with a short label and one emoji), a question, voice_q asking it, "
                   "a pick ('a' or 'b') and voice_pick giving the creator's pick with a one-line reason. Screen text Hinglish, voice Hindi."),
    'story': ("6 to 12 scenes telling the story/explanation in order. Each scene: one-sentence caption (Hinglish) and voice (Hindi, same meaning), "
              "an emoji, optional 'chapter' title on some scenes, optional face. Facts must be correct. Set image to an empty string."),
    'timeline': ("6 to 10 events in time order. Each event: a short 'year' label (Hinglish, e.g. 'War 1' or '1000 saal pehle'), "
                 "optional 'badge' for wars/big moments (e.g. '1 WAR'), a short 'title', a one-sentence caption (Hinglish), "
                 "voice (Hindi, same meaning), an emoji, optional face. Facts must be correct. Set image to an empty string."),
    'explainer': ("4 to 7 steps that explain the science/logic behind an anime moment. Each step: 'label' (STEP 1...), caption (Hinglish), "
                  "voice (Hindi, same meaning), emoji, fx (ripple, sparks, speed, glow or empty), and where it helps ONE of: "
                  "card {title, value} in CAPS, counter {from, to, suffix, label}, or bars (2-4 items with label and value 0-100). "
                  "Optional face. Keep the science honest. Set image to an empty string."),
}
# picture prompts for your local Forge (see studio/forge.py); the AI writes them in English tag style
IMAGE_TEMPLATES = ('story', 'timeline', 'explainer', 'ranking', 'clues')
IMAGE_GUIDE = (" ALSO give every scene/event/step/item/round an 'image_prompt': an English, comma-separated description of ONE "
               "picture for that moment, in anime image-generator tag style (who, what they do, place, time of day, mood, "
               "camera, e.g. 'young ninja, standing on a rooftop, full moon, night, village below, mysterious, wide shot'). "
               "Describe looks (hair, eyes, clothes) instead of character names. No text or logos in the picture. "
               "For places/objects without people add 'no humans'.")

EXAMPLES = {'quiz': 'naruto_quiz.json', 'ranking': 'gta6_endings.json', 'clues': 'naruto_guess.json',
            'thisorthat': 'naruto_this_or_that.json', 'story': 'itachi_story.json',
            'timeline': 'naruto_timeline.json', 'explainer': 'rasengan_physics.json'}


def ask_ollama(prompt, model='qwen2.5:7b', url='http://127.0.0.1:11434', as_json=True):
    """One request to the local Ollama AI; returns parsed JSON (or text)."""
    body = {'model': model, 'prompt': prompt, 'stream': False}
    if as_json:
        body['format'] = 'json'
    r = requests.post(f'{url}/api/generate', json=body, timeout=1800)
    r.raise_for_status()
    out = r.json()['response']
    return json.loads(out) if as_json else out


def draft(template, topic, out, model='qwen2.5:7b', url='http://127.0.0.1:11434'):
    """Write a draft project file for `topic`; returns the path."""
    here = os.path.dirname(os.path.abspath(__file__))
    example = json.load(open(os.path.join(here, 'projects', EXAMPLES[template]), encoding='utf-8'))
    example.pop('voice_settings', None)
    guide = GUIDE[template]
    if template in IMAGE_TEMPLATES:
        guide += IMAGE_GUIDE
    prompt = (f"You write scripts for short Hindi YouTube videos.\nTopic: {topic}\n{guide}\n"
              f"Return ONLY JSON in exactly this structure (this example is about a different topic):\n"
              f"{json.dumps(example, ensure_ascii=False)}")
    data = ask_ollama(prompt, model, url)
    data['template'] = template
    base = json.load(open(os.path.join(here, 'projects', 'naruto_quiz.json'), encoding='utf-8'))
    for k in ('handle', 'voice_settings'):
        data.setdefault(k, base[k])
    if template in IMAGE_TEMPLATES:
        data.setdefault('motion', 'parallax')
    data['output'] = os.path.splitext(os.path.basename(out))[0] + '.mp4'
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    json.dump(data, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('template', choices=list(EXAMPLES))
    ap.add_argument('topic')
    ap.add_argument('out')
    ap.add_argument('--model', default='qwen2.5:7b')
    ap.add_argument('--ollama', default='http://127.0.0.1:11434')
    a = ap.parse_args()
    print(f'Asking {a.model} ... (can take a few minutes on CPU)')
    draft(a.template, a.topic, a.out, a.model, a.ollama)
    print(f'Saved draft: {a.out}\nCheck every fact and the Hindi lines, then run:  python make_video.py {a.out}')


if __name__ == '__main__':
    main()
