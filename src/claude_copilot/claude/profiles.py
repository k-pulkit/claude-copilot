"""Profiles: which Copilot model Claude Code uses for each of its roles.

A profile maps role names to Copilot model ids. Claude Code names its roles by size (opus,
sonnet, haiku); profiles may also use the friendlier strong, default and small. Each role
becomes one environment variable in Claude Code's settings.

Besides roles, the file may set extra Claude Code env variables: a top-level `env:` for every
profile, and an `env:` inside a profile for that profile only (it wins on the same key).
A top-level `autostart: true` restarts the proxy at login while enabled (macOS).

A profile's own env: may also set ANTHROPIC_BASE_URL (with ANTHROPIC_API_KEY or
ANTHROPIC_AUTH_TOKEN) to send Claude Code somewhere other than the proxy, such as Anthropic itself. Such a profile is "direct": its
models are used as written and the proxy is not needed. A null value leaves the key as it was
before --enable.
"""
import os
import re
from importlib.resources import files
from pathlib import Path

import click

from ..paths import PROFILES, load_state

# Role -> the Claude Code env variable it sets.
ROLES = {
    "main": "ANTHROPIC_MODEL",
    "opus": "ANTHROPIC_DEFAULT_OPUS_MODEL",
    "sonnet": "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "haiku": "ANTHROPIC_DEFAULT_HAIKU_MODEL",
    "subagent": "CLAUDE_CODE_SUBAGENT_MODEL",
}
# Friendlier names for Claude Code's size slots; either name works in a profile, not both.
ALIASES = {"strong": "opus", "default": "sonnet", "small": "haiku"}
SLOT_NAME = {slot: friendly for friendly, slot in ALIASES.items()}
KEY_NAMES = ["main", "default/sonnet", "strong/opus", "small/haiku", "subagent", "env"]
# Where Claude Code sends requests. Only a profile's own env: may set these (a direct profile).
CONNECTION = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY")
# Set from the role names, never from an env: block.
OWN_KEYS = set(ROLES.values())
# Env values shown as "(set)" rather than printed.
SECRET = re.compile(r"(TOKEN|KEY|SECRET|PASSWORD)$", re.I)
ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def role_label(env_key: str) -> str:
    """How a role is shown: 'small    (haiku)', or just 'main' for roles with one name."""
    slot = next(role for role, key in ROLES.items() if key == env_key)
    return f"{SLOT_NAME[slot]:<8} ({slot})" if slot in SLOT_NAME else slot


def load_profiles() -> dict:
    """The user's profiles file, made from the packaged example on first use.

    Profiles shipped with this release that the file doesn't have (a file made by an older
    release, say) are added after the file's own, and named in data["builtin"]. A profile in
    the file wins over a shipped one with the same name.
    """
    import yaml

    shipped_text = files("claude_copilot.claude").joinpath("profiles.yaml").read_text()
    if not PROFILES.exists():
        PROFILES.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        PROFILES.write_text(shipped_text)
        PROFILES.chmod(0o600)  # a direct profile may hold a token
    data = yaml.safe_load(PROFILES.read_text()) or {}
    if not isinstance(data.get("profiles"), dict) or not data["profiles"]:
        raise click.ClickException(f"{PROFILES}: needs a 'profiles:' map with at least one profile")
    shipped = yaml.safe_load(shipped_text)["profiles"]
    data["builtin"] = [n for n in shipped if n not in data["profiles"]]
    data["profiles"] = {**data["profiles"], **{n: shipped[n] for n in data["builtin"]}}
    return data


# Lines in the shipped profiles.yaml that --init-profiles fills from Copilot's current limits;
# other lines (a deliberate cap such as the claude profile's output) stay as shipped.
LIMIT_LINES = {
    "CLAUDE_CODE_MAX_CONTEXT_TOKENS": ("# the main model's input limit", "# the smallest input limit among auto's choices"),
    "CLAUDE_CODE_MAX_OUTPUT_TOKENS": ("# the smallest output limit among the models",),
}


def fill_limits(text: str) -> tuple[str, str, list[str]]:
    """The shipped profiles text with each Copilot profile's limit lines set from Copilot's
    current model list (no credits), where the list came from, and one report line per change.
    A limit Copilot can't give keeps the shipped value."""
    import yaml

    from ..copilot import catalog
    from ..paths import TOKEN

    if not TOKEN.exists():  # asking Copilot now would start a device login
        return text, "the shipped file (no Copilot login yet; run --login, then --init-profiles)", []
    _, source = catalog.load(refresh=True)
    lines = text.splitlines(keepends=True)
    profiles = yaml.safe_load(text)["profiles"]
    report: dict[str, list[str]] = {}
    current = None
    for i, line in enumerate(lines):
        header = re.match(r"^  ([A-Za-z0-9_.-]+):\s*$", line)
        if header:
            current = header.group(1)
            continue
        m = re.match(r"^(\s+)(CLAUDE_CODE_MAX_(CONTEXT|OUTPUT)_TOKENS): (\d+)\s+(#.*)$", line)
        if not m or current not in profiles or m.group(5) not in LIMIT_LINES[m.group(2)]:
            continue
        prof = profiles[current]
        if any(k in (prof.get("env") or {}) for k in CONNECTION):
            continue
        roles = {ALIASES.get(k, k): v for k, v in prof.items() if k != "env"}
        window, output = catalog.profile_limits(roles.get("main") or roles.get("sonnet"), roles.values())
        what, shipped = m.group(3).lower(), m.group(4)
        value = window if what == "context" else output
        if not value:
            report.setdefault(current, []).append(f"{what} {shipped} (kept: Copilot didn't say)")
            continue
        report.setdefault(current, []).append(
            f"{what} {value}" + ("" if str(value) == shipped else f" (shipped {shipped})"))
        lines[i] = f"{m.group(1)}{m.group(2)}: {value}".ljust(62) + m.group(5) + "\n"
    return "".join(lines), source, [f"{name:<10} {', '.join(parts)}" for name, parts in report.items()]


def init_profiles() -> None:
    """Back up the profiles file, then write this release's example with Copilot's current limits."""
    import time

    import yaml

    from ..paths import write_private

    shipped_text = files("claude_copilot.claude").joinpath("profiles.yaml").read_text()
    PROFILES.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    own: list[str] = []
    if PROFILES.exists() and PROFILES.read_text() != shipped_text:  # an untouched copy needs no backup
        backup = PROFILES.with_name(f"{PROFILES.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        old_text = PROFILES.read_text()
        write_private(backup, old_text)  # 0600: the old file may hold a key
        click.echo(f"backed up {PROFILES}\n  to {backup}")
        try:
            old = (yaml.safe_load(old_text) or {}).get("profiles") or {}
        except yaml.YAMLError:
            old = {}
        own = [n for n in old if n not in yaml.safe_load(shipped_text)["profiles"]]
    text, source, report = fill_limits(shipped_text)
    stamp = (f"# Written by claude-copilot --init-profiles on {time.strftime('%Y-%m-%d %H:%M')}, "
             f"with token limits from {source}.\n")
    write_private(PROFILES, stamp + text)
    names = list(yaml.safe_load(text)["profiles"])
    click.echo(f"wrote {PROFILES}: {len(names)} profiles ({', '.join(names)})")
    click.echo(f"token limits from {source}" + (":" if report else ""))
    for line in report:
        click.echo(f"  {line}")
    if own:
        click.echo(f"only in the backup, not in the new file: {', '.join(own)} (copy them back to keep them)")
    state = load_state()
    if state.get("enabled"):
        click.echo(f"Claude Code still uses profile '{state.get('profile')}' as it was; "
                   "run claude-copilot --enable --profile NAME to apply the new file")


# A value written as os.environ/NAME is read from the environment variable NAME when --enable
# runs (the same syntax as LiteLLM's config), so a key can stay out of profiles.yaml.
FROM_ENV = "os.environ/"


def from_env(value) -> str | None:
    """NAME for a value written as os.environ/NAME, else None."""
    return value[len(FROM_ENV):] if isinstance(value, str) and value.startswith(FROM_ENV) else None


def resolve(block: dict | None, where: str) -> dict | None:
    """The block with each os.environ/NAME value replaced by $NAME's value; an unset NAME is an error."""
    if block is None:
        return None
    out = {}
    for key, value in block.items():
        name = from_env(value)
        if name is not None:
            if not ENV_NAME.match(name):
                raise click.ClickException(f"{where}: {key}: '{value}' needs a variable name after {FROM_ENV}")
            if not os.environ.get(name):
                raise click.ClickException(f"{where}: {key} comes from ${name}, which is not set in this shell")
            value = os.environ[name]
        out[key] = value
    return out


def shown(key: str, value) -> str:
    """An env value as printed: secrets are hidden, None means the key is left as it was."""
    if value is None:
        return "(left as before --enable)"
    name = from_env(value)
    if name is not None:
        return f"(from ${name}{'' if os.environ.get(name) else ', not set now'})"
    return "(set)" if SECRET.search(key) else value


def check_env(block, where: str, connection: bool = False) -> dict:
    """An env: block as {NAME: "value"}; values become strings, as settings.json wants.

    With connection, the block may set the CONNECTION keys, to a value or to None.
    """
    if block is None:
        return {}
    if not isinstance(block, dict):
        raise click.ClickException(f"{where}: 'env' must be a map of NAME: value")
    out = {}
    for key, value in block.items():
        if not isinstance(key, str) or not ENV_NAME.match(key):
            raise click.ClickException(f"{where}: '{key}' is not an env variable name")
        if key in OWN_KEYS:
            raise click.ClickException(f"{where}: {key} is set by claude-copilot; use the role names for models")
        if key in CONNECTION and not connection:
            raise click.ClickException(f"{where}: {key} may only be set in a profile's own env:")
        if key in CONNECTION and value is None:
            out[key] = None
            continue
        if value is None or isinstance(value, (dict, list)):
            raise click.ClickException(f"{where}: {key} needs a plain value")
        out[key] = str(value).lower() if isinstance(value, bool) else str(value)
    return out


def ca_bundle() -> Path | None:
    """The CA bundle file profiles.yaml names for company networks, or None."""
    value = load_profiles().get("ca_bundle")
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise click.ClickException(f"{PROFILES}: 'ca_bundle' must be the path of a CA bundle file")
    path = Path(value.strip()).expanduser()
    if not path.is_file():
        raise click.ClickException(f"{PROFILES}: ca_bundle {path} is not a file")
    return path


def apply_ca_bundle() -> Path | None:
    """Trust the ca_bundle for this process and everything it starts (the proxy, the Copilot CLI).

    SSL_CERT_FILE is what Python and LiteLLM read; NODE_EXTRA_CA_CERTS is what the Copilot CLI
    (Node) reads. The proxy gets them through its environment, also when the login agent starts it.
    """
    path = ca_bundle()
    if path:
        os.environ["SSL_CERT_FILE"] = str(path)
        os.environ["NODE_EXTRA_CA_CERTS"] = str(path)
    return path


def autostart() -> bool:
    """Whether profiles.yaml asks to restart the proxy at login (default: no)."""
    value = load_profiles().get("autostart", False)
    if not isinstance(value, bool):
        raise click.ClickException(f"{PROFILES}: 'autostart' must be true or false")
    return value


GUARD_MODEL = "claude-haiku-5.5"
# Folders of the user's own Claude Code tools, whose scripts the guard treats as routine.
GUARD_TRUST = ["~/.claude/tools", "~/.claude/skills", "~/.claude/plugins"]


def guard_trust() -> list[str]:
    """Folders whose scripts the guard may allow (profiles.yaml guard_trust:, else GUARD_TRUST)."""
    value = load_profiles().get("guard_trust", GUARD_TRUST)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise click.ClickException(f"{PROFILES}: 'guard_trust' must be a list of folders")
    return [v.strip() for v in value]


def guard() -> str | None:
    """The Copilot model the guard hook checks actions on, or None when the guard is off.

    profiles.yaml: guard: true (on, with GUARD_MODEL), false or left out (off), or a model id.
    """
    value = load_profiles().get("guard", False)
    if value is False or value is None:
        return None
    if value is True:
        return GUARD_MODEL
    if isinstance(value, str) and value.strip():
        return value.strip().removeprefix("copilot/")
    raise click.ClickException(f"{PROFILES}: 'guard' must be true, false or a Copilot model id")


def profile_env(name: str | None) -> tuple[str, dict, dict, dict | None]:
    """A profile's name, model env, extra env and connection, after checking every key and value.

    With no name, the file's 'default' profile (or the first one) is used. The extra env is the
    file's top-level env: with the profile's own env: on top. The connection is None for a
    Copilot profile (the proxy), else the profile's CONNECTION keys (a value, or None to leave
    the key as it was).
    """
    data = load_profiles()
    name = name or data.get("default") or next(iter(data["profiles"]))
    profile = data["profiles"].get(name)
    if profile is None:
        raise click.ClickException(f"no profile '{name}' in {PROFILES} or built in; have: {', '.join(data['profiles'])}")
    if not isinstance(profile, dict) or not profile:
        raise click.ClickException(f"profile '{name}' in {PROFILES} is empty")
    own = check_env(profile.get("env"), f"profile '{name}'", connection=True)
    extra = {**check_env(data.get("env"), str(PROFILES)), **{k: v for k, v in own.items() if k not in CONNECTION}}
    connection = {k: own[k] for k in CONNECTION if k in own} or None
    if connection and "ANTHROPIC_BASE_URL" not in connection:
        raise click.ClickException(
            f"profile '{name}': {', '.join(connection)} needs ANTHROPIC_BASE_URL too (else it goes to the proxy)")
    if connection and any(v for k, v in connection.items() if k != "ANTHROPIC_BASE_URL") \
            and PROFILES.stat().st_mode & 0o077:
        click.echo(f"warning: {PROFILES} holds a token and others can read it; run: chmod 600 {PROFILES}",
                   err=True)
    profile = {k: v for k, v in profile.items() if k != "env"}
    unknown = {k for k in profile if ALIASES.get(k, k) not in ROLES}
    if unknown:
        raise click.ClickException(
            f"profile '{name}': unknown key(s) {', '.join(sorted(unknown))}; use {', '.join(KEY_NAMES)}")
    env, seen = {}, {}
    for key, model in profile.items():
        role = ALIASES.get(key, key)
        if role in seen:
            raise click.ClickException(f"profile '{name}': '{seen[role]}' and '{key}' set the same role; keep one")
        seen[role] = key
        if not isinstance(model, str) or not model.strip():
            raise click.ClickException(f"profile '{name}': '{key}' needs a model id")
        model = model.strip()
        env[ROLES[role]] = model if connection or model.startswith("copilot/") else f"copilot/{model}"
    return name, env, extra, connection


def models_by_profile() -> dict[str, list[str]]:
    """Copilot model id -> the profiles that use it (for marking them in --list-models)."""
    used: dict[str, list[str]] = {}
    for name in load_profiles()["profiles"]:
        _, env, _, connection = profile_env(name)
        if connection:
            continue  # a direct profile's models are not Copilot's
        for model in env.values():
            used.setdefault(model.removeprefix("copilot/"), [])
            if name not in used[model.removeprefix("copilot/")]:
                used[model.removeprefix("copilot/")].append(name)
    return used


def list_profiles() -> None:
    """Print every profile with the model for each role, marking the default and the one in use."""
    data = load_profiles()
    current = load_state().get("profile")
    default = data.get("default")
    click.echo(f"profiles in {PROFILES}:")
    for name in data["profiles"]:
        tags = [t for t, on in (("default", name == default), ("in use", name == current)) if on]
        _, models, extra, connection = profile_env(name)
        if connection:
            tags.append("direct, no proxy")
        if name in data["builtin"]:
            tags.append("built in; copy it into the file to change it")
        click.echo(f"\n  {name}{'  (' + ', '.join(tags) + ')' if tags else ''}")
        print_env(models, {**(connection or {}), **extra}, "    ")
    click.echo(f"\nautostart at login: {'on' if data.get('autostart') else 'off'}")
    click.echo(f"ca bundle: {ca_bundle() or 'none (the standard certificates)'}")


def print_env(models: dict, extra: dict, indent: str) -> None:
    """Print a profile's roles and env lines (secret values hidden)."""
    for key, model in models.items():
        click.echo(f"{indent}{role_label(key):<17} {model}")
    for key, value in extra.items():
        click.echo(f"{indent}{'env':<17} {key}={shown(key, value)}")
