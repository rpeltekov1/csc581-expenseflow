"""Data access layer: one schema, two engines.

DATABASE_URL selects the store. Unset means a SQLite file in the instance folder for
local runs; Render supplies a postgresql:// URL, which is rewritten to use psycopg 3.
"""
import os
from datetime import date

from flask import current_app, g
from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    Integer,
    MetaData,
    String,
    Table,
    and_,
    case,
    create_engine,
    func,
    select,
)

metadata = MetaData()

transactions = Table(
    "transactions",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("amount_cents", Integer, nullable=False),
    Column("transaction_type", String(7), nullable=False),
    Column("category", String(60), nullable=False),
    Column("description", String(200)),
    Column("transaction_date", Date, nullable=False),
    CheckConstraint("amount_cents > 0", name="ck_amount_positive"),
    CheckConstraint("transaction_type IN ('income', 'expense')", name="ck_type"),
)


def normalize_url(url):
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def init_app(app):
    url = app.config.get("DATABASE_URL")
    if not url:
        os.makedirs(app.instance_path, exist_ok=True)
        url = "sqlite:///" + os.path.join(app.instance_path, "expenses.db")
    app.extensions["engine"] = create_engine(normalize_url(url), pool_pre_ping=True)
    metadata.create_all(app.extensions["engine"])
    app.teardown_appcontext(_close_connection)


def get_conn():
    if "db_conn" not in g:
        g.db_conn = current_app.extensions["engine"].connect()
    return g.db_conn


def _close_connection(exc):
    conn = g.pop("db_conn", None)
    if conn is not None:
        if exc is None:
            conn.commit()
        conn.close()


def _filters(filter_type=None, filter_category=None):
    conditions = []
    if filter_type:
        conditions.append(transactions.c.transaction_type == filter_type)
    if filter_category:
        conditions.append(transactions.c.category == filter_category)
    return and_(True, *conditions)


def list_transactions(filter_type=None, filter_category=None):
    query = (
        select(transactions)
        .where(_filters(filter_type, filter_category))
        .order_by(transactions.c.transaction_date.desc(), transactions.c.id.desc())
    )
    return get_conn().execute(query).mappings().all()


def totals(filter_type=None, filter_category=None):
    amount = transactions.c.amount_cents
    kind = transactions.c.transaction_type
    query = select(
        func.coalesce(func.sum(case((kind == "income", amount), else_=0)), 0).label("income"),
        func.coalesce(func.sum(case((kind == "expense", amount), else_=0)), 0).label("expense"),
    ).where(_filters(filter_type, filter_category))
    row = get_conn().execute(query).mappings().one()
    return {"income": int(row["income"]), "expense": int(row["expense"])}


def categories():
    query = select(transactions.c.category).distinct().order_by(transactions.c.category)
    return [row[0] for row in get_conn().execute(query)]


def get_transaction(transaction_id):
    query = select(transactions).where(transactions.c.id == transaction_id)
    return get_conn().execute(query).mappings().first()


def add_transaction(values):
    get_conn().execute(transactions.insert().values(**values))


def update_transaction(transaction_id, values):
    get_conn().execute(
        transactions.update().where(transactions.c.id == transaction_id).values(**values)
    )


def delete_transaction(transaction_id):
    get_conn().execute(transactions.delete().where(transactions.c.id == transaction_id))


def today():
    return date.today()
