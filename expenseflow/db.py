"""Data access layer: one schema, two engines.

DATABASE_URL selects the store. Unset means a SQLite file in the instance folder for
local runs; Render supplies a postgresql:// URL, which is rewritten to use psycopg 3.
"""
from collections import Counter
from datetime import datetime, timezone
import os

from flask import current_app, g
from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    and_,
    case,
    create_engine,
    UniqueConstraint,
    func,
    inspect,
    select,
)

metadata = MetaData()

users = Table(
    "users",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("email", String(254), nullable=False, unique=True),
    Column("password_hash", String(255), nullable=False),
    Column("created_at", DateTime, nullable=False, server_default=func.now()),
)

transactions = Table(
    "transactions",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("amount_cents", Integer, nullable=False),
    Column("transaction_type", String(7), nullable=False),
    Column("category", String(60), nullable=False),
    Column("description", String(200)),
    Column("transaction_date", Date, nullable=False),
    # Which bank or card the row came from; empty for rows typed in by hand.
    Column("account", String(60)),
    CheckConstraint("amount_cents > 0", name="ck_amount_positive"),
    CheckConstraint("transaction_type IN ('income', 'expense')", name="ck_type"),
)

# Merchant rules: a statement line whose description contains `pattern` is filed under `category`.
rules = Table(
    "rules",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("pattern", String(60), nullable=False),
    Column("category", String(60), nullable=False),
    UniqueConstraint("user_id", "pattern", name="uq_rule_pattern"),
)

# Each user's own language-model provider, model and API key (Fernet-encrypted; see llm.py).
llm_settings = Table(
    "llm_settings",
    metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("provider", String(20), nullable=False),
    Column("model", String(80), nullable=False),
    Column("key_encrypted", Text, nullable=False),
    Column("key_last4", String(4), nullable=False),
    Column("updated_at", DateTime, nullable=False),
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
    _add_missing_columns(app.extensions["engine"])
    app.teardown_appcontext(_close_connection)


def _add_missing_columns(engine):
    """create_all makes new tables but never alters old ones; add columns added since."""
    existing = {c["name"] for c in inspect(engine).get_columns("transactions")}
    if "account" not in existing:
        with engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE transactions ADD COLUMN account VARCHAR(60)")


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


def _filters(user_id, filter_type=None, filter_category=None, filter_account=None):
    conditions = [transactions.c.user_id == user_id]
    if filter_type:
        conditions.append(transactions.c.transaction_type == filter_type)
    if filter_category:
        conditions.append(transactions.c.category == filter_category)
    if filter_account:
        conditions.append(transactions.c.account == filter_account)
    return and_(*conditions)


def list_transactions(user_id, filter_type=None, filter_category=None, filter_account=None):
    query = (
        select(transactions)
        .where(_filters(user_id, filter_type, filter_category, filter_account))
        .order_by(transactions.c.transaction_date.desc(), transactions.c.id.desc())
    )
    return get_conn().execute(query).mappings().all()


def totals(user_id, filter_type=None, filter_category=None, filter_account=None):
    amount = transactions.c.amount_cents
    kind = transactions.c.transaction_type
    query = select(
        func.coalesce(func.sum(case((kind == "income", amount), else_=0)), 0).label("income"),
        func.coalesce(func.sum(case((kind == "expense", amount), else_=0)), 0).label("expense"),
    ).where(_filters(user_id, filter_type, filter_category, filter_account))
    row = get_conn().execute(query).mappings().one()
    return {"income": int(row["income"]), "expense": int(row["expense"])}


def categories(user_id):
    query = (
        select(transactions.c.category)
        .where(transactions.c.user_id == user_id)
        .distinct()
        .order_by(transactions.c.category)
    )
    return [row[0] for row in get_conn().execute(query)]


def get_transaction(user_id, transaction_id):
    query = select(transactions).where(
        transactions.c.id == transaction_id, transactions.c.user_id == user_id
    )
    return get_conn().execute(query).mappings().first()


def add_transaction(user_id, values):
    get_conn().execute(transactions.insert().values(user_id=user_id, **values))


def update_transaction(user_id, transaction_id, values):
    get_conn().execute(
        transactions.update()
        .where(transactions.c.id == transaction_id, transactions.c.user_id == user_id)
        .values(**values)
    )


def delete_transaction(user_id, transaction_id):
    get_conn().execute(
        transactions.delete().where(
            transactions.c.id == transaction_id, transactions.c.user_id == user_id
        )
    )


def get_user_by_email(email):
    return get_conn().execute(select(users).where(users.c.email == email)).mappings().first()


def get_user(user_id):
    return get_conn().execute(select(users).where(users.c.id == user_id)).mappings().first()


def create_user(email, password_hash):
    result = get_conn().execute(users.insert().values(email=email, password_hash=password_hash))
    return result.inserted_primary_key[0]



def monthly_summary(user_id):
    """Income, expense and net per calendar month, newest first."""
    year = func.extract("year", transactions.c.transaction_date)
    month = func.extract("month", transactions.c.transaction_date)
    amount = transactions.c.amount_cents
    kind = transactions.c.transaction_type
    query = (
        select(
            year.label("year"),
            month.label("month"),
            func.sum(case((kind == "income", amount), else_=0)).label("income"),
            func.sum(case((kind == "expense", amount), else_=0)).label("expense"),
        )
        .where(transactions.c.user_id == user_id)
        .group_by(year, month)
        .order_by(year.desc(), month.desc())
    )
    return [
        {
            "month": f"{int(r['year']):04d}-{int(r['month']):02d}",
            "income": int(r["income"]),
            "expense": int(r["expense"]),
            "net": int(r["income"]) - int(r["expense"]),
        }
        for r in get_conn().execute(query).mappings()
    ]


def expense_by_category(user_id):
    """Total spending per category, largest first."""
    total = func.sum(transactions.c.amount_cents).label("total")
    query = (
        select(transactions.c.category, total)
        .where(transactions.c.user_id == user_id, transactions.c.transaction_type == "expense")
        .group_by(transactions.c.category)
        .order_by(total.desc())
    )
    return [{"category": r["category"], "total": int(r["total"])} for r in get_conn().execute(query).mappings()]


def accounts(user_id):
    """Each imported account with its row count, income and spending."""
    amount = transactions.c.amount_cents
    kind = transactions.c.transaction_type
    query = (
        select(
            transactions.c.account,
            func.count().label("count"),
            func.coalesce(func.sum(case((kind == "income", amount), else_=0)), 0).label("income"),
            func.coalesce(func.sum(case((kind == "expense", amount), else_=0)), 0).label("expense"),
        )
        .where(transactions.c.user_id == user_id, transactions.c.account.is_not(None))
        .group_by(transactions.c.account)
        .order_by(transactions.c.account)
    )
    return [
        {"name": r["account"], "count": int(r["count"]), "income": int(r["income"]), "expense": int(r["expense"])}
        for r in get_conn().execute(query).mappings()
    ]


def transaction_keys(user_id):
    """How many rows share each (date, amount, type, description, account), to skip re-imported lines."""
    t = transactions.c
    query = select(t.transaction_date, t.amount_cents, t.transaction_type, t.description, t.account).where(
        t.user_id == user_id
    )
    return Counter(tuple(row) for row in get_conn().execute(query))


def list_rules(user_id):
    query = select(rules).where(rules.c.user_id == user_id).order_by(rules.c.pattern)
    return get_conn().execute(query).mappings().all()


def save_rule(user_id, pattern, category):
    """Add a rule, or change the category of an existing rule with the same pattern."""
    conn = get_conn()
    existing = conn.execute(
        select(rules.c.id).where(rules.c.user_id == user_id, rules.c.pattern == pattern)
    ).first()
    if existing is None:
        conn.execute(rules.insert().values(user_id=user_id, pattern=pattern, category=category))
    else:
        conn.execute(rules.update().where(rules.c.id == existing[0]).values(category=category))


def delete_rule(user_id, rule_id):
    get_conn().execute(rules.delete().where(rules.c.id == rule_id, rules.c.user_id == user_id))


def list_by_category(user_id, category):
    query = select(transactions).where(
        transactions.c.user_id == user_id, transactions.c.category == category
    )
    return get_conn().execute(query).mappings().all()


def set_category(user_id, transaction_ids, category):
    if transaction_ids:
        get_conn().execute(
            transactions.update()
            .where(transactions.c.user_id == user_id, transactions.c.id.in_(transaction_ids))
            .values(category=category)
        )


def _window(user_id, since, until=None):
    conditions = [transactions.c.user_id == user_id, transactions.c.transaction_date >= since]
    if until is not None:
        conditions.append(transactions.c.transaction_date <= until)
    return and_(*conditions)


def monthly_by_category(user_id, since, until=None):
    """Totals per (month, type, category) from `since` (a date computed in Python) to `until`."""
    year = func.extract("year", transactions.c.transaction_date)
    month = func.extract("month", transactions.c.transaction_date)
    t = transactions.c
    query = (
        select(
            year.label("year"),
            month.label("month"),
            t.transaction_type,
            t.category,
            func.sum(t.amount_cents).label("total"),
        )
        .where(_window(user_id, since, until))
        .group_by(year, month, t.transaction_type, t.category)
        .order_by(year, month, t.category)
    )
    return [
        {
            "month": f"{int(r['year']):04d}-{int(r['month']):02d}",
            "type": r["transaction_type"],
            "category": r["category"],
            "total": int(r["total"]),
        }
        for r in get_conn().execute(query).mappings()
    ]


def expense_by_description(user_id, since, until=None):
    """Spending and count per distinct description; merchants are grouped from these in Python."""
    t = transactions.c
    query = (
        select(t.description, func.sum(t.amount_cents).label("total"), func.count().label("count"))
        .where(_window(user_id, since, until), t.transaction_type == "expense", t.description.is_not(None))
        .group_by(t.description)
    )
    return [
        {"description": r["description"], "total": int(r["total"]), "count": int(r["count"])}
        for r in get_conn().execute(query).mappings()
    ]


def account_names_since(user_id, since, until=None):
    """Distinct account names in the window; None stands for rows typed in by hand."""
    query = select(transactions.c.account).where(_window(user_id, since, until)).distinct()
    return [row[0] for row in get_conn().execute(query)]


def rows_since(user_id, since, limit, until=None):
    """Up to `limit` rows in the window, newest first, without ids."""
    t = transactions.c
    query = (
        select(t.transaction_date, t.transaction_type, t.amount_cents, t.category, t.account, t.description)
        .where(_window(user_id, since, until))
        .order_by(t.transaction_date.desc(), t.id.desc())
        .limit(limit)
    )
    return get_conn().execute(query).mappings().all()


def get_llm_settings(user_id):
    return get_conn().execute(select(llm_settings).where(llm_settings.c.user_id == user_id)).mappings().first()


def save_llm_settings(user_id, provider, model, key_encrypted=None, key_last4=None, now=None):
    """Insert or update in one statement; without a new key, only the provider and model change.

    With a key this is an upsert (INSERT ... ON CONFLICT DO UPDATE, which SQLite and
    PostgreSQL both support), so two overlapping first saves cannot both try to insert.
    Without a key the row must already exist, and only it is updated.
    """
    updated_at = now or datetime.now(timezone.utc).replace(tzinfo=None)
    values = {"provider": provider, "model": model, "updated_at": updated_at}
    conn = get_conn()
    if key_encrypted is None:
        conn.execute(llm_settings.update().where(llm_settings.c.user_id == user_id).values(**values))
        return
    values.update(key_encrypted=key_encrypted, key_last4=key_last4)
    if conn.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    statement = insert(llm_settings).values(user_id=user_id, **values)
    conn.execute(statement.on_conflict_do_update(index_elements=[llm_settings.c.user_id], set_=values))


def delete_llm_settings(user_id):
    get_conn().execute(llm_settings.delete().where(llm_settings.c.user_id == user_id))
