#!/bin/sh
# Install claude-copilot as a command with uv (editable: changes in this repo apply at once).
# Safe to run again: it reinstalls in place.
set -e
cd "$(dirname "$0")"

if ! command -v uv >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    echo "uv not found; installing it with Homebrew"
    brew install uv
  else
    echo "uv not found: install it (https://docs.astral.sh/uv/) and run this again" >&2
    exit 1
  fi
fi

# -c pins every dependency to the scanned versions in the lock (uv ignores its hashes here);
# --verify then reinstalls them in strict hash mode and checks the files.
uv tool install --editable . --python 3.12 --reinstall -c src/claude_copilot/requirements.lock

bin=$(uv tool dir --bin)
case ":$PATH:" in
  *":$bin:"*) ;;
  *) echo "note: $bin is not on your PATH; run 'uv tool update-shell' and open a new terminal" ;;
esac

echo
"$bin/claude-copilot" --verify
echo
"$bin/claude-copilot" --status
echo
echo "Next: claude-copilot --login (once), then claude-copilot --enable"
