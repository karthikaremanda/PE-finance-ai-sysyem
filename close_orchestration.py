"""Reusable close workflow definitions and deterministic accounting controls."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Iterable, Mapping, Sequence


PORTFOLIO_COMPANY_ID = "__portfolio__"
TASK_COMPLETE_STATUSES = frozenset({"complete", "complete_with_exceptions"})
REQUIRED_COMPANY_APPROVALS = ("Finance Manager", "Controller")
REQUIRED_PORTFOLIO_APPROVALS = ("Group CFO",)
ALLOWED_APPROVAL_ROLES = frozenset(
    {"Accountant", "Finance Manager", "Controller", "Group CFO", "Administrator"}
)


@dataclass(frozen=True)
class TaskDefinition:
    key: str
    name: str
    dependencies: tuple[str, ...] = ()
    portfolio_level: bool = False


COMPANY_TASKS: tuple[TaskDefinition, ...] = (
    TaskDefinition("trial_balance_import", "Trial balance import"),
    TaskDefinition("variance_analysis", "Variance analysis", ("trial_balance_import",)),
    TaskDefinition("bank_reconciliation", "Bank reconciliation", ("trial_balance_import",)),
    TaskDefinition(
        "accounts_receivable_reconciliation",
        "Accounts receivable reconciliation",
        ("trial_balance_import",),
    ),
    TaskDefinition(
        "accounts_payable_reconciliation",
        "Accounts payable reconciliation",
        ("trial_balance_import",),
    ),
    TaskDefinition(
        "intercompany_reconciliation",
        "Intercompany reconciliation",
        ("trial_balance_import",),
    ),
    TaskDefinition(
        "accruals_and_adjustments",
        "Accruals and adjustments",
        ("trial_balance_import",),
    ),
    TaskDefinition("revenue_recognition", "Revenue recognition", ("trial_balance_import",)),
    TaskDefinition(
        "expense_categorization",
        "Expense categorization",
        ("trial_balance_import",),
    ),
    TaskDefinition(
        "journal_validation",
        "Journal validation",
        ("accruals_and_adjustments",),
    ),
    TaskDefinition(
        "financial_statement_preparation",
        "Financial statement preparation",
        (
            "bank_reconciliation",
            "accounts_receivable_reconciliation",
            "accounts_payable_reconciliation",
            "journal_validation",
            "variance_analysis",
            "revenue_recognition",
            "expense_categorization",
        ),
    ),
    TaskDefinition(
        "review_and_approval",
        "Automated close controls",
        (
            "financial_statement_preparation",
            "intercompany_reconciliation",
            "accruals_and_adjustments",
        ),
    ),
    TaskDefinition("company_close", "Company close", ("review_and_approval",)),
)

PORTFOLIO_TASKS: tuple[TaskDefinition, ...] = (
    TaskDefinition(
        "group_cfo_approval",
        "Automated portfolio close gate",
        portfolio_level=True,
    ),
    TaskDefinition(
        "portfolio_consolidation",
        "Portfolio consolidation",
        ("group_cfo_approval",),
        portfolio_level=True,
    ),
)


class TaskConfigurationError(ValueError):
    """Raised when a configured task graph has missing dependencies or a cycle."""


class JournalValidationError(ValueError):
    """Raised when a journal does not satisfy deterministic accounting controls."""


def validate_task_graph(definitions: Sequence[TaskDefinition]) -> tuple[str, ...]:
    """Validate dependencies and return a stable topological ordering."""
    by_key = {definition.key: definition for definition in definitions}
    if len(by_key) != len(definitions):
        raise TaskConfigurationError("Task keys must be unique.")

    for definition in definitions:
        missing = set(definition.dependencies) - by_key.keys()
        if missing:
            raise TaskConfigurationError(
                f"Task '{definition.key}' has unknown dependencies: {sorted(missing)}"
            )

    ordered: list[str] = []
    remaining = set(by_key)
    while remaining:
        ready = sorted(
            key
            for key in remaining
            if set(by_key[key].dependencies).isdisjoint(remaining)
        )
        if not ready:
            raise TaskConfigurationError(
                f"Task graph contains a dependency cycle: {sorted(remaining)}"
            )
        ordered.extend(ready)
        remaining.difference_update(ready)
    return tuple(ordered)


def validate_journal_lines(
    lines: Sequence[Mapping[str, Any]],
    account_mappings: Mapping[str, str] | None = None,
    exchange_rate: Decimal | None = None,
) -> tuple[Decimal, Decimal]:
    """Validate debit/credit line shape, account mapping and currency-rate evidence."""
    if not lines:
        raise JournalValidationError("A journal must contain at least one line.")

    debits = Decimal("0")
    credits = Decimal("0")
    mappings = account_mappings or {}
    for index, line in enumerate(lines, start=1):
        account_code = str(line.get("account_code", "")).strip()
        if not account_code:
            raise JournalValidationError(f"Line {index} is missing account_code.")
        if mappings and account_code not in mappings:
            raise JournalValidationError(
                f"Account {account_code} has no configured group account mapping."
            )
        try:
            debit = Decimal(str(line.get("debit", 0)))
            credit = Decimal(str(line.get("credit", 0)))
        except Exception as exc:
            raise JournalValidationError(f"Line {index} has an invalid amount.") from exc
        if not debit.is_finite() or not credit.is_finite() or debit < 0 or credit < 0:
            raise JournalValidationError(
                f"Line {index} debit and credit must be finite, non-negative amounts."
            )
        if debit and credit:
            raise JournalValidationError(
                f"Line {index} cannot contain both a debit and a credit."
            )
        debits += debit
        credits += credit

    if exchange_rate is not None and (
        not exchange_rate.is_finite() or exchange_rate <= 0
    ):
        raise JournalValidationError("The configured exchange rate must be positive.")
    if debits != credits:
        raise JournalValidationError(
            f"Journal is out of balance: debits {debits} != credits {credits}."
        )
    return debits, credits


def convert_currency(amount: Decimal, exchange_rate: Decimal | None) -> Decimal:
    """Convert using explicit, positive FX evidence; never infer a missing rate."""
    if exchange_rate is None:
        raise JournalValidationError(
            "Currency conversion requires an explicit configured exchange rate."
        )
    if not exchange_rate.is_finite() or exchange_rate <= 0:
        raise JournalValidationError("The configured exchange rate must be positive.")
    return (amount * exchange_rate).quantize(Decimal("0.01"))


def find_intercompany_mismatches(
    postings: Iterable[Mapping[str, Any]],
    tolerance: Decimal = Decimal("0.01"),
) -> list[dict[str, Any]]:
    """Compare documented receivable/payable postings by shared transaction ID."""
    grouped: dict[str, dict[str, Decimal]] = {}
    for posting in postings:
        reference = str(posting.get("transaction_id", "")).strip()
        side = str(posting.get("side", "")).strip().lower()
        if not reference or side not in {"receivable", "payable"}:
            continue
        amount = Decimal(str(posting.get("amount", 0)))
        if not amount.is_finite() or amount < 0:
            continue
        values = grouped.setdefault(
            reference, {"receivable": Decimal("0"), "payable": Decimal("0")}
        )
        values[side] += amount

    mismatches: list[dict[str, Any]] = []
    for reference, values in sorted(grouped.items()):
        difference = values["receivable"] - values["payable"]
        if abs(difference) > tolerance:
            mismatches.append(
                {
                    "transaction_id": reference,
                    "receivable": values["receivable"],
                    "payable": values["payable"],
                    "difference": difference,
                }
            )
    return mismatches


def company_task_dependencies() -> dict[str, tuple[str, ...]]:
    """Return company task dependencies in the persisted task-key format."""
    validate_task_graph(COMPANY_TASKS)
    return {task.key: task.dependencies for task in COMPANY_TASKS}
