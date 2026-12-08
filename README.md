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

Each start resets `demo@expenseflow.app` to three months of sample data and removes any API key saved on it; other accounts are untouched. The "Try the demo" button on the login page signs straight into it; `DEMO_PASSWORD`, when set, also lets it log in by email. Locally: `flask --app app seed-demo`. The free database expires 30 days after creation, and the free service sleeps after 15 idle minutes, so open the site a minute before a demo.

## Structure

| Path | Layer |
| --- | --- |
| `app.py` | Entry point for `python app.py` and `gunicorn app:app` |
| `expenseflow/__init__.py` | Application factory: configuration, database, blueprints |
| `expenseflow/reports.py` | Controller: monthly summary, spending by category (Chart.js), CSV export |
| `expenseflow/importer.py`, `expenseflow/statements.py` | Controller and parser: bank and card statement import (CSV, OFX, QFX), merchant rules |
| `expenseflow/analysis.py`, `expenseflow/analysis_data.py` | Controller and payload builder: Analysis page (bring-your-own-key spending questions), data minimisation, cached sample answer |
| `expenseflow/llm.py` | Anthropic and OpenAI calls with one normalised result, error mapping, API-key encryption |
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

API keys saved on the Analysis page are encrypted with Fernet (from the `cryptography` package) under a key derived from `SECRET_KEY` with HKDF-SHA256 (salt `expenseflow-llm-key-v1`). Only the last four characters are ever shown, and keys are never logged or put in a page, flash message or payload. Rotating `SECRET_KEY` therefore makes every saved key unreadable: the Analysis page says so and each user enters their key again. There is no server-wide model key; without a user's own key the page shows a cached sample answer.

## Documentation

`docs/srs.md` lists the functional and non-functional requirements with the tests that verify each; `docs/architecture.md` holds the component, data-model and sequence diagrams and the design decisions; `docs/verification.md` records the latest test run. They feed Sections 2 to 5 of the final report.

## Team and roles

| Member | Role |
| --- | --- |
| Srushti Gajera | Backend: Flask routes, SQLite data model, validation |
| Saina Zardosht | Frontend: templates, styling, dashboard and filters; documentation and remaining work |
| Rostislav Peltekov | Testing (pytest suite and CI, recommended by Saina), configuration, data layer, accounts and Render deployment |

## Features

Accounts with hashed passwords, each user seeing only their own data, and CSRF protection on every form; add, edit and delete income and expense transactions; filter by type and category; totals and balance on the dashboard; server-side validation of amount, type, category and date; a reports page with monthly income, expenses and net, spending by category in Chart.js, and CSV export; and statement import.

Statement import: download transactions from any bank or card website as CSV (a signed Amount column, or Debit and Credit columns) or OFX/QFX, name the account, and upload it on the Import page. Every line is added at once under that account, lines already imported are skipped, and card payments are left out so spending is not counted twice. Each line is filed by the user's merchant rules ("TRADER JOE" goes to Groceries; the longest match wins), then by the statement's own Category column, then by built-in rules for common merchants. A new rule also moves matching Uncategorized transactions. The Import page lists every account side by side, and the dashboard filters by account. `expenseflow/static/sample-statement.csv` is a sample card statement for the demo; the demo account starts with a Checking account and one rule. Live bank linking (for example through Plaid) is future work: it needs API keys, a provider review and real credentials.

Analysis: on the Analysis page a user saves their own Anthropic or OpenAI API key and model, asks a question about their spending (preset: "Where did my money go this month and what should I cut?"), previews the exact JSON that will be sent, and only then sends it. The answer is shown with the provider and the model that actually answered. With no key saved, or when the provider fails, times out or declines, the page shows a cached sample answer built from the same numbers and clearly labelled as not from a model, never an error page. Calls use the official `anthropic` and `openai` SDKs with a 20-second timeout, no retries and a 20-second deadline on the whole call, inside gunicorn's 30-second worker limit. A saved key is only ever sent to the provider it was saved for: switching provider asks for that provider's key. The shared demo account cannot store a key, since every "Try the demo" visitor signs in to it; it still previews the payload and shows the sample answer, and each reset removes any key left on it.

Privacy: by default only aggregates for the last 12 calendar months leave ExpenseFlow: monthly income and spending, spending by category, the top 10 merchants (descriptions cut at the first `#`, `*` or digit) and account names. Individual transactions (date, type, amount, category, account, description; up to 500, newest first) are added only when the user ticks the opt-in box, and every run of 4 or more digits in descriptions, categories and account names is replaced by `#` (categories, merchants and account names are masked the same way in the default aggregates). No email address, user id or transaction id is ever sent. What is sent goes to the chosen provider under the user's own account and is subject to that provider's terms.
