# claude-copilot

Run Claude Code on your GitHub Copilot models. It starts a local LiteLLM proxy (127.0.0.1:4100)
and points Claude Code at it by editing the `env` block of `~/.claude/settings.json`; `--disable`
puts your settings back exactly as they were and stops the proxy.

## Profiles

`~/.claude/claude-copilot/profiles.yaml` (made on first use from `src/claude_copilot/profiles.yaml`)
names the models for each role; a role you leave out keeps Claude Code's default:

| key | what it sets in Claude Code | env variable |
|---|---|---|
| `main` | the model a new session starts with | `ANTHROPIC_MODEL` |
| `opus` / `sonnet` | what "opus" / "sonnet" mean in `/model` and for subagents | `ANTHROPIC_DEFAULT_OPUS_MODEL` / `..._SONNET_MODEL` |
| `haiku` | the small, fast model (background work, haiku subagents) | `ANTHROPIC_DEFAULT_HAIKU_MODEL` |
| `subagent` | one model for every subagent | `CLAUDE_CODE_SUBAGENT_MODEL` |

Shipped profiles (from the tests in `bench/`): `hydrogen` (default: Gemini 4 Hydrogen + Claude Haiku 5.5),
`claude` (Sonnet 5.5 / Opus 5.5 / Haiku 5.5), `cheap` (Haiku 5.5 + MAI Code 2 Flash).

## Install

    uv tool install --editable ~/Dev/claude-copilot

## Use

    claude-copilot --login     # once: GitHub device login for Copilot
    claude-copilot --enable                    # default profile; then open a new Claude Code session
    claude-copilot --enable --profile claude   # switch profile while enabled
    claude-copilot --profiles                  # list profiles and their models
    claude-copilot --status
    claude-copilot --disable

`--port` and `--settings` change the defaults. Files: everything is in `~/.claude/claude-copilot/`:
`profiles.yaml`, the proxy key, the state of `--enable`, `proxy.log` and the Copilot login
(`github_copilot/access-token`).

## bench/

The tests behind the model choice: `run_test.sh` (one small fix), `run_hard.sh` (multi-file
fix, refactor, feature, subagent; hidden checks in `hidden/`), `run_wf.sh` (session workflow
skills, agent-turn and cognitune). They need the proxy on port 4100 (`claude-copilot --enable`,
or `--enable --settings /tmp/x.json` to leave your real settings alone).
