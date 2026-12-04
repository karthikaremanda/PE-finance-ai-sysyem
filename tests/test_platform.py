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
        self.assertEqual(report["intercompany_eliminations"], 0.0)
        self.assertEqual(report["intercompany_status"], "pending_counterparty_ledger_match")
        self.assertLess(abs(report["trial_balance_check"]), 0.01)
        self.assertEqual(report["cash_flow"]["status"], "not_computed")

    def test_intercompany_agent_does_not_fabricate_journals(self) -> None:
        import asyncio

        asyncio.run(app.IntercompanyEliminationAgent().run())
        self.assertEqual(app.state["journal_entries"], [])
        self.assertEqual(app.state["intercompany_elimination_total"], 0.0)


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
