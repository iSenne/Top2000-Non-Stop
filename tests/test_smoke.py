import re

from app.config import DEFAULT_CONFIG


def test_default_config_keys_are_lowercase_identifiers():
    assert DEFAULT_CONFIG
    # The NONSTOP_<KEY_UPPER> env mapping relies on this shape.
    pattern = re.compile(r"^[a-z][a-z0-9_]*$")
    bad = [key for key in DEFAULT_CONFIG if not pattern.match(key)]
    assert bad == []
