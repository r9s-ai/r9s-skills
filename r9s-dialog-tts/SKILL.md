---
name: r9s-dialog-tts
description: Use `r9s audio speech -m speech-2.6-turbo` (or another TTS model) to convert multi-speaker dialog text into a single MP3 by assigning voices per speaker automatically or manually (alloy/echo/fable/onyx/nova/shimmer), synthesizing each segment, and concatenating them with ffmpeg. Suitable for podcasts, scripts, customer-support conversations, narration plus character dialog, and similar text-to-audio workflows.
---

# r9s Multi-Speaker Dialog TTS (Single MP3)

## Overview

Split dialog text with speaker labels into segments, synthesize each segment with `r9s audio speech`, and concatenate them into one final MP3. Supports either explicit speaker-to-voice mapping or stable automatic voice assignment.

## Workflow

### 1) Prepare Dialog Text

Write dialog in `Speaker: text` or `[Speaker] text` format. See `references/dialog-format.md` for details.

### 2) Run The Script To Synthesize And Concatenate

Run this from the repository root to produce a single MP3:

```bash
python skills/r9s-dialog-tts/scripts/dialog_tts.py -i dialog.txt -o out.mp3
```

Specify a model if needed (default: `speech-2.6-turbo`):

```bash
python skills/r9s-dialog-tts/scripts/dialog_tts.py -i dialog.txt -o out.mp3 -m speech-2.6-turbo
```

### 3) Control Voices (Optional)

Automatic assignment: the script uses a stable mapping per speaker name, so the same speaker gets the same voice on every run. `narrator` defaults to `fable`, and `system` defaults to `alloy`.

Manual override is recommended when you want fixed voices for specific characters:

```bash
python skills/r9s-dialog-tts/scripts/dialog_tts.py -i dialog.txt -o out.mp3 \
  --voice "Alice=nova" --voice "Bob=onyx" --voice "Narrator=fable"
```

You can also use `--voice-map` with a JSON file such as `{ "Alice": "nova" }`.

### 4) Common Notes

- Dependencies: requires a working `r9s` command and `ffmpeg` to concatenate segment MP3 files.
- Add `--keep-chunks` if you want to keep each synthesized segment for inspection.
- Add `--dry-run` if you want to verify splitting, voice selection, and generated commands before using a real `R9S_API_KEY`.
