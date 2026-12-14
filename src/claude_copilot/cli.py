"""The claude-copilot command (click).

One command with one action flag per call. The work lives in the other modules:
claude/ (profiles, switch), proxy/ (server, autostart), copilot/ (login, usage, models),
security/ (verify), and paths for the files they share.
"""
import sys
from pathlib import Path

import click

from .claude import profiles, switch
from .copilot import login, models, usage
from .security import verify

ACTIONS = ("login", "enable", "disable", "start", "status", "profiles", "init_profiles", "usage",
           "list_models", "verify")

EPILOG = """\b
Examples:
  claude-copilot --login                      once: GitHub device login for Copilot
  claude-copilot --enable                     default profile; open a new Claude Code session
  claude-copilot --enable --profile claude    switch profile while enabled
  claude-copilot --init-profiles              fresh profiles.yaml with current limits (backs up yours)
  claude-copilot --list-models                Copilot's models (cached)
  claude-copilot --list-models --sync         ask Copilot again (a few credits)
  claude-copilot --usage                      credits used and left this month
  claude-copilot --start                      restart the proxy after a reboot
  claude-copilot --disable                    put Claude Code back as it was
  claude-copilot --verify                     check the install against the scanned lock

\b
Files live in ~/.claude/claude-copilot/ (set CLAUDE_COPILOT_HOME to move them):
profiles.yaml, master_key, state.json, models.json, proxy.log, github_copilot/.
Docs: https://github.com/k-pulkit/claude-copilot
"""


@click.command(
    # allow_extra_args: so a comment pasted with a command (zsh passes "# ..." on as words
    # unless interactivecomments is set) can be ignored instead of failing the command.
    context_settings={"help_option_names": ["-h", "--help"], "max_content_width": 100,
                      "allow_extra_args": True},
    epilog=EPILOG,
)
@click.option("--login", is_flag=True,
              help="One-time GitHub device login for Copilot. Shows a code to approve in your browser.")
@click.option("--enable", is_flag=True,
              help="Start the local proxy and point Claude Code at Copilot, using a profile. "
                   "While enabled, use it again with --profile to switch.")
@click.option("--disable", is_flag=True,
              help="Put Claude Code's settings back exactly as before --enable, and stop the proxy.")
@click.option("--start", is_flag=True,
              help="Start the proxy again if it is enabled but stopped, e.g. after a reboot. "
                   "With autostart: true this runs at each login.")
@click.option("--status", is_flag=True, help="Show the login, the active profile and whether the proxy answers.")
@click.option("--profiles", is_flag=True, help="List your profiles and the model each one uses for each role.")
@click.option("--init-profiles", "--regenerate-profiles", "init_profiles", is_flag=True,
              help="Back up your profiles.yaml, then write the example shipped with this release, "
                   "with token limits from Copilot's current model list (no credits). Says what it "
                   "wrote; profiles only in your file stay in the backup.")
@click.option("--usage", is_flag=True,
              help="Copilot credits used and left this month, with a daily allowance. Costs no credits.")
@click.option("--list-models", "list_models", is_flag=True,
              help="List the Copilot models you can use, grouped by provider, marking the ones your "
                   "profiles use. Cached after the first call.")
@click.option("--verify", is_flag=True,
              help="Check this install against the scanned lock of dependencies: reinstall each one "
                   "with uv in strict hash mode, then check versions, file hashes and startup hooks.")
@click.option("--sync", is_flag=True,
              help="With --list-models: ask Copilot again instead of using the cache. Costs a few credits.")
@click.option("--profile", metavar="NAME",
              help="With --enable: the profile to use. Default: the 'default' profile in profiles.yaml.")
@click.option("--port", type=int, default=4100, show_default=True, help="Port for the local proxy.")
@click.option("--settings", "settings_file", type=click.Path(dir_okay=False, path_type=Path),
              default=Path.home() / ".claude/settings.json", show_default="~/.claude/settings.json",
              help="Claude Code settings file to change. Point it at a scratch file to try things safely.")
@click.pass_context
def main(ctx: click.Context, sync: bool, profile: str | None, port: int, settings_file: Path, **actions: bool) -> None:
    """Run Claude Code on your GitHub Copilot models through a local LiteLLM proxy.

    --enable starts the proxy on 127.0.0.1 (other devices on your network can't connect to it)
    and writes the proxy's address, its key and a profile's models into the "env" block of
    Claude Code's settings. --disable restores every value it changed. New Claude Code sessions
    pick up the change; sessions already open keep what they started with.

    A profile names the Copilot model for each role Claude Code uses: main, default (sonnet),
    strong (opus), small (haiku) and subagent. See --profiles and ~/.claude/claude-copilot/profiles.yaml.
    """
    if ctx.args:
        if not ctx.args[0].startswith("#"):
            raise click.UsageError(f"Got unexpected extra arguments ({' '.join(ctx.args)})")
        click.echo(f"note: ignored a pasted comment: {' '.join(ctx.args)}", err=True)
    if sys.version_info[:2] != (3, 12):
        click.echo(f"warning: running on Python {sys.version.split()[0]}; claude-copilot is made for 3.12 "
                   "(the scanned lock; 3.13 rejects many company proxies' certificates). Reinstall: "
                   "uv tool install --reinstall --python 3.12 <the same source>", err=True)
    chosen = [name for name in ACTIONS if actions[name]]
    if not chosen:
        click.echo(ctx.get_help())
        return
    if len(chosen) > 1:
        raise click.UsageError("use one action at a time: " + ", ".join("--" + c.replace("_", "-") for c in chosen))
    action = chosen[0]
    if profile and action != "enable":
        raise click.UsageError("--profile goes with --enable")
    if sync and action != "list_models":
        raise click.UsageError("--sync goes with --list-models")

    if action in ("login", "usage", "enable", "start", "list_models", "init_profiles"):
        profiles.apply_ca_bundle()  # these reach GitHub or start the proxy

    if action == "login":
        login.login()
    elif action == "enable":
        switch.enable(port, settings_file.expanduser(), profile)
    elif action == "disable":
        switch.disable()
    elif action == "start":
        switch.start()
    elif action == "status":
        switch.status()
    elif action == "profiles":
        profiles.list_profiles()
    elif action == "init_profiles":
        profiles.init_profiles()
    elif action == "usage":
        usage.usage()
    elif action == "verify":
        verify.verify()
    else:
        models.list_models(sync)
