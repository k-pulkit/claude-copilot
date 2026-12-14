"""--list-models: the Copilot models you can use, asked of the Copilot CLI and cached."""
import datetime
import json
import re
import shutil
import subprocess
import tempfile

import click

from ..paths import MODELS_CACHE, write_private

# Copilot has no command that lists its models (only the interactive /model picker), so we
# ask the Copilot CLI to name them, the same way cognitune does. One answer costs a few AI
# credits, so the list is cached in models.json until --list-models --sync.

LIST_PROMPT = (
    "List every model id you (the GitHub Copilot CLI) can be run with via --model, grouped by "
    "provider. Reply with only JSON, no prose, no code fence, in exactly this shape: "
    '{"providers":[{"provider":"Anthropic","models":[{"id":"claude-sonnet-4.5","name":"Claude Sonnet 4.5"}]}]}'
)
TRIES = 3
ID = re.compile(r"^[A-Za-z0-9][\w.:-]{0,79}$")  # a word Copilot's --model takes


def parse_models(text: str) -> list[dict]:
    """Copilot's answer as [{id, name, provider}]; raises ValueError on any other shape.

    A code fence or a sentence around the JSON is tolerated: the outermost object is taken.
    """
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < a:
        raise ValueError("no JSON object in Copilot's answer")
    data = json.loads(text[a:b + 1])
    if not isinstance(data.get("providers"), list):
        raise ValueError("no providers array in Copilot's answer")
    models, seen = [], set()
    for p in data["providers"]:
        if not isinstance(p, dict) or not isinstance(p.get("models"), list):
            continue
        provider = p["provider"].strip()[:40] if isinstance(p.get("provider"), str) and p["provider"].strip() else "Other"
        for m in p["models"]:
            mid = m.get("id") if isinstance(m, dict) else None
            if not isinstance(mid, str) or not ID.match(mid) or mid in seen:
                continue
            seen.add(mid)
            name = m.get("name") if isinstance(m.get("name"), str) and m["name"].strip() else mid
            models.append({"id": mid, "name": name.strip()[:80], "provider": provider})
    if not models:
        raise ValueError("Copilot's answer named no models")
    return models


def ask_copilot() -> list[dict]:
    """Ask the Copilot CLI for its model ids, up to TRIES times until the answer parses.

    Runs in an empty temporary folder with shell and write tools denied, so it can only answer.
    """
    exe = shutil.which("copilot")
    if not exe:
        raise click.ClickException("the Copilot CLI ('copilot') is not installed; see https://github.com/github/copilot-cli")
    errors = []
    with tempfile.TemporaryDirectory() as cwd:
        for attempt in range(1, TRIES + 1):
            click.echo(f"asking Copilot for its models (try {attempt}/{TRIES}, a few credits)...", err=True)
            try:
                out = subprocess.run(
                    [exe, "-p", LIST_PROMPT, "-s", "--no-ask-user", "--deny-tool=shell", "--deny-tool=write"],
                    cwd=cwd, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
                ).stdout
                return parse_models(out)
            except (ValueError, subprocess.TimeoutExpired) as e:
                errors.append(str(e))
    raise click.ClickException(f"Copilot did not list its models: {'; '.join(errors)}")


def load_models(sync: bool) -> dict:
    """The cached list, or a fresh one from Copilot when there is none or sync is set."""
    if not sync and MODELS_CACHE.exists():
        return json.loads(MODELS_CACHE.read_text())
    cache = {"fetched_at": datetime.datetime.now().isoformat(timespec="seconds"), "models": ask_copilot()}
    write_private(MODELS_CACHE, json.dumps(cache, indent=1))
    return cache


def list_models(sync: bool) -> None:
    """Print Copilot's models grouped by provider, marking the ones your profiles use."""
    from ..claude.profiles import models_by_profile

    from . import limits

    cache = load_models(sync)
    window = limits.load(refresh=sync)
    used = models_by_profile()
    groups: dict[str, list[dict]] = {}
    for m in cache["models"]:
        groups.setdefault(m["provider"], []).append(m)
    click.echo(f"Copilot models ({len(cache['models'])}, fetched {cache['fetched_at']}; "
               "refresh with --list-models --sync):")
    click.echo(f"\n    {'model':<24} {'input':>6} {'output':>6}  name")
    for provider, models in groups.items():
        click.echo(f"\n  {provider}")
        for m in models:
            mark = f"  ← {', '.join(used[m['id']])}" if m["id"] in used else ""
            entry = window.get(m["id"], {})
            prompt, output = limits.short(entry.get("prompt")), limits.short(limits.output_limit(entry))
            click.echo(f"    {m['id']:<24} {prompt:>6} {output:>6}  {m['name']}{mark}")
    click.echo("\ninput: tokens Copilot accepts per request; --enable sets the main model's as the context window.")
    click.echo("output: the most to set as CLAUDE_CODE_MAX_OUTPUT_TOKENS in a profile's env: (fits after a full prompt).")
    click.echo("Use an id in profiles.yaml (e.g. small: claude-haiku-5.5); 'copilot/' is added for you.")
