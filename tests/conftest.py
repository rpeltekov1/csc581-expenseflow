"""Every test gets a fresh database.

By default that is a throwaway SQLite file. Set TEST_DATABASE_URL to a PostgreSQL URL
(as CI does) to run the same suite against PostgreSQL; its tables are dropped after each test.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from expenseflow import create_app  # noqa: E402
from expenseflow.db import metadata  # noqa: E402


@pytest.fixture()
def app(tmp_path):
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    app = create_app({"TESTING": True, "DATABASE_URL": url, "SECRET_KEY": "test"})
    yield app
    metadata.drop_all(app.extensions["engine"])
    app.extensions["engine"].dispose()


@pytest.fixture()
def client(app):
    with app.test_client() as client:
        yield client
