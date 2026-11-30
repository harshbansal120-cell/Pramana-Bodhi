"""LLM access behind three roles.

generator - writes tutor answers, questions and the concept graph
verifier  - independently solves and judges what the generator wrote (cross-model validation)
bulk      - high-volume work: figure descriptions, query rewriting

Each role is a "provider:model" string from the environment, so the verifier can be a
different model family from the generator. All calls return JSON matching a schema.
"""
from __future__ import annotations

import base64
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import config


class LLMError(RuntimeError):
    pass


class LLMUnavailable(LLMError):
    """No credentials for the requested role."""


def obj(**props: dict) -> dict:
    """Strict object schema: every property required, nothing extra."""
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def arr(items: dict) -> dict:
    return {"type": "array", "items": items}


STR = {"type": "string"}
INT = {"type": "integer"}
NUM = {"type": "number"}
BOOL = {"type": "boolean"}
def nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


NSTR = nullable(STR)
NNUM = nullable(NUM)


def enum(*values: str) -> dict:
    return {"type": "string", "enum": list(values)}


class _Anthropic:
    def __init__(self, model: str):
        import anthropic

        self._sdk = anthropic
        self.client = anthropic.Anthropic(timeout=config.LLM_TIMEOUT_S, max_retries=2)   # never hang a voice turn
        self.model = model

    def json(self, system: str, user: str, schema: dict, images: list[Path], max_tokens: int, timeout: float | None = None) -> dict:
        content: list[dict] = []
        for path in images:
            data = base64.standard_b64encode(Path(path).read_bytes()).decode("utf-8")
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}})
        content.append({"type": "text", "text": user})
        try:
            resp = self.client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": content}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
                **({"timeout": timeout} if timeout else {}),
            )
        except self._sdk.AuthenticationError as e:
            raise LLMUnavailable(f"Anthropic credentials rejected: {e}") from e
        except self._sdk.APIStatusError as e:
            raise LLMError(f"Anthropic API error {e.status_code}: {e.message}") from e
        except self._sdk.APIConnectionError as e:
            raise LLMError(f"Could not reach the Anthropic API: {e}") from e
        if resp.stop_reason == "refusal":
            raise LLMError("The model declined this request.")
        if resp.stop_reason == "max_tokens":
            raise LLMError("The model ran out of output tokens before finishing.")
        text = next(b.text for b in resp.content if b.type == "text")
        return json.loads(text)


class _Google:
    def __init__(self, model: str):
        from google import genai
        from google.genai import types

        try:                                       # milliseconds; the SDK default has no overall cap
            self.client = genai.Client(http_options=types.HttpOptions(timeout=int(config.LLM_TIMEOUT_S * 1000)))
        except Exception:                          # older SDKs without HttpOptions
            self.client = genai.Client()
        self.types = types
        self.model = model

    def json(self, system: str, user: str, schema: dict, images: list[Path], max_tokens: int, timeout: float | None = None) -> dict:
        types = self.types
        parts: list[Any] = [types.Part.from_bytes(data=Path(p).read_bytes(), mime_type="image/png") for p in images]
        parts.append(user + "\n\nReturn only JSON matching this JSON Schema:\n" + json.dumps(schema))
        last: Exception | None = None
        for _ in range(2):  # schema is prompt-enforced here, so allow one retry on malformed output
            try:
                resp = self.client.models.generate_content(
                    model=self.model,
                    contents=parts,
                    config=types.GenerateContentConfig(
                        system_instruction=system,
                        response_mime_type="application/json",
                        max_output_tokens=max_tokens,
                        **({"http_options": types.HttpOptions(timeout=int(timeout * 1000))} if timeout else {}),
                    ),
                )
                data = json.loads(resp.text)
                missing = [k for k in schema.get("required", []) if k not in data]
                if missing:
                    raise ValueError(f"missing keys {missing}")
                return data
            except (ValueError, TypeError) as e:
                last = e
            except Exception as e:  # SDK raises several unrelated error types
                raise LLMError(f"Gemini API error: {e}") from e
        raise LLMError(f"Gemini returned malformed JSON: {last}")


class _Gnani:
    """Gnani Evon (OpenAI-compatible chat completions at api.vachana.ai). Early-access; text only.

    Use it for the voice brain with PRAMANA_AGENT=gnani:evon-v3.5. JSON is prompt-enforced and checked, like Gemini."""

    URL = "https://api.vachana.ai/v1/chat/completions"

    def __init__(self, model: str):
        import httpx

        from . import config

        self.httpx = httpx
        self.key = config.GNANI_API_KEY
        self.model = model

    def _chat(self, system: str, user: str, max_tokens: int, timeout: float | None = None) -> str:
        r = self.httpx.post(self.URL, headers={"X-API-Key-ID": self.key, "Content-Type": "application/json"},
                            json={"model": self.model, "max_tokens": max_tokens, "reasoning_effort": "none",
                                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                            timeout=timeout or 30)
        if r.status_code in (401, 403):
            raise LLMUnavailable(f"Gnani Evon rejected the key ({r.status_code}); Evon needs early access.")
        if r.status_code >= 400:
            from .voice.gnani import upstream_error
            raise LLMError(upstream_error("Gnani Evon", r.status_code, r.text))
        return r.json()["choices"][0]["message"]["content"] or ""

    def json(self, system: str, user: str, schema: dict, images: list[Path], max_tokens: int, timeout: float | None = None) -> dict:
        if images:
            raise LLMError("Gnani Evon does not take images; use another provider for vision.")
        prompt = user + "\n\nReturn only one JSON object matching this JSON Schema, with no other text:\n" + json.dumps(schema)
        last: Exception | None = None
        for _ in range(2):
            text = self._chat(system, prompt, max_tokens, timeout)
            try:
                start, end = text.find("{"), text.rfind("}")
                data = json.loads(text[start:end + 1])
                missing = [k for k in schema.get("required", []) if k not in data]
                if missing:
                    raise ValueError(f"missing keys {missing}")
                return data
            except (ValueError, TypeError) as e:
                last = e
        raise LLMError(f"Gnani Evon returned malformed JSON: {last}")


_PROVIDERS = {"anthropic": _Anthropic, "google": _Google, "gnani": _Gnani}


@lru_cache(maxsize=None)
def _provider(spec: str):
    name, _, model = spec.partition(":")
    if name not in _PROVIDERS or not model:
        raise LLMError(f"Bad model spec '{spec}'. Use provider:model with provider in {sorted(_PROVIDERS)}.")
    try:
        return _PROVIDERS[name](model)
    except Exception as e:
        raise LLMUnavailable(f"Cannot initialise {spec}: {e}") from e


_OVERRIDE: dict[str, str] = {}          # role -> working spec, after the configured model was rejected
LAST_ERROR: dict[str, str] = {}


def spec_for(role: str) -> str:
    return _OVERRIDE.get(role) or {"generator": config.GENERATOR, "verifier": config.VERIFIER, "bulk": config.BULK, "agent": config.AGENT}[role]


def _bad_model(e: Exception) -> bool:
    """The provider rejected the model id itself (wrong / retired / not enabled for this key)."""
    m = str(e).lower()
    return any(k in m for k in ("not found", "404", "is not supported", "unknown model", "invalid model", "does not exist",
                                "model_not_found", "not available", "permission denied", "unsupported model"))


def _overloaded(e: Exception) -> bool:
    """A temporary provider-side failure (capacity, deadline, rate limit) rather than a problem with the request."""
    m = str(e).lower()
    return any(k in m for k in ("503", "unavailable", "504", "deadline", "429", "resource_exhausted", "high demand",
                                "overloaded", "timed out", "timeout", "rate limit"))


def _fallbacks(role: str, spec: str) -> list[str]:
    name = spec.partition(":")[0]
    cands = [config.BULK, config.GENERATOR, config.VERIFIER, config.AGENT]
    return [c for c in dict.fromkeys(cands) if c and c != spec and c.partition(":")[0] == name]


def available(role: str = "generator") -> bool:
    """True when the role's provider has credentials. Does not make a network call."""
    import os

    name = spec_for(role).partition(":")[0]
    if name == "anthropic":
        return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))
    if name == "google":
        return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    if name == "gnani":
        return bool(config.GNANI_API_KEY)
    return False


def text(role: str, system: str, user: str, max_tokens: int = 8000) -> str:
    """One free-text completion. Used by the evaluation judge, which parses its own output format."""
    spec = spec_for(role)
    if not available(role):
        from .keys import llm_missing
        raise LLMUnavailable(llm_missing(role, spec))
    provider = _provider(spec)
    if isinstance(provider, _Gnani):
        return provider._chat(system, user, max_tokens)
    if isinstance(provider, _Anthropic):
        try:
            resp = provider.client.messages.create(
                model=provider.model, max_tokens=max_tokens, messages=[{"role": "user", "content": user}],
                **({"system": system} if system else {}))
        except provider._sdk.APIStatusError as e:
            raise LLMError(f"Anthropic API error {e.status_code}: {e.message}") from e
        except provider._sdk.APIConnectionError as e:
            raise LLMError(f"Could not reach the Anthropic API: {e}") from e
        if resp.stop_reason == "refusal":
            raise LLMError("The model declined this request.")
        return "".join(b.text for b in resp.content if b.type == "text")
    try:
        resp = provider.client.models.generate_content(
            model=provider.model, contents=user,
            config=provider.types.GenerateContentConfig(system_instruction=system or None, max_output_tokens=max_tokens))
        return resp.text or ""
    except Exception as e:
        raise LLMError(f"Gemini API error: {e}") from e


def ask(
    role: str,
    system: str,
    user: str,
    schema: dict,
    *,
    images: list[Path] | None = None,
    max_tokens: int = 16000,
    cache: bool = False,
    timeout: float | None = None,
) -> dict:
    """Run one structured call. With cache=True the response is stored on disk by content hash.

    If the model id is rejected, the other configured models of the same provider are tried and the working one is
    remembered. If the model is only temporarily overloaded (503 / 504 / 429), they are tried for this call only."""
    spec = spec_for(role)
    images = [Path(p) for p in (images or [])]
    key_path: Path | None = None
    if cache:
        h = hashlib.sha256()
        for part in (spec, system, user, json.dumps(schema, sort_keys=True)):
            h.update(part.encode("utf-8"))
        for p in images:
            h.update(p.read_bytes())
        key_path = config.CACHE / f"{h.hexdigest()}.json"
        if key_path.exists():
            return json.loads(key_path.read_text(encoding="utf-8"))
    if not available(role):
        from .keys import llm_missing
        raise LLMUnavailable(llm_missing(role, spec))
    try:
        out = _provider(spec).json(system, user, schema, images, max_tokens, timeout)
        LAST_ERROR.pop(role, None)
    except Exception as e:
        LAST_ERROR[role] = f"{spec}: {str(e)[:200]}"
        bad, busy = _bad_model(e), _overloaded(e)
        if not (bad or busy):
            raise
        for alt in _fallbacks(role, spec):
            try:
                out = _provider(alt).json(system, user, schema, images, max_tokens, timeout)
            except Exception:
                continue
            if bad:                                # the id itself is wrong: remember the working model
                _OVERRIDE[role] = alt
                LAST_ERROR[role] = f"{spec} was rejected; now using {alt}"
            else:                                  # only busy right now: use the alternative for this call only
                LAST_ERROR[role] = f"{spec} was overloaded; answered by {alt}"
            break
        else:
            raise
    if key_path:
        key_path.write_text(json.dumps(out), encoding="utf-8")
    return out
