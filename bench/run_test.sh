#!/bin/bash
# One Claude Code tool-use test through the proxy.
# Usage: ./run_test.sh <label> <main model> <haiku model>
# Copies fixture/ to runs/<label>/, asks Claude Code to fix and extend it, then checks the tests.
set -u
cd "$(dirname "$0")"
label=$1; main=$2; small=$3
LITELLM_MASTER_KEY=$(cat ~/.claude/claude-copilot/master_key)  # made by claude-copilot
dir=runs/$label; rm -rf "$dir"; mkdir -p "$dir"; cp fixture/*.py "$dir"/
task='calc.py has a bug that makes test_average fail, and safe_divide does not do what its docstring says. Run the tests with `python3 -m unittest -v`, fix both problems in calc.py, add a test for safe_divide(5, 0) to test_calc.py, then run the tests again and report the result.'
start=$(date +%s)
( cd "$dir" && env -u ANTHROPIC_API_KEY \
    CLAUDE_CONFIG_DIR="$PWD/.claude-config" \
    ANTHROPIC_BASE_URL=http://127.0.0.1:4100 \
    ANTHROPIC_AUTH_TOKEN="$LITELLM_MASTER_KEY" \
    ANTHROPIC_MODEL="$main" \
    ANTHROPIC_DEFAULT_OPUS_MODEL="$main" \
    ANTHROPIC_DEFAULT_SONNET_MODEL="$main" \
    ANTHROPIC_DEFAULT_HAIKU_MODEL="$small" \
    timeout 600 claude -p "$task" --output-format json --permission-mode acceptEdits \
      --allowedTools "Read,Edit,Write,Glob,Grep,Bash(python3 -m unittest*)" \
      --strict-mcp-config --max-turns 30 > result.json 2> stderr.txt )
secs=$(( $(date +%s) - start ))
( cd "$dir" && python3 -m unittest -q > check.txt 2>&1 ); ok=$?
python3 - "$dir" "$label" "$secs" "$ok" <<'PY'
import json, sys, re
d, label, secs, ok = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
try: r = json.load(open(f"{d}/result.json"))
except Exception as e: r = {"is_error": True, "result": f"no json: {e}"}
tests = open(f"{d}/test_calc.py").read()
added = "5, 0" in tests or "5,0" in tests
ran = re.search(r"Ran (\d+) test", open(f"{d}/check.txt").read())
usage = {m: (u.get("inputTokens",0)+u.get("cacheReadInputTokens",0)+u.get("cacheCreationInputTokens",0), u.get("outputTokens",0), u.get("cacheReadInputTokens",0)) for m,u in (r.get("modelUsage") or {}).items()}
print(json.dumps({"label": label, "tests_pass": ok == "0", "tests_ran": ran.group(1) if ran else None,
  "zero_div_test_added": added, "turns": r.get("num_turns"), "error": r.get("is_error"), "secs": int(secs),
  "usage(in,out,cache_read)": usage, "reply": (r.get("result") or "")[:300]}, indent=1))
PY
