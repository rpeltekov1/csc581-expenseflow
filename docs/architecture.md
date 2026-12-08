# ExpenseFlow: architecture and design

Feeds Sections 3 and 4 of the final report. Diagrams are Mermaid, which GitHub renders in place.

## Style

A layered Model-View-Controller web application: Flask blueprints are the controllers, Jinja templates the views, and one data-access module the model over a relational database. Layering keeps SQL out of the controllers, which is what let the same code move from SQLite to PostgreSQL without touching a route. A client-server split with server-rendered pages was chosen over a single-page app with an API because the feature set is form-driven and the team knows Flask; the trade-off is a full page load per action.

## Components

```mermaid
flowchart LR
    Browser["Browser<br/>Bootstrap, Chart.js"]
    subgraph Render["Render (free plan)"]
        subgraph Web["Web service: gunicorn app:app"]
            Factory["create_app<br/>config, CSRF, ProxyFix"]
            Auth["auth blueprint<br/>register, login, logout"]
            Tx["transactions blueprint<br/>dashboard, add, edit, delete"]
            Rep["reports blueprint<br/>summary, CSV"]
            Ana["analysis blueprint<br/>key settings, preview, run"]
            LLM["llm<br/>provider calls, key encryption"]
            Money["money<br/>cents parse/format"]
            DB["db<br/>SQLAlchemy Core"]
            Views["Jinja templates"]
        end
        PG[("PostgreSQL 16")]
    end
    Prov["Anthropic or OpenAI API<br/>(user's own key)"]
    Browser -- "HTTPS, session cookie, CSRF token" --> Factory
    Factory --> Auth & Tx & Rep & Ana
    Auth & Tx & Rep & Ana --> DB
    Ana --> LLM
    LLM -- "HTTPS, 20 s timeout, previewed payload only" --> Prov
    Tx & Rep --> Money
    Auth & Tx & Rep & Ana --> Views
    DB -- "psycopg 3" --> PG
```

| Component | Responsibility | Interfaces | Requirements |
| --- | --- | --- | --- |
| `create_app` | Configuration from environment, CSRF, proxy headers, health check | `DATABASE_URL`, `SECRET_KEY`, `/healthz` | NFR-03, NFR-06, NFR-07 |
| `auth` | Accounts, sessions, login guard | `/register`, `/login`, `/logout` | FR-01, FR-02, NFR-02, NFR-04 |
| `transactions` | Dashboard, validation, CRUD | `/`, `/transactions`, `/transactions/<id>/edit`, `/transactions/<id>/delete` | FR-03 to FR-08 |
| `reports` | Monthly summary, category chart, CSV | `/reports/`, `/reports/export.csv` | FR-09 to FR-11, NFR-04 |
| `analysis` (+ `analysis_data`) | Analysis page: save or delete the user's provider, model and key; build the minimised payload; preview it; send it; fall back to a cached sample answer | `/analysis/`, `/analysis/key`, `/analysis/key/delete`, `/analysis/preview`, `/analysis/run` | FR-12 to FR-15, NFR-11, NFR-12 |
| `llm` | One function per provider (official `anthropic` and `openai` SDKs) returning one normalised result; maps SDK errors to short messages; encrypts keys with Fernet under an HKDF-SHA256 key derived from `SECRET_KEY` | `ask`, `encrypt_key`, `decrypt_key` | FR-14, NFR-10, NFR-12 |
| `money` | Integer-cent arithmetic and display | `parse_amount`, `format_usd` | NFR-05 |
| `db` | Schema and every query, always scoped to the signed-in user | functions taking `user_id` | NFR-01, NFR-06 |

## Data model

```mermaid
erDiagram
    USERS ||--o{ TRANSACTIONS : owns
    USERS ||--o| LLM_SETTINGS : "has at most one"
    USERS {
        int id PK
        string email UK "lower-cased"
        string password_hash "scrypt"
        datetime created_at
    }
    TRANSACTIONS {
        int id PK
        int user_id FK "on delete cascade"
        int amount_cents "> 0"
        string transaction_type "income | expense"
        string category "max 60"
        string description "max 200, optional"
        date transaction_date
    }
    LLM_SETTINGS {
        int user_id PK,FK "on delete cascade"
        string provider "anthropic | openai"
        string model "max 80"
        text key_encrypted "Fernet token"
        string key_last4 "shown to the user"
        datetime updated_at
    }
```

Amounts are integer cents because floating-point dollars drift (0.1 + 0.2 is not 0.3 in binary floating point). Check constraints repeat the controller's validation in the database, so a bug in one layer cannot store a negative amount or an unknown type.

## Core workflow: adding a transaction

```mermaid
sequenceDiagram
    actor U as User
    participant B as Browser
    participant T as transactions blueprint
    participant D as db
    participant P as PostgreSQL
    U->>B: fills amount, type, category, date
    B->>T: POST /transactions (session cookie, CSRF token)
    T->>T: CSRF check, login guard, read_form validates
    alt invalid
        T-->>B: 302 to / with error flashed
    else valid
        T->>D: add_transaction(user_id, values)
        D->>P: INSERT ... (amount_cents, user_id, ...)
        T-->>B: 302 to /
    end
    B->>T: GET /
    T->>D: totals, list, categories for user_id
    D->>P: SELECT ... WHERE user_id = :id
    T-->>B: dashboard with new balance
```

## Significant decisions

| Decision | Alternatives | Rationale |
| --- | --- | --- |
| PostgreSQL in production, SQLite locally | SQLite everywhere | Render's free disk is wiped on every deploy and restart, so SQLite would lose all data. |
| SQLAlchemy Core, no ORM | Raw `sqlite3`; SQLAlchemy ORM | One query layer for both databases with less machinery than an ORM for two tables. |
| Server sessions with scrypt hashes and CSRF tokens | JWT; no accounts | A public URL with one shared ledger lets anyone read and delete everything. |
| Integer cents | `REAL` dollars; `NUMERIC` | Exact sums on both databases with plain integers. |
| Render Blueprint (`render.yaml`) | Manual dashboard setup | Infrastructure is versioned and reproducible from the repository. |
| Demo account reset on start | Manual seeding | The presentation always starts from known data. |
| Each user brings their own model key, stored encrypted | One server key for everyone; keys kept only in the browser session | A shared key would bill every visitor's questions to the team; the session cookie is signed but readable, so a key there would be exposed. Fernet under a key derived from `SECRET_KEY` needs no extra secret; the cost is that rotating `SECRET_KEY` means users re-enter their keys. |
| Aggregates by default, rows opt-in and masked, preview before send | Send every transaction | Data minimisation: most questions need only monthly and category totals, and the user sees exactly what leaves the app. |
| 20 s timeout, no retries, 20 s deadline on the whole call, cached sample answer on failure | SDK defaults (10 min, 2 retries) | gunicorn kills a sync worker after 30 s; a failed call must still give the demo a useful page. |

## Screenshots

![Dashboard](screenshots/dashboard.png)

![Reports](screenshots/reports.png)
