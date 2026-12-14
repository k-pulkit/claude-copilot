"""Turning Claude Code over to Copilot and back: --enable, --disable, --status.

--enable writes a few keys into the "env" block of Claude Code's settings.json and remembers
what each key held before; --disable puts those values back (or removes the keys). Every
write first copies settings.json to settings.json.bak-<time>.
"""
import json
import time
from pathlib import Path

import click

from . import proxy
from .paths import STATE, TOKEN, load_state, master_key, save_state, write_private
from .profiles import ROLES, profile_env, role_label

# Every settings key this tool may write; their values before --enable are kept to restore.
MANAGED = ["ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", *ROLES.values()]


def read_settings(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def write_settings(path: Path, data: dict) -> None:
    """Back up the settings file, then replace it."""
    if path.exists():
        write_private(path.with_name(f"{path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}"), path.read_text())
    write_private(path, json.dumps(data, indent=2) + "\n")


def restore(env: dict, previous: dict, keys) -> None:
    """Put keys back to their values before --enable (None: the key was not there)."""
    for key in keys:
        old = previous.get(key)
        if old is None:
            env.pop(key, None)
        else:
            env[key] = old


def enable(port: int, settings: Path, profile: str | None) -> None:
    """Start the proxy and apply a profile; when already enabled, switch to the profile.

    The profile is checked before anything changes. A role the new profile leaves out goes
    back to its value from before the first --enable.
    """
    if not TOKEN.exists():
        raise click.ClickException(f"no Copilot login at {TOKEN}; run claude-copilot --login first")
    name, models = profile_env(profile)
    state = load_state()
    if state.get("enabled"):
        if Path(state["settings"]) != settings or state["port"] != port:
            raise click.ClickException(
                f"enabled on {state['settings']} (port {state['port']}); "
                "run claude-copilot --disable before changing --settings or --port")
        if not proxy.healthy(port):
            state["pid"] = proxy.start(port)
    else:
        state = {"enabled": True, "pid": proxy.start(port), "port": port, "settings": str(settings)}
    data = read_settings(settings)
    env = data.setdefault("env", {})
    if "previous" not in state:
        state["previous"] = {k: env.get(k) for k in MANAGED}
    restore(env, state["previous"], ROLES.values())
    env.update({"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{port}", "ANTHROPIC_AUTH_TOKEN": master_key(), **models})
    write_settings(settings, data)
    switched = state.get("profile") not in (None, name)
    state["profile"] = name
    save_state(state)
    click.echo(f"{'switched to' if switched else 'Claude Code now uses'} profile '{name}' ({settings}):")
    for key, model in models.items():
        click.echo(f"  {role_label(key):<17} {model}")
    click.echo("Open a new Claude Code session to use it.")


def disable() -> None:
    """Restore every settings key --enable changed, then stop the proxy if --enable started it."""
    state = load_state()
    if not state.get("enabled"):
        raise click.ClickException("not enabled (nothing to restore)")
    settings = Path(state["settings"])
    data = read_settings(settings)
    env = data.get("env", {})
    restore(env, state["previous"], state["previous"])
    if not env:
        data.pop("env", None)
    write_settings(settings, data)
    click.echo(f"restored Claude Code settings ({settings})")
    proxy.stop(state.get("pid"))
    STATE.unlink()


def status() -> None:
    """Print the login, the active profile and whether the proxy answers."""
    state = load_state()
    click.echo(f"Copilot login: {'yes' if TOKEN.exists() else 'no (run --login)'}")
    if not state.get("enabled"):
        click.echo("disabled")
        return
    pid = state.get("pid")
    click.echo(f"enabled · profile {state.get('profile', '?')} · settings {state['settings']} · "
               f"proxy 127.0.0.1:{state['port']} {'answering' if proxy.healthy(state['port']) else 'NOT answering'}"
               f"{f' (pid {pid})' if pid else ' (started outside this tool)'}")
