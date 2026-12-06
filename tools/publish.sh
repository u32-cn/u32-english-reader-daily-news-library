#!/usr/bin/env bash
# 校验 -> 提交 -> 推送。无改动时安静退出。
set -euo pipefail

REPO="${REPO:-$HOME/repos/u32-english-reader-daily-news-library}"
cd "$REPO"
mkdir -p "$HOME/logs/u32-daily-news"
LOG="$HOME/logs/u32-daily-news/$(date +%Y-%m).log"

# 凭据：优先用环境变量，其次读本机私有 env 文件（不进仓库，权限 600）
if [[ -z "${MIMO_API_KEY:-}" && -f "$HOME/.config/u32-daily-news.env" ]]; then
  # shellcheck disable=SC1091
  . "$HOME/.config/u32-daily-news.env"
fi

{
  echo "===== $(date -Iseconds) publish start ====="
  # 给新文章补逐句音频；没有 MIMO_API_KEY 就跳过，不阻塞发布
  if [[ -n "${MIMO_API_KEY:-}" ]]; then
    python3 tools/gen_audio.py --all || echo "WARN gen_audio failed, continue without audio"
  else
    echo "no MIMO_API_KEY, skip audio"
  fi
  python3 tools/validate.py --write
  if [[ -z "$(git status --porcelain)" ]]; then
    echo "no changes, skip commit"
    echo "===== $(date -Iseconds) publish done (noop) ====="
    exit 0
  fi
  git add -A
  git commit -m "news: $(date +%F) 每日推送"
  git push
  echo "===== $(date -Iseconds) publish done ====="
} 2>&1 | tee -a "$LOG"
