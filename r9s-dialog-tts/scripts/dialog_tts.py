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
            raise ValueError(f"无效的 --voice 参数：{raw!r}，应为 Speaker=voice")
        speaker, voice = raw.split("=", 1)
        speaker = speaker.strip()
        voice = voice.strip()
        if not speaker:
            raise ValueError(f"无效的 --voice 参数（speaker 为空）：{raw!r}")
        if voice not in VOICES:
            raise ValueError(f"无效的 voice：{voice!r}，可选：{', '.join(VOICES)}")
        result[speaker] = voice
    return result


def load_voice_map(path: str | None) -> dict[str, str]:
    if not path:
        return {}
    voice_map_path = Path(path)
    data = json.loads(voice_map_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("--voice-map 必须是 JSON object（{speaker: voice}）")
    result: dict[str, str] = {}
    for k, v in data.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise ValueError("--voice-map 的键和值都必须是字符串")
        if v not in VOICES:
            raise ValueError(f"--voice-map 中 voice 无效：{v!r}（speaker={k!r}）")
        result[k] = v
    return result


def choose_voice(speaker: str) -> str:
    s = speaker.strip().lower()
    if s in {"旁白", "narrator"} or "旁白" in s or "narrator" in s:
        return "fable"
    if "系统" in s or "system" in s:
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

    # 支持：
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

        # 缩进行视为上一句的续写，否则直接报错（避免静默丢行）
        if current_speaker and (raw_line.startswith(" ") or raw_line.startswith("\t")):
            current_lines.append(line.strip())
            continue

        raise ValueError(
            "无法解析的对话行（需要 'Speaker: text' 或 '[Speaker] text'，续行需缩进）：\n"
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
        raise RuntimeError("未找到 ffmpeg：用于把多段 mp3 拼成单个 mp3（请先安装 ffmpeg）。")
    return ffmpeg


def concat_mp3(ffmpeg: str, inputs: list[Path], output: Path, reencode: bool, dry_run: bool) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    concat_list = output.parent / (output.stem + ".concat.txt")
    # ffmpeg concat demuxer: 每行 file 'path'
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
        description="用 r9s audio speech 把多角色对话合成为单个 mp3（按 speaker 自动/手动选音色）。"
    )
    parser.add_argument("-i", "--input", help="对话文本文件路径（不传则从 stdin 读取）")
    parser.add_argument("-o", "--output", required=True, help="输出 mp3 路径（例如 out.mp3）")
    parser.add_argument(
        "-m",
        "--model",
        default="speech-2.6-turbo",
        help="TTS 模型（默认：speech-2.6-turbo）",
    )
    parser.add_argument(
        "--voice-map",
        help="JSON 文件：{ \"Speaker\": \"nova\" }，voice 可选 alloy/echo/fable/onyx/nova/shimmer",
    )
    parser.add_argument(
        "--voice",
        action="append",
        default=[],
        help="覆盖指定 speaker 的音色（可重复）：例如 --voice \"Alice=nova\"",
    )
    parser.add_argument("--speed", type=float, help="语速（0.25~4.0，对应 r9s audio speech -s）")
    parser.add_argument(
        "--keep-chunks",
        action="store_true",
        help="保留分段 mp3（默认会清理临时目录）",
    )
    parser.add_argument(
        "--tmpdir",
        default=None,
        help="临时目录（默认：<output>.chunks/）",
    )
    parser.add_argument(
        "--no-reencode",
        action="store_true",
        help="拼接时不重编码（使用 -c copy；更快但更容易因为编码差异失败）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印将要执行的 r9s/ffmpeg 命令，不实际调用（用于在无 API Key 时检查流程）",
    )
    parser.add_argument(
        "--r9s-bin",
        default=os.environ.get("R9S_BIN", "r9s"),
        help="r9s 可执行文件名或路径（默认：r9s，可用 env R9S_BIN 覆盖）",
    )
    args = parser.parse_args(argv)

    raw = Path(args.input).read_text(encoding="utf-8") if args.input else sys.stdin.read()
    utterances = parse_dialog(raw)
    if not utterances:
        _eprint("未解析到任何对话内容。")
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
