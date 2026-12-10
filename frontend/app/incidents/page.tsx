"use client";
import { useEffect, useState } from "react";
import {
  analyzeIncident,
  approveRemediation,
  getIncidents,
  getMachines,
  Health,
  IncidentRecord,
  verifyIncidentRecovery,
} from "../../services/api";

export default function IncidentsPage() {
  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);
  const [machines, setMachines] = useState<Health[]>([]);
  const [selectedMachine, setSelectedMachine] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const [incs, ms] = await Promise.all([getIncidents(), getMachines()]);
      setIncidents(incs.incidents);
      setMachines(ms);
      if (!selectedMachine && ms.length > 0) setSelectedMachine(ms[0].machine_id);
      setError(null);
    } catch (e) {
      setError(String(e));
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRun = async () => {
    if (!selectedMachine) return;
    setBusy(true);
    setMessage(null);
    try {
      const inc = await analyzeIncident(selectedMachine);
      setMessage(`Investigation ${inc.incident_id} completed via ${inc.orchestrator}.`);
      await load();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async (inc: IncidentRecord) => {
    setMessage(null);
    try {
      const res = await approveRemediation(inc.incident_id);
      const sd = res.execution.safety_decision as { execution_mode: string; reason: string };
      setMessage(`Safety Engine (${sd.execution_mode}): ${sd.reason}`);
      await load();
    } catch (e) {
      setError(String(e));
    }
  };

  const handleVerifyRecovery = async (inc: IncidentRecord) => {
    setMessage(null);
    try {
      const res = await verifyIncidentRecovery(inc.incident_id);
      const rc = res.recovery_control as { attribution: string; reason: string };
      setMessage(`Self-Resolution Control (${rc.attribution}): ${rc.reason}`);
      await load();
    } catch (e) {
      setError(String(e));
    }
  };

  return (
    <main className="mx-auto max-w-7xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">LangGraph Multi-Agent Incidents</h1>
          <p className="text-sm text-slate-400">
            6-agent workflow: Monitoring &rarr; Anomaly &rarr; Correlation &rarr; Root Cause &rarr; Remediation &rarr; Commander.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={selectedMachine}
            onChange={(e) => setSelectedMachine(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100"
          >
            {machines.map((m) => (
              <option key={m.machine_id} value={m.machine_id}>
                {m.hostname} ({m.data_source})
              </option>
            ))}
          </select>
          <button
            onClick={handleRun}
            disabled={busy || !selectedMachine}
            className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
          >
            {busy ? "Investigating..." : "Run Investigation"}
          </button>
        </div>
      </div>

      {message && <p className="rounded-lg border border-sky-800 bg-sky-950 p-3 text-sm text-sky-200">{message}</p>}
      {error && <p className="rounded-lg border border-red-800 bg-red-950 p-3 text-sm text-red-300">{error}</p>}

      {incidents.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-sm text-slate-400">
          No investigations run yet. Select a machine above and click &ldquo;Run Investigation&rdquo;.
        </div>
      ) : (
        <div className="space-y-6">
          {incidents.map((inc) => (
            <article key={inc.incident_id} className="rounded-xl border border-slate-800 bg-slate-900 p-5">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-slate-300">
                      {inc.incident_id}
                    </span>
                    <span
                      className={`rounded px-2 py-0.5 ${
                        inc.data_source === "REAL" ? "bg-sky-900 text-sky-200" : "bg-fuchsia-900 text-fuchsia-200"
                      }`}
                    >
                      {inc.data_source}
                    </span>
                    <span className="rounded bg-amber-950 px-2 py-0.5 text-amber-300">
                      {inc.severity} · {inc.status}
                    </span>
                    <span className="text-slate-400">orchestrator: {inc.orchestrator}</span>
                  </div>
                  <h2 className="mt-2 text-lg font-semibold text-white">{inc.primary_cause}</h2>
                  <p className="mt-1 text-sm text-slate-300">{inc.summary}</p>
                  {inc.llm_narrative && (
                    <p className="mt-2 rounded bg-slate-950 p-2.5 text-xs text-sky-200">
                      LLM Summary: {inc.llm_narrative}
                    </p>
                  )}
                </div>

                <div className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs">
                  <p className="font-semibold text-slate-200">
                    Proposed Action: <span className="font-mono text-sky-400">{inc.remediation_plan.recommended_action}</span>
                  </p>
                  <p className="mt-1 text-slate-400">
                    Safety: <strong>{inc.remediation_plan.safety_decision.execution_mode}</strong> (risk{" "}
                    {inc.remediation_plan.risk})
                  </p>
                  <p className="mt-1 text-slate-400">{inc.remediation_plan.safety_decision.reason}</p>
                  <button
                    onClick={() => handleApprove(inc)}
                    className="mt-2 rounded bg-amber-600 px-3 py-1 font-semibold text-white hover:bg-amber-500"
                  >
                    Approve &amp; Test Safety Engine
                  </button>
                  <button
                    onClick={() => handleVerifyRecovery(inc)}
                    className="ml-2 mt-2 rounded border border-sky-700 bg-sky-950 px-3 py-1 font-semibold text-sky-200 hover:bg-sky-900"
                  >
                    Verify Recovery
                  </button>
                </div>
              </div>

              {(inc.grounding_verification || inc.falsification_report || inc.recovery_control) && (
                <div className="mt-3 grid gap-2 md:grid-cols-3 text-xs">
                  {inc.grounding_verification && (
                    <div className="rounded border border-slate-800 bg-slate-950 p-2.5">
                      <p className="font-semibold text-emerald-400">
                        Evidence Grounding: {inc.grounding_verification.grounded ? "VERIFIED" : "UNGROUNDED"}
                      </p>
                      <p className="text-slate-400">
                        {inc.grounding_verification.verified_claims}/{inc.grounding_verification.total_claims} claims verified ·
                        hallucinated rate {(inc.grounding_verification.hallucinated_evidence_rate * 100).toFixed(1)}%
                      </p>
                    </div>
                  )}
                  {inc.falsification_report && (
                    <div className="rounded border border-slate-800 bg-slate-950 p-2.5">
                      <p className="font-semibold text-amber-300">
                        Falsifier: {inc.falsification_report.verdict}
                      </p>
                      <p className="text-slate-400">
                        Entropy {inc.falsification_report.entropy_before_bits} bits ·{" "}
                        {inc.falsification_report.checks_performed?.length ?? 0} info-gain check(s)
                      </p>
                    </div>
                  )}
                  {inc.recovery_control && (
                    <div className="rounded border border-slate-800 bg-slate-950 p-2.5">
                      <p className="font-semibold text-sky-300">
                        Recovery Control: {inc.recovery_control.attribution}
                      </p>
                      <p className="text-slate-400">{inc.recovery_control.reason}</p>
                    </div>
                  )}
                </div>
              )}

              <div className="mt-4 border-t border-slate-800 pt-4">
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Explainable Agent Reasoning Trace
                </h3>
                <div className="grid gap-2 md:grid-cols-2 lg:grid-cols-3">
                  {inc.reasoning_trace.map((step, i) => (
                    <div key={i} className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs">
                      <p className="font-semibold uppercase text-sky-400">
                        {i + 1}. {step.agent}
                      </p>
                      <p className="mt-1 text-slate-200">{step.summary}</p>
                      <ul className="mt-1.5 list-disc pl-4 text-slate-400">
                        {step.evidence.map((ev, j) => (
                          <li key={j}>{ev}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </main>
  );
}
