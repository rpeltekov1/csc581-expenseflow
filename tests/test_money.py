from expenseflow.money import cents_to_input, format_cents, format_usd, parse_amount


def test_parse_amount_to_cents():
    assert parse_amount("12.5") == 1250
    assert parse_amount("0.105") == 11  # half-up rounding to the cent
    assert parse_amount("abc") is None
    assert parse_amount("nan") is None
    assert parse_amount("") is None


def test_format_cents():
    assert format_cents(1250) == "12.50"
    assert format_cents(123456789) == "1,234,567.89"
    assert format_cents(-500) == "-5.00"
    assert cents_to_input(1250) == "12.50"
    assert format_usd(-500) == "-$5.00" and format_usd(1250) == "$12.50"


def test_no_floating_point_drift(client):
    for amount in ("0.10", "0.20"):
        client.post(
            "/transactions",
            data={"amount": amount, "transaction_type": "expense", "category": "Test", "transaction_date": "2026-12-01"},
        )
    assert "$0.30" in client.get("/").get_data(as_text=True)
