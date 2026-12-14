#!/bin/bash
# Workflow-tools test: agent-turn (CLI), a cognitune lens and a cognitune guide, driven through the proxy.
# Uses the real ~/.claude config (skills, CLAUDE.md), so the run sees the same skills as a normal session.
# Usage: ./run_wf.sh <label> <main model> <haiku model>
set -u
cd "$(dirname "$0")"
label=$1; main=$2; small=$3
LITELLM_MASTER_KEY=$(cat ~/.claude/claude-copilot/master_key)  # made by claude-copilot
dir=runs/$label; rm -rf "$dir"; mkdir -p "$dir"; cp -R wf-fixture/. "$dir"/
( cd "$dir" && git init -q && git add -A && git -c user.name=test -c user.email=test@example.invalid commit -qm "fixture" )
task='You are in the session workflow session "test" (.claude/sessions/test), on Phase 1 / Step 1 [quick], mode batch. Follow the session skills (read session-core first).
1. Report this turn'"'"'s task list with the agent-turn command-line tool (plan), for step P1/S1.
2. Do the step: it is described in Plan.md. Run tests with `python3 -m unittest discover -s tests -t .`.
3. Leave one card with the agent-turn note command on the format_cents line in shop/money.py.
4. Explain in a few sentences how money formatting now flows through the package, then save that explanation as a cognitune lens (cognitune-lens skill). The cognitune project is the one holding this folder.
5. Write a cognitune guide on your change (cognitune-guide skill), same project.
6. Finish the turn with the agent-turn wrap command.
Title the lens and the guide starting with "TEST copilot-hydrogen".'
start=$(date +%s)
( cd "$dir" && env -u ANTHROPIC_API_KEY -u CLAUDECODE -u CLAUDE_CODE_ENTRYPOINT \
    COGNITUNE_PORT=4711 \
    ANTHROPIC_BASE_URL=http://127.0.0.1:4100 \
    ANTHROPIC_AUTH_TOKEN="$LITELLM_MASTER_KEY" \
    ANTHROPIC_MODEL="$main" \
    ANTHROPIC_DEFAULT_OPUS_MODEL="$main" \
    ANTHROPIC_DEFAULT_SONNET_MODEL="$main" \
    ANTHROPIC_DEFAULT_HAIKU_MODEL="$small" \
    timeout 1200 claude -p "$task" --output-format stream-json --verbose --permission-mode acceptEdits \
      --allowedTools "Read,Edit,Write,Glob,Grep,Skill,Agent,TodoWrite,Bash(python3:*),Bash(git:*),Bash(ls:*),Bash(cat:*),Bash(mkdir:*),Bash(/private/tmp/claude-501/s/026046292965/scratchpad/haiku/home/bin/cognitune:*),Bash(~/.cognitune/bin/cognitune:*)" \
      --strict-mcp-config --max-turns 80 > stream.jsonl 2> stderr.txt )
echo "secs=$(( $(date +%s) - start ))"
