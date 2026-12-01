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

GitHub Actions runs the same suite on every push and pull request.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | `dev-only-change-me` | Signs session cookies; set a real value in any deployment. |
| `DATABASE_PATH` | `expenses.db` beside `app.py` | SQLite file location. |
| `FLASK_DEBUG` | unset | `1` turns on the debugger for local runs only. |

## Team and roles

| Member | Role |
| --- | --- |
| Srushti Gajera | Backend: Flask routes, SQLite data model, validation |
| Saina Zardosht | Frontend: templates, styling, dashboard and filters; documentation and remaining work |
| Rostislav Peltekov | Testing (pytest suite and CI, recommended by Saina), configuration, data layer, accounts and Render deployment |

## Features

Add, edit and delete income and expense transactions; filter by type and category; totals and balance on the dashboard; server-side validation of amount, type, category and date.
