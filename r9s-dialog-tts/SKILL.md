---
name: r9s-dialog-tts
description: 使用 `r9s audio speech -m speech-2.6-turbo`（或其它 TTS 模型）把“多角色对话文本”按 speaker 自动/手动选择音色（alloy/echo/fable/onyx/nova/shimmer），分段合成并用 ffmpeg 拼接为单个 mp3。适用于：播客/剧本/客服对话/旁白+人物对白等需要“一份文本→一条完整音频”的场景。
---

# r9s 多人对话 TTS（单文件 mp3）

## Overview

把带 speaker 的对话文本切成多段，逐段调用 `r9s audio speech` 合成，并拼成一个最终 mp3；支持对每个 speaker 指定或自动分配音色。

## Workflow

### 1) 准备对话文本

按 `Speaker: text` 或 `[Speaker] text` 编写，详见 `references/dialog-format.md`。

### 2) 运行脚本合成并拼接

在仓库根目录执行（输出为单个 mp3）：

```bash
python skills/r9s-dialog-tts/scripts/dialog_tts.py -i dialog.txt -o out.mp3
```

指定模型（默认 `speech-2.6-turbo`）：

```bash
python skills/r9s-dialog-tts/scripts/dialog_tts.py -i dialog.txt -o out.mp3 -m speech-2.6-turbo
```

### 3) 控制音色（可选）

自动分配：脚本会对每个 speaker 做稳定分配（同名 speaker 每次一致），`旁白/narrator` 默认用 `fable`，`系统/system` 默认用 `alloy`。

手动覆盖（推荐用于固定角色音色）：

```bash
python skills/r9s-dialog-tts/scripts/dialog_tts.py -i dialog.txt -o out.mp3 \
  --voice "Alice=nova" --voice "Bob=onyx" --voice "旁白=fable"
```

或用 `--voice-map`（JSON：`{ "Alice": "nova" }`）。

### 4) 常见问题

- 依赖：需要本机可用的 `r9s` 命令，以及 `ffmpeg`（用于把多段 mp3 拼为单个 mp3）。
- 如果你想保留每段音频用于检查：加 `--keep-chunks`。
- 如果暂时没有 `R9S_API_KEY` 想先检查拆分/音色/命令是否正确：加 `--dry-run`。
