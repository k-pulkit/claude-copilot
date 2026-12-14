"""claude-copilot: run Claude Code on GitHub Copilot models through a local LiteLLM proxy.

  claude-copilot --login     one-time GitHub device login for Copilot
  claude-copilot --enable [--profile NAME]
                             start the proxy (if needed) and point Claude Code at a profile;
                             while enabled, --enable --profile NAME switches profile
  claude-copilot --profiles  list the profiles and their models
  claude-copilot --usage     Copilot credits used and left this month
  claude-copilot --disable   restore Claude Code's settings and stop the proxy
  claude-copilot --status    show what is on

--enable writes these keys into the "env" block of ~/.claude/settings.json, remembering any
values they had before; --disable puts those values back (or removes the keys). Every change
first copies settings.json to settings.json.bak-<time>. New Claude Code sessions pick up the
change; sessions already open keep what they started with.

Profiles live in ~/.claude/claude-copilot/profiles.yaml (made from the packaged example on
first use): each names the model for main, opus, sonnet, haiku and subagent.

Files: everything lives in ~/.claude/claude-copilot/: profiles.yaml, the proxy's master key,
the state of --enable, proxy.log and the Copilot login (github_copilot/access-token).
"""
import argparse
import json
import os
import secrets
import signal
import subprocess
import sys
import time
import urllib.request
from importlib.resources import files
from pathlib import Path

HOME = Path(os.getenv("CLAUDE_COPILOT_HOME", Path.home() / ".claude/claude-copilot"))
KEY = HOME / "master_key"
STATE = HOME / "state.json"  # pid, port, settings path and the values we replaced
LOG = HOME / "proxy.log"
# LiteLLM reads the Copilot login from GITHUB_COPILOT_TOKEN_DIR; keep it with the rest of our files.
TOKEN_DIR = Path(os.getenv("GITHUB_COPILOT_TOKEN_DIR", HOME / "github_copilot"))
os.environ["GITHUB_COPILOT_TOKEN_DIR"] = str(TOKEN_DIR)  # for login() and the proxy we start
TOKEN = TOKEN_DIR / "access-token"
LITELLM = Path(sys.executable).parent / "litellm"  # installed next to this tool's Python by uv

PROFILES = HOME / "profiles.yaml"  # yours to edit; seeded from the package's profiles.yaml

# Profile key -> the Claude Code env variable it sets (see profiles.yaml).
ROLES = {
    "main": "ANTHROPIC_MODEL",
    "opus": "ANTHROPIC_DEFAULT_OPUS_MODEL",
    "sonnet": "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "haiku": "ANTHROPIC_DEFAULT_HAIKU_MODEL",
    "subagent": "CLAUDE_CODE_SUBAGENT_MODEL",
}
# Friendlier names for Claude Code's size slots; either name works in a profile.
ALIASES = {"strong": "opus", "default": "sonnet", "small": "haiku"}
SLOT_NAME = {slot: friendly for friendly, slot in ALIASES.items()}


def role_label(env_key: str) -> str:
    """How a role is shown: 'small    (haiku)', or 'main' for roles with one name."""
    slot = next(role for role, key in ROLES.items() if key == env_key)
    return f"{SLOT_NAME[slot]:<8} ({slot})" if slot in SLOT_NAME else slot

# Every settings key this tool may write; their values before --enable are kept to restore.
MANAGED = ["ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", *ROLES.values()]


def load_profiles() -> dict:
    """The profiles file, made from the packaged example on first use."""
    import yaml

    if not PROFILES.exists():
        PROFILES.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        PROFILES.write_text(files("claude_copilot").joinpath("profiles.yaml").read_text())
    data = yaml.safe_load(PROFILES.read_text()) or {}
    if not isinstance(data.get("profiles"), dict) or not data["profiles"]:
        sys.exit(f"{PROFILES}: needs a 'profiles:' map with at least one profile")
    return data


def profile_env(name: str | None) -> tuple[str, dict]:
    """The profile's name and the model env it sets; checks every key and value."""
    data = load_profiles()
    name = name or data.get("default") or next(iter(data["profiles"]))
    profile = data["profiles"].get(name)
    if profile is None:
        sys.exit(f"no profile '{name}' in {PROFILES}; have: {', '.join(data['profiles'])}")
    if not isinstance(profile, dict) or not profile:
        sys.exit(f"profile '{name}' in {PROFILES} sets no models")
    unknown = {k for k in profile if ALIASES.get(k, k) not in ROLES}
    if unknown:
        names = ["main", "default/sonnet", "strong/opus", "small/haiku", "subagent"]
        sys.exit(f"profile '{name}': unknown key(s) {', '.join(sorted(unknown))}; use {', '.join(names)}")
    env, seen = {}, {}
    for key, model in profile.items():
        role = ALIASES.get(key, key)
        if role in seen:
            sys.exit(f"profile '{name}': '{seen[role]}' and '{key}' set the same role; keep one")
        seen[role] = key
        if not isinstance(model, str) or not model.strip():
            sys.exit(f"profile '{name}': '{key}' needs a model id")
        model = model.strip()
        env[ROLES[role]] = model if model.startswith("copilot/") else f"copilot/{model}"
    return name, env


def write_private(path: Path, text: str) -> None:
    """Write text to a file only the owner can read, replacing it in one step."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    tmp.replace(path)


def master_key() -> str:
    """The key clients send to the proxy; made on first use."""
    if not KEY.exists():
        write_private(KEY, "sk-" + secrets.token_hex(32) + "\n")
    return KEY.read_text().strip()


def healthy(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health/liveliness", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def read_settings(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def write_settings(path: Path, data: dict) -> None:
    if path.exists():
        write_private(path.with_name(f"{path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}"), path.read_text())
    write_private(path, json.dumps(data, indent=2) + "\n")


def login() -> None:
    """GitHub device login, saved where LiteLLM looks for it.

    LiteLLM's own login gives each code only 1 minute; this waits for the code's full
    lifetime (about 15 minutes). The token goes to the file and is never printed.
    """
    from litellm.llms.github_copilot import authenticator as a

    auth = a.Authenticator()
    code = auth._get_device_code()
    print(f"Open {code['verification_uri']} and enter code {code['user_code']}", flush=True)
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
            print("Copilot login saved.")
            return
        if r.get("error") == "slow_down":
            interval += 5
        elif r.get("error") != "authorization_pending":
            sys.exit(f"login failed: {r.get('error')}")
    sys.exit("the code expired; run claude-copilot --login again")


def start_proxy(port: int) -> int | None:
    """Start LiteLLM in the background; returns its pid, or None if one is already answering."""
    if healthy(port):
        print(f"proxy already answering on 127.0.0.1:{port}")
        return None
    config = files("claude_copilot").joinpath("config.yaml")
    env = dict(os.environ, LITELLM_MASTER_KEY=master_key())
    LOG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    log = open(LOG, "a")
    proc = subprocess.Popen(
        [str(LITELLM), "--config", str(config), "--host", "127.0.0.1", "--port", str(port)],
        env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True,
    )
    for _ in range(90):
        if healthy(port):
            print(f"proxy started on 127.0.0.1:{port} (pid {proc.pid}, log {LOG})")
            return proc.pid
        if proc.poll() is not None:
            sys.exit(f"proxy exited early (code {proc.returncode}); see {LOG}")
        time.sleep(1)
    proc.terminate()
    sys.exit(f"proxy did not answer within 90 s; see {LOG}")


def restore(env: dict, previous: dict, keys) -> None:
    """Put keys back to their values before --enable (None: the key was not there)."""
    for key in keys:
        old = previous.get(key)
        if old is None:
            env.pop(key, None)
        else:
            env[key] = old


def enable(port: int, settings: Path, profile: str | None) -> None:
    """Start the proxy and apply a profile; when already enabled, switch to the profile."""
    if not TOKEN.exists():
        sys.exit(f"no Copilot login at {TOKEN}; run claude-copilot --login first")
    name, models = profile_env(profile)  # checked before anything changes
    state = load_state()
    if state.get("enabled"):
        if Path(state["settings"]) != settings or state["port"] != port:
            sys.exit(f"enabled on {state['settings']} (port {state['port']}); "
                     "run claude-copilot --disable before changing --settings or --port")
        if not healthy(port):
            state["pid"] = start_proxy(port)
    else:
        state = {"enabled": True, "pid": start_proxy(port), "port": port, "settings": str(settings)}
    data = read_settings(settings)
    env = data.setdefault("env", {})
    if "previous" not in state:
        state["previous"] = {k: env.get(k) for k in MANAGED}
    restore(env, state["previous"], ROLES.values())  # a key the new profile leaves out goes back
    env.update({"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{port}", "ANTHROPIC_AUTH_TOKEN": master_key(), **models})
    write_settings(settings, data)
    switched = state.get("profile") not in (None, name)
    state["profile"] = name
    write_private(STATE, json.dumps(state, indent=1))
    print(f"{'switched to' if switched else 'Claude Code now uses'} profile '{name}' ({settings}):")
    for key, model in models.items():
        print(f"  {role_label(key):<17} {model}")
    print("Open a new Claude Code session to use it.")


def disable() -> None:
    state = load_state()
    if not state.get("enabled"):
        sys.exit("not enabled (nothing to restore)")
    settings = Path(state["settings"])
    data = read_settings(settings)
    env = data.get("env", {})
    restore(env, state["previous"], state["previous"])
    if not env:
        data.pop("env", None)
    write_settings(settings, data)
    print(f"restored Claude Code settings ({settings})")
    pid = state.get("pid")
    if pid and alive(pid):
        os.kill(pid, signal.SIGTERM)
        print(f"stopped the proxy (pid {pid})")
    elif pid is None:
        print("left the proxy running: it was already running before --enable")
    STATE.unlink()


def status() -> None:
    state = load_state()
    print(f"Copilot login: {'yes' if TOKEN.exists() else 'no (run --login)'}")
    if not state.get("enabled"):
        print("disabled")
        return
    pid = state.get("pid")
    print(f"enabled · profile {state.get('profile', '?')} · settings {state['settings']} · "
          f"proxy 127.0.0.1:{state['port']} {'answering' if healthy(state['port']) else 'NOT answering'}"
          f"{f' (pid {pid})' if pid else ' (started outside this tool)'}")


USAGE_PAGE = "https://github.com/settings/copilot"


def weekdays_left(until: "datetime.date") -> int:
    """Weekdays from today up to the day before the reset, today included."""
    import datetime

    day, n = datetime.date.today(), 0
    while day < until:
        n += day.weekday() < 5
        day += datetime.timedelta(days=1)
    return n


def usage() -> None:
    """Copilot credits used and left this month, from Copilot's own quota answer.

    Uses an undocumented GitHub endpoint (the one Copilot clients read); costs no credits.
    """
    import datetime

    if not TOKEN.exists():
        sys.exit("no Copilot login; run claude-copilot --login first")
    from litellm.llms.github_copilot import authenticator as a

    auth = a.Authenticator()
    try:
        r = a.get_httpx_client().get(a.DEFAULT_GITHUB_COPILOT_USER_URL,
                                     headers=auth._get_github_headers(TOKEN.read_text().strip()))
        r.raise_for_status()
        data = r.json()
        quota = data["quota_snapshots"]["premium_interactions"]
    except Exception as e:  # any failure: the endpoint is undocumented and may change
        sys.exit(f"could not read Copilot usage ({type(e).__name__}: {e}); see {USAGE_PAGE}")
    plan = "Pro+" if "plus" in str(data.get("access_type_sku", "")) else str(data.get("copilot_plan", "?"))
    reset = str(data.get("quota_reset_date", "?"))
    print(f"Copilot {plan} · resets {reset}")
    if quota.get("unlimited"):
        print("  credits: unlimited")
    else:
        total, used, left = quota.get("entitlement", 0), quota.get("credits_used", 0), quota.get("remaining", 0)
        pct = 100 * used / total if total else 0
        print(f"  used  {used:>7,} / {total:,} credits ({pct:.1f}%)")
        print(f"  left  {left:>7,}")
        try:
            days = weekdays_left(datetime.date.fromisoformat(reset))
            if days:
                print(f"  per day ~{left // days:,} for the {days} weekday{'s' if days != 1 else ''} left")
        except ValueError:
            pass
        if quota.get("overage_permitted"):
            print(f"  overage allowed (used so far: {quota.get('overage_count', 0)})")
    state = load_state()
    if state.get("enabled"):
        print(f"profile {state.get('profile', '?')} · proxy {'answering' if healthy(state['port']) else 'NOT answering'}")
    else:
        print("claude-copilot: disabled")


def list_profiles() -> None:
    data = load_profiles()
    current = load_state().get("profile")
    default = data.get("default")
    print(f"profiles in {PROFILES}:")
    for name in data["profiles"]:
        tags = [t for t, on in (("default", name == default), ("in use", name == current)) if on]
        _, models = profile_env(name)
        print(f"\n  {name}{'  (' + ', '.join(tags) + ')' if tags else ''}")
        for key, model in models.items():
            print(f"    {role_label(key):<17} {model}")


def main() -> None:
    p = argparse.ArgumentParser(prog="claude-copilot", description=__doc__.split("\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--login", action="store_true", help="one-time GitHub device login for Copilot")
    g.add_argument("--enable", action="store_true", help="start the proxy and point Claude Code at it")
    g.add_argument("--disable", action="store_true", help="restore Claude Code settings and stop the proxy")
    g.add_argument("--status", action="store_true", help="show whether it is on")
    g.add_argument("--profiles", action="store_true", help="list the profiles and their models")
    g.add_argument("--usage", action="store_true", help="Copilot credits used and left this month")
    p.add_argument("--profile", help="profile for --enable (default: the file's 'default'); "
                                     "--enable --profile X while enabled switches to X")
    p.add_argument("--port", type=int, default=4100, help="proxy port (default 4100)")
    p.add_argument("--settings", type=Path, default=Path.home() / ".claude/settings.json",
                   help="Claude Code settings file (default ~/.claude/settings.json)")
    a = p.parse_args()
    if a.profile and not a.enable:
        p.error("--profile goes with --enable")
    if a.login:
        login()
    elif a.enable:
        enable(a.port, a.settings.expanduser(), a.profile)
    elif a.disable:
        disable()
    elif a.profiles:
        list_profiles()
    elif a.usage:
        usage()
    else:
        status()
