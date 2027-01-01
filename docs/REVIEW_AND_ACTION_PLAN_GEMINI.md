# [Gemini] Independent Critical Review & Action Plan: Harness-Orch

- **Author / Source:** Gemini (`gemini-review`)
- **Date:** 2026-12-27
- **Scope:** Independent verification of `docs/CRITICAL_REVIEW.md` against the PRD (`PRD Agent Control Harness & Model Routing Layer (Draft v0.1).pdf`), `docs/THREAT_MODEL.md`, `policies/hooks.rego`, `src/harness/`, `evals/`, `spikes/`, `deploy/`, `Dockerfile`, and `docker-compose.yml`, plus live test-suite and probe execution.

---

## 0. Independent Verification: Where the External Agent Was Right vs. Nuances

### Corroborated (Reproduced Directly)
Every architectural, security, and routing blocker flagged in `docs/CRITICAL_REVIEW.md` was reproduced directly in this environment:

- **Control plane split-brain & unwired production core:** `src/harness/server.py` serves `ControlPlaneManager` -> `FDEDeployment` (`src/harness/fde.py`) backed by in-memory `SQLiteEventLog()`, `EmbeddedPolicyClient`, `_DeterministicAdapter`, and `Orchestrator(queue=None)`. Nothing in `src/harness/` reads `HARNESS_PG_DSN`, `HARNESS_OPA_*`, `HARNESS_FDE_CONFIG`, or `HARNESS_ORG_ID`. Probed across two `create_app()` instances: a run created on replica A returns **404** on replica B. The `worker` service in `docker-compose.yml` prints a string and exits; runs execute inline inside HTTP handlers (`auto_execute=True`).
- **No authentication or RBAC:** Probed `GET /v1/fde/deployments/attacker-a` and `GET /v1/fde/deployments/attacker-b` with no credentials -> returned `200` and grew `mgr.deployments` from `1` to `3`. `org_id` and `approver` are unverified request-body strings.
- **OPA Rego fails open without policy data:** Probed `.tools/opa/opa eval -d policies/hooks.rego` with no `-d data.json` (matching `docker-compose.yml` and `deploy/k8s/manifests.yaml`): both `pre_tool` with `ungranted_tool` and `post_tool` with `1073741824` bytes (1 GB) returned `{"reasons":[],"verdict":"allow"}`—contradicting the docstring parity claim in `src/harness/policy.py` (where `EmbeddedPolicyClient` defaults `max_tool_result_bytes` to 1 MiB and returns `modify/truncate_result`).
- **Cancel mid-run does not stop execution:** Probed a 250 ms model call cancelled at 50 ms -> `Worker.run` (`src/harness/worker.py`) appended 12 events after `run.cancelled`, executed `log_invoice`, and only stopped by raising `InvalidTransition: cancelled -> approval_wait is not allowed`.
- **Failed tasks become `RunState.SUCCEEDED`:** Probed `ap_logging` with an adapter returning invalid JSON -> `InvoiceLoggingPack` (`src/harness/packs.py`) returned `Finish({"status": "extraction_failed"})` and `Worker.run` transitioned to `state == "succeeded"`.
- **Subagent isolation:** Probed `SubagentRunner.run_subagent` (`src/harness/fde.py`): `narrowed_models` is computed and never applied, tools are not narrowed, and child spend (`0.0015`) left parent spend unchanged (`0.0004`).
- **Memory, residency, and protocol gaps:** `GraphitiMemoryAdapter` and `Mem0MemoryAdapter` (`src/harness/context.py`) are in-memory dicts using `_lexical_score` (`spikes/03-memory-bakeoff/README.md` confirms Spike 3 was never run); `FDEWorkflowPack` retrieves as `default_principal` (admin, `restricted` clearance) and injects `<untrusted_context>` into the `system` prompt; `ModelSpec.api_base` is `None` (`region` is metadata only); prompts/outputs log unredacted; `/v1/chat/completions` and `/v1/messages` lack streaming and tool calls.
- **Routing & replay flaws:** Probed `cost_weight=0.0` vs `0.99` -> identical ranking `['m-small', 'm-large', 'm-medium']` because `AdaptiveOutcomeSelector._efficiency_key` puts `price_out_per_mtok` first. Probed 5 default `ap_logging` runs -> `ReplayEngine.evaluate` (`src/harness/replay.py`) returns `passes_promotion_gate: False` (`0.94 -> 0.92`, `cost_saved_pct: 0.9564`, `fidelity: 1.0`) without re-grading any output. `last_served_model` is never assigned outside tests; `ingest_task_logs` is never fed from runs; `spikes/06-routing-replay/README.md` confirms Spike 6 was never run on real `LLMRouterBench` data.
- **Repository hygiene:** `git status` shows every file untracked; an unrelated project (`Gemini experiments/`) sits alongside `Harness-Orch/`, spec PDFs, a patch, and a stale tarball.

### Where the External Agent Was Imprecise or Missed Nuance
1. **Test suite & OPA environment:** `CRITICAL_REVIEW.md` reported `46 passed, 75 skipped (no OPA/PG available)` and cited OPA `1.2.0`. Locally, `.tools/opa/opa` **is** installed (OPA `v1.22.3` via `scripts/setup.sh`), so `.venv/bin/python -m pytest -q` runs **90 passed, 31 skipped** (only PostgreSQL tests skip). That sharpens the test blind spot: `tests/test_policy.py` ran against real OPA and still missed the `data.packs` fail-open because `tests/conftest.py` always supplies `build_policy_data(PACKS)`. Also, local OPA (`1.22.3`) vs container manifests (`1.2.0`) have drifted.
2. **"`AdaptiveOutcomeSelector` is `StaticPriorSelector` with extra steps":** Slightly overstated. While `cost_weight` and `latency_weight` are dead due to tuple key order, `_blended_capability` *does* shift which models qualify as `adequate` once `TaskLogRecord` entries are present.
3. **PRD scoping on compatible endpoints:** The PRD puts model-endpoint adapters (`R1`) in P0, but explicitly defers hosting external harnesses (`H9`: Claude Agent SDK, OpenHands, Goose) to **P2 / Phase 3**. The bug is that `server.py` and `README.md` advertised Phase 3 readiness over a P0 completion stub.
4. **DB amplification in `BudgetLedger.spent()`:** Beyond being `O(events)` in memory, once wired to `PostgresEventLog`, calling `committed_plus_reserved()` inside the candidate loop in `Router.complete` opens a separate DB transaction and full-run SQL scan *per candidate model per step*.

---

## 1. Core Thesis of the Product

**One-line thesis:** An agent control plane that enforces policy, budgets, residency, and human approvals *in code outside the model*, routes *per agent step* (not per prompt), and proves every routing or policy change via deterministic replay before rollout.

There are **two distinct value pillars**, and the second must earn its place empirically:
1. **Control & Compliance Spine (Guaranteed Value):** Harnesses (Claude Agent SDK, OpenHands, Goose) treat the model as static; gateways (LiteLLM, Portkey) see isolated prompts without run state, step roles, or human-approval pauses. Owning the run-level event log, fail-closed OPA hooks, hard spend reservations, regional endpoint pinning, and durable human sign-off delivers immediate enterprise compliance value—even if routing saves 0%.
2. **Measured Step-Level Cost Optimization (Falsifiable Hypothesis):** Within a multi-step agent workflow (extract -> reconcile -> review -> draft -> grade), step difficulty varies widely. Routing easy steps to smaller models, escalating only on verifier/rubric failure, and replaying recorded outputs against a best-single-model baseline targets **>= 30% lower cost per successful task at <= 1% quality loss**. If live benchmarks fail to beat the best single model on a task class, the platform still ships on Pillar 1 (per PRD §13 risk mitigation).

---

## 2. Definition of POC, "Done", and Success Criteria

### Definition of POC (Minimal Real Vertical Slice)
A running, multi-process deployment (not an in-memory mock) consisting of:
- **Real infrastructure:** PostgreSQL 17 (RLS + gapless `seq` + `PostgresQueue`), OPA sidecar (fail-closed with bundled `data.json`), separated FastAPI control plane (`uvicorn`) and `WorkerLoop` worker process, and real provider APIs via `LiteLLMAdapter`.
- **Two real task packs + one public benchmark task:** `ap_logging` (or `payout_terms_review`) + `bank_customer_service`, plus **one public real-world task** (`TheAgentCompany` `finance-invoice-matching`), executed end-to-end with real LLMs, real human approval pause/resume, and real cancellation safety.
- **Honest replay & baseline:** A recorded counterfactual evaluation across >= 3 real models (`small`, `medium`, `large`) where `ReplayEngine` re-grades actual recorded outputs using the pack verifier/rubric rather than circular prior lookups.

### Definition of "Done" (Pilot / Beta Ready)
- Zero mocked defaults in the production path (`server.py` refuses to start without PG + OPA + auth config; `auto_execute` removed from request paths).
- All **P0 PRD requirements** (`H1–H4, H6, R1–R4, R6, R8, P1–P4, P6, M1–M6, M10, C1–C3`) verified against real PG, OPA, and live LLM providers in CI.
- Either external-harness streaming/tool-calling (`H9`) is fully implemented or explicitly scoped to Phase 3 in docs/endpoints.

### Quantitative Success Criteria (Release Gates)
| Dimension | Metric | Hard Pass Threshold |
| --- | --- | --- |
| **Policy Integrity** | Policy violations reaching execution (incl. post-cancel, missing OPA data, child subagents) | **0** |
| **Engine Parity** | Mismatches across 5,000 fuzzed inputs (OPA vs `EmbeddedPolicyClient`) | **0** |
| **Tenancy & Auth** | Cross-tenant reads/writes or unauthenticated tenant/kill-switch mutations | **0** |
| **State & Crash Safety** | Run continuity across replicas + crash mid-step/mid-tool recovery | **100%** (no double-pay, no unapproved non-idempotent replay) |
| **Outcome Truth** | Tasks ending in `*_failed` marked `RunState.SUCCEEDED` | **0%** |
| **Latency** | Hook check p95 / Router overhead p95 (excl. LLM TTFB) / Failover time | **< 5 ms** / **< 20 ms** / **< 5 s** |
| **Routing Thesis** | Cost per successful task vs best-single-model baseline (at <= 1 pt pass-rate drop) | **>= 30% savings** (or formal pivot to single-model + Pillar 1 governance) |
| **Replay Fidelity** | Replayed runs reproducing logged selector choices under pinned version/priors | **>= 99%** |

---

## 3. Phased Plan: Improve, Generate Data, Run Simulations, Produce Results

### Phase 0: Repository Hygiene & Full Local Suite Baseline (Days 1–2)
- **Improvements:**
  - Commit clean `Harness-Orch/` git history; separate unrelated files (`Gemini experiments/`, PDFs, tarball, `.patch`, `.DS_Store`) outside the package root.
  - Pin dependency upper bounds in `pyproject.toml` and generate a lockfile (`uv.lock` or `pip-compile`); stop installing `.[test]` as `root` in `Dockerfile`; add SHA-256 verification for OPA download and align OPA version (`1.22.3` or `1.2.0`) across `scripts/setup.sh`, `Dockerfile`, `docker-compose.yml`, and K8s.
  - Consolidate PostgreSQL migrations into a single idempotent path (`CREATE TABLE IF NOT EXISTS` + single migration runner before app start).
- **Data / Simulation:** Start local Postgres 17 (`scripts/pg_dev.sh`) and run full test suite (`0` skipped).

### Phase 1: Wire Production Spine & Close Safety/Lifecycle Holes (Week 1)
- **Improvements:**
  1. **Real Wiring:** Read `HARNESS_PG_DSN`, `HARNESS_OPA_URL`/`HARNESS_OPA_SOCKET`, `HARNESS_FDE_CONFIG`; add `harness-worker` entrypoint running `WorkerLoop` + `PostgresQueue`; remove inline `auto_execute` from HTTP POSTs; fix `docker-compose.yml` worker and Helm templates.
  2. **AuthN/AuthZ:** Derive `Principal` from API key / OIDC middleware; derive `org_id` from credential; reject unknown `org_id` on `GET`; enforce `approver != started_by` and `approver` role.
  3. **Fail-Closed OPA:** Require `is_object(data.packs)` and `is_object(data.limits)` in `policies/hooks.rego` `valid_input` (block with `policy_data_missing` when absent); generate K8s ConfigMap from `policies/hooks.rego` + `data.json` in CI; record SHA-256 `policy_version` on `PolicyClient`.
  4. **Run Semantics:** Re-read `runs.view(run_id).state` before every step in `Worker.run` and inside `Router.complete` before invoking the adapter; map failure `Finish` payloads to `RunState.FAILED`; make `SubagentRunner` pass intersected `allowed_models` + `tools` and charge a root-run `BudgetLedger` (with single-read/cached spend per step).
  5. **Residency & Redaction:** Require pinned `api_base` for `restricted` models; compare returned `Completion.provider_model` against `ModelSpec.version`; redact/hash PII before appending `model.request`/`model.response` and scan tool inputs/outputs.
- **Data & Mock Simulations:**
  - Build `evals/run_chaos_sim.py`: a multi-process simulation (2 FastAPI replicas + 2 `WorkerLoop` processes + real PG + real OPA + stateful mock LLM server supporting latency, 429/500 fault injection, and `SIGKILL`).
  - Simulate **200 concurrent/adversarial runs**: mid-call cancellations, worker crashes mid-model and mid-tool, missing OPA `data.json`, ungranted tool probes, cross-tenant API spoofing, runaway subagent spawning, and PII in tool payloads.

### Phase 2: Fix Routing Math, Close Feedback Loop & Run Real Counterfactual Benchmarks (Week 2)
- **Improvements:**
  1. **Fix Selector & Caching:** Fix `_efficiency_key` to rank by `(-round(utility, 6), price_out_per_mtok, -score)` so `cost_weight`/`latency_weight` actually govern trade-offs; align `RouteRule.quality_tolerance` with `max_quality_drop`; track `last_served_model` per `run_id` and add `cached_in_per_mtok` to `ModelSpec.cost()`.
  2. **Non-Circular Replay:** Record `selector_version`, `policy_version`, and `priors_hash` in `routing.decision`. Update `ReplayEngine` to re-grade recorded candidate outputs using the pack's verifier/rubric (or recorded per-model counterfactual outcomes) and real token pricing.
  3. **Close Outcome Loop:** Convert `step.outcome` + `model.response` events into persisted PostgreSQL `OutcomeStat` rows rather than volatile memory.
  4. **Honest Memory Layer:** Run **Spike 3** (wire real `graphiti-core` / `mem0ai` with a local/API embedder, or explicitly rename the current dict adapters to `InMemoryLexicalStore` if Spike 3 fails); retrieve using the run's actual `Principal` (not `default_principal`) and place `<untrusted_context>` in a `user`/`tool` message rather than `system`.
- **Data & Simulations:**
  1. **Spike 6 on Public Data:** Download `LLMRouterBench` bundles and run `spikes/06-routing-replay/replay_metrics.py` on mapped classes (code, tool use, math, knowledge) to establish real `Gain@B`, `Gap@O`, and `CostSave`.
  2. **Real Counterfactual Finance Corpus (`evals/data/finance_counterfactual_120.jsonl`):** Expand `evals/bank_synthetic_data.py` and the 4 finance packs to **120 realistic tasks** across 4 difficulty tiers (clean invoices, noisy OCR/multi-currency invoices, contradictory payout clauses, adversarial prompt-injected vendor emails). Run **all 3 real model tiers** (`small`, `medium`, `large`) per step to record ground-truth `(output, prompt_tokens, cached_tokens, completion_tokens, latency_ms, verifier_pass, rubric_score, cost_usd)`.
  3. **1,000-Run Monte Carlo Simulation:** Resample the counterfactual matrix under simulated provider outages (5% 429/500 rate), cache hit rates, and progressive `OutcomeStat` updates to generate Pareto curves (`cost_per_success` vs `task_success_rate`) comparing Best-Single-Model, `StaticPriorSelector`, `AdaptiveOutcomeSelector`, and Oracle.

### Phase 3: End-to-End Public Benchmarks, Approver UI & Protocol Reach (Weeks 3–4)
- **Improvements & Simulations:**
  1. **Run Spike 5 End-to-End:** Execute 3–5 `TheAgentCompany` finance Docker tasks (`finance-invoice-matching`, `finance-revenue-reconciliation`, `finance-expense-validation`) + a 50-contract `CUAD` clause extraction subset through the live control plane, OPA, PG, and LiteLLM, scored by their official graders.
  2. **Run Spike 4 (Egress):** Test `spikes/04-egress/` on a real `kind`/k3s cluster with Cilium or Calico to prove denied direct-to-provider traffic is both blocked and logged.
  3. **Product Differentiators:** Build the diff-style **Approver Workbench** in `src/harness/ui.py` (draft, cited policy/skill version, verifier/rubric verdict, spend so far), hash-chain the `events` table, and—only if external harnesses are required for v1—add SSE streaming + `tools`/`tool_choice` passthrough to `/v1/chat/completions` and native Anthropic schema to `/v1/messages`.

---

## 4. Evaluation Strategy at Every Phase

| Phase | Automated Checks | Simulation / Dataset | Key Metrics & Exit Gate |
| --- | --- | --- | --- |
| **Phase 0** | `pytest` with real PG + OPA; Dockerfile build as non-root; Trivy/pip-audit | Full 121-test contract suite | **121/121 pass, 0 skipped**; clean git tree; reproducible container build |
| **Phase 1** | 5,000-input OPA vs embedded parity test; auth/RBAC integration tests; cancel/fail/subagent regression tests | `run_chaos_sim.py` (200 multi-replica, crash, cancel, & attack runs) | **0** post-cancel writes, **0** fail-open verdicts without `data.json`, **0** failed tasks marked `SUCCEEDED`, **0** cross-tenant leaks, **100%** crash resume, **< 5 ms** hook p95 |
| **Phase 2** | Unit tests for `_efficiency_key` sensitivity, `ReplayEngine` verifier re-grading, & cached cost math | `LLMRouterBench` (Spike 6); `corpus.py` + `tau2-bench` `banking_knowledge` (Spike 3); 120-task real-model counterfactual matrix + 1,000-run Monte Carlo | **Spike 3**: 0 permission leaks, 0 stale docs. **Replay**: >= 99% fidelity, non-circular gate passes **>= 30% cost-per-success savings at <= 1 pt drop** (or formal pivot to Pillar 1) |
| **Phase 3** | E2E smoke tests on Approver UI, hash-chain `verify()`, and (if in scope) SSE streaming + tool calls | 3–5 `TheAgentCompany` finance tasks + 50 `CUAD` contracts + Spike 4 K8s NetworkPolicy probe | Pass official benchmark graders within <= 1 pt of frontier baseline at >= 30% lower cost; **100%** blocked + logged direct egress attempts |

---

## 5. Broad Cost Calculation (Tokens, Spend & Tools)

*Pricing note: Live LLM estimates below use representative API tiers similar to `_default_catalogue` in `src/harness/fde.py` (`small` ~$0.15/$0.60, `medium` ~$0.80/$4.00, `large` ~$3.00/$15.00 per MTok); real invoice totals will vary by exact provider chosen.*

### A. Live LLM Evaluation & Data Generation Tokens
| Workload | Volume Estimate | Approx. Tokens (In / Out) | Estimated Cost (USD) |
| --- | --- | --- | --- |
| **Phase 0 & 1 (Infra, Chaos, Parity)** | Mock provider + local PG/OPA | `0` | **$0** |
| **Phase 2: Spike 6 (`LLMRouterBench`)** | Pre-recorded bundles | `0` | **$0** |
| **Phase 2: Counterfactual Matrix (120 tasks x 3 steps x 3 models + rubric)** | ~1,080 task calls + ~360 grader calls | ~3.0M in / ~0.6M out | **$5 – $12** |
| **Phase 2: Spike 3 (Memory Bake-off: 8 docs + ~200 `tau2-bench` docs)** | Ingestion + extraction + embeddings | ~2.5M in / ~0.3M out | **$2 – $6** (`$0` via local Ollama) |
| **Phase 3: Real Benchmarks (`TheAgentCompany` 3–5 tasks x 3 baselines + 50 `CUAD`)** | ~150–300 multi-turn agent & extraction calls | ~6.0M in / ~0.8M out | **$20 – $50** |
| **Buffer for Prompt/Grader Tuning & Ablations (~30%)** | Iterative re-runs | ~3.5M in / ~0.5M out | **$8 – $20** |
| **Total Live Eval Token Budget** | — | **~15M in / ~2.2M out (~17M total)** | **$35 – $88** |

### B. Coding-Agent Tokens & Tool Calls to Build & Verify the Product
- **Engineering scope:** ~15–22 focused coding/debugging sessions across Phase 0–3 (wiring PG/OPA/WorkerLoop, AuthN/RBAC, Rego + parity tests, worker cancel/fail/subagent fixes, selector/replay rewrite, Spike 3/5/6 harnesses, chaos sim, Approver UI, and optionally streaming/tool passthrough).
- **Tool calls:** ~400–650 total tool invocations (file reads/edits, `pytest`, `opa eval`, `docker compose` / Postgres migrations, K8s/kind probes, and eval runners).
- **Coding-agent token volume:** ~**10M–20M input tokens** (mostly prompt-cached repo context across multi-turn edits) and ~**0.8M–1.6M output tokens** -> roughly **$25 – $70** in coding-model API spend (substantially lower with flat-rate subscription tooling or aggressive prompt caching).

### C. Required Tools & Infrastructure (Free / Open-Source)
- **Local / CI Runtime:** Docker Desktop (PostgreSQL 17, OPA `1.22+`, `TheAgentCompany` task containers, optional `kind` + Cilium/Calico for Spike 4, optional Neo4j/FalkorDB + Qdrant for Graphiti/Mem0).
- **Python & Testing Stack:** `pytest`, `pytest-asyncio`, `httpx`, `aiohttp` (already in `pyproject.toml`), plus `uv`/`pip-tools`, `ruff`, and `graphiti-core` / `mem0ai` for Spike 3.
- **Public Datasets:** `LLMRouterBench`, `TheAgentCompany`, `CUAD`, and `tau2-bench` (`banking_knowledge`) — all freely downloadable.

**Grand Total External Spend to Reach Production-Wired POC & Validated Routing Thesis:** roughly **30M–40M total tokens** across evals + coding agent (**~$60 – $160** total API spend, assuming local Docker compute).
