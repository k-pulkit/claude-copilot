"""Each Copilot model's token limits, from Copilot's own model list (costs no credits).

Claude Code doesn't know copilot/ model names, so it assumes a window of 1M tokens and would
compact too late for most of them (Copilot caps claude-haiku-5.5 at 100k prompt tokens, for
example). --enable sets CLAUDE_CODE_MAX_CONTEXT_TOKENS to the main model's prompt limit and
CLAUDE_CODE_MAX_OUTPUT_TOKENS to its output limit from here, unless the profile sets them. The list is cached in limits.json for a week; --list-models --sync refreshes it.
"""
import datetime
import json

import click

from ..paths import LIMITS_CACHE, write_private

MAX_AGE = datetime.timedelta(days=7)


def fetch() -> dict[str, dict]:
    """{model id: {"prompt": n, "context": n, "output": n}} for Copilot's chat models."""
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
        if caps.get("type") == "chat" and limits.get("max_prompt_tokens"):
            out[m["id"]] = {"prompt": limits["max_prompt_tokens"],
                            "context": limits.get("max_context_window_tokens"),
                            "output": limits.get("max_output_tokens")}
    return out


def load(refresh: bool = False) -> dict[str, dict]:
    """The cached limits, fetched again when asked, missing or older than a week.

    A failed fetch falls back to the cache (or nothing): limits help, they never block.
    """
    cache = json.loads(LIMITS_CACHE.read_text()) if LIMITS_CACHE.exists() else None
    fresh = cache and datetime.datetime.now() - datetime.datetime.fromisoformat(cache["fetched_at"]) < MAX_AGE
    if fresh and not refresh:
        return cache["limits"]
    try:
        cache = {"fetched_at": datetime.datetime.now().isoformat(timespec="seconds"), "limits": fetch()}
    except Exception as e:
        click.echo(f"note: could not read Copilot's model limits ({type(e).__name__})", err=True)
        return cache["limits"] if cache else {}
    write_private(LIMITS_CACHE, json.dumps(cache, indent=1))
    return cache["limits"]


def entry(model: str) -> dict:
    """A model's limits, by id with or without copilot/ ({} when unknown)."""
    return load().get(model.removeprefix("copilot/"), {})


def prompt_limit(model: str) -> int | None:
    """How many input tokens Copilot accepts for a model id."""
    found = entry(model)
    return int(found["prompt"]) if found else None


def output_limit(entry: dict) -> int | None:
    """The largest CLAUDE_CODE_MAX_OUTPUT_TOKENS that fits even after a full prompt.

    Copilot's output limit, but no more than the room a full prompt leaves in the window:
    min(output, context - prompt). When the prompt limit fills the whole window (claude-fable-5.2
    reports 1M for both), the output comes on top, so it is the output limit.
    """
    output, context, prompt = entry.get("output"), entry.get("context"), entry.get("prompt")
    if not output:
        return None
    room = context - prompt if context and prompt else 0
    return min(output, room) if room > 0 else output


def short(n: int | None) -> str:
    """983040 -> '983k', 1050000 -> '1.05M'."""
    if not n:
        return "?"
    return f"{n / 1e6:.3g}M" if n >= 1_000_000 else f"{round(n / 1000)}k"
