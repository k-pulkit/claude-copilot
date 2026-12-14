"""Copilot's model catalog: which models you can use, and each one's token limits.

Read from Copilot's own model list (the API Copilot's apps use): no credits, and no Copilot
CLI needed. It holds the same models the Copilot CLI offers, with the vendor, whether your
organization's policy enables each one, and its token limits.

Claude Code doesn't know copilot/ model names, so it assumes a window of 1M tokens and would
compact too late for most of them (Copilot caps claude-haiku-5.5 at 100k prompt tokens, for
example). --enable sets CLAUDE_CODE_MAX_CONTEXT_TOKENS and CLAUDE_CODE_MAX_OUTPUT_TOKENS from
these limits, unless the profile sets them. The catalog is cached in models.json for a week;
--list-models --sync reads it again. When the API can't be read and nothing is cached, the
built-in copy (builtin_models.json, shipped with this release) stands in.
"""
import datetime
import json
from importlib.resources import files

import click

from ..paths import MODELS_CACHE, write_private
from .errors import github_errors

MAX_AGE = datetime.timedelta(days=7)


def fetch() -> dict[str, dict]:
    """{model id: {name, vendor, usable, prompt, context, output}} for Copilot's chat models.

    usable: offered in Copilot's model picker and not turned off by your organization's policy.
    """
    from litellm.llms.github_copilot.authenticator import Authenticator, get_httpx_client

    auth = Authenticator()
    base = auth.get_api_base() or "https://api.githubcopilot.com"
    headers = {**auth._get_github_headers(), "Authorization": f"Bearer {auth.get_api_key()}",
               "Copilot-Integration-Id": "vscode-chat", "Editor-Version": "vscode/1.99.0"}
    r = get_httpx_client().get(f"{base}/models", headers=headers)
    r.raise_for_status()
    out = {}
    for m in r.json().get("data", []):
        caps = m.get("capabilities") or {}
        limits = caps.get("limits") or {}
        if caps.get("type") != "chat" or not limits.get("max_prompt_tokens"):
            continue
        policy = (m.get("policy") or {}).get("state", "enabled")
        out[m["id"]] = {"name": m.get("name") or m["id"], "vendor": m.get("vendor") or "Other",
                        "usable": bool(m.get("model_picker_enabled")) and policy == "enabled",
                        "prompt": limits["max_prompt_tokens"],
                        "context": limits.get("max_context_window_tokens"),
                        "output": limits.get("max_output_tokens")}
    return out


def builtin() -> tuple[dict[str, dict], str]:
    """The copy shipped with this release, and where it came from."""
    data = json.loads(files("claude_copilot.copilot").joinpath("builtin_models.json").read_text())
    return data["models"], f"the built-in list ({data['captured']})"


def load(refresh: bool = False, strict: bool = False) -> tuple[dict[str, dict], str]:
    """The catalog and where it came from: the cache, or Copilot's API when asked or stale.

    strict: a failed read is an error. Otherwise it falls back to the cache, then to the
    built-in list, with a note (limits help, they never block).
    """
    cache = json.loads(MODELS_CACHE.read_text()) if MODELS_CACHE.exists() else None
    if cache and not isinstance(cache.get("models"), dict):
        cache = None  # the older list format, from the Copilot CLI: read again
    fresh = cache and datetime.datetime.now() - datetime.datetime.fromisoformat(cache["fetched_at"]) < MAX_AGE
    if fresh and not refresh:
        return cache["models"], f"Copilot's API, read {cache['fetched_at']}"
    try:
        with github_errors("could not read Copilot's model list"):
            cache = {"fetched_at": datetime.datetime.now().isoformat(timespec="seconds"), "models": fetch()}
    except click.ClickException as e:
        if strict:
            raise
        if cache:
            click.echo(f"note: {e.format_message()}; using the list from {cache['fetched_at']}", err=True)
            return cache["models"], f"Copilot's API, read {cache['fetched_at']} (cached)"
        models, where = builtin()
        click.echo(f"note: {e.format_message()}; using {where}", err=True)
        return models, where
    write_private(MODELS_CACHE, json.dumps(cache, indent=1))
    return cache["models"], f"Copilot's API, read {cache['fetched_at']}"


_auto: dict | None = None


def auto_entry() -> dict:
    """Limits for auto and fusion: the smallest among the models Copilot's auto mode may pick.

    Asks Copilot's auto-mode session (no credits) which models those are; {} when it can't.
    """
    global _auto
    if _auto is None:
        try:
            from ..proxy.auto_router import new_session
            picks = new_session()["available_models"]
            known = load()[0]
            entries = [known[m] for m in picks if m in known]
            _auto = {"models": picks, "prompt": min(e["prompt"] for e in entries),
                     "output": min(output_limit(e) or 0 for e in entries) or None} if entries else {}
        except Exception as e:
            click.echo(f"note: could not ask Copilot which models auto picks from ({e})", err=True)
            _auto = {}
    return _auto


def entry(model: str) -> dict:
    """A model's catalog entry, by id with or without copilot/ ({} when unknown)."""
    model = model.removeprefix("copilot/")
    if model in ("auto", "fusion"):
        return auto_entry()
    return load()[0].get(model, {})


def profile_limits(main: str | None, models) -> tuple[int | None, int | None]:
    """(context window, max output) for a profile: the main model's input limit, and the
    smallest output limit among all its models (that one setting goes with every request).
    None where a limit isn't known."""
    outputs = [output_limit(entry(m)) for m in set(models)]
    return (main and prompt_limit(main)) or None, (min(outputs) if outputs and all(outputs) else None)


def prompt_limit(model: str) -> int | None:
    """How many input tokens Copilot accepts for a model id."""
    found = entry(model)
    return int(found["prompt"]) if found else None


def output_limit(found: dict) -> int | None:
    """The largest CLAUDE_CODE_MAX_OUTPUT_TOKENS that fits even after a full prompt.

    Copilot's output limit, but no more than the room a full prompt leaves in the window:
    min(output, context - prompt). When the prompt limit fills the whole window (claude-fable-5.2
    reports 1M for both), the output comes on top, so it is the output limit.
    """
    output, context, prompt = found.get("output"), found.get("context"), found.get("prompt")
    if not output:
        return None
    room = context - prompt if context and prompt else 0
    return min(output, room) if room > 0 else output


def short(n: int | None) -> str:
    """983040 -> '983k', 1050000 -> '1.05M'."""
    if not n:
        return "?"
    return f"{n / 1e6:.3g}M" if n >= 1_000_000 else f"{round(n / 1000)}k"
