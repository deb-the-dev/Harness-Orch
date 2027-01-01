from types import SimpleNamespace

import pytest

from harness.events import SQLiteEventLog
from harness.policy import EmbeddedPolicyClient, HookRunner
from harness.router import ModelSpec, Router, RoutingRequest
from harness.router.adapter import Completion, _extract_response_cost, _extract_usage_details
from harness.router.budget import BudgetLedger, cost_per_passing_task
from harness.router.selector import StaticPriorSelector

POLICY_DATA = {
    "packs": {"ap_logging": {"allowed_models": ["m-small", "m-large"], "restricted_regions": ["me"]}},
    "limits": {"max_tool_result_bytes": 65536},
}


class StubAdapter:
    def __init__(self, completion: Completion):
        self.completion = completion

    async def complete(self, spec: ModelSpec, messages: list[dict], max_tokens: int = 1024) -> Completion:
        return self.completion


def _make_router(adapter: StubAdapter):
    log = SQLiteEventLog()
    client = EmbeddedPolicyClient(POLICY_DATA, version="test-v1")
    cat = {
        "m-small": ModelSpec("m-small", "openai/gpt-4o-mini", "eu", 0.5, 1.5, version="2026-01"),
        "m-large": ModelSpec("m-large", "openai/gpt-4o", "eu", 5.0, 15.0, version="2026-02"),
    }
    sel = StaticPriorSelector({("extract", "*"): {"m-small": 0.9, "m-large": 0.92}, ("grade", "*"): {"m-small": 0.9}})
    budget = BudgetLedger(log, "org-1")
    router = Router(cat, sel, HookRunner(client, log, "org-1"), log, "org-1", budget=budget, adapter=adapter)
    return router, log, budget


def test_extract_usage_details_openai_and_anthropic():
    openai_usage = SimpleNamespace(
        prompt_tokens_details=SimpleNamespace(cached_tokens=120, cache_write_tokens=30),
        completion_tokens_details=SimpleNamespace(reasoning_tokens=45),
    )
    assert _extract_usage_details(openai_usage) == (120, 30, 45)

    anthropic_usage = SimpleNamespace(
        cache_read_input_tokens=200,
        cache_creation_input_tokens=50,
        reasoning_tokens=10,
    )
    assert _extract_usage_details(anthropic_usage) == (200, 50, 10)


def test_extract_response_cost_hidden_params():
    resp = SimpleNamespace(_hidden_params={"response_cost": 0.001234})
    assert _extract_response_cost(resp) == pytest.approx(0.001234)


def test_cost_per_passing_task():
    assert cost_per_passing_task(0.05, 10) == pytest.approx(0.005)
    assert cost_per_passing_task(0.05, 0) is None


async def test_router_records_provider_true_usage_and_reconciles_spend():
    c = Completion(
        text='{"ok": true}',
        prompt_tokens=100,
        completion_tokens=40,
        latency_ms=12.5,
        provider_model="gpt-4o-mini-2026-01-15",
        cached_input_tokens=60,
        cache_write_tokens=10,
        reasoning_tokens=15,
        response_cost_usd=0.000042,
        provider_service_tier="default",
    )
    router, log, budget = _make_router(StubAdapter(c))
    req = RoutingRequest(
        org_id="org-1",
        run_id="run-cost-1",
        step_id="s1",
        pack="ap_logging",
        step_role="extract",
        task_class="extract",
        data_class="internal",
        messages=[{"role": "user", "content": "invoice 1"}],
        allowed_models=["m-small", "m-large"],
        run_limit_usd=1.0,
        max_tokens=100,
    )
    res = await router.complete(req)
    assert res.cost_usd == pytest.approx(0.000042)
    assert res.cost_source == "provider_response_cost"
    assert res.cached_input_tokens == 60
    assert res.cache_write_tokens == 10
    assert res.reasoning_tokens == 15
    assert res.provider_model == "gpt-4o-mini-2026-01-15"

    ev = [e for e in log.read("org-1", "run-cost-1") if e.type == "model.response"][0].payload
    assert ev["cached_input_tokens"] == 60
    assert ev["cache_write_tokens"] == 10
    assert ev["reasoning_tokens"] == 15
    assert ev["provider_model"] == "gpt-4o-mini-2026-01-15"
    assert ev["region"] == "eu"
    assert ev["service_tier"] == "default"
    assert ev["call_kind"] == "model"
    assert ev["cost_source"] == "provider_response_cost"
    assert ev["catalogue_cost_usd"] == pytest.approx((100 * 0.5 + 40 * 1.5) / 1_000_000)
    assert ev["reserved_usd"] > ev["catalogue_cost_usd"]

    # Also log a grader and an escalation call on the same run
    grade_req = RoutingRequest(
        org_id="org-1",
        run_id="run-cost-1",
        step_id="s2",
        pack="ap_logging",
        step_role="grade",
        task_class="grade",
        data_class="internal",
        messages=[{"role": "user", "content": "grade"}],
        allowed_models=["m-small"],
        run_limit_usd=1.0,
        max_tokens=50,
    )
    await router.complete(grade_req)
    await router.escalate(req, res)

    breakdown = budget.spend_breakdown("run-cost-1")
    assert breakdown["calls"] == 3
    assert breakdown["by_kind"]["model"] == pytest.approx(0.000042)
    assert breakdown["by_kind"]["grader"] == pytest.approx(0.000042)
    assert breakdown["by_kind"]["escalation"] == pytest.approx(0.000042)
    assert breakdown["total_usd"] == pytest.approx(0.000126)
    assert breakdown["tokens"]["cached_input_tokens"] == 180
    assert breakdown["tokens"]["cache_write_tokens"] == 30
    assert breakdown["tokens"]["reasoning_tokens"] == 45
    assert breakdown["by_source"]["provider_response_cost"] == pytest.approx(0.000126)


async def test_router_falls_back_to_catalogue_estimate_without_response_cost():
    c = Completion(text="hi", prompt_tokens=10, completion_tokens=5, latency_ms=1.0, provider_model="openai/gpt-4o-mini")
    router, log, _ = _make_router(StubAdapter(c))
    req = RoutingRequest(
        org_id="org-1",
        run_id="run-cost-2",
        step_id="s1",
        pack="ap_logging",
        step_role="extract",
        task_class="extract",
        data_class="internal",
        messages=[{"role": "user", "content": "hi"}],
        allowed_models=["m-small"],
        run_limit_usd=1.0,
        max_tokens=50,
    )
    res = await router.complete(req)
    assert res.cost_source == "catalogue_estimate"
    assert res.cost_usd == pytest.approx((10 * 0.5 + 5 * 1.5) / 1_000_000)
