"""Where claude-copilot keeps its files, and small helpers to read and write them.

Everything lives in one folder, ~/.claude/claude-copilot/ (CLAUDE_COPILOT_HOME changes it):

    profiles.yaml                 the user's profiles (seeded from the packaged example)
    master_key                    the key Claude Code sends to the proxy
    state.json                    only while enabled: profile, port, settings to restore
    models.json                   Copilot's model API answer: models and token limits (a week)
    cli-models.json               the Copilot CLI's model list (--list-models, until --sync)
    proxy.log                     the proxy's output
    github_copilot/access-token   the Copilot login (--login)
"""
import json
import os
import secrets
import sys
from pathlib import Path

HOME = Path(os.getenv("CLAUDE_COPILOT_HOME", Path.home() / ".claude/claude-copilot"))
KEY = HOME / "master_key"
STATE = HOME / "state.json"
LOG = HOME / "proxy.log"
PROFILES = HOME / "profiles.yaml"
MODELS_CACHE = HOME / "models.json"
CLI_MODELS_CACHE = HOME / "cli-models.json"

# LiteLLM reads the Copilot login from GITHUB_COPILOT_TOKEN_DIR; keep it with the rest of our
# files. Set here, at import, so both --login and the proxy we start see the same folder.
TOKEN_DIR = Path(os.getenv("GITHUB_COPILOT_TOKEN_DIR", HOME / "github_copilot"))
os.environ["GITHUB_COPILOT_TOKEN_DIR"] = str(TOKEN_DIR)
TOKEN = TOKEN_DIR / "access-token"

# uv installs LiteLLM's command next to this tool's own Python.
LITELLM = Path(sys.executable).parent / "litellm"


def write_private(path: Path, text: str) -> None:
    """Write text to a file only the owner can read, replacing it in one step.

    The new content goes to a temporary file first, so a crash never leaves a half-written file.
    """
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    tmp.replace(path)


def master_key() -> str:
    """The key clients send to the proxy; a random one is made on first use."""
    if not KEY.exists():
        write_private(KEY, "sk-" + secrets.token_hex(32) + "\n")
    return KEY.read_text().strip()


def load_state() -> dict:
    """What --enable recorded (empty when disabled)."""
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(state: dict) -> None:
    write_private(STATE, json.dumps(state, indent=1))
