"""Which provider keys are configured, and one wording for "this needs a key" everywhere.

Without keys the app still runs: the voice brain uses its multilingual rules, voice uses the browser, and lessons,
diagnosis, mastery and class analytics are computed by code. Features that need a model or Gnani say so with
`missing(...)`: "No API key configured: <feature> needs <ENV VAR> in .env."
"""
from __future__ import annotations

import os

ENV_FOR_PROVIDER = {"google": "GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "gnani": "GNANI_API_KEY"}
PREFIX = "No API key configured"


def missing(feature: str, env: str) -> str:
    return f"{PREFIX}: {feature} needs {env} in .env."


def env_for_spec(spec: str) -> str:
    """'google:gemini-3.8-flash' -> 'GEMINI_API_KEY'."""
    return ENV_FOR_PROVIDER.get(spec.partition(":")[0], "an API key")


def llm_missing(role: str, spec: str, feature: str | None = None) -> str:
    """Either provider works: say both keys, and which model the role is currently set to."""
    return (f"{PREFIX}: {feature or 'this feature'} needs an AI model key in .env: GEMINI_API_KEY or ANTHROPIC_API_KEY "
            f"(the '{role}' role is set to {spec}; change it with PRAMANA_{role.upper()} if needed).")


def summary() -> dict:
    """For /api/status: what is configured, and what each missing key would switch on. Never returns key values."""
    from . import llm

    gemini = bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    anthropic = bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))
    gnani = bool(os.getenv("GNANI_API_KEY"))
    roles = {r: llm.available(r) for r in ("agent", "generator", "verifier", "bulk")}
    missing_list = []
    if not any(roles.values()):
        missing_list.append({"env": "GEMINI_API_KEY (or ANTHROPIC_API_KEY)",
                             "enables": "understanding any phrasing, textbook tutor answers, translations into more languages, "
                                        "question generation, explanations of uploaded material, photo checking of written working"})
    if not gnani:
        missing_list.append({"env": "GNANI_API_KEY", "enables": "Gnani speech recognition and voices, teacher voice cloning"})
    if not gemini:
        missing_list.append({"env": "GEMINI_API_KEY", "enables": "Gemini Live (the automatic voice fallback)"})
    return {"any": bool(gemini or anthropic or gnani), "gemini": gemini, "anthropic": anthropic, "gnani": gnani,
            "llm_roles": roles, "missing": missing_list}
