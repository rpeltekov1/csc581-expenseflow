# ExpenseFlow

A web application for recording and monitoring personal income and expenses (CSC 481/581 group project, Fall 2026).

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python app.py            # FLASK_DEBUG=1 python app.py for the debugger
```

Then open http://127.0.0.1:5000.

## Test

```bash
python -m pytest -q
```

`TEST_DATABASE_URL=postgresql://user:pass@localhost/db python -m pytest -q` runs the same suite on PostgreSQL. GitHub Actions runs it on both databases for every push and pull request.

## Structure

| Path | Layer |
| --- | --- |
| `app.py` | Entry point for `python app.py` and `gunicorn app:app` |
| `expenseflow/__init__.py` | Application factory: configuration, database, blueprints |
| `expenseflow/auth.py` | Controller: register, log in, log out, login guard |
| `expenseflow/transactions.py` | Controller: dashboard, add, edit, delete, validation |
| `expenseflow/db.py` | Data access: schema and queries in SQLAlchemy Core, SQLite or PostgreSQL |
| `expenseflow/money.py` | Amounts as integer cents: parsing and formatting |
| `expenseflow/templates/`, `expenseflow/static/` | Views |
| `tests/` | pytest suite |

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | `dev-only-change-me` | Signs session cookies; set a real value in any deployment. |
| `DATABASE_URL` | SQLite file in `instance/` | Any SQLAlchemy URL; Render's `postgresql://` URL works as given. |
| `SESSION_COOKIE_SECURE` | unset | `1` sends the login cookie over HTTPS only; set on Render. |
| `FLASK_DEBUG` | unset | `1` turns on the debugger for local runs only. |

## Team and roles

| Member | Role |
| --- | --- |
| Srushti Gajera | Backend: Flask routes, SQLite data model, validation |
| Saina Zardosht | Frontend: templates, styling, dashboard and filters; documentation and remaining work |
| Rostislav Peltekov | Testing (pytest suite and CI, recommended by Saina), configuration, data layer, accounts and Render deployment |

## Features

Accounts with hashed passwords, each user seeing only their own data, and CSRF protection on every form; add, edit and delete income and expense transactions; filter by type and category; totals and balance on the dashboard; server-side validation of amount, type, category and date.
