# claude-copilot

Run [Claude Code](https://claude.com/claude-code) on the models in your **GitHub Copilot**
subscription: Gemini, GPT, MAI, and Copilot's own Claude models.

One command starts a small local proxy and points Claude Code at it. Another puts everything
back exactly as it was.

> **An experiment, for learning.** This repo is a personal project to learn how Claude Code,
> LiteLLM and GitHub Copilot fit together, and how different models handle Claude Code's
> tools. It isn't affiliated with or supported by Anthropic, GitHub or LiteLLM. It relies on
> details that may change without notice, such as Copilot's model list and LiteLLM's Copilot
> login. Expect rough edges, and check
> [Copilot's terms](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features#github-copilot)
> before relying on it.

| Command | What it does |
|---|---|
| `claude-copilot --enable` | Claude Code now runs on Copilot |
| `claude-copilot --enable --profile claude` | switch to another set of models |
| `claude-copilot --enable --profile anthropic` | Anthropic's API with your own key, no proxy |
| `claude-copilot --disable` | back to normal |

> **Scanned for safety.** LiteLLM, the proxy this tool runs, was hit by supply-chain attacks
> on PyPI in 2026. So every dependency is pinned to a version that was scanned, in
> [`requirements.lock`](requirements.lock), with PyPI's hash for each file.
> The scan checked that:
>
> - LiteLLM 1.113.4's Python code is identical to its GitHub source at that tag.
> - Every installed file matches the hash in its wheel.
> - No package adds code that runs at Python startup (the trick the 2026 attacks used).
> - No package in the environment has a known advisory or malware report in [OSV](https://osv.dev).
>
> `claude-copilot --verify` checks your own install against that scan at any time: PyPI's
> hashes, the locked versions, unchanged files and no startup code. See
> [Checking the install](#checking-the-install).

## How it works

```
Claude Code ──► LiteLLM proxy (127.0.0.1:4100) ──► GitHub Copilot
  asks for         turns "copilot/<id>"              answers with
  copilot/<id>     into Copilot model <id>           your Copilot plan
```

- **`--enable`** starts [LiteLLM](https://github.com/BerriAI/litellm) on `127.0.0.1:4100`.
  It listens on your computer's own address only, so other devices on your network can't
  connect to it. Then it writes a few settings into the `env` block of
  `~/.claude/settings.json`: the proxy's address, its key, and the model for each role.
- **Claude Code** sends its requests to the proxy, with model names like
  `copilot/gemini-4-hydrogen`.
- **LiteLLM** has one rule: `copilot/*` goes to Copilot. So any Copilot model works,
  without changing its config.
- **`--disable`** puts back each setting it changed (or removes it, if it wasn't there),
  then stops the proxy.

Before every change, your settings file is copied to `settings.json.bak-<time>`.

A profile can also skip Copilot and send Claude Code straight to another endpoint, such as
Anthropic's API with your own key. See [Direct profiles](#direct-profiles-claude-without-copilot).

## Install

Needs macOS or Linux and a GitHub Copilot plan.

```sh
git clone https://github.com/k-pulkit/claude-copilot.git ~/Dev/claude-copilot
~/Dev/claude-copilot/setup.sh
```

`setup.sh` installs [uv](https://docs.astral.sh/uv/) with Homebrew if it's missing. Then it
installs the `claude-copilot` command with `uv tool install --editable`, so edits in the repo
apply at once, with every dependency pinned to the scanned versions in the lock. Last, it runs
`claude-copilot --verify` (see [Checking the install](#checking-the-install)). It's safe to
run again.

### From a release, without cloning

Each release on the [Releases page](https://github.com/k-pulkit/claude-copilot/releases) has:

- `claude_copilot-<version>-py3-none-any.whl`: the installable package
- `claude_copilot-<version>.tar.gz`: the source package
- `claude-copilot-<version>.zip`: the whole repo, including `bench/` and `setup.sh`

Install a version straight from the tag, pinned to that version's lock, then check it:

```sh
uv tool install --python 3.12 git+https://github.com/k-pulkit/claude-copilot@v0.5.10 -c https://raw.githubusercontent.com/k-pulkit/claude-copilot/v0.5.10/requirements.lock
claude-copilot --verify
```

Or download the wheel and install that file:

```sh
gh release download v0.5.10 -R k-pulkit/claude-copilot -p '*.whl'
uv tool install --python 3.12 ./claude_copilot-0.5.10-py3-none-any.whl -c https://raw.githubusercontent.com/k-pulkit/claude-copilot/v0.5.10/requirements.lock
claude-copilot --verify
```

Keep `--python 3.12`: the lock and the scan are for Python 3.12, and uv doesn't enforce that by
itself. To move an existing install, add `--reinstall` to the same command.

Leave out `-c` and uv picks the newest versions of LiteLLM's dependencies, which nobody has
scanned. `--verify` would then flag and replace them, but only after they were installed.

### Checking the install

LiteLLM has been the target of supply-chain attacks: poisoned releases on PyPI that stole
credentials, such as 1.82.7 and 1.82.8 in March 2026. Their malware hid in a `.pth` file,
which Python runs at every start. So claude-copilot ships
[`requirements.lock`](requirements.lock), which pins every dependency to
the version that was scanned, with the sha256 of each file PyPI publishes for it.

LiteLLM 1.113.4 and its dependencies were scanned in December 2026, without running them:

| Check | Result |
|---|---|
| Known attacks: LiteLLM 1.82.7, 1.82.8 and 1.107.0 | not these versions |
| Every installed file against the hash in its wheel (17,219 files) | all match |
| LiteLLM's Python code against its GitHub source at the v1.113.4 tag | 4,065 files identical |
| The two built parts: the compiled Rust module and the web UI | built from that source; only provider, cloud-login and documentation addresses; no outside scripts |
| Code that runs at Python startup (`.pth` import lines, `sitecustomize`) | none |
| Hidden code: `exec` or `eval` of decoded data, embedded blobs | none (one base64 test image) |
| All 146 packages against [OSV](https://osv.dev), which also lists known malware | no advisories |

The scan found one thing to harden: LiteLLM downloads its price list from GitHub at every
start. The proxy turns that off (see [Good to know](#good-to-know)).

`claude-copilot --verify` checks your install against that lock in two steps:

1. **Downloads.** It reinstalls every locked package with uv in strict hash mode
   (`--require-hashes`). uv refuses any file whose sha256 differs from the lock. A
   reinstall from uv's cache takes about a second.
2. **What's on disk.** Every locked package must be at its locked version, and nothing else
   may be installed. Every installed file must match the hash recorded when it was installed.
   And nothing may run at Python startup: no `.pth` line starting with `import`, and no
   `sitecustomize`.

```
downloads: reinstalling every locked package with uv in strict hash mode...
  every file matched its sha256 in the lock
versions: 145 of 145 locked packages at their locked version (5 more are locked for other platforms)
files: 17219 match the hashes recorded at install
startup hooks: none
verified: this install matches the scanned lock (litellm 1.113.4)
```

Limits: the hashes prove you got the files that were scanned, not that those files are safe.
And someone who can already change files in the install could change the lock too. Update the
lock only after scanning the new versions; the command that makes it is in its header.

### Making a release

Set `version` in `pyproject.toml`, commit, then push a matching tag:

```sh
git tag v0.5.10 && git push origin v0.5.10
```

The [release workflow](.github/workflows/release.yml) checks that the tag matches the version,
builds the package, checks that it installs with the lock and passes `--verify`, and publishes
the release with the three files.

## Quick start

Run these one at a time:

1. `claude-copilot --login` once. It shows a GitHub code; approve it in your browser.
2. `claude-copilot --enable` starts the proxy and switches Claude Code to Copilot.
3. `claude` starts a NEW Claude Code session, which now uses Copilot.
4. `claude-copilot --disable` when you're done.

Sessions that were already open keep the settings they started with. Only new sessions switch.

## Commands

| Command | What it does |
|---|---|
| `--login` | One-time GitHub device login for Copilot. The code stays valid for about 15 minutes. |
| `--enable [--profile NAME]` | Starts the proxy if needed and applies a profile. If already enabled, switches to `NAME`. |
| `--disable` | Restores Claude Code's settings, stops the proxy if `--enable` started it, and removes the login agent. |
| `--start` | Starts the proxy again if it is enabled but stopped, for example after a reboot. |
| `--status` | Shows the login, the active profile, and whether the proxy answers. |
| `--profiles` | Lists the profiles and the model for each role. |
| `--init-profiles` | Backs up your `profiles.yaml` to `profiles.yaml.bak-<time>`, then writes the example shipped with this release, with each profile's token limits read from Copilot's current model list (no credits). It prints the profiles it wrote, the limits it set, and any profiles that are only in the backup. `--regenerate-profiles`, its name in v0.5.8, still works. |
| `--usage` | Shows Copilot credits used and left this month, and a daily allowance until the reset. |
| `--list-models [--sync]` | Lists the Copilot models you can use, grouped by provider, with each one's input limit and the output setting to use, marking the ones your profiles use. The list is cached; `--sync` asks Copilot again. |
| `--verify` | Checks the install against the scanned lock: a strict hash reinstall, then versions, file hashes and startup hooks. See [Checking the install](#checking-the-install). |

Options: `--port` (default `4100`) and `--settings` (default `~/.claude/settings.json`). With
`--settings /tmp/x.json`, you can try everything without touching your real settings.

## Profiles

A profile names a Copilot model for each role Claude Code uses. Profiles live in
`~/.claude/claude-copilot/profiles.yaml`, which is created from
[the example](src/claude_copilot/claude/profiles.yaml) the first time you use the tool. After that
the file is yours: the tool overwrites it only when you run `--init-profiles`, which backs
it up first. Use that after an upgrade to get the new example, or when Copilot changes its
models' limits, then copy back any profiles of your own from the backup.

```yaml
default: hydrogen
autostart: true                  # restart the proxy at login while enabled (macOS)
# ca_bundle: ~/certs/company-ca.pem   # only on company networks that re-sign HTTPS

env:                             # extra Claude Code settings, for every profile
  CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: 1
  API_TIMEOUT_MS: 600000

profiles:
  hydrogen:
    main: gemini-4-hydrogen      # the model a new session starts with
    default: gemini-4-hydrogen   # everyday work: /model sonnet, most subagents
    strong: claude-opus-5.5      # hard problems: /model opus
    small: claude-haiku-5.5      # background work, haiku subagents
    subagent: claude-haiku-5.5   # every subagent
  claude:
    main: claude-sonnet-5.5
    # ...
    env:                         # this profile only; wins over the top-level env
      CLAUDE_CODE_MAX_OUTPUT_TOKENS: 32000   # cap replies (else picked from Copilot's limits)
  anthropic:                     # direct: Anthropic's API, no Copilot, no proxy
    main: claude-sonnet-5-5      # Anthropic model ids, used as written
    # ...
    env:
      ANTHROPIC_BASE_URL: https://api.anthropic.com
      ANTHROPIC_API_KEY: os.environ/ANTHROPIC_API_KEY   # read from your shell
```

| Key | Role in Claude Code | Setting it writes |
|---|---|---|
| `main` | the model a new session starts with | `ANTHROPIC_MODEL` |
| `default` or `sonnet` | everyday work: `/model sonnet`, most subagents | `ANTHROPIC_DEFAULT_SONNET_MODEL` |
| `strong` or `opus` | hard problems: `/model opus`, opus subagents | `ANTHROPIC_DEFAULT_OPUS_MODEL` |
| `small` or `haiku` | cheap and fast: background work, haiku subagents | `ANTHROPIC_DEFAULT_HAIKU_MODEL` |
| `subagent` | one model for every subagent | `CLAUDE_CODE_SUBAGENT_MODEL` |

Claude Code names its roles by size: opus, sonnet and haiku. You still type those names
inside Claude Code, for example `/model opus` or `"model": "haiku"` in a subagent. In a
profile you can use either name for a role, but not both. Leave a role out to keep Claude
Code's default. Write plain Copilot model IDs; the `copilot/` prefix is added for you.

### Other settings in the file

| Key | What it does |
|---|---|
| `env:` (top level) | Any other Claude Code setting, as env variables, for every profile. |
| `env:` (in a profile) | The same, for that profile only. It wins over the top level on the same name. |
| `autostart:` | `true`: while enabled, a macOS login agent runs `claude-copilot --start` at each login, so the proxy is back after a reboot. `--disable` removes it. |
| `ca_bundle:` | Only on company networks whose proxy re-signs HTTPS. The path of a PEM file with your company's CA certificate, which `--login`, `--usage`, `--list-models` and the proxy then trust, also when the login agent starts the proxy. See [Good to know](#good-to-know). |

`--disable` puts each `env` value back to what it was before. The `env` blocks can't set the
model settings; use the role keys for models.

A value written as `os.environ/NAME` comes from your shell's variable `NAME` when `--enable`
runs, the same syntax LiteLLM uses. For example, `ANTHROPIC_API_KEY: os.environ/ANTHROPIC_API_KEY`
keeps the key out of `profiles.yaml`. If `NAME` isn't set, `--enable` stops with an error and
changes nothing. `--profiles` shows such a value as `(from $NAME)`. Claude Code reads only its
settings file, so `--enable` still writes the value itself into `settings.json`.

### Direct profiles: Claude without Copilot

A profile's own `env:` may set `ANTHROPIC_BASE_URL` together with a key. For example, the
`anthropic` profile above sends Claude Code to `https://api.anthropic.com` with your API
key, read from your shell's `ANTHROPIC_API_KEY`. You can write the key in the file instead;
`--enable` refuses a value that starts with `your-`, the placeholder older releases shipped.

There are two ways to give the key, because servers expect it in different headers:

| Key | Sent as | Use it for |
|---|---|---|
| `ANTHROPIC_API_KEY` | `x-api-key: <key>` | Anthropic's own API (`sk-ant-api…` keys) |
| `ANTHROPIC_AUTH_TOKEN` | `Authorization: Bearer <token>` | gateways and proxies that want a bearer token |

Any of these keys may also be `null`, which means "as it was before `--enable`".

Such a profile is called direct, and three things change while it is in use:

- The proxy isn't needed, so switching to the profile stops it. Switching back to a Copilot
  profile starts it again.
- The models are used as written, without the `copilot/` prefix. Leave the roles out to keep
  Claude Code's defaults.
- The Copilot login isn't needed, and autostart does nothing.

Only a profile's own `env:` can set these keys, not the top-level one. A key set without a
URL is refused, because it would go to the proxy. A profile that holds a real
key makes `profiles.yaml` a secret file: the tool creates it readable only by you, and
warns if others can read it. `--profiles` and `--enable` print `(set)` instead of the key.

The example turns on two settings for every profile:

- `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: 1`: Claude Code sends no telemetry, error
  reports or update checks to Anthropic.
- `API_TIMEOUT_MS: 600000`: Claude Code waits up to 10 minutes for a reply. Slower Copilot
  models can take minutes on a long answer.

### Shipped profiles

| Profile | Main / default | Strong | Small | Why |
|---|---|---|---|---|
| `anthropic` (direct) | Claude Sonnet 5.5 | Claude Opus 5.5 | Claude Haiku 5.5 | Anthropic's API with your own key, no Copilot |
| `hydrogen` (default) | Gemini 4 Hydrogen | Claude Opus 5.5 | Claude Haiku 5.5, also every subagent | best value in the tests |
| `claude` | Claude Sonnet 5.5 | Claude Opus 5.5 | Claude Haiku 5.5 | Claude models throughout; replies capped at 32k tokens |
| `sol` | GPT-6.2 Sol | Claude Opus 5.5 | MAI Code 2 Flash | Copilot's top tier at half Opus's price; not in the tests yet |
| `neon` | Gemini 4 Neon | Claude Opus 5.5 | Claude Haiku 5.5 | stronger than Hydrogen in reviews, twice its price; not in the tests yet |
| `mai` | MAI Code 2 | Claude Opus 5.5 | MAI Code 2 Flash | about an eighth of Opus at its sale price (until May 2027); weaker on large changes in reviews; not in the tests yet |
| `cheap` | Claude Haiku 5.5 | Gemini 4 Hydrogen | MAI Code 2 Flash | lowest cost that still passed every test |
| `auto` | Copilot picks per message | Claude Opus 5.5 | MAI Code 2 Flash | Copilot's auto mode, 10% cheaper |
| `fusion` | Copilot picks per message | Claude Opus 5.5 | MAI Code 2 Flash | the same as `auto` here |

These profiles are always there, even when your `profiles.yaml` was made by an older release
that didn't have them. `--profiles` marks those as "built in". A profile in your file wins over
a built-in one with the same name, so to change a built-in profile, copy it into your file.

## Choosing models

Copilot charges **AI credits** per token. These are rough credits per 1M **input** tokens,
measured from the Copilot CLI on a Pro+ plan in December 2026. Output costs about 5× more;
cached input costs about 5%. Your plan's numbers and its model list may differ.

| ≈ credits / 1M | Models |
|---|---|
| 4–15 | `mai-code-2-flash`, `claude-haiku-5.5`, `gpt-6-luna` |
| 25–50 | `gpt-5.6-luna`, `mai-code-2` |
| 125–200 | `gemini-4-hydrogen`, `gpt-6.1-terra`, `gpt-5.3-codex`, `gemini-4-neon`, `grok-4.7` |
| ~250 | `claude-sonnet-5.5`, `gpt-6.2-sol`, `gemini-4-carbon` |
| 400–500 | `claude-opus-5.5`, `gpt-5.6-sol` |
| 1000+ | `claude-fable-5.x`, `gpt-6.x-astra` |

To see what your plan offers, run `claude-copilot --list-models`. The arrows mark the
profiles that use each model:

<img src="docs/list-models.svg" alt="claude-copilot --list-models output: 30 Copilot models grouped by provider" width="640">

The list comes from the first of these that answers (the same order cognitune uses):

1. The [Copilot CLI](https://github.com/github/copilot-cli), asked to name its models. This is
   what Copilot itself offers you. It takes about 10 seconds and a few credits, so the answer is
   kept in `cli-models.json` until `--list-models --sync`.
2. Copilot's model API, the one Copilot's apps use. It needs only `--login` and costs no
   credits. It lists the models your plan offers and your organization allows.
3. The built-in list shipped with this release, when neither answers.

The token limits always come from the API (cached in `models.json` for a week), or from the
built-in list when the API can't be read. A model the CLI names that the API doesn't know is
listed with `?` limits and a note, because the proxy may refuse it.

### Auto mode: `auto` and `fusion`

A profile can name `auto` as a model, and Copilot then picks the model for each message, the
way Copilot's own auto mode does. `fusion` works the same. Copilot's API has no model by these
names, so the proxy does the picking (`proxy/auto_router.py`) in three steps:

1. It asks Copilot's auto-mode session which models auto may use, at a 10% discount. The
   list changes: on the morning of 2026-12-14 it was `gpt-5.3-codex` and `mai-code-2-flash`;
   by the evening it also had Claude Opus 5.5, Claude Sonnet 5.5, GPT-6.1 Sol and others, so
   a message can go to an expensive model.
2. For each message you type, it asks Copilot's router which of them fits. "Reply with OK."
   went to `mai-code-2-flash`.
3. It sends the request to that model. The pick stays while Claude Code works through tool
   calls for that message, so one task doesn't switch models halfway. Subagents and Claude
   Code's side requests (titles, auto permission mode's checks) keep picks of their own, so
   they don't change the conversation's.

`proxy.log` has a line for each pick. If Copilot's session or router doesn't answer, the
proxy uses Copilot's default pick, so Claude Code keeps working. `--enable` sets the context
window and reply length to the smallest limits among the models auto may pick.

These session and router endpoints aren't documented. They come from VS Code's Copilot Chat
source, and Copilot can change them. `fusion`'s higher tiers, which Copilot picks inside its
own apps, aren't reachable this way. `--enable` refuses a profile that names
them.

To see how much of your monthly allowance is left:

```
$ claude-copilot --usage
Copilot Pro+ · resets 2027-01-01
  used      982 / 7,000 credits (14.0%)
  left    6,017
  per day ~429 for the 14 weekdays left
```

This reads the same quota numbers Copilot's own apps use, through an undocumented GitHub
endpoint, so it may stop working one day. It costs no credits. If it fails, it points you to
[your Copilot settings](https://github.com/settings/copilot). The count covers all your
Copilot use, not just Claude Code.

## Files

Everything lives in `~/.claude/claude-copilot/`, a folder only you can read:

| File | What it is |
|---|---|
| `profiles.yaml` | your profiles |
| `models.json` | Copilot's model list with token limits, cached for a week |
| `cli-models.json` | the Copilot CLI's model list, kept until `--list-models --sync` |
| `master_key` | the key Claude Code sends to the proxy |
| `github_copilot/access-token` | the Copilot login from `--login` |
| `guard.log` | the guard's decisions, one line each (only with `guard:` on) |
| `state.json` | only while enabled: profile, port, and the settings to restore |
| `proxy.log` | the proxy's log |
| `~/Library/LaunchAgents/io.github.k-pulkit.claude-copilot.plist` | only with `autostart: true`, while enabled: the login agent |

Set `CLAUDE_COPILOT_HOME` to use another folder.

## Good to know

- **Tool use works.** In the [bench](bench/) tests, every Copilot model tried handled
  Claude Code's tools and passed every check: reading and editing files, running tests,
  subagents, multi-file refactors.
- **Prompt caching works through the proxy.** In the tests, 55–85% of input tokens came from
  cache, which keeps costs down in long sessions.
- **Grok models need Copilot's other endpoint.** Copilot serves `grok-4.6` and `grok-4.7`
  only through its "responses" endpoint, so the packaged LiteLLM config routes those two there.
  If another model fails with "not accessible via the /chat/completions endpoint", give it the
  same entry in `src/claude_copilot/proxy/config.yaml`.
- **Gemini models ignore Claude Code's thinking setting.** LiteLLM drops `reasoning_effort`
  for them, because Copilot doesn't accept it. They still work, just without extended thinking.
- **The `small` model isn't used for every subagent.** Claude Code's built-in Explore subagent
  ran on the main model, and `subagent` (`CLAUDE_CODE_SUBAGENT_MODEL`) didn't change that in
  headless runs. A custom subagent with `"model": "haiku"` does run on `small`.
- **The proxy's key is stored in your settings file** as plain text, while enabled. It only
  works for the local proxy.
- **Company networks.** If `--login` says "certificate check failed", something on your
  network (often a company proxy) is re-signing the connection to GitHub. Two things fix it:
  - Tell claude-copilot to trust your company's certificate with `ca_bundle` in
    `profiles.yaml`. Use a PEM file that holds the standard certificates plus your company's,
    so that sites the proxy doesn't re-sign still work:

    ```sh
    mkdir -p ~/certs
    cat "$(~/.local/share/uv/tools/claude-copilot/bin/python -m certifi)" company-ca.pem > ~/certs/company-ca.pem
    ```

    claude-copilot sets `SSL_CERT_FILE` (for Python and LiteLLM) and `NODE_EXTRA_CA_CERTS`
    (for Node tools) from it, for itself and for the proxy, also when the login agent
    starts the proxy after a reboot. An `export SSL_CERT_FILE=...` in your shell would miss
    that case.
  - Stay on Python 3.12. Python 3.13 checks certificates more strictly and rejects many
    company certificates even when they are trusted ("Basic Constraints of CA cert not marked
    critical"). claude-copilot is pinned to 3.12 for this reason; reinstall with
    `--python 3.12`.
- **Context window and reply length.** Claude Code doesn't know `copilot/` model names, so it
  would assume a window of 1M tokens and compact too late. When a profile doesn't set them,
  `--enable` picks two settings from Copilot's own model list (no credits) and says so:
  - `CLAUDE_CODE_MAX_CONTEXT_TOKENS`: the main model's input limit. That is 983k for
    `gemini-4-hydrogen`, 200k for `claude-sonnet-5.5` and 100k for `claude-haiku-5.5`.
    Claude Code has one window setting, not one per role, so it follows the main model. After
    `/model opus` to a model with a smaller limit, Copilot may refuse a long conversation;
    run `/compact` then.
  - `CLAUDE_CODE_MAX_OUTPUT_TOKENS`: the smallest output limit among the profile's models,
    because this one setting goes with every request, subagents included. For a model, that is
    Copilot's output limit, but no more than the room a full prompt leaves in its window.

  `--list-models` shows both numbers for every model, as `input` and `output`. To choose
  yourself, set either in the profile's `env:`.
- **Auto permission mode.** Claude Code's auto mode checks each action before it runs, and
  normally Anthropic's server does that check inside the same request. Requests through the
  proxy go to Copilot, so the check never comes back, and Claude Code refuses each action
  ("Auto mode can't check actions in this session"). For a Copilot profile, `--enable`
  therefore sets `CLAUDE_CODE_AUTO_MODE_SERVER=0` and
  `CLAUDE_CODE_AUTO_MODE_MODEL=copilot/claude-haiku-5.5`: Claude Code runs the check itself,
  on Haiku 5.5 through the proxy (under a second and a fraction of a credit per action in a
  test). Set either in a profile's `env:` to choose yourself, for example
  `copilot/claude-sonnet-5`. Direct profiles keep Anthropic's server check.

  Claude Code ends this local check on 2027-02-16. After that, auto mode on a Copilot profile
  asks before, or refuses, each action that needs a check, because Copilot rejects the
  server check's `safeguards` field ("Extra inputs are not permitted", tested with Haiku 5.5,
  Sonnet 5.5 and Sonnet 5). The [guard](#the-guard-checks-actions-without-auto-mode) replaces it.
- **The proxy uses LiteLLM's bundled price list.** By default LiteLLM downloads
  `model_prices_and_context_window.json` from its GitHub `main` branch at every start. The
  proxy sets `LITELLM_LOCAL_MODEL_COST_MAP=True`, so it doesn't.
- **Terms.** Copilot is licensed for use in supported editors and tools. Check GitHub's terms
  before using it this way.

## The guard: checks actions without auto mode

Set `guard: true` at the top of `profiles.yaml` and run `--enable` again. It adds a
[`PreToolUse` hook](https://code.claude.com/docs/en/hooks) to Claude Code's settings. Before
each shell command or web fetch, Claude Code runs the hook, which asks `claude-haiku-5.5`
through the proxy whether the action is routine work in the project:

| Answer | When | What Claude Code does |
|---|---|---|
| `allow` | builds, tests, lint, local git, reading and writing files in the project | runs it without a prompt |
| `deny` | broad or outside deletes, credentials, `curl \| sh`, sending data out, force-push, sudo | blocks it and tells Claude why |
| `ask` | pushes, deploys, unfamiliar hosts, anything unsure | shows the usual permission prompt |

- It works in every permission mode, so Manual or Accept edits with the guard behaves like
  auto mode did.
- If the proxy is down or the answer can't be read, the hook answers `ask`, never `allow`.
- Claude Code's own rules still win: your deny and ask rules, and the critical paths a hook
  can't approve.
- Each check took 0.6 to 1.7 seconds and a fraction of a credit in the tests. Decisions are
  logged to `guard.log`, with the command cut to 80 characters.
- `guard: claude-sonnet-5` (any Copilot model id) checks on that model instead.
- Scripts in your own Claude Code tool folders run without asking, and their files can be
  read: `~/.claude/tools`, `~/.claude/skills` and `~/.claude/plugins` by default. Writing or
  deleting there still asks, and a trusted script chained with a dangerous command is still
  denied. Set your own list with `guard_trust: [~/.claude/tools, ~/my-scripts]`, or `[]` for none.
- `--disable`, or `guard: false` and `--enable` again, removes the hook. Other hooks in your
  settings stay as they are.

This is claude-copilot's own check, not Anthropic's classifier, and it judges each action
alone with your latest request for context. Keep deny rules for anything you never want run.

## Future ideas

Not built yet; notes for later.

### A `--dashboard`, as an optional install

A view of what goes through the proxy, installed only by those who want it:
`uv tool install 'claude-copilot[dashboard] @ git+https://github.com/k-pulkit/claude-copilot'`.

LiteLLM ships an admin page at `http://127.0.0.1:4100/ui`, but in LiteLLM 1.113.4 it refuses
to log in without a Postgres database ("Not connected to DB!"), and its spend and request
logs need one too. So there are two ways to build it:

- **Our own, no database.** A LiteLLM callback (a small hook it runs after each request)
  appends one line per request to `~/.claude/claude-copilot/requests.jsonl`: time, model,
  tokens, time taken, errors. `--dashboard` reads it and shows requests and tokens per model,
  slow or failed calls, and the Copilot credits from `--usage`, in the terminal or on a small
  local page. Light, and no new service.
- **LiteLLM's own page.** The extra installs what the proxy needs for a database, and
  `--dashboard` runs a local Postgres, points LiteLLM at it with `DATABASE_URL`, and opens
  `/ui` (login `admin`, the proxy key as the password). The full LiteLLM interface, but a
  heavy extra service to run.

The first is the likely start; the second could follow as a second extra.

## bench/

The tests behind the shipped profiles. Each one runs Claude Code headless against the proxy,
in a fresh copy of a small fixture project:

| Script | Task | Checks |
|---|---|---|
| `run_test.sh <label> <main> <small>` | fix two bugs in one file, add a test | tests pass, test added |
| `run_hard.sh <label> <main> <small> [mapper]` | map a 4-module package with a subagent, fix bugs, refactor money formatting, add coupons | own tests + 6 hidden checks; `mapper` adds a custom subagent on the `small` model |
| `run_wf.sh <label> <main> <small>` | one session-workflow step with skills, agent-turn and cognitune | read the run's output |

They need the proxy on port 4100. Run `claude-copilot --enable`, or use
`claude-copilot --enable --settings /tmp/x.json` to leave your real settings alone. Results
go to `bench/runs/`, which isn't committed.

```sh
bench/run_hard.sh try copilot/gemini-4-hydrogen copilot/claude-haiku-5.5 mapper
```

## Code

The command is built with [click](https://click.palletsprojects.com/). The code is grouped by
what each part talks to:

```
src/claude_copilot/
  cli.py              the claude-copilot command: options, help text, which module to call
  paths.py            where files live, and writing them owner-only
  claude/             Claude Code's side
    profiles.py         read and check profiles.yaml; role names and aliases
    switch.py           --enable, --disable, --start, --status: edit settings.json and restore it
    profiles.yaml       the example profiles, copied to your folder on first use
    guard.py            the guard hook: checks actions on a model via the proxy (stdlib only)
  proxy/              the local LiteLLM proxy
    server.py           start, check and stop it
    autostart.py        the macOS login agent that runs --start
    auto_router.py      copilot/auto and copilot/fusion: picks the model per message
    config.yaml         LiteLLM's routes: copilot/<id> to Copilot
  copilot/            GitHub Copilot, called directly (not through the proxy)
    login.py            --login: the device login
    usage.py            --usage: credits used and left
    models.py           --list-models: the Copilot CLI's list, else the API's, else built-in
    catalog.py          Copilot's model API: models and token limits (cached)
    builtin_models.json the fallback list, captured from the API at release
    errors.py           short messages instead of tracebacks, with fixes for certificate errors
  security/
    verify.py           --verify: check the install against requirements.lock
requirements.lock     every dependency pinned to its scanned version, with PyPI's hashes
                      (copied into the wheel as claude_copilot/security/requirements.lock)
```
