# Database schema

SQLAlchemy maps the application to PostgreSQL in Docker and SQLite locally. `Base.metadata.create_all()` creates missing tables; there is no Alembic migration history. New close-workflow tables are additive to the original findings and raw source-file staging.

## Portfolio and accounting configuration

### `company_accounting_configs`

One row per registered company. Stores functional currency, group reporting currency, explicit reporting FX rate, materiality threshold, and JSON source-account-to-group-account mappings. The sample config is initialized to USD with identity mappings derived from that company's trial-balance accounts. If currencies differ, the reporting FX rate must be configured; consolidation does not guess it.

### `company_periods`

Unique `(company_id, period)` record with lifecycle status (`open`, `in_progress`, `blocked`, `failed`, `closed`) and timestamps. `awaiting_approval` remains readable for older records but is not emitted by the automatic close policy. A company can be assessed for a period independently of the other companies.

## Workflow configuration and execution

### `close_task_templates`

Declarative company task templates: key, display name, dependency keys, last editor and update time. The seeded graph is validated for unknown dependencies and cycles. Administrator updates affect pending task rows and future periods; completed task history is left unchanged.

### `close_tasks`

Unique `(company_id, period, task_key)` row. Portfolio tasks use the reserved scope `__portfolio__`. Stores dependency references, lifecycle (`pending`, `running`, `complete`, `complete_with_exceptions`, `awaiting_approval`, `blocked`, `failed`), attempt count, maximum attempts, deterministic idempotency key, result JSON, error and update time. `awaiting_approval` is retained for historical records; automatic tasks no longer enter that state.

### `task_attempts`

Persisted attempt history linked to a close task. Each record has a task-local sequence, unique attempt idempotency key, status, error, result and start/completion timestamps. Runtime errors receive up to three attempts with bounded exponential delay. Attempt status may advance from running to its outcome; failed attempts remain recorded. A task is not re-run once it has completed unless an explicit new period/task is created.

## Exceptions, approvals and audit

### `close_exceptions`

Company-period exception with originating task, stable fingerprint, code, severity, details, optional amount and status (`open`, `resolved`, `waived`). Resolution text, actor and timestamp are retained. The unique company-period-fingerprint constraint prevents duplicate exceptions on task retries. A waived exception is not deleted.

### `close_approvals`

Append-only historical approval decisions scoped to company, period and task. Routine approvals no longer determine readiness under the automatic close policy. The legacy approval endpoints remain, but the workflow does not wait for their decisions. Authentication is not implemented.

### `audit_logs`

Append-only records of task transitions, company-period lifecycle changes, template/configuration edits, approval decisions, exception resolutions/waivers, and journal create/reversal actions. Captures actor, submitted role, company, period, entity, previous/new values and timestamp.

## Journals

### `journal_entries` and `journal_lines`

Journal headers store company/period, request hash, idempotency key, optional external reference, functional currency, explicit FX rate, balanced totals, status, actor, timestamp and optional `reverses_journal_id`. Unique idempotency keys and company-period external references prevent duplicate submissions. A journal can be corrected only by creating a linked reversal; the API exposes no edit/delete operation.

Lines store account code, debit, credit and description. Validation rejects empty or unbalanced journals, negative/non-finite amounts, lines with both debit and credit, unknown mapped accounts, and missing/invalid FX evidence.

## Existing tables

### `findings`

Agent outputs (agent, company, severity, category, title, evidence, optional amount and timestamp). These are kept for compatibility with the existing findings API and exports; close exceptions are the authoritative gate inputs.

### `source_files`

Idempotent SHA-256 staging for source CSV/JSON contents and paths. This remains raw-file persistence: there are no normalized AR/AP ledgers or general-ledger transaction table in the sample app.

### `close_status`

Legacy table retained for compatibility. New close lifecycle state is stored in `company_periods` and `close_tasks`.

## Important constraints

- Financial totals and journal checks use `Decimal` at calculation boundaries; persisted journal values use `NUMERIC`.
- Intercompany elimination journals are not created from one-sided transaction records. The dataset has no counterparty postings.
- Consolidation requires eight automatically closed company-periods, common group reporting currency, available balances and explicit FX rates for currency differences. It does not wait for Group CFO approval.
- Material unresolved exceptions block automatic company close; exceptions are never silently resolved or waived.
- Cash flow remains explicitly unavailable because source data does not contain opening working-capital balances.
- Unit tests use in-memory SQLite. PostgreSQL/Redis multi-container integration tests have not been added.
