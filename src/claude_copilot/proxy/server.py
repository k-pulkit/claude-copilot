"""The local LiteLLM proxy: start it, check it, stop it.

The proxy listens on 127.0.0.1 only, so other devices on your network cannot connect to it.
Its routes are in the packaged config.yaml: copilot/<id> goes to Copilot model <id>.
"""
import os
import signal
import subprocess
import time
import urllib.request
from importlib.resources import files

import click

from ..paths import LITELLM, LOG, master_key

START_TIMEOUT = 90  # seconds; LiteLLM takes ~10-20 s to start


def healthy(port: int) -> bool:
    """Whether a proxy answers its health check on this port."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health/liveliness", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def alive(pid: int) -> bool:
    """Whether a process with this pid still runs."""
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def start(port: int) -> int | None:
    """Start LiteLLM in the background and wait until it answers.

    Returns its pid, or None when a proxy already answers on the port (it is then left alone,
    and --disable will not stop it).
    """
    if healthy(port):
        click.echo(f"proxy already answering on 127.0.0.1:{port}")
        return None
    config = files("claude_copilot.proxy").joinpath("config.yaml")
    # LITELLM_LOCAL_MODEL_COST_MAP: use the price list bundled with LiteLLM instead of
    # downloading it from LiteLLM's GitHub main branch at every start.
    env = dict(os.environ, LITELLM_MASTER_KEY=master_key(), LITELLM_LOCAL_MODEL_COST_MAP="True")
    LOG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    log = open(LOG, "a")
    proc = subprocess.Popen(
        [str(LITELLM), "--config", str(config), "--host", "127.0.0.1", "--port", str(port)],
        env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True,
    )
    for _ in range(START_TIMEOUT):
        if healthy(port):
            click.echo(f"proxy started on 127.0.0.1:{port} (pid {proc.pid}, log {LOG})")
            return proc.pid
        if proc.poll() is not None:
            raise click.ClickException(f"proxy exited early (code {proc.returncode}); see {LOG}")
        time.sleep(1)
    proc.terminate()
    raise click.ClickException(f"proxy did not answer within {START_TIMEOUT} s; see {LOG}")


def stop(pid: int | None) -> None:
    """Stop the proxy we started; a proxy that was running before --enable is left running."""
    if pid and alive(pid):
        os.kill(pid, signal.SIGTERM)
        click.echo(f"stopped the proxy (pid {pid})")
    elif pid is None:
        click.echo("left the proxy running: it was already running before --enable")
