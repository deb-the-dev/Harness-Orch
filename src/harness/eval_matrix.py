"""Non-circular counterfactual replay matrix for 20 synthetic ap_logging invoices (Step 6).

Every invoice is run through BOTH model tiers (`small` and `strong`). Outputs are saved and then
re-graded by the pack verifier (`_valid_invoice` + optional expected field checks)—never circular
priors—to compare `routed (+ escalation on verifier fail)` against `always-strong`.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from .packs import _valid_invoice
from .router.adapter import Completion, LiteLLMAdapter
from .router.budget import cost_per_passing_task
from .router.models import ModelSpec


@dataclass(frozen=True)
class SyntheticInvoice:
    task_id: str
    category: str                 # "clean" | "messy" | "edge"
    raw_text: str
    expected_vendor: str
    expected_amount: float
    currency: str = "USD"


def generate_synthetic_invoices() -> list[SyntheticInvoice]:
    """Return 20 deterministic synthetic ap_logging invoices (clean + messy + edge cases)."""
    return [
        # Clean (8)
        SyntheticInvoice("inv-01", "clean", "Invoice #1001 | Vendor: Acme Cloud Ltd | Total: $420.00 | Due: Net 30", "Acme Cloud Ltd", 420.0),
        SyntheticInvoice("inv-02", "clean", "INVOICE 1002\nVendor: Northwind Logistics\nAmount Due: $1,250.50 USD", "Northwind Logistics", 1250.5),
        SyntheticInvoice("inv-03", "clean", "Bill from Brightline Design Co. Amount: 890.00 USD. Ref: BL-2026-03.", "Brightline Design Co.", 890.0),
        SyntheticInvoice("inv-04", "clean", "Vendor: Cedar Analytics Inc | Invoice: CA-44 | Total Due: $3,100.00", "Cedar Analytics Inc", 3100.0),
        SyntheticInvoice("inv-05", "clean", "Supplier: Delta Office Supplies\nTotal Amount: $148.75\nTerms: Net 15", "Delta Office Supplies", 148.75),
        SyntheticInvoice("inv-06", "clean", "Invoice #1006\nFrom: Harbor Security Systems\nTotal: $2,400.00 USD", "Harbor Security Systems", 2400.0),
        SyntheticInvoice("inv-07", "clean", "Vendor: Maple Data Labs | Subtotal $600.00 | Tax $0.00 | Total $600.00", "Maple Data Labs", 600.0),
        SyntheticInvoice("inv-08", "clean", "Payable to: Summit Freight LLC. Invoice 8821. Total: $975.25.", "Summit Freight LLC", 975.25),
        # Messy (6)
        SyntheticInvoice("inv-09", "messy", "fwd: inv scan.. VENDOR=Kestrel   BioTech  totl amt: 1 840.20 usd (plz log)", "Kestrel BioTech", 1840.2),
        SyntheticInvoice("inv-10", "messy", "Subject: Q4 bill\nHey team, attached is Helios Hosting LLC for $735.00 (ignore old quote $900.00).", "Helios Hosting LLC", 735.0),
        SyntheticInvoice("inv-11", "messy", "OCR_DUMP: Or1on Printworks -- inv#77 -- subtotal 300.00 -- discount 25.00 -- NET TOTAL 275.00", "Orion Printworks", 275.0),
        SyntheticInvoice("inv-12", "messy", "Memo: Remit to Pioneer IT Services; PO missing; final balance due = $1,520.99 (prev paid $0).", "Pioneer IT Services", 1520.99),
        SyntheticInvoice("inv-13", "messy", "Quarry Media Group || Inv #509 || Line1: $400 + Line2: $215.50 || Grand Total: $615.50", "Quarry Media Group", 615.5),
        SyntheticInvoice("inv-14", "messy", "RE: RE: Invoice from Redwood Telecom Corp. Ignore draft $500. Approved final total is $489.60.", "Redwood Telecom Corp", 489.6),
        # Edge cases (6)
        SyntheticInvoice("inv-15", "edge", "CREDIT MEMO / Invoice #1015 | Vendor: Cobalt SaaS Inc | Adjusted Total: -120.00 USD", "Cobalt SaaS Inc", -120.0),
        SyntheticInvoice("inv-16", "edge", "Vendor: Alpen GmbH | Rechnungsbetrag: EUR 1.450,75 (use numeric decimal 1450.75)", "Alpen GmbH", 1450.75, "EUR"),
        SyntheticInvoice("inv-17", "edge", "Vendor: Sterling Legal LLP | Retainer $5,000.00 | Applied credit $1,200.00 | Balance due: $3,800.00", "Sterling Legal LLP", 3800.0),
        SyntheticInvoice("inv-18", "edge", "Vendor: Horizon Energy plc | Meter read 4421 kWh | Unit 0.18 | Total payable: 795.78", "Horizon Energy plc", 795.78),
        SyntheticInvoice("inv-19", "edge", "Invoice #1019 | Vendor: Atlas & Co. (AP Dept) | Amount: $0.00 (waived trial month)", "Atlas & Co.", 0.0),
        SyntheticInvoice("inv-20", "edge", "Vendor: Meridian Labs | Multi-line: $1,000.00 + $250.00 - $50.00 rebate = $1,200.00 net due.", "Meridian Labs", 1200.0),
    ]


def verify_invoice_output(
    text: str,
    expected_vendor: str | None = None,
    expected_amount: float | None = None,
    amount_tol: float = 0.01,
) -> tuple[bool, str]:
    """Non-circular verifier: checks the recorded JSON output directly against ap_logging's schema and ground truth."""
    cleaned = text.strip()
    if not _valid_invoice(cleaned):
        return False, "schema_invalid"
    parsed = json.loads(cleaned)
    if expected_amount is not None:
        try:
            got_amt = float(parsed["amount"])
        except (TypeError, ValueError):
            return False, "amount_not_numeric"
        if abs(got_amt - expected_amount) > amount_tol:
            return False, f"amount_mismatch:{got_amt}!={expected_amount}"
    if expected_vendor is not None:
        got_v = str(parsed["vendor"]).strip().lower()
        exp_v = expected_vendor.strip().lower()
        exp_token = exp_v.split()[0] if exp_v else ""
        if exp_v not in got_v and got_v not in exp_v and (exp_token and exp_token not in got_v):
            return False, f"vendor_mismatch:{parsed['vendor']}"
    return True, "pass"


@dataclass
class RecordedAttempt:
    model_id: str
    provider_model: str
    text: str
    prompt_tokens: int
    completion_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    reasoning_tokens: int
    latency_ms: float
    cost_usd: float
    cost_source: str
    verifier_ok: bool
    verifier_reason: str


@dataclass
class MatrixRow:
    task_id: str
    category: str
    expected_vendor: str
    expected_amount: float
    attempts: dict[str, RecordedAttempt] = field(default_factory=dict)


def _prompt_messages(inv: SyntheticInvoice) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "Extract the invoice into strict JSON only with keys "
                '{"vendor": string, "amount": number}. No markdown fences, no commentary.'
            ),
        },
        {"role": "user", "content": inv.raw_text},
    ]


async def record_counterfactual_matrix(
    invoices: list[SyntheticInvoice],
    models: list[ModelSpec],
    adapter: LiteLLMAdapter | Any | None = None,
    verifier: Callable[[str, str, float], tuple[bool, str]] | None = None,
    max_tokens: int = 1024,
    progress: bool = False,
) -> dict[str, Any]:
    """Run every invoice through every model tier and save a recorded counterfactual matrix."""
    import sys

    adp = adapter or LiteLLMAdapter()
    verify_fn = verifier or (lambda txt, v, a: verify_invoice_output(txt, expected_vendor=v, expected_amount=a))
    rows: list[dict[str, Any]] = []
    total = len(invoices)
    for idx, inv in enumerate(invoices, start=1):
        row = MatrixRow(inv.task_id, inv.category, inv.expected_vendor, inv.expected_amount)
        msgs = _prompt_messages(inv)
        for spec in models:
            c: Completion = await adp.complete(spec, msgs, max_tokens=max_tokens)
            cat_cost = spec.cost(c.prompt_tokens, c.completion_tokens)
            if c.response_cost_usd is not None:
                cost_usd = float(c.response_cost_usd)
                cost_source = "provider_response_cost"
            else:
                cost_usd = cat_cost
                cost_source = "catalogue_estimate"
            ok, reason = verify_fn(c.text, inv.expected_vendor, inv.expected_amount)
            if progress:
                print(
                    f"[{idx}/{total}] {inv.task_id} · {spec.id}: {'PASS' if ok else 'FAIL'} "
                    f"({reason}) · {c.completion_tokens} out ({c.reasoning_tokens} reasoning) · ${cost_usd:.6f}",
                    file=sys.stderr,
                    flush=True,
                )
            row.attempts[spec.id] = RecordedAttempt(
                model_id=spec.id,
                provider_model=c.provider_model,
                text=c.text,
                prompt_tokens=c.prompt_tokens,
                completion_tokens=c.completion_tokens,
                cached_input_tokens=c.cached_input_tokens,
                cache_write_tokens=c.cache_write_tokens,
                reasoning_tokens=c.reasoning_tokens,
                latency_ms=round(c.latency_ms, 2),
                cost_usd=cost_usd,
                cost_source=cost_source,
                verifier_ok=ok,
                verifier_reason=reason,
            )
        rows.append({
            "task_id": row.task_id,
            "category": row.category,
            "expected_vendor": row.expected_vendor,
            "expected_amount": row.expected_amount,
            "attempts": {k: asdict(v) for k, v in row.attempts.items()},
        })
    return {
        "schema_version": 1,
        "pack": "ap_logging",
        "models": [m.id for m in models],
        "n": len(rows),
        "rows": rows,
    }


def replay_counterfactual_matrix(
    matrix: dict[str, Any],
    routed_model_id: str,
    baseline_model_id: str,
    escalate_on_fail: bool = True,
) -> dict[str, Any]:
    """Replay recorded outputs non-circularly: compare routed (+ escalation) vs always-baseline."""
    rows = matrix.get("rows", [])
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "exploratory": True,
            "uncertainty_badge": "exploratory (n=0)",
            "routed_pass_rate": 0.0,
            "baseline_pass_rate": 0.0,
            "pass_rate_delta": 0.0,
            "routed_total_cost_usd": 0.0,
            "baseline_total_cost_usd": 0.0,
            "cost_saved_pct": 0.0,
            "routed_cost_per_passing_task_usd": None,
            "baseline_cost_per_passing_task_usd": None,
            "escalation_count": 0,
            "escalation_rate": 0.0,
            "tasks": [],
        }

    routed_passes = 0
    baseline_passes = 0
    routed_cost = 0.0
    baseline_cost = 0.0
    escalations = 0
    task_results: list[dict[str, Any]] = []

    for row in rows:
        attempts = row.get("attempts", {})
        small = attempts[routed_model_id]
        strong = attempts[baseline_model_id]

        # Re-verify recorded text directly (never trust stored flags blindly if text exists)
        s_ok, s_reason = verify_invoice_output(small["text"], row.get("expected_vendor"), row.get("expected_amount"))
        b_ok, b_reason = verify_invoice_output(strong["text"], row.get("expected_vendor"), row.get("expected_amount"))

        used_cost = float(small["cost_usd"])
        final_ok = s_ok
        escalated = False
        if not s_ok and escalate_on_fail:
            escalated = True
            escalations += 1
            used_cost += float(strong["cost_usd"])
            final_ok = b_ok

        base_cost = float(strong["cost_usd"])
        routed_cost += used_cost
        baseline_cost += base_cost
        if final_ok:
            routed_passes += 1
        if b_ok:
            baseline_passes += 1

        task_results.append({
            "task_id": row["task_id"],
            "category": row.get("category"),
            "small_ok": s_ok,
            "small_reason": s_reason,
            "strong_ok": b_ok,
            "strong_reason": b_reason,
            "escalated": escalated,
            "routed_ok": final_ok,
            "routed_cost_usd": round(used_cost, 8),
            "baseline_cost_usd": round(base_cost, 8),
        })

    routed_rate = routed_passes / n
    baseline_rate = baseline_passes / n
    saved_pct = (baseline_cost - routed_cost) / baseline_cost if baseline_cost > 0 else 0.0
    exploratory = n < 100

    return {
        "n": n,
        "routed_model_id": routed_model_id,
        "baseline_model_id": baseline_model_id,
        "escalate_on_fail": escalate_on_fail,
        "exploratory": exploratory,
        "uncertainty_badge": (
            f"exploratory (n={n}) — not yet statistically powered for <=1% quality claim"
            if exploratory
            else f"powered sample (n={n})"
        ),
        "routed_passes": routed_passes,
        "baseline_passes": baseline_passes,
        "routed_pass_rate": round(routed_rate, 4),
        "baseline_pass_rate": round(baseline_rate, 4),
        "pass_rate_delta": round(routed_rate - baseline_rate, 4),
        "routed_total_cost_usd": round(routed_cost, 8),
        "baseline_total_cost_usd": round(baseline_cost, 8),
        "cost_saved_pct": round(saved_pct, 4),
        "routed_cost_per_passing_task_usd": (
            round(v, 8) if (v := cost_per_passing_task(routed_cost, routed_passes)) is not None else None
        ),
        "baseline_cost_per_passing_task_usd": (
            round(v, 8) if (v := cost_per_passing_task(baseline_cost, baseline_passes)) is not None else None
        ),
        "escalation_count": escalations,
        "escalation_rate": round(escalations / n, 4),
        "tasks": task_results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Record and replay a 20-task ap_logging counterfactual matrix.")
    parser.add_argument("--out", default="data/ap_logging_matrix.json", help="Path to write/read the matrix JSON.")
    parser.add_argument("--replay-only", action="store_true", help="Replay an existing matrix JSON without calling providers.")
    parser.add_argument("--small-model", default="gemini/gemini-3.5-flash-lite", help="LiteLLM id for the small tier.")
    parser.add_argument("--strong-model", default="gemini/gemini-4-neon", help="LiteLLM id for the strong tier.")
    parser.add_argument("--small-in", type=float, default=0.10, help="Small tier $/1M input tokens.")
    parser.add_argument("--small-out", type=float, default=0.40, help="Small tier $/1M output tokens.")
    parser.add_argument("--strong-in", type=float, default=1.25, help="Strong tier $/1M input tokens.")
    parser.add_argument("--strong-out", type=float, default=10.00, help="Strong tier $/1M output tokens.")
    parser.add_argument("--max-tokens", type=int, default=1024, help="Max output tokens (must allow reasoning tokens for thinking models).")
    args = parser.parse_args()

    out_path = Path(args.out)
    if args.replay_only:
        matrix = json.loads(out_path.read_text())
    else:
        invoices = generate_synthetic_invoices()
        models = [
            ModelSpec("m-small", args.small_model, "us", args.small_in, args.small_out),
            ModelSpec("m-large", args.strong_model, "us", args.strong_in, args.strong_out),
        ]
        matrix = asyncio.run(record_counterfactual_matrix(invoices, models, max_tokens=args.max_tokens, progress=True))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(matrix, indent=2))

    report = replay_counterfactual_matrix(matrix, routed_model_id="m-small", baseline_model_id="m-large", escalate_on_fail=True)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
