"""Deployment contract: health check, proxy headers, demo seed, Render URL handling."""
from expenseflow.db import normalize_url
from expenseflow.seed import DEMO_EMAIL, seed_demo


def test_healthz(anon_client):
    response = anon_client.get("/healthz")
    assert response.status_code == 200 and response.get_json() == {"status": "ok"}


def test_render_database_url_uses_psycopg():
    assert normalize_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"


def test_seed_demo_is_idempotent(app, monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", "demo-password")
    with app.test_request_context():
        from expenseflow import db

        user_id = seed_demo()
        first = len(db.list_transactions(user_id))
        assert seed_demo() == user_id
        assert len(db.list_transactions(user_id)) == first > 0
    client = app.test_client()
    page = client.post(
        "/login", data={"email": DEMO_EMAIL, "password": "demo-password"}, follow_redirects=True
    ).get_data(as_text=True)
    assert "Salary" in page


def test_demo_button_signs_in_without_a_password(anon_client, monkeypatch):
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    assert "Try the demo" in anon_client.get("/login").get_data(as_text=True)
    page = anon_client.post("/demo", follow_redirects=True).get_data(as_text=True)
    assert "Salary" in page
    assert anon_client.post("/demo", follow_redirects=True).status_code == 200


def test_demo_button_can_be_turned_off(app):
    app.config["DEMO_LOGIN"] = False
    client = app.test_client()
    assert "Try the demo" not in client.get("/login").get_data(as_text=True)
    assert client.post("/demo").status_code == 404


def test_demo_password_set_later_updates_the_account(app, monkeypatch):
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    with app.test_request_context():
        seed_demo()
    monkeypatch.setenv("DEMO_PASSWORD", "later-password")
    with app.test_request_context():
        seed_demo()
    page = app.test_client().post(
        "/login", data={"email": DEMO_EMAIL, "password": "later-password"}, follow_redirects=True
    ).get_data(as_text=True)
    assert "Salary" in page
