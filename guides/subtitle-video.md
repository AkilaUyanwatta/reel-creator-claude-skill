# Subtitle a finished video

For one exported video when the user already has the words (a song, a scripted piece). No Resolve project needed, and any frame size works.

```bash
S="$HOME/.claude/skills/reel-maker/scripts/lyrics.py"
uv run --no-project --python 3.11 --with torch==2.6.0 --with torchaudio==2.6.0 --with 'numpy<2.3' python -I "$S" align "<video>" --lyrics lines.json
uv run --no-project --with pillow --with pyobjc-framework-Quartz --with pyobjc-framework-CoreText python -I "$S" render "<video>" [options]
```

1. **Look first.** Sample frames to see who sings when, and where faces and logos sit.
2. **Write `lines.json`**, one short phrase per caption, 2–4 words for songs. Keep the user's words exactly. Anything not in Latin letters needs `latin`, a sound-alike spelling with the same number of words. Write long vowels double:

   ```json
   [{"text": "ආයුබෝවන් ලංකා", "latin": "aayuboowan lankaa"}, "Plain English line"]
   ```
3. **`align`** matches the words to the sound. Don't use Whisper for this: on singing, and on languages like Sinhala, it loops or invents words. The first run downloads a model of about 1.2 GB, so ask first. It lists its least certain words and any stretch without lyrics. Leave wordless singing uncaptioned, and tell the user. Times are in `reel/work/<video>.words.json` and can be edited by hand. Over 5 minutes, align in parts with `--start` and `--end`.

   If the video is a reel cut from a longer one that's already timed, skip this and run `lyrics.py carry "<reel>" --words "<long video>.words.json" --cuts cuts.json` instead (same packages as `render`).
4. **`render --test`** makes stills only. Read them, then agree on the style before a full render. `--sample 12` renders 5 seconds from 0:12 when movement matters. Full renders never replace older ones, so skipping this fills the folder with versions.
5. **`render`** makes the subtitled video, a transparent overlay for Resolve and an `.srt`. Sound is copied untouched when it's AAC. For HDR it makes only the overlay and `.srt`. Check frames of the result, not just the stills.

| Option | Choices |
|---|---|
| `--shape` | `9:16`, `4:5`, `1:1`, or several with commas to let the user pick. The whole picture is kept, with a blurred copy filling the rest. Full-screen apps suit `9:16`, and the Instagram feed suits `4:5` |
| `--brighten` | `0` to `1`: `0.2` is slight, `0.35` gentle. Blacks stay black. Show a before and after |
| `--highlight` | `word` (default: the whole word changes color), `fill` (color sweeps across like karaoke), `none` |
| `--bars` | `none` (default), `frame` (grows from two corners into a full border), or pairs like `bottom:right,top:left,left:up,right:down`. The direction is where the fill travels |
| `--bar-ease` | `linear`, `out` (fast, then slow), `in` (slow, then fast) |
| Others | `--color`, `--size`, `--position`, `--font` (PostScript name), `--bar-size`, `--no-overlay` |

- People often say "ease in" for fast-then-slow. Follow their description, not the term.
- A 4:5 video cropped to fill a tall screen loses its sides, including side bars and the ends of top and bottom bars. Say so before they post.
- Upload either the subtitled video or the plain one with its `.srt`, never both, or the words show twice.
- You can't hear the match. Ask them to watch held notes, where timing is least certain.
