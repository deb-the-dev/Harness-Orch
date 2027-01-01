"""Tests for the FastAPI Control-Plane and Router HTTP service (`src/harness/server.py`)."""
from __future__ import annotations

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from harness.auth import AuthPrincipal, TokenStore
from harness.events import SQLiteEventLog
from harness.fde import FDEDeployment
from harness.policy import EmbeddedPolicyClient, PolicyClient, build_policy_data
from harness.router.adapter import LiteLLMAdapter
from harness.server import ControlPlaneManager, create_app

OP_TOKEN = "op-secret-token"
AP_TOKEN = "ap-secret-token"
ORG_ID = "org-api-test"


def _make_test_app():
    policy = EmbeddedPolicyClient(build_policy_data({"ap_logging": {"tools": ["log_invoice", "send_vendor_message", "read_artifact"], "models": ["m-small", "m-large"], "restricted_regions": ["me"]}}))
    mgr = ControlPlaneManager(
        log=SQLiteEventLog(":memory:"),
        policy_client=policy,
        adapter=FDEDeployment._default_mock_adapter(),
        default_org_id=ORG_ID,
    )
    tokens = TokenStore({
        OP_TOKEN: AuthPrincipal(id="alice-op", org_id=ORG_ID, role="operator"),
        AP_TOKEN: AuthPrincipal(id="bob-approver", org_id=ORG_ID, role="approver"),
        "other-org-tok": AuthPrincipal(id="eve", org_id="org-missing", role="operator"),
        "self-approve-tok": AuthPrincipal(id="alice-op", org_id=ORG_ID, role="approver"),
    })
    return create_app(manager=mgr, token_store=tokens), mgr


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_default_manager_uses_real_backends(tmp_path, monkeypatch):
    db_file = tmp_path / "mvp.db"
    monkeypatch.setenv("HARNESS_DB_PATH", str(db_file))
    monkeypatch.setenv("HARNESS_OPA_URL", "http://127.0.0.1:18181")
    mgr = ControlPlaneManager()
    assert db_file.exists()
    assert isinstance(mgr.policy_client, PolicyClient)
    assert mgr.policy_client.base_url == "http://127.0.0.1:18181"
    assert type(mgr.adapter) is LiteLLMAdapter
    assert mgr.get("nonexistent-org") is None


def test_auth_and_tenant_isolation():
    app, _ = _make_test_app()
    client = TestClient(app)

    # /healthz is public
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["auth_configured"] is True

    # Missing/invalid token -> 401
    assert client.get(f"/v1/fde/deployments/{ORG_ID}").status_code == 401
    assert client.get(f"/v1/fde/deployments/{ORG_ID}", headers=_auth("wrong")).status_code == 401

    # Unknown org_id -> 404 (GET never creates a tenant)
    assert client.get("/v1/fde/deployments/org-missing", headers=_auth("other-org-tok")).status_code == 404

    # Cross-tenant path access -> 403
    assert client.get("/v1/fde/deployments/org-other", headers=_auth(OP_TOKEN)).status_code == 403


def test_control_plane_fde_lifecycle_and_router_endpoints():
    app, _ = _make_test_app()
    client = TestClient(app)
    op = _auth(OP_TOKEN)
    ap = _auth(AP_TOKEN)

    # 1. Configure an FDE enterprise deployment via REST
    cfg = {
        "organization": {"org_id": "ignored-body-org", "name": "API Enterprise Org", "region": "eu"},
        "memory_engine": "graphiti",
        "context_items": [
            {
                "external_id": "POL-01",
                "kind": "policy",
                "title": "Vendor Approval Policy",
                "content": "All outbound vendor messages require compliance approval.",
            }
        ],
        "skills": [
            {
                "name": "ap_check",
                "description": "Verify invoice totals.",
                "body": "Always match PO number.",
            }
        ],
        "memory_facts": [
            {
                "scope_type": "org",
                "scope_id": ORG_ID,
                "key": "default_terms",
                "content": "Default payment terms are Net-45.",
            }
        ],
        "task_logs": [
            {
                "task_class": "extract",
                "step_role": "extract",
                "model_id": "m-small",
                "success": True,
                "cost_usd": 0.00005,
                "latency_ms": 75.0,
                "verifier_score": 0.96,
            }
        ],
    }
    r = client.post("/v1/fde/deployments", json=cfg, headers=op)
    assert r.status_code == 200
    assert r.json()["org_id"] == ORG_ID  # derived from token, not body

    # 2. Preview optimal route (surfaces per-step quality_tolerance)
    r = client.post(f"/v1/fde/deployments/{ORG_ID}/route-preview", json={"task_class": "extract", "step_role": "extract"}, headers=op)
    assert r.status_code == 200
    assert r.json()["optimal_model"] == "m-small"
    assert "quality_tolerance" in r.json()

    # 3. Query scoped context
    r = client.post(f"/v1/fde/deployments/{ORG_ID}/context/query", json={"query": "payment terms approval"}, headers=op)
    assert r.status_code == 200
    assert r.json()["count"] >= 1
    assert r.json()["items"][0]["trust"] == "untrusted"

    # 4. Submit an ap_logging run -> pauses at external_comm approval wait
    r = client.post("/v1/runs", json={
        "pack": "ap_logging",
        "input": {"invoice_text": "Acme Corp $4250"},
        "budget_usd": 1.0,
    }, headers=op)
    assert r.status_code == 200
    run_data = r.json()
    run_id = run_data["run_id"]
    assert run_data["state"] == "approval_wait"
    assert run_data["started_by"] == "alice-op"
    approval_id = run_data["pending_approval"]["approval_id"]

    # 5. Operator cannot approve -> 403
    r_op_approve = client.post(f"/v1/runs/{run_id}/approvals/{approval_id}", json={"approved": True, "auto_resume": True}, headers=op)
    assert r_op_approve.status_code == 403

    # 6. Same principal even with approver role cannot self-approve -> 403
    r_self = client.post(f"/v1/runs/{run_id}/approvals/{approval_id}", json={"approved": True, "auto_resume": True}, headers=_auth("self-approve-tok"))
    assert r_self.status_code == 403

    # 7. Distinct approver approves and auto-resumes run -> succeeds
    r = client.post(f"/v1/runs/{run_id}/approvals/{approval_id}", json={"approved": True, "auto_resume": True}, headers=ap)
    assert r.status_code == 200
    assert r.json()["state"] == "succeeded"
    assert r.json()["result"]["message_sent"] is True

    # 8. Verify append-only event log, GET /v1/runs listing, spend_breakdown, and hash integrity
    r_list = client.get("/v1/runs", headers=op)
    assert r_list.status_code == 200
    assert any(item["run_id"] == run_id and "spend_breakdown" in item for item in r_list.json()["runs"])
    assert client.get("/v1/runs").status_code == 401

    r = client.get(f"/v1/runs/{run_id}/events", headers=op)
    assert r.status_code == 200
    assert r.json()["integrity_ok"] is True
    assert len(r.json()["events"]) >= 8

    # 8b. Verify Approver Workbench & Audit Timeline UI serves bearer-authenticated HTML
    r_ui = client.get("/")
    assert r_ui.status_code == 200
    assert "Approver Workbench" in r_ui.text
    assert "Audit Timeline" in r_ui.text
    assert "Demo Scenarios" in r_ui.text
    assert "Recorded Counterfactual Matrix" in r_ui.text
    assert "Authorization" in r_ui.text
    assert "visual-reviewer" not in r_ui.text

    # 8c. Verify GET /v1/eval-matrix requires auth and serves the recorded matrix report
    assert client.get("/v1/eval-matrix").status_code == 401
    r_mat = client.get("/v1/eval-matrix", headers=op)
    assert r_mat.status_code in (200, 404)
    if r_mat.status_code == 200:
        assert r_mat.json()["report"]["n"] == 20
        assert r_mat.json()["report"]["exploratory"] is True

    # 9. OpenAI-compatible and Anthropic-compatible router proxy endpoints (with provider-true usage fields)
    r_oai = client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "Extract invoice"}]}, headers=op)
    assert r_oai.status_code == 200
    assert r_oai.json()["object"] == "chat.completion"
    assert "cached_input_tokens" in r_oai.json()["usage"]
    assert "cost_source" in r_oai.json()["usage"]

    r_ant = client.post("/v1/messages", json={"messages": [{"role": "user", "content": "Extract invoice"}]}, headers=op)
    assert r_ant.status_code == 200
    assert r_ant.json()["type"] == "message"
    assert "reasoning_tokens" in r_ant.json()["usage"]
    assert "provider_model" in r_ant.json()["usage"]

    # 10. Run deterministic replay against m-large baseline (surfaces aggregate max_quality_drop gate)
    r_rep = client.post("/v1/replay", json={"baseline_model_id": "m-large", "max_quality_drop": 0.01}, headers=op)
    assert r_rep.status_code == 200
    assert r_rep.json()["replay_fidelity"] == 1.0
    assert r_rep.json()["cost_saved_pct"] > 0.30
    assert r_rep.json()["max_quality_drop"] == 0.01

    # 11. Activate kill switch -> blocks new model calls
    client.post("/v1/admin/kill-switch", json={"active": True}, headers=op)
    r_blocked = client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "Should be blocked"}]}, headers=op)
    assert r_blocked.status_code == 403
