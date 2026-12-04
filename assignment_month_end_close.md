# Assignment: Multi-Company Month-End Close Orchestration System

**Format**: Remote — build it wherever you are, on your own schedule.
**Time**: 5 days. Deadline **Thursday, 24 September 2026**.
**Submission**: Private GitHub repo, access granted to @darsh-vaishnani and @sreeragee.

## Overview
Build an autonomous agentic AI platform that orchestrates month-end close processes across multiple portfolio companies in a Private Equity fund. The system should work continuously without user prompts, coordinating 10+ specialized agents to handle variance analysis, accrual verification, intercompany eliminations, and consolidated reporting.

## Business Context
You're building for "Apex Capital Partners" - a PE firm managing 8 portfolio companies across manufacturing, SaaS, and retail sectors. Monthly close takes 12-15 days manually. Your platform should reduce this to 1-2 days with 95%+ automation and real-time stakeholder updates.

## Tech Stack Requirements

### Core Framework
- **Agno Framework** (latest version) - Multi-agent orchestration
- **LLM** - Claude/Gemini/OpenAI
- **Python** - Latest stable version

### Frontend
Your choice, entirely. No required framework, component library, or charting library.
Use whatever gets a working screen up fastest — React, plain HTML, Streamlit, Gradio, anything.
The only requirement is that it can display live agent activity as it happens (WebSocket, SSE,
or polling — your call).

### Backend
- **PostgreSQL** (financial data storage)
- **Redis** (agent state management, task queues)
- **Celery** (job scheduling for continuous operations)
- **SQLAlchemy** (database access)
- **FastAPI** with **Pydantic** validation

### Email & Notifications
- **SendGrid** or **Resend** (production email delivery)
- **Jinja2** (email templates)

### Infrastructure
- **Docker** & **Docker Compose**
- **Environment variable** management (.env with validation)

## Required Agents (10 Total)

### 1. **Orchestrator Agent** (Master Controller)
- Coordinates all agents, manages workflow state
- Monitors progress across all 8 portfolio companies
- Escalates issues requiring human intervention
- Sends daily executive summary emails

### 2. **Trial Balance Validator Agent**
- Ingests trial balance data from each portfolio company
- Validates debits = credits for each entity
- Flags accounts with unexpected balances
- Runs account reconciliation checks

### 3. **Variance Analysis Agent**
- Compares actual vs. budget, actual vs. prior month
- Identifies variances >10% or >$50K
- Generates variance commentary using Claude
- Prioritizes variances requiring management explanation

### 4. **Accrual Verification Agent**
- Reviews accrued expenses, deferred revenue
- Verifies supporting documentation exists
- Calculates amortization schedules
- Flags missing or incorrect accruals

### 5. **Intercompany Elimination Agent**
- Identifies intercompany transactions across portfolio companies
- Validates elimination entries
- Ensures intercompany balances net to zero at consolidation
- Generates elimination journal entries

### 6. **Revenue Recognition Agent**
- Validates revenue recognition per ASC 606
- Checks contract terms, performance obligations
- Identifies revenue timing issues
- Suggests adjusting entries

### 7. **Expense Categorization Agent**
- Reviews expense GL accounts
- Reclassifies miscategorized expenses
- Validates department/cost center allocations
- Suggests chart of accounts improvements

### 8. **Cash Flow Reconciliation Agent**
- Reconciles cash accounts to bank statements
- Identifies outstanding items
- Validates cash flow statement indirect method calculations
- Flags unusual cash movements

### 9. **Consolidation Agent**
- Aggregates data from all 8 portfolio companies
- Applies GAAP consolidation rules
- Generates consolidated P&L, Balance Sheet, Cash Flow
- Produces investor-ready financial packages

### 10. **Reporting & Communication Agent**
- Generates executive dashboards
- Creates variance reports, KPI scorecards
- Sends automated email updates to stakeholders
- Prepares board-ready presentation materials

## Multi-Agent Collaboration Requirements

### Orchestration Pattern
```
Orchestrator Agent (Master)
├── Parallel Execution Group 1 (Per Company)
│   ├── Trial Balance Validator
│   ├── Variance Analysis
│   └── Cash Flow Reconciliation
├── Sequential Execution Group 2
│   ├── Accrual Verification
│   ├── Revenue Recognition
│   └── Expense Categorization
├── Cross-Company Group 3
│   └── Intercompany Elimination
└── Final Consolidation Group 4
    ├── Consolidation Agent
    └── Reporting & Communication Agent
```

### Agent Communication
- Agents must use **shared memory** (Redis) for handoffs
- Each agent updates a central **workflow state machine**
- Agents emit events that trigger downstream agents
- Implement **retry logic** with exponential backoff

### Autonomous Operation
- System runs on **scheduled triggers** (daily at 9 AM, hourly during close week)
- Agents detect data changes and self-initiate work
- No manual "run" button - fully autonomous
- Continuous monitoring with agent health checks

## Real-World Dataset Provided

### Dataset Structure
You'll receive realistic financial data for 8 portfolio companies:

1. **TechForge SaaS** - $45M ARR SaaS company
2. **PrecisionMfg Inc** - $120M manufacturing
3. **RetailCo** - $200M multi-location retail
4. **HealthServices Plus** - $35M healthcare services
5. **LogisticsPro** - $80M transportation/logistics
6. **IndustrialSupply Co** - $150M distribution
7. **DataAnalytics Corp** - $25M professional services
8. **EcoPackaging Ltd** - $60M sustainable packaging

### Data Files (CSV/JSON format)
- `trial_balances/` - Monthly trial balances for each company
- `budgets/` - Annual budget by month, GL account, entity
- `prior_year/` - Prior year comparatives
- `intercompany/` - Intercompany transaction details
- `contracts/` - Revenue contracts (for Rev Rec agent)
- `bank_statements/` - Mock bank statement data
- `accrual_schedules/` - Standard accrual templates

### Sample Data Characteristics
- **Realistic GL account structure** (4-digit account codes, standard GAAP categories)
- **Common accounting issues** intentionally planted (miscategorized expenses, missing accruals, timing differences)
- **Intercompany transactions** between entities requiring elimination
- **Variances** requiring investigation (material budget overruns, unexpected spikes)
- **3 months of data** (current month + 2 prior for trend analysis)

## UI Requirements

**Keep this small. The UI is worth 5 of 100 points and we are not grading design.**

Do not spend your 5 days on the frontend. We want just enough of a screen to watch your system
work — something we can open during your demo and immediately see what the agents are doing.
Build the backend and the agents first; put a thin UI on top at the end.

**What the UI has to do** — one page is fine:
- Show the agents running, live, without anyone clicking a "run" button
- Show what each agent found (variances, missing accruals, unreconciled items)
- Show close status per company across the 8 portfolio companies
- Let us drill into one company's numbers far enough to see the work is real

That's the whole bar. A single page with a live log, a status list, and a table clears it.

**What we are not asking for**: polish, responsive breakpoints, a design system, animations,
a settings screen, PDF export, or a particular component library. If it's readable and it
honestly shows what you built, it's done. A plain but clear screen scores the same as a
beautiful one.

**Anything beyond that is optional.** If you have spare time, put it into the agents, not here.

## Real-Time & Autonomous Features

### Continuous Operation
```python
# Example: scheduled orchestration (Celery beat)
@app.on_after_configure.connect
def setup_periodic_tasks(sender, **kwargs):
    sender.add_periodic_task(crontab(hour=9, minute=0),
                             orchestrator.initiate_month_end_close.s())

# Event-driven agent triggering
@event_bus.on('trial_balance_validated')
async def on_trial_balance_validated(company_id: str):
    await variance_agent.analyze(company_id)
    await accrual_agent.verify(company_id)
```

### Email Updates
- **Daily Summary**: Sent every morning with progress update
- **Issue Alerts**: Immediate email when critical issue found
- **Completion Notice**: When close process finishes
- **Stakeholder Reports**: Weekly consolidated results to PE partners

Email recipients by role:
- CFOs of each portfolio company
- Apex Capital Partners investment team
- External auditors (read-only summary)

### Pushing Live Updates to the UI
However you do it — WebSocket, server-sent events, or the UI polling an endpoint — agent
activity has to reach the screen as it happens, without anyone pressing a button.

## Deliverables

### 1. Fully Functional Platform
- Complete multi-agent system using Agno
- A minimal UI that demonstrates the system (see UI Requirements — keep it small)
- Backend API with all agents implemented
- Database schema with seed data loaded

### 2. Architecture Documentation
- System architecture diagram
- Agent interaction flow diagrams
- Database schema documentation
- API documentation (endpoints, payloads)

### 3. Setup Instructions
- Docker Compose configuration
- Environment variables template
- Seed data loading scripts
- Step-by-step setup guide (< 15 minutes to run locally)

### 4. Video Demonstration (5-8 minutes)
Upload to YouTube (unlisted) or Google Drive — your choice — and put the link in the repo `README.md`.
- Show autonomous operation (agents working without clicks)
- Demonstrate agents working in real time
- Show email generation
- Walk through a complete close process for one company

### 5. Code Quality
- Python type hints on the backend (this is where we look)
- Meaningful variable names
- Comments for complex agent logic
- Error handling throughout

## Evaluation Criteria (100 Points)

### Agent Implementation (45 points)
- All 10 agents functional and purpose-built
- Correct use of Agno framework patterns
- Claude prompts well-engineered for financial reasoning
- Agents collaborate effectively (handoffs work)

### Autonomous Operation (25 points)
- System runs without manual triggering
- Scheduled jobs execute correctly
- Event-driven workflows function properly
- Continuous monitoring implemented

### UI (5 points)
- Can we see the agents working?
- Can we see what they found?
- Is it legible?

That's it. Design quality is not scored.

### Email & Notifications (10 points)
- Emails generated correctly
- Templates professional and clear
- Right recipients get right information
- Links back to platform work

### Code Quality (10 points)
- Clean, maintainable code
- Proper error handling
- Type hints used correctly
- Good separation of concerns

### Documentation (5 points)
- Clear setup instructions
- Architecture well-explained
- Code comments where needed


## Bonus Challenges (+10 points each)

1. **Predictive Close Timeline**: Use historical data to predict when close will complete
2. **Natural Language Query**: Allow CFOs to ask questions like "Why is SG&A up 15% at TechForge?"
3. **Auto-Generated Journal Entries**: Agents create and post correcting entries automatically
4. **Audit Trail Export**: Comprehensive audit log for external auditors

## Questions?
Open an issue in your repo and tag **@darsh-vaishnani** or **@sreeragee**, or reach either of
us on GitHub directly. Ask early — we'd rather unblock you than have you guess.

---

**Good luck! We're excited to see how you architect autonomous financial close operations.**