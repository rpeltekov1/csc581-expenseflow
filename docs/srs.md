# ExpenseFlow: Software Requirements Specification (as built)

Feeds Section 2 of the final report. Each requirement names the tests that verify it; `docs/verification.md` records the results.

## Purpose, users and scope

ExpenseFlow is a web application in which an individual records personal income and expenses, sees their balance, and reviews where their money went by month and by category. Its users are individuals managing their own money; each account is private to its owner. Budgets, recurring transactions, multiple currencies, bank imports and shared household accounts are out of scope.

The project replaced the group's earlier topic, a change Prof. Ahmadnia knows about. The report template asks Section 2.3 to note how the final system differs from the original requirements, so one sentence there suffices.

## Functional requirements

| ID | The system shall | Priority | Verified by |
| --- | --- | --- | --- |
| FR-01 | let a visitor create an account with an email address and a password of at least 8 characters | Essential | `test_register_login_logout`, `test_password_rules`, `test_bad_credentials_and_duplicate_email` |
| FR-02 | let a user log in and log out, and send anyone not logged in to the login page | Essential | `test_register_login_logout`, `test_dashboard_requires_login` |
| FR-03 | let a user record a transaction with amount, type (income or expense), category, optional description and date | Essential | `test_add_transaction_updates_totals` |
| FR-04 | reject a transaction whose amount is not positive, whose type is unknown, whose date is not a valid date, or whose fields are empty or too long, and say why | Essential | `test_rejects_non_positive_amount`, `test_rejects_bad_type_and_date`, `test_rejects_oversized_input`, `test_edit_shows_validation_error` |
| FR-05 | list the user's transactions newest first | Essential | `test_filter_by_type_and_category` |
| FR-06 | filter the list by type and by category | Essential | `test_filter_by_type_and_category` |
| FR-07 | show total income, total expenses and balance for the current filter | Essential | `test_add_transaction_updates_totals`, `test_empty_dashboard` |
| FR-08 | let a user edit and delete their own transactions | Essential | `test_edit_transaction`, `test_delete_transaction`, `test_missing_transaction_redirects_home` |
| FR-09 | report income, expenses and net per month | Desirable | `test_monthly_summary_and_categories`, `test_empty_reports` |
| FR-10 | chart spending by category, largest first | Desirable | `test_monthly_summary_and_categories` |
| FR-11 | export the user's transactions as CSV | Desirable | `test_csv_export` |
| FR-12 | let a user save, change and delete their own language-model provider (Anthropic or OpenAI), model and API key, showing only the key's last four characters | Desirable | `test_key_is_stored_encrypted`, `test_bad_settings_are_refused`, `test_delete_key_removes_the_row` |
| FR-13 | let a user ask a question about their spending and preview the exact data that will be sent before sending it | Desirable | `test_no_key_shows_labelled_sample_answer`, `test_default_payload_has_aggregates_only` |
| FR-14 | send the question and data to the chosen provider with the user's key and show the answer with the model that answered | Desirable | `test_success_path_shows_answer_and_model`, `test_real_anthropic_sdk_call_shape_and_refusal`, `test_real_openai_sdk_call_shape` |
| FR-15 | show a labelled cached sample answer, with the reason, when no key is saved or the provider fails, times out or declines | Desirable | `test_no_key_shows_labelled_sample_answer`, `test_provider_failure_falls_back_to_sample`, `test_sample_answer_is_month_agnostic` |

## Non-functional requirements

| ID | Requirement | Measure | Verified by |
| --- | --- | --- | --- |
| NFR-01 Security | A user can read and change only their own transactions. | Another user's record is invisible and edits or deletes of it have no effect. | `test_users_cannot_see_or_change_each_others_data`, `test_reports_require_login` |
| NFR-02 Security | Passwords are never stored in plain text. | Stored value is a salted scrypt hash. | `test_password_is_hashed` |
| NFR-03 Security | Every state-changing form is protected against cross-site request forgery. | A POST without a valid token is refused with 400. | `test_csrf_enforced` |
| NFR-04 Security | Login never redirects to another site, and CSV cells cannot run spreadsheet formulas. | `next=https://...` lands on `/`; cells starting with `=` are prefixed. | `test_open_redirect_blocked`, `test_csv_export` |
| NFR-05 Correctness | Money totals are exact to the cent. | 0.10 + 0.20 totals 0.30. | `test_no_floating_point_drift`, `test_parse_amount_to_cents` |
| NFR-06 Portability | The same code runs on SQLite locally and PostgreSQL in production. | Full suite passes on both in CI. | CI workflow, `test_render_database_url_uses_psycopg` |
| NFR-07 Availability | The deployment reports its health, including the database. | `/healthz` returns 200 with `{"status": "ok"}`. | `test_healthz` |
| NFR-08 Maintainability | Every change is tested automatically before merge. | GitHub Actions runs the suite on every push and pull request. | CI workflow |
| NFR-09 Usability | Core tasks need no instructions: adding a transaction is one form on the dashboard, and errors are shown in words beside the form. | Demo walkthrough, Section 5.4 of the report. | Manual |
| NFR-10 Security | A user's language-model API key is stored encrypted, scoped to its owner, and never displayed, logged or sent anywhere but the provider it was saved for. | Stored value is Fernet ciphertext; no page, flash message or payload contains the key; another user cannot see or delete it; a changed `SECRET_KEY` makes it unreadable and asks for re-entry; changing provider requires that provider's key; the shared demo account never stores or uses a key, and a reseed removes any left on it. | `test_key_is_stored_encrypted`, `test_key_never_appears_in_any_page`, `test_users_cannot_see_or_delete_each_others_settings`, `test_rotated_secret_makes_saved_key_unreadable`, `test_csrf_enforced_on_key_save`, `test_changing_provider_needs_that_providers_key`, `test_shared_demo_account_never_stores_or_uses_a_key` |
| NFR-11 Privacy | Only the data needed to answer leaves the application. | By default the payload holds 12 months of aggregates and no individual transactions; rows are opt-in (off by default) and capped at 500; digit runs of 4+ are masked in descriptions, categories, merchants and account names; no email, user id or row id. | `test_default_payload_has_aggregates_only`, `test_opt_in_rows_are_masked_capped_and_limited_to_twelve_months`, `test_category_and_leading_digit_merchants_are_masked`, `test_include_rows_checkbox_is_off_by_default` |
| NFR-12 Availability | A provider failure never breaks the page, and no call outlives the web worker. | 20 s SDK timeout, no retries and a 20 s deadline on the whole call (gunicorn kills workers at 30 s); failures, including malformed replies, render the sample answer with status 200. | `test_provider_failure_falls_back_to_sample`, `test_real_clients_use_one_short_attempt`, `test_whole_call_has_a_hard_deadline`, `test_malformed_provider_reply_falls_back_not_500` |

## Constraints, assumptions and dependencies

Python 3.12, Flask 3.1, SQLAlchemy Core 2.0, Flask-WTF, gunicorn, `cryptography`, and the official `anthropic` and `openai` SDKs for the optional Analysis page (each user brings their own key); Bootstrap 5.3 and Chart.js 4.4 from the jsDelivr CDN; PostgreSQL 16 on Render's free plan, whose database expires 30 days after creation and whose web service sleeps after 15 idle minutes. Amounts are US dollars. Email addresses are not verified and there is no password reset.
