"""Reports: monthly totals, category breakdown, CSV export."""
import csv
import io


def add(client, amount, kind, category, day, description=""):
    client.post(
        "/transactions",
        data={"amount": amount, "transaction_type": kind, "category": category,
              "description": description, "transaction_date": day},
    )


def test_reports_require_login(anon_client):
    assert anon_client.get("/reports/").status_code == 302
    assert anon_client.get("/reports/export.csv").status_code == 302


def test_empty_reports(client):
    assert "No transactions yet" in client.get("/reports/").get_data(as_text=True)


def test_monthly_summary_and_categories(client):
    add(client, "1000", "income", "Salary", "2026-11-01")
    add(client, "200", "expense", "Rent", "2026-11-02")
    add(client, "50.25", "expense", "Food", "2026-11-20")
    add(client, "30", "expense", "Food", "2026-12-01")
    page = client.get("/reports/").get_data(as_text=True)
    assert "2026-11" in page and "2026-12" in page
    assert "$749.75" in page  # November net: 1000 - 200 - 50.25
    assert "-$30.00" in page  # December net
    assert '"categories": ["Rent", "Food"]' in page  # largest spending first

def test_monthly_chart_has_matching_accessible_fallback_table(client):
    add(client, "1000", "income", "Salary", "2026-11-01")
    add(client, "200", "expense", "Rent", "2026-11-02")
    add(client, "50.25", "expense", "Food", "2026-11-20")
    add(client, "30", "expense", "Food", "2026-12-01")

    html = client.get("/reports/").get_data(as_text=True)

    # Chart data
    assert '"income": [1000.0, 0.0]' in html
    assert '"expense": [250.25, 30.0]' in html

    # Accessible fallback table
    assert 'class="visually-hidden"' in html
    assert "Monthly income and expense totals" in html
    assert "2026-11" in html
    assert "2026-12" in html

    # Same values shown in the fallback table
    assert "$1,000.00" in html
    assert "$250.25" in html
    assert "$749.75" in html
    assert "$30.00" in html
    assert "Rent" in html
    assert "$200.00" in html
    assert "-$30.00" in html
    
def test_csv_export(client):
    add(client, "12.50", "expense", "Food", "2026-12-01", "=HYPERLINK(\"x\")")
    response = client.get("/reports/export.csv")
    assert response.mimetype == "text/csv"
    rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
    assert rows[0] == ["date", "type", "category", "description", "amount"]
    assert rows[1][:3] == ["2026-12-01", "expense", "Food"]
    assert rows[1][3].startswith("'=")  # formula injection neutralised
    assert rows[1][4] == "12.50"
