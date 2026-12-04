# Database schema

The application uses SQLAlchemy with PostgreSQL in Docker and SQLite for local development. Tables are created from the application models at startup.

## `findings`

| Column | Type | Purpose |
|---|---|---|
| id | Integer, primary key | Finding identifier |
| agent_name | String(80) | Producing agent |
| company_id | String(80), nullable | Related portfolio company |
| severity | String(20) | Finding severity |
| category | String(80) | Accounting/control category |
| title | String(200) | Short finding title |
| details | Text | Explanation and evidence |
| amount | Float, nullable | Related amount in USD |
| created_at | DateTime | Detection timestamp |

## `close_status`

| Column | Type | Purpose |
|---|---|---|
| company_id | String(80), primary key | Portfolio company identifier |
| company_name | String(160) | Display name |
| status | String(40) | Close lifecycle status |
| progress | Integer | Workflow percentage |
| updated_at | DateTime | Last update |

## `source_files`

| Column | Type | Purpose |
|---|---|---|
| id | Integer, primary key | Staged file identifier |
| relative_path | String(500), unique | Path relative to `assignment1_data/` |
| file_type | String(10) | `.csv` or `.json` |
| sha256 | String(64) | Content digest for change detection |
| content | Text | Raw UTF-8 file contents |
| loaded_at | DateTime | Last insert or changed-content refresh |

At startup, `seed_source_files()` stages the input files. Re-running ingestion skips unchanged hashes and updates changed files. Agents read the stored contents through CSV/JSON helpers. This provides database-backed raw-file staging, but it is not a normalized financial schema: trial balances, journal lines, contracts, bank transactions, and intercompany transactions are not separate relational records.

## Workflow state and external stores

- Findings and close status are persisted in SQL.
- Redis, when configured and reachable, stores a serialized workflow-state snapshot with a one-day expiry. The workflow falls back to in-process state when Redis is unavailable; this is not a durable event log or distributed agent handoff.
- Celery uses Redis as its broker/backend and calls the API for scheduled work.
- No elimination journal is persisted or posted: counterparty-ledger evidence is absent from the sample data.

## Data integrity notes

- Financial calculations use Decimal totals for trial-balance checks and consolidated sums where implemented.
- Sample trial balances and budgets allocate revenue once across revenue GL accounts.
- Consolidated reporting identifies intercompany eliminations as pending and marks cash flow not computed without opening balances.
- SQLite in-memory storage is used by the unit tests; the PostgreSQL/Redis multi-container stack is not asserted as integration-tested by those tests.
