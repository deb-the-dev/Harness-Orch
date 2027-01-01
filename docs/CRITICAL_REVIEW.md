# Critical review: Harness-Orch (agent control harness + model routing layer)

Reviewed 2026-12-27 against the worktree as it stands (PRD/ERD v0.1 PDFs, `Harness-Orch/`, spikes, `context-engineering.patch`).
Evidence: code reading plus probes run against the installed package (Python 3.12, FastAPI TestClient) and the real OPA 1.2.0 binary against `policies/hooks.rego`. Test suite: **46 passed, 75 skipped** (OPA/PostgreSQL not present here, so the policy and queue layers were not exercised by the suite in this environment).

## Verdict

The *core* (event log, run projection, router tiers, budget reserve, circuit breaker, queue leases, worker loop, portable history, artifacts, compaction, rubric) is well designed, honest in its comments, and tested in spirit. The *product wrapped around it* (`fde.py`, `context.py`, `server.py`, `deploy/`) is a demo scaffold that contradicts the core's own decisions. The README describes a system that is not what the manifests start. Several of the PRD's hard invariants ("policy enforced in code not prompts", "fail closed", "no policy ships without beating a baseline", "cancel stops spend") do not hold in the shipped configuration.

That is fixable. The core is worth keeping; the scaffold should be cut back to the core and rebuilt on top of it.

## What is genuinely good

- Event-sourced spine with gapless per-run `seq` via a counter table (the ERD correction is right), append-only triggers, RLS keyed on `app.org_id`, payload hashes verified on read. Contract tests run against both SQLite and PostgreSQL.
- Router tiering is clean: constraints never widen the allowed set, spend is reserved before the call, failures are classified failover vs fatal, every candidate's filter reason is logged, shadow selectors are scored but never served.
- Crash safety is thought through: paid responses are reused, non-idempotent tool calls with unknown outcome re-ask a human, compaction measures the smallest window among allowed models.
- Spike 1 and 2 produced real decisions with real numbers, and spike 1 found a genuine fail-open in Rego.
- The threat model is candid about what is "designed" vs "tested" vs "open". This review largely confirms the open items and adds several not on the list.

## A. Where a deployment will fail (blockers)

### A1. The control plane that ships is not the system the README describes

`FDEDeployment` is what `server.py` serves for every tenant, and it wires: `SQLiteEventLog()` (in-memory), `EmbeddedPolicyClient` (a Python re-implementation of the Rego), a deterministic mock adapter, in-memory context/skills/selector stats, `tempfile.mkdtemp` for artifacts, and `Orchestrator(log, org_id)` with **no queue**. Nothing in `server.py` or `fde.py` reads `HARNESS_PG_DSN`, `HARNESS_OPA_URL`, `HARNESS_OPA_SOCKET`, `HARNESS_FDE_CONFIG`, `HARNESS_ORG_ID` (verified). `PostgresEventLog`, `PostgresQueue`, `WorkerLoop` and `PolicyClient` exist and are tested, but **nothing in the product path uses them**.

Consequences, reproduced:

- Two control-plane replicas (what `deploy/k8s/manifests.yaml` and the Helm chart request) do not share state. Run created on replica A → `GET /v1/runs/{id}` on replica B → **404**; approval POST → **409**. Every run is lost on process restart.
- The docker-compose `worker` service runs a one-liner that prints "Stateless FDE Worker Pool initialized and ready" and exits. There is no worker entrypoint; `WorkerLoop` is referenced only in `tests/test_loop_pg.py`.
- Runs execute **inline inside the HTTP handler** (`await dep.worker.run(rid)` with `auto_execute=True` default). Long runs hold the request; concurrency is bounded by uvicorn workers; a cancelled request does not cancel the run.
- Helm `values.yaml` keys `opa.*`, `networkPolicy.*`, `fde.costSavingTarget` are never referenced by the template; the chart deploys one Deployment with env vars nobody reads. The image `ghcr.io/deb-the-dev/harness-orch:0.1.0` is not produced by any CI in the repo.

The decided architecture (PG spine, OPA sidecar, stateless workers with leases, router-only egress) is 70% built and 0% wired. Until it is wired, every "production" claim in the README is about code that is not on the serving path.

### A2. No authentication or authorization anywhere

No middleware, no API key, no principal derivation. `org_id` is a request-body field. Reproduced without credentials:

- `GET /v1/fde/deployments/<any string>` returns 200 and **creates a tenant** (3 GETs grew the manager from 1 to 4 deployments: unauthenticated memory growth).
- `POST /v1/admin/kill-switch` flips the org kill switch for anyone.
- Approvals: `approver` is a free-text string; nothing checks that the approver is a different person from `started_by`, holds a role, or is in the right org. The approval record is therefore not an audit record.
- The PRD persona "platform owner / risk & compliance" cannot be served by an API where the caller asserts its own tenant.

### A3. Policy fails open in exactly the shape the Kubernetes manifest deploys

Spike 1 fixed "unknown pack" by defaulting `data.packs[pack]` to an empty grant set. It did not fix **`data.packs` absent entirely**, and `object.get(undefined, key, default)` is undefined, so `not input.tool in pack.tools` is undefined and the rule does not fire.

Verified with OPA 1.2.0 against the repo's `hooks.rego`:

| Policy data loaded | `pre_tool` with an **ungranted** tool | Verdict |
| --- | --- | --- |
| none (the k8s sidecar is started with only `/policies/hooks.rego`; no data file is mounted) | `log_reconciliation` on `ap_logging` | **allow** |
| `{"packs": {}}` | same | block `tool_not_granted` |
| real pack data | same | block `tool_not_granted` |

Same shape for `model_not_allowed` and `residency` (both read from `pack`). So the manifest that is supposed to enforce "the router is the only path to a model" comes up with tool grants, model allow-lists and residency all disabled, while `budget`, `payment` and `external_comm_needs_approval` (which do not read pack data) still work. It will look like a working policy deployment.

Two more policy-layer problems found along the way:

- The `limits` lookup has the same trap: a 1 GB tool result with no `limits` in policy data is **allow** in Rego, while `EmbeddedPolicyClient` returns `modify/truncate_result` (it defaults to 1 MiB). The docstring's claim of "100% parity" is false, and there is no parity test in the suite comparing embedded vs OPA.
- The Rego is duplicated verbatim inside the k8s ConfigMap, separate from `policies/hooks.rego`. It will drift.

The embedded client is the one actually used by the product, so today the product runs a policy engine that was explicitly rejected in spike 1 and the threat model, with no OPA decision log (`policy_version` is a constant string, not a content hash, on the serving path).

### A4. Cancel and pause do not stop an executing run

`Worker.run` checks state once at entry and then loops `while True` without re-reading it. Reproduced with a 300 ms model call, cancelled at 50 ms:

```
after cancel: state = cancelled
events appended after run.cancelled:
  model.response, routing.decision, policy.decision, step.completed,
  step.started, policy.decision, tool.executing, tool.result, policy.decision, step.completed, ...
worker raised: InvalidTransition cancelled -> approval_wait is not allowed
```

The `log_invoice` tool (an internal write) executed on a cancelled run; only the fact that the next step needed approval stopped it, by crashing. On a pack with several model steps, model spend also continues after cancel, because the router does not consult run state. `pause` has the same hole. The PRD metric "policy violations reaching execution: 0" cannot be claimed while a cancelled run performs writes.

### A5. Failed tasks are reported as `succeeded`

Every pack ends with `Finish({"status": "..._failed"})` and the worker transitions to `run.succeeded` for any `Finish`. Reproduced: all model outputs fail the verifier → run state **`succeeded`**, result `{"status": "extraction_failed"}`, after two paid model calls. `runs_by_state` on `/v1/metrics` and the dashboard's green badge will over-report success. There is no `FAILED`/`DEGRADED` distinction between "loop ended" and "task achieved its goal", which also poisons any cost-per-success metric.

### A6. Subagent isolation is weaker than documented

`SubagentRunner` computes `narrowed_models` (intersection of parent and child) and then never uses it; tools are not narrowed at all. The child runs with the child pack's full grants. And the child's spend is never charged to the parent: reproduced, child cost 0.0004 → parent `spent` still 0. A parent that spawns N children can spend N × its own budget. H8/C8 ("a budget slice", "policy no wider than the parent's") is not met.

### A7. The "enterprise context and memory" layer is a prompt-level feature, not the enforced layer the PRD requires

- `GraphitiMemoryAdapter` and `Mem0MemoryAdapter` are in-memory dictionaries with keyword-overlap scoring. Neither touches Graphiti, Mem0, an embedder or a graph DB. The README's "temporal validity windows" and "swappable engines" are two dict classes with different names. Spike 3 (the bake-off that was supposed to choose an engine) was never run.
- Permission filtering (M2/M3, "enforced in code, not prompts") is bypassed in production: `FDEWorkflowPack` retrieves **every run's** context as `dep.default_principal`, an admin with `restricted` clearance and membership of finance/platform/fde. `started_by` never becomes a `Principal`. So every caller sees every policy and confidential memory the tenant ingested.
- Retrieved context goes into the **system prompt** inside `<untrusted_context trust="untrusted">` tags. That is the "untrusted" enforcement: a tag asking the model to distrust it. M5 says retrieved memory "cannot alter policy"; here the only thing between a poisoned policy document and the model is a tag in the system message.
- Knowledge, skills, memory refs and selector statistics are process memory; none are projections of the event log, contrary to the project's first principle. Restart = amnesia.

### A8. The "OpenAI- and Anthropic-compatible" endpoints cannot be used by the harnesses they target

Non-streaming only, `tools`/`tool_choice` ignored (`needs_tools` is never set by the server), `finish_reason` always `stop`, no SSE, no `temperature`, and the Anthropic route accepts an OpenAI-shaped body and returns a hand-rolled message. Claude Agent SDK, OpenHands and Goose all expect streaming and tool calls. The README's "for external harnesses" is aspirational; the one external-harness-shaped feature that exists is a JSON echo.

### A9. Residency is a label, not an enforcement

`ModelSpec.region` is a hand-entered string ("me", "eu") next to `litellm_model="anthropic/claude-3-5-haiku"` with no `api_base`. The provider decides where the request lands. For an enterprise whose PRD lists data residency as the first decided constraint, "region" must be a pinned regional endpoint (or a self-hosted deployment) that the harness can prove it is calling, not a catalogue annotation. Likewise `version` ("a silent provider update must not reuse old results") is never compared to the `model` string the provider returns.

### A10. Secrets and PII

API keys are plain values on `ModelSpec` (`auth_ref` not built). `model.request` logs full prompts and `model.response` logs full outputs **unredacted**; the regex redaction (emails, 9+ digit runs) is applied only to the copy that enters history. Tool inputs and outputs are not scanned at all (the threat model says so). Encrypted logs are not addressed.

## B. Where the routing thesis is undermined (the core bet)

The PRD's wedge is "route by step, prove it against a best-single-model baseline, replay before rollout." The current implementation cannot prove it, and in places cannot even express it.

1. **The promotion gate is circular.** `ReplayEngine` scores candidate and baseline "quality" using the same prior table the selector optimises on, with the same live selector instance. `replay_fidelity` compares the selector with itself (always 1.0). The test assertion `cost_saved_pct > 0.30` is a property of the seed numbers, not of any model behaviour. No recorded output is ever re-graded by a verifier during replay; the PRD's P4 is "deterministic replay with recorded model outputs", and that is not what this does.
2. **The default configuration fails its own gate.** Five runs with the default routing map → `passes_promotion_gate: False` (quality 0.94 → 0.92 > allowed 0.01). The selector's `quality_tolerance` (0.03) and the gate's `max_quality_drop` (0.01) disagree, so a model the selector calls "adequate" fails the gate by construction unless task logs are hand-seeded to flatter it. The API test only passes because it seeds a 0.96 verifier score for the cheap model.
3. **The FDE-tunable weights are decorative.** `AdaptiveOutcomeSelector._efficiency_key` sorts by `(price_out_per_mtok, -utility, -score)`; price is the first key, so `cost_weight` and `latency_weight` only break exact price ties. Verified: cost_weight 0.00 vs 0.99 produce identical rankings. The selector is the `StaticPriorSelector` with extra steps.
4. **Cache affinity is dead code.** `last_served_model` is never assigned outside a test, and the design (one variable for the whole org) would not model per-conversation prompt caches anyway. C7 is unimplemented and the cost model ignores cached-token pricing, so the one place caching matters is invisible in `cost_usd`.
5. **Outcome memory is never fed from runs.** `ingest_task_logs` is only called by the config loader and `/task-logs`. No `step.outcome` ever becomes a `TaskLogRecord`. M9's "closed loop" and the PRD's falsifiable experiment (prior vs prior+org memory) are not runnable.
6. **The evidence gate for tier 2 was never met.** Spike 6 (replay of LLMRouterBench) was not run on real data; the PRD's own decision rule is "build a tier 2 selector only if a router clears the gate on at least one mapped class." Two selectors and a routing map were built anyway. The 30% target is currently a hope.
7. **The router cannot choose a model per difficulty.** `task_class` and `step_role` are static pack attributes; no difficulty estimate exists. The PRD criticises LiteLLM for SIMPLE/MEDIUM/COMPLEX heuristics but does not yet have even that signal.

Smaller correctness notes in the core: tier labels are odd (`tier=1` when one candidate survives, though all requests pass tier 1); `BudgetLedger.spent()` rescans every event of the run on every candidate and every `/v1/metrics` call (O(events) per call, O(total events) per metrics scrape); the circuit breaker and reservation ledger are per process, so they are meaningless once workers are separate processes; `_est_tokens` is chars/4 with full `max_tokens` as worst case, which over-reserves on small budgets.

## C. Packaging and repository hygiene

- `pyproject.toml` has no upper bounds and there is no lock file; the image installs `-e ".[test]"` (editable, with test dependencies) into production, downloads OPA without the checksum that `scripts/setup.sh` insists on, and runs as root.
- PostgreSQL migrations are mounted into `docker-entrypoint-initdb.d`, but `001_events.sql` is not idempotent (`CREATE TABLE` without `IF NOT EXISTS`) and `db.py` has its own migration runner that expects a `schema_migrations` table; two migration paths.
- `hooks.rego` lives in three places (file, ConfigMap, embedded Python).
- Repo root holds four spec PDFs, a tarball of an older snapshot, a patch of that snapshot, `.DS_Store` files and an unrelated project (`Gemini experiments`, with its own `.venv`). No root README, CI, licence or `.env.example`.
- Nothing is committed: `git ls-files` is empty in this worktree.

## D. What to do, in order

1. **Cut to the core and wire it.** Delete the in-memory deployment path or make `FDEDeployment` require a `PostgresEventLog`, a `PolicyClient` and a real adapter; refuse to start otherwise. Add a `harness-worker` entrypoint that runs `WorkerLoop` over `PostgresQueue` with per-org factories; move run execution out of request handlers (`auto_execute` should not exist). Read the env vars the manifests set, or delete the manifests. Deploy with `replicas: 1` until state is external.
2. **Close the policy holes before any tenant data touches it.**
   - Rego: make `data.packs` and `data.limits` mandatory in `valid_input` (block with `policy_data_missing` when undefined), and have the client treat a missing/empty policy bundle as `policy_unavailable`.
   - One policy source: build the ConfigMap from `policies/hooks.rego` plus a generated `data.json` in CI; add a parity test that runs the same 5,000 inputs through OPA and the embedded client and fails on any mismatch (the spike harness exists in `spikes/01-hook-latency/bench.py`).
   - Derive a `Principal` from the request (API key or OIDC) on every route; `org_id` comes from the credential, not the body. Approver must differ from requester and hold an approver role.
3. **Fix run semantics.** Re-check state at the top of every step and before every router call; append `run.cancelled` must stop tool execution and spend. Add `RunState.FAILED` for `Finish` results that carry a failure status (or a `task_outcome` field on `run.succeeded`). Charge child spend to the parent (one ledger keyed by root run) and actually apply the narrowed model/tool set to the child run.
4. **Make the memory layer real or stop claiming it.** Either integrate Graphiti/Mem0 behind the interface (spike 3 as designed) or rename the adapters (`InMemoryLexicalStore`) and state the limitation. Retrieve as the run's principal, never `default_principal`. Keep untrusted context out of the system message; put it in a user/tool message with code-side handling, and keep the policy corpus as the only system-level authority.
5. **Make routing measurable before making it cleverer.** Replay should re-run the pack's verifier on recorded outputs per candidate model where outputs exist, compute cost from real token prices per model (re-tokenize), and record `selector_version` + `policy_version` + prior-table hash per decision so replay uses the state at decision time. Align `quality_tolerance` with `max_quality_drop` or derive one from the other. Run spike 6 for real before adding selector features; if no selector beats the best single model on the mapped classes, ship the harness on fallback/budget/audit value, as the PRD's own risk table says.
6. **Earn the "compatible endpoint" claim or scope it down.** Either a streaming proxy with tool-call passthrough and `needs_tools=True` propagation, or rename to "non-streaming completion endpoint" and move external-harness support to Phase 3 where the PRD already puts it (H9, P2).

## E. Where the product can be made genuinely better

- **Approver experience as a first-class product.** The one control every enterprise buyer will test first is "what does the human see before an external message leaves?" Today it is a JSON blob in an API response. A diff-style view (what the agent produced, which policy version and skill version it cited, what the verifier and rubric said, the cost so far) is the most defensible UI surface and directly closes threat T1.
- **Policy from the corpus, with review.** M4 says policy text can generate tier 1 constraints "subject to review". That is a real differentiator: ingest a policy document, propose Rego/data grants, run them against the replay corpus, and promote through the same gate as routing policies. It turns the FDE "sprinkle" flow into a reviewed pipeline instead of an API call.
- **Regional endpoints as a property, not a label.** Pin `api_base` per region, record the endpoint that actually served a call in `model.response`, and let residency rules cite it. That is a claim competitors cannot make from a gateway config.
- **Verifiable audit.** Add a hash chain to the event log (the threat model already lists it) and export OPA decision logs alongside it; compliance is the persona most willing to pay for exactly this.
- **Cost truth.** Price cached tokens at the provider's cached rate, record cache hits, and only then switch the cache-affinity bonus on. It will show whether step-level switching actually costs more than it saves.
- **A real eval loop.** The `evals/bank_*` suite is a self-play against a mock adapter; it tests the plumbing, not the product. One TheAgentCompany finance task run end to end through the router with real models, scored by the pack verifier, would validate more than the whole current eval folder.

## Reproduce the probes

- Suite: `python -m pytest -q` (46 pass, 75 skip without OPA/PG).
- Rego fail-open: `opa eval -d policies/hooks.rego -i <input> data.hooks.decision` with no `-d` data file and a `pre_tool` input naming an ungranted tool → `allow`.
- Split brain: two `create_app()` instances in one process behave as two replicas; a run created via one is 404 on the other.
- Cancel mid-run: replace the adapter with one that sleeps 300 ms, `orchestrator.cancel()` at 50 ms, read events with `seq > last_seq` of the cancel event.
- Decorative weights: `update_routing_map` with `cost_weight` 0.0 and 0.99, compare `preview_optimal_route`.
