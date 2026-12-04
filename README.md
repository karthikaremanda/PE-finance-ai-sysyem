# Apex Month-End Close Platform

An autonomous month-end close system for Apex Capital Partners' eight portfolio companies. It uses Agno agents with Claude-ready model configuration, FastAPI, SQLAlchemy, Redis/Docker infrastructure, and a live polling dashboard.

## Quick start

```bash
cd Assignment
python -m pip install -r requirements.txt
copy .env.example .env
python -m uvicorn app:app --reload --port 8000
```

Open http://localhost:8000. The system starts a close automatically; no run button is used.

Docker:

```bash
copy .env.example .env
docker compose up --build
```

Open http://localhost:8000. Docker services include API, PostgreSQL, and Redis.

## What it demonstrates 

- Ten purpose-built agents: orchestrator, trial balance, variance, accrual, intercompany, revenue recognition, expense categorization, cash reconciliation, consolidation, and reporting.
- Autonomous 5-minute close loop (configurable with `CLOSE_LOOP_SECONDS`) plus startup execution.
- Live agent event feed and 8-company close status.
- Trial balance drill-down and the latest findings list, with an untruncated total count.
- CSV, Excel, and PDF exports at `/api/export/findings.csv`, `/api/export/findings.xlsx`, and `/api/export/findings.pdf`.
- Professional Jinja-compatible email summary payload at `/api/emails/latest`.
- SQLite local fallback and PostgreSQL/Docker primary configuration.

Set `ANTHROPIC_API_KEY` to enable real Claude reasoning through Agno. Set `RESEND_API_KEY` or `SENDGRID_API_KEY` plus `EMAIL_RECIPIENTS` to deliver real email; otherwise `/api/emails/send` remains in safe test mode. Without a key, deterministic accounting checks remain fully functional and the platform clearly reports deterministic fallback findings.

## API

- `GET /api/health`
- `GET /api/status`
- `GET /api/findings?company_id=...`
- `GET /api/companies/{company_id}/trial-balance`
- `GET /api/export/findings`
- `GET /api/emails/latest`
- Swagger UI: `/docs`

## Architecture

```text
Scheduled/startup loop
        |
        v
Orchestrator -> Parallel validation -> Sequential specialist checks
                    |                     |  Accrual Verification
                    |                     |  Revenue Recognition
                    |                     |  Expense Categorization
                    |                     |  Intercompany Elimination
                    v                     v
              Consolidation Agent -> Reporting & Communication
                                      |
                         SQLite/PostgreSQL + live API/UI
```

Agent coordination is implemented with an explicit workflow state machine, shared in-process memory, event feed, retry-safe status updates, and Agno `Agent` wrappers for Claude. The 10-agent orchestration is staged in parallel and sequential groups according to the assignment.

## Database

SQLAlchemy stores findings, close status, and a `source_files` staging table in PostgreSQL (Docker) or SQLite (local). On startup, CSV/JSON inputs are loaded idempotently into this table with a SHA-256 digest; agents read their source records from SQL. This is raw-file staging, not a normalized ledger schema or a production accounting subledger. `GET /api/ingestion` reports staged files, and `POST /api/ingestion/refresh` detects and stages changed files before scheduling a new close cycle.

The sample generator splits company revenue across its revenue GL accounts and budget lines, keeps debit/credit inputs non-negative, and produces balanced trial balances. It includes a $25,000 RetailCo marketing reclassification and a stale TechForge rent accrual to exercise review agents. Intercompany data does not include counterparty ledger matches, so the system reports unmatched exposure and deliberately does not fabricate or post elimination journals. Consolidated cash flow is explicitly marked as not computed because opening working-capital balances are not present.

## Regenerate sample data

```bash
python generate_assignment_data.py --output ./assignment1_data
```

The original generator and its README remain in the repository. See `dataset_specifications.md` for data assumptions.

## Written Summary

### Approach

I approached the assignment by building a working, end-to-end month-end close platform around an explicit workflow rather than by making the interface the primary deliverable. The implementation begins with the provided synthetic data model: generated trial balances, annual budgets, prior-period and prior-year balances, bank statements, accrual schedules, revenue contracts, intercompany transactions, and company metadata. The Python data generator remains in the repository, and its output is loaded directly at runtime. This ensures the demo is driven by realistic financial records rather than hard-coded dashboard values.

The backend is a FastAPI application with SQLAlchemy persistence. FastAPI provides health checks, close status, findings, company drill-down, consolidated statements, exports, and email APIs. SQLite is used as a local fallback, while PostgreSQL is configured for Docker Compose. SQLAlchemy persists agent findings and close-related records, while the source datasets remain separate analytical inputs. This separation keeps financial inputs reproducible and keeps operational findings in a database the API can query.

The platform defines ten explicit agent responsibilities. The orchestrator starts and monitors the close. Trial balance validation calculates debit and credit totals. Variance analysis compares actual revenue with January budget, December, and prior-year values. Accrual verification calculates amortization and identifies stale schedules. The intercompany agent reports unmatched exposure; it does not create elimination entries without counterparty ledger evidence. Revenue recognition evaluates ratable and milestone contract obligations. Expense categorization flags marketing/advertising coded to COGS. Cash reconciliation compares bank balances with GL cash. Consolidation combines entity results, reports any trial-balance difference, and marks intercompany eliminations pending. Reporting prepares the dashboard and stakeholder summary.

### Architectural decisions

I separated deterministic financial calculations from language-model reasoning. This was important because accounting controls should remain reproducible and explainable even if Claude is unavailable or its API call fails. The Python agents perform the numeric checks, thresholds, balance calculations, and eligibility rules. Agno `Agent` objects wrap Claude for concise management commentary and executive summarization. Claude output supplements the findings but does not replace the underlying calculation. This also gives the system a useful fallback mode.

The orchestration is staged to reflect the assignment: one orchestrator; parallel trial balance, variance, and cash work; sequential expense, accrual, and revenue checks; intercompany exposure review; then consolidation and reporting. Live agent events, workflow state, company progress, and findings are exposed through a polling API. The UI refreshes every three seconds, so users can see the agents progress without pressing a run button. A run button is therefore intentionally absent.

Redis stores a shared workflow-state snapshot when available; the current local workflow still uses in-process agent execution rather than Redis-backed agent handoffs. Celery beat schedules a five-minute dataset refresh, hourly close triggers during the first week, and a daily 9 AM summary task. The application also has an independent startup loop as a no-container autonomous fallback. These schedules are implemented, but a full multi-container production run has not been claimed as verified.

The interface is deliberately minimal. It shows the ten agents, eight company statuses, live event history, the latest 100 findings, the total number of recorded findings, a trial-balance drill-down, consolidated P&L and balance-sheet proxies, and export links. The backend, accounting logic, and autonomous behavior receive substantially more implementation effort than visual polish, matching the assignment's grading priorities.

### Challenges and solutions

The largest challenge was matching a realistic dataset to deterministic control rules without overclaiming accounting completeness. The generator now keeps debit and credit columns non-negative while using retained earnings as a balancing figure; a production general ledger still needs deeper opening-balance controls. Intercompany transactions are directional operational records without matched counterpart-ledger postings. The system reports this exposure and withholds elimination journals rather than assuming that each transaction is a confirmed missing entry.

A second challenge was provider variability. Agno, Anthropic, Redis, and external email delivery may require credentials or services that are unavailable in a local demo. I added bounded retries and deterministic fallbacks for Claude, Redis fallback to in-memory state, SQLite fallback to PostgreSQL, and test-mode email delivery. This lets the system remain observable and useful without committing secrets or depending on external services.

Encoding and browser compatibility also required attention. Earlier text separators could appear as `Â` in browser output when Unicode text was mixed with mismatched encoding. The interface now uses ASCII-safe separators and sets explicit UTF-8 handling at the HTML and rendering boundaries.

### Future improvements

With additional time, I would replace the current intercompany approximation with full debit/credit elimination journal generation, posting controls, and approval gates. I would add a more complete chart-of-accounts mapping, three-statement indirect cash-flow construction, supporting-document ingestion for accruals, and opening-balance and retained-earnings validations. I would strengthen Redis as the system of coordination, using durable event streams or pub/sub handoffs instead of the in-memory fallback.

I would also make real LLM reasoning fully grounded by passing validated structured records and findings into every agent prompt. Structured output schemas, confidence scores, source citations, and human-review queues would reduce ambiguity. A real SendGrid or Resend integration would send stakeholder-specific executive summaries and critical alerts. Finally, I would add audit-trail exports, integration tests using a PostgreSQL/Redis test stack, and a 5–8 minute recorded walkthrough of the autonomous workflow.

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
