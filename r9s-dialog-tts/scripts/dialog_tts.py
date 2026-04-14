#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


VOICES = ["alloy", "echo", "fable", "onyx", "nova", "shimmer"]


@dataclass(frozen=True)
class Utterance:
    speaker: str
    text: str


def _eprint(*args: object) -> None:
    print(*args, file=sys.stderr)


def parse_kv_list(values: list[str] | None) -> dict[str, str]:
    result: dict[str, str] = {}
    if not values:
        return result
    for raw in values:
        if "=" not in raw:
            raise ValueError(f"Invalid --voice argument: {raw!r}. Expected Speaker=voice.")
        speaker, voice = raw.split("=", 1)
        speaker = speaker.strip()
        voice = voice.strip()
        if not speaker:
            raise ValueError(f"Invalid --voice argument with empty speaker: {raw!r}")
        if voice not in VOICES:
            raise ValueError(f"Invalid voice: {voice!r}. Valid options: {', '.join(VOICES)}")
        result[speaker] = voice
    return result


def load_voice_map(path: str | None) -> dict[str, str]:
    if not path:
        return {}
    voice_map_path = Path(path)
    data = json.loads(voice_map_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("--voice-map must be a JSON object ({speaker: voice}).")
    result: dict[str, str] = {}
    for k, v in data.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise ValueError("--voice-map keys and values must both be strings.")
        if v not in VOICES:
            raise ValueError(f"Invalid voice in --voice-map: {v!r} (speaker={k!r})")
        result[k] = v
    return result


def choose_voice(speaker: str) -> str:
    s = speaker.strip().lower()
    narrator_cn = "\u65c1\u767d"
    system_cn = "\u7cfb\u7edf"
    if s in {narrator_cn, "narrator"} or narrator_cn in s or "narrator" in s:
        return "fable"
    if system_cn in s or "system" in s:
        return "alloy"
    digest = hashlib.sha256(speaker.encode("utf-8")).digest()
    return VOICES[digest[0] % len(VOICES)]


def parse_dialog(text: str) -> list[Utterance]:
    utterances: list[Utterance] = []
    current_speaker: str | None = None
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_speaker, current_lines
        if current_speaker and current_lines:
            merged = " ".join(line.strip() for line in current_lines if line.strip())
            if merged:
                utterances.append(Utterance(speaker=current_speaker, text=merged))
        current_speaker = None
        current_lines = []

    # Supported formats:
    # 1) Speaker: text   / Speaker：text
    # 2) [Speaker] text
    speaker_colon = re.compile(r"^\s*(?P<speaker>[^:：]{1,80})\s*[:：]\s*(?P<text>.+?)\s*$")
    speaker_bracket = re.compile(r"^\s*\[(?P<speaker>[^\]]{1,80})\]\s*(?P<text>.+?)\s*$")

    for raw_line in text.splitlines():
        line = raw_line.rstrip("\n")
        if not line.strip():
            continue
        if line.lstrip().startswith(("#", "//")):
            continue

        m = speaker_colon.match(line) or speaker_bracket.match(line)
        if m:
            flush()
            current_speaker = m.group("speaker").strip()
            current_lines = [m.group("text").strip()]
            continue

        # Treat indented lines as continuations to avoid silently dropping text.
        if current_speaker and (raw_line.startswith(" ") or raw_line.startswith("\t")):
            current_lines.append(line.strip())
            continue

        raise ValueError(
            "Could not parse dialog line. Expected 'Speaker: text' or '[Speaker] text'; continuation lines must be indented:\n"
            + line
        )

    flush()
    return utterances


def run(cmd: list[str], dry_run: bool) -> None:
    _eprint("+", " ".join(shlex.quote(c) for c in cmd))
    if dry_run:
        return
    subprocess.run(cmd, check=True)


def ensure_ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found. Install ffmpeg to concatenate segment MP3 files.")
    return ffmpeg


def concat_mp3(ffmpeg: str, inputs: list[Path], output: Path, reencode: bool, dry_run: bool) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    concat_list = output.parent / (output.stem + ".concat.txt")
    # ffmpeg concat demuxer expects one `file 'path'` entry per line.
    concat_list.write_text(
        "\n".join(f"file {shlex.quote(str(p.resolve()))}" for p in inputs) + "\n",
        encoding="utf-8",
    )
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_list)]
    if reencode:
        cmd += ["-c:a", "libmp3lame", "-q:a", "2"]
    else:
        cmd += ["-c", "copy"]
    cmd += [str(output)]
    run(cmd, dry_run=dry_run)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Use r9s audio speech to turn multi-speaker dialog into a single MP3 with automatic or manual voice assignment."
    )
    parser.add_argument("-i", "--input", help="Path to the dialog text file. Reads from stdin if omitted.")
    parser.add_argument("-o", "--output", required=True, help="Output MP3 path, for example out.mp3.")
    parser.add_argument(
        "-m",
        "--model",
        default="speech-2.6-turbo",
        help="TTS model to use. Default: speech-2.6-turbo.",
    )
    parser.add_argument(
        "--voice-map",
        help='JSON file such as { "Speaker": "nova" }. Voice must be one of alloy/echo/fable/onyx/nova/shimmer.',
    )
    parser.add_argument(
        "--voice",
        action="append",
        default=[],
        help='Override a speaker voice. Repeatable, for example --voice "Alice=nova".',
    )
    parser.add_argument("--speed", type=float, help="Speech speed, from 0.25 to 4.0, passed to r9s audio speech -s.")
    parser.add_argument(
        "--keep-chunks",
        action="store_true",
        help="Keep synthesized segment MP3 files instead of deleting the temporary directory.",
    )
    parser.add_argument(
        "--tmpdir",
        default=None,
        help="Temporary directory. Default: <output>.chunks/",
    )
    parser.add_argument(
        "--no-reencode",
        action="store_true",
        help="Concatenate without re-encoding by using -c copy. Faster, but more likely to fail if chunk encodings differ.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the r9s and ffmpeg commands without executing them. Useful for validating the workflow before using an API key.",
    )
    parser.add_argument(
        "--r9s-bin",
        default=os.environ.get("R9S_BIN", "r9s"),
        help="r9s executable name or path. Default: r9s. Can be overridden with env R9S_BIN.",
    )
    args = parser.parse_args(argv)

    raw = Path(args.input).read_text(encoding="utf-8") if args.input else sys.stdin.read()
    utterances = parse_dialog(raw)
    if not utterances:
        _eprint("No dialog content was parsed.")
        return 2

    output = Path(args.output)
    tmpdir = Path(args.tmpdir) if args.tmpdir else output.with_suffix("").with_name(output.stem + ".chunks")
    tmpdir.mkdir(parents=True, exist_ok=True)

    voice_map = load_voice_map(args.voice_map)
    voice_map.update(parse_kv_list(args.voice))

    chunk_paths: list[Path] = []
    try:
        for idx, u in enumerate(utterances, start=1):
            speaker = u.speaker.strip()
            voice = voice_map.get(speaker) or choose_voice(speaker)
            safe_speaker = re.sub(r"[^0-9A-Za-z_-]+", "_", speaker)[:24]
            safe_speaker = safe_speaker.strip("_") or "speaker"
            chunk = tmpdir / f"{idx:04d}_{safe_speaker}.mp3"
            cmd = [
                args.r9s_bin,
                "audio",
                "speech",
                u.text,
                "-o",
                str(chunk),
                "-m",
                args.model,
                "-v",
                voice,
                "-f",
                "mp3",
            ]
            if args.speed is not None:
                cmd += ["-s", str(args.speed)]
            run(cmd, dry_run=args.dry_run)
            chunk_paths.append(chunk)

        ffmpeg = ensure_ffmpeg()
        concat_mp3(
            ffmpeg,
            chunk_paths,
            output,
            reencode=not args.no_reencode,
            dry_run=args.dry_run,
        )
    finally:
        if not args.keep_chunks:
            shutil.rmtree(tmpdir, ignore_errors=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
