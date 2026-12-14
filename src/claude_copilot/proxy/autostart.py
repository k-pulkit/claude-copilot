"""Restart the proxy at login, so Claude Code keeps working after a reboot (macOS only).

While enabled with `autostart: true` in profiles.yaml, a launchd agent in ~/Library/LaunchAgents
runs `claude-copilot --start` at each login. --start brings the proxy back only if claude-copilot
is still enabled, so a stale agent does nothing. --disable removes the agent.
"""
import os
import plistlib
import subprocess
import sys
from pathlib import Path

import click

from ..paths import HOME, LOG

LABEL = "io.github.k-pulkit.claude-copilot"


def agent_file() -> Path:
    return Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def install() -> None:
    """Write the login agent (it runs at the next login; the proxy is already running now)."""
    if sys.platform != "darwin":
        click.echo("autostart: only on macOS; skipped")
        return
    exe = Path(sys.argv[0]).absolute()  # the uv link in ~/.local/bin, so a reinstall keeps working
    plist = {
        "Label": LABEL,
        "ProgramArguments": [str(exe), "--start"],
        "EnvironmentVariables": {"CLAUDE_COPILOT_HOME": str(HOME)},
        "RunAtLoad": True,
        "AbandonProcessGroup": True,  # keep the proxy running after --start exits
        "StandardOutPath": str(LOG),
        "StandardErrorPath": str(LOG),
    }
    path = agent_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    new = plistlib.dumps(plist)
    if not path.exists() or path.read_bytes() != new:
        path.write_bytes(new)
        click.echo(f"autostart: the proxy will restart at login ({path})")


def remove() -> None:
    """Remove the login agent, if there is one."""
    path = agent_file()
    if path.exists():
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
        path.unlink()
        click.echo("autostart: removed the login agent")
