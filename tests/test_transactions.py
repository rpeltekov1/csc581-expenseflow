"""Verification for the core ledger requirements: add, list, filter, edit, delete, validate.

Testing was added at Saina Zardosht's recommendation; see README, Team and roles.
"""


def add(client, **overrides):
    form = {
        "amount": "12.50",
        "transaction_type": "expense",
        "category": "Food",
        "description": "Lunch",
        "transaction_date": "2026-12-01",
    }
    form.update(overrides)
    return client.post("/transactions", data=form, follow_redirects=True)


def test_empty_dashboard(client):
    page = client.get("/").get_data(as_text=True)
    assert "No transactions yet" in page
    assert "$0.00" in page


def test_add_transaction_updates_totals(client):
    add(client, amount="100", transaction_type="income", category="Salary")
    page = add(client, amount="30.25").get_data(as_text=True)
    assert "Lunch" in page
    assert "$100.00" in page  # income
    assert "$30.25" in page  # expense
    assert "$69.75" in page  # balance


def test_rejects_non_positive_amount(client):
    page = add(client, amount="0").get_data(as_text=True)
    assert "Amount must be greater than 0." in page
    assert "No transactions yet" in page


def test_rejects_bad_type_and_date(client):
    assert "valid transaction type" in add(client, transaction_type="gift").get_data(as_text=True)
    assert "YYYY-MM-DD" in add(client, transaction_date="12/01/2026").get_data(as_text=True)


def test_filter_by_type_and_category(client):
    add(client, amount="5", category="Food", description="Coffee")
    add(client, amount="900", transaction_type="income", category="Salary", description="Paycheck")
    page = client.get("/?type=income").get_data(as_text=True)
    assert "Paycheck" in page and "Coffee" not in page
    page = client.get("/?category=Food").get_data(as_text=True)
    assert "Coffee" in page and "Paycheck" not in page


def test_edit_transaction(client):
    add(client)
    client.post(
        "/transactions/1/edit",
        data={
            "amount": "15",
            "transaction_type": "expense",
            "category": "Food",
            "description": "Dinner",
            "transaction_date": "2026-12-02",
        },
    )
    page = client.get("/").get_data(as_text=True)
    assert "Dinner" in page and "Lunch" not in page and "$15.00" in page


def test_edit_shows_validation_error(client):
    add(client)
    page = client.post(
        "/transactions/1/edit",
        data={"amount": "-1", "transaction_type": "expense", "category": "Food", "transaction_date": "2026-12-02"},
    ).get_data(as_text=True)
    assert "Amount must be greater than 0." in page


def test_delete_transaction(client):
    add(client)
    page = client.post("/transactions/1/delete", follow_redirects=True).get_data(as_text=True)
    assert "No transactions yet" in page


def test_rejects_oversized_input(client):
    assert "too large" in add(client, amount="1e12").get_data(as_text=True)
    assert "limited to 60" in add(client, category="x" * 61).get_data(as_text=True)


def test_missing_transaction_redirects_home(client):
    assert client.get("/transactions/999/edit").status_code == 302
