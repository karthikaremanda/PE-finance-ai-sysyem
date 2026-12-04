# Apex Month-End Close Platform

An autonomous month-end close demo for Apex Capital Partners' eight portfolio companies. It uses ten purpose-built Python agents, optional Agno/Claude commentary, FastAPI, SQLAlchemy, Redis/Celery scheduling, PostgreSQL support, and a live polling dashboard.

## Quick start

```bash
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload --port 8000
```

Run these commands from the cloned repository root. Open http://localhost:8000; the app stages the sample data into the configured database and starts a close automatically, without a UI run button. For local setup, SQLite is used by default. Copy `.env.example` to `.env` only if you need to configure optional providers or override defaults; the app does not load `.env` automatically, so export variables in your shell or use Docker Compose.

Docker:

```bash
docker compose up --build
```

Docker Compose starts the API, PostgreSQL, Redis, Celery worker, and Celery Beat. Open http://localhost:8000. Set provider keys in your shell or `.env` before starting Compose if you want Claude commentary or external email delivery.

## What it demonstrates 

- Ten purpose-built agents: orchestrator, trial balance, variance, accrual, intercompany, revenue recognition, expense categorization, cash reconciliation, consolidation, and reporting.
- Autonomous startup close and recurring close loop (300 seconds by default; configurable with `CLOSE_LOOP_SECONDS`).
- Idempotent CSV/JSON staging in SQL, SHA-256 change detection, and a refresh endpoint that schedules a close when source files change.
- Celery schedules for five-minute data refreshes, hourly close triggers during days 1-7, and daily 9 AM UTC email summaries.
- Live agent event feed and 8-company close status.
- Trial balance drill-down and the latest findings list, with an untruncated total count.
- CSV, Excel, and PDF exports at `/api/export/findings.csv`, `/api/export/findings.xlsx`, and `/api/export/findings.pdf`.
- Jinja-rendered email summary at `/api/emails/latest`, with test mode by default and optional Resend/SendGrid delivery.
- SQLite local fallback and PostgreSQL/Docker primary configuration.

Set `ANTHROPIC_API_KEY` to enable Claude commentary through Agno where configured. Set `RESEND_API_KEY` or `SENDGRID_API_KEY`, `EMAIL_FROM`, and `EMAIL_RECIPIENTS` to enable provider delivery; otherwise `/api/emails/send` reports test mode and sends nothing. Deterministic accounting checks do not depend on an LLM key. Do not commit `.env` or provider credentials.

## API

- `GET /api/health`
- `GET /api/status`
- `GET /api/findings?company_id=...` — latest 300 matching findings.
- `GET /api/ingestion` — staged source-file counts and metadata.
- `GET /api/companies/{company_id}/trial-balance`
- `GET /api/consolidated`
- `GET /api/export/findings.csv`, `/api/export/findings.xlsx`, `/api/export/findings.pdf`
- `GET /api/emails/latest`
- `POST /api/ingestion/refresh` — stage changed files and schedule a close when data changes.
- `POST /api/close-cycle` — trigger a close through the API.
- `POST /api/emails/send` — send through a configured provider or return test-mode status.
- Swagger UI: `/docs`

## Architecture

The workflow runs trial-balance validation, variance analysis, and bank-to-GL cash checks in parallel; then expense, accrual, and revenue-contract reviews; then intercompany exposure review, consolidation, and reporting. Agent activity and findings are exposed through the polling dashboard. Redis stores a workflow-state snapshot when available, while agent execution currently remains within the API process. Celery schedules API work; it does not distribute individual agents across workers.

## Database

SQLAlchemy stores findings, close status, and a `source_files` staging table in PostgreSQL (Docker) or SQLite (local). On startup, CSV/JSON inputs are loaded idempotently into this table with a SHA-256 digest; agents read their source records from SQL. This is raw-file staging, not a normalized ledger schema or a production accounting subledger. `GET /api/ingestion` reports staged files, and `POST /api/ingestion/refresh` detects and stages changed files before scheduling a new close cycle.

The sample generator splits company revenue across its revenue GL accounts and budget lines, keeps debit/credit inputs non-negative, and produces balanced trial balances. It includes a $25,000 RetailCo marketing reclassification and a stale TechForge rent accrual to exercise review agents. Intercompany data does not include counterparty ledger matches, so the system reports unmatched exposure and deliberately does not fabricate or post elimination journals. Consolidated cash flow is explicitly marked as not computed because opening working-capital balances are not present.

## Regenerate sample data

```bash
python generate_assignment_data.py --output ./assignment1_data
```

The generated sample dataset is included in `assignment1_data/`; re-running the generator regenerates its files. See `dataset_specifications.md` for data assumptions.

## Written Summary

### Approach

I approached the assignment by building a working, end-to-end month-end close platform around an explicit workflow rather than by making the interface the primary deliverable. The implementation begins with the provided synthetic data model: generated trial balances, annual budgets, prior-period and prior-year balances, bank statements, accrual schedules, revenue contracts, intercompany transactions, and company metadata. The Python data generator remains in the repository, and its CSV/JSON outputs are idempotently staged into SQL at startup. This ensures the demo is driven by sample financial records rather than hard-coded dashboard values.

The backend is a FastAPI application with SQLAlchemy persistence. FastAPI provides health checks, ingestion status, close status, findings, company drill-down, consolidated statements, exports, and email APIs. SQLite is used for local execution, while PostgreSQL is configured for Docker Compose. SQLAlchemy persists findings, close status, and raw source-file contents with SHA-256 hashes. This is database-backed file staging, not a normalized general ledger or production accounting subledger.

The platform defines ten explicit agent responsibilities. The orchestrator starts and monitors the close. Trial balance validation calculates debit and credit totals. Variance analysis compares actual revenue with January budget, December, and prior-year values. Accrual verification calculates amortization and identifies stale schedules. The intercompany agent reports unmatched exposure; it does not create elimination entries without counterparty ledger evidence. Revenue recognition evaluates ratable and milestone contract obligations. Expense categorization flags marketing/advertising coded to COGS. Cash reconciliation compares bank balances with GL cash. Consolidation combines entity results, reports any trial-balance difference, and marks intercompany eliminations pending. Reporting prepares the dashboard and stakeholder summary.

### Architectural decisions

I separated deterministic financial calculations from language-model reasoning. This was important because accounting controls should remain reproducible and explainable even if Claude is unavailable or its API call fails. The Python agents perform the numeric checks, thresholds, balance calculations, and eligibility rules. Agno `Agent` objects wrap Claude for concise management commentary and executive summarization. Claude output supplements the findings but does not replace the underlying calculation. This also gives the system a useful fallback mode.

The orchestration is staged to reflect the assignment: one orchestrator; parallel trial balance, variance, and cash work; sequential expense, accrual, and revenue checks; intercompany exposure review; then consolidation and reporting. Live agent events, workflow state, company progress, and findings are exposed through a polling API. The UI refreshes every three seconds, so users can see the agents progress without pressing a run button. A run button is therefore intentionally absent.

Redis stores a shared workflow-state snapshot when available; the current local workflow still uses in-process agent execution rather than Redis-backed agent handoffs. Celery beat schedules a five-minute dataset refresh, hourly close triggers during the first week, and a daily 9 AM summary task. The application also has an independent startup loop as a no-container autonomous fallback. These schedules are implemented, but a full multi-container production run has not been claimed as verified.

The interface is deliberately minimal. It shows the ten agents, eight company statuses, live event history, the latest 100 findings, the total number of recorded findings, a trial-balance drill-down, consolidated P&L and balance-sheet proxies, and export links. The backend, accounting logic, and autonomous behavior receive substantially more implementation effort than visual polish, matching the assignment's grading priorities.

### Challenges and solutions

The largest challenge was matching a realistic dataset to deterministic control rules without overclaiming accounting completeness. The generator now keeps debit and credit columns non-negative while using retained earnings as a balancing figure; a production general ledger still needs deeper opening-balance controls. Intercompany transactions are directional operational records without matched counterpart-ledger postings. The system reports this exposure and withholds elimination journals rather than assuming that each transaction is a confirmed missing entry.

A second challenge was provider variability. Agno, Anthropic, Redis, and external email delivery may require credentials or services that are unavailable in a local demo. Deterministic checks remain usable without Claude credentials; Redis state snapshots are optional and fall back to process memory; SQLite supports local use; and email uses test mode when no provider key is configured. Celery tasks retry transient server and network errors. This lets the demo remain observable without committing secrets or requiring external services.

Encoding and browser compatibility also required attention. Earlier text separators could appear as `Â` in browser output when Unicode text was mixed with mismatched encoding. The interface now uses ASCII-safe separators and sets explicit UTF-8 handling at the HTML and rendering boundaries.

### Future improvements

With additional time, I would replace the current intercompany approximation with full debit/credit elimination journal generation, posting controls, and approval gates. I would add a more complete chart-of-accounts mapping, three-statement indirect cash-flow construction, supporting-document ingestion for accruals, and opening-balance and retained-earnings validations. I would strengthen Redis as the system of coordination, using durable event streams or pub/sub handoffs instead of the in-memory fallback.

I would also make LLM reasoning more consistently grounded by passing validated structured records and findings into each applicable prompt. Structured output schemas, confidence scores, source citations, and human-review queues would reduce ambiguity. I would test real SendGrid or Resend delivery with configured credentials and stakeholder-specific recipients. Finally, I would add audit-trail exports, integration tests using a PostgreSQL/Redis test stack, and a 5–8 minute recorded walkthrough of the autonomous workflow.

## Known limitations

- Live Anthropic usage is optional and requires credentials.
- Redis is provisioned in Docker Compose and stores a workflow-state snapshot when connected; agent execution and handoffs are not distributed across workers.
- Source records are staged as raw CSV/JSON text in SQL; normalized accounting tables and a full ledger model are not implemented.
- Intercompany elimination journals are withheld pending counterparty-ledger matching, and the indirect cash-flow statement is not computed.
- External email delivery requires `RESEND_API_KEY` or `SENDGRID_API_KEY`; test mode is deliberately used when neither credential exists.
- Celery beat and worker services are included in Docker Compose. The local process loop also runs the close autonomously for zero-container demos.

## Future improvements

- Predictive close timeline and capacity forecasting.
- CFO natural-language queries over findings and trial balances.
- Auto-generated, approval-gated journal entries.
- Signed audit-trail export and board presentation generation.
