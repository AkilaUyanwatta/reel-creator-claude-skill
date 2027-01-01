# One long video into several reels

For a podcast, interview, talk, stream, performance or event recording. Each reel must make sense to someone who never sees the rest. Uses `reel.py` (`$R` in SKILL.md). The video stays where it is, and results go in `reel/` beside it.

```bash
uv run --no-project --with pillow python -I "$R" skim "<video>"                        # all of it, quickly
uv run --no-project --with pillow python -I "$R" look "<video>" --picks picks.json     # only the chosen parts
uv run --no-project --with pillow python -I "$R" build "<folder>" --cuts a.json b.json # one timeline and preview each
```

## 1. Skim
Ask how many reels they want and who they're for, unless they've said. Run `skim`, in the background for anything over about 20 minutes. `--prompt "names, places"` helps with spelling, `--no-speech` skips the transcript. Then read the transcript and every sheet.

**If it says LOW-QUALITY SOURCE, sort that out first.** People often hand over the uploaded copy. Ask for the master, or look for a larger export near it and offer that. Before swapping files, compare them, because another export can have different cuts, colors or sound:

```bash
uv run --no-project --with numpy python -I "$HOME/.claude/skills/reel-maker/scripts/compare.py" "<better picture>" "<approved version>" [--join "<new file>.mov"]
```

It says whether the edits match, and whether the sound is the same mix and in step with the picture. `--join` puts the first file's picture with the second's sound without re-compressing either. Save the new file beside the original video, not inside `reel/`. Colors can still differ, so look at both and tell the user.

- Frames are several seconds apart, so short visual moments can be missed. Ask the user if they remember any.
- "Louder" moments may be laughter, applause, a chorus or a knocked microphone. They're places to look, not proof.
- **If it says the transcript is unreliable, don't pick from it.** Even without the warning, singing and less common languages can produce fluent nonsense, so compare it with the pictures. Ask for a list of songs or topics with rough times.
- **For songs, ask for the lyrics now, not after cutting.** Time them on the long video with `lyrics.py align --start --end`, one song at a time (see [subtitle-video.md](subtitle-video.md)). `look` then uses those times for clean cut points, and every reel can reuse them. If lyrics arrive in a different order than the reels, match them by which fits the sound, and say so. Without lyrics, pauses and loud moments only hint at where songs change.

## 2. Suggest reels
Show a ranked table, more than they asked for so they can choose: working title, start–end, opening line or image, why it stands alone, and any worry. Good candidates:

- A complete story, a surprising answer, a strong opinion, a useful how-to, a funny exchange, or the best-known part of a song.
- Open on the strongest line, not the question or the wind-up before it. End on the payoff, and don't let it trail off.
- Need no earlier context. If "he" or "that" refers to something said before, start earlier or add on-screen text.
- Usually 15–60 seconds. Let the moment decide, and say so if it needs longer.

Say what you left out and why. Flag private details, other people's stories, and anything that changes meaning when cut from its context. **Never join lines so that someone appears to say something they didn't.** You can't judge tone, delivery or which take was sung best, so ask about those.

Wait for their picks, unless they said to just do it.

## 3. Look closely
Write the picks to `reel/work/long/<video>/picks.json`, with short names using only letters, numbers, `-` and `_`:

```json
[{"name": "Mistake", "start": 754.0, "end": 798.5}]
```

Run `look` and read every sheet. Then set exact times:

- Start and end inside one of the listed gaps, about 0.1 s before the first word and 0.3 s after the last. For music use the pauses, and ask the user to check, since a sung line may carry over.
- "Picture changes" are camera switches. Avoid starting or ending within a few frames of one, and split the reel there if the crop needs to move.
- **Crop:** wide video loses about two thirds of its width in a vertical frame. The ruler under each frame runs from 0 to 1. Set `x` to where the subject's face is. Nothing tracks movement. Once the cuts file is written, check it before building with `look "<video>" --crop cuts_a.json cuts_b.json`, which draws each crop on the full frame. No face should touch a red line at any point in the cut. If two people matter at once, cut between them, or suggest a 4:5 reel (`"width": 1080, "height": 1350`).

## 4. Build
One file per reel, such as `reel/work/long/<video>/cuts_Mistake.json`:

```json
{"name": "Mistake_v1", "fps": 30, "cuts": [
  {"file": "talk.mp4", "in": 753.9, "out": 771.2, "x": 0.72, "note": "Hook"},
  {"file": "talk.mp4", "in": 774.0, "out": 798.8, "x": 0.72, "note": "Payoff"}
]}
```

Set `fps` to the video's own rate, rounded. Several cuts let you tighten it by removing pauses and detours. Give all the files to one `build`. Read each `check_<name>.jpg`: faces inside the frame, nothing cut off.

Once they're happy with the cuts, run `build` again with `--full` for full-size videos. A 4:5 crop from 1080p enlarges the picture 1.25 times and 9:16 about 1.8 times, so 4K footage looks much better.

Give the user one `open` command per preview. They import the timelines they like (SKILL.md, step 3) and can adjust the crop in Resolve's Inspector.

## 5. Finish each one
After they export, or from the `--full` video, subtitle it with [subtitle-video.md](subtitle-video.md). If the words were timed on the long video, don't align again: use `carry` to bring the times over. It lists any word a cut clips. For speech, use the transcript as the lyrics, corrected by the user first. Then follow "Before they post" for each reel, with a different caption every time. Suggest spacing them out over days, strongest first.

**Several reels, if the user asks for subagents:** settle the timing, style and crops yourself first and show stills. Then give one subagent per reel the exact commands and checks: size, frame count, sound copied exactly, one still per caption, and the last frame. Each should touch only its own files, render one shape at a time, and report what it didn't check. Don't start subagents unless asked.
