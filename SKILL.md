---
name: reel-maker
description: Make a social media reel, short, vlog or day-in-the-life video from a folder of clips, working step by step with the user and DaVinci Resolve. Covers picking the best moments, building a Resolve timeline, voiceover hints, reading the user's own edit back from Resolve, captions from their recording, animated captions, and subtitling one finished video from lyrics or a script in any language, with optional progress bars. Use this whenever the user points to a folder of videos and wants an edit, reel, TikTok, Short, montage or vlog, or asks for voiceover prompts, captions, subtitles, lyrics or a progress bar for one, or says things like "I put more videos in", "I edited the timeline in Resolve", "I added my voiceover" or "make the captions nicer", even if they don't name the skill.
---

# Reel maker

You and the user make the video together. You do the slow work (watching everything, building timelines, timing text). They make the choices and finish in DaVinci Resolve. Each step ends with something they can watch and a decision that is theirs, because fixing a wrong pick early is far cheaper than after a voiceover has been recorded over it.

## Tool

One script does the mechanical work (a second one, `lyrics.py`, handles a single finished video; see "Subtitle a finished video"):

```bash
R="$HOME/.claude/skills/reel-maker/scripts/reel.py"
uv run --no-project --with pillow python -I "$R" <command> "<footage folder>"
```

| Command | Reads | Makes |
|---|---|---|
| `scan` | the videos | labelled frame sheets, likely speech |
| `build` | `work/cuts.json` | Resolve timeline (`.fcpxml`), preview, check sheet |
| `resolve` | the saved Resolve project | `work/edit.json`: the user's real cuts and voice clips |
| `hints` | `work/edit.json`, `work/hints.json` | read-along video, hints `.srt` |
| `voice` | `work/edit.json` | the voice track as placed, words with timings |
| `captions` | `work/captions.json` | plain `.srt`, animated overlay `.mov`, preview |

Files for the user go in `<footage>/reel/`, state in `<footage>/reel/work/`. Existing files are never replaced (a number is added), since the user may have imported them. Footage and the Resolve project are only read. Rendered shots are cached, so changes are quick.

Needs macOS on Apple silicon, `ffmpeg`, `uv` and `mlx-whisper`. If one is missing, say what it is, that it's free, and ask before installing (`brew install ffmpeg uv`, `uv tool install mlx-whisper`; the speech model is about 1.5 GB on first use).

## Find where you are

People come back days later and mid-way. Look in `<footage>/reel/` first, then join at the right step:

- One finished video plus its lyrics or script → "Subtitle a finished video", skip the steps
- New folder → step 1
- "I put more videos" → step 1 (`scan` only looks at new clips), then update the existing `cuts.json`
- "I edited it in Resolve" → step 4
- "I added my voiceover" → step 5
- "Make the captions nicer" → step 6

## Steps

### 1. Look at everything
Run `scan`, then read **every** sheet it lists. Frames are half a second apart, with times above them. Judge the clips from these, and be honest that you see stills and not motion, and can't hear music or tone.

Phone clips with no talking often produce invented speech ("Thank you.", "I'm going to go to the next video"). Treat the transcript as a clue, and only mention speech that fits the pictures.

File names and creation times usually give the order of the day. Look for the story: a beginning, a high point, an ending, and anything that repeats and could tie it together.

### 2. Agree on the cuts
Show a table: number, clip, in–out, what happens, why. Then:

- **List the clips you skipped, with reasons.** Otherwise the user has to ask, and they know which moments matter to them.
- Flag privacy problems: keys, door locks, number plates, addresses, home streets, strangers' faces close up.
- Suggest a length that suits the footage, and say why if it isn't what they asked for.

Ask for a yes or changes. If they say "just do it", go ahead with your picks and don't ask again.

Pacing that has worked:
- Hook in the first 2 seconds, ideally with the user's face: something funny, relatable or unexpected. Suggest 2 or 3 different openings from the footage, say what each one promises, and let the user pick.
- Actions (packing, doors, trains): 1.2–2 s.
- **The scenes the video is really about** (lights, views, food, events): 2.5–4 s. Cutting these as fast as everything else makes them feel rushed, which is the easiest mistake to make here.
- Cut on movement, and end on something final, like lights going out.
- If a voiceover is coming, lean longer. Speech needs about 2–2.5 words a second.

### 3. Build it
Write `work/cuts.json`:

```json
{"name": "LondonDay_v1", "fps": 30, "cuts": [
  {"file": "PXL_001.mp4", "in": 0.3, "out": 1.8, "note": "Hook: mirror"}
]}
```

Use a new `name` for each version. Run `build`, then **read `work/check.jpg`** before telling the user anything: confirm each cut shows the moment you meant.

Tell them how to open it: **File > Import > Timeline**, pick the `.fcpxml`. If clips are HDR (scan says so), set Project Settings > Color Management to DaVinci YRGB Color Managed with SDR Rec.709 output, or they look washed out. Preview colors aren't accurate for HDR.

Now it's their turn: they edit in Resolve and save.

### 4. Follow their edit
Once they've opened the timeline in Resolve, **their version is the real one**. Before making anything timed to it, run `resolve`, which reads the last saved project. Check the project name and save time are what you expect (`--project`, `--timeline` choose others), and tell them what you saw change. Hints or captions built from your old cuts would drift.

For a voiceover, write `work/hints.json`, one short line per scene:

```json
[{"cut": 1, "text": "Spend a day in London with me."},
 {"cut": 7, "text": "Then [WHAT YOU DID]."},
 {"cut": 30, "offset": 2.5, "text": "(silence: lights out)"}]
```

Write in their voice: casual, short, first person. Only state what the footage shows, and leave a `[BLANK]` for what only they know. Run `hints`, fix lines marked TOO FAST, and check the sheet. They record with the read-along video. The hints `.srt` is only a guide, so remind them to remove it before exporting.

### 5. Captions from their voice
They put the recording in the folder, ideally also on the timeline. Run `resolve`, then `voice`. If it isn't on the timeline, use `voice --file "<recording>"`, which assumes it starts at 0. `--prompt "London Eye, Big Ben"` helps with names.

Read the words closely:
- Where two takes join, look for repeated words ("and then… and then"), missing words or a clipped first word. Tell them the exact time to trim, and to **leave the gap** so nothing shifts.
- If they have phone-made captions, use them to settle unclear words. They often have mistakes too.

Write `work/captions.json`, short phrases of 2–6 words that break where they pause:

```json
{"skip": [[46.4, 47.9]], "captions": ["Let's spend a day", "in London with me"]}
```

Timings are matched automatically. `skip` ignores a stretch, such as a repeated phrase. A caption can also be `{"text": "...", "start": 1.0, "end": 2.0}`. Keep their words, fixing only small slips, and say what you changed.

### 6. Style and finish
`captions` makes both kinds. Options: `--color "#FFD640"`, `--size 76`, `--position 0.70` (height down the screen; past about 0.78, app buttons cover the text), `--no-highlight`. Read the check sheet.

Explain adding the animated version: Resolve subtitles can't do this, so it's a transparent video. Put the `.mov` on a new track **above everything**, starting at the very beginning, and turn off the subtitle track. If the edges look wrong, set Clip Attributes > alpha to **Straight**. The words are baked in, so if cuts or voice move, they save and you make a new one.

Before they export, remind them of anything still open: join fixes, privacy, hints track removed, music level under the voice.

## Subtitle a finished video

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
3. **`align`** matches the words to the sound. Don't use Whisper for this: on singing, and on languages like Sinhala, it loops or invents words. The first run downloads a model of about 1.2 GB, so ask first. It lists its least certain words and any stretch without lyrics. Leave wordless singing uncaptioned, and tell the user. Times are in `reel/work/<video>.words.json` and can be edited by hand.
4. **`render --test`** makes stills only. Read them, then agree on the style before a full render. `--sample 12` renders 5 seconds from 0:12 when movement matters. Full renders never replace older ones, so skipping this fills the folder with versions.
5. **`render`** makes the subtitled video, a transparent overlay for Resolve and an `.srt`. Sound is copied untouched when it's AAC. For HDR it makes only the overlay and `.srt`. Check frames of the result, not just the stills.

| Option | Choices |
|---|---|
| `--highlight` | `word` (default: the whole word changes color), `fill` (color sweeps across like karaoke), `none` |
| `--bars` | `none` (default), `frame` (grows from two corners into a full border), or pairs like `bottom:right,top:left,left:up,right:down`. The direction is where the fill travels |
| `--bar-ease` | `linear`, `out` (fast, then slow), `in` (slow, then fast) |
| Others | `--color`, `--size`, `--position`, `--font` (PostScript name), `--bar-size`, `--no-overlay` |

- People often say "ease in" for fast-then-slow. Follow their description, not the term.
- A 4:5 video cropped to fill a tall screen loses its sides, including side bars and the ends of top and bottom bars. Say so before they post.
- You can't hear the match. Ask them to watch held notes, where timing is least certain.

## Before they post

Do this once the video is final, for both reels and single videos. Keep it short, and skip what they've already settled.

1. **Check the export.** This only reads the file:

   ```bash
   uv run --no-project python -I "$HOME/.claude/skills/reel-maker/scripts/lyrics.py" check "<exported video>"
   ```

   It flags anything under 720p or 30 fps, a dark picture and a silent start. Pass on what matters and how to fix it. Never convert 24 or 25 fps to 30 yourself: it repeats frames and makes movement jerky. If the footage was filmed at 30 or more, they can export again at that rate.
2. **Check the opening.** Look at the first 3 seconds. If nothing happens until later, say when it does and suggest a trim. Trimming moves everything after it, so captions and bars need a new render.
3. **Offer a post kit:**
   - 2 or 3 captions in their voice and language. Relate them to the video, and end at least one with an easy question to answer.
   - 3 to 5 specific hashtags, with the main keywords also in the caption text. For an event, name it and suggest posting soon.
   - A location to tag, only if they confirm it. Never guess one from the pictures, and don't suggest a home or anywhere private.
   - Credits to confirm, such as the original artist or people who appear. Ask for names and handles, don't guess.

   You can't see what's trending, so say so and don't claim a hashtag or sound is.
4. **Audio.** Trending sounds are best added in the app when posting, kept low under any voice. For a music performance, keep their own sound.

## How to talk to them
- Lead with what's ready and what to do next. Give one `open "<preview>"` command.
- Keep Resolve steps short, numbered and exact.
- Say what you checked and what you didn't. The check sheets show your preview, not Resolve's result.
- If something was your mistake, like a miscount or a missed clip, say so plainly.
- Ask only for what you need for the next step.

## If something breaks
- **`resolve` finds nothing or the format changed:** ask them to save with Cmd+S. Otherwise have them export the timeline as FCPXML from Resolve and read the cuts from that.
- **Cuts a few frames off in Resolve:** phones record at uneven frame rates. `build` lists the clips affected.
- **Clips offline in Resolve:** the footage was moved or renamed. Relink to the folder.
- **Landscape clips:** they're set to fill the vertical frame, so ask the user to check nobody is cropped out.
- **Titles, zooms, effects and speed changes** made in Resolve don't appear in your previews. `resolve` lists what it notices.
