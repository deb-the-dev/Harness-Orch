"""Spend accounting. Spend is rebuilt from the log; a call is reserved before it is made (reserve, call, reconcile)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..events import EventLog


def cost_per_passing_task(total_spend_usd: float, passing_tasks: int) -> float | None:
    """Core metric: total (model + grader + escalation + retry) spend / verifier-passing tasks."""
    if passing_tasks <= 0:
        return None
    return total_spend_usd / passing_tasks


class BudgetExceeded(Exception):
    pass


@dataclass
class Reservation:
    run_id: str
    est_usd: float
    released: bool = False


class BudgetLedger:
    def __init__(self, log: EventLog, org_id: str):
        self.log, self.org_id = log, org_id
        self._reserved: dict[str, float] = {}

    def spent(self, run_id: str) -> float:
        return sum(e.payload.get("cost_usd", 0.0) for e in self.log.read(self.org_id, run_id) if e.type == "model.response")

    def spend_breakdown(self, run_id: str) -> dict[str, Any]:
        """Provider-true spend breakdown across call kinds, token classes, and reconciliation sources."""
        by_kind = {"model": 0.0, "grader": 0.0, "escalation": 0.0, "retry": 0.0}
        by_source: dict[str, float] = {}
        total_usd = 0.0
        catalogue_total_usd = 0.0
        reserved_total_usd = 0.0
        prompt_tokens = 0
        cached_input_tokens = 0
        cache_write_tokens = 0
        completion_tokens = 0
        reasoning_tokens = 0
        calls = 0

        for e in self.log.read(self.org_id, run_id):
            if e.type != "model.response":
                continue
            p = e.payload
            cost = float(p.get("cost_usd", 0.0) or 0.0)
            cat_cost = float(p.get("catalogue_cost_usd", cost) or 0.0)
            res_cost = float(p.get("reserved_usd", 0.0) or 0.0)
            kind = str(p.get("call_kind", "model"))
            src = str(p.get("cost_source", "catalogue_estimate"))
            total_usd += cost
            catalogue_total_usd += cat_cost
            reserved_total_usd += res_cost
            by_kind[kind] = by_kind.get(kind, 0.0) + cost
            by_source[src] = by_source.get(src, 0.0) + cost
            prompt_tokens += int(p.get("prompt_tokens", 0) or 0)
            cached_input_tokens += int(p.get("cached_input_tokens", 0) or 0)
            cache_write_tokens += int(p.get("cache_write_tokens", 0) or 0)
            completion_tokens += int(p.get("completion_tokens", 0) or 0)
            reasoning_tokens += int(p.get("reasoning_tokens", 0) or 0)
            calls += 1

        return {
            "calls": calls,
            "total_usd": round(total_usd, 8),
            "catalogue_total_usd": round(catalogue_total_usd, 8),
            "reserved_total_usd": round(reserved_total_usd, 8),
            "reconciled_delta_usd": round(total_usd - catalogue_total_usd, 8),
            "by_kind": {k: round(v, 8) for k, v in by_kind.items()},
            "by_source": {k: round(v, 8) for k, v in by_source.items()},
            "tokens": {
                "prompt_tokens": prompt_tokens,
                "cached_input_tokens": cached_input_tokens,
                "cache_write_tokens": cache_write_tokens,
                "completion_tokens": completion_tokens,
                "reasoning_tokens": reasoning_tokens,
            },
        }

    def committed_plus_reserved(self, run_id: str) -> float:
        return self.spent(run_id) + self._reserved.get(run_id, 0.0)

    def reserve(self, run_id: str, est_usd: float, limit_usd: float) -> Reservation:
        if self.committed_plus_reserved(run_id) + est_usd > limit_usd:
            raise BudgetExceeded(f"run {run_id}: {self.committed_plus_reserved(run_id):.6f} + {est_usd:.6f} exceeds {limit_usd:.6f}")
        self._reserved[run_id] = self._reserved.get(run_id, 0.0) + est_usd
        return Reservation(run_id, est_usd)

    def release(self, r: Reservation) -> None:
        if not r.released:
            r.released = True
            self._reserved[r.run_id] = max(0.0, self._reserved.get(r.run_id, 0.0) - r.est_usd)
