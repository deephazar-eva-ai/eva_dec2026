"""Settings from week4/.env: which LLM provider, its key and its model; the clinic app's MCP token; and how tools are loaded.

The .env file holds your own keys and is never committed (see .gitignore). A real environment
variable that is not empty wins over the same name in .env, so `GEMINI_API_KEY=... python3 cli/run.py`
still works.
Settings typed into the side panel win over both.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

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


# ---- The clinic app's MCP server, and how the LLM gets the tools ----------------------------

CLINIC_MCP_URL = "http://127.0.0.1:8790/mcp"
TOOL_LOADING = ("search", "all")


def _here(url: str) -> tuple[str, int] | None:
    """(host, port) of an http address on this computer, else None. localhost and 127.0.0.1 are the same place."""
    try:
        u = urlsplit(url.strip())
        host, port = u.hostname, u.port or 80
    except ValueError:
        return None
    if u.scheme != "http" or u.username or host not in ("127.0.0.1", "localhost", "::1"):
        return None
    return ("127.0.0.1" if host == "localhost" else host), port


def clinic_mcp(clinic_url: str) -> tuple[str, str] | None:
    """(address, token) when week4/.env has a token for the clinic app at clinic_url, else None: then the clinic tools use the signed-in
    tab. The token is only ever for its own address, so the demo clinic never gets the real clinic's."""
    values = read_env_file()
    token = lookup("CLINIC_MCP_TOKEN", values).strip()
    if not token:
        return None
    url = lookup("CLINIC_MCP_URL", values).strip() or CLINIC_MCP_URL
    place = _here(url)
    if place is None:
        raise ValueError("CLINIC_MCP_URL in week4/.env must be an http address on this computer, such as http://127.0.0.1:8790/mcp: the token must not cross the network.")
    return (url, token) if place == _here(clinic_url) else None


def why_not_connected(clinic_url: str) -> str:
    """For the person, when the agent has no connection to the clinic app at clinic_url: what is missing, and what to do."""
    try:
        if clinic_mcp(clinic_url):
            return "week4/.env has a token for this clinic app now, but the agent has not read it yet. Close the side panel and open it again."
    except ValueError as e:
        return str(e)
    values = read_env_file()
    if not lookup("CLINIC_MCP_TOKEN", values).strip():
        return ("The agent has no token for the clinic app. The clinic's owner makes one there, under Governance, AI programs; it goes into week4/.env as CLINIC_MCP_TOKEN, "
                "with the clinic app's address as CLINIC_MCP_URL.")
    has, asked = _here(lookup("CLINIC_MCP_URL", values).strip() or CLINIC_MCP_URL), _here(clinic_url)
    return (f"The agent's token is for the clinic app at {_shown(has)}, but the clinic address in the panel's Settings is {_shown(asked)}. "
            f"To use the first one, change the address in Settings to {_shown(has)}. To use the other one, put its own token and address into week4/.env (CLINIC_MCP_TOKEN and CLINIC_MCP_URL).")


def _shown(place: tuple[str, int] | None) -> str:
    """Built from the parts, so that nothing else from the setting can get onto the page."""
    if place is None:
        return "not one on this computer"
    host, port = place
    return f"http://{f'[{host}]' if ':' in host else host}:{port}"


def tool_loading() -> str:
    """search: the LLM loads tools when it needs them. all: it gets every declaration with every call."""
    how = (lookup("TOOL_LOADING") or "search").strip().lower()
    if how not in TOOL_LOADING:
        raise ValueError(f"Unknown TOOL_LOADING {how!r} in week4/.env: use {' or '.join(TOOL_LOADING)}.")
    return how
