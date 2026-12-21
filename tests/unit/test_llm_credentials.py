"""A13: the API key lives only in LOCALAPPDATA and never leaks."""

import json
from pathlib import Path

import pytest

from app.llm_credentials import CredentialStore, ModelConfig
from app.models import BusinessRuleError


def test_first_run_has_no_key_and_no_file(tmp_path: Path):
    store = CredentialStore(tmp_path / "llm-config.json")
    assert store.has_key() is False
    assert not store.path.exists()
    assert store.masked_fingerprint() == ""
    config, key = store.load()
    assert key == ""
    assert config.provider == "deepseek"


def test_save_load_and_mask(tmp_path: Path):
    path = tmp_path / "ShimoWritingWorkbench" / "llm-config.json"
    path.parent.mkdir(parents=True)
    store = CredentialStore(path)
    store.save("sk-abcdef123456", ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1/", "deepseek-chat"))

    stored = json.loads(path.read_text("utf-8"))
    assert stored["apiKey"] == "sk-abcdef123456"
    assert stored["baseUrl"] == "https://api.deepseek.com/v1"  # trailing slash trimmed
    assert "apiKey" not in store.masked_fingerprint()
    assert "3456" in store.masked_fingerprint()

    config, key = store.load()
    assert key == "sk-abcdef123456"
    assert config.model == "deepseek-chat"

    store.clear()
    assert store.has_key() is False


@pytest.mark.parametrize("base_url", [
    "http://evil.example.com",
    "ftp://x",
    "https://good.example.com/v1",
])
def test_base_url_policy(tmp_path: Path, base_url: str):
    if "evil" in base_url or base_url.startswith("ftp"):
        with pytest.raises(BusinessRuleError):
            ModelConfig.normalize("deepseek", base_url, "m")
    else:
        assert ModelConfig.normalize("deepseek", base_url, "m").base_url == base_url


@pytest.mark.parametrize("base_url", [
    "http://127.0.0.1.evil.example.com/v1",
    "http://localhost.evil.example.com/v1",
    "http://127.0.0.1:11434/v1",
    "http://localhost:11434/v1",
])
def test_base_url_localhost_prefix_spoofing_is_rejected(base_url: str):
    if "evil" in base_url:
        with pytest.raises(BusinessRuleError):
            ModelConfig.normalize("deepseek", base_url, "m")
    else:
        assert ModelConfig.normalize("deepseek", base_url, "m").base_url == base_url


def test_provider_whitelist(tmp_path: Path):
    with pytest.raises(BusinessRuleError):
        ModelConfig.normalize("openai", "https://x", "m")
    assert ModelConfig.normalize("compatible", "https://x", "m").provider == "compatible"


def test_save_config_without_key_requires_existing_key(tmp_path: Path):
    store = CredentialStore(tmp_path / "c.json")
    with pytest.raises(BusinessRuleError):
        store.save("", ModelConfig.normalize("deepseek", "https://x", "m"))
