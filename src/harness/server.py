"""FastAPI / HTTP Control-Plane & Router Service (PRD R1, P8, H2, H6, H8; Architecture section 2).

Exposes:
  * Control Plane & Admin API (`/v1/runs`, `/v1/fde/deployments`, `/v1/replay`, `/v1/admin/kill-switch`, `/v1/metrics`)
  * OpenAI-compatible (`/v1/chat/completions`) and Anthropic-compatible (`/v1/messages`) model router endpoints
    for external harnesses (Claude Agent SDK, OpenHands, Goose).

Startup defaults are production-shaped for single-MacBook MVP demos:
  * File-backed SQLite event log (`HARNESS_DB_PATH`, default `data/harness.db`)
  * Out-of-process fail-closed OPA `PolicyClient` (`HARNESS_OPA_URL` / `HARNESS_OPA_UNIX_SOCKET`)
  * Real `LiteLLMAdapter` (no silent mock adapter)
  * Bearer-token AuthN/RBAC (`HARNESS_OPERATOR_TOKEN`, `HARNESS_APPROVER_TOKEN`, `HARNESS_TOKENS_JSON`)
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .auth import AuthPrincipal, TokenStore
from .context import Principal
from .eval_matrix import replay_counterfactual_matrix
from .events import EventLog, SQLiteEventLog
from .fde import FDEDeployment
from .ids import uuid7
from .policy import EmbeddedPolicyClient, PolicyClient, policy_version
from .router import RouterError, RoutingRequest
from .router.adapter import LiteLLMAdapter
from .runs import InvalidTransition

DEFAULT_DB_PATH = Path("data/harness.db")
DEFAULT_OPA_URL = "http://127.0.0.1:8181"
DEFAULT_REGO_PATH = Path(__file__).resolve().parents[2] / "policies" / "hooks.rego"


def _default_policy_version() -> str:
    if DEFAULT_REGO_PATH.exists():
        return policy_version(DEFAULT_REGO_PATH)
    return ""


def _build_default_log(db_path: str | Path | None = None) -> SQLiteEventLog:
    raw = str(db_path if db_path is not None else os.environ.get("HARNESS_DB_PATH", str(DEFAULT_DB_PATH)))
    if raw != ":memory:":
        Path(raw).parent.mkdir(parents=True, exist_ok=True)
    return SQLiteEventLog(path=raw)


def _build_default_policy_client() -> PolicyClient:
    unix_socket = os.environ.get("HARNESS_OPA_UNIX_SOCKET") or None
    base_url = os.environ.get("HARNESS_OPA_URL") or DEFAULT_OPA_URL
    timeout_s = float(os.environ.get("HARNESS_OPA_TIMEOUT_S", "0.5"))
    return PolicyClient(
        base_url=None if unix_socket else base_url,
        unix_socket=unix_socket,
        timeout_s=timeout_s,
        version=_default_policy_version(),
    )


class DeploymentConfigPayload(BaseModel):
    organization: dict[str, Any] = Field(default_factory=lambda: {"org_id": "org-default", "name": "Enterprise Org", "region": "eu"})
    memory_engine: str = "graphiti"
    routing_map: list[dict[str, Any]] = Field(default_factory=list)
    context_items: list[dict[str, Any]] = Field(default_factory=list)
    skills: list[dict[str, Any]] = Field(default_factory=list)
    memory_facts: list[dict[str, Any]] = Field(default_factory=list)
    task_logs: list[dict[str, Any]] = Field(default_factory=list)
    custom_workflows: list[dict[str, Any]] = Field(default_factory=list)


class SprinkleContextPayload(BaseModel):
    items: list[dict[str, Any]] = Field(default_factory=list)
    skills: list[dict[str, Any]] = Field(default_factory=list)


class SprinkleMemoryPayload(BaseModel):
    facts: list[dict[str, Any]] = Field(default_factory=list)


class SprinkleTaskLogsPayload(BaseModel):
    logs: list[dict[str, Any]] = Field(default_factory=list)


class ContextQueryPayload(BaseModel):
    query: str
    run_id: str = "api-context-query"
    step_id: str = "step-0"
    teams: list[str] = Field(default_factory=lambda: ["finance", "fde"])
    max_clearance: str = "restricted"
    limit: int = 6


class RoutePreviewPayload(BaseModel):
    task_class: str
    step_role: str = "*"
    allowed_models: list[str] | None = None
    stronger_than: str | None = None


class SubmitRunPayload(BaseModel):
    run_id: str | None = None
    pack: str = "ap_logging"
    input: dict[str, Any] = Field(default_factory=dict)
    budget_usd: float = 1.0
    auto_execute: bool = True


class ApprovalDecisionPayload(BaseModel):
    approved: bool
    auto_resume: bool = True


class ForkRunPayload(BaseModel):
    upto_seq: int
    new_run_id: str | None = None
    auto_execute: bool = False


class SubagentSpawnPayload(BaseModel):
    parent_run_id: str
    child_pack: str
    input: dict[str, Any] = Field(default_factory=dict)
    budget_usd: float = 0.25


class ReplayRequestPayload(BaseModel):
    run_ids: list[str] | None = None
    baseline_model_id: str | None = None
    cost_saving_target: float = 0.30
    max_quality_drop: float = 0.01  # aggregate release gate (separate from per-step RouteRule.quality_tolerance)


class KillSwitchPayload(BaseModel):
    active: bool
    pack: str | None = None


class ChatCompletionPayload(BaseModel):
    model: str = "auto"
    messages: list[dict[str, Any]]
    max_tokens: int = 512
    run_id: str | None = None
    step_id: str = "ext-step-0"
    pack: str = "ap_logging"
    step_role: str = "extract"
    task_class: str = "extract"
    data_class: str = "internal"
    allowed_models: list[str] | None = None
    run_limit_usd: float = 1.0


class ControlPlaneManager:
    """Manages multi-tenant `FDEDeployment` instances backed by explicit log, policy client, and adapter."""

    def __init__(
        self,
        *,
        db_path: str | Path | None = None,
        log: EventLog | None = None,
        policy_client: PolicyClient | EmbeddedPolicyClient | None = None,
        adapter: LiteLLMAdapter | None = None,
        default_org_id: str | None = None,
    ) -> None:
        self.log: EventLog = log if log is not None else _build_default_log(db_path)
        self.policy_client: PolicyClient | EmbeddedPolicyClient = (
            policy_client if policy_client is not None else _build_default_policy_client()
        )
        self.adapter: LiteLLMAdapter = adapter if adapter is not None else LiteLLMAdapter()
        self.deployments: dict[str, FDEDeployment] = {}

        org_id = default_org_id or os.environ.get("HARNESS_ORG_ID", "org-default")
        default_dep = FDEDeployment(
            org_id=org_id,
            org_name="Default Enterprise Org",
            log=self.log,
            policy_client=self.policy_client,
            adapter=self.adapter,
        )
        self.deployments[default_dep.org_id] = default_dep

    def get(self, org_id: str) -> FDEDeployment | None:
        return self.deployments.get(org_id)

    def configure_from_dict(self, config: dict[str, Any], org_id: str | None = None) -> FDEDeployment:
        cfg = {**config, "organization": dict(config.get("organization", {}))}
        target_org = org_id or cfg["organization"].get("org_id", "org-default")
        cfg["organization"]["org_id"] = target_org
        existing = self.deployments.get(target_org)
        dep = FDEDeployment.from_dict(
            cfg,
            log=existing.log if existing else self.log,
            policy_client=existing.policy_client if existing else self.policy_client,
            adapter=existing.adapter if existing else self.adapter,
        )
        self.deployments[target_org] = dep
        return dep


def create_app(
    manager: ControlPlaneManager | None = None,
    token_store: TokenStore | None = None,
) -> Any:
    """Creates and configures the FastAPI Control-Plane and Router application."""
    from fastapi import Depends, FastAPI, Header, HTTPException
    from fastapi.responses import HTMLResponse
    from .ui import DASHBOARD_HTML

    mgr = manager or ControlPlaneManager()
    tokens = token_store if token_store is not None else TokenStore.from_env()
    app = FastAPI(
        title="Agent Control Harness & Model Routing Layer",
        version="0.1.0",
        description="Enterprise control plane, step-aware model router, FDE customization layer, and replay engine.",
    )
    app.state.manager = mgr
    app.state.token_store = tokens

    def require_auth(authorization: str | None = Header(default=None)) -> AuthPrincipal:
        principal = tokens.resolve(authorization)
        if principal is None:
            raise HTTPException(
                status_code=401,
                detail="missing or invalid bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return principal

    def require_deployment(org_id: str) -> FDEDeployment:
        dep = mgr.get(org_id)
        if dep is None:
            raise HTTPException(status_code=404, detail=f"unknown org_id {org_id!r}")
        return dep

    def assert_same_org(path_org_id: str, principal: AuthPrincipal) -> None:
        if path_org_id != principal.org_id:
            raise HTTPException(status_code=403, detail="cross-tenant access denied")

    @app.get("/", response_class=HTMLResponse)
    async def dashboard() -> str:
        return DASHBOARD_HTML

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "harness-orch-control-plane",
            "version": "0.1.0",
            "deployments": sorted(mgr.deployments.keys()),
            "auth_configured": tokens.configured,
            "policy_backend": type(mgr.policy_client).__name__,
            "adapter_backend": type(mgr.adapter).__name__,
            "timestamp": time.time(),
        }

    @app.post("/v1/fde/deployments/bank-demo")
    async def init_bank_demo(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        from evals.bank_agents import build_bank_deployment
        from evals.bank_synthetic_data import generate_enterprise_bank_dataset

        if principal.org_id not in mgr.deployments:
            dep, ds = build_bank_deployment()
            mgr.deployments[dep.org_id] = dep
        else:
            dep = mgr.deployments[principal.org_id]
            ds = generate_enterprise_bank_dataset()
        return {
            "status": "ready",
            "org_id": dep.org_id,
            "tables": len(ds.tables),
            "task_logs": len(ds.task_logs),
            "packs": sorted(dep.packs.keys()),
        }

    @app.get("/v1/metrics")
    async def metrics(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        run_ids = list(dep.log.run_ids(principal.org_id))
        total_spend = sum(dep.budget.spent(rid) for rid in run_ids)
        states: dict[str, int] = {}
        for rid in run_ids:
            st = dep.orchestrator.runs.view(rid).state
            key = st.value if st else "unknown"
            states[key] = states.get(key, 0) + 1
        return {
            "org_id": principal.org_id,
            "total_runs": len(run_ids),
            "runs_by_state": states,
            "total_spend_usd": round(total_spend, 6),
            "circuit_breakers": {mid: dep.breaker.state(mid) for mid in dep.catalogue},
            "outcome_stats": dep.selector.outcome_stats(),
        }

    # ---- FDE Customization & Enterprise Context Endpoints --------------------------------------------------
    @app.post("/v1/fde/deployments")
    async def configure_deployment(
        payload: DeploymentConfigPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        dep = mgr.configure_from_dict(payload.model_dump(), org_id=principal.org_id)
        return {
            "status": "configured",
            "org_id": dep.org_id,
            "org_name": dep.org_name,
            "region": dep.region,
            "memory_engine": dep.context.engine.name,
            "registered_packs": sorted(dep.packs.keys()),
            "catalogue_models": sorted(dep.catalogue.keys()),
            "skills": dep.skills.list_headers(principal=dep.default_principal),
            "outcome_stats_count": len(dep.selector.outcome_stats()),
        }

    @app.get("/v1/fde/deployments/{org_id}")
    async def get_deployment(org_id: str, principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        assert_same_org(org_id, principal)
        dep = require_deployment(org_id)
        return {
            "org_id": dep.org_id,
            "org_name": dep.org_name,
            "region": dep.region,
            "memory_engine": dep.context.engine.name,
            "registered_packs": sorted(dep.packs.keys()),
            "catalogue_models": sorted(dep.catalogue.keys()),
            "skills": dep.skills.list_headers(principal=dep.default_principal),
            "outcome_stats": dep.selector.outcome_stats(),
        }

    @app.post("/v1/fde/deployments/{org_id}/context")
    async def sprinkle_context(
        org_id: str,
        payload: SprinkleContextPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        assert_same_org(org_id, principal)
        dep = require_deployment(org_id)
        added_items = dep.sprinkle_context(payload.items) if payload.items else 0
        added_skills = dep.sprinkle_skills(payload.skills) if payload.skills else 0
        return {
            "status": "ok",
            "org_id": org_id,
            "ingested_context_items": added_items,
            "registered_skills": added_skills,
        }

    @app.post("/v1/fde/deployments/{org_id}/context/query")
    async def query_context(
        org_id: str,
        payload: ContextQueryPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        assert_same_org(org_id, principal)
        dep = require_deployment(org_id)
        caller = Principal(
            id=principal.id,
            org_id=principal.org_id,
            teams=tuple(payload.teams),
            max_clearance=payload.max_clearance,
        )
        items = dep.context.retrieve(
            query=payload.query,
            caller=caller,
            run_id=payload.run_id,
            step_id=payload.step_id,
            limit=payload.limit,
        )
        return {
            "org_id": org_id,
            "count": len(items),
            "items": [
                {
                    "item_id": i.item_id,
                    "item_type": i.item_type,
                    "kind": i.kind,
                    "title_or_key": i.title_or_key,
                    "content": i.content,
                    "version_no": i.version_no,
                    "citation": i.citation,
                    "score": i.score,
                    "priority_rank": i.priority_rank,
                    "trust": i.trust,
                }
                for i in items
            ],
        }

    @app.post("/v1/fde/deployments/{org_id}/memory")
    async def sprinkle_memory(
        org_id: str,
        payload: SprinkleMemoryPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        assert_same_org(org_id, principal)
        dep = require_deployment(org_id)
        ref_ids = dep.sprinkle_memory(payload.facts)
        return {"status": "ok", "org_id": org_id, "memory_ref_ids": ref_ids}

    @app.post("/v1/fde/deployments/{org_id}/task-logs")
    async def sprinkle_task_logs(
        org_id: str,
        payload: SprinkleTaskLogsPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        assert_same_org(org_id, principal)
        dep = require_deployment(org_id)
        count = dep.sprinkle_task_logs(payload.logs)
        return {
            "status": "ok",
            "org_id": org_id,
            "ingested_logs": count,
            "outcome_stats": dep.selector.outcome_stats(),
        }

    @app.post("/v1/fde/deployments/{org_id}/route-preview")
    async def preview_route(
        org_id: str,
        payload: RoutePreviewPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        assert_same_org(org_id, principal)
        dep = require_deployment(org_id)
        rule = dep.routing_map.get_rule(payload.task_class, payload.step_role)
        quality_tolerance = rule.quality_tolerance if rule else dep.routing_map.default_tolerance
        ranked = dep.preview_optimal_route(
            task_class=payload.task_class,
            step_role=payload.step_role,
            allowed_models=payload.allowed_models,
            stronger_than=payload.stronger_than,
        )
        return {
            "org_id": org_id,
            "task_class": payload.task_class,
            "step_role": payload.step_role,
            "quality_tolerance": quality_tolerance,  # per-step selection band (separate from replay max_quality_drop)
            "optimal_model": ranked[0]["model_id"] if ranked else None,
            "candidates": ranked,
        }

    # ---- Run Lifecycle & Approval Endpoints (PRD H2, H6, H8) ----------------------------------------------
    @app.post("/v1/runs")
    async def create_run(
        payload: SubmitRunPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        if payload.pack not in dep.packs:
            raise HTTPException(status_code=404, detail=f"unknown pack {payload.pack!r}")
        rid = payload.run_id or f"run-{uuid7()}"
        dep.orchestrator.submit(
            rid,
            pack=payload.pack,
            run_input={**payload.input, "_run_id": rid},
            budget_usd=payload.budget_usd,
            started_by=principal.id,
        )
        view = await dep.worker.run(rid) if payload.auto_execute else dep.orchestrator.runs.view(rid)
        return _format_run_view(dep, view)

    @app.get("/v1/runs")
    async def list_runs(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        runs: list[dict[str, Any]] = []
        if hasattr(dep.log, "run_ids"):
            for rid in dep.log.run_ids(principal.org_id, type="run.created"):
                view = dep.orchestrator.runs.view(rid)
                if view.state is not None:
                    runs.append(_format_run_view(dep, view))
        return {"org_id": principal.org_id, "runs": list(reversed(runs))}

    @app.get("/v1/runs/{run_id}")
    async def get_run(run_id: str, principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        view = dep.orchestrator.runs.view(run_id)
        if view.state is None:
            raise HTTPException(status_code=404, detail=f"run {run_id!r} not found")
        return _format_run_view(dep, view)

    @app.post("/v1/runs/{run_id}/execute")
    async def execute_run(run_id: str, principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        view = await dep.worker.run(run_id)
        return _format_run_view(dep, view)

    @app.post("/v1/runs/{run_id}/pause")
    async def pause_run(run_id: str, principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        try:
            view = dep.orchestrator.runs.transition(run_id, "run.paused")
        except InvalidTransition as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        return _format_run_view(dep, view)

    @app.post("/v1/runs/{run_id}/resume")
    async def resume_run(
        run_id: str,
        auto_execute: bool = True,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        try:
            view = dep.orchestrator.runs.transition(run_id, "run.resumed")
            if auto_execute:
                view = await dep.worker.run(run_id)
        except InvalidTransition as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        return _format_run_view(dep, view)

    @app.post("/v1/runs/{run_id}/cancel")
    async def cancel_run(run_id: str, principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        try:
            view = dep.orchestrator.cancel(run_id, by=principal.id)
        except InvalidTransition as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        return _format_run_view(dep, view)

    @app.post("/v1/runs/{run_id}/fork")
    async def fork_run(
        run_id: str,
        payload: ForkRunPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        try:
            view = dep.fork_from_checkpoint(run_id, upto_seq=payload.upto_seq, new_run_id=payload.new_run_id)
            if payload.auto_execute:
                view = await dep.worker.run(view.run_id)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        return _format_run_view(dep, view)

    @app.post("/v1/runs/{run_id}/approvals/{approval_id}")
    async def decide_approval(
        run_id: str,
        approval_id: str,
        payload: ApprovalDecisionPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        if principal.role != "approver":
            raise HTTPException(status_code=403, detail="approver role required")
        dep = require_deployment(principal.org_id)
        current = dep.orchestrator.runs.view(run_id)
        if current.state is None:
            raise HTTPException(status_code=404, detail=f"run {run_id!r} not found")
        if payload.approved and current.started_by == principal.id:
            raise HTTPException(status_code=403, detail="approver cannot approve a run they started")
        try:
            view = dep.orchestrator.decide(
                run_id,
                approval_id=approval_id,
                approved=payload.approved,
                approver=principal.id,
            )
            if payload.auto_resume:
                view = await dep.worker.run(run_id)
        except PermissionError as e:
            raise HTTPException(status_code=403, detail=str(e)) from e
        except InvalidTransition as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        return _format_run_view(dep, view)

    @app.get("/v1/runs/{run_id}/events")
    async def list_run_events(
        run_id: str,
        after_seq: int = 0,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        evs = dep.log.read(principal.org_id, run_id, after_seq=after_seq)
        corrupted = dep.log.verify(principal.org_id, run_id) if hasattr(dep.log, "verify") else []
        return {
            "org_id": principal.org_id,
            "run_id": run_id,
            "integrity_ok": len(corrupted) == 0,
            "corrupted_seqs": corrupted,
            "events": [
                {
                    "id": e.id,
                    "seq": e.seq,
                    "type": e.type,
                    "step_id": e.step_id,
                    "payload": e.payload,
                    "payload_hash": e.payload_hash,
                    "created_at": e.created_at,
                }
                for e in evs
            ],
        }

    @app.post("/v1/subagents")
    async def spawn_subagent(
        payload: SubagentSpawnPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        try:
            return await dep.subagents.run_subagent(
                parent_run_id=payload.parent_run_id,
                child_pack_name=payload.child_pack,
                child_input=payload.input,
                requested_budget_usd=payload.budget_usd,
                started_by=principal.id,
            )
        except (ValueError, KeyError) as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    # ---- Deterministic Replay & Admin Kill Switch (PRD P4, P6, P8) ----------------------------------------
    @app.post("/v1/replay")
    async def run_replay(
        payload: ReplayRequestPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        report = dep.replay_engine.evaluate(
            candidate_selector=dep.selector,
            run_ids=payload.run_ids,
            baseline_model_id=payload.baseline_model_id,
            cost_saving_target=payload.cost_saving_target,
            max_quality_drop=payload.max_quality_drop,
        )
        return report.as_dict()

    @app.get("/v1/eval-matrix")
    async def get_eval_matrix(
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        raw = os.environ.get("HARNESS_MATRIX_PATH", "data/ap_logging_matrix.json")
        mpath = Path(raw)
        if not mpath.is_absolute():
            mpath = Path(__file__).resolve().parents[2] / mpath
        if not mpath.exists():
            raise HTTPException(status_code=404, detail=f"matrix file not found: {mpath.name}")
        matrix = json.loads(mpath.read_text())
        models = matrix.get("models") or ["m-small", "m-large"]
        routed = models[0]
        baseline = models[1] if len(models) > 1 else models[0]
        report = replay_counterfactual_matrix(matrix, routed_model_id=routed, baseline_model_id=baseline, escalate_on_fail=True)
        rows = matrix.get("rows", [])
        highlight = None
        if rows:
            first = rows[0]
            atts = first.get("attempts", {})
            if routed in atts and baseline in atts:
                highlight = {
                    "task_id": first["task_id"],
                    "routed": {
                        "model": atts[routed].get("provider_model", routed),
                        "completion_tokens": atts[routed].get("completion_tokens", 0),
                        "reasoning_tokens": atts[routed].get("reasoning_tokens", 0),
                        "cost_usd": atts[routed].get("cost_usd", 0.0),
                    },
                    "baseline": {
                        "model": atts[baseline].get("provider_model", baseline),
                        "completion_tokens": atts[baseline].get("completion_tokens", 0),
                        "reasoning_tokens": atts[baseline].get("reasoning_tokens", 0),
                        "cost_usd": atts[baseline].get("cost_usd", 0.0),
                    },
                }
        return {
            "matrix_file": mpath.name,
            "pack": matrix.get("pack", "ap_logging"),
            "report": report,
            "reasoning_highlight": highlight,
        }

    @app.post("/v1/admin/kill-switch")
    async def set_kill_switch(
        payload: KillSwitchPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        if isinstance(dep.policy_client, EmbeddedPolicyClient):
            dep.policy_client.set_kill_switch(payload.active, pack=payload.pack)
        return {
            "status": "updated",
            "org_id": principal.org_id,
            "pack": payload.pack,
            "kill_switch_active": payload.active,
        }

    # ---- OpenAI & Anthropic Compatible Router Endpoints (PRD R1, H9) --------------------------------------
    @app.post("/v1/chat/completions")
    async def openai_chat_completions(
        payload: ChatCompletionPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        rid = payload.run_id or f"ext-oai-{uuid7()}"
        allowed = payload.allowed_models or (list(dep.catalogue.keys()) if payload.model == "auto" else [payload.model])
        req = RoutingRequest(
            org_id=principal.org_id,
            run_id=rid,
            step_id=payload.step_id,
            pack=payload.pack,
            step_role=payload.step_role,
            task_class=payload.task_class,
            data_class=payload.data_class,
            messages=payload.messages,
            allowed_models=allowed,
            run_limit_usd=payload.run_limit_usd,
            max_tokens=payload.max_tokens,
        )
        try:
            res = await dep.router.complete(req)
        except RouterError as e:
            raise HTTPException(status_code=403, detail={"reason": e.reason, "decision_id": e.decision_id}) from e
        return {
            "id": f"chatcmpl-{res.decision_id}",
            "object": "chat.completion",
            "model": res.model_id,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": res.text},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": res.prompt_tokens,
                "completion_tokens": res.completion_tokens,
                "total_tokens": res.prompt_tokens + res.completion_tokens,
                "cached_input_tokens": res.cached_input_tokens,
                "cache_write_tokens": res.cache_write_tokens,
                "reasoning_tokens": res.reasoning_tokens,
                "cost_usd": res.cost_usd,
                "cost_source": res.cost_source,
                "provider_model": res.provider_model,
            },
            "harness_routing": {
                "decision_id": res.decision_id,
                "tier": res.tier,
                "fallback_from": res.fallback_from,
            },
        }

    @app.post("/v1/messages")
    async def anthropic_messages(
        payload: ChatCompletionPayload,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        dep = require_deployment(principal.org_id)
        rid = payload.run_id or f"ext-ant-{uuid7()}"
        allowed = payload.allowed_models or (list(dep.catalogue.keys()) if payload.model == "auto" else [payload.model])
        req = RoutingRequest(
            org_id=principal.org_id,
            run_id=rid,
            step_id=payload.step_id,
            pack=payload.pack,
            step_role=payload.step_role,
            task_class=payload.task_class,
            data_class=payload.data_class,
            messages=payload.messages,
            allowed_models=allowed,
            run_limit_usd=payload.run_limit_usd,
            max_tokens=payload.max_tokens,
        )
        try:
            res = await dep.router.complete(req)
        except RouterError as e:
            raise HTTPException(status_code=403, detail={"reason": e.reason, "decision_id": e.decision_id}) from e
        return {
            "id": f"msg_{res.decision_id}",
            "type": "message",
            "role": "assistant",
            "model": res.model_id,
            "content": [{"type": "text", "text": res.text}],
            "stop_reason": "end_turn",
            "usage": {
                "input_tokens": res.prompt_tokens,
                "output_tokens": res.completion_tokens,
                "cached_input_tokens": res.cached_input_tokens,
                "cache_write_tokens": res.cache_write_tokens,
                "reasoning_tokens": res.reasoning_tokens,
                "cost_usd": res.cost_usd,
                "cost_source": res.cost_source,
                "provider_model": res.provider_model,
            },
            "harness_routing": {
                "decision_id": res.decision_id,
                "tier": res.tier,
                "fallback_from": res.fallback_from,
            },
        }

    def _format_run_view(dep: FDEDeployment, view: Any) -> dict[str, Any]:
        evs = dep.log.read(dep.org_id, view.run_id)
        succeeded = [e.payload.get("result") for e in evs if e.type == "run.succeeded"]
        return {
            "org_id": dep.org_id,
            "run_id": view.run_id,
            "state": view.state.value if view.state else None,
            "last_seq": view.last_seq,
            "started_by": view.started_by,
            "failure_reason": view.failure_reason,
            "pending_approval": view.pending_approval,
            "spent_usd": round(dep.budget.spent(view.run_id), 6),
            "spend_breakdown": dep.budget.spend_breakdown(view.run_id),
            "result": succeeded[-1] if succeeded else None,
            "meta": view.meta,
        }

    return app
