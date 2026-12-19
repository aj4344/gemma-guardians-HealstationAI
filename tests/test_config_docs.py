"""PRD §0.7: .env.example documents every setting that config.py reads."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _settings_in_config() -> set[str]:
    source = (ROOT / "config.py").read_text(encoding="utf-8")
    names = set(re.findall(r'env_(?:str|int|float|bool|choice|list)\(\s*"([A-Z][A-Z0-9_]+)"', source))
    names |= set(re.findall(r'os\.getenv\(\s*"([A-Z][A-Z0-9_]+)"', source))
    return names - {"APPDATA", "XDG_CONFIG_HOME"}  # operating-system variables, not HealStation settings


def _documented() -> set[str]:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    return set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", text, re.M))


def test_every_setting_is_documented_in_env_example():
    missing = sorted(_settings_in_config() - _documented())
    assert missing == [], f"add these to .env.example: {missing}"


def test_env_example_documents_nothing_that_config_does_not_read():
    unknown = sorted(_documented() - _settings_in_config())
    assert unknown == [], f"stale entries in .env.example: {unknown}"
