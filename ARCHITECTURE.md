# Architecture

## Runtime and persistence

```mermaid
flowchart TD
    Dataset[CSV and JSON financial source files] --> Ingest[SHA-256 idempotent staging]
    Ingest --> SQL[(PostgreSQL / SQLite)]
    Schedule[FastAPI startup loop / Celery Beat] --> API[FastAPI API]
    API --> Registry[Company + period records]
    API --> Templates[Persisted close task templates]
    Templates --> DAG[Dependency-aware task executor]
    Registry --> DAG
    SQL --> Agents[Ten Agno finance agents + deterministic controls]
    DAG --> Agents
    Agents --> Findings[Findings and exceptions]
    DAG --> Attempts[Task attempts and audit records]
    Controls[Deterministic close controls] --> DAG
    Journals[Validated append-only journal API] --> SQL
    Findings --> Exceptions[Close exceptions]
    Exceptions --> Gates[Company close controls]
    Attempts --> Gates
    Exceptions --> Escalation[Human exception review]
    Gates --> Portfolio[Automated portfolio close gate]
    Portfolio --> Consolidation[Portfolio consolidation]
    Consolidation --> Reports[Existing reports / exports / email]
    SQL --> UI[Polling dashboard with company drill-down]
    Redis[(Optional workflow-state snapshot)] -.-> API
    Celery[Celery worker and Beat] --> API
```

The existing application stack remains: FastAPI, SQLAlchemy, SQLite/PostgreSQL, optional Redis, Celery scheduling, ten Agno agents, and a static polling UI. Company/period tasks, approvals, exceptions, journal controls, and audit history are stored in SQL. Redis remains an optional snapshot store; it is not the task source of truth.

## Configurable task DAG

`close_task_templates` holds the default company task graph. It is validated at load/update time for missing nodes and cycles. Each company-period receives its own `close_tasks` rows and dependency references. Pending task rows adopt Administrator-approved template changes; completed history is not rewritten.

```mermaid
flowchart TD
    TB[Trial balance import]
    TB --> VAR[Variance analysis]
    TB --> BANK[Bank reconciliation]
    TB --> AR[AR reconciliation]
    TB --> AP[AP reconciliation]
    TB --> IC[Intercompany reconciliation]
    TB --> ACC[Accruals and adjustments]
    TB --> REV[Revenue recognition]
    TB --> EXP[Expense categorization]
    ACC --> JV[Journal validation]
    BANK --> FS[Financial statement preparation]
    AR --> FS
    AP --> FS
    JV --> FS
    VAR --> FS
    REV --> FS
    EXP --> FS
    FS --> REVIEW[Automated close controls]
    IC --> REVIEW
    ACC --> REVIEW
    REVIEW --> CLOSE[Auto-close if material exceptions are clear]
    CLOSE --> GROUP[Automated portfolio close gate]
    GROUP --> CONS[Portfolio consolidation]
```

An eligible task requires every dependency to be `complete` or `complete_with_exceptions`. Evaluation tasks may finish with exceptions so downstream review/report preparation can proceed; these exceptions do not imply that the balance was reconciled. Company close automatically completes only when all material exceptions are resolved or formally waived. Unresolved material exceptions are escalated and block close; they are never auto-waived. Portfolio consolidation runs after all eight company periods close and group reporting controls pass. Missing period data, incomplete close gates, missing group reporting rates, and task errors are surfaced as blocked/failed states rather than successful fallbacks.

The current executor is sequential within the FastAPI process. It retries runtime failures up to three times, stores attempt details, and uses a process-local close lock plus conditional task state updates to avoid duplicate execution within the service. Celery schedules API work; it does not distribute each finance task across workers.

## Existing agents and deterministic controls

- The fixed registry contains the ten required agents: Orchestrator, Trial Balance Validator, Variance Analysis, Accrual Verification, Intercompany Elimination, Revenue Recognition, Expense Categorization, Cash Flow Reconciliation, Consolidation, and Reporting & Communication.
- DAG task events are not inserted into the agent registry. This keeps workflow task names from appearing as extra agents in the dashboard, including after loading an older Redis snapshot.
- Company-scoped invocations use the task DAG to activate relevant agents. Consolidation and final reporting remain gated until all eight company closes are eligible; an idle status while a prerequisite is blocked is intentional.
- Company-scoped invocations accept a company and accounting period; results/finding writes are scoped to that entity.
- AR/AP tasks explicitly report missing subledger evidence because the supplied dataset contains no receivables/payables transaction ledgers.
- Intercompany task checks provided postings when a recognized two-sided schema exists. Current directional transaction-only input is reported as unmatched evidence; no elimination journal is manufactured.
- Journal validation and explicit-rate currency conversion are deterministic Decimal operations. With an initialized Agno/Claude client and `ANTHROPIC_API_KEY`, all ten agents request advisory commentary; without it they visibly run in deterministic fallback mode. Claude output never changes accounting values, exceptions, journals, or close status.

## API and dashboard

Existing status, findings, trial balance, consolidated statement, export, ingestion and email APIs remain available. Additive routes expose portfolio/company-period status, task templates, attempts, exceptions, audit history, accounting config, journal create/reversal, approvals and retry. `/docs` exposes request/response shapes.

The dashboard polls current status and shows portfolio completion, company progress, pending/failed tasks, open exceptions, approvals and consolidation readiness. Company drill-down loads task dependencies/attempts, findings evidence, approvals, exception resolution, audit history and financial data. Dynamic text is HTML-escaped before rendering.

## Exception escalation and security boundary

Routine company and Group CFO approvals are not required. Automated task gates close clean periods and advance consolidation. Material exception resolution/waiver remains an explicit human escalation and requires a recorded explanation. Legacy approval endpoints are deprecated and return `409`; historical approval records are retained but do not gate the automatic workflow.

This repository still has no authentication provider. Exception-resolution role fields are client-supplied and do not prove actor identity. Real production authorization and authenticated audit attribution remain future security work.

## Data limits

- Source CSV/JSON remains raw staged content, not a normalized accounting subledger.
- AR/AP transaction reconciliation cannot complete without source subledgers.
- Counterparty intercompany postings are absent; no elimination is posted.
- The sample is USD. Cross-currency group consolidation requires configured rates.
- Indirect cash flow is not computed without opening working-capital data.
