import json

import pytest

from harness.eval_matrix import (
    generate_synthetic_invoices,
    record_counterfactual_matrix,
    replay_counterfactual_matrix,
    verify_invoice_output,
)
from harness.router.adapter import Completion
from harness.router.models import ModelSpec


class FakeMatrixAdapter:
    """Stub adapter: m-small fails on edge cases; m-large passes all 20."""

    def __init__(self, invoices):
        self.by_text = {inv.raw_text: inv for inv in invoices}

    async def complete(self, spec: ModelSpec, messages: list[dict], max_tokens: int = 200) -> Completion:
        inv = self.by_text[messages[1]["content"]]
        if spec.id == "m-small" and inv.category == "edge":
            text = "not valid json"
        else:
            text = json.dumps({"vendor": inv.expected_vendor, "amount": inv.expected_amount})
        cost = 0.00005 if spec.id == "m-small" else 0.0005
        return Completion(
            text=text,
            prompt_tokens=100,
            completion_tokens=30,
            latency_ms=10.0,
            provider_model=spec.litellm_model,
            response_cost_usd=cost,
        )


def test_twenty_synthetic_invoices_cover_all_categories():
    invoices = generate_synthetic_invoices()
    assert len(invoices) == 20
    assert len({i.task_id for i in invoices}) == 20
    cats = {i.category for i in invoices}
    assert cats == {"clean", "messy", "edge"}


def test_verify_invoice_output_non_circular():
    assert verify_invoice_output('{"vendor":"Acme Cloud Ltd","amount":420.0}', "Acme Cloud Ltd", 420.0) == (True, "pass")
    ok, reason = verify_invoice_output("invalid", "Acme", 420.0)
    assert not ok and reason == "schema_invalid"
    ok, reason = verify_invoice_output('{"vendor":"Acme","amount":999.0}', "Acme", 420.0)
    assert not ok and reason.startswith("amount_mismatch")
    ok, reason = verify_invoice_output('{"vendor":"Wrong Co","amount":420.0}', "Acme", 420.0)
    assert not ok and reason.startswith("vendor_mismatch")


async def test_record_and_replay_counterfactual_matrix():
    invoices = generate_synthetic_invoices()
    models = [
        ModelSpec("m-small", "gemini/gemini-2.0-flash", "us", 0.10, 0.40),
        ModelSpec("m-large", "gemini/gemini-2.5-pro", "us", 1.25, 10.0),
    ]
    matrix = await record_counterfactual_matrix(invoices, models, adapter=FakeMatrixAdapter(invoices))
    assert matrix["n"] == 20
    assert matrix["models"] == ["m-small", "m-large"]

    # With escalation on verifier failure: all 20 pass, 6 edge cases escalate and pay BOTH small + strong
    rep = replay_counterfactual_matrix(matrix, "m-small", "m-large", escalate_on_fail=True)
    assert rep["n"] == 20
    assert rep["exploratory"] is True
    assert "exploratory (n=20)" in rep["uncertainty_badge"]
    assert rep["escalation_count"] == 6
    assert rep["routed_passes"] == 20
    assert rep["baseline_passes"] == 20
    assert rep["pass_rate_delta"] == 0.0
    expected_routed = 20 * 0.00005 + 6 * 0.0005
    expected_base = 20 * 0.0005
    assert rep["routed_total_cost_usd"] == pytest.approx(expected_routed)
    assert rep["baseline_total_cost_usd"] == pytest.approx(expected_base)
    assert rep["routed_cost_per_passing_task_usd"] == pytest.approx(expected_routed / 20)
    assert rep["baseline_cost_per_passing_task_usd"] == pytest.approx(expected_base / 20)
    assert rep["cost_saved_pct"] == pytest.approx((expected_base - expected_routed) / expected_base, abs=1e-4)

    # Without escalation: 6 edge cases fail on small
    no_esc = replay_counterfactual_matrix(matrix, "m-small", "m-large", escalate_on_fail=False)
    assert no_esc["routed_passes"] == 14
    assert no_esc["pass_rate_delta"] == pytest.approx(-0.3)
