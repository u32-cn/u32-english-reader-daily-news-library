#!/usr/bin/env python3
"""给每日新闻库的文章逐句生成朗读音频，并回写 sentences[].audio。

用法:
  $env:MIMO_API_KEY="sk-..."        # Windows PowerShell
  python tools/gen_audio.py --all          # 扫全库，缺什么补什么（幂等）
  python tools/gen_audio.py --all --force  # 全部重做
  python tools/gen_audio.py docs/library/2026/12/2026-12-06-02-ai-quantum-security.json

做法:
  en（先套 pronunciation 读音替换）→ MiMo mimo-v2.5-tts（voice=Mia）→ WAV
  → ffmpeg 裁首尾静音 → mp3 32 kbps 单声道 22.05 kHz → audio/<文章名>/NNN.mp3
  → 回写 audio 字段（相对文章 JSON 的路径）。

只追加 audio 键，en/zh/words/explanation 一律不动。mp3 已存在且字段已写就跳过，
中途失败可直接重跑。单句多次失败只记日志、不写字段，阅读器会自动回退系统语音。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

API_URL = "https://api.xiaomimimo.com/v1/chat/completions"
MODEL = "mimo-v2.5-tts"
VOICE = "Mia"
STYLE = ("Clear, natural English narrator for English learners. "
         "Calm, warm, moderate pace, precise articulation.")
DOCS = Path(__file__).resolve().parent.parent / "docs"
RETRIES = 3
TIMEOUT = 180


def log(msg: str) -> None:
    print(msg, flush=True)


def apply_pron(text: str, table: dict) -> str:
    """与阅读器同规则：整词、忽略大小写、长词优先。"""
    if not table:
        return text
    keys = sorted(table, key=len, reverse=True)
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in keys) + r")\b", re.IGNORECASE)
    lookup = {k.lower(): v for k, v in table.items()}
    return pattern.sub(lambda m: lookup[m.group(0).lower()], text)


def synth(text: str, api_key: str, voice: str) -> bytes:
    body = {
        "model": MODEL,
        "messages": [
            {"role": "user", "content": STYLE},
            {"role": "assistant", "content": text},
        ],
        "audio": {"format": "wav", "voice": voice},
    }
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key},
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    raw = data["choices"][0]["message"]["audio"]["data"]
    return base64.b64decode(raw)


def to_mp3(wav: bytes, out: Path, bitrate: str) -> None:
    wav_path = out.with_suffix(".src.wav")
    wav_path.write_bytes(wav)
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error", "-i", str(wav_path),
                "-af",
                "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,"
                "areverse,"
                "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,"
                "areverse",
                "-ac", "1", "-ar", "22050", "-c:a", "libmp3lame", "-b:a", bitrate,
                str(out),
            ],
            check=True,
        )
    finally:
        wav_path.unlink(missing_ok=True)


def make_one(article: dict, idx: int, api_key: str, voice: str, bitrate: str, force: bool) -> str:
    """返回状态：ok（新生成）/ skip（已有）/ fail"""
    rel = f"audio/{article['stem']}/{idx + 1:03d}.mp3"
    out = article["path"].parent / rel
    sent = article["sentences"][idx]
    if not force and out.exists():
        # 音频在，只缺字段：补字段，不重复合成
        if sent.get("audio") != rel:
            sent["audio"] = rel
        return "skip"
    text = apply_pron(sent["en"], article["pron"])
    last_err = None
    for attempt in range(1, RETRIES + 1):
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            to_mp3(synth(text, api_key, voice), out, bitrate)
            sent["audio"] = rel
            return "ok"
        except (urllib.error.URLError, urllib.error.HTTPError, KeyError, ValueError, OSError,
                subprocess.CalledProcessError) as exc:  # noqa: BLE001
            last_err = exc
            wait = 2 ** attempt
            log(f"  ! {article['stem']} #{idx + 1} 第 {attempt} 次失败：{exc}，{wait}s 后重试")
            time.sleep(wait)
    log(f"  x {article['stem']} #{idx + 1} 放弃：{last_err}")
    return "fail"


def load_article(path: Path) -> dict | None:
    text = path.read_bytes().decode("utf-8")      # 保留原始换行，不交给 universal newlines
    data = json.loads(text)
    sentences = data.get("sentences")
    if not isinstance(sentences, list) or not sentences:
        log(f"skip {path}: 没有 sentences")
        return None
    return {
        "path": path,
        "stem": path.stem,
        "sentences": sentences,
        "pron": data.get("pronunciation") or {},
        "raw": data,
        "text": text,
        "nl": "\r\n" if "\r\n" in text else "\n",
    }


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    """返回 sentences 数组里每个顶层对象的 (start, end) 下标，end 指向 '}'。"""
    at = text.find('"sentences"')
    if at < 0:
        raise ValueError("找不到 sentences")
    start = text.find("[", at)
    spans: list[tuple[int, int]] = []
    depth = 0
    obj_start = -1
    in_str = False
    esc = False
    for i in range(start + 1, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                obj_start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                spans.append((obj_start, i))
        elif ch == "]" and depth == 0:
            break
    return spans


def insert_audio(text: str, rels: list[str | None], nl: str) -> str:
    """按原文格式插入 "audio" 字段，不改动其余任何字符。"""
    spans = _sentence_spans(text)
    if len(spans) != len(rels):
        raise ValueError(f"句子对象 {len(spans)} 个，audio 计划 {len(rels)} 条，不匹配")
    for (s, e), rel in reversed(list(zip(spans, rels))):
        if not rel:
            continue
        chunk = text[s:e]
        val = '"audio": ' + json.dumps(rel, ensure_ascii=False)
        if re.search(r'"audio"\s*:', chunk):
            # 已有字段：只换值，避免重复插入
            chunk = re.sub(r'"audio"\s*:\s*"[^"]*"', val, chunk, count=1)
            text = text[:s] + chunk + text[e:]
            continue
        line_start = text.rfind(nl, 0, e) + len(nl)
        close_indent = text[line_start:e]
        if close_indent.strip():
            close_indent = ""
        prop_indent = close_indent + "  "
        snippet = "," + nl + prop_indent + val
        # 插在「闭合括号所在行」的换行之前，最后一个属性后面直接跟逗号
        pos = line_start - len(nl)
        text = text[:pos] + snippet + text[pos:]
    return text


def save_article(article: dict) -> None:
    rels = [s.get("audio") or None for s in article["sentences"]]
    if not any(rels):
        return
    new_text = insert_audio(article["text"], rels, article["nl"])
    json.loads(new_text)                     # 写盘前先验证
    article["path"].write_bytes(new_text.encode("utf-8"))
    article["text"] = new_text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", help="文章 JSON 路径；留空配合 --all 扫全库")
    ap.add_argument("--all", action="store_true", help="扫描 docs/library 下所有文章")
    ap.add_argument("--force", action="store_true", help="已有音频也重做")
    ap.add_argument("--voice", default=VOICE)
    ap.add_argument("--bitrate", default="32k")
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--api-key", default=os.environ.get("MIMO_API_KEY", ""))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not shutil.which("ffmpeg"):
        log("找不到 ffmpeg，先安装再跑。")
        return 2

    paths: list[Path] = []
    if args.all:
        paths += sorted(p for p in (DOCS / "library").rglob("*.json") if p.name != "index.json")
    paths += [Path(p) for p in args.files]
    paths = [p for p in paths if p.name != "index.json" and p.exists()]
    if not paths:
        log("没有找到文章 JSON。")
        return 2

    articles = [a for a in (load_article(p) for p in paths) if a]
    total = sum(len(a["sentences"]) for a in articles)
    log(f"文章 {len(articles)} 篇，句子 {total} 句；voice={args.voice} bitrate={args.bitrate}")
    if args.dry_run:
        return 0
    if not args.api_key:
        log("缺少 API Key：设置环境变量 MIMO_API_KEY 或传 --api-key。")
        return 2

    stats = {"ok": 0, "skip": 0, "fail": 0}
    t0 = time.time()
    for a in articles:
        before = {"ok": 0, "skip": 0, "fail": 0}
        todo = list(range(len(a["sentences"])))
        if args.concurrency <= 1:
            results = [make_one(a, i, args.api_key, args.voice, args.bitrate, args.force) for i in todo]
        else:
            results = []
            with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
                futs = [pool.submit(make_one, a, i, args.api_key, args.voice, args.bitrate, args.force) for i in todo]
                for f in as_completed(futs):
                    results.append(f.result())
        for r in results:
            stats[r] += 1
            before[r] += 1
        save_article(a)   # 只写回 audio 字段
        log(f"{a['stem']}: ok {before['ok']} / skip {before['skip']} / fail {before['fail']}")
        for i, s in enumerate(a["sentences"]):
            if not s.get("audio"):
                log(f"  · 第 {i + 1} 句仍无音频：{s['en'][:60]}")

    size = sum(p.stat().st_size for p in (DOCS / "library").rglob("audio/*/*.mp3"))
    log(f"\n完成：ok {stats['ok']}，skip {stats['skip']}，fail {stats['fail']}，"
        f"耗时 {time.time() - t0:.1f}s，音频总体积 {size / 1024 / 1024:.2f} MB")
    return 0 if stats["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
