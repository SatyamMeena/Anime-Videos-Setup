# Satyam Video Studio

Make your anime quiz and ranking videos on your own PC, free, with no Claude needed.
It uses your cloned voice (your local Chatterbox app), your lip-synced anime avatar and your expression stickers, and it outputs a 9:16 MP4 ready for YouTube Shorts, Reels and WhatsApp.

## One-time setup (Windows)

1. Install **Python 3.11 or 3.12** from python.org. Tick "Add Python to PATH" during setup.
2. Put this folder somewhere simple, for example `D:\YT\SatyamVideoStudio`.
3. Double-click **setup.bat**. It installs ffmpeg (the video encoder) and the Python packages, and creates `studio_config.json` from `studio_config.example.json`.
   - If it says to reopen the window after installing ffmpeg, close it and double-click **setup.bat** again.

### First-time setup for a new user

Your personal files are not in the repository. Add your own:

| What | Where | Notes |
|---|---|---|
| Your avatar | `assets\avatar\front.png` and `sheet.png` | Front view on a plain white background, plus a sheet with expression faces. Set the mouth, eye, neck and face positions (in pixels) in `assets\avatar\avatar.json`. |
| Your voice sample | `assets\voice\satyam_hi_1.wav` (Hindi) and `satyam_en_1.wav` (English) | A clean 5–15 second recording, or point `"voice_settings": {"reference": "..."}` in a project to your own file. |
| Voice app (Chatterbox) | Included: `voice_app\voice_ui.py` | Install once with `pip install chatterbox-tts gradio` (needs an NVIDIA GPU or patience on CPU). |
| Forge (optional, for AI pictures) | Install **Stable Diffusion WebUI Forge Neo** next to this folder (`..\forge-neo`), with an SD 1.5 anime model (for example MeinaMix) in `models\Stable-diffusion` | Add `--api` to its launch flags. The path can be changed in `studio_config.json`. |
| Ollama (optional, for script drafts) | ollama.com, then `ollama pull qwen2.5:7b` | Drafts need careful fact-checking. |
| Music (optional) | `assets\music\<mood>\*.mp3` | Use music you have the rights to (YouTube Audio Library). |

AI models (depth, Whisper, IP-Adapter, upscaler) are downloaded automatically the first time they are needed.
`studio_config.json` also holds optional settings: `"deliver_dir"` (copy finished videos into sorted folders) and `"tvdb_apikey"` (TheTVDB screenshots).

## Make a video

1. Start your **Chatterbox voice app**, so http://127.0.0.1:7860 opens in your browser.
2. **Drag a project file** (for example `projects\naruto_quiz.json`) **onto make.bat**.
3. When it's done, the video is in the **output** folder.

What happens when you run it:

| Step | What it does | Time on CPU |
|---|---|---|
| 1. Voice | Sends each sentence to your Chatterbox app and saves the clips in `projects\<name>_voice\` | about 30–60 s per sentence, first time only |
| 2. Clean | Removes the hiss, hum and "push" noises and the long pauses | seconds |
| 3. Render | Draws every frame and saves the MP4 | 1–3 minutes |

Voice clips are saved and reused. If you change only the screen text, colors or images, re-running skips the voice step and takes just a couple of minutes.
If one line sounds bad, delete that line's `.wav` files in the `_voice` folder and run again. Only that line is regenerated.

**Quick check before the full render:** `.venv\Scripts\python make_video.py projects\naruto_quiz.json --preview` saves one still image per screen to `output\`.

## The 5 formats

| Format (`"template"`) | Example file | What it is |
|---|---|---|
| `quiz` | `naruto_quiz.json` | A/B/C/D questions, levels, countdown, half-time, rank chart |
| `ranking` | `gta6_endings.json` | Countdown of items with picture, "kaise milega" steps, happiness meter |
| `clues` | `naruto_guess.json` | Guess the answer from 3 clues revealed one by one; fewer clues = more points |
| `thisorthat` | `naruto_this_or_that.json` | Two options side by side with VS; viewers comment A or B; then your pick |
| `story` | `itachi_story.json` | Storytime/explainer: scenes with picture or emoji, chapter cards, captions, any length |
| `timeline` | `naruto_timeline.json` | "Whole timeline in 1 minute": scrolling year ruler, WAR badges, a picture per era |
| `explainer` | `rasengan_physics.json` | "Anime physics": label cards, number counter, comparison bars, arrow, ripple/sparks/speed/glow effects |

**Vertical or horizontal:** put `"orientation": "vertical"` (Shorts/Reels, 720x1280) or `"orientation": "horizontal"` (normal YouTube, 1280x720) in any project file. In horizontal, your avatar is shown big on the left. There is no length limit, so long videos just mean more questions, rounds or scenes.

**Pictures:** `clues` (answer picture), `thisorthat` (each side), `story` (each scene), `timeline` (each event), `explainer` (each step) and `ranking` all take an optional `"image"`. Leave it `""` to use the emoji instead.

## Make a NEW video

1. Copy the example project for the format you want (table above).
2. Rename it, for example `projects\one_piece_quiz.json`, and open it in Notepad (or VS Code).
3. Change the text:
   - Screen text in **Hinglish**: `q`, `options`, `title`, `story`, `react`…
   - Voice lines in **Hindi (Devanagari)**: `voice`, `voice_q`, `voice_a`.
   - `answer` is the right option's position, counting from 0: A = 0, B = 1, C = 2, D = 3.
   - `face` is one of: neutral, smile, angry, surprised, sad, laugh, thinking.
   - `image` (ranking only) is a picture file next to the project. Your own screenshots are best for monetization.
4. Drag it onto **make.bat**.

The voice clips are named after each line's position (q01, a01, item8…). So if you edit a line's *voice text* in an existing project, delete that line's clips from the `_voice` folder, or the old audio is used.

## Everything in one click (overnight build)

Drag one or more project files onto **build_all.bat**, or run `python build_all.py projects\queue\*.json`.
It starts Forge only if pictures are missing, makes them all and closes Forge. Then it starts the voice app only if voice lines are missing, records and checks them, and closes it. Then it renders every video. One broken project never stops the others; the summary is saved in `output\_logs\build_summary.txt`.
Add `--both` for a horizontal version too, and `--teaser` for a teaser Short. The paths to Forge and the voice app are in `studio_config.json`.

**Every render also makes:**
- `output\<name>_thumb.jpg`: a 1280×720 thumbnail with a picture, big text and your face sticker. Tune it with `"thumbnail": {"text": "RASENGAN ASLI MEIN?", "highlight": ["RASENGAN"], "face": "surprised", "scene": 0}`. Remake only the thumbnail with `python make_thumbnail.py projects\x.json`.
- `output\<name>_youtube.txt`: title, description with chapter timestamps, tags and hashtags. Override parts with `"youtube": {"title": ..., "tags": [...]}`. Chapters need parts of at least 10 seconds (story chapters, quiz levels…).
- `output\<name>.srt`: Hindi subtitles.

**Automatic voice check:** after recording, Whisper listens to every new line. Unclear ones are re-recorded up to 2 times and the best take is kept. Anything still unclear is listed in `projects\<name>_voice\voice_check.txt`. Check old projects with `make_video.py projects\x.json --check-voice`. Turn it off with `"voice_check": false`.

**Same character in every picture:** put a picture of your character next to the project and add `"forge": {"reference": "hero.png", "reference_weight": 0.6}`. Use a lower weight (about 0.45) if it copies too much of the reference picture. On one scene, `"image_reference": false` turns it off.
**Sharper pictures:** `"forge": {"upscale": 2}` (Real-ESRGAN anime, in Forge).

**Music by mood:** put MP3s in `assets\music\epic`, `sad`, `calm` or `fun` (see `assets\music\README.txt`), then set `"music": "epic"`. The music dips automatically while you speak.

**Both formats and teasers:** `make_video.py projects\x.json --both` makes `x_shorts.mp4` (vertical) and `x_long.mp4` (horizontal). `--teaser` also cuts `x_teaser.mp4`: the first ~20 seconds plus a "Poori video channel par!" end card.

**English version:** `python translate_project.py projects\x.json` writes `projects\x_en.json`, with English text and voice and the same pictures. Read it through, then build it.

**Script queue:** `python draft_batch.py story "Naruto ke sabse dukhi characters" --count 5` drafts 5 projects into `projects\queue\` plus a `CHECKLIST.txt`. Fact-check them, then run `build_all.bat projects\queue\*.json`.
(The local AI: Ollama with `qwen2.5:7b`. It runs on the CPU and takes about 1–3 minutes per script.)

## Official anime pictures (AniList, TheTVDB)

Give a scene `"anime_image"` instead of an `"image"`:
- `"character: Itachi Uchiha"`: AniList character portrait (small, 230×345, so best for small panels and thumbnails)
- `"cover: Naruto Shippuden"`: AniList cover poster (460×650)
- `"banner: Naruto Shippuden"`: AniList wide banner (about 1700×400)
- `"episode: Naruto | 1 | 5"`: TheTVDB episode screenshot (season 1, episode 5)
- `"background: Naruto"`: TheTVDB wide fan-art

AniList needs no key. TheTVDB needs a free API key in `studio_config.json` (`"tvdb_apikey"`); get one at thetvdb.com under Account > API keys. Pictures are cached in `cache\anime_images\`. Credit lines are added to the upload text automatically (TheTVDB requires its credit). To grab a picture by hand: `python get_anime_image.py "character: Kakashi Hatake"`.
**Copyright:** the API terms only cover using the API. The pictures belong to the anime studios. Use them briefly, mixed with your own Forge pictures, as part of commentary, quizzes or explanations.

## A livelier avatar

Your avatar's head now drifts slowly and naturally (a bit more while you talk) and dips slightly on emphasised words, about once every few seconds. The body breathes very subtly; the shoulders stay put. It's on in every template.
`"avatar_motion": 1.0` is the default. Use `0` for the old still avatar, or `1.5` for a livelier one.

## Anime effects (impact, shake, aura…)

Add `"fx"` to any scene (story), event (timeline) or step (explainer). Use one effect, or a list such as `"fx": ["aura", "speed"]`:

| `fx` | What it does | Good for |
|---|---|---|
| `impact` | White flash, anime focus lines, a hard screen shake and a boom sound | Big reveals, hits, deaths |
| `shake` | Steady rumble for the whole scene | Earthquakes, explosions, giant monsters |
| `aura` | Flickering energy glow around the character (with `"motion": "parallax"`; otherwise the picture's edges glow) | Power-ups, transformations |
| `speed` / `sparks` / `ripple` / `glow` | Speed lines, bursting sparks, spreading rings, pulsing rings | Movement, energy, explanations |

`"fx_at": 1.2` sets when an `impact` hits, in seconds after the scene starts (default 0.35). A list hits several times: `"fx_at": [0.4, 2.0]`.
Use these sparingly: on AI pictures, the drawn effects can look worse than no effect, so preview first (`--preview`) and leave them out if in doubt.

## Captions in sync + YouTube subtitles (Whisper)

When a video renders, Whisper (faster-whisper, on the CPU) listens to each of your voice lines once and notes when every word is spoken.
- **Karaoke captions follow your real voice.** The highlighted word waits in pauses and keeps up with fast parts, in `story`, `timeline`, `explainer`, `clues` and `thisorthat`.
- **A subtitle file is saved next to every video**, for example `output\itachi_story.srt`. It's in Hindi, uses your exact script words, and is timed to the voice. On YouTube, go to Subtitles > Upload file > With timing.

The first run downloads the Whisper model (about 480 MB) into `models\whisper-small`. Each line's timing is cached in `cache\words\`, so it's worked out only once (about 1–3 seconds per line).
Turn it off in a project with `"word_sync": false` (back to the even sweep) or `"subtitles": false` (no .srt file). If Whisper isn't installed, videos render exactly as before.

## AI pictures with Forge

Instead of finding screenshots, describe the picture and your PC draws it, using Forge with the MeinaMix anime model in `D:\Learning\YT\forge-neo`.

1. Start Forge: double-click `D:\Learning\YT\forge-neo\webui-user.bat` and wait for `Running on local URL` (about 2–3 minutes).
2. In your project file, give any scene, step, event, item or round an `"image_prompt"` instead of an `"image"`:
   ```json
   {"caption": "...", "voice": "...", "image_prompt": "{character}, standing on a rooftop, full moon, night, mysterious"}
   ```
3. Optional: set a main character once, so they look the same in every scene. `{character}` in a prompt is replaced by this text:
   ```json
   "forge": {"character": "1boy, young ninja, long black hair in a low ponytail, red eyes, black cloak"}
   ```
4. Check the pictures first: `.venv\Scripts\python make_video.py projects\x.json --images-only`, then open `projects\x_images\`.
5. Make the video as usual. Add `"motion": "parallax"` and the pictures move too.

Each picture takes about 30 seconds on the GTX 1650. Pictures are saved in `projects\<name>_images\` and made only once. To get a different picture, change its prompt, add `"image_seed": 2` (any number), or delete its file. An `"image"` you set yourself always wins.
Prompt tips: write English tags (who, action, place, time, mood, camera such as `close-up` or `wide shot`), describe looks instead of character names, and add `no humans` for places. `draft_script.py` now writes `image_prompt`s for you.
Other settings in `"forge"`: `"size"` (`"768x512"` by default; `"512x768"` for tall pictures, or `"image_size"` on one scene), `"style"`, `"negative"`, `"steps"`, `"cfg"`, `"seed"`, `"url"`.
If Forge isn't running, the video still renders, and those scenes use their emoji.

## Moving pictures (2.5D parallax)

Turns every still picture into a slow 3D camera shot: the character moves in front of the background, like a real camera move. It works in `story`, `timeline`, `explainer` and `ranking`.

- Turn it on for a whole video: add `"motion": "parallax"` to the project file, or run `make_video.py projects\x.json --motion parallax`.
- Pick a move for one scene: add `"motion"` to that scene, step, event or item: `push`, `pull`, `pan_left`, `pan_right`, `rise`, `orbit`, `zoom` (the old flat zoom) or `none`.
- Stronger or weaker: `"parallax_strength": 1.0` (0.5 = subtle, 1.5 = strong).
- Try it on one picture first: `.venv\Scripts\python -m studio.parallax "path\to\picture.png"` saves a depth map and a preview of all 6 moves to `output\`.

The first run downloads a small depth model (99 MB) into `models\`. Each picture's depth is saved in `cache\depth\`, so it's worked out only once. It runs on the CPU and needs no graphics card.
Best results: a clear subject (character or person) in front of a background. Where things touch (feet on a floor) you may see a small tear at the end of a strong move; use `push`/`pull` or a lower strength for those.

## Optional: free AI script drafts (Ollama)

1. Install Ollama from https://ollama.com, then run: `ollama pull qwen2.5:7b`
2. Draft a script (any of the 5 formats):
   - `.venv\Scripts\python draft_script.py quiz "One Piece" projects\one_piece_quiz.json`
   - `.venv\Scripts\python draft_script.py clues "One Piece characters" projects\op_guess.json`
   - `.venv\Scripts\python draft_script.py story "Goku ki poori kahani" projects\goku_story.json`
3. **Check every fact.** Small local AIs often get anime details wrong. Then make the video.

## Settings worth knowing

Put these in the project file:
- `"handle"`: your channel name at the top of the video.
- `"accent"`: the main color, like `"#FF8C28"`.
- `"music_volume"`: 0 to turn the background music off, 1 for normal.
- `"countdown_seconds"` (quiz, thisorthat), `"guess_seconds"` and `"final_seconds"` (clues): how long viewers get to answer.
- `"orientation"`: `"vertical"` or `"horizontal"`.
- `"voice_settings"`: your Chatterbox address, language (`"hi"` or `"en"`), exaggeration (0.3 is calmer, 0.7 more energetic) and the reference clip.

**New avatar picture?** Replace `assets\avatar\front.png` and update the mouth and eye positions in `assets\avatar\avatar.json`.

## Problems

- **"Cannot reach your voice app"**: start Chatterbox first. If it runs on a different port, change `voice_settings.url`.
- **"ffmpeg failed"**: run setup.bat again, or install ffmpeg and reopen the window.
- **A line sounds cut off**: delete that line's clips in the `_voice` folder and run again.

For monetization, use your own screenshots and gameplay, and vary formats between videos.
