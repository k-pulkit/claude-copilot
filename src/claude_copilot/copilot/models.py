"""--list-models: the Copilot models you can use, with their token limits."""
import click

from . import catalog
from .login import need_login

# The order providers are listed in; others follow in name order.
VENDORS = ["Anthropic", "Google", "OpenAI", "xAI", "Moonshot AI", "Microsoft"]


def list_models(sync: bool) -> None:
    """Print Copilot's usable models grouped by provider, marking the ones your profiles use."""
    from ..claude.profiles import models_by_profile

    need_login()
    models, fetched = catalog.load(refresh=sync, strict=True)
    usable = {i: m for i, m in models.items() if m["usable"]}
    used = models_by_profile()
    groups: dict[str, list[str]] = {}
    for model_id in sorted(usable):
        groups.setdefault(usable[model_id]["vendor"], []).append(model_id)
    order = sorted(groups, key=lambda v: (VENDORS.index(v) if v in VENDORS else len(VENDORS), v))
    click.echo(f"Copilot models ({len(usable)}, read {fetched}; refresh with --list-models --sync):")
    click.echo(f"\n    {'model':<24} {'input':>6} {'output':>6}  name")
    for vendor in order:
        click.echo(f"\n  {vendor}")
        for model_id in groups[vendor]:
            m = usable[model_id]
            mark = f"  ← {', '.join(used[model_id])}" if model_id in used else ""
            click.echo(f"    {model_id:<24} {catalog.short(m['prompt']):>6} "
                       f"{catalog.short(catalog.output_limit(m)):>6}  {m['name']}{mark}")
    missing = sorted(set(used) - set(usable))
    if missing:
        click.echo(f"\nnot offered to you (or turned off by your organization): {', '.join(missing)}")
    click.echo("\ninput: tokens Copilot accepts per request; --enable sets the main model's as the context window.")
    click.echo("output: the most to set as CLAUDE_CODE_MAX_OUTPUT_TOKENS (fits after a full prompt).")
    click.echo("Use an id in profiles.yaml (e.g. small: claude-haiku-5.5); 'copilot/' is added for you.")
