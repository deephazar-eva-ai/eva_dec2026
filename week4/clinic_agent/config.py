"""Settings from week4/.env: which LLM provider, its key and its model.

The .env file holds your own keys and is never committed (see .gitignore). A real environment
variable that is not empty wins over the same name in .env, so `GEMINI_API_KEY=... python3 cli/run.py`
still works.
Settings typed into the side panel win over both.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROVIDERS = ("gemini", "openrouter")
DEFAULT_MODELS = {"gemini": "gemini-2.5-flash", "openrouter": "google/gemini-2.5-flash"}
KEY_NAMES = {"gemini": "GEMINI_API_KEY", "openrouter": "OPENROUTER_API_KEY"}
MODEL_NAMES = {"gemini": "GEMINI_MODEL", "openrouter": "OPENROUTER_MODEL"}
LABELS = {"gemini": "Gemini", "openrouter": "OpenRouter"}
KEY_URLS = {"gemini": "https://aistudio.google.com/apikey", "openrouter": "https://openrouter.ai/keys"}


def env_file() -> Path:
    """week4/.env, or week 3's if there is none yet. CLINIC_AGENT_ENV_FILE names another (the tests use that)."""
    if os.environ.get("CLINIC_AGENT_ENV_FILE"):
        return Path(os.environ["CLINIC_AGENT_ENV_FILE"])
    mine, week3 = ROOT / ".env", ROOT.parent / "week3" / ".env"
    return week3 if week3.is_file() and not mine.exists() else mine


def read_env_file(path: Path | str | None = None) -> dict[str, str]:
    """NAME=value lines. Blank lines and # comments are skipped; `export ` and quotes are allowed."""
    p = Path(path) if path else env_file()
    out: dict[str, str] = {}
    try:
        text = p.read_text(encoding="utf-8")
    except (FileNotFoundError, IsADirectoryError, PermissionError):
        return out
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.removeprefix("export ").partition("=")
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()   # a comment after the value
        if name:
            out[name] = value
    return out


def lookup(name: str, file_values: dict[str, str] | None = None) -> str:
    """The environment's value if it is set and not empty, else the .env file's, else ''."""
    if os.environ.get(name, "").strip():
        return os.environ[name]
    values = read_env_file() if file_values is None else file_values
    return values.get(name, "")


@dataclass(frozen=True)
class LLMSettings:
    provider: str
    api_key: str
    model: str

    @property
    def label(self) -> str:
        return LABELS[self.provider]


def llm_settings(provider: str | None = None, api_key: str | None = None, model: str | None = None) -> LLMSettings:
    """What to use: the values given (e.g. from the side panel), else the environment, else .env."""
    values = read_env_file()
    p = (provider or lookup("LLM_PROVIDER", values) or "gemini").strip().lower()
    if p not in PROVIDERS:
        raise ValueError(f"Unknown LLM provider {p!r}: use {' or '.join(PROVIDERS)} (LLM_PROVIDER in week4/.env).")
    return LLMSettings(
        provider=p,
        api_key=(api_key or lookup(KEY_NAMES[p], values)).strip(),
        model=(model or lookup(MODEL_NAMES[p], values) or DEFAULT_MODELS[p]).strip(),
    )


def keys_available() -> dict[str, bool]:
    """Which providers have a key in the environment or .env (never the keys themselves)."""
    values = read_env_file()
    return {p: bool(lookup(KEY_NAMES[p], values).strip()) for p in PROVIDERS}
