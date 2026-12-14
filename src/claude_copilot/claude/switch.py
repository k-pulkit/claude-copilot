"""Turning Claude Code over to Copilot and back: --enable, --disable, --status.

--enable writes a few keys into the "env" block of Claude Code's settings.json and remembers
what each key held before; --disable puts those values back (or removes the keys). Every
write first copies settings.json to settings.json.bak-<time>.

A direct profile (one that sets ANTHROPIC_BASE_URL itself) needs no proxy: switching to it
stops the proxy this tool started, and switching back starts it again.
"""
import json
import time
from pathlib import Path

import click

from ..paths import LOG, STATE, TOKEN, load_state, master_key, save_state, write_private
from ..copilot import catalog
from ..proxy import autostart
from ..proxy import server as proxy
from .profiles import autostart as autostart_wanted
from .profiles import ca_bundle, print_env, profile_env, resolve


# The window Claude Code assumes for a model name it doesn't know (otherwise 1M tokens), and
# the most it lets the model write per reply. --enable sets both from Copilot's limits.
WINDOW = "CLAUDE_CODE_MAX_CONTEXT_TOKENS"
OUTPUT = "CLAUDE_CODE_MAX_OUTPUT_TOKENS"

# Claude Code's auto permission mode checks each action on Anthropic's server, which a Copilot
# proxy never reaches, so every checked action is refused. These make Claude Code run the check
# itself, on a cheap Claude model (the sonnet alias it would use otherwise may be auto or a
# non-Claude model, which Claude Code doesn't support for the check).
AUTO_SERVER = "CLAUDE_CODE_AUTO_MODE_SERVER"
AUTO_MODEL = "CLAUDE_CODE_AUTO_MODE_MODEL"
CHECKER = "claude-haiku-5.5"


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
    name, models, extra, connection = profile_env(profile)
    extra, connection = resolve(extra, f"profile '{name}'"), resolve(connection, f"profile '{name}'")
    for key, value in (connection or {}).items():
        if value and value.startswith("your-"):
            raise click.ClickException(f"profile '{name}': put your real {key} in profiles.yaml first")
    if not connection and not TOKEN.exists():
        raise click.ClickException(f"no Copilot login at {TOKEN}; run claude-copilot --login first")
    want_autostart = autostart_wanted() and not connection
    picked, main = [], models.get("ANTHROPIC_MODEL") or models.get("ANTHROPIC_DEFAULT_SONNET_MODEL")
    if not connection and models and (WINDOW not in extra or OUTPUT not in extra):
        # The window follows the main model (the conversation runs on it). The output setting
        # goes with every request, subagents and /model switches included, so it is the
        # smallest output limit among the profile's models.
        outputs = [catalog.output_limit(catalog.entry(m)) for m in set(models.values())]
        auto = {WINDOW: main and catalog.prompt_limit(main),
                OUTPUT: min(outputs) if outputs and all(outputs) else None}
        for key, value in auto.items():
            if key not in extra and value:  # the profile's own env: wins
                extra = {**extra, key: str(value)}
                picked.append(key)
    if not connection and AUTO_SERVER not in extra and AUTO_MODEL not in extra:
        extra = {**extra, AUTO_SERVER: "0", AUTO_MODEL: f"copilot/{CHECKER}"}
        picked.append(AUTO_MODEL)
    state = load_state()
    if state.get("enabled"):
        if Path(state["settings"]) != settings or state["port"] != port:
            raise click.ClickException(
                f"enabled on {state['settings']} (port {state['port']}); "
                "run claude-copilot --disable before changing --settings or --port")
    else:
        state = {"enabled": True, "pid": None, "port": port, "settings": str(settings)}
    if connection:
        if state.get("pid"):  # only a proxy this tool started
            proxy.stop(state["pid"])
        state["pid"] = None
    elif not proxy.healthy(port):
        state["pid"] = proxy.start(port)
    data = read_settings(settings)
    env = data.setdefault("env", {})
    previous = state.setdefault("previous", {})
    restore(env, previous, previous)  # undo the last profile, connection included
    if connection:  # a None value stays as restored: the user's own, or unset
        writes = {k: v for k, v in connection.items() if v is not None}
    else:
        writes = {"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{port}", "ANTHROPIC_AUTH_TOKEN": master_key()}
    writes.update({**models, **extra})
    # A profile that gives one kind of key drops the other, so no stray key goes to its server.
    auth = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
    drops = [k for k in auth if connection and k not in connection and any(connection.get(o) for o in auth)]
    for key in [*writes, *drops]:
        previous.setdefault(key, env.get(key))  # first time we touch it: remember the user's value
    env.update(writes)
    for key in drops:
        env.pop(key, None)
    write_settings(settings, data)
    switched = state.get("profile") not in (None, name)
    state["profile"] = name
    state["direct"] = bool(connection)
    save_state(state)
    click.echo(f"{'switched to' if switched else 'Claude Code now uses'} profile '{name}' ({settings}):")
    print_env(models, {**(connection or {}), **extra}, "  ")
    if WINDOW in picked:
        click.echo(f"  ({WINDOW}: Copilot's input limit for the main model, {main.removeprefix('copilot/')})")
    if OUTPUT in picked:
        click.echo(f"  ({OUTPUT}: the smallest output limit among this profile's models)")
    if AUTO_MODEL in picked:
        click.echo(f"  ({AUTO_SERVER}, {AUTO_MODEL}: auto permission mode checks actions itself, "
                   f"on {CHECKER}; Anthropic's server check can't reach Copilot)")
    if picked:
        click.echo("  (set any of these in the profile's env: to choose yourself)")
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
    if not state.get("direct"):
        proxy.stop(state.get("pid"))
    autostart.remove()
    STATE.unlink()


def start() -> None:
    """Bring the proxy back if claude-copilot is enabled but nothing answers (run at login)."""
    state = load_state()
    if not state.get("enabled"):
        click.echo("not enabled; nothing to start")
        return
    if state.get("direct"):
        click.echo(f"profile '{state.get('profile')}' is direct; it needs no proxy")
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
    bundle = ca_bundle()
    if bundle:
        click.echo(f"ca bundle: {bundle}")
    if not state.get("enabled"):
        click.echo("disabled")
        return
    if state.get("direct"):
        click.echo(f"enabled · profile {state.get('profile', '?')} (direct, no proxy) · settings {state['settings']}")
        return
    pid = state.get("pid")
    click.echo(f"enabled · profile {state.get('profile', '?')} · settings {state['settings']} · "
               f"proxy 127.0.0.1:{state['port']} {'answering' if proxy.healthy(state['port']) else 'NOT answering'}"
               f"{f' (pid {pid})' if pid else ' (started outside this tool)'}")
    if not proxy.healthy(state["port"]):
        click.echo("Claude Code can't reach Copilot until the proxy runs: claude-copilot --start")
    recent_proxy_errors()


# What a failing request leaves in proxy.log, and what to do about it. Claude Code only shows
# "API error, retrying", so --status reads the log for the cause.
LOG_HINTS = [
    ("not marked critical", "Python 3.13 rejects your company's certificate: reinstall with --python 3.12"),
    ("CERTIFICATE_VERIFY_FAILED", "the proxy can't verify Copilot's certificate (a company proxy?): "
                                  "set ca_bundle in profiles.yaml, then claude-copilot --enable"),
    ("ConnectError", "the proxy can't reach Copilot: check the network or a company proxy"),
    ("ConnectTimeout", "the proxy can't reach Copilot: check the network or a company proxy"),
    ("Unauthorized", "Copilot refused the login: claude-copilot --login"),
]


def recent_proxy_errors(lines: int = 300) -> None:
    """Point at the cause when the proxy's recent requests failed."""
    if not LOG.exists():
        return
    with open(LOG, "rb") as f:
        f.seek(max(0, LOG.stat().st_size - 200_000))
        tail = f.read().decode(errors="replace").splitlines()[-lines:]
    for needle, hint in LOG_HINTS:
        if any(needle in line for line in tail):
            click.echo(f"recent proxy errors: {hint} (log: {LOG})")
            return
