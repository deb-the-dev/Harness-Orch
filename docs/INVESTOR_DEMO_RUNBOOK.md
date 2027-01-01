# Investor Demo Runbook (Step 7 — Freeze & Rehearse)

Run **all commands from inside `Harness-Orch/`** (prompt shows `Harness-Orch %`).

---

## 0. Recorded Baseline Snapshot (`n=20`, Real Gemini Calls)

Saved at `data/ap_logging_matrix.json` (never cleared by `reset_demo.py`):

| Metric | Always-`strong` (`gemini-4-neon`) | Routed (`gemini-3.5-flash-lite` + escalation) | Delta |
| --- | --- | --- | --- |
| **Pass rate** | 19/20 (95.0%) | 19/20 (95.0%) | 0.0% |
| **Total spend** | \$0.152547 | \$0.017015 | −88.85% |
| **Cost / passing task** | \$0.008029 | \$0.000896 | −88.85% |
| **Escalations** | — | 1/20 (5.0%, `inv-11` OCR typo) | — |

> **Honest claim guard:** `exploratory (n=20) — not yet statistically powered for <=1% quality claim`.

---

## 1. Reset SQLite & Export Ephemeral Tokens

```bash
.venv/bin/python scripts/reset_demo.py

export GEMINI_API_KEY="your-key-here"
export HARNESS_SMALL_MODEL="gemini/gemini-3.5-flash-lite"
export HARNESS_LARGE_MODEL="gemini/gemini-4-neon"
export HARNESS_ORG_ID="org-demo"
export HARNESS_OPERATOR_ID="op-alice"
export HARNESS_APPROVER_ID="ap-bob"
export HARNESS_OPERATOR_TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export HARNESS_APPROVER_TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export HARNESS_DB_PATH="data/harness.db"
export HARNESS_OPA_URL="http://127.0.0.1:8181"
```

Verify tokens are set without printing values in screen share:

```bash
test -n "$HARNESS_OPERATOR_TOKEN" && test -n "$HARNESS_APPROVER_TOKEN" && echo "tokens ready"
```

---

## 2. Start OPA (Terminal 1)

Use the explicit policy data file so fail-closed `policy_data_missing` works as expected:

```bash
.venv/bin/python -c '
import json
from pathlib import Path
from harness.packs import InvoiceLoggingPack
from harness.policy import build_policy_data
p = InvoiceLoggingPack()
Path("data/policy_data.json").write_text(json.dumps(build_policy_data({p.name: p.policy_entry()}), indent=2))
'
.tools/opa/opa run --server --addr 127.0.0.1:8181 policies/hooks.rego data/policy_data.json
```

---

## 3. Start Control Plane + UI (Terminal 2)

```bash
.venv/bin/uvicorn harness.server:create_app --factory --host 127.0.0.1 --port 8000
```

Health check (public endpoint):

```bash
curl -s http://127.0.0.1:8000/healthz
```

Open **`http://127.0.0.1:8000`** in your browser and paste your `operator` and `approver` tokens into the **Bearer Tokens (Local Session)** sidebar (stored only in `sessionStorage`).

---

## 4. The 9-Step Live Demo Script (Portal-First, ~6 Minutes)

Run the entire demo from **`http://127.0.0.1:8000`** — zero `curl` required during screen share:

1. **Happy path + routing transparency:** Click **1. Clean Invoice (`inv-01` · cheap tier)** in **Demo Scenarios**. Show `m-small` selected in the Audit Timeline with the logged reason and cost.
2. **Automatic escalation on verifier failure:** Click **2. Messy / OCR Invoice (`inv-11` · escalation)**. Show `m-small` failing verification and tier-3 escalation firing with **both calls' spend** recorded.
3. **Fail-closed policy (optional quick CLI check):** Query OPA without `data/policy_data.json` (or ungranted tool call); show explicit `block` with `policy_data_missing` / `tool_not_granted`.
4. **Human approval gate:** Click **3. Outbound Draft (pauses in `approval_wait`)**. In the **Approver Workbench**, point out: drafted message, `policy_version` SHA-256 hash, verifier verdict, spend so far, and `started_by`.
5. **Separation of duties + rejection:** Select **Operator Token** in the approval card and click **Approve & Resume** → **HTTP 403 denied**. Switch to **Approver Token** and click **Reject** → zero external email sent.
6. **Mid-flight cancellation safety:** Click **Cancel Run** on an active/waiting run; show no subsequent tool side effect executes.
7. **Honest failure reporting:** Click **4. Broken Input (honest `failed` state)**; confirm final state badge is **`failed`** (never green `succeeded`).
8. **Audit & cost truth:** Switch the **Audit Timeline** to **Chronological**; highlight `policy.decision` hash, `provider_model`/`model_version`, prompt/cached/reasoning tokens, `cost_source: provider_response_cost`, and **`SHA-256 OK`**.
9. **Exploratory routing comparison (built into the portal):** Scroll to **Recorded Counterfactual Matrix (`ap_logging`)** (auto-loaded from `data/ap_logging_matrix.json`). Point to the visual cost bars (`$0.152547` vs `$0.017015`, **−88.85%**, **19/20 vs 19/20**), the **`exploratory (n=20)`** badge, and the `inv-01` reasoning-token insight (`0` vs `910` reasoning tokens).

---

## 5. Pre-Call Verification Checklist

- [ ] Run `.venv/bin/python -m pytest -q` (expect `105 passed, 31 skipped`).
- [ ] Run `.venv/bin/python scripts/reset_demo.py` cleanly before sharing your screen.
- [ ] Confirm `data/ap_logging_matrix.json` exists and replays with `--replay-only`.
- [ ] Never show API keys or bearer tokens in full on screen share.
