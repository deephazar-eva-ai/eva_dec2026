"""week3/.env: reading it, what wins over it, and that it is never committed."""

import subprocess

import pytest

from clinic_agent.config import KEY_NAMES, PROVIDERS, keys_available, llm_settings, read_env_file
from conftest import ROOT


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    p = tmp_path / ".env"
    monkeypatch.setenv("CLINIC_AGENT_ENV_FILE", str(p))
    return p


def test_reading_the_file(env_file):
    env_file.write_text(
        "# a comment\n"
        "\n"
        "LLM_PROVIDER=openrouter\n"
        "GEMINI_API_KEY = AIzaFROMFILE \n"
        'OPENROUTER_API_KEY="sk-or-quoted"\n'
        "export OPENROUTER_MODEL='openai/gpt-4o-mini'\n"
        "GEMINI_MODEL=gemini-2.5-pro # the bigger one\n"
        "not a setting\n"
        "EMPTY=\n"
    )
    assert read_env_file() == {
        "LLM_PROVIDER": "openrouter", "GEMINI_API_KEY": "AIzaFROMFILE", "OPENROUTER_API_KEY": "sk-or-quoted",
        "OPENROUTER_MODEL": "openai/gpt-4o-mini", "GEMINI_MODEL": "gemini-2.5-pro", "EMPTY": "",
    }


def test_a_missing_file_is_empty(env_file):
    assert read_env_file() == {}
    s = llm_settings()
    assert (s.provider, s.api_key, s.model) == ("gemini", "", "gemini-2.5-flash")


def test_the_file_gives_provider_key_and_model(env_file):
    env_file.write_text("LLM_PROVIDER=openrouter\nOPENROUTER_API_KEY=sk-or-1\nGEMINI_API_KEY=AIza-1\n")
    s = llm_settings()
    assert (s.provider, s.api_key, s.model, s.label) == ("openrouter", "sk-or-1", "google/gemini-2.5-flash", "OpenRouter")
    assert llm_settings("gemini").api_key == "AIza-1"


def test_the_environment_wins_over_the_file_and_settings_win_over_both(env_file, monkeypatch):
    env_file.write_text("GEMINI_API_KEY=from-file\nGEMINI_MODEL=file-model\n")
    monkeypatch.setenv("GEMINI_API_KEY", "from-env")
    assert llm_settings().api_key == "from-env"
    assert llm_settings().model == "file-model"
    assert llm_settings(None, "from-panel", "panel-model").api_key == "from-panel"
    assert llm_settings(None, "from-panel", "panel-model").model == "panel-model"


def test_an_unknown_provider_is_explained(env_file):
    env_file.write_text("LLM_PROVIDER=claude\n")
    with pytest.raises(ValueError, match="Unknown LLM provider 'claude': use gemini or openrouter"):
        llm_settings()


def test_keys_available_says_which_never_what(env_file):
    env_file.write_text("OPENROUTER_API_KEY=sk-or-secret\n")
    assert keys_available() == {"gemini": False, "openrouter": True}


def test_dot_env_is_ignored_by_git_and_the_example_is_not():
    def ignored(name):
        return subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT).returncode == 0

    assert ignored(".env")
    assert ignored(".env.local")
    assert not ignored(".env.example")


def test_the_example_names_every_setting_and_holds_no_key():
    values = read_env_file(ROOT / ".env.example")
    for p in PROVIDERS:
        assert values[KEY_NAMES[p]] == ""
    assert values["LLM_PROVIDER"] in PROVIDERS
    assert {"GEMINI_MODEL", "OPENROUTER_MODEL"} <= set(values)


def test_an_empty_environment_variable_does_not_hide_the_file(env_file, monkeypatch):
    env_file.write_text("GEMINI_API_KEY=from-file\n")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert llm_settings().api_key == "from-file"
