# reel-maker

A [Claude Code](https://claude.com/claude-code) skill for turning a folder of clips into a reel, Short or vlog, step by step, finishing in DaVinci Resolve.

Claude looks through the footage, builds timelines and times the text. You make the choices and do the final edit.

## How it works

| Step | Claude | You |
|---|---|---|
| 1. Look | Samples frames from every clip and checks for speech | Put your videos in a folder |
| 2. Choose | Suggests cuts, lists what it skipped and why, flags privacy issues | Approve or change them |
| 3. Build | Makes a Resolve timeline (`.fcpxml`) and a preview | Import, edit and save |
| 4. Hints | Reads your saved edit and writes timed voiceover lines | Record your voice |
| 5. Captions | Matches captions to what you said | Check the wording |
| 6. Style | Renders animated captions as a transparent video | Add them on top and export |

You can stop at any step and pick it up again later.

## Requirements

- A Mac with Apple silicon
- [Claude Code](https://claude.com/claude-code)
- DaVinci Resolve (developed with 21.0.4)
- `ffmpeg`, `uv` and `mlx-whisper`:

```bash
brew install ffmpeg uv
uv tool install mlx-whisper
```

The speech model (about 1.5 GB) downloads the first time it's used.

## Install

```bash
git clone https://github.com/AkilaUyanwatta/reel-creator-claude-skill ~/.claude/skills/reel-maker
```

Keep the folder name `reel-maker`, because the skill looks for its script there.

## Use

In Claude Code, type `/reel-maker` with a folder path, or just ask:

> Make a reel from the videos in ~/Movies/London

Later on, say things like:

- "I put more videos in"
- "I edited the timeline in Resolve"
- "I added my voiceover, make the captions"
- "Make the captions nicer"

Everything it makes goes in a `reel` folder next to your videos.

## Good to know

- **Your files:** the script only reads your footage and Resolve projects, and never replaces files it made for you earlier.
- **Privacy:** transcription runs on your Mac. Sampled frames and transcripts go to Claude as part of the chat.
- **Stills, not motion:** Claude judges clips from two frames per second, so check the timing yourself.
- **Resolve updates:** reading your edit relies on Resolve's internal project format, which may change. If it does, export the timeline as FCPXML instead.
- **Previews:** colors aren't accurate for HDR clips, and titles, zooms and effects added in Resolve don't appear.

## License

[MIT](LICENSE)
