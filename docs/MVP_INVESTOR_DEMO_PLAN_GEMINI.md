# [Gemini] MVP Investor Demo Plan: Harness-Orch

- **Author / Source:** Gemini (`gemini-mvp-plan`)
- **Date:** 2026-12-27
- **Context:** Rebuilt after incorporating `docs/Mistral analysis.md` and `docs/CRITICAL_REVIEW.md` for a solo-founder investor demo on an Apple M3 (16 GB RAM) MacBook.

---

## 1. The Investor Narrative & Honest Claim

**What you are pitching:**
- **Problem:** Enterprises cannot trust autonomous agents because harnesses treat the model as a static constant and gateways do not see run state, approvals, or tool policy.
- **Solution:** A thin control plane sitting **outside the model** that enforces hard spend caps, fail-closed policy, human approval gates, and step-aware model routing—with every decision logged and replayable.
- **MVP Claim:** *"Policy, budgets, approvals, and audit work in code today (0 unapproved side effects, hard budget stop, full cost/audit trail); step-level routing savings with verifier escalation are being measured on real calls against a single-model baseline."*
- **What NOT to claim yet:** *"30% savings at <= 1% quality loss has been proven."* A 120-task sample carries roughly a ±7–9 percentage point 95% confidence interval; proving a 1-point claim requires thousands of paired observations.

---

## 2. Minimal MVP Architecture (Single MacBook, Zero Heavy Infra)

| Component | MVP Choice | Why |
| --- | --- | --- |
| **Runtime** | 1 FastAPI/Uvicorn process on `localhost` | Zero Docker/K8s overhead; runs cleanly on M3 16 GB RAM |
| **Event Log** | File-backed SQLite (single-process only) | Runs survive restarts; no PostgreSQL required for Demo Day *(note PG+RLS is next pilot step)* |
| **Policy Engine** | Pinned local OPA binary (`policies/hooks.rego` + explicit `data.json`) | Real out-of-process, fail-closed policy—never the mock embedded client |
| **Models** | Real `LiteLLMAdapter` with **2 tiers** (`small` + `strong`) | Real tokens, real latencies, real bills; zero mock responses in the demo |
| **Workflow** | 1 pack: `ap_logging` on **20 synthetic invoices** (clean + messy + edge cases) | Easy for investors to grasp immediately; zero sensitive data |
| **Auth / Roles** | 2 local API tokens: `operator` vs `approver` | Proves identity comes from credentials and operators cannot self-approve |
| **UI Surface** | Lightweight **Approver Workbench + Audit Timeline** (`src/harness/ui.py`) | The most memorable, buyer-facing screen in an enterprise demo |
| **Exposure** | Localhost / screen share only | No public tunnel until TLS + full auth exist |

---

## 3. Focused Build Order (7 Tight Steps)

1. **Fail-closed OPA + real startup wiring**
   - Require `data.packs` and `data.limits` in `policies/hooks.rego` `valid_input` (block with `policy_data_missing` when absent).
   - Remove the in-memory SQLite + mock adapter defaults from `src/harness/server.py`; wire file-backed SQLite, local OPA URL/socket, and real `LiteLLMAdapter` from env vars/config.
2. **Minimal local AuthN/RBAC**
   - Derive `org_id` and `Principal` (`operator` vs `approver`) from bearer tokens—never the request body.
   - Return `404` on unknown `org_id` (stop `GET` tenant creation). Require `approver != started_by` + `approver` role to approve external sends.
3. **Fix run truthfulness & side-effect safety**
   - Re-check run state before every step, before every model call, **and immediately before executing a tool side effect** (paired with idempotency keys on internal writes).
   - Map failure `Finish` outcomes (`extraction_failed`, etc.) to `RunState.FAILED`.
   - Keep `quality_tolerance` (per-step selection band) separate from `max_quality_drop` (aggregate release gate).
4. **Provider-true cost accounting**
   - Record raw provider usage in `model.response`: `cached_input_tokens`, `cache_write_tokens`, `reasoning_tokens`, provider-returned `model`/`version`, LiteLLM `response_cost` (when available), and region/service tier.
   - Use static catalogue prices only for conservative pre-call reservations; reconcile actual spend afterward.
   - Define the core metric as: `total (model + grader + escalation + retry) spend / verifier-passing tasks`.
5. **Approver Workbench & Audit Timeline UI (`src/harness/ui.py`)**
   - For runs in `APPROVAL_WAIT`, render a clean approval card: **drafted external message, cited policy/skill version, verifier verdict, and spend so far**, with **Approve / Reject** buttons wired to the `approver` token.
   - Render a chronological **Audit Timeline**: `policy.decision` (hash + verdict), `routing.decision` (why this model was selected), `model.response` (provider model/version, tokens, cache, actual cost), and tool executions.
6. **Non-circular exploratory replay (20 synthetic tasks)**
   - Run 20 synthetic invoices through **both** model tiers (`small` and `strong`) to create a real recorded counterfactual matrix.
   - Run `ReplayEngine` against those recorded outputs (re-graded by the pack verifier—never circular priors) and display `n=20`, cost-per-successful-task vs always-`strong`, pass-rate delta, and an explicit **exploratory uncertainty badge**.
7. **Rehearse demo script & freeze**
   - Run end-to-end twice, lock exact demo inputs, confirm a reset script clears SQLite cleanly before the investor call.

---

## 4. The 9-Step Live Investor Demo Script (~6 Minutes)

1. **Normal happy path + routing transparency:** Submit a clean synthetic invoice with a tight run budget. Show route preview picking the cheaper tier and the logged reason.
2. **Automatic escalation on verifier failure:** Submit a messy/malformed invoice (or trigger a forced verifier failure). Show the cheap model fail schema validation and the router escalate to the stronger model—logging both calls' spend.
3. **Fail-closed policy:** Attempt an ungranted tool call (or drop `data.json` from a test OPA call). Show OPA explicitly blocking with `tool_not_granted` / `policy_data_missing`.
4. **Human-in-the-loop approval gate:** Show the outbound vendor email pausing the run in `APPROVAL_WAIT`. Open the **Approver Workbench** showing the draft, policy version hash, verifier verdict, and spend so far.
5. **Separation of duties + rejection:** Try approving with the `operator` token -> **403 denied**. Reject with the `approver` token -> zero external email sent.
6. **Mid-flight cancellation safety:** Start a run and cancel it mid-execution. Show no subsequent tool side effect executes.
7. **Honest failure reporting:** Run a deliberately broken input and show the final state is **`failed`** (not green `succeeded`).
8. **Audit & cost truth:** Open the run's Audit Timeline—show policy hash, provider-returned model/version, prompt/cached/reasoning tokens, and actual reconciled USD cost per call.
9. **Exploratory routing comparison:** Show the 20-task counterfactual replay chart (2-tier routed vs always-`strong`), explicitly labelled **exploratory (`n=20`), not yet a statistically powered ±1% quality claim**, showing how the control plane itself collects the production data needed to prove savings at scale.

---

## 5. Realistic MVP Budget & Hard Caps

*(Workload: 20 synthetic invoices x 3 steps x 2 model tiers + grader calls + 25% retry buffer ≈ **2M input / 0.2M output tokens**.)*

| Budget Item | Recommendation | Notes |
| --- | --- | --- |
| **API Model Spend (Demo + 20-task eval)** | Load **$20 prepaid credit** (hard key cap) | At cheap/mid rates ($0.15–$0.80 in / $0.60–$4.00 out), 2M/0.2M costs **~$0.40 – $2.40**. Raise cap to **$50** only if using flagship tiers or long docs. Set alerts at 50% / 80% / 100%. |
| **Local Compute & Policy** | **$0** | Python 3.12, SQLite, local OPA binary on M3 16 GB MacBook. |
| **Synthetic Dataset** | **$0** | Hand-crafted + script-generated invoices (`ap_logging`). |
| **Coding Subscription** | Budget separately | Do not mix chat/coding plans with API credits (separate billing for OpenAI, Anthropic, Gemini). |
| **Cloud / Docker / Benchmarks** | **$0 (deferred)** | Not required for MVP. |

*Privacy note:* If using the Gemini API free tier for testing, keep inputs **strictly synthetic**. For commercial/pilot data, switch to paid API billing.

---

## 6. Post-MVP Roadmap (Only After Investor Demo Works)

1. **Production-shaped pilot:** Add PostgreSQL 17 (using a **non-superuser application role** so RLS is enforced), `PostgresQueue`, separate `WorkerLoop` process, and one live crash-recovery demo.
2. **Public benchmarks & statistical power:** Run Spike 6 (`LLMRouterBench` bundles) and scale real counterfactual evaluations past exploratory sample sizes before making any formal 30% / <= 1% claim.
3. **Memory engine bake-off (Spike 3) & K8s egress (Spike 4):** Run only when a pilot tenant requires governed multi-session memory or strict network-enforced residency.
