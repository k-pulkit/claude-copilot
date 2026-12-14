"""Profiles: which Copilot model Claude Code uses for each of its roles.

A profile maps role names to Copilot model ids. Claude Code names its roles by size (opus,
sonnet, haiku); profiles may also use the friendlier strong, default and small. Each role
becomes one environment variable in Claude Code's settings.
"""
from importlib.resources import files

import click

from .paths import PROFILES, load_state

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
KEY_NAMES = ["main", "default/sonnet", "strong/opus", "small/haiku", "subagent"]


def role_label(env_key: str) -> str:
    """How a role is shown: 'small    (haiku)', or just 'main' for roles with one name."""
    slot = next(role for role, key in ROLES.items() if key == env_key)
    return f"{SLOT_NAME[slot]:<8} ({slot})" if slot in SLOT_NAME else slot


def load_profiles() -> dict:
    """The user's profiles file, made from the packaged example on first use."""
    import yaml

    if not PROFILES.exists():
        PROFILES.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        PROFILES.write_text(files("claude_copilot").joinpath("profiles.yaml").read_text())
    data = yaml.safe_load(PROFILES.read_text()) or {}
    if not isinstance(data.get("profiles"), dict) or not data["profiles"]:
        raise click.ClickException(f"{PROFILES}: needs a 'profiles:' map with at least one profile")
    return data


def profile_env(name: str | None) -> tuple[str, dict]:
    """A profile's name and the env variables it sets, after checking every key and value.

    With no name, the file's 'default' profile (or the first one) is used.
    """
    data = load_profiles()
    name = name or data.get("default") or next(iter(data["profiles"]))
    profile = data["profiles"].get(name)
    if profile is None:
        raise click.ClickException(f"no profile '{name}' in {PROFILES}; have: {', '.join(data['profiles'])}")
    if not isinstance(profile, dict) or not profile:
        raise click.ClickException(f"profile '{name}' in {PROFILES} sets no models")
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
        env[ROLES[role]] = model if model.startswith("copilot/") else f"copilot/{model}"
    return name, env


def models_by_profile() -> dict[str, list[str]]:
    """Copilot model id -> the profiles that use it (for marking them in --list-models)."""
    used: dict[str, list[str]] = {}
    for name in load_profiles()["profiles"]:
        _, env = profile_env(name)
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
        _, models = profile_env(name)
        click.echo(f"\n  {name}{'  (' + ', '.join(tags) + ')' if tags else ''}")
        for key, model in models.items():
            click.echo(f"    {role_label(key):<17} {model}")
