# Mistral Analysis: Gemini Action Plan and MacBook MVP Cost Review

**Date:** 2026-12-27  
**Subject:** Critical review of `docs/REVIEW_AND_ACTION_PLAN_GEMINI.md`, with emphasis on costing, tools, subscriptions and a minimum viable demo deployment.

## Executive conclusion

The Gemini action plan is technically useful, but it describes a multi-week pilot and validation programme rather than a minimum viable product. Its technical diagnosis is mostly sound; its costing section is too confident because it treats uncertain token volumes, benchmark requirements and model pricing as fixed assumptions.

The right first product is a smaller vertical slice:

- one workflow;
- two real model tiers;
- one approval path;
- one policy decision path;
- one audit timeline;
- synthetic data only;
- local, single-process deployment initially.

The first honest product claim should be:

> Policy, budgets, approvals and audit are working; step-level routing savings are being measured.

It should not yet claim:

> 30% savings at no quality loss has been proven.

## 1. Where the Gemini plan is off

### 1.1 The proposed “POC” is not minimal

The plan requires all of the following before the first POC:

- PostgreSQL;
- OPA;
- separate control-plane and worker processes;
- two real task packs;
- a public TheAgentCompany benchmark;
- three real model tiers;
- counterfactual outputs and rubric grading;
- crash, cancellation and failover testing;
- memory-engine evaluation.

That is a reasonable pilot definition, but not the fastest way to demonstrate the product. The approver experience should come before Graphiti/Mem0, Kubernetes egress tests and public benchmark integration.

The four-week estimate is optimistic for one person. The proposed work includes distributed workers, auth/RBAC, policy parity, replay redesign, three benchmark integrations, memory engines, chaos testing, Kubernetes and UI. Engineering time will dominate token spend.

### 1.2 The arithmetic is mostly consistent, but the assumptions are fragile

Using the plan’s own representative prices, its stated 15M input plus 2.2M output tokens would cost approximately:

| Price tier | Calculation | Cost |
| --- | ---: | ---: |
| Small: $0.15 / $0.60 per MTok | `15 × 0.15 + 2.2 × 0.60` | $3.57 |
| Medium: $0.80 / $4.00 | `15 × 0.80 + 2.2 × 4.00` | $20.80 |
| Large: $3.00 / $15.00 | `15 × 3.00 + 2.2 × 15.00` | $78.00 |

Therefore, the plan’s $35–$88 estimate is plausible for those exact token volumes and a medium/large-heavy mix. It is not a safe all-in budget.

Current provider pricing varies much more widely than the catalogue suggests. For illustration, at a $4/$20 per-million-token rate, the same 15M/2.2M workload costs $104. At an $8/$40 rate it costs $208. Actual rates depend on provider, model, context length, reasoning tokens, cache usage and service tier.

The largest missing cost multipliers are:

- actual model mix;
- cache reads and cache writes;
- reasoning tokens;
- long-context pricing;
- regional-processing uplifts;
- grader, retry, escalation and compaction calls;
- long-document chunking;
- LLM-based benchmark graders;
- prompt-tuning reruns;
- coding-agent subscriptions or overage charges;
- CI, hosting, backups, registry and monitoring costs.

A Monte Carlo simulation over already-recorded results is effectively free in new model spend. If it generates new model calls, it is another evaluation workload and needs its own budget.

### 1.3 “Free datasets” do not imply free benchmark runs

The public datasets may be freely downloadable, but the associated execution is not necessarily free:

- TheAgentCompany requires a substantial Docker environment and at least 30 GB of free disk according to its setup documentation.
- Environment initialization and grading require LLM credentials.
- Evaluators may themselves use LLM calls.
- Long-running agent tasks may generate substantially more tokens than the plan’s short extraction estimates.
- Running multiple models over each task multiplies the cost.

The plan should separate:

1. dataset/download cost;
2. local compute cost;
3. model inference cost;
4. grader cost;
5. engineering time;
6. subscription and licensing cost.

### 1.4 The plan’s quality gate is not statistically supportable at its proposed sample size

The plan proposes 120 counterfactual tasks and 3–5 public benchmark tasks while retaining a target of no more than a one-percentage-point quality drop.

A simple proportion based on 120 tasks has a 95% confidence interval of roughly ±7–9 percentage points depending on the pass rate. Even a single proportion at an 80% pass rate requires approximately 6,000 observations for a ±1-point interval. A paired comparison can be more efficient, but 120 tasks still cannot support a strong one-point claim.

For an MVP, describe results as exploratory and report uncertainty. Do not claim the 30%-savings/1%-quality gate has been proven until a sufficiently large, well-designed evaluation exists.

### 1.5 Some proposed technical fixes need stronger guarantees

- **Cancellation:** Checking run state before each step and model call reduces races but does not eliminate a cancellation window immediately before a side effect. Production requires fencing, idempotency or approval semantics for external effects.
- **Replay:** Re-grading a recorded output can validate that output, but it cannot tell what another model would have produced. Counterfactual quality needs recorded candidate outputs or new model calls.
- **Selector tolerance:** `quality_tolerance` is a per-step selection band; `max_quality_drop` is an aggregate release gate. They should not simply be set equal.
- **Untrusted context:** Moving untrusted context out of the system message helps, but does not by itself solve prompt injection. Permission filtering, structured handling and verification remain necessary.
- **PostgreSQL RLS:** Wiring PostgreSQL is not enough if the application still connects as a superuser. RLS needs to be exercised using the restricted application role.

## 2. MacBook MVP recommendation

The current development machine is an Apple M3 with 16 GB RAM. That is enough for a local control-plane demo. It is not a good reason to buy cloud GPUs or deploy Kubernetes for the first demonstration.

### Recommended first architecture

| Component | MVP choice |
| --- | --- |
| Application | One FastAPI/Uvicorn process on localhost |
| Event log | File-backed SQLite, single-process only |
| Policy | Pinned local OPA binary with `hooks.rego` and explicit `data.json` |
| Models | Real LiteLLM adapter with two model tiers |
| Workflow | Existing `ap_logging` pack with synthetic invoices |
| Approval | Simple local operator/approver tokens and approval UI |
| Audit | Event timeline showing policy version, model, tokens, cost and decision ID |
| Data | Synthetic data only |
| Exposure | Localhost or screen sharing; no public tunnel until authentication and TLS exist |

The current application needs wiring changes because the serving path defaults to in-memory SQLite and a deterministic mock adapter. The demo should make that limitation explicit and should not claim multi-replica recovery or PostgreSQL RLS.

### Stretch deployment after the basic demo

The next increment should add:

- Docker or Colima;
- PostgreSQL 17;
- `PostgresQueue`;
- a real `WorkerLoop` process;
- one crash-recovery demonstration.

That is the production-shaped pilot. It should not be confused with the first MVP.

## 3. Tools and subscriptions actually required

| Tool/service | Required for first demo? | Cost consideration |
| --- | --- | --- |
| Python 3.12+, Git, venv or `uv` | Yes | Free |
| FastAPI, Uvicorn, LiteLLM, pytest | Yes | Open-source; verify LiteLLM licensing boundaries before commercial use |
| OPA binary, Rego and policy data | Yes for a credible policy demo | Free |
| SQLite | Yes | Built into Python |
| Provider API key | Yes for a real-model demo | Pay-as-you-go or eligible promotional credits |
| Docker Desktop or Colima | Optional stretch | Docker Engine is open-source; Docker Desktop has licence restrictions |
| PostgreSQL 17 | Optional stretch | Free locally |
| Ollama local model | Optional | Local inference can avoid API spend, but model quality and speed vary |
| Graphiti/Mem0/Neo4j/Qdrant | No | Defer; setup and RAM cost are significant |
| TheAgentCompany/CUAD/LLMRouterBench | No | Defer; data may be free but execution and graders are not |
| Cloud hosting/domain/tunnel | No | Add only after authentication and TLS |

### Billing distinctions

Do not assume a chat or coding subscription includes API calls:

- OpenAI ChatGPT and the OpenAI API have separate billing systems. ChatGPT Plus does not ordinarily include API usage. Some eligible Pro or Business plans may provide linked API credits, but eligibility and activation must be verified.
- Anthropic has announced monthly API credits for Max, Ultra and Team subscribers; verify the exact plan and activation status rather than assuming all paid plans include API credits.
- Gemini API has a limited free tier, but Google states that free-tier content may be used to improve products. Use synthetic data only on that tier.
- OpenRouter uses prepaid credits and adds a purchase fee; it is convenient for testing multiple providers but introduces a third-party processor.
- Ollama local inference is different from Ollama cloud inference. Local execution can be subscription-free; cloud inference is metered or plan-based.
- Docker Desktop is not universally free for commercial use. Personal use and eligible small-commercial use are covered by its licence; larger commercial and government use may require a paid plan.

A coding-assistant subscription is optional and should be budgeted separately from runtime model API usage.

## 4. Realistic demo budget

Assume the following controlled demo workload:

- 20 synthetic tasks;
- 3 steps per task;
- 2 model tiers per step;
- some grader calls;
- a 25% retry/rerun buffer.

A reasonable illustrative total is approximately 2M input and 0.2M output tokens.

| Illustrative price | Estimated model cost |
| --- | ---: |
| $0.10 / $0.50 per MTok | $0.30 |
| $0.15 / $0.60 per MTok | $0.42 |
| $0.80 / $4.00 per MTok | $2.40 |
| $2.00 / $10.00 per MTok | $6.00 |
| $3.00 / $15.00 per MTok | $9.00 |
| $4.00 / $20.00 per MTok | $12.00 |
| $8.00 / $40.00 per MTok | $24.00 |

These are planning illustrations, not provider quotes. Long contracts, reasoning tokens, cache writes and tool fees can increase the total.

Practical budget recommendation:

- mock/local demo: **$0 external spend**;
- real-model demo with cheap/mid-tier models: load **$20 API credit** and impose a hard provider/key cap;
- flagship models or long-document demos: use a **$50 cap**;
- set alerts at 50%, 80% and 100%;
- remember that the harness per-run budget is not a substitute for a provider account cap;
- budget coding subscriptions, Docker, hosting and any tunnel separately.

The full Gemini plan should not be approved with a fixed $60–$160 all-in budget. Measure a small pilot first, calculate actual cost per task and cost per successful task, then scale the evaluation and add at least a 2× contingency. Flagship models, long contracts and statistically meaningful samples could push the total to several hundred dollars, excluding subscriptions and engineering time.

## 5. Cost accounting changes required before claiming savings

The current adapter records prompt and completion tokens but not enough information to calculate provider-true cost. `Router.complete()` calculates cost from static `ModelSpec` prices.

The adapter should record:

- raw provider usage;
- cached input tokens;
- cache-write tokens;
- reasoning tokens;
- provider-returned model/version;
- LiteLLM `response_cost` or `completion_cost(response)`;
- model-cost-map and pricing version;
- service tier and region;
- tool or grounding charges where applicable.

Use static catalogue prices for conservative pre-call reservation only. Reconcile actual spend afterward against provider usage and bills.

The release metric must be:

> total model and tool spend divided by tasks passing the verifier.

It must include grader, escalation, compaction, failover and retry spend.

## 6. The MVP demo flow

1. Submit a synthetic invoice with a small run budget.
2. Show route preview and the logged reason for selecting the cheaper model.
3. Force a verifier failure and show escalation to the stronger model.
4. Show an external vendor message entering approval wait.
5. Reject the approval and show that no external side effect occurs.
6. Cancel a run and show that no further tool side effects occur.
7. Show a failed task marked `failed`, not `succeeded`.
8. Show actual token usage, cache details and cost per call in the event timeline.
9. Show an exploratory replay report labelled with sample size and uncertainty.

## Recommended order of work

1. Fix fail-closed OPA data loading and remove the production mock default.
2. Add simple local authentication and derive the tenant from the credential, not the request body.
3. Fix cancellation, failed-task status and approval identity checks.
4. Add actual cost reconciliation and usage fields.
5. Build the approver workbench and audit timeline.
6. Demonstrate one complete synthetic workflow with two real models.
7. Add PostgreSQL and a separate worker only after the first demo is stable.
8. Run public benchmarks and memory-engine experiments as validation phases, not MVP prerequisites.

## References

- OpenAI billing separation: https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform
- OpenAI API pricing: https://developers.openai.com/api/docs/pricing
- Anthropic model pricing and API-credit announcement: https://www.anthropic.com/claude-haiku-5-5
- Gemini API pricing: https://ai.google.dev/gemini-api/docs/pricing
- Docker licensing and pricing FAQ: https://www.docker.com/pricing/faq/
- LiteLLM prompt caching and cost calculation: https://docs.litellm.ai/docs/completion/prompt_caching
- OpenRouter billing FAQ: https://openrouter.ai/docs/faq
- TheAgentCompany setup and evaluation requirements: https://github.com/TheAgentCompany/TheAgentCompany
