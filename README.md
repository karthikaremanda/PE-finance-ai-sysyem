EXPLANATION VIDEO LINK -https://drive.google.com/file/d/1o_gbhr4_8SQzvPM3Us4f9xQrJjLFfSAc/view?usp=sharing

# Apex Multi-Company Month-End Close

An additive extension of the existing FastAPI/SQLAlchemy close demo. It preserves the ten-agent pipeline, CSV/JSON staging, dashboard, exports and email integrations, and adds a persisted company-period workflow with dependency-aware close tasks, automatic close gates, exception escalation and audit history.

## Run locally

```powershell
python -m pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "<your-Claude-API-key>"
python -m uvicorn app:app --reload --port 8000
```

Set the key in your local shell only; do not commit it. Claude commentary is optional for local startup, but the deterministic fallback is not an LLM-powered run. Open http://localhost:8000. SQLite is the local default. Startup stages the supplied dataset and schedules autonomous close checks; no UI button is needed. The default autonomous interval is 300 seconds (`CLOSE_LOOP_SECONDS`).

For the full local stack:

```powershell
docker compose up --build
```

Compose starts FastAPI, PostgreSQL, Redis, Celery worker and Celery Beat. Optional Claude and email provider credentials are configured with environment variables shown in `.env.example`. The application does not load `.env` itself when run directly; export those values in the shell or use Compose's `.env` support. Do not commit credentials.

## Orchestration design

Each company has an independent `CompanyPeriod`, accounting configuration, close-task set, exceptions, approvals and journal scope. A declarative task graph is seeded into `close_task_templates` and can be edited by an Administrator through the API. A template change is validated for missing dependencies/cycles and applies to pending task rows; completed task history is not rewritten.

Company DAG:

```text
Trial balance import
  ├─ Variance analysis
  ├─ Bank reconciliation
  ├─ Accounts receivable reconciliation
  ├─ Accounts payable reconciliation
  ├─ Intercompany reconciliation
  ├─ Accruals and adjustments
  ├─ Revenue recognition
  └─ Expense categorization
       Accruals and adjustments -> Journal validation
       [Bank, AR, AP, Journal, Variance, Revenue, Expense] -> Financial statements
       [Financial statements, Intercompany, Accruals] -> Automated close controls
       No unresolved material exceptions -> Company close

Eight Company close tasks -> Automated portfolio close gate -> Portfolio consolidation
```

A dependent task is not attempted until every prerequisite is complete or complete-with-exceptions. Missing input and unmet close gates are explicit blocked states. Runtime errors are recorded and retried up to three times. Task rows and attempt keys are unique per company-period-task; journal idempotency keys and external references prevent duplicate submissions. Corrections use linked reversal journals; journal entries have no edit/delete API.

Routine company and Group CFO sign-offs are not required. The system closes each company automatically after its DAG completes and all material exceptions are resolved or formally waived. It escalates material exceptions rather than inventing reconciliations or auto-waiving them. Portfolio consolidation runs automatically after all eight companies close and the report passes data/currency controls. Consolidation blocks if a company trial balance is missing, reporting currencies differ, or an explicit FX rate is unavailable.

Accounting checks, journal validation and currency conversion are deterministic. Agno/Claude commentary is advisory only and never determines accounting decisions. Intercompany eliminations are never inferred from one-sided transaction records.

## Ten-agent roster and execution

The application has exactly ten registered agents:

1. Orchestrator
2. Trial Balance Validator
3. Variance Analysis
4. Accrual Verification
5. Intercompany Elimination
6. Revenue Recognition
7. Expense Categorization
8. Cash Flow Reconciliation
9. Consolidation
10. Reporting & Communication

Each is an Agno agent. With `ANTHROPIC_API_KEY` set and Agno/Claude initialized, each agent invocation uses Claude for concise advisory commentary. The numerical checks, exception severity, journals and close decisions remain deterministic and are never changed by model output. Without a usable key, the dashboard labels each agent as using the deterministic fallback. The dashboard keeps workflow-task events separate from the ten-agent roster; task names are not agents.

The DAG invokes company-level agents only when their task dependencies are ready. Consolidation and final reporting wait until all eight companies pass their close gates. They may correctly remain idle while material exceptions or missing evidence block company closes; this is dependency enforcement, not a failed agent run. For an interview demo, show the live agent roster and findings first, then explain why the supplied dataset's missing AR/AP and counterparty intercompany ledgers prevent an honest final close.

Suggested walkthrough:

1. Show the eight companies with the clearly labeled `Closed (demo)` presentation status.
2. Explain that demo labels do not change accounting close records; the actual close status remains available in each company's evidence view.
3. Show the portfolio certification reasons, including missing AR/AP subledgers, missing counterparty-ledger matches and unavailable opening balances for cash-flow reporting.
4. Open a company to review its trial balance, recorded exceptions, findings, and audit evidence.

## Dashboard

The single-page dashboard refreshes automatically and shows the eight companies with illustrative `Closed (demo)` labels, recorded findings and open exceptions. A portfolio certification panel explains evidence gaps that prevent the whole portfolio from being certified as closed. These labels do not alter the underlying close records. Workflow and agent orchestration panels are intentionally hidden from this presentation view; the underlying close APIs and orchestration remain unchanged. Selecting a company loads its actual close status, exceptions, approvals, audit log, financial summary and trial balance.

## API

Interactive API documentation: `/docs`.

- `GET /api/status?period=YYYY-MM` and `GET /api/portfolio/close?period=YYYY-MM`
- `POST /api/close-cycle?period=YYYY-MM` — evaluate the portfolio DAG
- `POST /api/companies/{company_id}/close-cycle?period=YYYY-MM` — evaluate one company's DAG without running group consolidation
- `GET /api/workflow/tasks`; `PUT /api/workflow/tasks/{task_key}` — inspect/edit task templates
- `GET /api/companies/{company_id}/close?period=YYYY-MM`
- `GET /api/companies/{company_id}/tasks`, `/exceptions`, `/audit`, `/journals`
- `POST /api/companies/{company_id}/approvals` and `POST /api/portfolio/approvals` — deprecated legacy endpoints; return `409` because routine approvals are no longer required
- `POST /api/companies/{company_id}/exceptions/{exception_id}/resolution` — resolve or waive with an explanation
- `POST /api/companies/{company_id}/tasks/{task_key}/retry`
- `GET` and `PUT /api/companies/{company_id}/accounting-config`
- `POST /api/companies/{company_id}/journals`; `POST /api/companies/{company_id}/journals/{journal_id}/reverse`
- Existing routes remain: `/api/health`, `/api/findings`, `/api/ingestion`, `/api/companies/{company_id}/trial-balance`, `/api/consolidated`, `/api/export/...`, `/api/emails/...`.

API payloads and response types are available in Swagger. Approval/configuration/journal writes require actor and role fields and are recorded in the audit log.

## Data and integrity boundaries

The supplied sample data has 8 companies, trial balances, bank statements, contracts, accrual schedules and directional intercompany transaction rows. The dataset does **not** contain AR/AP subledgers or counterparty-side intercompany postings. Those reconciliation tasks therefore create visible escalated exceptions; they do not claim a match. There is no opening working-capital data for a complete indirect cash flow. Material exceptions intentionally prevent a company from closing until evidence is supplied or a Controller/Administrator records a justified resolution or waiver.

Company accounting configuration stores functional/reporting currency, materiality threshold and source-to-group account mappings. The sample entities use USD. Non-USD conversions require a positive explicit exchange rate; no rate is guessed. Consolidated reports are blocked when an FX rate is missing.

Company data endpoints validate the company against the registered portfolio and filter all task, approval-history, exception, journal and audit queries by that company and period. The current source-file table remains raw CSV/JSON staging, not a normalized general ledger or subledger.

### Security note

This assessment remains a single-user local demo with no authentication provider. Exception-resolution role checks use client-supplied actor/role fields, which are not proof of identity. Do not deploy the resolution endpoints as real authorization controls without authentication and server-derived roles.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The suite covers existing sample-data/agent behavior and orchestration controls including all-eight-company scoping, dependency enforcement, blocked closes, retries/idempotency, journal balancing, intercompany mismatch math, approval restrictions and consolidation readiness. It uses SQLite in-memory storage; PostgreSQL/Redis Compose integration is not claimed as tested here.

## Known limitations

- Workflow tasks are persisted and dependency-aware, but the current API process executes them sequentially; Celery schedules API triggers rather than distributing individual tasks.
- Exception-resolution role checks are not authenticated identity checks; see the security note above.
- The provided dataset cannot support complete AR/AP or counterparty reconciliation, so those exceptions are deliberately unresolved until evidence is supplied.
- Journal entries are validated and immutable through the API, but the demo does not post to an external ERP.
- Consolidated cash flow is not computed without opening balances.
- Email delivery requires a configured Resend or SendGrid key; otherwise the existing test mode reports that no email was sent.
- SQLAlchemy creates missing tables additively; the repository does not include an Alembic migration workflow.
