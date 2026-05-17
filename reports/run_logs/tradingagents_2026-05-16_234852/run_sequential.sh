#!/usr/bin/env bash
set -u
cd /Users/coenkuijpers/projects/TradingAgents
export PATH="$HOME/.lmstudio/bin:$PATH"
TODAY="2026-05-16"
TICKERS=(META PLTR TSLA AMZN)
COMMON=(--headless --date "$TODAY" --analysts "market,social,news,fundamentals" --research-depth 5 --llm-provider lmstudio --quick-thinker "qwen3.5-122b-a10b" --deep-thinker "qwen3.5-122b-a10b" --output-language English)
status=0
for T in "${TICKERS[@]}"; do
  echo "===== $(date -u '+%Y-%m-%dT%H:%M:%SZ') START $T ====="
  echo "COMMAND: .venv/bin/python -m cli.main analyze ${COMMON[*]} --ticker $T"
  .venv/bin/python -m cli.main analyze "${COMMON[@]}" --ticker "$T"
  rc=$?
  echo "===== $(date -u '+%Y-%m-%dT%H:%M:%SZ') END $T exit=$rc ====="
  if [ "$rc" -ne 0 ]; then
    status=$rc
  fi
  # Continue to the next ticker only after the current process has fully exited.
done
exit "$status"
