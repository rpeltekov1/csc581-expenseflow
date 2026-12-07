"""Accounts, data isolation between users, and CSRF enforcement (security NFRs)."""
from conftest import register

from expenseflow import create_app


def test_dashboard_requires_login(anon_client):
    response = anon_client.get("/")
    assert response.status_code == 302 and "/login" in response.headers["Location"]
    assert anon_client.post("/transactions", data={}).status_code == 302


def test_register_login_logout(anon_client):
    page = register(anon_client).get_data(as_text=True)
    assert "ross@example.com" in page
    anon_client.post("/logout")
    assert anon_client.get("/").status_code == 302
    page = anon_client.post(
        "/login", data={"email": "ROSS@example.com", "password": "correct horse"}, follow_redirects=True
    ).get_data(as_text=True)
    assert "Add a transaction" in page


def test_bad_credentials_and_duplicate_email(anon_client):
    register(anon_client)
    anon_client.post("/logout")
    page = anon_client.post(
        "/login", data={"email": "ross@example.com", "password": "wrong password"}, follow_redirects=True
    ).get_data(as_text=True)
    assert "Incorrect email or password." in page
    assert "already exists" in register(anon_client).get_data(as_text=True)


def test_password_rules(anon_client):
    assert "at least 8" in register(anon_client, password="short").get_data(as_text=True)
    page = anon_client.post(
        "/register", data={"email": "a@b.co", "password": "long enough", "confirm": "different!"}
    ).get_data(as_text=True)
    assert "do not match" in page


def test_password_is_hashed(app, anon_client):
    register(anon_client)
    with app.app_context():
        from expenseflow import db

        user = db.get_user_by_email("ross@example.com")
        assert user["password_hash"] != "correct horse"
        assert user["password_hash"].startswith("scrypt:")


def test_users_cannot_see_or_change_each_others_data(app):
    alice, bob = app.test_client(), app.test_client()
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    alice.post(
        "/transactions",
        data={"amount": "42", "transaction_type": "expense", "category": "Secret", "transaction_date": "2026-12-01"},
    )
    assert "Secret" not in bob.get("/").get_data(as_text=True)
    assert bob.get("/transactions/1/edit").status_code == 302
    bob.post("/transactions/1/delete")
    assert "Secret" in alice.get("/").get_data(as_text=True)


def test_open_redirect_blocked(anon_client):
    register(anon_client)
    anon_client.post("/logout")
    response = anon_client.post(
        "/login?next=https://evil.example", data={"email": "ross@example.com", "password": "correct horse"}
    )
    assert response.headers["Location"] == "/"


def test_csrf_enforced(tmp_path):
    app = create_app({"DATABASE_URL": f"sqlite:///{tmp_path / 'csrf.db'}", "SECRET_KEY": "test"})
    client = app.test_client()
    response = client.post("/register", data={"email": "x@y.co", "password": "12345678", "confirm": "12345678"})
    assert response.status_code == 400
