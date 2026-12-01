import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A fresh app bound to a throwaway SQLite file for every test."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    import app as app_module

    app_module = importlib.reload(app_module)
    app_module.app.config.update(TESTING=True)
    with app_module.app.test_client() as client:
        yield client
