"""Statement import and merchant rules: parsing bank formats, categorizing, de-duplicating."""
import io
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, inspect

from conftest import register
from expenseflow import create_app
from expenseflow.statements import UNCATEGORIZED, categorize, parse_statement

SAMPLE = Path(__file__).resolve().parent.parent / "expenseflow" / "static" / "sample-statement.csv"


def upload(client, text, account="Visa card", filename="statement.csv", charges="negative"):
    data = {
        "statement": (io.BytesIO(text.encode()), filename),
        "account": account,
        "charges": charges,
    }
    return client.post("/import", data=data, content_type="multipart/form-data", follow_redirects=True)


def test_signed_amount_csv_with_header():
    lines, unreadable, payments = parse_statement(
        b"Date,Description,Amount\n12/01/2026,TRADER JOE'S #1,-12.50\n12/02/2026,REFUND,\"$1,000.00\"\n"
        b"12/03/2026,PAYMENT THANK YOU,200\nnot a date,X,1\n"
    )
    assert [(l["description"], l["amount_cents"], l["transaction_type"]) for l in lines] == [
        ("TRADER JOE'S #1", 1250, "expense"),
        ("REFUND", 100000, "income"),
    ]
    assert lines[0]["transaction_date"] == date(2026, 12, 1)
    assert (unreadable, payments) == (1, 1)


def test_cards_that_show_purchases_as_positive():
    lines, _, _ = parse_statement(b"Date,Description,Amount\n2026-12-01,STARBUCKS,6.85\n", charges_negative=False)
    assert lines[0]["transaction_type"] == "expense"


def test_debit_and_credit_columns_and_category_hint():
    text = (
        b"Transaction Date,Posted Date,Card No.,Description,Category,Debit,Credit\n"
        b"2026-12-01,2026-12-02,1234,BLUE BOTTLE,Dining,4.50,\n"
        b"2026-12-03,2026-12-04,1234,CASHBACK,,,(10.00)\n"
    )
    lines, _, _ = parse_statement(text)
    assert [(l["amount_cents"], l["transaction_type"], l["hint"]) for l in lines] == [
        (450, "expense", "Dining"),
        (1000, "income", None),
    ]


def test_headerless_csv():
    lines, _, _ = parse_statement(b'"12/01/2026","-23.40","*","","KOREATOWN NOODLE HOUSE"\n')
    assert (lines[0]["description"], lines[0]["amount_cents"]) == ("KOREATOWN NOODLE HOUSE", 2340)


def test_ofx():
    text = (
        b"OFXHEADER:100\n<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKTRANLIST>"
        b"<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261201120000<TRNAMT>-64.18<NAME>TRADER JOE'S</STMTTRN>"
        b"<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261202<TRNAMT>2100.00<NAME>ACME PAYROLL</STMTTRN>"
        b"</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"
    )
    lines, _, _ = parse_statement(text, "bank.qfx")
    assert [(l["transaction_date"], l["amount_cents"], l["transaction_type"]) for l in lines] == [
        (date(2026, 12, 1), 6418, "expense"),
        (date(2026, 12, 2), 210000, "income"),
    ]


def test_categorize_order_and_word_starts():
    assert categorize("UBER EATS ORDER") == "Dining"  # the longer built-in pattern wins
    assert categorize("UBER *TRIP") == "Transport"
    assert categorize("BOOKSHELL BOOKSTORE") == UNCATEGORIZED  # SHELL must start a word
    assert categorize("TRADER JOE'S", [("TRADER JOE", "Food")]) == "Food"  # user rules first
    assert categorize("MYSTERY SHOP", hint="Shopping") == "Shopping"


def test_import_files_rows_under_the_account_and_skips_repeats(client):
    page = upload(client, SAMPLE.read_text()).get_data(as_text=True)
    assert "Imported 19 transactions into Visa card." in page
    assert "1 card payment skipped" in page
    assert "5 need a category" in page
    assert "TRADER JOE&#39;S #127" in page and "Groceries" in page

    page = upload(client, SAMPLE.read_text()).get_data(as_text=True)
    assert "Imported 0 transactions into Visa card. 19 lines already imported" in page


def test_rule_recategorizes_existing_rows_and_applies_to_later_imports(client):
    upload(client, "Date,Description,Amount\n12/01/2026,KOREATOWN NOODLE HOUSE,-23.40\n")
    page = client.post(
        "/rules", data={"pattern": " koreatown  noodle ", "category": "Dining"}, follow_redirects=True
    ).get_data(as_text=True)
    assert "Rule saved: KOREATOWN NOODLE goes to Dining. 1 transaction moved out of Uncategorized." in page

    upload(client, "Date,Description,Amount\n12/05/2026,KOREATOWN NOODLE HOUSE,-31.75\n")
    page = client.get("/?category=Dining").get_data(as_text=True)
    assert "$55.15" in page
    assert client.get("/?category=Uncategorized").get_data(as_text=True).count("KOREATOWN") == 0


def test_accounts_in_one_view_and_account_filter(client):
    upload(client, "Date,Description,Amount\n12/01/2026,STARBUCKS,-6.85\n", account="Visa card")
    upload(client, "Date,Description,Amount\n12/01/2026,ACME PAYROLL,2100\n", account="Checking")
    page = client.get("/import").get_data(as_text=True)
    assert "Visa card" in page and "Checking" in page and "$2,100.00" in page
    page = client.get("/?account=Visa+card").get_data(as_text=True)
    assert "STARBUCKS" in page and "ACME PAYROLL" not in page


def test_rules_belong_to_their_user(app):
    with app.test_client() as alice:
        register(alice, "alice@example.com")
        alice.post("/rules", data={"pattern": "GYM", "category": "Health"})
    with app.test_client() as bob:
        register(bob, "bob@example.com")
        assert "GYM" not in bob.get("/import").get_data(as_text=True)
        bob.post("/rules/1/delete")
    with app.test_client() as alice:
        alice.post("/login", data={"email": "alice@example.com", "password": "correct horse"})
        assert "GYM" in alice.get("/import").get_data(as_text=True)


def test_bad_files_are_refused_with_a_reason(client):
    page = upload(client, "When,What\n1,2\n").get_data(as_text=True)
    assert "Could not find Date, Description and Amount" in page
    page = upload(client, "Date,Description,Amount\n12/01/2026,X,-1\n", account=" ").get_data(as_text=True)
    assert "Name the account" in page


def test_old_database_gets_the_account_column(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE transactions (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, "
            "amount_cents INTEGER NOT NULL, transaction_type VARCHAR(7) NOT NULL, category VARCHAR(60) NOT NULL, "
            "description VARCHAR(200), transaction_date DATE NOT NULL)"
        )
    app = create_app({"TESTING": True, "DATABASE_URL": url, "SECRET_KEY": "test"})
    columns = {c["name"] for c in inspect(app.extensions["engine"]).get_columns("transactions")}
    assert "account" in columns
    app.extensions["engine"].dispose()


def test_demo_account_imports_the_sample_as_a_second_account(anon_client):
    anon_client.post("/demo")
    page = upload(anon_client, SAMPLE.read_text()).get_data(as_text=True)
    assert "3 need a category" in page  # the seeded SUNSET YOGA rule files two of the five
    page = anon_client.get("/import").get_data(as_text=True)
    assert "Checking" in page and "Visa card" in page and "SUNSET YOGA" in page


def test_identical_lines_in_one_statement_are_all_imported(client):
    text = "Date,Description,Amount\n12/01/2026,BLUE BOTTLE COFFEE,-5.50\n12/01/2026,BLUE BOTTLE COFFEE,-5.50\n"
    page = upload(client, text).get_data(as_text=True)
    assert "Imported 2 transactions into Visa card." in page
    page = upload(client, text).get_data(as_text=True)
    assert "Imported 0 transactions into Visa card. 2 lines already imported." in page
    page = upload(client, text + "12/01/2026,BLUE BOTTLE COFFEE,-5.50\n").get_data(as_text=True)
    assert "Imported 1 transaction into Visa card. 2 lines already imported." in page


def test_unreadable_csv_and_odd_amounts_are_refused_without_an_error_page(client):
    mac = SAMPLE.read_text().replace("\r\n", "\n").replace("\n", "\r")
    lines, _, _ = parse_statement(mac.encode())
    assert len(lines) == len(parse_statement(SAMPLE.read_bytes())[0])
    response = upload(client, 'Date,Description,Amount\n12/01/2026,"OPEN QUOTE,-1\n' + "x" * 140_000)
    assert response.status_code == 200
    assert "could not be read as CSV" in response.get_data(as_text=True)
    lines, unreadable, _ = parse_statement(
        b"Date,Description,Amount\n12/01/2026,TINY,-0.004\n12/01/2026,HUGE,-1e100\n12/01/2026,OK,-1\n"
    )
    assert [l["description"] for l in lines] == ["OK"] and unreadable == 2


def test_nul_characters_never_reach_the_database(client):
    page = upload(client, "Date,Description,Amount\n12/01/2026,CAFE\x00 NOIR,-4\n", account="Visa\x00 card")
    assert page.status_code == 200
    assert "CAFE NOIR" in page.get_data(as_text=True)
    assert client.get("/?account=Visa\x00").status_code == 200


def test_utf16_and_overflowing_amounts_are_refused(client):
    page = client.post(
        "/import",
        data={"statement": (io.BytesIO("Date,Description,Amount\n12/01/2026,SHOP,-4.25\n".encode("utf-16")), "s.csv"),
              "account": "Visa card"},
        content_type="multipart/form-data", follow_redirects=True,
    ).get_data(as_text=True)
    assert "saved as UTF-16" in page
    lines, unreadable, _ = parse_statement(b"Date,Description,Amount\n12/01/2026,BIG,-1e999999\n12/01/2026,OK,-1\n")
    assert [l["description"] for l in lines] == ["OK"] and unreadable == 1
    lines, _, _ = parse_statement(b"Date,Description,Debit,Credit\n12/01/2026,BIG,1e999999,\n12/01/2026,OK,2,\n")
    assert [l["description"] for l in lines] == ["OK"]
