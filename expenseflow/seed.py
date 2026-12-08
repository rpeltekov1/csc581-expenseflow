"""Demo data for the live presentation: `flask --app app seed-demo`.

Creates demo@expenseflow.app with three months of plausible transactions in a checking
account and one merchant rule, so the live demo can import the sample card statement
(expenseflow/static/sample-statement.csv) as a second account. The password
comes from DEMO_PASSWORD, so it never lives in the repository; without it the account gets
a random password and is reached only through the "Try the demo" button. Re-running
replaces the demo user's transactions and rules, removes any saved language-model key, and
leaves every other user alone.
"""
import os
import secrets
from datetime import date, timedelta

import click
from werkzeug.security import generate_password_hash

from . import db

DEMO_EMAIL = "demo@expenseflow.app"

MONTHLY = [
    (1, "income", "Salary", "Monthly paycheck", 420000),
    (2, "expense", "Rent", "Apartment rent", 165000),
    (4, "expense", "Utilities", "Electric and water", 9850),
    (6, "expense", "Groceries", "Weekly groceries", 11240),
    (9, "expense", "Transport", "Metro pass", 10000),
    (12, "expense", "Groceries", "Weekly groceries", 9875),
    (15, "income", "Freelance", "Tutoring", 30000),
    (16, "expense", "Dining", "Dinner with friends", 6420),
    (19, "expense", "Groceries", "Weekly groceries", 10560),
    (22, "expense", "Entertainment", "Concert tickets", 8500),
    (25, "expense", "Health", "Pharmacy", 2399),
    (26, "expense", "Groceries", "Weekly groceries", 9120),
]

DEMO_ACCOUNT = "Checking"
DEMO_RULES = [("SUNSET YOGA", "Health")]


def seed_demo(months=3):
    password = os.environ.get("DEMO_PASSWORD")
    user = db.get_user_by_email(DEMO_EMAIL)
    if user is None:
        user_id = db.create_user(
            DEMO_EMAIL, generate_password_hash(password or secrets.token_urlsafe(32))
        )
    else:
        user_id = user["id"]
        if password:
            db.get_conn().execute(
                db.users.update()
                .where(db.users.c.id == user_id)
                .values(password_hash=generate_password_hash(password))
            )
        db.get_conn().execute(db.transactions.delete().where(db.transactions.c.user_id == user_id))
        db.get_conn().execute(db.rules.delete().where(db.rules.c.user_id == user_id))
        # Every "Try the demo" visitor shares this account, so no API key may outlive a reset.
        db.delete_llm_settings(user_id)
    for pattern, category in DEMO_RULES:
        db.save_rule(user_id, pattern, category)
    first = date.today().replace(day=1)
    for back in range(months - 1, -1, -1):
        month_start = (first - timedelta(days=28 * back)).replace(day=1)
        for day, kind, category, description, cents in MONTHLY:
            when = month_start.replace(day=day)
            if when > date.today():
                continue
            db.add_transaction(
                user_id,
                {
                    "amount_cents": cents,
                    "transaction_type": kind,
                    "category": category,
                    "description": description,
                    "transaction_date": when,
                    "account": DEMO_ACCOUNT,
                },
            )
    return user_id


def register_commands(app):
    @app.cli.command("seed-demo")
    def seed_demo_command():
        seed_demo()
        click.echo(f"Seeded {DEMO_EMAIL}.")
