"""--list-models: the Copilot models you can use, with their token limits.

The list comes from the first source that answers, the same order cognitune uses:
1. the Copilot CLI ('copilot'), asked to name its models: what Copilot itself offers you.
   It costs a few credits, so the answer is kept in cli-models.json until --sync.
2. Copilot's model API (catalog.py): no credits, needs only --login.
3. the built-in list shipped with this release.
Token limits always come from the API, or the built-in list when it can't be read.
"""
import datetime
import json
import re
import shutil
import subprocess
import tempfile

import click

from ..paths import CLI_MODELS_CACHE, write_private
from . import catalog
from .login import need_login

# The order providers are listed in; others follow in name order.
VENDORS = ["Anthropic", "Google", "OpenAI", "xAI", "Moonshot AI", "Microsoft"]

# Choices that are not models: Copilot picks one per request. Copilot's API refuses these names,
# so the proxy does the picking itself (proxy/auto_router.py); fusion works the same as auto.
CLI_ONLY = {"auto": "Let Copilot pick", "fusion": "Copilot Fusion (same as auto here)"}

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
            except (ValueError, OSError, subprocess.TimeoutExpired) as e:
                errors.append(str(e))
    raise click.ClickException(f"Copilot did not list its models: {'; '.join(errors)}")


def cli_models(sync: bool) -> tuple[list[dict] | None, str]:
    """The Copilot CLI's list and where it came from, or None when the CLI can't give one."""
    if not sync and CLI_MODELS_CACHE.exists():
        data = json.loads(CLI_MODELS_CACHE.read_text())
        if isinstance(data.get("models"), list):
            return data["models"], f"the Copilot CLI, asked {data['fetched_at']}"
    try:
        models = ask_copilot()
    except click.ClickException as e:
        click.echo(f"note: {e.format_message()}; trying Copilot's API", err=True)
        return None, ""
    now = datetime.datetime.now().isoformat(timespec="seconds")
    write_private(CLI_MODELS_CACHE, json.dumps({"fetched_at": now, "models": models}, indent=1))
    return models, f"the Copilot CLI, asked {now}"


def list_models(sync: bool) -> None:
    """Print the usable models grouped by provider, marking the ones your profiles use."""
    from ..claude.profiles import models_by_profile

    need_login()
    asked, source = cli_models(sync)
    known, where = catalog.load(refresh=sync)
    unknown = []
    if asked:
        rows = {}
        for m in asked:
            if m["id"] in CLI_ONLY:
                continue
            found = known.get(m["id"])
            if not found:
                unknown.append(m["id"])
            found = found or {}
            rows[m["id"]] = {**found, "name": found.get("name") or m["name"],
                             "vendor": found.get("vendor") or m["provider"]}
        source += f"; limits from {where}"
    else:
        rows, source = {i: m for i, m in known.items() if m.get("usable")}, where
    used = models_by_profile()
    groups: dict[str, list[str]] = {}
    for model_id in sorted(rows):
        groups.setdefault(rows[model_id]["vendor"], []).append(model_id)
    order = sorted(groups, key=lambda v: (VENDORS.index(v) if v in VENDORS else len(VENDORS), v))
    click.echo(f"Copilot models ({len(rows)}, from {source}; refresh with --list-models --sync):")
    click.echo(f"\n    {'model':<24} {'input':>6} {'output':>6}  name")
    click.echo("\n  Copilot")
    auto = catalog.entry("auto")
    for model_id, name in CLI_ONLY.items():
        mark = f"  ← {', '.join(used[model_id])}" if model_id in used else ""
        click.echo(f"    {model_id:<24} {catalog.short(auto.get('prompt')):>6} "
                   f"{catalog.short(catalog.output_limit(auto)):>6}  {name}{mark}")
    for vendor in order:
        click.echo(f"\n  {vendor}")
        for model_id in groups[vendor]:
            m = rows[model_id]
            mark = f"  ← {', '.join(used[model_id])}" if model_id in used else ""
            click.echo(f"    {model_id:<24} {catalog.short(m.get('prompt')):>6} "
                       f"{catalog.short(catalog.output_limit(m)):>6}  {m['name']}{mark}")
    if unknown:
        click.echo(f"\nnamed by the Copilot CLI but not in Copilot's API (the proxy may refuse them): {', '.join(unknown)}")
    missing = sorted(set(used) - set(rows) - set(CLI_ONLY))
    if missing:
        click.echo(f"\nnot offered to you (or turned off by your organization): {', '.join(missing)}")
    if auto:
        click.echo(f"\nauto and fusion pick among {', '.join(auto['models'])}; their limits are the smallest of those.")
    click.echo("\ninput: tokens Copilot accepts per request; --enable sets the main model's as the context window.")
    click.echo("output: the most to set as CLAUDE_CODE_MAX_OUTPUT_TOKENS (fits after a full prompt).")
    click.echo("Use an id in profiles.yaml (e.g. small: claude-haiku-5.5); 'copilot/' is added for you.")
