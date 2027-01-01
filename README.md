# reel-maker

A [Claude Code](https://claude.com/claude-code) skill for making reels, Shorts and vlogs step by step, finishing in DaVinci Resolve. Start from a folder of clips, one long video, or a finished video that needs subtitles.

Claude looks through the footage, builds timelines and times the text. You make the choices and do the final edit.

## How it works

| Step | Claude | You |
|---|---|---|
| 1. Look | Samples frames from every clip and checks for speech | Put your videos in a folder |
| 2. Choose | Suggests cuts, lists what it skipped and why, flags privacy issues | Approve or change them |
| 3. Build | Makes a Resolve timeline (`.fcpxml`), a quick preview and, if you want, a full-quality video | Import, edit and save |
| 4. Hints | Reads your saved edit and writes timed voiceover lines | Record your voice |
| 5. Captions | Matches captions to what you said | Check the wording |
| 6. Style | Renders animated captions as a transparent video | Add them on top and export |

You can stop at any step and pick it up again later.

Before you post, it also checks the export (size, frame rate, light, slow start) and suggests captions, hashtags and a location for you to confirm. It can't see what's trending.

## Turn a long video into several reels

Give Claude one long recording, such as a podcast, interview, talk or performance. It skims the whole thing, suggests moments that work on their own, looks closely at the ones you pick, and builds a vertical Resolve timeline and preview for each.

It works best with clear speech. For music, or languages the transcription handles badly, give it the lyrics and a list of songs with rough times, so it can cut between lines. If you have several exports, it can check that they line up and combine the best picture with the right sound. The vertical crop stays where it's set and doesn't follow movement.

## Subtitle a finished video

Already have an exported video and its lyrics or script? Give Claude both. It matches your words to the sound, then makes:

- the video with subtitles, ready to post
- a transparent overlay for Resolve
- an `.srt` file

It works with singing, any frame size, and scripts such as Sinhala, Tamil, Hindi and Arabic. It can also make a tall 9:16 version with a blurred background, and brighten dark footage. Words can change color or fill as they're sung, and progress bars can run along any edge.

## Requirements

- A Mac with Apple silicon
- [Claude Code](https://claude.com/claude-code)
- DaVinci Resolve (developed with 21.0.4)
- `ffmpeg`, `uv` and `mlx-whisper`:

```bash
brew install ffmpeg uv
uv tool install mlx-whisper
```

The speech model (about 1.5 GB) downloads the first time it's used. Subtitling from lyrics uses a different one (about 1.2 GB), also downloaded once. That model, Meta's MMS aligner, is licensed for non-commercial use (CC BY-NC 4.0), so check its terms before using it for paid work.

## Install

```bash
git clone https://github.com/AkilaUyanwatta/reel-creator-claude-skill ~/.claude/skills/reel-maker
```

Keep the folder name `reel-maker`, because the skill looks for its scripts there.

## Use

In Claude Code, type `/reel-maker` with a folder path, or just ask:

> Make a reel from the videos in ~/Movies/London

Later on, say things like:

- "I put more videos in"
- "I edited the timeline in Resolve"
- "I added my voiceover, make the captions"
- "Make the captions nicer"
- "Find the best parts of this podcast and make 5 reels"
- "Add these lyrics to this video"
- "Add a progress bar along the bottom"
- "Is this ready to post? Write me a caption"

Everything it makes goes in a `reel` folder next to your videos.

## Good to know

- **Your files:** the script only reads your footage and Resolve projects, and never replaces files it made for you earlier.
- **Privacy:** transcription runs on your Mac. Sampled frames and transcripts go to Claude as part of the chat.
- **Stills, not motion:** Claude judges clips from two frames per second, so check the timing yourself.
- **Resolve updates:** reading your edit relies on Resolve's internal project format, which may change. If it does, export the timeline as FCPXML instead.
- **Quality:** previews are small and compressed on purpose. Start from your best export, because the skill warns about heavily compressed video but can't repair it.
- **Previews:** colors aren't accurate for HDR clips, and titles, zooms and effects added in Resolve don't appear.

## License

[MIT](LICENSE)
