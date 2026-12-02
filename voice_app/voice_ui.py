# Simple local UI: paste text -> get it spoken in your cloned voice -> download.
# Run:  python voice_ui.py   (opens in your browser at http://127.0.0.1:7860)
#
# - One line of text  = one clip.
# - Several lines     = one clip per line (c00.wav, c01.wav, ...) zipped, plus all lines joined into one file.

import os
import time
import zipfile

import gradio as gr
import torch
import torchaudio as ta
from chatterbox.mtl_tts import ChatterboxMultilingualTTS, SUPPORTED_LANGUAGES

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_REF = os.path.join(HERE, "satyam_hi_1_voice.wav")
OUT_ROOT = os.path.join(HERE, "outputs")
GAP_SECONDS = 0.4  # silence between lines in the combined file

device = "cuda" if torch.cuda.is_available() else "cpu"
print(f"Using {device}. Loading model...")
model = ChatterboxMultilingualTTS.from_pretrained(device=device)
print("Model ready.")


def generate(text, ref_audio, language, exaggeration, cfg_weight, progress=gr.Progress()):
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    if not lines:
        raise gr.Error("Paste some text first.")
    ref = ref_audio or DEFAULT_REF
    if not os.path.exists(ref):
        raise gr.Error("No reference voice. Upload a .wav of your voice.")

    out_dir = os.path.join(OUT_ROOT, time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out_dir, exist_ok=True)

    clips, paths = [], []
    for i, line in enumerate(progress.tqdm(lines, desc="Generating")):
        wav = model.generate(line, language_id=language, audio_prompt_path=ref,
                             exaggeration=exaggeration, cfg_weight=cfg_weight)
        path = os.path.join(out_dir, f"c{i:02d}.wav")
        ta.save(path, wav, model.sr)
        clips.append(wav)
        paths.append(path)

    if len(paths) == 1:
        return paths[0], paths

    gap = torch.zeros(1, int(model.sr * GAP_SECONDS))
    joined = []
    for c in clips:
        joined += [c.cpu(), gap]
    combined = os.path.join(out_dir, "combined.wav")
    ta.save(combined, torch.cat(joined[:-1], dim=1), model.sr)

    zip_path = os.path.join(out_dir, "clips.zip")
    with zipfile.ZipFile(zip_path, "w") as z:
        for p in paths:
            z.write(p, os.path.basename(p))

    return combined, [zip_path, combined] + paths


with gr.Blocks(title="Voice Over") as app:
    gr.Markdown("## Voice Over\nPaste text, press **Generate**. Each line becomes its own clip.")
    with gr.Row():
        with gr.Column():
            text = gr.Textbox(label="Text", lines=10, placeholder="नमस्ते दोस्तों!\nनंबर एक। ...")
            with gr.Row():
                language = gr.Dropdown(sorted(SUPPORTED_LANGUAGES), value="hi", label="Language")
                ref_audio = gr.Audio(label="Voice sample (blank = satyam_hi_1_voice.wav)",
                                     type="filepath", sources=["upload"])
            with gr.Accordion("Settings", open=False):
                exaggeration = gr.Slider(0.25, 2.0, value=0.5, step=0.05, label="Expressiveness")
                cfg_weight = gr.Slider(0.0, 1.0, value=0.5, step=0.05, label="Pace / guidance (lower = slower)")
            btn = gr.Button("Generate", variant="primary")
        with gr.Column():
            audio_out = gr.Audio(label="Preview", type="filepath")
            files_out = gr.File(label="Download", file_count="multiple")

    btn.click(generate, [text, ref_audio, language, exaggeration, cfg_weight], [audio_out, files_out])

if __name__ == "__main__":
    app.queue().launch(inbrowser=True)
