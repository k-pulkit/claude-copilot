#!/bin/bash
# Harder Claude Code test: multi-file fixes, a refactor, a new feature, and a subagent.
# Usage: ./run_hard.sh <label> <main model> <haiku model> [mapper]
# Results: runs/<label>/ (stream.jsonl, hidden.txt) and a JSON summary on stdout.
set -u
cd "$(dirname "$0")"
label=$1; main=$2; small=$3; mapper=${4:-}  # 4th arg "mapper": a custom subagent pinned to the haiku role
LITELLM_MASTER_KEY=$(cat ~/.claude/claude-copilot/master_key)  # made by claude-copilot
dir=runs/$label; rm -rf "$dir"; mkdir -p "$dir"; cp -R fixture2/. "$dir"/
task='This repo is a small shop package (shop/) with tests in tests/. Run tests with `python3 -m unittest discover -s tests -t .`
1. First use the Explore subagent to map the package: list each module and every place that formats money as a dollar string.
2. Fix the bugs that make the current tests fail. Do not change existing tests.
3. Refactor: create shop/money.py with format_cents(cents) -> str, e.g. format_cents(1234) == "$12.34", and use it everywhere money is formatted so no other module does its own dollar formatting.
4. Add Cart.apply_coupon(code): "SAVE10" gives 10% off the subtotal; "BULK" gives $5.00 off when the cart holds 10 or more items in total; any other code raises ValueError. Add tests for each case.
5. Run all tests and report the result.'
extra=()
if [ "$mapper" = mapper ]; then
  task=${task/use the Explore subagent/use the mapper subagent}
  extra=(--agents '{"mapper":{"description":"Read-only code mapper: lists modules and finds code patterns.","prompt":"You map code read-only and report file:line findings concisely.","tools":["Read","Glob","Grep"],"model":"haiku"}}')
fi
start=$(date +%s)
( cd "$dir" && env -u ANTHROPIC_API_KEY \
    CLAUDE_CONFIG_DIR="$PWD/.claude-config" \
    ANTHROPIC_BASE_URL=http://127.0.0.1:4100 \
    ANTHROPIC_AUTH_TOKEN="$LITELLM_MASTER_KEY" \
    ANTHROPIC_MODEL="$main" \
    ANTHROPIC_DEFAULT_OPUS_MODEL="$main" \
    ANTHROPIC_DEFAULT_SONNET_MODEL="$main" \
    ANTHROPIC_DEFAULT_HAIKU_MODEL="$small" \
    timeout 900 claude -p "$task" --output-format stream-json --verbose --permission-mode acceptEdits \
      --allowedTools "Read,Edit,Write,Glob,Grep,Task,Agent,TodoWrite,Bash(python3 -m unittest*)" \
      --strict-mcp-config --max-turns 60 "${extra[@]}" > stream.jsonl 2> stderr.txt )
secs=$(( $(date +%s) - start ))
( cd "$dir" && python3 -m unittest discover -s tests -t . > own.txt 2>&1 ); own=$?
( cd "$dir" && cp ../../hidden/test_hidden.py tests/zz_hidden_check.py && python3 -m unittest tests.zz_hidden_check > hidden.txt 2>&1 ); hid=$?
python3 - "$dir" "$label" "$secs" "$own" "$hid" <<'PY'
import json, sys, re, collections
d, label, secs, own, hid = sys.argv[1:]
tools = collections.Counter(); res = {}; errs = 0
for line in open(f"{d}/stream.jsonl"):
    try: e = json.loads(line)
    except Exception: continue
    if e.get("type") == "assistant":
        for c in e["message"].get("content", []):
            if c.get("type") == "tool_use": tools[c["name"]] += 1
    if e.get("type") == "user":
        for c in (e.get("message", {}).get("content") or []):
            if isinstance(c, dict) and c.get("is_error"): errs += 1
    if e.get("type") == "result": res = e
h = open(f"{d}/hidden.txt").read()
fails = re.findall(r"^(?:FAIL|ERROR): (\w+)", h, re.M)
ran = re.search(r"Ran (\d+)", h)
own_ran = re.search(r"Ran (\d+)", open(f"{d}/own.txt").read())
usage = {m: {"in": u.get("inputTokens",0)+u.get("cacheReadInputTokens",0)+u.get("cacheCreationInputTokens",0),
             "cached": u.get("cacheReadInputTokens",0), "out": u.get("outputTokens",0)}
         for m, u in (res.get("modelUsage") or {}).items()}
print(json.dumps({"label": label, "own_tests_pass": own == "0", "own_tests_ran": own_ran.group(1) if own_ran else None,
  "hidden_pass": f"{int(ran.group(1)) - len(fails)}/{ran.group(1)}" if ran else "did not run", "hidden_failed": fails,
  "turns": res.get("num_turns"), "error": res.get("is_error"), "subtype": res.get("subtype"), "secs": int(secs),
  "tool_calls": dict(tools), "tool_errors": errs, "usage": usage}, indent=1))
PY
