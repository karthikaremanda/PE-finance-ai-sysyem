# Assignment 1: Month-End Close Sample Data

## Dataset Overview
This dataset contains realistic financial data for 8 portfolio companies spanning 3 months (Nov 2025 - Jan 2026).

## Generated: 2026-12-03 19:49:03

## Directory Structure
```
.\assignment1_data/
├── trial_balances/       # Monthly trial balances for each company
├── budgets/             # 2026 annual budgets
├── prior_year/          # Prior year comparatives (2024-2025)
├── intercompany/        # Intercompany transactions requiring elimination
├── bank_statements/     # Mock bank statements
├── accrual_schedules/   # Standard accrual templates
├── contracts/           # ASC 606 revenue contracts (for the Rev Rec agent)
└── company_metadata.json # Company profiles
```

## Portfolio Companies
- TechForge SaaS: $45,000,000 revenue, SaaS
- PrecisionMfg Inc: $120,000,000 revenue, Manufacturing
- RetailCo: $200,000,000 revenue, Retail
- HealthServices Plus: $35,000,000 revenue, Healthcare Services
- LogisticsPro: $80,000,000 revenue, Transportation
- IndustrialSupply Co: $150,000,000 revenue, Distribution
- DataAnalytics Corp: $25,000,000 revenue, Professional Services
- EcoPackaging Ltd: $60,000,000 revenue, Manufacturing

## Data Validation
Total trial balances generated: 24
Total budget records: 1548
Total intercompany transactions: 120
Total accrual schedules: 1008

## Seeded Review Scenarios
1. RetailCo has a $25,000 January 2026 marketing reclassification from operating expense to COGS; the trial balance remains balanced.
2. TechForge SaaS rent accrual schedule was last booked on 2025-10-31 and is stale for the January 2026 close.
3. Intercompany transactions are operational evidence only; counterparty ledger matches are not supplied, so elimination entries must not be inferred from this file.
4. Bank statements are synthetic; differences from GL cash require reconciliation rather than automatic adjustment.

## Loading Instructions
```python
import pandas as pd

# Load trial balance
tb = pd.read_csv('trial_balances/techforge_saas_2026_01.csv')

# Validate it balances
assert abs(tb['debit'].sum() - tb['credit'].sum()) < 0.01

# Load all budgets
budgets = pd.read_csv('budgets/budgets_2026.csv')
```

## Questions?
See the main assignment document, or tag @darsh-vaishnani / @sreeragee on GitHub
