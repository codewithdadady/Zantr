"""Where AI requests go. Everything else in the project talks to `Provider.complete` and nothing more.

off         nothing is sent anywhere; the archive, search and analytics still work
anthropic   the Claude API, using ANTHROPIC_API_KEY or an `ant auth login` sign-in
claude-cli  the Claude Code program already signed in on this computer (`claude -p`)
fixture     canned answers for the synthetic test workspace; blocked for the real archive

With `anthropic` and `claude-cli`, newsletter text (and chart pictures, for the charts pass) is sent to Anthropic.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..config import Settings

# Dollars per million tokens, input and output. Used only for the estimate shown before a run.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "claude-fable-5-2": (8.0, 40.0)}


class AiError(Exception):
    """This one request failed; others may work."""


class AiUnavailable(AiError):
    """Nothing can be sent right now: no sign-in, no credit, a usage limit, no network. The run pauses AI work."""


class AiTooLong(AiError):
    """The answer was cut off; the caller splits the text and tries again."""


class AiRefused(AiError):
    """The model declined this text."""


@dataclass
class Completion:
    data: dict[str, Any]
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


def text(value: str) -> dict:
    return {"type": "text", "text": value}


def picture(png_base64: str, media_type: str = "image/png") -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": png_base64}}


class Provider:
    name = "off"
    reads_pictures = False
    sends_data_out = False

    def __init__(self, model: str = "", effort: str = "medium") -> None:
        self.model, self.effort = model, effort

    def status(self) -> dict:
        return {"ready": False, "reason": "AI reading is switched off."}

    def answering(self) -> dict:
        """Whether it can answer questions, which is not the same as being able to read issues."""
        return self.status()

    def complete(self, *, system: str, content: list[dict], schema: dict, max_tokens: int = 64000, tag: str = "") -> Completion:
        raise AiUnavailable("AI reading is switched off. Set ZANTR_AI_PROVIDER to use it.")


# ───────────────────────────── Claude API ─────────────────────────────

class AnthropicProvider(Provider):
    name = "anthropic"
    reads_pictures = True
    sends_data_out = True

    def __init__(self, model: str, effort: str) -> None:
        super().__init__(model, effort)
        import anthropic

        self.sdk = anthropic
        self.client = anthropic.Anthropic(max_retries=4)

    def status(self) -> dict:
        has = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                   or (Path.home() / ".config" / "anthropic" / "credentials").exists() or os.environ.get("ANTHROPIC_PROFILE"))
        if has:
            return {"ready": True, "reason": None}
        return {"ready": False, "reason": "No Claude API sign-in found. Run `ant auth login`, or put ANTHROPIC_API_KEY in the .env file."}

    def params(self, system: str, content: list[dict], schema: dict, max_tokens: int) -> dict:
        return {
            "model": self.model, "max_tokens": max_tokens,
            # The instructions are the same for every issue, so they are cached.
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
        }

    def complete(self, *, system: str, content: list[dict], schema: dict, max_tokens: int = 64000, tag: str = "") -> Completion:
        a = self.sdk
        try:
            # If the model declines a text, the API retries it on another model inside the same call.
            with self.client.beta.messages.stream(**self.params(system, content, schema, max_tokens),
                                                  betas=["server-side-fallback-2026-07-01"], fallbacks="default") as stream:
                message = stream.get_final_message()
        except a.AuthenticationError as exc:
            raise AiUnavailable("The Claude API did not accept the sign-in or key.") from exc
        except a.PermissionDeniedError as exc:
            raise AiUnavailable(f"The Claude API refused access: {exc.message}") from exc
        except a.RateLimitError as exc:
            raise AiUnavailable("The Claude API rate limit was reached. Run the command again later to continue.") from exc
        except a.BadRequestError as exc:
            if "credit" in str(exc.message).lower() or "billing" in str(exc.message).lower():
                raise AiUnavailable(f"The Claude API account cannot be used: {exc.message}") from exc
            raise AiError(f"The Claude API rejected the request: {exc.message}") from exc
        except a.APIConnectionError as exc:
            raise AiUnavailable("No connection to the Claude API.") from exc
        except a.APIStatusError as exc:
            raise AiError(f"The Claude API returned an error ({exc.status_code}).") from exc
        return self.unpack(message)

    def unpack(self, message: Any) -> Completion:
        if message.stop_reason == "refusal":
            detail = getattr(message, "stop_details", None)
            raise AiRefused(f"The model declined this text ({getattr(detail, 'category', None) or 'no category given'}).")
        if message.stop_reason == "max_tokens":
            raise AiTooLong("The answer was cut off.")
        body = next((b.text for b in message.content if b.type == "text"), "")
        try:
            data = json.loads(body)
        except json.JSONDecodeError as exc:
            raise AiError("The answer was not valid JSON.") from exc
        u = message.usage
        sent = (u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0)
        return Completion(data, message.model, sent, u.output_tokens)


# ───────────────────────────── Claude Code program ─────────────────────────────

class ClaudeCliProvider(Provider):
    name = "claude-cli"
    reads_pictures = True
    sends_data_out = True

    def status(self) -> dict:
        if shutil.which("claude"):
            return {"ready": True, "reason": None}
        return {"ready": False, "reason": "The `claude` program is not installed."}

    def complete(self, *, system: str, content: list[dict], schema: dict, max_tokens: int = 64000, tag: str = "") -> Completion:
        exe = shutil.which("claude")
        if not exe:
            raise AiUnavailable("The `claude` program is not installed.")
        # No tools, no plugins, no project files, nothing saved: a plain question and answer.
        command = [
            exe, "-p", "--model", self.model, "--effort", self.effort, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
            "--disable-slash-commands", "--no-session-persistence", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--system-prompt", system, "--json-schema", json.dumps(schema),
        ]
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDECODE", "CLAUDE_CODE_"))}
        env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = str(max_tokens)
        message = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"
        with tempfile.TemporaryDirectory(prefix="zantr-") as empty:
            try:
                done = subprocess.run(command, input=message, capture_output=True, text=True, cwd=empty, env=env, timeout=1800, check=False)
            except subprocess.TimeoutExpired as exc:
                raise AiError("The `claude` program took longer than 30 minutes.") from exc
        result = None
        for line in done.stdout.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "result":
                result = event
        said = (result or {}).get("result") or done.stderr.strip() or done.stdout.strip()[-400:]
        if result is None or result.get("is_error"):
            low = str(said).lower()
            if any(w in low for w in ("limit", "log in", "login", "credit", "authenticat", "oauth", "401", "overloaded", "network")):
                raise AiUnavailable(f"The `claude` program cannot answer right now: {str(said)[:300]}")
            raise AiError(f"The `claude` program failed: {str(said)[:300]}")
        data = result.get("structured_output")
        if not isinstance(data, dict):
            try:
                data = json.loads(said)
            except (json.JSONDecodeError, TypeError) as exc:
                raise AiError("The answer was not valid JSON.") from exc
        u = result.get("usage") or {}
        sent = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        used = result.get("modelUsage") or {}             # small helper models are listed too; the one that wrote most answered
        model = max(used, key=lambda m: used[m].get("outputTokens") or 0, default=self.model)
        return Completion(data, model, sent or None, u.get("output_tokens"))


# ───────────────────────────── canned answers for tests ─────────────────────────────

class FixtureProvider(Provider):
    """Reads answers from files next to the synthetic newsletters. It never sees the real archive."""
    name = "fixture"

    def __init__(self, folder: Path) -> None:
        super().__init__("synthetic-fixture")
        self.folder = folder

    def status(self) -> dict:
        return {"ready": self.folder.is_dir(), "reason": None if self.folder.is_dir() else "No canned answers found."}

    def answering(self) -> dict:
        return {"ready": False, "reason": "This test workspace reads its letters from prepared answers and has no AI for questions. Searching and counting work as usual."}

    def complete(self, *, system: str, content: list[dict], schema: dict, max_tokens: int = 64000, tag: str = "") -> Completion:
        path = self.folder / f"{tag}.json"
        if not path.is_file():
            return Completion({k: [] for k in schema["properties"]}, self.model, 0, 0)
        return Completion(json.loads(path.read_text(encoding="utf-8")), self.model, 0, 0)


@lru_cache(maxsize=4)
def _cached(name: str, model: str, effort: str, folder: str) -> Provider:
    if name == "anthropic":
        return AnthropicProvider(model, effort)
    if name == "claude-cli":
        return ClaudeCliProvider(model, effort)
    if name == "fixture":
        return FixtureProvider(Path(folder))
    return Provider()


def get(settings: Settings) -> Provider:
    return _cached(settings.ai_provider, settings.ai_model, settings.ai_effort, str(settings.data_dir / "answers"))
