#!/usr/bin/env bash
# Runs one agent: ask.sh STAGE_FOLDER WORK_FOLDER ANSWER_FILE TOOLS
#
# The agent gets the stage's prompt, can only see WORK_FOLDER, can only use
# TOOLS, and must answer in the shape of the stage's schema.json.
set -euo pipefail
[ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}" ] || { echo "::error::Add the CLAUDE_CODE_OAUTH_TOKEN secret first"; exit 1; }
stage=$(realpath "$1"); answer=$(realpath -m "$3")
cd "$2"
# A failure is reported by the stage's check.py, which reads the answer.
claude -p "$(cat "$stage"/prompt*.md)" --json-schema "$(cat "$stage/schema.json")" \
  --model sonnet --tools "$4" --allowedTools "$4" --restricted --safe-mode --strict-mcp-config \
  --max-turns 40 --max-budget-usd 2 --no-session-persistence \
  --output-format json < /dev/null > "$answer" || true
