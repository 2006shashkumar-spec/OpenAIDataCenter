"use client";
import { useEffect, useState } from "react";
import { getAuditLogs, getEgressLogs, getSettingsSummary } from "../../services/api";

type EgressItem = {
  timestamp: string;
  machine_id: string;
  hostname?: string;
  endpoint: string;
  http_status: number;
  fields_sent: string[];
  process_count: number;
  redacted_locally: boolean;
  local_log_path?: string;
};

export default function SettingsSecurityPage() {
  const [settings, setSettings] = useState<Record<string, unknown> | null>(null);
  const [egress, setEgress] = useState<EgressItem[]>([]);
  const [audit, setAudit] = useState<{ ts: string; actor: string; action: string; detail: Record<string, unknown> }[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const [s, e, a] = await Promise.all([getSettingsSummary(), getEgressLogs(), getAuditLogs()]);
        setSettings(s);
        setEgress(e.egress_logs);
        setAudit(a.logs);
        setError(null);
      } catch (err) {
        setError(String(err));
      }
    };
    load();
  }, []);

  const calibration = (settings?.calibration as Record<string, unknown>) ?? null;

  return (
    <main className="mx-auto max-w-7xl space-y-6 p-6">
      <div>
        <h1 className="text-2xl font-bold">Settings, Safety &amp; Egress Audit</h1>
        <p className="text-sm text-slate-400">
          Security posture, allowlisted remediation policy, and per-agent local egress transparency.
        </p>
      </div>

      {error && <p className="rounded border border-red-800 bg-red-950 p-3 text-sm text-red-300">{error}</p>}

      {settings && (
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs">
            <p className="text-slate-400">Operating Mode</p>
            <p className="mt-1 text-lg font-bold text-amber-300">{String(settings.operating_mode)}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs">
            <p className="text-slate-400">Real Remediation Lock</p>
            <p className="mt-1 text-lg font-bold text-emerald-400">
              {settings.real_remediation_enabled ? "ENABLED (controlled)" : "DISABLED (OFF)"}
            </p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs">
            <p className="text-slate-400">Storage &amp; Retention</p>
            <p className="mt-1 text-lg font-bold">
              {String(settings.storage_backend)} · {String(settings.metrics_retention_days)}d
            </p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs">
            <p className="text-slate-400">Calibration Risk Budget</p>
            <p className="mt-1 text-lg font-bold text-sky-400">
              {String(calibration?.tightened_risk_budget ?? "LOW")} (trust {String(calibration?.rehearsal_trust ?? 0.5)})
            </p>
          </div>
        </section>
      )}

      <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <h2 className="text-sm font-semibold">Agent Egress Audit Log (Locally Redacted Fields Sent)</h2>
        <p className="mt-1 text-xs text-slate-400">
          Each monitoring agent logs exact transmitted field names locally before/after sending and strips paths, secrets, and PII.
        </p>
        {egress.length === 0 ? (
          <p className="mt-3 text-xs text-slate-400">
            No egress records received yet. Start the Windows or Ubuntu agent to populate live egress audits.
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-1.5">Time</th>
                  <th>Machine</th>
                  <th>Status</th>
                  <th>Redacted</th>
                  <th>Fields Sent</th>
                </tr>
              </thead>
              <tbody>
                {egress.slice(0, 20).map((item, i) => (
                  <tr key={i} className="border-b border-slate-800/60">
                    <td className="py-1.5 font-mono">{new Date(item.timestamp).toLocaleTimeString()}</td>
                    <td className="font-mono">{item.hostname ?? item.machine_id}</td>
                    <td>{item.http_status}</td>
                    <td className="text-emerald-400">{item.redacted_locally ? "local-redacted" : "no"}</td>
                    <td className="font-mono text-slate-300">{item.fields_sent.join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <h2 className="mb-2 text-sm font-semibold">System &amp; Safety Audit Trail</h2>
        <div className="max-h-64 overflow-y-auto text-xs font-mono">
          {audit.map((l, i) => (
            <div key={i} className="flex flex-wrap justify-between gap-2 border-b border-slate-800/60 py-1.5">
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
