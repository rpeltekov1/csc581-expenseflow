import sqlite3
from pathlib import Path
from datetime import date

from flask import Flask, flash, redirect, render_template, request, url_for


app = Flask(__name__)
app.secret_key = "expenseflow-development-key"
DATABASE = Path(__file__).with_name("expenses.db")


def get_db_connection():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    connection = get_db_connection()
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            amount REAL NOT NULL CHECK(amount > 0),
            transaction_type TEXT NOT NULL CHECK(transaction_type IN ('income', 'expense')),
            category TEXT NOT NULL,
            description TEXT,
            transaction_date TEXT NOT NULL
        )
        """
    )
    connection.commit()
    connection.close()


def validate_transaction(amount, transaction_type, category, transaction_date):
    if amount is None or amount <= 0:
        return "Amount must be greater than 0."
    if transaction_type not in {"income", "expense"}:
        return "Please choose a valid transaction type."
    if not category:
        return "Category cannot be empty."
    if not transaction_date:
        return "Date is required."
    return None


@app.route("/")
def index():
    init_db()
    connection = get_db_connection()
    filter_type = request.args.get("type", "").strip()
    filter_category = request.args.get("category", "").strip()
    conditions = []
    filter_values = []

    if filter_type in {"income", "expense"}:
        conditions.append("transaction_type = ?")
        filter_values.append(filter_type)
    else:
        filter_type = ""
    if filter_category:
        conditions.append("category = ?")
        filter_values.append(filter_category)

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    transactions = connection.execute(
        f"SELECT * FROM transactions {where_clause} ORDER BY transaction_date DESC, id DESC",
        filter_values,
    ).fetchall()
    totals = connection.execute(
        f"""
        SELECT
            COALESCE(SUM(CASE WHEN transaction_type = 'income' THEN amount ELSE 0 END), 0) AS income,
            COALESCE(SUM(CASE WHEN transaction_type = 'expense' THEN amount ELSE 0 END), 0) AS expense
        FROM transactions {where_clause}
        """,
        filter_values,
    ).fetchone()
    categories = connection.execute(
        "SELECT DISTINCT category FROM transactions ORDER BY category"
    ).fetchall()
    connection.close()
    balance = totals["income"] - totals["expense"]
    return render_template(
        "index.html",
        transactions=transactions,
        income=totals["income"],
        expense=totals["expense"],
        balance=balance,
        today=date.today().isoformat(),
        categories=categories,
        filter_type=filter_type,
        filter_category=filter_category,
    )


@app.route("/transactions", methods=["POST"])
def add_transaction():
    init_db()
    amount = request.form.get("amount", type=float)
    transaction_type = request.form.get("transaction_type", "expense")
    category = request.form.get("category", "Other").strip()
    description = request.form.get("description", "").strip()
    transaction_date = request.form.get("transaction_date", date.today().isoformat())

    error = validate_transaction(amount, transaction_type, category, transaction_date)
    if error:
        flash(error, "danger")
    else:
        connection = get_db_connection()
        connection.execute(
            """
            INSERT INTO transactions
                (amount, transaction_type, category, description, transaction_date)
            VALUES (?, ?, ?, ?, ?)
            """,
            (amount, transaction_type, category, description, transaction_date),
        )
        connection.commit()
        connection.close()

    return redirect(url_for("index"))


@app.route("/transactions/<int:transaction_id>/delete", methods=["POST"])
def delete_transaction(transaction_id):
    init_db()
    connection = get_db_connection()
    connection.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
    connection.commit()
    connection.close()
    return redirect(url_for("index"))


@app.route("/transactions/<int:transaction_id>/edit", methods=["GET", "POST"])
def edit_transaction(transaction_id):
    init_db()
    connection = get_db_connection()
    transaction = connection.execute(
        "SELECT * FROM transactions WHERE id = ?", (transaction_id,)
    ).fetchone()

    if transaction is None:
        connection.close()
        return redirect(url_for("index"))

    if request.method == "POST":
        amount = request.form.get("amount", type=float)
        transaction_type = request.form.get("transaction_type", "expense")
        category = request.form.get("category", "Other").strip()
        description = request.form.get("description", "").strip()
        transaction_date = request.form.get("transaction_date", date.today().isoformat())

        error = validate_transaction(amount, transaction_type, category, transaction_date)
        if error:
            flash(error, "danger")
        else:
            connection.execute(
                """
                UPDATE transactions
                SET amount = ?, transaction_type = ?, category = ?,
                    description = ?, transaction_date = ?
                WHERE id = ?
                """,
                (amount, transaction_type, category, description, transaction_date, transaction_id),
            )
            connection.commit()
            connection.close()
            return redirect(url_for("index"))

    connection.close()
    return render_template("edit.html", transaction=transaction)


if __name__ == "__main__":
    init_db()
    app.run(debug=True)

