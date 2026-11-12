"""Self-contained Visual Trace, Routing Path & Control-Plane Dashboard (PRD P8)."""

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Harness-Orch · Visual Agent & Routing Inspector</title>
  <style>
    :root {
      --bg: #0b1020; --panel: #131a2e; --panel-2: #19223c; --border: #273356;
      --text: #e6ecf8; --muted: #93a3c7; --accent: #5b8cff; --green: #2dd4bf;
      --amber: #fbbf24; --red: #f87171; --purple: #a78bfa;
    }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); line-height: 1.45; }
    header { padding: 16px 24px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; background: var(--panel); }
    header h1 { margin: 0; font-size: 18px; font-weight: 600; }
    .badge { display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 600; background: var(--panel-2); border: 1px solid var(--border); color: var(--muted); }
    .badge.ok { color: var(--green); border-color: rgba(45,212,191,.35); }
    .badge.wait { color: var(--amber); border-color: rgba(251,191,36,.35); }
    .badge.fail { color: var(--red); border-color: rgba(248,113,113,.35); }
    .container { display: grid; grid-template-columns: 340px 1fr; gap: 18px; padding: 20px 24px; max-width: 1480px; margin: 0 auto; }
    .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 16px; }
    .card h2 { margin: 0 0 12px 0; font-size: 14px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }
    label { display: block; font-size: 12px; color: var(--muted); margin: 10px 0 4px; }
    select, input, button { width: 100%; padding: 9px 11px; border-radius: 7px; border: 1px solid var(--border); background: var(--panel-2); color: var(--text); font-size: 13px; }
    button { cursor: pointer; font-weight: 600; background: var(--accent); border-color: var(--accent); color: #fff; margin-top: 12px; }
    button.secondary { background: var(--panel-2); border-color: var(--border); color: var(--text); }
    button.approve { background: #0f766e; border-color: #14b8a6; }
    button.reject { background: #991b1b; border-color: #ef4444; }
    .btn-row { display: flex; gap: 8px; }
    .kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 16px; }
    .kpi { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; }
    .kpi .label { font-size: 11px; color: var(--muted); text-transform: uppercase; }
    .kpi .val { font-size: 20px; font-weight: 700; margin-top: 4px; }
    .step { background: var(--panel-2); border: 1px solid var(--border); border-left: 4px solid var(--accent); border-radius: 8px; padding: 12px 14px; margin-bottom: 12px; }
    .step.tool { border-left-color: var(--purple); }
    .step.approval { border-left-color: var(--amber); }
    .step-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
    .step-title { font-weight: 600; font-size: 14px; }
    .pill { font-size: 11px; padding: 2px 8px; border-radius: 6px; background: rgba(91,140,255,.15); color: #93c5fd; margin-left: 6px; }
    .pill.policy { background: rgba(45,212,191,.15); color: var(--green); }
    .pill.warn { background: rgba(251,191,36,.15); color: var(--amber); }
    .pill.block { background: rgba(248,113,113,.15); color: var(--red); }
    pre { margin: 6px 0 0; padding: 10px; background: #090d1a; border-radius: 6px; font-size: 12px; overflow-x: auto; color: #cbd5e1; white-space: pre-wrap; word-break: break-word; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
    th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border); }
    th { color: var(--muted); font-weight: 600; }
  </style>
</head>
<body>
  <header>
    <h1>Harness-Orch · Visual Agent Trace &amp; Routing Inspector</h1>
    <div>
      <span id="orgBadge" class="badge">org-enterprise-bank</span>
      <span id="runStateBadge" class="badge">ready</span>
    </div>
  </header>

  <div class="container">
    <div>
      <div class="card">
        <h2>1. Load Bank Demo &amp; Run Agent</h2>
        <button class="secondary" onclick="initBankDemo()">Reload 10-Table Bank Demo</button>

        <label for="agentSelect">Long-Horizon Agent Pack</label>
        <select id="agentSelect" onchange="syncScenarioOptions()">
          <option value="bank_customer_service">Customer Service Agent (bank_customer_service)</option>
          <option value="bank_financial_planner">Financial Planner &amp; Attestation (bank_financial_planner)</option>
        </select>

        <label for="scenarioSelect">Synthetic Bank Case</label>
        <select id="scenarioSelect">
          <option value='{"customer_id":"CUST-1001","dispute_id":"DSP-7001","refund_id":"REF-8001"}'>CUST-1001 · Duplicate Charge ($680, Clean KYC)</option>
          <option value='{"customer_id":"CUST-1002","dispute_id":"DSP-7002","refund_id":"REF-8002"}'>CUST-1002 · High-Value Fraud ($14,200, Alert 0.87)</option>
          <option value='{"customer_id":"CUST-1003","dispute_id":"DSP-7003","refund_id":"REF-8003"}'>CUST-1003 · AML Flagged Wire ($9,800, AML Block)</option>
        </select>

        <label for="budgetInput">Run Budget Cap (USD)</label>
        <input id="budgetInput" type="number" step="0.1" value="1.0" />

        <button onclick="runAgent()">Execute Agent Run</button>
      </div>

      <div class="card" id="approvalCard" style="display:none; border-color: var(--amber);">
        <h2>Human Approval Gate (PRD H6)</h2>
        <p style="font-size:13px;color:var(--muted);margin-top:0;">Outbound communication paused at <strong>approval_wait</strong>. Approve or reject to resume:</p>
        <pre id="approvalPayload"></pre>
        <div class="btn-row">
          <button class="approve" onclick="decideApproval(true)">Approve &amp; Resume</button>
          <button class="reject" onclick="decideApproval(false)">Reject</button>
        </div>
      </div>

      <div class="card">
        <h2>2. Replay &amp; Cost Savings Gate</h2>
        <p style="font-size:12px;color:var(--muted);margin-top:0;">Compare logged runs against the <code>m-large</code> best-single-model baseline.</p>
        <button class="secondary" onclick="runReplay()">Run Deterministic Replay</button>
        <pre id="replayOut">Click "Run Deterministic Replay" after executing runs.</pre>
      </div>
    </div>

    <div>
      <div class="kpis">
        <div class="kpi"><div class="label">Run State</div><div class="val" id="kpiState">—</div></div>
        <div class="kpi"><div class="label">Total Spend</div><div class="val" id="kpiSpend">$0.000000</div></div>
        <div class="kpi"><div class="label">Steps Executed</div><div class="val" id="kpiSteps">0</div></div>
        <div class="kpi"><div class="label">Log Integrity</div><div class="val" id="kpiIntegrity">—</div></div>
      </div>

      <div class="card">
        <h2>Final Agent Output</h2>
        <pre id="finalOutput">Select an agent and click "Execute Agent Run" to inspect the full path.</pre>
      </div>

      <div class="card">
        <h2>Step-by-Step Execution, Policy &amp; Model Routing Path</h2>
        <div id="timeline"></div>
      </div>
    </div>
  </div>

  <script>
    const ORG_ID = "org-enterprise-bank";
    let currentRunId = null;
    let pendingApprovalId = null;

    async function initBankDemo() {
      const r = await fetch("/v1/fde/deployments/bank-demo", { method: "POST" });
      const data = await r.json();
      document.getElementById("orgBadge").textContent = `${data.org_id} (${data.tables} tables · ${data.task_logs} logs)`;
    }

    async function runAgent() {
      await initBankDemo();
      const pack = document.getElementById("agentSelect").value;
      const input = JSON.parse(document.getElementById("scenarioSelect").value);
      const budget_usd = parseFloat(document.getElementById("budgetInput").value || "1.0");
      const r = await fetch("/v1/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ org_id: ORG_ID, pack, input, budget_usd, auto_execute: true })
      });
      const run = await r.json();
      await renderRun(run);
    }

    async function decideApproval(approved) {
      if (!currentRunId || !pendingApprovalId) return;
      const r = await fetch(`/v1/runs/${currentRunId}/approvals/${pendingApprovalId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ org_id: ORG_ID, approved, approver: "visual-reviewer", auto_resume: true })
      });
      const run = await r.json();
      await renderRun(run);
    }

    async function renderRun(run) {
      currentRunId = run.run_id;
      const stateBadge = document.getElementById("runStateBadge");
      stateBadge.textContent = run.state;
      stateBadge.className = "badge " + (run.state === "succeeded" ? "ok" : run.state === "approval_wait" ? "wait" : "fail");
      document.getElementById("kpiState").textContent = run.state;
      document.getElementById("kpiSpend").textContent = `$${Number(run.spent_usd || 0).toFixed(6)}`;
      document.getElementById("finalOutput").textContent = JSON.stringify(run.result || { pending_approval: run.pending_approval }, null, 2);

      const appCard = document.getElementById("approvalCard");
      if (run.state === "approval_wait" && run.pending_approval) {
        pendingApprovalId = run.pending_approval.approval_id;
        appCard.style.display = "block";
        document.getElementById("approvalPayload").textContent = JSON.stringify(run.pending_approval, null, 2);
      } else {
        pendingApprovalId = null;
        appCard.style.display = "none";
      }

      const evResp = await fetch(`/v1/runs/${run.run_id}/events?org_id=${ORG_ID}`);
      const evData = await evResp.json();
      document.getElementById("kpiIntegrity").textContent = evData.integrity_ok ? "SHA-256 OK" : "CORRUPTED";
      renderTimeline(evData.events || []);
    }

    function renderTimeline(events) {
      const byStep = {};
      for (const e of events) {
        const sid = e.step_id || "run-lifecycle";
        if (!byStep[sid]) byStep[sid] = [];
        byStep[sid].push(e);
      }
      const stepKeys = Object.keys(byStep).filter(k => k.startsWith("step-"));
      document.getElementById("kpiSteps").textContent = String(stepKeys.length);

      const container = document.getElementById("timeline");
      container.innerHTML = "";
      for (const sid of stepKeys) {
        const evs = byStep[sid];
        const started = evs.find(x => x.type === "step.started");
        const completed = evs.find(x => x.type === "step.completed");
        const routing = evs.find(x => x.type === "routing.decision" && !x.payload.shadow);
        const shadow = evs.find(x => x.type === "routing.decision" && x.payload.shadow);
        const policies = evs.filter(x => x.type === "policy.decision");
        const mems = evs.filter(x => x.type === "memory.access");
        const resp = evs.find(x => x.type === "model.response");
        const toolRes = evs.find(x => x.type === "tool.result");
        const appReq = evs.find(x => x.type === "approval.requested");

        const action = started ? started.payload.action : {};
        const isModel = action.kind === "model";
        const div = document.createElement("div");
        div.className = "step " + (appReq ? "approval" : isModel ? "model" : "tool");

        let badges = policies.map(p => {
          const v = p.payload.verdict;
          const cls = v === "allow" ? "policy" : v === "block" ? "block" : "warn";
          return `<span class="pill ${cls}">${p.payload.hook}: ${v}</span>`;
        }).join("");
        if (routing && routing.payload.chosen) {
          badges += `<span class="pill">model: ${routing.payload.chosen} (tier ${routing.payload.tier})</span>`;
        }
        if (shadow && shadow.payload.chosen) {
          badges += `<span class="pill warn">shadow baseline: ${shadow.payload.chosen}</span>`;
        }

        let details = "";
        if (routing && routing.payload.candidates) {
          const rows = routing.payload.candidates.map(c =>
            `<tr><td>${c.model}${c.model === routing.payload.chosen ? " ★" : ""}</td><td>${c.score ?? "—"}</td><td>${c.source ?? "—"}</td><td>${c.filtered_by ? c.filtered_by.join(",") : "allowed"}</td><td>${c.outcome ?? "—"}</td></tr>`
          ).join("");
          details += `<table><thead><tr><th>Candidate</th><th>Score</th><th>Evidence</th><th>Tier 1 Filter</th><th>Outcome</th></tr></thead><tbody>${rows}</tbody></table>`;
        }
        if (mems.length) {
          const citations = mems.flatMap(m => (m.payload.items || []).map(i => `${i.citation} (trust=${i.trust})`));
          details += `<pre>Context Retrieved: ${JSON.stringify(citations, null, 2)}</pre>`;
        }
        if (resp) {
          details += `<pre>Model Output ($${Number(resp.payload.cost_usd || 0).toFixed(6)}): ${resp.payload.text}</pre>`;
        } else if (toolRes) {
          details += `<pre>Tool Output: ${JSON.stringify(toolRes.payload, null, 2)}</pre>`;
        } else if (completed) {
          details += `<pre>Step Result: ${JSON.stringify(completed.payload, null, 2)}</pre>`;
        }

        div.innerHTML = `<div class="step-head"><div class="step-title">${sid} · ${isModel ? `Model (${action.step_role})` : `Tool (${action.tool})`}</div><div>${badges}</div></div>${details}`;
        container.appendChild(div);
      }
    }

    async function runReplay() {
      const r = await fetch("/v1/replay", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ org_id: ORG_ID, baseline_model_id: "m-large" })
      });
      const data = await r.json();
      document.getElementById("replayOut").textContent = JSON.stringify({
        total_runs: data.total_runs,
        total_steps: data.total_steps,
        replay_fidelity: data.replay_fidelity,
        cost_saved_pct: `${(data.cost_saved_pct * 100).toFixed(2)}%`,
        score_delta_vs_baseline: data.score_delta_vs_baseline,
        passes_promotion_gate: data.passes_promotion_gate
      }, null, 2);
    }

    function syncScenarioOptions() {}
    initBankDemo();
  </script>
</body>
</html>
"""
