import sys
from pathlib import Path

import pytest

# Make `app` importable when pytest is started from any directory.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    """Keep every test away from the repo's config.json and logs/.

    The store gets its own dir: it marks that dir as fade-migrated, which must not touch tmp_path.
    """
    from app import config, stream_manager

    monkeypatch.setattr(config, "STORE", config.ConfigStore(tmp_path / "app-data" / "config.json", environ={}))
    monkeypatch.setattr(stream_manager, "DETECTION_LOG_PATH", tmp_path / "logs" / "detection_log.jsonl")
