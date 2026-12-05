import asyncio
import os
import unittest
from decimal import Decimal
from datetime import datetime
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["DATA_DIR"] = str(Path(__file__).resolve().parents[1] / "assignment1_data")

import app
import generate_assignment_data as data_generator


class GeneratedDatasetTests(unittest.TestCase):
    def test_trial_balances_balance_without_negative_debit_or_credit_columns(self) -> None:
        for company in data_generator.COMPANIES:
            for period in (datetime(2025, 12, 1), datetime(2026, 1, 1)):
                frame = data_generator.generate_trial_balance(company, period)
                self.assertTrue((frame["debit"] >= 0).all())
                self.assertTrue((frame["credit"] >= 0).all())
                self.assertAlmostEqual(frame["debit"].sum(), frame["credit"].sum(), places=2)

    def test_revenue_is_allocated_once_across_gl_accounts_and_budget_lines(self) -> None:
        budgets = data_generator.generate_budgets(data_generator.COMPANIES)
        for company in data_generator.COMPANIES:
            tb = data_generator.generate_trial_balance(company, datetime(2026, 1, 1))
            actual_revenue = tb.loc[tb["account_type"] == "Revenue", "credit"].sum()
            jan_budget = budgets[
                (budgets["company_id"] == company["id"])
                & (budgets["month"] == 1)
                & budgets["account_code"].astype(str).str.startswith("4")
            ]["budget_amount"].sum()
            expected = company["revenue_annual"] / 12
            self.assertAlmostEqual(actual_revenue, expected, delta=expected * 0.1)
            self.assertAlmostEqual(jan_budget, expected, places=2)

    def test_intercompany_generation_uses_assignment_scale(self) -> None:
        transactions = data_generator.generate_intercompany_transactions(
            data_generator.COMPANIES, datetime(2026, 1, 1)
        )
        self.assertEqual(len(transactions), 40)

    def test_sample_data_has_a_balanced_reclassification_case(self) -> None:
        frame = data_generator.generate_trial_balance(
            next(company for company in data_generator.COMPANIES if company["id"] == "retailco"),
            datetime(2026, 1, 1),
        )
        flagged = frame[frame["account_name"] == "Marketing Expense - Misclassified in COGS"]
        self.assertEqual(len(flagged), 1)
        self.assertGreater(float(flagged.iloc[0]["debit"]), 0)
        self.assertAlmostEqual(frame["debit"].sum(), frame["credit"].sum(), places=2)

    def test_expense_agent_finds_seeded_reclassification(self) -> None:
        import asyncio

        findings = asyncio.run(app.ExpenseCategorizationAgent().run())
        retailco_findings = [item for item in findings if item["company_id"] == "retailco"]
        self.assertEqual(len(retailco_findings), 1)
        self.assertEqual(retailco_findings[0]["amount"], 25000.0)

    def test_accrual_agent_flags_stale_techforge_rent_schedule(self) -> None:
        import asyncio

        findings = asyncio.run(app.AccrualVerificationAgent().run())
        techforge_findings = [item for item in findings if item["company_id"] == "techforge_saas"]
        stale_rent = [item for item in techforge_findings if item["title"] == "Accrual review: Rent Expense"]
        self.assertEqual(len(stale_rent), 1)
        self.assertEqual(stale_rent[0]["severity"], "high")


class AgentPipelineTests(unittest.TestCase):
    def test_workflow_events_do_not_appear_as_extra_agents(self) -> None:
        original_agents = app.state["agents"]
        original_events = app.state["events"]
        expected_names = {agent.name for agent in app.agents}
        try:
            app._sync_agent_registry(
                {
                    **original_agents,
                    "bank_reconciliation": {"status": "complete"},
                    "legacy_task_agent": {"status": "idle"},
                }
            )
            app.emit("bank_reconciliation", "Task completed")
            self.assertEqual(set(app.state["agents"]), expected_names)
            self.assertEqual(app.state["events"][0]["source"], "workflow")
            self.assertEqual(len(app.state["agents"]), 10)
        finally:
            app.state["agents"] = original_agents
            app.state["events"] = original_events

    def test_all_ten_agents_use_claude_reasoning_when_configured(self) -> None:
        async def verify() -> None:
            app.seed_source_files()
            called_agents: set[str] = set()
            original_agent_states = {
                name: dict(value) for name, value in app.state["agents"].items()
            }
            original_events = app.state["events"]
            original_agno_agents = [agent.agno_agent for agent in app.agents]

            async def fake_reason(agent: app.BaseAgent, prompt: str) -> str:
                called_agents.add(agent.name)
                return "Advisory test commentary."

            run_args = (
                (app.agents[0], ("2026-01",)),
                (app.agents[1], ("techforge_saas", "2026-01")),
                (app.agents[2], ("techforge_saas", "2026-01")),
                (app.agents[3], ("techforge_saas", "2026-01")),
                (app.agents[4], ("techforge_saas", "2026-01")),
                (app.agents[5], ("techforge_saas", "2026-01")),
                (app.agents[6], ("retailco", "2026-01")),
                (app.agents[7], ("techforge_saas", "2026-01")),
                (app.agents[8], ("2026-01",)),
                (app.agents[9], ()),
            )
            try:
                for agent in app.agents:
                    agent.agno_agent = object()
                with patch.object(app, "ANTHROPIC_API_KEY", "test-key"), patch.object(
                    app.BaseAgent, "reason_with_claude", fake_reason
                ):
                    for agent, args in run_args:
                        await agent.run(*args)
                self.assertEqual(called_agents, {agent.name for agent in app.agents})
            finally:
                for agent, original_agno_agent in zip(
                    app.agents, original_agno_agents
                ):
                    agent.agno_agent = original_agno_agent
                app.state["agents"] = original_agent_states
                app.state["events"] = original_events

        asyncio.run(verify())


class DatasetPersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        app.seed_source_files()

    def test_seed_is_idempotent_and_stores_source_files(self) -> None:
        self.assertEqual(app.seed_source_files(), 0)
        stats = app.source_file_stats()
        self.assertEqual(stats["stored_file_count"], 86)
        self.assertEqual(stats["files_by_type"], {".csv": 77, ".json": 9})

    def test_status_reports_total_findings_not_the_api_page_limit(self) -> None:
        with app.SessionLocal() as db:
            expected_count = db.query(app.Finding).count()
        self.assertEqual(app.status()["finding_count"], expected_count)

    def test_agents_read_trial_balance_from_database(self) -> None:
        path = app.DATA_DIR / "trial_balances" / "techforge_saas_2026_01.csv"
        frame = app.read_dataset_csv(path)
        self.assertIn(1000, frame["account_code"].tolist())
        self.assertAlmostEqual(
            float(app.decimal_total(frame["debit"]) - app.decimal_total(frame["credit"])),
            0.0,
            places=2,
        )

    def test_decimal_total_is_exact_for_money_inputs(self) -> None:
        self.assertEqual(app.decimal_total(["0.10", "0.20", None]), Decimal("0.30"))


class ConsolidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        app.seed_source_files()

    def test_consolidation_does_not_apply_unverified_eliminations(self) -> None:
        report = app.consolidated_statements()
        self.assertEqual(report["entity_count"], 8)
        self.assertEqual(report["consolidation_status"], "ready")
        self.assertEqual(report["intercompany_eliminations"], 0.0)
        self.assertEqual(report["intercompany_status"], "pending_counterparty_ledger_match")
        self.assertLess(abs(report["trial_balance_check"]), 0.01)
        self.assertEqual(report["cash_flow"]["status"], "not_computed")

    def test_consolidation_requires_and_applies_explicit_company_fx_rate(self) -> None:
        baseline = app.consolidated_statements("2026-01")
        with app.SessionLocal() as db:
            config = db.get(app.CompanyAccountingConfig, "techforge_saas")
            original = (
                config.currency,
                config.reporting_currency,
                config.reporting_exchange_rate,
            )
            config.currency = "EUR"
            config.reporting_currency = "USD"
            config.reporting_exchange_rate = None
            db.commit()
        try:
            blocked = app.consolidated_statements("2026-01")
            self.assertEqual(blocked["consolidation_status"], "blocked")
            self.assertTrue(any("exchange rates" in reason for reason in blocked["blocking_reasons"]))
            with app.SessionLocal() as db:
                config = db.get(app.CompanyAccountingConfig, "techforge_saas")
                config.reporting_exchange_rate = Decimal("1.10")
                db.commit()
            converted = app.consolidated_statements("2026-01")
            self.assertEqual(converted["consolidation_status"], "ready")
            techforge = app.read_dataset_csv(
                app.trial_balance_path("techforge_saas", "2026-01")
            )
            techforge_revenue = float(
                techforge.loc[techforge["account_type"] == "Revenue", "credit"].sum()
            )
            self.assertAlmostEqual(
                converted["profit_and_loss"]["revenue"],
                baseline["profit_and_loss"]["revenue"] + techforge_revenue * 0.1,
                places=2,
            )
        finally:
            with app.SessionLocal() as db:
                config = db.get(app.CompanyAccountingConfig, "techforge_saas")
                config.currency, config.reporting_currency, config.reporting_exchange_rate = original
                db.commit()

    def test_intercompany_agent_does_not_fabricate_journals(self) -> None:
        import asyncio

        asyncio.run(app.IntercompanyEliminationAgent().run())
        self.assertEqual(app.state["journal_entries"], [])
        self.assertEqual(app.state["intercompany_elimination_total"], 0.0)


class CloseOrchestrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        app.seed_source_files()
        app.seed_close_records("2026-01")

    def _task(self, company_id: str, period: str, task_key: str) -> app.CloseTask:
        app.seed_close_records(period)
        with app.SessionLocal() as db:
            return (
                db.query(app.CloseTask)
                .filter_by(company_id=company_id, period=period, task_key=task_key)
                .one()
            )

    def test_company_periods_and_tasks_are_scoped_to_all_eight_entities(self) -> None:
        app.seed_close_records("2099-01")
        overview = app.status("2099-01")
        self.assertEqual(len(overview["companies"]), 8)
        self.assertEqual(overview["portfolio"]["closed_companies"], 0)
        self.assertEqual(overview["portfolio"]["completion_percentage"], 0)
        self.assertFalse(overview["portfolio"]["consolidation_ready"])
        with app.SessionLocal() as db:
            self.assertEqual(
                db.query(app.CloseTask).filter_by(period="2099-01").count(),
                8 * len(app.COMPANY_TASKS) + len(app.PORTFOLIO_TASKS),
            )

        techforge = app.company_close_detail("techforge_saas", "2099-01")
        retailco = app.company_close_detail("retailco", "2099-01")
        self.assertEqual({task["company_id"] for task in techforge["tasks"]}, {"techforge_saas"})
        self.assertEqual({task["company_id"] for task in retailco["tasks"]}, {"retailco"})
        self.assertEqual(len(techforge["tasks"]), len(app.COMPANY_TASKS))
        self.assertEqual(len(retailco["tasks"]), len(app.COMPANY_TASKS))

    def test_portfolio_progress_includes_group_tasks(self) -> None:
        period = "2099-05"
        app.seed_close_records(period)
        with app.SessionLocal() as db:
            company_tasks = (
                db.query(app.CloseTask)
                .filter(
                    app.CloseTask.period == period,
                    app.CloseTask.company_id != app.PORTFOLIO_COMPANY_ID,
                )
                .all()
            )
            for task in company_tasks:
                task.status = "complete"
            db.commit()
        overview = app.status(period)
        total = 8 * len(app.COMPANY_TASKS) + len(app.PORTFOLIO_TASKS)
        self.assertEqual(
            overview["portfolio"]["completion_percentage"],
            round(8 * len(app.COMPANY_TASKS) * 100 / total),
        )

    def test_group_portfolio_gate_completes_automatically_after_eight_closes(self) -> None:
        period = "2099-06"
        app.seed_close_records(period)
        with app.SessionLocal() as db:
            for close_task in (
                db.query(app.CloseTask)
                .filter(
                    app.CloseTask.period == period,
                    app.CloseTask.task_key == "company_close",
                )
                .all()
            ):
                close_task.status = "complete"
            approval_task = (
                db.query(app.CloseTask)
                .filter_by(
                    company_id=app.PORTFOLIO_COMPANY_ID,
                    period=period,
                    task_key="group_cfo_approval",
                )
                .one()
            )
            db.commit()
        app._update_company_period_statuses(period)
        self.assertEqual(asyncio.run(app.execute_close_task(approval_task.id)), "complete")
        with app.SessionLocal() as db:
            self.assertEqual(
                db.query(app.CloseApproval).filter_by(period=period).count(), 0
            )
            result = db.get(app.CloseTask, approval_task.id).result
            self.assertFalse(result["approval_required"])
        overview = app.status(period)
        self.assertEqual(overview["portfolio"]["closed_companies"], 8)
        self.assertTrue(overview["portfolio"]["consolidation_ready"])

    def test_clean_company_close_completes_without_human_approvals(self) -> None:
        task = self._task("techforge_saas", "2099-07", "company_close")
        with app.SessionLocal() as db:
            review = (
                db.query(app.CloseTask)
                .filter_by(
                    company_id="techforge_saas",
                    period="2099-07",
                    task_key="review_and_approval",
                )
                .one()
            )
            review.status = "complete"
            db.commit()
        self.assertEqual(asyncio.run(app.execute_close_task(task.id)), "complete")
        with app.SessionLocal() as db:
            refreshed = db.get(app.CloseTask, task.id)
            self.assertTrue(refreshed.result["closed"])
            self.assertEqual(refreshed.result["close_policy"], "automatic")
            self.assertEqual(
                db.query(app.CloseApproval).filter_by(
                    company_id="techforge_saas", period="2099-07"
                ).count(),
                0,
            )

    def test_clean_portfolio_closes_and_consolidates_without_approvals(self) -> None:
        period = "2099-09"
        app.seed_close_records(period)
        with app.SessionLocal() as db:
            tasks = db.query(app.CloseTask).filter_by(period=period).all()
            for task in tasks:
                if task.task_key not in {
                    "review_and_approval",
                    "company_close",
                    "group_cfo_approval",
                    "portfolio_consolidation",
                }:
                    task.status = "complete"
            db.commit()
        ready_report = {
            "consolidation_status": "ready",
            "blocking_reasons": [],
            "entity_count": 8,
            "profit_and_loss": {"revenue": 0.0},
            "trial_balance_check": 0.0,
            "intercompany_status": "matched",
            "cash_flow": {"status": "computed"},
        }
        with patch.object(app, "consolidated_statements", return_value=ready_report):
            asyncio.run(app.run_close(period))
        with app.SessionLocal() as db:
            self.assertEqual(
                db.query(app.CompanyPeriod)
                .filter_by(period=period, status="closed")
                .count(),
                8,
            )
            self.assertEqual(
                db.query(app.CloseTask)
                .filter_by(
                    company_id=app.PORTFOLIO_COMPANY_ID,
                    period=period,
                    task_key="portfolio_consolidation",
                    status="complete",
                )
                .count(),
                1,
            )
            self.assertEqual(
                db.query(app.CloseApproval).filter_by(period=period).count(), 0
            )
        self.assertEqual(app.state["workflow"], "complete")

    def test_task_cannot_execute_before_its_dependencies_complete(self) -> None:
        task = self._task(
            "techforge_saas", "2099-02", "financial_statement_preparation"
        )
        self.assertEqual(asyncio.run(app.execute_close_task(task.id)), "pending")
        with app.SessionLocal() as db:
            refreshed = db.get(app.CloseTask, task.id)
            self.assertEqual(refreshed.attempt_count, 0)
            self.assertIn("prerequisite", refreshed.error)
            self.assertEqual(
                db.query(app.TaskAttempt).filter_by(task_id=task.id).count(), 0
            )

    def test_task_graph_rejects_cycles(self) -> None:
        cyclic = (
            app.TaskDefinition("first", "First", ("second",)),
            app.TaskDefinition("second", "Second", ("first",)),
        )
        with self.assertRaises(app.TaskConfigurationError):
            app.validate_task_graph(cyclic)

    def test_failed_task_retries_and_completed_retry_is_idempotent(self) -> None:
        task = self._task("techforge_saas", "2099-03", "trial_balance_import")
        calls = 0

        async def fail_twice_then_succeed(_task: object) -> dict[str, object]:
            nonlocal calls
            calls += 1
            if calls < 3:
                raise RuntimeError("temporary source timeout")
            return {"result": {"rows": 20}, "exceptions": []}

        with patch.object(app, "_run_close_task_handler", new=fail_twice_then_succeed):
            self.assertEqual(asyncio.run(app.execute_close_task(task.id)), "complete")
            self.assertEqual(asyncio.run(app.execute_close_task(task.id)), "complete")
        with app.SessionLocal() as db:
            refreshed = db.get(app.CloseTask, task.id)
            attempts = (
                db.query(app.TaskAttempt)
                .filter_by(task_id=task.id)
                .order_by(app.TaskAttempt.attempt_number)
                .all()
            )
            self.assertEqual(refreshed.status, "complete")
            self.assertEqual(refreshed.attempt_count, 3)
            self.assertEqual([attempt.status for attempt in attempts], ["failed", "failed", "complete"])
            self.assertEqual(calls, 3)

    def test_company_close_blocks_on_unresolved_material_exceptions(self) -> None:
        task = self._task("techforge_saas", "2099-04", "company_close")
        with app.SessionLocal() as db:
            review = (
                db.query(app.CloseTask)
                .filter_by(
                    company_id="techforge_saas",
                    period="2099-04",
                    task_key="review_and_approval",
                )
                .one()
            )
            review.status = "complete"
            db.add(
                app.CloseException(
                    company_id="techforge_saas",
                    period="2099-04",
                    task_key="accruals_and_adjustments",
                    fingerprint="test:material-exception",
                    code="test_material",
                    severity="high",
                    title="Unresolved material control",
                    details="Evidence has not been resolved or waived.",
                    status="open",
                )
            )
            db.commit()
        self.assertEqual(asyncio.run(app.execute_close_task(task.id)), "blocked")
        with app.SessionLocal() as db:
            self.assertEqual(db.get(app.CloseTask, task.id).status, "blocked")

    def test_approval_api_still_rejects_unauthorized_roles(self) -> None:
        payload = app.ApprovalRequest(actor="Example User", role="Accountant")
        with self.assertRaises(app.HTTPException) as raised:
            asyncio.run(
                app.approve_company_close(
                    "techforge_saas", payload, period="2099-05"
                )
            )
        self.assertEqual(raised.exception.status_code, 403)

    def test_legacy_approval_endpoint_is_not_a_close_gate(self) -> None:
        payload = app.ApprovalRequest(actor="Finance Manager", role="Finance Manager")
        with self.assertRaises(app.HTTPException) as raised:
            asyncio.run(
                app.approve_company_close(
                    "techforge_saas", payload, period="2099-10"
                )
            )
        self.assertEqual(raised.exception.status_code, 409)
        self.assertIn("Routine approval gates are disabled", raised.exception.detail)

    def test_existing_approval_gates_migrate_to_automatic_tasks(self) -> None:
        period = "2099-08"
        app.seed_close_records(period)
        with app.SessionLocal() as db:
            review = (
                db.query(app.CloseTask)
                .filter_by(
                    company_id="techforge_saas",
                    period=period,
                    task_key="review_and_approval",
                )
                .one()
            )
            review.name = "Review and approval"
            review.status = "awaiting_approval"
            review.error = "Awaiting required approvals: Finance Manager, Controller."
            close_task = (
                db.query(app.CloseTask)
                .filter_by(
                    company_id="techforge_saas",
                    period=period,
                    task_key="company_close",
                )
                .one()
            )
            close_task.status = "blocked"
            close_task.error = "Close gates not met: missing approvals: Finance Manager."
            group_gate = (
                db.query(app.CloseTask)
                .filter_by(
                    company_id=app.PORTFOLIO_COMPANY_ID,
                    period=period,
                    task_key="group_cfo_approval",
                )
                .one()
            )
            group_gate.name = "Group CFO approval"
            group_gate.status = "awaiting_approval"
            group_gate.error = "Awaiting required approvals: Group CFO."
            db.commit()
        app.seed_close_records(period)
        with app.SessionLocal() as db:
            self.assertEqual(db.get(app.CloseTask, review.id).status, "pending")
            self.assertEqual(db.get(app.CloseTask, review.id).name, "Automated close controls")
            self.assertEqual(db.get(app.CloseTask, close_task.id).status, "pending")
            self.assertEqual(db.get(app.CloseTask, group_gate.id).status, "pending")
            self.assertEqual(
                db.get(app.CloseTask, group_gate.id).name,
                "Automated portfolio close gate",
            )

    def test_unbalanced_journal_and_missing_fx_rate_are_rejected(self) -> None:
        with self.assertRaises(app.JournalValidationError):
            app.validate_journal_lines(
                [
                    {"account_code": "1000", "debit": "100.00", "credit": "0"},
                    {"account_code": "3100", "debit": "0", "credit": "99.00"},
                ]
            )
        with self.assertRaises(app.JournalValidationError):
            app.convert_currency(Decimal("100.00"), None)
        self.assertEqual(
            app.convert_currency(Decimal("100.00"), Decimal("1.25")),
            Decimal("125.00"),
        )
        app.seed_close_records("2026-01")
        unbalanced = app.JournalRequest(
            actor="Staff Accountant",
            role="Accountant",
            idempotency_key="test-unbalanced-journal-2026-01",
            description="Invalid unbalanced journal",
            currency="USD",
            lines=[
                app.JournalLineRequest(account_code="1000", debit="100.00"),
                app.JournalLineRequest(account_code="3100", credit="99.00"),
            ],
        )
        with self.assertRaises(app.HTTPException) as raised:
            app.create_company_journal("techforge_saas", unbalanced, "2026-01")
        self.assertEqual(raised.exception.status_code, 422)
        with app.SessionLocal() as db:
            self.assertTrue(
                db.query(app.AuditLog)
                .filter_by(
                    action="journal_rejected",
                    entity_id=unbalanced.idempotency_key,
                )
                .one_or_none()
            )

    def test_intercompany_reconciliation_flags_the_documented_difference(self) -> None:
        mismatches = app.find_intercompany_mismatches(
            [
                {"transaction_id": "IC-1", "side": "receivable", "amount": "50000"},
                {"transaction_id": "IC-1", "side": "payable", "amount": "48000"},
                {"transaction_id": "IC-2", "side": "receivable", "amount": "1000"},
                {"transaction_id": "IC-2", "side": "payable", "amount": "1000"},
            ]
        )
        self.assertEqual(len(mismatches), 1)
        self.assertEqual(mismatches[0]["difference"], Decimal("2000"))

    def test_journal_idempotency_prevents_duplicate_entries(self) -> None:
        payload = app.JournalRequest(
            actor="Staff Accountant",
            role="Accountant",
            idempotency_key="test-idempotent-journal-2026-01",
            external_reference="TEST-REF-2026-01",
            description="Balanced test journal",
            currency="USD",
            lines=[
                app.JournalLineRequest(account_code="1000", debit="125.00"),
                app.JournalLineRequest(account_code="3100", credit="125.00"),
            ],
        )
        first = app.create_company_journal("techforge_saas", payload, "2026-01")
        second = app.create_company_journal("techforge_saas", payload, "2026-01")
        self.assertEqual(first["id"], second["id"])
        self.assertTrue(second["duplicate"])
        with app.SessionLocal() as db:
            self.assertEqual(
                db.query(app.JournalEntry)
                .filter_by(idempotency_key=payload.idempotency_key)
                .count(),
                1,
            )
        conflicting_reference = app.JournalRequest(
            actor="Staff Accountant",
            role="Accountant",
            idempotency_key="test-second-journal-2026-01",
            external_reference="TEST-REF-2026-01",
            description="Duplicate external transaction",
            currency="USD",
            lines=[
                app.JournalLineRequest(account_code="1000", debit="125.00"),
                app.JournalLineRequest(account_code="3100", credit="125.00"),
            ],
        )
        with self.assertRaises(app.HTTPException) as raised:
            app.create_company_journal(
                "techforge_saas", conflicting_reference, "2026-01"
            )
        self.assertEqual(raised.exception.status_code, 409)
        reversal = app.reverse_company_journal(
            "techforge_saas",
            first["id"],
            app.JournalReversalRequest(
                actor="Controller",
                role="Controller",
                idempotency_key="test-journal-reversal-2026-01",
                description="Reverse the test journal",
            ),
            "2026-01",
        )
        self.assertEqual(reversal["reverses_journal_id"], first["id"])
        self.assertEqual(reversal["total_debits"], "125.00")
        self.assertEqual(reversal["total_credits"], "125.00")
        self.assertEqual(reversal["lines"][0]["debit"], "0.00")


class ReportExportTests(unittest.TestCase):
    def test_excel_export_keeps_headers_when_there_are_no_findings(self) -> None:
        with patch.object(app, "findings", return_value=[]):
            response = app.export_data("findings.xlsx")
        workbook = app.pd.ExcelFile(BytesIO(response.body))
        exported = app.pd.read_excel(workbook, sheet_name="Findings")
        self.assertEqual(
            exported.columns.tolist(),
            ["agent_name", "company_id", "severity", "category", "title", "details", "amount"],
        )


if __name__ == "__main__":
    unittest.main()
