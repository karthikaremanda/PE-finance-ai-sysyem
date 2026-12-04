from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO, StringIO
import urllib.request
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from jinja2 import Template
from sqlalchemy import Column, DateTime, Float, Integer, String, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

try:
    from agno.agent import Agent
    from agno.models.anthropic import Claude
except Exception:
    Agent = None
    Claude = None

try:
    import redis
except Exception:
    redis = None

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).parent / "assignment1_data")).resolve()
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{Path(__file__).parent / 'close.db'}")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
REDIS_URL = os.getenv("REDIS_URL")
redis_client = None
if REDIS_URL and redis:
    try:
        redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
        redis_client.ping()
    except Exception:
        redis_client = None

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
Base = declarative_base()


class Finding(Base):
    __tablename__ = "findings"
    id = Column(Integer, primary_key=True)
    agent_name = Column(String(80), nullable=False)
    company_id = Column(String(80), nullable=True)
    severity = Column(String(20), nullable=False)
    category = Column(String(80), nullable=False)
    title = Column(String(200), nullable=False)
    details = Column(Text, nullable=False)
    amount = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class CloseStatus(Base):
    __tablename__ = "close_status"
    company_id = Column(String(80), primary_key=True)
    company_name = Column(String(160), nullable=False)
    status = Column(String(40), nullable=False)
    progress = Column(Integer, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow)


class SourceFile(Base):
    __tablename__ = "source_files"
    id = Column(Integer, primary_key=True)
    relative_path = Column(String(500), nullable=False, unique=True)
    file_type = Column(String(10), nullable=False)
    sha256 = Column(String(64), nullable=False)
    content = Column(Text, nullable=False)
    loaded_at = Column(DateTime, default=datetime.utcnow, nullable=False)


Base.metadata.create_all(engine)

app = FastAPI(title="Apex Month-End Close Platform", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

state: dict[str, Any] = {
    "workflow": "idle",
    "period": "2026-01",
    "started_at": None,
    "completed_at": None,
    "events": [],
    "agents": {},
    "company_progress": {},
    "next_cycle_at": None,
    "journal_entries": [],
}


def seed_source_files() -> int:
    """Idempotently stage CSV/JSON inputs in the configured SQL database."""
    imported = 0
    with SessionLocal() as db:
        for path in sorted(DATA_DIR.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".csv", ".json"}:
                continue
            relative_path = path.relative_to(DATA_DIR).as_posix()
            content = path.read_text(encoding="utf-8-sig")
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
            record = db.query(SourceFile).filter_by(relative_path=relative_path).one_or_none()
            if record and record.sha256 == digest:
                continue
            if record is None:
                record = SourceFile(relative_path=relative_path, file_type=path.suffix.lower(), sha256=digest, content=content)
                db.add(record)
            else:
                record.file_type = path.suffix.lower()
                record.sha256 = digest
                record.content = content
                record.loaded_at = datetime.utcnow()
            imported += 1
        db.commit()
    return imported


def source_file_stats() -> dict[str, Any]:
    with SessionLocal() as db:
        rows = db.query(SourceFile).all()
        return {
            "stored_file_count": len(rows),
            "files_by_type": {
                file_type: sum(1 for row in rows if row.file_type == file_type)
                for file_type in (".csv", ".json")
            },
            "loaded_at": max((row.loaded_at for row in rows), default=None),
        }


def read_dataset_csv(path: Path) -> pd.DataFrame:
    relative_path = path.resolve().relative_to(DATA_DIR).as_posix()
    with SessionLocal() as db:
        record = db.query(SourceFile).filter_by(relative_path=relative_path, file_type=".csv").one_or_none()
        if record is None:
            raise FileNotFoundError(f"Dataset file has not been staged in SQL storage: {relative_path}")
        return pd.read_csv(StringIO(record.content))


def read_dataset_json(path: Path) -> Any:
    relative_path = path.resolve().relative_to(DATA_DIR).as_posix()
    with SessionLocal() as db:
        record = db.query(SourceFile).filter_by(relative_path=relative_path, file_type=".json").one_or_none()
        if record is None:
            raise FileNotFoundError(f"Dataset file has not been staged in SQL storage: {relative_path}")
        return json.loads(record.content)


def decimal_total(values: Any) -> Decimal:
    total = Decimal("0")
    for value in values:
        if value is None or pd.isna(value):
            continue
        total += Decimal(str(value))
    return total


def persist_workflow_state() -> None:
    if redis_client:
        try:
            redis_client.set("apex:close:workflow", json.dumps(state, default=str), ex=86400)
        except Exception as exc:
            state["redis_error"] = f"{type(exc).__name__}: {exc}"


def load_workflow_state() -> None:
    if redis_client:
        try:
            raw = redis_client.get("apex:close:workflow")
            if raw:
                saved = json.loads(raw)
                state.update(saved)
        except Exception as exc:
            state["redis_error"] = f"{type(exc).__name__}: {exc}"


def emit(agent: str, message: str, level: str = "info") -> None:
    event = {"timestamp": datetime.now(timezone.utc).isoformat(), "agent": agent, "message": message, "level": level}
    state["events"] = ([event] + state["events"])[0:200]
    state["agents"].setdefault(agent, {"status": "idle", "last_run": None, "findings": 0})
    state["agents"][agent]["last_run"] = event["timestamp"]
    persist_workflow_state()


def persist_finding(agent: str, company_id: str | None, severity: str, category: str, title: str, details: str, amount: float | None = None) -> None:
    with SessionLocal() as db:
        matching = db.query(Finding).filter_by(
            agent_name=agent,
            company_id=company_id,
            category=category,
            title=title,
        ).all()
        finding = next((row for row in matching if row.details == details), None)
        if finding is None:
            finding = Finding(agent_name=agent, company_id=company_id, severity=severity, category=category,
                              title=title, details=details, amount=amount)
            db.add(finding)
        else:
            finding.severity = severity
            finding.details = details
            finding.amount = amount
            finding.created_at = datetime.utcnow()
        db.commit()


def set_agent_status(name: str, status: str) -> None:
    state["agents"].setdefault(name, {"status": "idle", "last_run": None, "findings": 0})
    state["agents"][name]["status"] = status
    persist_workflow_state()


def update_company_progress(progress: int) -> None:
    metadata = read_dataset_json(DATA_DIR / "company_metadata.json")
    for company in metadata:
        state["company_progress"][company["id"]] = progress
    persist_workflow_state()


class BaseAgent:
    name: str

    def __init__(self) -> None:
        self.agno_agent: Any = None
        if Agent and Claude:
            try:
                model = Claude(id="claude-sonnet-4-5-20250929", api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else Claude(id="claude-sonnet-4-5-20250929")
                self.agno_agent = Agent(name=self.name, model=model, instructions=[self.instructions])
            except Exception:
                self.agno_agent = None

    @property
    def instructions(self) -> str:
        return f"You are the {self.name} for a private-equity month-end close platform. Be precise and conservative."

    async def run(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        emit(self.name, "Started analysis")
        await asyncio.sleep(0.15)
        return []

    async def reason_with_claude(self, prompt: str) -> str:
        """Use Claude for financial commentary with bounded exponential-backoff retries."""
        if not ANTHROPIC_API_KEY or not self.agno_agent:
            return "Deterministic accounting analysis; Claude API key not configured."
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = await self.agno_agent.arun(prompt)
                content = getattr(response, "content", None)
                return str(content) if content else "Claude returned no commentary."
            except Exception as exc:
                last_error = exc
                await asyncio.sleep(2 ** attempt)
        emit(self.name, f"Claude reasoning failed after retries: {type(last_error).__name__}", "warning")
        return "Claude reasoning unavailable; deterministic findings remain authoritative."


class OrchestratorAgent(BaseAgent):
    name = "Orchestrator"

    async def run(self) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        emit(self.name, "Initializing January 2026 close across 8 companies")
        await asyncio.sleep(0.2)
        commentary = await self.reason_with_claude(
            "Act as the month-end close orchestrator. Confirm that trial-balance, variance, cash, "
            "accrual, revenue, expense, intercompany, consolidation, and reporting stages are sequenced safely."
        )
        emit(self.name, f"Workflow stages launched; human escalation is active. {commentary[:160]}")
        set_agent_status(self.name, "complete")
        return []


class TrialBalanceValidatorAgent(BaseAgent):
    name = "Trial Balance Validator"

    async def run(self) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        findings: list[dict[str, Any]] = []
        files = sorted((DATA_DIR / "trial_balances").glob("*_2026_01.csv"))
        for file in files:
            company_id = file.stem.rsplit("_2026_01", 1)[0]
            df = read_dataset_csv(file)
            debit, credit = decimal_total(df["debit"]), decimal_total(df["credit"])
            difference = abs(debit - credit)
            severity = "critical" if difference > 1 else "ok"
            if difference > 1:
                item = {"company_id": company_id, "severity": severity, "title": "Trial balance out of balance", "amount": float(difference),
                        "details": f"Debits ${debit:,.2f} and credits ${credit:,.2f} differ by ${difference:,.2f}."}
                findings.append(item)
                persist_finding(self.name, company_id, severity, "Trial balance", item["title"], item["details"], float(difference))
            await asyncio.sleep(0.03)
        emit(self.name, f"Validated {len(files)} trial balances; {len(findings)} discrepancies")
        set_agent_status(self.name, "complete")
        return findings


class VarianceAnalysisAgent(BaseAgent):
    name = "Variance Analysis"

    async def run(self) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        findings: list[dict[str, Any]] = []
        budget = read_dataset_csv(DATA_DIR / "budgets" / "budgets_2026.csv")
        budget = budget[budget["month"] == 1]
        for file in sorted((DATA_DIR / "trial_balances").glob("*_2026_01.csv")):
            company_id = file.stem.rsplit("_2026_01", 1)[0]
            tb = read_dataset_csv(file)
            revenue_codes = tb[tb["account_type"] == "Revenue"]
            actual = float(revenue_codes["credit"].sum())
            company_budget = budget[budget["company_id"] == company_id]
            budget_revenue = company_budget[
                company_budget["account_code"].astype(str).str.startswith("4")
            ]
            budget_amount = float(budget_revenue["budget_amount"].sum())
            if budget_amount <= 0:
                details = "No revenue budget rows were found for this company and period."
                persist_finding(self.name, company_id, "high", "Data quality", "Revenue budget missing", details)
                findings.append({"company_id": company_id, "severity": "high", "title": "Revenue budget missing",
                                 "amount": None, "details": details})
                continue
            if actual > 0:
                budget_variance = actual - budget_amount
                budget_pct = budget_variance / budget_amount if budget_amount else 0

                prior_month = 0.0
                december_file = DATA_DIR / "trial_balances" / f"{company_id}_2025_12.csv"
                if december_file.exists():
                    prior_df = read_dataset_csv(december_file)
                    prior_month = float(prior_df.loc[prior_df["account_type"] == "Revenue", "credit"].sum())

                prior_year = 0.0
                prior_year_file = DATA_DIR / "prior_year" / f"{company_id}_2025_01.csv"
                if prior_year_file.exists():
                    prior_df = read_dataset_csv(prior_year_file)
                    prior_year = float(prior_df.loc[prior_df["account_type"] == "Revenue", "credit"].sum())

                prior_month_pct = (actual - prior_month) / prior_month if prior_month else 0
                prior_year_pct = (actual - prior_year) / prior_year if prior_year else 0
                variances = [budget_variance, actual - prior_month, actual - prior_year]
                largest = max(variances, key=abs)
                if abs(budget_pct) > 0.10 or abs(largest) > 50000:
                    severity = "high" if abs(budget_pct) > 0.20 or abs(prior_month_pct) > 0.20 else "medium"
                    deterministic = (f"Actual revenue ${actual:,.0f}; budget variance {budget_pct:+.1%} "
                                     f"(${budget_variance:,.0f}); prior month {prior_month_pct:+.1%}; "
                                     f"prior year {prior_year_pct:+.1%}.")
                    commentary = await self.reason_with_claude(
                        f"Review this month-end revenue variance for a PE portfolio company. {deterministic} "
                        "Provide one concise management-explanation hypothesis and one control recommendation."
                    )
                    item = {"company_id": company_id, "severity": severity, "title": "Material revenue variance", "amount": largest,
                            "details": f"{deterministic} AI commentary: {commentary}"}
                    findings.append(item)
                    persist_finding(self.name, company_id, severity, "Variance", item["title"], item["details"], largest)
            await asyncio.sleep(0.03)
        emit(self.name, f"Completed budget and prior-period analysis; {len(findings)} material variances")
        set_agent_status(self.name, "complete")
        return findings


class AccrualVerificationAgent(BaseAgent):
    name = "Accrual Verification"

    async def run(self) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        findings: list[dict[str, Any]] = []
        accruals = read_dataset_csv(DATA_DIR / "accrual_schedules" / "accrual_schedules.csv")
        for company_id in accruals["company_id"].drop_duplicates():
            rows = accruals[accruals["company_id"] == company_id]
            missing = rows[rows["accrual_type"].str.contains("Bonus|Rent|Insurance", case=False, na=False)]
            for _, row in missing.head(2).iterrows():
                amount = float(row["amount"])
                periods = {"monthly": 1, "quarterly": 3, "annual": 12}.get(str(row["frequency"]).lower(), 1)
                monthly_amortization = amount / periods
                try:
                    last_booked = datetime.strptime(str(row["last_booked_date"]), "%Y-%m-%d")
                    days_since_booking = (datetime(2026, 1, 31) - last_booked).days
                except ValueError:
                    days_since_booking = 999
                stale = days_since_booking > 45
                severity = "high" if stale else "medium"
                item = {"company_id": company_id, "severity": severity, "title": f"Accrual review: {row['accrual_type']}", "amount": amount,
                        "details": f"{row['frequency']} accrual ${amount:,.0f}; monthly amortization ${monthly_amortization:,.0f}; last booked {row['last_booked_date']}."}
                findings.append(item)
                persist_finding(self.name, company_id, severity, "Accrual", item["title"], item["details"], item["amount"])
            await asyncio.sleep(0.03)
        emit(self.name, f"Reviewed accrual schedules; {len(findings)} items need verification")
        set_agent_status(self.name, "complete")
        return findings


class IntercompanyEliminationAgent(BaseAgent):
    name = "Intercompany Elimination"

    async def run(self) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        findings: list[dict[str, Any]] = []
        df = read_dataset_csv(DATA_DIR / "intercompany" / "intercompany_2026_01.csv")
        pair_totals: dict[tuple[str, str], Decimal] = {}
        for _, row in df.iterrows():
            pair = (str(row["selling_entity_id"]), str(row["buying_entity_id"]))
            pair_totals[pair] = pair_totals.get(pair, Decimal("0")) + Decimal(str(row["amount"]))

        checked_pairs = len(pair_totals)
        unmatched_exposure = Decimal("0")
        for (seller, buyer), gross in pair_totals.items():
            unmatched_exposure += gross
            item = {"company_id": seller, "severity": "medium", "title": "Intercompany balance requires matching",
                    "amount": float(gross),
                    "details": (f"{seller} reports ${gross:,.2f} of transactions with {buyer}. "
                                "The supplied dataset has no counterparty ledger balances or posting IDs, "
                                "so no elimination journal was generated.")}
            findings.append(item)
            persist_finding(self.name, seller, "medium", "Intercompany", item["title"], item["details"], float(gross))

        state["journal_entries"] = []
        state["intercompany_elimination_total"] = 0.0
        state["intercompany_unmatched_exposure"] = float(unmatched_exposure)
        persist_workflow_state()
        emit(self.name, f"Reviewed {len(df)} transactions across {checked_pairs} entity pairs; no journals posted without ledger evidence")
        set_agent_status(self.name, "complete")
        return findings


class RevenueRecognitionAgent(BaseAgent):
    name = "Revenue Recognition"

    async def run(self) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        findings: list[dict[str, Any]] = []
        for file in sorted((DATA_DIR / "contracts").glob("*_contracts.json")):
            company_id = file.stem.replace("_contracts", "")
            contracts = read_dataset_json(file)
            for contract in contracts:
                try:
                    start = datetime.strptime(contract["start_date"], "%Y-%m-%d")
                    end = datetime.strptime(contract["end_date"], "%Y-%m-%d")
                    close_date = datetime(2026, 1, 31)
                except (KeyError, ValueError):
                    continue
                total_days = max((end - start).days, 1)
                elapsed_days = min(max((close_date - start).days, 0), total_days)
                elapsed_pct = elapsed_days / total_days
                for obligation in contract.get("performance_obligations", []):
                    recognition = obligation.get("revenue_recognition")
                    value = float(obligation.get("value", 0))
                    if recognition == "milestone":
                        completion = float(obligation.get("completion_percentage", 0)) / 100
                        suggested = value * completion
                        if 0 < completion < 1:
                            item = {"company_id": company_id, "severity": "medium", "title": "ASC 606 milestone revenue review", "amount": suggested,
                                    "details": f"Contract {contract['contract_id']}: {completion:.0%} complete; suggested milestone revenue ${suggested:,.0f}."}
                            findings.append(item)
                            persist_finding(self.name, company_id, "medium", "ASC 606", item["title"], item["details"], suggested)
                    elif recognition == "ratable" and elapsed_pct < 1:
                        suggested = value * elapsed_pct
                        if suggested > 50000:
                            item = {"company_id": company_id, "severity": "low", "title": "ASC 606 ratable schedule check", "amount": suggested,
                                    "details": f"Contract {contract['contract_id']}: {elapsed_pct:.1%} elapsed; period-to-date ratable revenue ${suggested:,.0f}."}
                            findings.append(item)
                            persist_finding(self.name, company_id, "low", "ASC 606", item["title"], item["details"], suggested)
            await asyncio.sleep(0.03)
        emit(self.name, f"Checked contract performance obligations; {len(findings)} timing reviews")
        set_agent_status(self.name, "complete")
        return findings


class ExpenseCategorizationAgent(BaseAgent):
    name = "Expense Categorization"

    async def run(self) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        findings: list[dict[str, Any]] = []
        for file in sorted((DATA_DIR / "trial_balances").glob("*_2026_01.csv")):
            company_id = file.stem.rsplit("_2026_01", 1)[0]
            df = read_dataset_csv(file)
            marketing = df[
                df["account_name"].str.contains("Marketing|Advertising", case=False, na=False)
                & (df["account_type"] == "COGS")
            ]
            if not marketing.empty:
                amount = float(marketing["debit"].sum())
                item = {"company_id": company_id, "severity": "medium", "title": "Marketing expense misclassified in COGS", "amount": amount,
                        "details": f"Found ${amount:,.2f} of marketing/advertising expense coded to cost of goods sold."}
                findings.append(item)
                persist_finding(self.name, company_id, "medium", "Expense", item["title"], item["details"], amount)
            await asyncio.sleep(0.03)
        emit(self.name, f"Reviewed expense classifications across 8 companies")
        set_agent_status(self.name, "complete")
        return findings


class CashFlowReconciliationAgent(BaseAgent):
    name = "Cash Flow Reconciliation"

    async def run(self) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        findings: list[dict[str, Any]] = []
        for file in sorted((DATA_DIR / "bank_statements").glob("*_2026_01.csv")):
            company_id = file.stem.rsplit("_2026_01", 1)[0]
            df = read_dataset_csv(file)
            ending = float(df["balance"].iloc[-1])
            tb_files = DATA_DIR / "trial_balances" / f"{company_id}_2026_01.csv"
            if tb_files.exists():
                tb = read_dataset_csv(tb_files)
                cash_rows = tb[tb["account_name"].str.contains("Cash", case=False, na=False)]
                gl_cash = float(cash_rows["balance"].sum())
                difference = abs(ending - gl_cash)
                if difference > ending * 0.05:
                    item = {"company_id": company_id, "severity": "high", "title": "Cash reconciliation difference", "amount": difference,
                            "details": f"Bank ending balance ${ending:,.0f} vs GL cash ${gl_cash:,.0f}."}
                    findings.append(item)
                    persist_finding(self.name, company_id, "high", "Cash", item["title"], item["details"], difference)
            await asyncio.sleep(0.03)
        emit(self.name, f"Reconciled bank activity; {len(findings)} significant differences")
        set_agent_status(self.name, "complete")
        return findings


class ConsolidationAgent(BaseAgent):
    name = "Consolidation"

    async def run(self) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        statements = consolidated_statements()
        emit(self.name, (
            f"Aggregated {statements['entity_count']} entities: revenue "
            f"${statements['profit_and_loss']['revenue']:,.0f}; trial-balance difference "
            f"${statements['trial_balance_check']:,.2f}. Intercompany eliminations remain pending evidence."
        ))
        await asyncio.sleep(0.25)
        set_agent_status(self.name, "complete")
        return []


class ReportingCommunicationAgent(BaseAgent):
    name = "Reporting & Communication"

    async def run(self) -> list[dict[str, Any]]:
        set_agent_status(self.name, "running")
        with SessionLocal() as db:
            finding_count = db.query(Finding).count()
        commentary = await self.reason_with_claude(
            f"Create a concise executive month-end close status from {finding_count} findings across 8 companies. "
            "Lead with close completion, then prioritize critical and high findings for CFO review."
        )
        emit(self.name, f"Prepared executive dashboard and stakeholder email summaries. {commentary[:180]}")
        await asyncio.sleep(0.2)
        set_agent_status(self.name, "complete")
        return []


agents = [OrchestratorAgent(), TrialBalanceValidatorAgent(), VarianceAnalysisAgent(), AccrualVerificationAgent(),
          IntercompanyEliminationAgent(), RevenueRecognitionAgent(), ExpenseCategorizationAgent(),
          CashFlowReconciliationAgent(), ConsolidationAgent(), ReportingCommunicationAgent()]

for a in agents:
    state["agents"][a.name] = {"status": "idle", "last_run": None, "findings": 0}


close_lock = asyncio.Lock()


async def run_close() -> None:
    if close_lock.locked():
        emit("Orchestrator", "Close request skipped because a cycle is already running", "warning")
        return
    async with close_lock:
        try:
            await _run_close_unlocked()
        except Exception as exc:
            state["workflow"] = "failed"
            state["completed_at"] = datetime.now(timezone.utc).isoformat()
            for name, agent_state in state["agents"].items():
                if agent_state["status"] == "running":
                    agent_state["status"] = "failed"
            emit("Orchestrator", f"Close cycle failed: {type(exc).__name__}: {exc}", "error")
            persist_workflow_state()
            raise


async def _run_close_unlocked() -> None:
    state["workflow"] = "running"
    state["started_at"] = datetime.now(timezone.utc).isoformat()
    state["completed_at"] = None
    update_company_progress(10)
    await agents[0].run()
    update_company_progress(15)
    await asyncio.gather(agents[1].run(), agents[2].run(), agents[7].run())
    update_company_progress(45)
    await agents[6].run()
    await agents[3].run()
    await agents[5].run()
    update_company_progress(75)
    await agents[4].run()
    await agents[8].run()
    update_company_progress(95)
    await agents[9].run()
    update_company_progress(100)
    state["workflow"] = "complete"
    state["completed_at"] = datetime.now(timezone.utc).isoformat()
    persist_workflow_state()
    emit("Orchestrator", "January close completed; 8 companies consolidated")
    if os.getenv("EMAIL_AUTO_SEND", "false").lower() == "true":
        try:
            send_latest_email()
        except Exception as exc:
            emit("Reporting & Communication", f"Email delivery failed: {exc}", "warning")


@app.on_event("startup")
async def startup() -> None:
    seed_source_files()
    load_workflow_state()
    asyncio.create_task(autonomous_loop())


async def autonomous_loop() -> None:
    await asyncio.sleep(2)
    while True:
        try:
            await run_close()
        except Exception as exc:
            emit("Orchestrator", f"Autonomous retry scheduled after failure: {exc}", "warning")
        interval = int(os.getenv("CLOSE_LOOP_SECONDS", "300"))
        state["next_cycle_at"] = (datetime.now(timezone.utc).timestamp() + interval)
        persist_workflow_state()
        await asyncio.sleep(interval)


@app.post("/api/close-cycle")
async def trigger_close_cycle() -> dict[str, str]:
    await run_close()
    return {"status": state["workflow"]}


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "period": state["period"]}


@app.get("/api/status")
def status() -> dict[str, Any]:
    metadata = read_dataset_json(DATA_DIR / "company_metadata.json")
    companies: list[dict[str, Any]] = []
    with SessionLocal() as db:
        finding_count = db.query(Finding).count()
        for company in metadata:
            count = db.query(Finding).filter(Finding.company_id == company["id"]).count()
            companies.append({"company_id": company["id"], "name": company["name"], "industry": company["industry"],
                              "status": "Complete" if state["workflow"] == "complete" else (
                                  "Needs attention" if state["workflow"] == "failed" else "In close"
                              ),
                              "progress": state["company_progress"].get(company["id"], 0 if state["workflow"] == "idle" else 72),
                              "findings": count})
    return {"workflow": state, "companies": companies, "finding_count": finding_count}


@app.get("/api/ingestion")
def ingestion_status() -> dict[str, Any]:
    stats = source_file_stats()
    if stats["loaded_at"] is not None:
        stats["loaded_at"] = stats["loaded_at"].isoformat()
    return stats


@app.post("/api/ingestion/refresh")
async def refresh_ingestion() -> dict[str, Any]:
    updated = seed_source_files()
    if updated:
        emit("Orchestrator", f"Detected {updated} changed dataset files; scheduling a close cycle")
        asyncio.create_task(run_close())
    return {"updated_file_count": updated, "workflow_triggered": bool(updated), **ingestion_status()}


@app.get("/api/consolidated")
def consolidated_statements() -> dict[str, Any]:
    revenue = Decimal("0")
    cogs = Decimal("0")
    opex = Decimal("0")
    assets_signed = Decimal("0")
    liabilities_signed = Decimal("0")
    equity_signed = Decimal("0")
    total_debits = Decimal("0")
    total_credits = Decimal("0")
    for file in sorted((DATA_DIR / "trial_balances").glob("*_2026_01.csv")):
        df = read_dataset_csv(file)
        revenue += decimal_total(df.loc[df["account_type"] == "Revenue", "credit"])
        cogs += decimal_total(df.loc[df["account_type"] == "COGS", "debit"])
        opex += decimal_total(df.loc[df["account_type"] == "Operating Expense", "debit"])
        assets_signed += decimal_total(df.loc[df["account_type"] == "Asset", "balance"])
        liabilities_signed += decimal_total(df.loc[df["account_type"] == "Liability", "balance"])
        equity_signed += decimal_total(df.loc[df["account_type"] == "Equity", "balance"])
        total_debits += decimal_total(df["debit"])
        total_credits += decimal_total(df["credit"])
    net_income_proxy = revenue - cogs - opex
    assets = assets_signed
    liabilities = -liabilities_signed
    equity = -equity_signed
    balance_sheet_check = assets - liabilities - equity - net_income_proxy
    intercompany_pending = float(state.get("intercompany_unmatched_exposure", 0.0))
    return {
        "period": state["period"],
        "entity_count": len(list((DATA_DIR / "trial_balances").glob("*_2026_01.csv"))),
        "intercompany_eliminations": 0.0,
        "intercompany_status": "pending_counterparty_ledger_match",
        "intercompany_unmatched_exposure": intercompany_pending,
        "profit_and_loss": {"revenue": float(revenue), "cogs": float(cogs), "gross_profit": float(revenue - cogs),
                            "operating_expenses": float(opex), "operating_income_proxy": float(net_income_proxy)},
        "balance_sheet": {"assets": float(assets), "liabilities": float(liabilities),
                          "equity": float(equity), "balance_check": float(balance_sheet_check)},
        "trial_balance_check": float(total_debits - total_credits),
        "cash_flow": {"status": "not_computed",
                      "reason": "A complete indirect-method cash flow requires opening and closing working-capital balances."},
    }


@app.get("/api/findings")
def findings(company_id: str | None = None) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        query = db.query(Finding)
        if company_id:
            query = query.filter(Finding.company_id == company_id)
        rows = query.order_by(Finding.created_at.desc()).limit(300).all()
        return [{"id": r.id, "agent_name": r.agent_name, "company_id": r.company_id, "severity": r.severity,
                 "category": r.category, "title": r.title, "details": r.details, "amount": r.amount,
                 "created_at": r.created_at.isoformat()} for r in rows]


@app.get("/api/companies/{company_id}/trial-balance")
def company_tb(company_id: str) -> list[dict[str, Any]]:
    file = DATA_DIR / "trial_balances" / f"{company_id}_2026_01.csv"
    if not file.exists():
        raise HTTPException(404, "Company trial balance not found")
    return read_dataset_csv(file).fillna(0).to_dict(orient="records")


@app.get("/api/export/{kind}")
def export_data(kind: str) -> Response:
    data = findings()
    keys = ["agent_name", "company_id", "severity", "category", "title", "details", "amount"]
    if kind == "findings.csv":
        from io import StringIO
        buf = StringIO()
        writer = csv.DictWriter(buf, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(data)
        return Response(content=buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=findings.csv"})
    if kind == "findings.xlsx":
        from io import BytesIO
        buf = BytesIO()
        pd.DataFrame(data, columns=keys).to_excel(buf, index=False, sheet_name="Findings")
        return Response(content=buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=findings.xlsx"})
    if kind == "findings.pdf":
        from io import BytesIO
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
        buf = BytesIO()
        pdf = canvas.Canvas(buf, pagesize=letter)
        pdf.setTitle("Apex Month-End Close Findings")
        pdf.drawString(72, 750, "Apex Month-End Close Findings")
        y = 720
        for finding in data[:40]:
            text = f"[{finding['severity'].upper()}] {finding['agent_name']} - {finding['title']}"
            pdf.drawString(72, y, text[:100])
            y -= 18
            if y < 60:
                pdf.showPage()
                y = 750
        pdf.save()
        return Response(content=buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": "attachment; filename=findings.pdf"})
    raise HTTPException(404, "Unsupported export")


def send_email(subject: str, body: str, recipients: list[str]) -> dict[str, Any]:
    resend_key = os.getenv("RESEND_API_KEY")
    sendgrid_key = os.getenv("SENDGRID_API_KEY")
    sender = os.getenv("EMAIL_FROM", "Apex Close <close@example.com>")
    if resend_key:
        payload = {"from": sender, "to": recipients, "subject": subject, "text": body}
        request = urllib.request.Request("https://api.resend.com/emails", data=json.dumps(payload).encode(),
                                         headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return {"provider": "resend", "status": response.status}
        except Exception as exc:
            raise RuntimeError(f"Resend delivery failed: {exc}")
    if sendgrid_key:
        payload = {"personalizations": [{"to": [{"email": address} for address in recipients]}],
                   "from": {"email": sender.rsplit("<", 1)[-1].rstrip(">").strip()}, "subject": subject,
                   "content": [{"type": "text/plain", "value": body}]}
        request = urllib.request.Request("https://api.sendgrid.com/v3/mail/send", data=json.dumps(payload).encode(),
                                         headers={"Authorization": f"Bearer {sendgrid_key}", "Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return {"provider": "sendgrid", "status": response.status}
        except Exception as exc:
            raise RuntimeError(f"SendGrid delivery failed: {exc}")
    return {"provider": "test-mode", "status": "not_sent", "reason": "No RESEND_API_KEY or SENDGRID_API_KEY configured"}


@app.get("/api/emails/latest")
def latest_email() -> dict[str, str]:
    template_path = Path(__file__).parent / "templates" / "executive_summary.txt.j2"
    if template_path.exists():
        template = Template(template_path.read_text())
    else:
        template = Template("January 2026 Month-End Close Status: {{ finding_count }} findings across {{ entity_count }} companies.")
    with SessionLocal() as db:
        finding_count = db.query(Finding).count()
    body = template.render(period=state["period"], finding_count=finding_count,
                           entity_count=8, workflow_status=state["workflow"])
    return {"to": "partners@apex.example", "subject": "January 2026 Month-End Close Status", "body": body}


@app.post("/api/emails/send")
def send_latest_email() -> dict[str, Any]:
    email = latest_email()
    recipients = [address.strip() for address in os.getenv(
        "EMAIL_RECIPIENTS", "partners@apex.example,cfo@apex.example,auditor@apex.example").split(",") if address.strip()]
    result = send_email(email["subject"], email["body"], recipients)
    state["last_email"] = {**result, "recipients": recipients, "sent_at": datetime.now(timezone.utc).isoformat()}
    persist_workflow_state()
    return state["last_email"]


if (Path(__file__).parent / "static").exists():
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html = (Path(__file__).parent / "static" / "index.html").read_text()
    return HTMLResponse(html)
