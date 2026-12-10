"use client";
import { useEffect, useState } from "react";
import {
  getAuditLogs,
  getSimulatorCalibration,
  getSimulatorCutPoint,
  getSimulatorStatus,
  injectSimulatorFault,
  remediateSimulator,
  resetSimulator,
  SimulatorStatus,
  startSimulator,
  stepSimulator,
  stopSimulator,
} from "../../services/api";

export default function SimulatorPage() {
  const [sim, setSim] = useState<SimulatorStatus | null>(null);
  const [cutPoint, setCutPoint] = useState<Record<string, unknown> | null>(null);
  const [calibration, setCalibration] = useState<Record<string, unknown> | null>(null);
  const [audit, setAudit] = useState<{ ts: string; actor: string; action: string; detail: Record<string, unknown> }[]>([]);
  const [targetNode, setTargetNode] = useState("sim-db-01");
  const [faultType, setFaultType] = useState("cascading_db_slowdown");
  const [actionId, setActionId] = useState("restart_noncritical_service");
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const [s, a, cp, cal] = await Promise.all([
        getSimulatorStatus(),
        getAuditLogs(),
        getSimulatorCutPoint(),
        getSimulatorCalibration(),
      ]);
      setSim(s);
      setAudit(a.logs);
      setCutPoint(cp);
      setCalibration(cal);
      setError(null);
    } catch (e) {
      setError(String(e));
    }
  };

  useEffect(() => {
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, []);

  const run = async (fn: () => Promise<unknown>, msg: string) => {
    try {
      await fn();
      setBanner(msg);
      await load();
    } catch (e) {
      setError(String(e));
    }
  };

  const handleRemediate = async () => {
    try {
      const res = await remediateSimulator(targetNode, actionId, true);
      const sd = res.safety_decision as { execution_mode: string; reason: string };
      setBanner(`Executed=${String(res.executed)} | ${sd.execution_mode}: ${sd.reason}`);
      await load();
    } catch (e) {
      setError(String(e));
    }
  };

  return (
    <main className="mx-auto max-w-7xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Data-Center Simulator &amp; Safety Engine</h1>
          <p className="text-sm text-slate-400">
            All virtual nodes carry <span className="font-semibold text-fuchsia-300">data_source = SIMULATED</span> and never mix with real hosts.
          </p>
        </div>
        <div className="flex flex-wrap gap-2 text-xs">
          <button
            onClick={() => run(() => stepSimulator(20), "Stepped 20 ticks (baseline warmup complete).")}
            className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 hover:bg-slate-700"
          >
            Warmup +20 Ticks
          </button>
          <button
            onClick={() => run(() => stepSimulator(1), "Advanced simulator by 1 tick.")}
            className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 hover:bg-slate-700"
          >
            Step +1
          </button>
          {sim?.running ? (
            <button
              onClick={() => run(() => stopSimulator(), "Simulator stopped.")}
              className="rounded-lg bg-amber-600 px-3 py-2 font-semibold text-white hover:bg-amber-500"
            >
              Stop Loop
            </button>
          ) : (
            <button
              onClick={() => run(() => startSimulator(3), "Simulator loop started (3s).")}
              className="rounded-lg bg-emerald-600 px-3 py-2 font-semibold text-white hover:bg-emerald-500"
            >
              Start Loop
            </button>
          )}
          <button
            onClick={() => run(() => resetSimulator(), "Cleared all injected faults.")}
            className="rounded-lg border border-red-800 bg-red-950 px-3 py-2 text-red-200 hover:bg-red-900"
          >
            Reset Faults
          </button>
        </div>
      </div>

      {banner && <p className="rounded-lg border border-sky-800 bg-sky-950 p-3 text-sm text-sky-200">{banner}</p>}
      {error && <p className="rounded-lg border border-red-800 bg-red-950 p-3 text-sm text-red-300">{error}</p>}

      {sim && (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-sm">
              <p className="text-xs text-slate-400">Simulator State</p>
              <p className="mt-1 font-bold">{sim.running ? "RUNNING" : "IDLE"} · tick {sim.tick_count}</p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-sm">
              <p className="text-xs text-slate-400">Safety Operating Mode</p>
              <p className="mt-1 font-bold text-amber-300">{sim.operating_mode}</p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-sm">
              <p className="text-xs text-slate-400">Real Remediation Lock</p>
              <p className="mt-1 font-bold text-emerald-400">
                {sim.real_remediation_enabled ? "UNLOCKED (controlled)" : "LOCKED (OFF)"}
              </p>
            </div>
          </div>

          <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
            <h2 className="mb-3 text-sm font-semibold">Simulated Topology &amp; Fault Controls</h2>
            <div className="grid gap-3 md:grid-cols-5">
              {sim.topology.map((node) => {
                const fault = sim.active_faults.find((f) => f.machine_id === node.machine_id);
                return (
                  <div key={node.machine_id} className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-white">{node.hostname}</span>
                      <span className="rounded bg-fuchsia-900 px-1.5 py-0.5 text-[10px] text-fuchsia-200">SIMULATED</span>
                    </div>
                    <p className="mt-1 text-slate-400">
                      {node.role} · {node.rack}
                    </p>
                    <p className="mt-1 text-slate-500">
                      deps: {node.depends_on.length > 0 ? node.depends_on.join(", ") : "none"}
                    </p>
                    {fault && (
                      <p className="mt-2 rounded bg-red-950 p-1 text-red-300">
                        Fault: {fault.fault_type} (tick {fault.ticks_elapsed})
                      </p>
                    )}
                  </div>
                );
              })}
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-800 pt-4 text-xs">
              <select
                value={targetNode}
                onChange={(e) => setTargetNode(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              >
                {sim.topology.map((n) => (
                  <option key={n.machine_id} value={n.machine_id}>
                    {n.machine_id}
                  </option>
                ))}
              </select>
              <select
                value={faultType}
                onChange={(e) => setFaultType(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              >
                {sim.available_faults.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>
              <button
                onClick={() =>
                  run(
                    () => injectSimulatorFault(targetNode, faultType, 1.0),
                    `Injected ${faultType} on ${targetNode}. Step or start loop to observe.`
                  )
                }
                className="rounded bg-red-600 px-3 py-1.5 font-semibold text-white hover:bg-red-500"
              >
                Inject Fault
              </button>

              <span className="mx-2 text-slate-600">|</span>

              <select
                value={actionId}
                onChange={(e) => setActionId(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              >
                {Object.keys(sim.action_catalog).map((a) => (
                  <option key={a} value={a}>
                    {a} ({sim.action_catalog[a].risk})
                  </option>
                ))}
              </select>
              <button
                onClick={handleRemediate}
                className="rounded bg-sky-600 px-3 py-1.5 font-semibold text-white hover:bg-sky-500"
              >
                Test Safety Remediation
              </button>
            </div>
          </section>
        </>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {cutPoint && (
          <section className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs">
            <h2 className="text-sm font-semibold">Failure-Chain Cut Point</h2>
            <p className="mt-1 text-slate-300">{String(cutPoint.why)}</p>
            {Boolean(cutPoint.recommended_node) && (
              <p className="mt-2 font-mono text-sky-300">
                Node: {String(cutPoint.recommended_node)} · Action: {String(cutPoint.recommended_action)} · Risk:{" "}
                {String(cutPoint.risk)}
              </p>
            )}
          </section>
        )}
        {calibration && (
          <section className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs">
            <h2 className="text-sm font-semibold">Simulator Calibration Ledger</h2>
            {(() => {
              const sum = (calibration.summary as Record<string, unknown>) ?? {};
              return (
                <div className="mt-1 space-y-1 text-slate-300">
                  <p>
                    Records: <strong>{String(sum.total_records ?? 0)}</strong> · Overall MAE:{" "}
                    <strong>{sum.overall_mae !== null && sum.overall_mae !== undefined ? `${sum.overall_mae}%` : "N/A"}</strong> ·
                    Trust: <strong className="text-sky-400">{String(sum.rehearsal_trust ?? 0.5)}</strong> · Risk Budget:{" "}
                    <strong className="text-amber-300">{String(sum.tightened_risk_budget ?? "LOW")}</strong>
                  </p>
                  <p className="text-slate-400">{String(sum.note ?? "")}</p>
                </div>
              );
            })()}
          </section>
        )}
      </div>

      <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <h2 className="mb-2 text-sm font-semibold">Recent Safety &amp; System Audit Log</h2>
        <div className="max-h-64 overflow-y-auto text-xs">
          {audit.map((l, i) => (
            <div key={i} className="flex flex-wrap justify-between gap-2 border-b border-slate-800/60 py-1.5 font-mono">
              <span>
                <strong className="text-sky-400">{l.actor}</strong> · {l.action}
              </span>
              <span className="text-slate-400">{JSON.stringify(l.detail)}</span>
            </div>
          ))}
        </div>
      </section>
    </main>
  );
}
