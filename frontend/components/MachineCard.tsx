import Link from "next/link";
import type { Health } from "../services/api";

const COLORS: Record<string, string> = {
  HEALTHY: "text-emerald-400",
  WARNING: "text-amber-400",
  CRITICAL: "text-red-400",
  OFFLINE: "text-slate-400",
  NO_DATA: "text-slate-400",
};

export default function MachineCard({ m }: { m: Health }) {
  const l = m.latest;
  return (
    <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900 p-4 transition hover:border-slate-700">
      <div>
        <div className="flex items-center justify-between gap-2">
          <Link href={`/machines/${m.machine_id}`} className="font-semibold text-white hover:text-sky-400">
            {m.hostname}
          </Link>
          <span
            className={`rounded px-2 py-0.5 text-xs font-medium ${
              m.data_source === "REAL" ? "bg-sky-900 text-sky-200" : "bg-fuchsia-900 text-fuchsia-200"
            }`}
          >
            {m.data_source}
          </span>
        </div>
        <p className={`mt-1 text-sm font-medium ${COLORS[m.status]}`}>
          {m.status}
          {m.score !== null && ` · score ${m.score}`}
        </p>
        {l ? (
          <dl className="mt-3 grid grid-cols-3 gap-2 text-sm">
            <div>
              <dt className="text-slate-400">CPU</dt>
              <dd className="font-mono">{l.cpu_percent.toFixed(1)}%</dd>
            </div>
            <div>
              <dt className="text-slate-400">RAM</dt>
              <dd className="font-mono">{l.ram_percent.toFixed(1)}%</dd>
            </div>
            <div>
              <dt className="text-slate-400">Disk</dt>
              <dd className="font-mono">{l.disk_percent.toFixed(1)}%</dd>
            </div>
          </dl>
        ) : (
          <p className="mt-3 text-sm text-slate-400">No metrics yet</p>
        )}
        <p className="mt-2 text-xs text-slate-400">Temperature: {m.temperature}</p>
        <p className="text-xs text-slate-400">Last seen: {m.last_seen ? new Date(m.last_seen).toLocaleTimeString() : "never"}</p>
        {m.shares_resources_with && (
          <p className="mt-2 rounded bg-amber-950/60 p-1.5 text-xs text-amber-300">
            Virtual guest: shares physical resources with {m.shares_resources_with}.
          </p>
        )}
        <ul className="mt-2 list-disc pl-4 text-xs text-slate-300">
          {m.reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      </div>
      <div className="mt-4 flex items-center justify-between border-t border-slate-800 pt-3 text-xs">
        <span className="font-mono text-slate-500">{m.machine_id}</span>
        <Link href={`/machines/${m.machine_id}`} className="font-medium text-sky-400 hover:text-sky-300">
          Inspect &rarr;
        </Link>
      </div>
    </div>
  );
}
