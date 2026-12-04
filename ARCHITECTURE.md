# Architecture

## Runtime flow

```mermaid
flowchart TD
    Files[CSV and JSON sample data] --> Stage[Idempotent SHA-256 ingestion]
    Stage --> SQL[(PostgreSQL in Docker / SQLite locally)]
    Schedule[Startup loop / Celery Beat] --> API[FastAPI]
    API --> Orchestrator[Close orchestrator]
    SQL --> Agents[Agents read staged source records]
    Orchestrator --> Parallel[Parallel checks]
    Parallel --> TB[Trial balance]
    Parallel --> Variance[Revenue variance]
    Parallel --> Cash[Bank-to-GL cash]
    TB --> Sequential[Sequential checks]
    Variance --> Sequential
    Cash --> Sequential
    Sequential --> Expense[Expense classification]
    Expense --> Accrual[Accrual review]
    Accrual --> Revenue[Revenue contract review]
    Revenue --> IC[Intercompany exposure review]
    IC --> Consolidation[Consolidation]
    Consolidation --> Reporting[Reporting and email summary]
    Agents --> SQL
    Reporting --> UI[Polling dashboard and exports]
    Redis[(Optional Redis state snapshot)] -. shared workflow snapshot .-> API
    Celery[Celery worker and Beat] --> API
```

The API stages CSV/JSON inputs from `assignment1_data/` into the `source_files` table using relative paths and SHA-256 hashes. Agents read these staged records, and SQLAlchemy persists findings and close status. This is raw-file staging rather than normalized accounting tables.

## Agent workflow

1. The orchestrator starts the close.
2. Trial-balance, revenue-variance, and bank-to-GL cash checks run concurrently.
3. Expense classification, accrual review, and revenue-contract review run sequentially.
4. Intercompany transactions are analyzed for unmatched exposure. Elimination journals are withheld until counterparty ledger records can substantiate a match.
5. Consolidation aggregates the available trial balances and reports balance checks. It shows intercompany elimination as pending and marks cash flow as unavailable without opening balances.
6. Reporting updates the UI/API state and prepares an executive email. Email delivery uses test mode unless a provider key is configured.

## Components and boundaries

- **FastAPI**: health, ingestion, close, findings, consolidated view, exports, email, and dashboard endpoints.
- **Agno / Claude**: optional language-model commentary around deterministic checks; financial calculations remain in Python.
- **SQLAlchemy**: finding, close-status, and raw source-file persistence.
- **PostgreSQL / SQLite**: configured database backends for Docker and local execution respectively.
- **Redis**: optional shared workflow-state snapshot. Agent execution and handoffs are not distributed across workers.
- **Celery**: periodic refresh, close, and email-summary API triggers. The API also runs its own startup/periodic loop.
- **Static UI**: polls the API and shows current agent/close status and findings.

## Autonomous behavior

The application starts a close after startup and repeats at `CLOSE_LOOP_SECONDS` (300 seconds by default). Celery Beat additionally schedules a five-minute dataset refresh, hourly close triggers during days 1-7, and a daily 9 AM UTC summary. When refreshed source files change, the API schedules a close. An in-process lock prevents overlapping close cycles within one API process.

## Accounting limitations

- Source files are staged, not normalized into ledger, journal, or transaction tables.
- Intercompany exposure is reported, but eliminations are not posted without counterparty-ledger matching.
- Consolidated cash flow is not computed because opening working-capital balances are missing.
- This is a demonstration close workflow, not an accounting system of record or a substitute for review and approval controls.
