# ExpenseFlow: verification record

Feeds Section 5.3 of the final report. Recorded 2026-12-01 by running `python -m pytest -v` on SQLite and on PostgreSQL 16; GitHub Actions repeats both on every push. Requirement IDs are defined in `srs.md`.

SQLite: 28 passed in 3.64s. PostgreSQL: 28 passed in 5.23s.

| Test | Result |
| --- | --- |
| `test_auth.py::test_dashboard_requires_login` | PASSED |
| `test_auth.py::test_register_login_logout` | PASSED |
| `test_auth.py::test_bad_credentials_and_duplicate_email` | PASSED |
| `test_auth.py::test_password_rules` | PASSED |
| `test_auth.py::test_password_is_hashed` | PASSED |
| `test_auth.py::test_users_cannot_see_or_change_each_others_data` | PASSED |
| `test_auth.py::test_open_redirect_blocked` | PASSED |
| `test_auth.py::test_csrf_enforced` | PASSED |
| `test_deploy.py::test_healthz` | PASSED |
| `test_deploy.py::test_render_database_url_uses_psycopg` | PASSED |
| `test_deploy.py::test_seed_demo_is_idempotent` | PASSED |
| `test_money.py::test_parse_amount_to_cents` | PASSED |
| `test_money.py::test_format_cents` | PASSED |
| `test_money.py::test_no_floating_point_drift` | PASSED |
| `test_reports.py::test_reports_require_login` | PASSED |
| `test_reports.py::test_empty_reports` | PASSED |
| `test_reports.py::test_monthly_summary_and_categories` | PASSED |
| `test_reports.py::test_csv_export` | PASSED |
| `test_transactions.py::test_empty_dashboard` | PASSED |
| `test_transactions.py::test_add_transaction_updates_totals` | PASSED |
| `test_transactions.py::test_rejects_non_positive_amount` | PASSED |
| `test_transactions.py::test_rejects_bad_type_and_date` | PASSED |
| `test_transactions.py::test_filter_by_type_and_category` | PASSED |
| `test_transactions.py::test_edit_transaction` | PASSED |
| `test_transactions.py::test_edit_shows_validation_error` | PASSED |
| `test_transactions.py::test_delete_transaction` | PASSED |
| `test_transactions.py::test_rejects_oversized_input` | PASSED |
| `test_transactions.py::test_missing_transaction_redirects_home` | PASSED |

Manual checks before the demo: the deployed site answers `/healthz`, the demo account logs in, a transaction can be added, edited and deleted, the reports page draws both charts, and the CSV opens in a spreadsheet.
