"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  analyzeIncident,
  ForecastResponse,
  getMachineAnomalies,
  getMachineBaseline,
  getMachineForecast,
  getMachineHealth,
  getMachineMetrics,
  getMachineResearch,
  Health,
  MetricPoint,
  ResearchResponse,
} from "../../../services/api";

export default function MachineDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const id = params.id;

  const [health, setHealth] = useState<Health | null>(null);
  const [metrics, setMetrics] = useState<MetricPoint[]>([]);
  const [baseline, setBaseline] = useState<Record<string, unknown> | null>(null);
  const [anomalies, setAnomalies] = useState<Record<string, unknown>[]>([]);
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const [research, setResearch] = useState<ResearchResponse | null>(null);
  const [investigating, setInvestigating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const [h, m, b, a, f, r] = await Promise.all([
          getMachineHealth(id),
          getMachineMetrics(id, 60),
          getMachineBaseline(id),
          getMachineAnomalies(id),
          getMachineForecast(id),
          getMachineResearch(id),
        ]);
        setHealth(h);
        setMetrics(m.metrics);
        setBaseline(b);
        setAnomalies(a.anomalies);
        setForecast(f);
        setResearch(r);
        setError(null);
      } catch (e) {
        setError(String(e));
      }
    };
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [id]);

  const handleInvestigate = async () => {
    setInvestigating(true);
    try {
      await analyzeIncident(id);
      router.push("/incidents");
    } catch (e) {
      setError(String(e));
    } finally {
      setInvestigating(false);
    }
  };

  const chartData = metrics.map((m) => ({
    time: new Date(m.timestamp).toLocaleTimeString([], { hour12: false, minute: "2-digit", second: "2-digit" }),
    CPU: m.cpu_percent,
    RAM: m.ram_percent,
    Disk: m.disk_percent,
  }));

  const features = (baseline?.features as Record<string, { mean: number; std: number; p95: number; count: number }>) ?? {};

  return (
    <main className="mx-auto max-w-7xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link href="/" className="text-xs text-sky-400 hover:underline">
            &larr; Back to Overview
          </Link>
          <div className="mt-1 flex items-center gap-3">
            <h1 className="text-2xl font-bold">{health?.hostname ?? id}</h1>
            {health && (
              <span
                className={`rounded px-2 py-0.5 text-xs font-medium ${
                  health.data_source === "REAL" ? "bg-sky-900 text-sky-200" : "bg-fuchsia-900 text-fuchsia-200"
                }`}
              >
                {health.data_source}
              </span>
            )}
          </div>
          {health && (
            <p className="text-sm text-slate-400">
              {health.platform} · {health.status} · Temp: {health.temperature}
              {health.shares_resources_with && ` · Shares host: ${health.shares_resources_with}`}
            </p>
          )}
        </div>
        <button
          onClick={handleInvestigate}
          disabled={investigating}
          className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
        >
          {investigating ? "Running 6-Agent Graph..." : "Run AI Investigation"}
        </button>
      </div>

      {error && <p className="rounded border border-red-800 bg-red-950 p-3 text-sm text-red-300">{error}</p>}

      <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <h2 className="mb-3 text-sm font-semibold text-slate-200">Live Resource Telemetry (%)</h2>
        <div className="h-72 w-full">
          {chartData.length > 0 ? (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="time" stroke="#94a3b8" fontSize={11} />
                <YAxis domain={[0, 100]} stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155" }} />
                <Legend />
                <Line type="monotone" dataKey="CPU" stroke="#38bdf8" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="RAM" stroke="#a855f7" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="Disk" stroke="#f59e0b" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <div className="flex h-full items-center justify-center text-sm text-slate-400">
              Waiting for metric samples...
            </div>
          )}
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-sm font-semibold text-slate-200">Per-Machine Baseline (Isolation Forest Context)</h2>
          <p className="mt-1 text-xs text-slate-400">
            Ready: {String(Boolean(baseline?.baseline_ready))} · Samples: {String(baseline?.sample_count ?? 0)} /{" "}
            {String(baseline?.min_samples ?? 20)}
          </p>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-1.5">Metric</th>
                  <th>Mean</th>
                  <th>Std</th>
                  <th>p95</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(features).map(([k, v]) => (
                  <tr key={k} className="border-b border-slate-800/60">
                    <td className="py-1.5 font-mono">{k}</td>
                    <td>{v.mean.toFixed(1)}</td>
                    <td>{v.std.toFixed(1)}</td>
                    <td>{v.p95.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-sm font-semibold text-slate-200">Short-Horizon Forecast (+5m / +15m / +30m)</h2>
          {forecast?.ready ? (
            <div className="mt-2 space-y-2 text-xs">
              <p className="text-slate-400">
                Highest 15m warning breach risk:{" "}
                <strong className="text-amber-300">{(forecast.highest_breach_risk * 100).toFixed(0)}%</strong>
              </p>
              {Object.entries(forecast.forecasts).map(([metric, f]) => {
                const h15 = f.horizons[1] ?? f.horizons[0];
                return (
                  <div key={metric} className="flex items-center justify-between rounded bg-slate-950 p-2">
                    <span className="font-mono">{metric}</span>
                    <span>
                      now {f.current}% &rarr; +15m <strong>{h15.predicted}%</strong> [{h15.lower_90}–{h15.upper_90}%]
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="mt-2 text-xs text-slate-400">{forecast?.reason ?? "Collecting history..."}</p>
          )}
        </section>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-sm font-semibold text-slate-200">Research Insights (Drift &amp; Change-Points)</h2>
          {research && (
            <div className="mt-2 space-y-2 text-xs">
              {research.abstention && (
                <p className="rounded bg-amber-950/70 p-2 text-amber-200">
                  Abstention active: {research.abstention_reason}
                </p>
              )}
              <p className="text-slate-300">
                Concept Drift:{" "}
                <strong className={research.drift.drift_detected ? "text-amber-400" : "text-emerald-400"}>
                  {research.drift.drift_detected ? "DETECTED" : "Stable"}
                </strong>{" "}
                — {research.drift.recommendation ?? research.drift.reason}
              </p>
              {research.change_points.length > 0 && (
                <div>
                  <p className="font-semibold text-slate-300">Detected Change Points:</p>
                  <ul className="mt-1 space-y-1">
                    {research.change_points.map((cp, i) => (
                      <li key={i} className="rounded bg-slate-950 p-2 font-mono">
                        {cp.metric}: {cp.before_mean}% &rarr; {cp.after_mean}% (shift z={cp.shift_z})
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h2 className="text-sm font-semibold text-slate-200">Recent Anomaly Scores &amp; Top Processes</h2>
          <div className="mt-2 space-y-2 text-xs">
            {anomalies.slice(0, 4).map((a, idx) => (
              <div key={idx} className="flex items-center justify-between rounded bg-slate-950 p-2">
                <span className={a.is_anomaly ? "font-semibold text-red-400" : "text-slate-300"}>
                  {a.is_anomaly ? "ANOMALY" : "normal"} ({String(a.detector_mode)})
                </span>
                <span className="font-mono">
                  score={Number(a.anomaly_score).toFixed(2)} · max|z|={String(a.max_abs_z)}
                </span>
              </div>
            ))}
            {health?.latest?.top_cpu_processes && health.latest.top_cpu_processes.length > 0 && (
              <div className="pt-2">
                <p className="mb-1 font-semibold text-slate-300">Top CPU Processes (Locally Redacted):</p>
                {health.latest.top_cpu_processes.slice(0, 3).map((p) => (
                  <div key={p.pid} className="flex justify-between font-mono text-slate-400">
                    <span>{p.name} (pid {p.pid})</span>
                    <span>CPU {p.cpu_percent}% · MEM {p.memory_percent}%</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
