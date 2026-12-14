"""--verify: check this install against requirements.lock, the known-good dependencies.

requirements.lock pins every dependency to the version that was security-scanned, with the
sha256 of each file PyPI publishes for it. --verify does two things:

1. Reinstalls every locked package with uv in strict hash mode (--require-hashes): uv takes
   each file from PyPI or its cache and refuses any whose sha256 differs from the lock.
2. Checks the environment offline: every locked package is installed at its locked version,
   nothing is installed that the lock doesn't list, every installed file matches the hash in
   its package's RECORD (the file list a wheel installs), and nothing runs code at Python
   startup (a .pth line starting with "import", or sitecustomize/usercustomize).
"""
import base64
import hashlib
import importlib.metadata as metadata
import re
import shutil
import subprocess
import sys
import sysconfig
from importlib.resources import files
from pathlib import Path

import click
from packaging.markers import Marker
from packaging.utils import canonicalize_name

OWN = "claude-copilot"
LINE = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)\s*(?:;\s*(.+?))?\s*\\?$")
SHOWN = 40  # problems listed at most


def lock_file() -> Path:
    return Path(str(files("claude_copilot").joinpath("requirements.lock")))


def locked() -> tuple[dict[str, str], int]:
    """{package: version} for this platform, and how many locked packages are for others."""
    want, other = {}, 0
    for line in lock_file().read_text().splitlines():
        m = LINE.match(line)
        if not m:
            continue
        name, version, marker = m.groups()
        if marker and not Marker(marker).evaluate():
            other += 1
            continue
        want[canonicalize_name(name)] = version
    return want, other


def strict_reinstall() -> list[str]:
    """Step 1: reinstall the lock with uv, refusing any file whose hash differs."""
    uv = shutil.which("uv")
    if not uv:
        click.echo("downloads: uv not found, so the strict hash check was skipped")
        return []
    click.echo("downloads: reinstalling every locked package with uv in strict hash mode...")
    run = subprocess.run(
        [uv, "pip", "install", "--python", sys.executable, "--require-hashes", "--reinstall",
         "--quiet", "-r", str(lock_file())], capture_output=True, text=True)
    if run.returncode:
        return ["uv refused the install (a hash differs or a download failed):",
                *run.stderr.strip().splitlines()[-8:]]
    click.echo("  every file matched its sha256 in the lock")
    return []


def check_versions(want: dict[str, str]) -> tuple[int, list[str]]:
    """How many locked packages are at their version, and every mismatch or extra package."""
    have = {canonicalize_name(d.metadata["Name"]): d.version for d in metadata.distributions()}
    wrong = [f"{name}: locked {version}, installed {have.get(name, 'nothing')}"
             for name, version in want.items() if have.get(name) != version]
    extra = [f"{name} {version}: installed but not in the lock"
             for name, version in have.items() if name not in want and name != OWN]
    return len(want) - len(wrong), wrong + extra


def check_files() -> tuple[int, list[str]]:
    """Every installed file against the sha256 its RECORD lists."""
    ok, problems = 0, []
    for dist in metadata.distributions():
        for f in dist.files or []:
            if not f.hash:
                continue
            path = Path(dist.locate_file(f))
            if not path.exists():
                problems.append(f"{dist.metadata['Name']}: missing {f}")
                continue
            digest = hashlib.new(f.hash.mode, path.read_bytes()).digest()
            if base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == f.hash.value:
                ok += 1
            else:
                problems.append(f"{dist.metadata['Name']}: {f} changed since install")
    return ok, problems


def check_startup_hooks() -> list[str]:
    """Code that Python would run at every start: .pth import lines, sitecustomize."""
    site = Path(sysconfig.get_paths()["purelib"])
    problems = []
    for pth in sorted(site.glob("*.pth")):
        for line in pth.read_text(errors="replace").splitlines():
            if line.startswith(("import ", "import\t")):
                problems.append(f"{pth.name} runs code at Python startup: {line[:80]}")
    for name in ("sitecustomize.py", "usercustomize.py"):
        if (site / name).exists():
            problems.append(f"{name} in {site} runs code at Python startup")
    return problems


def verify() -> None:
    """Run both steps and print what each found; fail if anything is off."""
    want, other = locked()
    problems = strict_reinstall()
    at_version, version_problems = check_versions(want)
    click.echo(f"versions: {at_version} of {len(want)} locked packages at their locked version "
               f"({other} more are locked for other platforms)")
    ok, file_problems = check_files()
    click.echo(f"files: {ok} match the hashes recorded at install")
    hook_problems = check_startup_hooks()
    click.echo(f"startup hooks: {'none' if not hook_problems else len(hook_problems)}")
    problems += version_problems + file_problems + hook_problems
    if problems:
        shown = "\n  ".join(problems[:SHOWN])
        raise click.ClickException(f"{len(problems)} problem(s):\n  {shown}")
    click.echo(f"verified: this install matches the scanned lock (litellm {want.get('litellm', '?')})")
