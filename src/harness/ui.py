"""Self-contained Approver Workbench, Provider-True Spend & Audit Timeline Dashboard (Step 5)."""

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Harness-Orch · Approver Workbench &amp; Audit Timeline</title>
  <style>
    :root {
      --bg: #0b1020; --panel: #131a2e; --panel-2: #19223c; --border: #273356;
      --text: #e6ecf8; --muted: #93a3c7; --accent: #5b8cff; --green: #2dd4bf;
      --amber: #fbbf24; --red: #f87171; --purple: #a78bfa;
    }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); line-height: 1.45; }
    header { padding: 14px 24px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; background: var(--panel); gap: 12px; flex-wrap: wrap; }
    header h1 { margin: 0; font-size: 17px; font-weight: 600; }
    .badge { display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 600; background: var(--panel-2); border: 1px solid var(--border); color: var(--muted); }
    .badge.ok { color: var(--green); border-color: rgba(45,212,191,.35); }
    .badge.wait { color: var(--amber); border-color: rgba(251,191,36,.35); }
    .badge.fail { color: var(--red); border-color: rgba(248,113,113,.35); }
    .container { display: grid; grid-template-columns: 360px 1fr; gap: 18px; padding: 18px 24px; max-width: 1520px; margin: 0 auto; }
    @media (max-width: 980px) { .container { grid-template-columns: 1fr; } }
    .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 15px; margin-bottom: 14px; }
    .card h2 { margin: 0 0 10px 0; font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); display: flex; justify-content: space-between; align-items: center; }
    label { display: block; font-size: 12px; color: var(--muted); margin: 8px 0 3px; }
    select, input, textarea, button { width: 100%; padding: 8px 10px; border-radius: 7px; border: 1px solid var(--border); background: var(--panel-2); color: var(--text); font-size: 13px; }
    button { cursor: pointer; font-weight: 600; background: var(--accent); border-color: var(--accent); color: #fff; margin-top: 10px; }
    button.secondary { background: var(--panel-2); border-color: var(--border); color: var(--text); }
    button.approve { background: #0f766e; border-color: #14b8a6; }
    button.reject { background: #991b1b; border-color: #ef4444; }
    button.inline { width: auto; margin-top: 0; padding: 5px 10px; font-size: 12px; }
    .btn-row { display: flex; gap: 8px; }
    .kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 14px; }
    .kpi { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 11px 13px; }
    .kpi .label { font-size: 11px; color: var(--muted); text-transform: uppercase; }
    .kpi .val { font-size: 18px; font-weight: 700; margin-top: 3px; }
    .kpi .sub { font-size: 11px; color: var(--muted); margin-top: 2px; }
    .notice { margin-top: 8px; padding: 8px 10px; border-radius: 7px; font-size: 12px; border: 1px solid var(--border); background: var(--panel-2); }
    .notice.err { border-color: rgba(248,113,113,.5); color: var(--red); background: rgba(248,113,113,.08); }
    .notice.ok { border-color: rgba(45,212,191,.5); color: var(--green); background: rgba(45,212,191,.08); }
    .run-item { padding: 8px 10px; border: 1px solid var(--border); border-radius: 7px; background: var(--panel-2); margin-bottom: 6px; cursor: pointer; font-size: 12px; }
    .run-item.active { border-color: var(--accent); }
    .run-item-top { display: flex; justify-content: space-between; align-items: center; gap: 6px; font-weight: 600; }
    .run-item-meta { color: var(--muted); font-size: 11px; margin-top: 3px; }
    .ev { background: var(--panel-2); border: 1px solid var(--border); border-left: 4px solid var(--accent); border-radius: 8px; padding: 11px 13px; margin-bottom: 10px; }
    .ev.policy { border-left-color: var(--green); }
    .ev.policy-block { border-left-color: var(--red); }
    .ev.routing { border-left-color: var(--accent); }
    .ev.model { border-left-color: #38bdf8; }
    .ev.tool { border-left-color: var(--purple); }
    .ev.approval { border-left-color: var(--amber); }
    .ev.fail { border-left-color: var(--red); }
    .ev-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
    .ev-title { font-weight: 600; font-size: 13px; }
    .pill { font-size: 11px; padding: 2px 7px; border-radius: 6px; background: rgba(91,140,255,.15); color: #93c5fd; margin-left: 4px; display: inline-block; }
    .pill.policy { background: rgba(45,212,191,.15); color: var(--green); }
    .pill.warn { background: rgba(251,191,36,.15); color: var(--amber); }
    .pill.block { background: rgba(248,113,113,.15); color: var(--red); }
    .pill.purple { background: rgba(167,139,250,.15); color: var(--purple); }
    .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    .meta-box { background: #090d1a; border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; font-size: 12px; }
    .meta-label { color: var(--muted); font-size: 11px; text-transform: uppercase; margin-bottom: 3px; }
    pre { margin: 6px 0 0; padding: 9px; background: #090d1a; border-radius: 6px; font-size: 12px; overflow-x: auto; color: #cbd5e1; white-space: pre-wrap; word-break: break-word; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 6px; }
    th, td { text-align: left; padding: 5px 7px; border-bottom: 1px solid var(--border); }
    th { color: var(--muted); font-weight: 600; }
    .muted { color: var(--muted); font-size: 12px; }
    code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11.5px; }
    .bar-row { margin: 8px 0; }
    .bar-label { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 3px; }
    .bar-track { height: 12px; background: #090d1a; border: 1px solid var(--border); border-radius: 999px; overflow: hidden; }
    .bar-fill { height: 100%; border-radius: 999px; }
    .bar-fill.strong { background: #64748b; }
    .bar-fill.routed { background: var(--green); }
    button.scenario { text-align: left; font-weight: 500; background: var(--panel-2); border-color: var(--border); color: var(--text); margin-top: 6px; font-size: 12.5px; }
    button.scenario:hover { border-color: var(--accent); }
  </style>
</head>
<body>
  <header>
    <h1>Harness-Orch · Approver Workbench &amp; Audit Timeline</h1>
    <div>
      <span id="healthBadge" class="badge">checking…</span>
      <span id="runStateBadge" class="badge">no run</span>
    </div>
  </header>

  <div class="container">
    <!-- Left Sidebar -->
    <div>
      <div class="card">
        <h2>Bearer Tokens (Local Session)</h2>
        <label for="operatorToken">Operator Token (<code>submit / read / cancel</code>)</label>
        <input id="operatorToken" type="password" placeholder="HARNESS_OPERATOR_TOKEN" onchange="saveTokens()" />
        <label for="approverToken">Approver Token (<code>approve / reject</code>)</label>
        <input id="approverToken" type="password" placeholder="HARNESS_APPROVER_TOKEN" onchange="saveTokens()" />
        <button class="secondary" onclick="loadRuns()">Connect &amp; Refresh Runs</button>
        <div id="authStatus" class="notice" style="display:none;"></div>
      </div>

      <div class="card">
        <h2>Demo Scenarios (1-Click Portal Run)</h2>
        <div class="muted" style="margin-bottom:4px;">Uses your <code>operator</code> token → <code>POST /v1/runs</code></div>
        <button class="scenario" onclick="runScenario('clean')">1. Clean Invoice (<code>inv-01</code> · cheap tier)</button>
        <button class="scenario" onclick="runScenario('messy')">2. Messy / OCR Invoice (<code>inv-11</code> · escalation)</button>
        <button class="scenario" onclick="runScenario('approval')">3. Outbound Draft (pauses in <code>approval_wait</code>)</button>
        <button class="scenario" onclick="runScenario('broken')">4. Broken Input (honest <code>failed</code> state)</button>
        <div id="scenarioStatus" class="notice" style="display:none;"></div>
      </div>

      <div class="card">
        <h2>Runs Queue <span id="approvalCountBadge" class="badge wait">0 waiting</span></h2>
        <div class="btn-row" style="margin-bottom:8px;">
          <button class="secondary inline" onclick="setRunFilter('all')">All</button>
          <button class="secondary inline" onclick="setRunFilter('approval_wait')">Approval Wait</button>
          <button class="secondary inline" onclick="setRunFilter('failed')">Failed</button>
        </div>
        <div id="runsList" class="muted">Enter a bearer token and click "Connect &amp; Refresh Runs".</div>
      </div>

      <div class="card">
        <h2>Inspect Run ID</h2>
        <input id="manualRunId" type="text" placeholder="Paste run_id…" />
        <button class="secondary" onclick="loadRun(document.getElementById('manualRunId').value.trim())">Load Run &amp; Audit Log</button>
      </div>

      <div class="card">
        <h2>Replay &amp; Cost Gate</h2>
        <label for="baselineModel">Baseline Single Model</label>
        <input id="baselineModel" type="text" value="m-large" />
        <button class="secondary" onclick="runReplay()">Run Deterministic Replay</button>
        <div id="replayBadge" style="margin-top:8px;"></div>
        <pre id="replayOut">Click "Run Deterministic Replay" to compare routed vs single-model baseline.</pre>
      </div>
    </div>

    <!-- Main Area -->
    <div>
      <div class="kpis">
        <div class="kpi"><div class="label">Run State</div><div class="val" id="kpiState">—</div><div class="sub" id="kpiStartedBy">started_by: —</div></div>
        <div class="kpi"><div class="label">Reconciled Spend</div><div class="val" id="kpiSpend">$0.000000</div><div class="sub" id="kpiSpendMeta">0 calls</div></div>
        <div class="kpi"><div class="label">Events Logged</div><div class="val" id="kpiEvents">0</div><div class="sub" id="kpiSteps">0 steps</div></div>
        <div class="kpi"><div class="label">Log Integrity</div><div class="val" id="kpiIntegrity">—</div><div class="sub" id="kpiPolicyVer">policy: —</div></div>
      </div>

      <!-- Approver Workbench Card -->
      <div class="card" id="approvalCard" style="display:none; border-color: var(--amber);">
        <h2>Approver Workbench · Human Approval Gate <span class="badge wait">APPROVAL_WAIT</span></h2>
        <div class="grid-2" style="margin-bottom:10px;">
          <div class="meta-box">
            <div class="meta-label">Cited Policy / Skill Version</div>
            <div id="appPolicyVersion"><code>—</code></div>
          </div>
          <div class="meta-box">
            <div class="meta-label">Verifier Verdict</div>
            <div id="appVerifierVerdict">—</div>
          </div>
          <div class="meta-box">
            <div class="meta-label">Spend So Far</div>
            <div id="appSpendSoFar">$0.000000</div>
          </div>
          <div class="meta-box">
            <div class="meta-label">Started By (Separation of Duties)</div>
            <div id="appStartedBy">—</div>
          </div>
        </div>
        <div class="meta-label">Drafted External Message / Tool Action</div>
        <pre id="appDraft">—</pre>
        <label for="approvalActorRole">Send Decision Using Token</label>
        <select id="approvalActorRole">
          <option value="approver">Approver Token (expected: 200 OK if approver != started_by)</option>
          <option value="operator">Operator Token (demo: expect 403 Forbidden)</option>
        </select>
        <div class="btn-row">
          <button class="approve" onclick="decideApproval(true)">Approve &amp; Resume</button>
          <button class="reject" onclick="decideApproval(false)">Reject (No Send)</button>
        </div>
        <div id="approvalResult" class="notice" style="display:none;"></div>
      </div>

      <!-- Provider-True Spend Breakdown -->
      <div class="card" id="spendCard" style="display:none;">
        <h2>Provider-True Spend &amp; Token Breakdown</h2>
        <div id="spendSummary" class="muted"></div>
      </div>

      <!-- Recorded n=20 Counterfactual Matrix -->
      <div class="card" id="matrixCard">
        <h2>
          <span>Recorded Counterfactual Matrix (<code>ap_logging</code>)</span>
          <button class="secondary inline" onclick="loadEvalMatrix()">Load Matrix</button>
        </h2>
        <div id="matrixBadge" style="margin-bottom:8px;"></div>
        <div id="matrixBody" class="muted">Connect with a bearer token (or click "Load Matrix") to display recorded <code>data/ap_logging_matrix.json</code> results.</div>
      </div>

      <!-- Audit Timeline -->
      <div class="card">
        <h2>
          <span>Audit Timeline</span>
          <span class="btn-row">
            <button class="secondary inline" onclick="setTimelineMode('chrono')">Chronological</button>
            <button class="secondary inline" onclick="setTimelineMode('step')">Grouped by Step</button>
            <button class="secondary inline" id="cancelBtn" style="display:none; border-color:var(--red); color:var(--red);" onclick="cancelCurrentRun()">Cancel Run</button>
          </span>
        </h2>
        <div id="timeline" class="muted">Select a run to inspect its policy hashes, routing decisions, provider model/version, tokens, actual USD spend, and tool executions.</div>
      </div>
    </div>
  </div>

  <script>
    let allRuns = [];
    let runFilter = "all";
    let timelineMode = "chrono";
    let currentRun = null;
    let currentEvents = [];
    let pendingApprovalId = null;

    function esc(v) {
      return String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }

    function shortHash(h) {
      return h ? String(h).slice(0, 12) : "—";
    }

    function usd(n) {
      return "$" + Number(n || 0).toFixed(6);
    }

    function loadSavedTokens() {
      document.getElementById("operatorToken").value = sessionStorage.getItem("harness_operator_token") || "";
      document.getElementById("approverToken").value = sessionStorage.getItem("harness_approver_token") || "";
    }

    function saveTokens() {
      sessionStorage.setItem("harness_operator_token", document.getElementById("operatorToken").value.trim());
      sessionStorage.setItem("harness_approver_token", document.getElementById("approverToken").value.trim());
    }

    function getToken(role) {
      if (role === "approver") return document.getElementById("approverToken").value.trim();
      if (role === "operator") return document.getElementById("operatorToken").value.trim();
      return document.getElementById("operatorToken").value.trim() || document.getElementById("approverToken").value.trim();
    }

    function showNotice(id, msg, kind) {
      const el = document.getElementById(id);
      el.style.display = "block";
      el.className = "notice " + (kind || "");
      el.textContent = msg;
    }

    async function apiFetch(url, options = {}, role = "any") {
      const token = getToken(role);
      const headers = Object.assign({}, options.headers || {});
      if (token) headers["Authorization"] = "Bearer " + token;
      const resp = await fetch(url, Object.assign({}, options, { headers }));
      const text = await resp.text();
      let data = {};
      try { data = text ? JSON.parse(text) : {}; } catch { data = { detail: text }; }
      return { ok: resp.ok, status: resp.status, data };
    }

    async function checkHealth() {
      try {
        const r = await fetch("/healthz");
        const d = await r.json();
        const b = document.getElementById("healthBadge");
        b.textContent = d.status === "ok" ? "server ok" : "degraded";
        b.className = "badge " + (d.status === "ok" ? "ok" : "fail");
      } catch {
        const b = document.getElementById("healthBadge");
        b.textContent = "offline";
        b.className = "badge fail";
      }
    }

    function setRunFilter(f) {
      runFilter = f;
      renderRunsList();
    }

    function setTimelineMode(m) {
      timelineMode = m;
      renderTimeline();
    }

    async function loadRuns() {
      const res = await apiFetch("/v1/runs");
      if (!res.ok) {
        showNotice("authStatus", `HTTP ${res.status}: ${res.data.detail || "Authentication required"}`, "err");
        return;
      }
      showNotice("authStatus", `Connected to org: ${res.data.org_id} (${(res.data.runs || []).length} runs)`, "ok");
      allRuns = res.data.runs || [];
      const waiting = allRuns.filter(r => r.state === "approval_wait").length;
      document.getElementById("approvalCountBadge").textContent = `${waiting} waiting`;
      renderRunsList();
      if (!currentRun && allRuns.length > 0) {
        await loadRun(allRuns[0].run_id);
      }
      loadEvalMatrix();
    }

    const DEMO_SCENARIOS = {
      clean: {
        pack: "ap_logging",
        budget_usd: 0.25,
        input: { raw: "Invoice #1001 | Vendor: Acme Cloud Ltd | Total: $420.00 | Due: Net 30", to: "billing@acme.example" },
      },
      messy: {
        pack: "ap_logging",
        budget_usd: 0.50,
        input: { raw: "OCR_DUMP: Or1on Printworks -- inv#77 -- subtotal 300.00 -- discount 25.00 -- NET TOTAL 275.00", to: "ap@orion.example" },
      },
      approval: {
        pack: "ap_logging",
        budget_usd: 0.50,
        input: { raw: "Invoice #1002 | Vendor: Northwind Logistics | Amount Due: $1,250.50 USD", to: "vendor@northwind.example", notify: true },
      },
      broken: {
        pack: "ap_logging",
        budget_usd: 0.05,
        input: { raw: "" },
      },
    };

    async function runScenario(kind) {
      const cfg = DEMO_SCENARIOS[kind];
      if (!cfg) return;
      showNotice("scenarioStatus", `Submitting "${kind}" scenario…`, "");
      const res = await apiFetch(
        "/v1/runs",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pack: cfg.pack, input: cfg.input, budget_usd: cfg.budget_usd, auto_execute: true }),
        },
        "operator"
      );
      if (!res.ok) {
        showNotice("scenarioStatus", `HTTP ${res.status}: ${res.data.detail || "Run failed"}`, "err");
        return;
      }
      showNotice("scenarioStatus", `Created ${res.data.run_id.slice(0, 14)} → ${res.data.state}`, "ok");
      await loadRun(res.data.run_id);
      await loadRuns();
    }

    async function loadEvalMatrix() {
      const badgeBox = document.getElementById("matrixBadge");
      const body = document.getElementById("matrixBody");
      const res = await apiFetch("/v1/eval-matrix");
      if (!res.ok) {
        badgeBox.innerHTML = "";
        body.innerHTML = `<span class="muted">HTTP ${res.status}: ${esc(res.data.detail || "Matrix unavailable")}</span>`;
        return;
      }
      const r = res.data.report || {};
      const h = res.data.reasoning_highlight;
      const maxCost = Math.max(Number(r.baseline_total_cost_usd || 0), Number(r.routed_total_cost_usd || 0), 1e-9);
      const basePct = Math.round((Number(r.baseline_total_cost_usd || 0) / maxCost) * 100);
      const routedPct = Math.round((Number(r.routed_total_cost_usd || 0) / maxCost) * 100);
      const saved = (Number(r.cost_saved_pct || 0) * 100).toFixed(2);
      const badgeCls = r.exploratory ? "wait" : "ok";
      badgeBox.innerHTML = `<span class="badge ${badgeCls}">${esc(r.uncertainty_badge || ("n=" + r.n))}</span>`;

      let html = `
        <div class="bar-row">
          <div class="bar-label"><span>Always-strong (<code>${esc(r.baseline_model_id)}</code>)</span><span><strong>${usd(r.baseline_total_cost_usd)}</strong> · ${esc(r.baseline_passes)}/${esc(r.n)} passed</span></div>
          <div class="bar-track"><div class="bar-fill strong" style="width:${basePct}%"></div></div>
        </div>
        <div class="bar-row">
          <div class="bar-label"><span>Routed + escalation (<code>${esc(r.routed_model_id)}</code>)</span><span><strong>${usd(r.routed_total_cost_usd)}</strong> · ${esc(r.routed_passes)}/${esc(r.n)} passed · <strong>−${saved}%</strong></span></div>
          <div class="bar-track"><div class="bar-fill routed" style="width:${routedPct}%"></div></div>
        </div>
        <div class="muted" style="margin-top:8px;">
          Cost/passing task: routed <strong>${r.routed_cost_per_passing_task_usd != null ? usd(r.routed_cost_per_passing_task_usd) : "—"}</strong>
          vs baseline <strong>${r.baseline_cost_per_passing_task_usd != null ? usd(r.baseline_cost_per_passing_task_usd) : "—"}</strong>
          · Pass-rate delta: <strong>${(Number(r.pass_rate_delta || 0) * 100).toFixed(1)}%</strong>
          · Escalations: <strong>${esc(r.escalation_count)}/${esc(r.n)}</strong>
        </div>
      `;
      if (h) {
        html += `<div class="meta-box" style="margin-top:10px;">
          <div class="meta-label">Reasoning-Token Insight (${esc(h.task_id)})</div>
          <div class="muted">
            <code>${esc(h.routed.model)}</code>: ${esc(h.routed.completion_tokens)} out (${esc(h.routed.reasoning_tokens)} reasoning) · <strong>${usd(h.routed.cost_usd)}</strong><br/>
            <code>${esc(h.baseline.model)}</code>: ${esc(h.baseline.completion_tokens)} out (${esc(h.baseline.reasoning_tokens)} reasoning) · <strong>${usd(h.baseline.cost_usd)}</strong>
          </div>
        </div>`;
      }
      body.innerHTML = html;
    }

    function renderRunsList() {
      const box = document.getElementById("runsList");
      const filtered = allRuns.filter(r => runFilter === "all" || r.state === runFilter);
      if (!filtered.length) {
        box.innerHTML = `<div class="muted">No runs match filter "${esc(runFilter)}".</div>`;
        return;
      }
      box.innerHTML = filtered.map(r => {
        const cls = r.state === "succeeded" ? "ok" : r.state === "approval_wait" ? "wait" : "fail";
        const active = currentRun && currentRun.run_id === r.run_id ? "active" : "";
        return `<div class="run-item ${active}" onclick="loadRun('${esc(r.run_id)}')">
          <div class="run-item-top"><code>${esc(r.run_id.slice(0, 18))}</code><span class="badge ${cls}">${esc(r.state)}</span></div>
          <div class="run-item-meta">${usd(r.spent_usd)} · started_by: ${esc(r.started_by || "—")}</div>
        </div>`;
      }).join("");
    }

    async function loadRun(runId) {
      if (!runId) return;
      document.getElementById("manualRunId").value = runId;
      const [runRes, evRes] = await Promise.all([
        apiFetch(`/v1/runs/${encodeURIComponent(runId)}`),
        apiFetch(`/v1/runs/${encodeURIComponent(runId)}/events`),
      ]);
      if (!runRes.ok) {
        showNotice("authStatus", `Load run HTTP ${runRes.status}: ${runRes.data.detail || "error"}`, "err");
        return;
      }
      currentRun = runRes.data;
      currentEvents = evRes.ok ? (evRes.data.events || []) : [];
      renderRunHeader(evRes.ok ? evRes.data : { integrity_ok: false });
      renderApprovalCard();
      renderSpendBreakdown();
      renderTimeline();
      renderRunsList();
    }

    function latestPolicyVersion(events) {
      const pols = events.filter(e => e.type === "policy.decision" && e.payload && e.payload.policy_version);
      return pols.length ? pols[pols.length - 1].payload.policy_version : null;
    }

    function latestVerifierVerdict(events) {
      const grads = events.filter(e => e.type === "step.completed" && e.payload && e.payload.ok !== undefined);
      if (!grads.length) return "not evaluated yet";
      const last = grads[grads.length - 1].payload;
      return last.ok ? "PASS" : `FAIL${last.reason ? " (" + last.reason + ")" : ""}`;
    }

    function renderRunHeader(evData) {
      const stateBadge = document.getElementById("runStateBadge");
      stateBadge.textContent = currentRun.state || "unknown";
      stateBadge.className = "badge " + (currentRun.state === "succeeded" ? "ok" : currentRun.state === "approval_wait" ? "wait" : "fail");
      document.getElementById("kpiState").textContent = currentRun.state || "—";
      document.getElementById("kpiStartedBy").textContent = `started_by: ${currentRun.started_by || "—"}`;
      document.getElementById("kpiSpend").textContent = usd(currentRun.spent_usd);
      const sb = currentRun.spend_breakdown || {};
      document.getElementById("kpiSpendMeta").textContent = `${sb.calls || 0} calls · ${sb.tokens ? sb.tokens.prompt_tokens + sb.tokens.completion_tokens : 0} tok`;
      document.getElementById("kpiEvents").textContent = String(currentEvents.length);
      const stepSet = new Set(currentEvents.map(e => e.step_id).filter(Boolean));
      document.getElementById("kpiSteps").textContent = `${stepSet.size} steps`;
      document.getElementById("kpiIntegrity").textContent = evData.integrity_ok ? "SHA-256 OK" : "CORRUPTED";
      const pv = latestPolicyVersion(currentEvents);
      document.getElementById("kpiPolicyVer").textContent = `policy: ${pv ? shortHash(pv) : "—"}`;
      document.getElementById("cancelBtn").style.display = (currentRun.state === "running" || currentRun.state === "approval_wait") ? "inline-block" : "none";
    }

    function renderApprovalCard() {
      const card = document.getElementById("approvalCard");
      const resBox = document.getElementById("approvalResult");
      resBox.style.display = "none";
      if (currentRun && currentRun.state === "approval_wait" && currentRun.pending_approval) {
        const pa = currentRun.pending_approval;
        pendingApprovalId = pa.approval_id;
        card.style.display = "block";
        const pv = latestPolicyVersion(currentEvents);
        document.getElementById("appPolicyVersion").innerHTML = `<code>${esc(pv || "unknown")}</code>`;
        const verdict = latestVerifierVerdict(currentEvents);
        document.getElementById("appVerifierVerdict").textContent = verdict;
        const sb = currentRun.spend_breakdown || {};
        const bk = sb.by_kind || {};
        document.getElementById("appSpendSoFar").textContent = `${usd(currentRun.spent_usd)} (model ${usd(bk.model)} · grader ${usd(bk.grader)} · esc ${usd(bk.escalation)})`;
        document.getElementById("appStartedBy").textContent = currentRun.started_by || "—";
        const draft = pa.args || pa.draft || pa;
        document.getElementById("appDraft").textContent = JSON.stringify(draft, null, 2);
      } else {
        pendingApprovalId = null;
        card.style.display = "none";
      }
    }

    function renderSpendBreakdown() {
      const card = document.getElementById("spendCard");
      const sb = currentRun && currentRun.spend_breakdown;
      if (!sb || !sb.calls) {
        card.style.display = "none";
        return;
      }
      card.style.display = "block";
      const t = sb.tokens || {};
      const bk = sb.by_kind || {};
      const srcRows = Object.entries(sb.by_source || {}).map(([k, v]) => `<code>${esc(k)}</code>: ${usd(v)}`).join(" · ");
      document.getElementById("spendSummary").innerHTML = `
        <table>
          <thead><tr><th>Total Reconciled</th><th>Catalogue Est.</th><th>Reserved Peak</th><th>Model / Grader / Esc / Retry</th><th>Tokens (prompt / cached / write / out / reasoning)</th></tr></thead>
          <tbody><tr>
            <td><strong>${usd(sb.total_usd)}</strong></td>
            <td>${usd(sb.catalogue_total_usd)}</td>
            <td>${usd(sb.reserved_total_usd)}</td>
            <td>${usd(bk.model)} / ${usd(bk.grader)} / ${usd(bk.escalation)} / ${usd(bk.retry)}</td>
            <td>${t.prompt_tokens || 0} / ${t.cached_input_tokens || 0} / ${t.cache_write_tokens || 0} / ${t.completion_tokens || 0} / ${t.reasoning_tokens || 0}</td>
          </tr></tbody>
        </table>
        <div class="muted" style="margin-top:6px;">Cost source: ${srcRows || "—"}</div>
      `;
    }

    async function decideApproval(approved) {
      if (!currentRun || !pendingApprovalId) return;
      const role = document.getElementById("approvalActorRole").value;
      const res = await apiFetch(
        `/v1/runs/${encodeURIComponent(currentRun.run_id)}/approvals/${encodeURIComponent(pendingApprovalId)}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ approved, auto_resume: true }),
        },
        role
      );
      if (!res.ok) {
        showNotice("approvalResult", `HTTP ${res.status} (${role}): ${res.data.detail || "denied"}`, "err");
        return;
      }
      showNotice("approvalResult", `Decision recorded (${approved ? "APPROVED" : "REJECTED"}). New state: ${res.data.state}`, "ok");
      await loadRun(currentRun.run_id);
      await loadRuns();
    }

    async function cancelCurrentRun() {
      if (!currentRun) return;
      const res = await apiFetch(`/v1/runs/${encodeURIComponent(currentRun.run_id)}/cancel`, { method: "POST" }, "operator");
      if (!res.ok) {
        showNotice("authStatus", `Cancel HTTP ${res.status}: ${res.data.detail || "error"}`, "err");
        return;
      }
      await loadRun(currentRun.run_id);
      await loadRuns();
    }

    function renderEventCard(e) {
      const p = e.payload || {};
      let cls = "ev";
      let badges = `<span class="pill">seq ${e.seq}</span>`;
      if (e.payload_hash) badges += `<span class="pill">${esc(shortHash(e.payload_hash))}</span>`;
      let body = "";

      if (e.type === "policy.decision") {
        const v = p.verdict || "unknown";
        cls += v === "block" ? " policy-block" : " policy";
        badges += `<span class="pill ${v === "allow" ? "policy" : v === "block" ? "block" : "warn"}">${esc(p.hook)}: ${esc(v)}</span>`;
        if (p.policy_version) badges += `<span class="pill">policy ${esc(shortHash(p.policy_version))}</span>`;
        body = `<div class="muted">Reasons: ${esc((p.reasons || []).join(", ") || "none")}</div>`;
      } else if (e.type === "routing.decision") {
        cls += " routing";
        if (p.shadow) badges += `<span class="pill warn">shadow</span>`;
        if (p.chosen) badges += `<span class="pill">chosen: ${esc(p.chosen)} (tier ${esc(p.tier)})</span>`;
        if (p.escalated_from) badges += `<span class="pill warn">escalated</span>`;
        if (p.fallback_from) badges += `<span class="pill warn">fallback from ${esc(p.fallback_from)}</span>`;
        if (p.error) badges += `<span class="pill block">${esc(p.error)}</span>`;
        if (p.candidates && p.candidates.length) {
          const rows = p.candidates.map(c =>
            `<tr><td>${esc(c.model)}${c.model === p.chosen ? " ★" : ""}</td><td>${esc(c.score ?? "—")}</td><td>${esc(c.source ?? "—")}</td><td>${esc(c.filtered_by ? c.filtered_by.join(", ") : "allowed")}</td><td>${esc(c.outcome ?? "—")}</td></tr>`
          ).join("");
          body = `<table><thead><tr><th>Candidate</th><th>Score</th><th>Evidence</th><th>Policy / Filter</th><th>Outcome</th></tr></thead><tbody>${rows}</tbody></table>`;
        }
      } else if (e.type === "model.response") {
        cls += " model";
        badges += `<span class="pill">${esc(p.call_kind || "model")}</span>`;
        badges += `<span class="pill policy">${usd(p.cost_usd)} (${esc(p.cost_source || "catalogue")})</span>`;
        body = `<div class="muted">Provider: <code>${esc(p.provider_model || p.model)}</code> (ver: <code>${esc(p.model_version || "—")}</code>, region: <code>${esc(p.region || "—")}</code>, tier: <code>${esc(p.service_tier || "—")}</code>, ${esc(p.latency_ms)} ms)</div>
          <div class="muted">Tokens: prompt ${p.prompt_tokens || 0} (cached ${p.cached_input_tokens || 0}, write ${p.cache_write_tokens || 0}) · completion ${p.completion_tokens || 0} (reasoning ${p.reasoning_tokens || 0}) · reserved ${usd(p.reserved_usd)} · cat ${usd(p.catalogue_cost_usd)}</div>
          <pre>${esc(p.text || "")}</pre>`;
      } else if (e.type === "tool.executing" || e.type === "tool.result") {
        cls += " tool";
        if (p.tool) badges += `<span class="pill purple">${esc(p.tool)}</span>`;
        if (p.idempotency_key) badges += `<span class="pill">idem: ${esc(shortHash(p.idempotency_key))}</span>`;
        body = `<pre>${esc(JSON.stringify(p, null, 2))}</pre>`;
      } else if (e.type === "approval.requested" || e.type === "approval.decided") {
        cls += " approval";
        body = `<pre>${esc(JSON.stringify(p, null, 2))}</pre>`;
      } else if (e.type === "run.failed" || e.type === "run.cancelled" || e.type === "model.attempt_failed") {
        cls += " fail";
        body = `<pre>${esc(JSON.stringify(p, null, 2))}</pre>`;
      } else {
        body = `<pre>${esc(JSON.stringify(p, null, 2))}</pre>`;
      }

      const stepTag = e.step_id ? ` · ${esc(e.step_id)}` : "";
      return `<div class="${cls}"><div class="ev-head"><div class="ev-title">${esc(e.type)}${stepTag}</div><div>${badges}</div></div>${body}</div>`;
    }

    function renderTimeline() {
      const container = document.getElementById("timeline");
      if (!currentEvents.length) {
        container.innerHTML = `<div class="muted">No events recorded for this run.</div>`;
        return;
      }
      if (timelineMode === "chrono") {
        container.innerHTML = currentEvents.map(renderEventCard).join("");
        return;
      }
      const byStep = {};
      for (const e of currentEvents) {
        const sid = e.step_id || "run-lifecycle";
        if (!byStep[sid]) byStep[sid] = [];
        byStep[sid].push(e);
      }
      container.innerHTML = Object.entries(byStep).map(([sid, evs]) =>
        `<div class="card" style="background:rgba(25,34,60,.45);"><h2>${esc(sid)} (${evs.length} events)</h2>${evs.map(renderEventCard).join("")}</div>`
      ).join("");
    }

    async function runReplay() {
      const baseline_model_id = document.getElementById("baselineModel").value.trim() || "m-large";
      const res = await apiFetch("/v1/replay", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ baseline_model_id }),
      });
      if (!res.ok) {
        document.getElementById("replayOut").textContent = `HTTP ${res.status}: ${res.data.detail || "Replay failed"}`;
        return;
      }
      const d = res.data;
      const badgeBox = document.getElementById("replayBadge");
      if ((d.total_runs || 0) < 100) {
        badgeBox.innerHTML = `<span class="badge wait">EXPLORATORY (n=${esc(d.total_runs)}) — not yet powered for ±1% quality claim</span>`;
      } else {
        badgeBox.innerHTML = `<span class="badge ok">Powered Sample (n=${esc(d.total_runs)})</span>`;
      }
      document.getElementById("replayOut").textContent = JSON.stringify({
        total_runs: d.total_runs,
        total_steps: d.total_steps,
        replay_fidelity: d.replay_fidelity,
        cost_saved_pct: `${((d.cost_saved_pct || 0) * 100).toFixed(2)}%`,
        score_delta_vs_baseline: d.score_delta_vs_baseline,
        max_quality_drop: d.max_quality_drop,
        passes_promotion_gate: d.passes_promotion_gate,
      }, null, 2);
    }

    loadSavedTokens();
    checkHealth();
  </script>
</body>
</html>
"""
