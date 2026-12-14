"""copilot/auto (and copilot/fusion): Copilot's auto mode, done inside the proxy.

Copilot's API has no model called auto. Copilot's own apps do auto mode in three calls, and
this hook does the same before LiteLLM sends a request:

1. POST /models/session ({"auto_mode": {"model_hints": ["auto"]}}) gives the models auto may
   pick from, a default pick, and a session token (about an hour). Copilot discounts requests
   that carry the token (10% on 2026-12-14). Reused until 5 minutes before it expires.
2. POST /models/session/intent with the user's prompt picks a model for it: a simple prompt
   goes to a small model, a hard one to a stronger model.
3. The request goes to copilot/<picked model>, with the session token as a header.

These endpoints are not documented: they come from VS Code's Copilot Chat source (public) and
its @vscode/copilot-api package, and need X-GitHub-Api-Version 2025-10-01. fusion is the same
as auto here: as a session hint Copilot returns no models for it, and the Copilot CLI routes
fusion through the same router.

One model per conversation, like VS Code: the router runs on the first message the user types
in a Claude Code session (X-Claude-Code-Session-Id), and its pick stays while Claude Code
works through tool calls. A new message from the user is routed again. Any failure falls back
to the session's default pick, then to the last known pick, so Claude Code keeps working.
"""
import asyncio
import hashlib
import logging
import time

import httpx
from litellm.integrations.custom_logger import CustomLogger

AUTO = {"copilot/auto", "copilot/fusion"}
API_VERSION = "2025-10-01"
REFRESH_BEFORE = 5 * 60  # seconds before expiry to get a new session token
MAX_PROMPT = 4000  # characters of the user's message sent to the router
log = logging.getLogger("claude_copilot.auto")
if not log.handlers:  # one line per pick in proxy.log, whatever LiteLLM's own log level
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False


def copilot_auth() -> tuple[str, dict]:
    """Copilot's API address and headers, from the Copilot login LiteLLM keeps."""
    from litellm.llms.github_copilot.authenticator import Authenticator

    auth = Authenticator()
    headers = {"Authorization": f"Bearer {auth.get_api_key()}", "Copilot-Integration-Id": "vscode-chat",
               "Editor-Version": "vscode/1.99.0", "X-GitHub-Api-Version": API_VERSION}
    return auth.get_api_base() or "https://api.githubcopilot.com", headers


def new_session() -> dict:
    """{available_models, selected_model, session_token, expires_at} for auto mode (no credits)."""
    base, headers = copilot_auth()
    r = httpx.post(f"{base}/models/session", headers=headers,
                   json={"auto_mode": {"model_hints": ["auto"]}}, timeout=15)
    r.raise_for_status()
    session = r.json()
    if not session.get("available_models") or not session.get("session_token"):
        raise ValueError("Copilot's auto mode answered with no models")
    return session


def route(session: dict, prompt: str) -> str:
    """The model Copilot's router picks for this prompt (no credits)."""
    base, headers = copilot_auth()
    r = httpx.post(f"{base}/models/session/intent",
                   headers={**headers, "Copilot-Session-Token": session["session_token"]},
                   json={"prompt": prompt[:MAX_PROMPT], "available_models": session["available_models"]},
                   timeout=10)
    r.raise_for_status()
    chosen = r.json().get("chosen_model") or (r.json().get("candidate_models") or [None])[0]
    if chosen not in session["available_models"]:
        raise ValueError(f"router picked {chosen!r}, not one of {session['available_models']}")
    return chosen


def user_text(message: dict) -> str:
    """What the user typed in a message: its text, without tool results or Claude Code's reminders."""
    content = message.get("content")
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content or []
    texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
    return "\n".join(t for t in texts if t.strip() and not t.lstrip().startswith("<system-reminder>")).strip()


def conversation_key(data: dict) -> str:
    """Claude Code's session id with a hash of the conversation's first message.

    Subagents and Claude Code's side requests (titles, auto mode's action checks) send the same
    session id as the main conversation; the first message tells them apart, so they don't
    replace the main conversation's pick.
    """
    headers = (data.get("proxy_server_request") or {}).get("headers") or {}
    session = next((v for k, v in headers.items() if k.lower() == "x-claude-code-session-id" and v), "")
    first = next((m for m in data.get("messages") or [] if m.get("role") == "user"), {})
    return f"{session}:{hashlib.sha256(repr(first.get('content')).encode()).hexdigest()}"


class AutoRouter(CustomLogger):
    def __init__(self) -> None:
        super().__init__()
        self.session: dict | None = None
        self.picks: dict[str, tuple[str, str]] = {}  # conversation -> (last routed prompt, model)
        self.lock = asyncio.Lock()

    async def current_session(self) -> dict:
        async with self.lock:
            if not self.session or self.session["expires_at"] - time.time() < REFRESH_BEFORE:
                self.session = await asyncio.to_thread(new_session)
                log.info("auto: new session; models %s", self.session["available_models"])
            return self.session

    async def async_pre_call_hook(self, user_api_key_dict, cache, data: dict, call_type):
        if data.get("model") not in AUTO:
            return data
        key = conversation_key(data)
        last_user = next((m for m in reversed(data.get("messages") or []) if m.get("role") == "user"), {})
        prompt = user_text(last_user)
        previous = self.picks.get(key)
        session = None
        try:
            session = await self.current_session()
            if previous and (not prompt or prompt == previous[0]) and previous[1] in session["available_models"]:
                chosen = previous[1]  # Claude Code is still working on the same request: keep the model
            elif prompt:
                chosen = await asyncio.to_thread(route, session, prompt)
                log.info("auto: %s -> %s", prompt[:60].replace("\n", " "), chosen)
            else:
                chosen = session["selected_model"]
        except Exception as e:  # never block Claude Code on auto mode
            chosen = (previous and previous[1]) or (session or self.session or {}).get("selected_model")
            log.warning("auto: routing failed (%s); using %s", e, chosen)
            if not chosen:
                raise RuntimeError(f"Copilot's auto mode is unavailable ({e}); pick a model in the profile instead")
        if prompt:
            self.picks[key] = (prompt, chosen)
        if len(self.picks) > 500:  # long-running proxy: forget the oldest conversations
            self.picks = dict(list(self.picks.items())[-250:])
        data["model"] = f"copilot/{chosen}"
        token = (session or self.session or {}).get("session_token")
        if token:
            data["extra_headers"] = {**(data.get("extra_headers") or {}), "Copilot-Session-Token": token}
        return data


handler = AutoRouter()
