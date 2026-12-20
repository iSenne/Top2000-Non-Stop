import re
from pathlib import Path

from app.config import DEFAULT_CONFIG

ENV_EXAMPLE = Path(__file__).resolve().parent.parent / ".env.example"
EXTRA_KEYS = {"NONSTOP_DATA_DIR", "PORT", "TZ"}


def _assignments() -> list[tuple[str, str, str]]:
    """(name, value, line above) for every uncommented NAME=value line."""
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    found = []
    for i, line in enumerate(lines):
        if match := re.fullmatch(r"([A-Z][A-Z0-9_]*)=(.*)", line):
            found.append((match[1], match[2], lines[i - 1] if i else ""))
    return found


def test_env_example_lists_exactly_the_config_keys():
    names = [name for name, _, _ in _assignments()]
    expected = {"NONSTOP_" + key.upper() for key in DEFAULT_CONFIG} | EXTRA_KEYS
    assert sorted(names) == sorted(expected)


def test_every_env_example_line_has_a_comment_above_it():
    assert [name for name, _, above in _assignments() if not above.startswith("#")] == []


def test_env_example_leaves_the_mqtt_password_empty():
    assert {name: value for name, value, _ in _assignments()}["NONSTOP_MQTT_PASSWORD"] == ""
