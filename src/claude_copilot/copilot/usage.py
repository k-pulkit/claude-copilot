"""--usage: Copilot credits used and left this month, from Copilot's own quota answer."""
import datetime

import click

from ..paths import TOKEN, load_state
from ..proxy import server
from .errors import github_errors
from .login import need_login

USAGE_PAGE = "https://github.com/settings/copilot"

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
    with github_errors(f"could not read Copilot usage (see {USAGE_PAGE})"):  # undocumented endpoint
        r = a.get_httpx_client().get(a.DEFAULT_GITHUB_COPILOT_USER_URL,
                                     headers=auth._get_github_headers(TOKEN.read_text().strip()))
        r.raise_for_status()
        data = r.json()
        quota = data["quota_snapshots"]["premium_interactions"]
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
        answering = "answering" if server.healthy(state["port"]) else "NOT answering"
        click.echo(f"profile {state.get('profile', '?')} · proxy {answering}")
    else:
        click.echo("claude-copilot: disabled")
