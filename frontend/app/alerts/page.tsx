"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  acknowledgeAlert,
  AlertItem,
  analyzeIncident,
  connectLiveStream,
  getAlerts,
  resolveAlert,
} from "../../services/api";

const SEV_STYLE: Record<string, string> = {
  CRITICAL: "bg-red-950 text-red-300 border-red-800",
  WARNING: "bg-amber-950 text-amber-300 border-amber-800",
  INFO: "bg-slate-800 text-slate-300 border-slate-700",
};

export default function AlertsPage() {
  const router = useRouter();
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [sourceFilter, setSourceFilter] = useState<string>("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    getAlerts({
      status: statusFilter || undefined,
      data_source: sourceFilter || undefined,
    })
      .then((d) => {
        setAlerts(d.alerts);
        setError(null);
      })
      .catch((e) => setError(String(e)));
  }, [statusFilter, sourceFilter]);

  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    const stopWs = connectLiveStream((msg) => {
      if (msg.type === "alert") load();
    });
    return () => {
      clearInterval(t);
      stopWs();
    };
  }, [load]);

  const handleInvestigate = async (al: AlertItem) => {
    setBusyId(al.alert_id);
    try {
      await analyzeIncident(al.machine_id, al.alert_id);
      router.push("/incidents");
    } catch (e) {
      setError(String(e));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <main className="mx-auto max-w-7xl space-y-5 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Alerts &amp; Anomalies</h1>
          <p className="text-sm text-slate-400">
            Deduplicated threshold, baseline z-score, and Isolation Forest alerts.
          </p>
        </div>
        <div className="flex flex-wrap gap-2 text-xs">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-slate-200"
          >
            <option value="">All Statuses</option>
            <option value="OPEN">OPEN</option>
            <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
            <option value="RESOLVED">RESOLVED</option>
          </select>
          <select
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-slate-200"
          >
            <option value="">All Sources</option>
            <option value="REAL">REAL</option>
            <option value="SIMULATED">SIMULATED</option>
          </select>
        </div>
      </div>

      {error && <p className="rounded border border-red-800 bg-red-950 p-3 text-sm text-red-300">{error}</p>}

      {alerts.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-sm text-slate-400">
          No alerts match the current filters.
        </div>
      ) : (
        <div className="space-y-3">
          {alerts.map((a) => (
            <div key={a.alert_id} className="rounded-xl border border-slate-800 bg-slate-900 p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded border px-2 py-0.5 text-xs font-semibold ${SEV_STYLE[a.severity] ?? ""}`}>
                      {a.severity}
                    </span>
                    <span
                      className={`rounded px-2 py-0.5 text-xs ${
                        a.data_source === "REAL" ? "bg-sky-900 text-sky-200" : "bg-fuchsia-900 text-fuchsia-200"
                      }`}
                    >
                      {a.data_source}
                    </span>
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-300">{a.status}</span>
                    <span className="text-xs text-slate-400">
                      source: {a.source} · seen {a.occurrence_count}x
                    </span>
                  </div>
                  <h3 className="mt-2 font-semibold text-white">{a.title}</h3>
                  <p className="mt-0.5 text-sm text-slate-300">{a.description}</p>
                  <ul className="mt-2 list-disc pl-4 text-xs text-slate-400">
                    {a.reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>

                <div className="flex flex-wrap gap-2 text-xs">
                  {a.status === "OPEN" && (
                    <button
                      onClick={() => acknowledgeAlert(a.alert_id).then(load)}
                      className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 hover:bg-slate-700"
                    >
                      Acknowledge
                    </button>
                  )}
                  {a.status !== "RESOLVED" && (
                    <button
                      onClick={() => resolveAlert(a.alert_id).then(load)}
                      className="rounded-lg border border-emerald-800 bg-emerald-950 px-3 py-1.5 text-emerald-300 hover:bg-emerald-900"
                    >
                      Resolve
                    </button>
                  )}
                  <button
                    onClick={() => handleInvestigate(a)}
                    disabled={busyId === a.alert_id}
                    className="rounded-lg bg-sky-600 px-3 py-1.5 font-medium text-white hover:bg-sky-500 disabled:opacity-50"
                  >
                    {busyId === a.alert_id ? "Analyzing..." : "Investigate"}
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </main>
  );
}
