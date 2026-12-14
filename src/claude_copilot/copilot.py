"""Talking to GitHub Copilot itself: the device login, the credit quota, and the model list.

These go to GitHub directly (or through the Copilot CLI), not through the proxy.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import click

from .paths import MODELS_CACHE, TOKEN, load_state, write_private
from . import proxy

USAGE_PAGE = "https://github.com/settings/copilot"


# --- login -------------------------------------------------------------------------------

def login() -> None:
    """GitHub device login, saved where LiteLLM looks for it.

    LiteLLM's own login gives each code only 1 minute; this waits for the code's full
    lifetime (about 15 minutes). The token goes to the file and is never printed.
    """
    from litellm.llms.github_copilot import authenticator as a

    auth = a.Authenticator()
    code = auth._get_device_code()
    click.echo(f"Open {code['verification_uri']} and enter code {code['user_code']}")
    url = os.getenv("GITHUB_COPILOT_ACCESS_TOKEN_URL", a.DEFAULT_GITHUB_ACCESS_TOKEN_URL)
    client_id = os.getenv("GITHUB_COPILOT_CLIENT_ID", a.DEFAULT_GITHUB_CLIENT_ID)
    interval = int(code.get("interval", 5)) + 1
    deadline = time.time() + int(code.get("expires_in", 900))
    client = a.get_httpx_client()
    while time.time() < deadline:
        time.sleep(interval)
        r = client.post(url, headers=auth._get_github_headers(), json={
            "client_id": client_id, "device_code": code["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}).json()
        if "access_token" in r:
            write_private(Path(auth.access_token_file), r["access_token"])
            click.echo("Copilot login saved.")
            return
        if r.get("error") == "slow_down":
            interval += 5
        elif r.get("error") != "authorization_pending":
            raise click.ClickException(f"login failed: {r.get('error')}")
    raise click.ClickException("the code expired; run claude-copilot --login again")


def need_login() -> None:
    if not TOKEN.exists():
        raise click.ClickException("no Copilot login; run claude-copilot --login first")


# --- usage -------------------------------------------------------------------------------

def weekdays_left(until: datetime.date) -> int:
    """Weekdays from today up to the day before the reset, today included."""
    day, n = datetime.date.today(), 0
    while day < until:
        n += day.weekday() < 5
        day += datetime.timedelta(days=1)
    return n


def usage() -> None:
    """Print Copilot credits used and left this month, from Copilot's own quota answer.

    Uses an undocumented GitHub endpoint (the one Copilot's apps read); costs no credits.
    Any failure ends with a pointer to the Copilot settings page.
    """
    need_login()
    from litellm.llms.github_copilot import authenticator as a

    auth = a.Authenticator()
    try:
        r = a.get_httpx_client().get(a.DEFAULT_GITHUB_COPILOT_USER_URL,
                                     headers=auth._get_github_headers(TOKEN.read_text().strip()))
        r.raise_for_status()
        data = r.json()
        quota = data["quota_snapshots"]["premium_interactions"]
    except Exception as e:  # the endpoint is undocumented and may change
        raise click.ClickException(f"could not read Copilot usage ({type(e).__name__}: {e}); see {USAGE_PAGE}")
    plan = "Pro+" if "plus" in str(data.get("access_type_sku", "")) else str(data.get("copilot_plan", "?"))
    reset = str(data.get("quota_reset_date", "?"))
    click.echo(f"Copilot {plan} · resets {reset}")
    if quota.get("unlimited"):
        click.echo("  credits: unlimited")
    else:
        total, used, left = quota.get("entitlement", 0), quota.get("credits_used", 0), quota.get("remaining", 0)
        click.echo(f"  used  {used:>7,} / {total:,} credits ({100 * used / total if total else 0:.1f}%)")
        click.echo(f"  left  {left:>7,}")
        try:
            days = weekdays_left(datetime.date.fromisoformat(reset))
            if days:
                click.echo(f"  per day ~{left // days:,} for the {days} weekday{'s' if days != 1 else ''} left")
        except ValueError:
            pass
        if quota.get("overage_permitted"):
            click.echo(f"  overage allowed (used so far: {quota.get('overage_count', 0)})")
    state = load_state()
    if state.get("enabled"):
        answering = "answering" if proxy.healthy(state["port"]) else "NOT answering"
        click.echo(f"profile {state.get('profile', '?')} · proxy {answering}")
    else:
        click.echo("claude-copilot: disabled")


# --- model list --------------------------------------------------------------------------
#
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
    from .profiles import models_by_profile

    cache = load_models(sync)
    used = models_by_profile()
    groups: dict[str, list[dict]] = {}
    for m in cache["models"]:
        groups.setdefault(m["provider"], []).append(m)
    click.echo(f"Copilot models ({len(cache['models'])}, fetched {cache['fetched_at']}; "
               "refresh with --list-models --sync):")
    for provider, models in groups.items():
        click.echo(f"\n  {provider}")
        for m in models:
            mark = f"  ← {', '.join(used[m['id']])}" if m["id"] in used else ""
            click.echo(f"    {m['id']:<24} {m['name']}{mark}")
    click.echo("\nUse an id in profiles.yaml (e.g. small: claude-haiku-5.5); 'copilot/' is added for you.")
