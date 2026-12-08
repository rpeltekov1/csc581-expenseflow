"""Analysis page: payload minimisation, encrypted key storage, provider fallbacks.

No test reaches the network: provider calls are replaced, or the real SDK clients are given
an in-memory httpx2 transport, and a guard makes any outside socket connection fail.
Keys are obviously fake strings.
"""
import json
import re
import socket
from datetime import date
from types import SimpleNamespace

import anthropic
import httpx2
import openai
import pytest
from sqlalchemy import select

from conftest import register
from expenseflow import create_app, db, llm
from expenseflow.analysis_data import (
    DEFAULT_QUESTION,
    MAX_RAW_ROWS,
    build_payload,
    mask_digits,
    merchant_key,
    sample_answer,
    window_start,
)

FAKE_KEY = "sk-test-FAKE-0000-ABCD"
TODAY = date(2026, 12, 7)
SAMPLE_LABEL = "Sample answer (cached, not from a model)"
ROUTES = [
    ("get", "/analysis/"),
    ("post", "/analysis/key"),
    ("post", "/analysis/key/delete"),
    ("post", "/analysis/preview"),
    ("post", "/analysis/run"),
]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Any connection or lookup outside this machine fails the test loudly."""
    local = {"127.0.0.1", "::1", "localhost"}
    real_connect, real_getaddrinfo = socket.socket.connect, socket.getaddrinfo

    def connect(self, address):
        if isinstance(address, tuple) and address[0] not in local:
            raise AssertionError(f"network call attempted to {address[0]}")
        return real_connect(self, address)

    def getaddrinfo(host, *args, **kwargs):
        if host not in local:
            raise AssertionError(f"DNS lookup attempted for {host}")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


def user_id(app, email="ross@example.com"):
    with app.app_context():
        return db.get_user_by_email(email)["id"]


def add_rows(app, uid, rows):
    with app.app_context():
        conn = db.get_conn()
        conn.execute(db.transactions.insert(), [dict(user_id=uid, **row) for row in rows])
        conn.commit()


def row(day, cents, category="Dining", description="Lunch", kind="expense", account=None):
    return {
        "transaction_date": day,
        "amount_cents": cents,
        "category": category,
        "description": description,
        "transaction_type": kind,
        "account": account,
    }


def payload_for(app, uid, include_rows, question=DEFAULT_QUESTION):
    with app.test_request_context():
        return build_payload(uid, question, include_rows, today=TODAY)


def save_key(client, key=FAKE_KEY, provider="anthropic", model="claude-opus-5-5"):
    return client.post(
        "/analysis/key", data={"provider": provider, "model": model, "api_key": key}, follow_redirects=True
    )


def ok_result(provider, model, payload):
    return {
        "ok": True, "provider": provider, "model_requested": model, "model_used": model + "-answered",
        "text": "Rent is <b>most</b> of it.", "error": None, "usage": {},
    }


# --- 1, 2: what goes into the payload --------------------------------------------------

def test_default_payload_has_aggregates_only(app, client):
    uid = user_id(app)
    add_rows(app, uid, [
        row(date(2026, 12, 2), 6418, "Groceries", "TRADER JOE'S #127 LOS ANGELES CA", account="Visa 4412345678"),
        row(date(2026, 11, 20), 7102, "Groceries", "TRADER JOE'S #127 LOS ANGELES CA", account="Visa 4412345678"),
        row(date(2026, 11, 3), 3689, "Shopping", "AMAZON MKTPL*2K4L19"),
        row(date(2026, 11, 1), 420000, "Salary", "Monthly paycheck", kind="income"),
    ])
    payload = payload_for(app, uid, include_rows=False)
    text = json.dumps(payload)

    assert "raw_rows" not in payload and "raw_rows_truncated" not in payload
    assert "TRADER JOE'S #127" not in text and "LOS ANGELES" not in text and "2K4L19" not in text
    assert '"description"' not in text and '"date"' not in text and "2026-12-02" not in text
    assert set(payload) == {"question", "currency", "generated_on", "months", "top_merchants", "accounts"}
    assert payload["months"] == [
        {"month": "2026-11", "income": "4200.00", "spending": "107.91",
         "by_category": {"Groceries": "71.02", "Shopping": "36.89"}},
        {"month": "2026-12", "income": "0.00", "spending": "64.18", "by_category": {"Groceries": "64.18"}},
    ]
    assert payload["top_merchants"][0] == {"merchant": "TRADER JOE'S", "spending": "135.20", "count": 2}
    assert {"merchant": "AMAZON MKTPL", "spending": "36.89", "count": 1} in payload["top_merchants"]
    assert payload["accounts"] == ["Visa ##########", "Unassigned"]
    assert "ross@example.com" not in text and '"id"' not in text and "user" not in text


def test_opt_in_rows_are_masked_capped_and_limited_to_twelve_months(app, client):
    uid = user_id(app)
    assert window_start(TODAY) == date(2026, 1, 1)
    assert window_start(date(2026, 3, 31)) == date(2025, 4, 1)
    add_rows(app, uid, [
        row(date(2026, 12, 6), 1999, description="CARD 1234567890 STORE #127", account="Checking 98765"),
        row(date(2026, 1, 1), 500, description="First day of the window"),
        row(date(2025, 12, 31), 700, description="TOO OLD"),
        row(date(2026, 12, 8), 900, description="TOMORROW"),
    ])
    payload = payload_for(app, uid, include_rows=True)
    rows = payload["raw_rows"]
    assert rows[0] == {
        "date": "2026-12-06", "type": "expense", "amount": "19.99", "category": "Dining",
        "account": "Checking #####", "description": "CARD ########## STORE #127",
    }
    assert [r["description"] for r in rows] == ["CARD ########## STORE #127", "First day of the window"]
    assert payload["raw_rows_truncated"] is False and payload["raw_rows_cap"] == MAX_RAW_ROWS
    assert "TOO OLD" not in json.dumps(payload) and "2025-12" not in json.dumps(payload)
    assert mask_digits("CARD 1234567890") == "CARD ##########"
    assert merchant_key("  uber   *trip 12345 ") == "UBER" and merchant_key("7-ELEVEN") == "7-ELEVEN"

    add_rows(app, uid, [row(date(2026, 6, 1 + i % 28), 100 + i) for i in range(MAX_RAW_ROWS + 10)])
    payload = payload_for(app, uid, include_rows=True)
    assert len(payload["raw_rows"]) == MAX_RAW_ROWS and payload["raw_rows_truncated"] is True
    assert payload["raw_rows"][0]["date"] == "2026-12-06"


# --- 3, 4, 9: the key -------------------------------------------------------------------

def test_key_is_stored_encrypted(app, client):
    assert "Saved. Key ending in ABCD." in save_key(client).get_data(as_text=True)
    with app.app_context():
        stored = db.get_conn().execute(select(db.llm_settings)).mappings().one()
    assert stored["key_encrypted"] != FAKE_KEY and FAKE_KEY not in stored["key_encrypted"]
    assert stored["key_last4"] == "ABCD" and stored["provider"] == "anthropic"
    assert llm.decrypt_key("test", stored["key_encrypted"]) == FAKE_KEY
    assert llm.decrypt_key("another secret", stored["key_encrypted"]) is None


def test_key_never_appears_in_any_page(app, client, monkeypatch):
    monkeypatch.setattr(llm, "call_anthropic", lambda model, key, payload: ok_result("anthropic", model, payload))
    bodies = [save_key(client).get_data(as_text=True), client.get("/analysis/").get_data(as_text=True)]
    bodies.append(client.post("/analysis/preview", data={"question": "Q", "include_rows": "1"}).get_data(as_text=True))
    bodies.append(client.post("/analysis/run", data={"question": "Q"}).get_data(as_text=True))
    # Changing only the model keeps the key and still shows only its last four characters.
    bodies.append(save_key(client, key="", model="claude-sonnet-5-5").get_data(as_text=True))
    for body in bodies:
        assert FAKE_KEY not in body and "FAKE-0000" not in body
    assert "Saved key ending in <strong>ABCD</strong>" in bodies[1]
    assert "Saved. Key ending in ABCD." in bodies[-1]
    assert 'type="password"' in bodies[1] and 'autocomplete="off"' in bodies[1]


def test_bad_settings_are_refused(client):
    assert "Choose Anthropic or OpenAI" in save_key(client, provider="gemini").get_data(as_text=True)
    assert "model name" in save_key(client, model="claude opus; rm").get_data(as_text=True)
    assert "does not look like an API key" in save_key(client, key="sk-shrt").get_data(as_text=True)
    assert "does not look like an API key" in save_key(client, key="sk-test FAKE 0000").get_data(as_text=True)
    assert "Enter your API key." in save_key(client, key="").get_data(as_text=True)


def test_rotated_secret_makes_saved_key_unreadable(app, client, monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "ask", lambda *args: calls.append(args))
    save_key(client)
    app.config["SECRET_KEY"] = "rotated"  # also ends the session, so log in again
    client.post("/login", data={"email": "ross@example.com", "password": "correct horse"})
    page = client.get("/analysis/").get_data(as_text=True)
    assert "can no longer be read because the server secret changed. Enter it again." in page
    body = client.post("/analysis/run", data={"question": "Q"}).get_data(as_text=True)
    assert SAMPLE_LABEL in body and "server secret changed" in body and calls == []
    assert "Saved. Key ending in WXYZ." in save_key(client, key="sk-test-FAKE-1111-WXYZ").get_data(as_text=True)


# --- 5, 6: answers and fallbacks ---------------------------------------------------------

def test_no_key_shows_labelled_sample_answer(client):
    client.post("/transactions", data={"amount": "64.20", "transaction_type": "expense", "category": "Dining",
                                       "transaction_date": date.today().isoformat(), "description": "Dinner"})
    page = client.post("/analysis/preview", data={"question": "Where?"}).get_data(as_text=True)
    assert "Show the sample answer" in page and "&#34;question&#34;: &#34;Where?&#34;" in page
    response = client.post("/analysis/run", data={"question": "Where?"})
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert SAMPLE_LABEL in body and "No API key saved." in body and "Dining" in body


def _anthropic_with(handler):
    return lambda key: anthropic.Anthropic(
        api_key=key, max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handler))
    )


def _openai_with(handler):
    return lambda key: openai.OpenAI(
        api_key=key, max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handler))
    )


def _raise(exc_type):
    def handler(request):
        raise exc_type("simulated", request=request)
    return handler


def _status(code):
    return lambda request: httpx2.Response(code, json={"error": {"type": "error", "message": "simulated"}})


@pytest.mark.parametrize(
    "handler, kind, reason",
    [
        (_raise(httpx2.ReadTimeout), "timeout", "did not answer within 20 seconds"),
        (_raise(httpx2.ConnectError), "connection", "Could not reach the provider."),
        (_status(401), "auth", "The provider rejected the API key."),
        (_status(404), "not_found", "The provider does not know that model."),
        (_status(429), "rate_limit", "The provider is rate limiting this key."),
        (_status(500), "other", "The provider returned an error."),
    ],
)
def test_provider_failure_falls_back_to_sample(client, monkeypatch, handler, kind, reason):
    monkeypatch.setattr(llm, "_anthropic_client", _anthropic_with(handler))
    save_key(client)
    response = client.post("/analysis/run", data={"question": "Q"})
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert SAMPLE_LABEL in body and f"The provider did not answer: {llm.ERRORS[kind]}" in body
    assert reason in body and FAKE_KEY not in body and "simulated" not in body


def test_success_path_shows_answer_and_model(client, monkeypatch):
    sent = []
    def fake(model, key, payload):
        sent.append((model, key, payload))
        return ok_result("anthropic", model, payload)
    monkeypatch.setattr(llm, "call_anthropic", fake)
    save_key(client)
    body = client.post("/analysis/run", data={"question": "Where did it go?", "include_rows": "1"}).get_data(as_text=True)
    assert "Answer from Anthropic · claude-opus-5-5-answered" in body
    assert "Rent is &lt;b&gt;most&lt;/b&gt; of it." in body  # autoescaped
    assert SAMPLE_LABEL not in body and "What was sent" in body and "raw_rows" in body
    assert sent[0][0] == "claude-opus-5-5" and sent[0][1] == FAKE_KEY and sent[0][2]["question"] == "Where did it go?"


def test_real_anthropic_sdk_call_shape_and_refusal(monkeypatch):
    requests = []
    def handler(request):
        requests.append(request)
        body = json.loads(request.content)
        stop = "refusal" if "refuse" in body["messages"][0]["content"] else "end_turn"
        return httpx2.Response(200, json={
            "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": "Cut dining."}], "stop_reason": stop,
            "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 3},
        })
    monkeypatch.setattr(llm, "_anthropic_client", _anthropic_with(handler))
    result = llm.ask("anthropic", "claude-opus-5-5", FAKE_KEY, {"question": "Q"})
    assert result["ok"] and result["text"] == "Cut dining." and result["model_used"] == "claude-opus-5-5"
    assert result["usage"] == {"input_tokens": 10, "output_tokens": 3}
    body = json.loads(requests[0].content)
    assert body["output_config"] == {"effort": "low"} and body["max_tokens"] == 2000
    assert body["system"] == llm.SYSTEM_PROMPT and json.loads(body["messages"][0]["content"]) == {"question": "Q"}
    assert not {"temperature", "top_p", "top_k", "thinking"} & set(body)
    refused = llm.ask("anthropic", "claude-opus-5-5", FAKE_KEY, {"question": "refuse"})
    assert not refused["ok"] and refused["error"] == "The model declined this request."


def test_real_openai_sdk_call_shape(monkeypatch):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx2.Response(200, json={
            "id": "chatcmpl-test", "object": "chat.completion", "created": 0, "model": "gpt-6.2-sol-2026",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "Cut dining.", "refusal": None}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13},
        })
    monkeypatch.setattr(llm, "_openai_client", _openai_with(handler))
    result = llm.ask("openai", "gpt-6.2-sol", FAKE_KEY, {"question": "Q"})
    assert result["ok"] and result["model_used"] == "gpt-6.2-sol-2026" and result["text"] == "Cut dining."
    body = json.loads(requests[0].content)
    assert [m["role"] for m in body["messages"]] == ["system", "user"] and body["model"] == "gpt-6.2-sol"
    monkeypatch.setattr(llm, "_openai_client", _openai_with(_status(401)))
    assert llm.ask("openai", "gpt-6.2-sol", FAKE_KEY, {})["error"] == "The provider rejected the API key."


def test_sample_answer_is_month_agnostic():
    payload = {"months": [
        {"month": "2026-10", "income": "4500.00", "spending": "2429.64",
         "by_category": {"Rent": "1650.00", "Groceries": "407.95", "Dining": "64.20", "Entertainment": "85.00",
                         "Transport": "100.00", "Utilities": "98.50", "Health": "23.99"}},
    ], "top_merchants": [{"merchant": "TRADER JOE'S", "spending": "193.60", "count": 3}]}
    text = sample_answer(payload)
    assert "Rent, about 68%" in text and "saved about 46%" in text and "TRADER JOE'S $193.60 (3 purchases)" in text
    assert text.count("\n- ") == 3 and "October" not in text and "2026" not in text
    assert "nothing to analyse" in sample_answer({"months": []})


# --- 7, 8: deletion, isolation, login, CSRF ---------------------------------------------

def test_delete_key_removes_the_row(app, client):
    save_key(client)
    assert "Key deleted." in client.post("/analysis/key/delete", follow_redirects=True).get_data(as_text=True)
    with app.app_context():
        assert db.get_conn().execute(select(db.llm_settings)).first() is None
    assert "Saved key ending in" not in client.get("/analysis/").get_data(as_text=True)


def test_users_cannot_see_or_delete_each_others_settings(app):
    alice, bob = app.test_client(), app.test_client()
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    save_key(alice)
    assert "ABCD" not in bob.get("/analysis/").get_data(as_text=True)
    bob.post("/analysis/key/delete")
    assert "Saved key ending in <strong>ABCD</strong>" in alice.get("/analysis/").get_data(as_text=True)
    assert "No API key saved." in bob.post("/analysis/run", data={"question": "Q"}).get_data(as_text=True)


@pytest.mark.parametrize("method, path", ROUTES)
def test_every_route_requires_login(anon_client, method, path):
    response = getattr(anon_client, method)(path, data={})
    assert response.status_code == 302 and "/login" in response.headers["Location"]


def test_csrf_enforced_on_key_save(tmp_path):
    app = create_app({"DATABASE_URL": f"sqlite:///{tmp_path / 'csrf.db'}", "SECRET_KEY": "test"})
    client = app.test_client()
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/register").get_data(as_text=True)).group(1)
    client.post("/register", data={"email": "x@y.co", "password": "12345678", "confirm": "12345678", "csrf_token": token})
    data = {"provider": "anthropic", "model": "claude-opus-5-5", "api_key": FAKE_KEY}
    assert client.post("/analysis/key", data=data).status_code == 400
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/analysis/").get_data(as_text=True)).group(1)
    assert client.post("/analysis/key", data={**data, "csrf_token": token}).status_code == 302
    app.extensions["engine"].dispose()


def test_network_guard_is_active():
    with pytest.raises(AssertionError, match="example.invalid"):
        socket.create_connection(("example.invalid", 443), timeout=1)
