"""Turning Claude Code over to Copilot and back: --enable, --disable, --status.

--enable writes a few keys into the "env" block of Claude Code's settings.json and remembers
what each key held before; --disable puts those values back (or removes the keys). Every
write first copies settings.json to settings.json.bak-<time>.
"""
import json
import time
from pathlib import Path

import click

from . import autostart, proxy
from .paths import STATE, TOKEN, load_state, master_key, save_state, write_private
from .profiles import autostart as autostart_wanted
from .profiles import profile_env, role_label

# Always written while enabled; every other key (roles, env:) depends on the profile.
CONNECTION = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN")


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

    The profile is checked before anything changes. Each key's value from before claude-copilot
    first wrote it is kept in state.json; a key the new profile leaves out goes back to it.
    """
    if not TOKEN.exists():
        raise click.ClickException(f"no Copilot login at {TOKEN}; run claude-copilot --login first")
    name, models, extra = profile_env(profile)
    want_autostart = autostart_wanted()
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
    previous = state.setdefault("previous", {})
    restore(env, previous, [k for k in previous if k not in CONNECTION])  # undo the last profile
    writes = {"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{port}", "ANTHROPIC_AUTH_TOKEN": master_key(),
              **models, **extra}
    for key in writes:
        previous.setdefault(key, env.get(key))  # first time we touch it: remember the user's value
    env.update(writes)
    write_settings(settings, data)
    switched = state.get("profile") not in (None, name)
    state["profile"] = name
    save_state(state)
    click.echo(f"{'switched to' if switched else 'Claude Code now uses'} profile '{name}' ({settings}):")
    for key, model in models.items():
        click.echo(f"  {role_label(key):<17} {model}")
    for key, value in extra.items():
        click.echo(f"  {'env':<17} {key}={value}")
    if want_autostart:
        autostart.install()
    else:
        autostart.remove()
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
    autostart.remove()
    STATE.unlink()


def start() -> None:
    """Bring the proxy back if claude-copilot is enabled but nothing answers (run at login)."""
    state = load_state()
    if not state.get("enabled"):
        click.echo("not enabled; nothing to start")
        return
    if proxy.healthy(state["port"]):
        click.echo(f"proxy already answering on 127.0.0.1:{state['port']}")
        return
    state["pid"] = proxy.start(state["port"])
    save_state(state)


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
    if not proxy.healthy(state["port"]):
        click.echo("Claude Code can't reach Copilot until the proxy runs: claude-copilot --start")
