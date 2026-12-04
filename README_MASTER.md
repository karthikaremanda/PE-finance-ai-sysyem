# Agentic AI Platform - Developer Assignment

**Format**: Remote — work from anywhere, on your own schedule.
**Time**: 5 days. Deadline **Thursday, 24 September 2026**.
**Submission**: Private GitHub repo, access granted to @darsh-vaishnani and @sreeragee.

This is the practical assignment we use at **Fyntwin** to see how you build.

## Overview

This assignment asks you to build a production-grade, autonomous agentic AI system for private
equity finance operations, using the Agno Framework and Claude/OpenAI/Gemini.

**What we're looking for**: someone who can architect a sophisticated multi-agent system, write
clean production code, and understand the finance domain well enough to make
the agents genuinely useful.

---

## Assignment

### Multi-Company Month-End Close Orchestration
**Focus**: Month-end close automation across 8 portfolio companies  
**Complexity**: High orchestration complexity, complex accounting rules  
**Best for**: Developers with accounting/ERP background

**Key challenges**:
- Complex multi-company consolidation with intercompany eliminations
- Revenue recognition (ASC 606) compliance
- Variance analysis with AI-generated commentary
- Trial balance validation and accrual management

---

## Universal Technical Requirements

This assignment has the following core requirements:

### Required Technology Stack

#### Core Framework
- **Agno Framework** (latest stable version) - Multi-agent orchestration
- **LLM** - Claude/Gemini/OpenAI
- **Python** - Latest stable version

#### Frontend
Your choice — no required framework or libraries. See the UI section below; keep it small.

#### Backend
- **Python with FastAPI** (Agno is a Python framework, so the agent layer is Python)
- **PostgreSQL** (primary database)
- **Redis** (agent coordination, caching, pub/sub)
- **Celery** (task queue / scheduling)
- **SQLAlchemy** (ORM)

#### Email & Notifications
- **SendGrid** or **Resend** for production email delivery
- **Jinja2** for templates

#### Infrastructure
- **Docker & Docker Compose** (required)
- Setup time: < 15 minutes from clone to running app

### Agent Requirements

**10 agents**:
- 1 Orchestrator/Master Agent (required)
- 9 Specialized Agents (spelled out in the assignment doc)
- All agents must use Agno Framework for coordination
- All agents must use Claude API for reasoning

**Agent capabilities**:
- Autonomous operation (scheduled triggers, event-driven workflows, ad-hoc triggers)
- Inter-agent communication (shared memory, handoffs)
- Decision making within defined guardrails
- Human escalation for edge cases

### Autonomous Operation Requirements

**Critical**: System must work WITHOUT manual triggering.

✅ **Required autonomous behaviors**:
- Scheduled jobs (daily, weekly, monthly)
- Event-driven workflows (data arrives → agents activate)
- Proactive email alerts (agents detect issues → send emails)
- Continuous monitoring (real-time data updates)
- Self-healing (retry logic, error recovery)

❌ **Not acceptable**:
- "Run Analysis" button users must click
- Manual triggering of agent workflows
- Static dashboards without live updates
- Email templates that require manual sending

### Email & Notification Requirements

**Automated email delivery**:
- Daily/weekly summary emails (scheduled)
- Real-time alerts (triggered by conditions)
- Stakeholder-specific content (personalized)
- Production-ready templates (professional, branded)

**Email types to implement**:
- Executive summaries (to PE partners, CFOs)
- Issue alerts (critical findings requiring attention)
- Status updates (progress reports)
- Insights & recommendations (AI-generated)

### UI Requirements

**Deliberately minimal — 5 of 100 points, and design is not graded.**

Build just enough of a screen to demo the system: something we can open and immediately see the
agents running and what they found. One page clears the bar. Use any stack you like, or none —
React, plain HTML, Streamlit, Gradio, whatever is fastest for you.

**It needs to show**:
- Agents working live, with no "run" button pressed
- What each agent found
- Close status across the 8 companies
- Enough drill-down into one company to show the numbers are real

**Not required**: polish, responsive layouts, a design system, charts, a settings screen, exports.
Readable and honest beats pretty. Spend the time on the agents instead.

### Data Quality Standards

**Your solution must**:
- Load provided sample data correctly
- Handle data validation and errors gracefully
- Maintain data integrity (financial math must be correct)
- Support time-series analysis (historical trends)
- Enable export (CSV, Excel, PDF)

### Code Quality Standards

**Required**:
- Python type hints on the backend (this is what we review)
- Meaningful variable/function names
- Error handling throughout
- Environment variable configuration
- Comments for complex logic

**Bonus**:
- Unit tests for critical functions
- Integration tests for agent workflows
- API documentation (Swagger/OpenAPI)
- Performance optimization

---

## Sample Datasets

Realistic, production-quality datasets provided for each assignment:

- 8 portfolio companies, 3 months of detailed trial balances, budgets, and intercompany transactions

**Dataset characteristics**:
- Realistic industry-specific metrics
- Intentional issues for agents to find (miscategorizations, missing accruals, variances)
- Sufficient volume for meaningful analysis
- Proper financial relationships (debits=credits, assets=liabilities+equity)

📋 [Full Dataset Specifications](./dataset_specifications.md)

---

## Deliverables Checklist

### 1. Fully Functional Platform ✅
- [x] All required agents operational
- [x] A minimal UI that shows the agents working
- [x] Backend API functional
- [x] Database seeded with sample data
- [x] Autonomous workflows executing correctly
- [x] Emails being sent (can use test mode)

### 2. Source Code 💻
- [ ] Complete GitHub repository (private with access)
- [ ] Clean commit history (meaningful messages)
- [ ] `.gitignore` properly configured
- [ ] No sensitive credentials committed

### 3. Documentation 📚
- [x] `README.md` with setup instructions
- [x] Architecture diagram (system design)
- [x] Agent workflow diagrams
- [x] Database schema documentation
- [x] API documentation (if applicable)
- [x] Known limitations / future improvements

### 4. Docker Setup 🐳
- [x] `Dockerfile(s)` for all services
- [x] `docker-compose.yml` for full stack
- [x] `.env.example` with all required variables
- [x] Setup completes in < 15 minutes

### 5. Video Demo 🎥
- [ ] 5-8 minute walkthrough video
- [ ] Show autonomous operation (no clicking "run" buttons)
- [ ] Demonstrate agent activity in real time
- [ ] Show email generation
- [ ] Walk through key features
- [ ] Upload to YouTube (unlisted) or Google Drive (link sharing on)

### 6. Written Summary 📝
- [x] Brief description of approach (500-1000 words)
- [x] Key architectural decisions and rationale
- [x] Challenges faced and solutions
- [x] What you'd improve with more time

---

## Evaluation Criteria

### Agent Implementation (40-45 points)
- **Agent intelligence**: Do agents make sound decisions?
- **Agno Framework usage**: Proper implementation of framework patterns?
- **LLM API utilization**: Well-engineered prompts? Effective use of reasoning?
- **Inter-agent collaboration**: Do agents coordinate effectively?
- **Error handling**: Graceful degradation? Retry logic?

### Autonomous Operation (20-25 points)
- **Scheduling**: Jobs execute on schedule?
- **Event-driven workflows**: Triggered correctly by events?
- **Proactive behavior**: Agents detect issues and act autonomously?
- **Email delivery**: Automated emails sent correctly?
- **Continuous monitoring**: System runs without manual intervention?

### Code Quality (10-15 points)
- **Readability**: Clean, understandable code?
- **Type safety**: Python type hints used properly?
- **Error handling**: Comprehensive error management?
- **Architecture**: Well-organized, maintainable structure?
- **Best practices**: Following framework/language conventions?

### UI (5 points)
- Can we see the agents working, and what they found?
- Is it legible?

Design quality is not scored.

### Domain Understanding (10-15 points)
- **Financial accuracy**: Calculations correct?
- **Business logic**: Appropriate handling of finance concepts?
- **Realistic insights**: AI-generated content makes sense?
- **Stakeholder value**: Would this genuinely help a CFO/PE partner?

### Documentation (5 points)
- **Setup clarity**: Can someone else run it easily?
- **Architecture explanation**: System design well-documented?
- **Code comments**: Complex logic explained?

### How to Submit

**1. Code Repository**
- Create a **private** GitHub repo and grant read access to **@darsh-vaishnani** and **@sreeragee**
- That repo access *is* the submission — there is nothing to email

**2. Video Demo**
- Upload to YouTube (unlisted) or Google Drive — either is fine, pick whichever you prefer
- Put the link at the top of the repository `README.md`, and make sure we can open it

**3. Tell us it's ready**
- Open an issue in your own repo titled `Submission ready` and tag **@darsh-vaishnani** and **@sreeragee**
- In that issue include: video link, any special setup notes, and anything you want us to look at first

**4. Optional: Live Demo**
If the initial review goes well, we may schedule a 30-min remote demo where you:
- Walk through your code
- Explain architectural decisions
- Demonstrate the platform live
- Answer technical questions

---

## Deadline

You have **5 days** to build this. Submit any time from the fifth day onward, with the final
deadline **Thursday, 24 September 2026**.

If something comes up and you need more time, tell us before the deadline rather than after —
we'd rather move the date than receive a half-finished system.

---

## Evaluation Timeline

- **Initial review**: 2-3 business days
- **Feedback**: a clear yes/no with brief notes either way
- **If it's a yes**: invited to a final round (technical deep-dive + culture fit), all remote

---

## Frequently Asked Questions

**Q: Can I use a different tech stack?**  
A: Agno Framework + an LLM API are required, and the backend is Python (Agno is Python-only). The frontend is entirely your choice. Other dependencies (databases, queues) must align with the requirements above.

**Q: How much time should I spend on UI vs agents?**  
A: Almost all of it on the agents and backend. The UI is worth 5 points and we don't grade design — build the smallest screen that lets us watch your system work, and build it last.

**Q: Do I need to handle authentication?**  
A: No. Assume single-user local deployment. Focus on core functionality.

**Q: Can I use AI coding assistants (Cursor, Copilot)?**  
A: Yes, absolutely. We use them too. We're evaluating your system design and problem-solving, not whether you can type boilerplate.

**Q: What if I get stuck?**  
A: Open an issue in your repo and tag **@darsh-vaishnani** or **@sreeragee**. We respond within 24 hours. Don't suffer in silence.

**Q: Is the dataset real?**  
A: No, it's synthetic but realistic. Generated to mirror actual PE portfolio company data.

**Q: Can I modify the dataset?**  
A: You can transform/clean it, but must demonstrate loading the original first. Document any changes.

**Q: How much should I document?**  
A: README should be clear enough for another developer to run your app in 15 minutes. More is fine, but don't over-invest.

**Q: Should I deploy to cloud?**  
A: Not required. Docker Compose local deployment is sufficient. Cloud deployment is bonus, not expected.

**Q: What about bonus challenges?**  
A: Optional. Only attempt if you've nailed core requirements. Better to have excellent core than mediocre core + partial bonuses.

**Q: Can I see example submissions?**  
A: No, to maintain fairness. But your video demo should show what "good" looks like.

---

## Contact & Support

**GitHub**: **@darsh-vaishnani** and **@sreeragee** — tag either of us in an issue on your repo  
**Response time**: Within 24 hours on business days

**Questions encouraged about**:
- Technical clarifications
- Dataset issues
- Setup problems
- Timeline adjustments

**We won't answer**:
- "How would you implement X?" (that's what we're evaluating)
- "Is this approach good enough?" (trust your judgment)
- "Can you review my code before submission?" (no pre-reviews)

---

## What Happens After Submission?

### If we move forward
1. **Technical deep-dive** (60 min): walk through your code, architecture decisions, trade-offs
2. **Pair programming session** (45 min): extend your system with a new feature
3. **Team fit** (30 min): meet the team, discuss ways of working
4. **Offer**: competitive pay, fully remote

All four are remote calls.

### Timeline
- Day 1: you submit the assignment (by Thursday, 24 September 2026)
- Day 2: our initial review
- Day 3-4: final round interviews (remote)
- Day 4-5: offer, if it's a yes

---

## Why This Assessment?

**Standard coding interviews test:**
- Algorithm knowledge
- Data structures
- Leetcode-style problems

**Our assessment tests:**
- Real-world system design
- Autonomous AI agent orchestration
- Production code quality
- Domain understanding (finance)
- End-to-end delivery (agents + backend + AI)

**We believe** this better predicts success in the actual role: building autonomous AI systems for complex finance operations at PE firms.

---

## Final Notes

**Remember**: We're not looking for perfection. We're looking for:
- Clear thinking and good judgment
- Production-quality engineering
- Genuine understanding of the problem domain
- Ability to ship complete, working systems

**Your assignment should demonstrate**: "This person can build the platform we envision."

Good luck — we're excited to see what you build. 🚀