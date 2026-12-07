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

## Deploy on Render

`render.yaml` is a Render Blueprint: a free PostgreSQL database and a free Python web service running `gunicorn app:app`, health-checked at `/healthz`.

1. In Render, choose New, then Blueprint, and pick this repository (grant Render's GitHub app access to it if asked).
2. When prompted for `DEMO_PASSWORD`, enter a password for the demo account if you want to log in to it by email, or leave it empty.
3. Apply. Render creates the database, generates `SECRET_KEY`, builds and starts the app.

Each start resets `demo@expenseflow.app` to three months of sample data; other accounts are untouched. The "Try the demo" button on the login page signs straight into it; `DEMO_PASSWORD`, when set, also lets it log in by email. Locally: `flask --app app seed-demo`. The free database expires 30 days after creation, and the free service sleeps after 15 idle minutes, so open the site a minute before a demo.

## Structure

| Path | Layer |
| --- | --- |
| `app.py` | Entry point for `python app.py` and `gunicorn app:app` |
| `expenseflow/__init__.py` | Application factory: configuration, database, blueprints |
| `expenseflow/reports.py` | Controller: monthly summary, spending by category (Chart.js), CSV export |
| `expenseflow/auth.py` | Controller: register, log in, log out, login guard |
| `expenseflow/transactions.py` | Controller: dashboard, add, edit, delete, validation |
| `expenseflow/db.py` | Data access: schema and queries in SQLAlchemy Core, SQLite or PostgreSQL |
| `expenseflow/seed.py` | Demo account and sample data |
| `render.yaml` | Render Blueprint: database, web service, environment |
| `expenseflow/money.py` | Amounts as integer cents: parsing and formatting |
| `expenseflow/templates/`, `expenseflow/static/` | Views |
| `tests/` | pytest suite |

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | `dev-only-change-me` | Signs session cookies; set a real value in any deployment. |
| `DATABASE_URL` | SQLite file in `instance/` | Any SQLAlchemy URL; Render's `postgresql://` URL works as given. |
| `SESSION_COOKIE_SECURE` | unset | `1` sends the login cookie over HTTPS only; set on Render. |
| `DEMO_PASSWORD` | unset | Optional password for the demo account; without it the account is reached only through the button. |
| `DEMO_LOGIN` | `1` | `0` removes the "Try the demo" button and its route. |
| `FLASK_DEBUG` | unset | `1` turns on the debugger for local runs only. |

## Documentation

`docs/srs.md` lists the functional and non-functional requirements with the tests that verify each; `docs/architecture.md` holds the component, data-model and sequence diagrams and the design decisions; `docs/verification.md` records the latest test run. They feed Sections 2 to 5 of the final report.

## Team and roles

| Member | Role |
| --- | --- |
| Srushti Gajera | Backend: Flask routes, SQLite data model, validation |
| Saina Zardosht | Frontend: templates, styling, dashboard and filters; documentation and remaining work |
| Rostislav Peltekov | Testing (pytest suite and CI, recommended by Saina), configuration, data layer, accounts and Render deployment |

## Features

Accounts with hashed passwords, each user seeing only their own data, and CSRF protection on every form; add, edit and delete income and expense transactions; filter by type and category; totals and balance on the dashboard; server-side validation of amount, type, category and date; a reports page with monthly income, expenses and net, spending by category in Chart.js, and CSV export.
