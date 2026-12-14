"""--login: GitHub's device login for Copilot, saved where LiteLLM looks for it."""
import os
import time
from pathlib import Path

import click

from ..paths import TOKEN, write_private
from .errors import github_errors

def login() -> None:
    """GitHub device login, saved where LiteLLM looks for it.

    LiteLLM's own login gives each code only 1 minute; this waits for the code's full
    lifetime (about 15 minutes). The token goes to the file and is never printed.
    """
    from litellm.llms.github_copilot import authenticator as a

    auth = a.Authenticator()
    with github_errors("could not start the GitHub login"):
        code = auth._get_device_code()
    click.echo(f"Open {code['verification_uri']} and enter code {code['user_code']}")
    url = os.getenv("GITHUB_COPILOT_ACCESS_TOKEN_URL", a.DEFAULT_GITHUB_ACCESS_TOKEN_URL)
    client_id = os.getenv("GITHUB_COPILOT_CLIENT_ID", a.DEFAULT_GITHUB_CLIENT_ID)
    interval = int(code.get("interval", 5)) + 1
    deadline = time.time() + int(code.get("expires_in", 900))
    client = a.get_httpx_client()
    while time.time() < deadline:
        time.sleep(interval)
        with github_errors("could not check the GitHub login"):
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
