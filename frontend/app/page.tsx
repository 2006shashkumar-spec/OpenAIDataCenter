"use client";
import { useEffect, useState } from "react";
import MachineCard from "../components/MachineCard";
import { connectLiveStream, getMachines, Health } from "../services/api";

export default function Overview() {
  const [machines, setMachines] = useState<Health[]>([]);
  const [filter, setFilter] = useState<"ALL" | "REAL" | "SIMULATED">("ALL");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = () =>
      getMachines(filter === "ALL" ? undefined : filter)
        .then((d) => {
          setMachines(d);
          setError(null);
        })
        .catch((e) => setError(String(e)));
    load();
    const t = setInterval(load, 5000);
    const stopWs = connectLiveStream((msg) => {
      if (msg.type === "metric" || msg.type === "alert") load();
    });
    return () => {
      clearInterval(t);
      stopWs();
    };
  }, [filter]);

  const online = machines.filter((m) => !["OFFLINE", "NO_DATA"].includes(m.status)).length;
  const realCount = machines.filter((m) => m.data_source === "REAL").length;
  const simCount = machines.filter((m) => m.data_source === "SIMULATED").length;
  const degraded = machines.filter((m) => ["WARNING", "CRITICAL"].includes(m.status)).length;

  return (
    <main className="mx-auto max-w-7xl p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Fleet Overview</h1>
          <p className="text-sm text-slate-400">
            REAL and SIMULATED telemetry are strictly isolated and explicitly tagged.
          </p>
        </div>
        <div className="flex gap-1 rounded-lg border border-slate-800 bg-slate-900 p-1 text-xs">
          {(["ALL", "REAL", "SIMULATED"] as const).map((tab) => (
            <button
              key={tab}
              onClick={() => setFilter(tab)}
              className={`rounded-md px-3 py-1.5 font-medium transition ${
                filter === tab ? "bg-sky-600 text-white" : "text-slate-300 hover:text-white"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <p className="text-xs text-slate-400">Registered Machines</p>
          <p className="mt-1 text-2xl font-bold">{machines.length}</p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <p className="text-xs text-slate-400">Online Now</p>
          <p className="mt-1 text-2xl font-bold text-emerald-400">{online}</p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <p className="text-xs text-slate-400">Warning / Critical</p>
          <p className="mt-1 text-2xl font-bold text-amber-400">{degraded}</p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <p className="text-xs text-slate-400">REAL / SIMULATED</p>
          <p className="mt-1 text-2xl font-bold">
            <span className="text-sky-400">{realCount}</span> /{" "}
            <span className="text-fuchsia-400">{simCount}</span>
          </p>
        </div>
      </div>

      {error && (
        <p className="mt-4 rounded-lg border border-red-800 bg-red-950 p-3 text-sm text-red-300">
          Backend unreachable: {error}
        </p>
      )}

      {machines.length === 0 && !error ? (
        <div className="mt-8 rounded-xl border border-dashed border-slate-800 p-8 text-center text-sm text-slate-400">
          No machines registered yet. Run a Windows/Ubuntu monitoring agent or start the Data-Center Simulator.
        </div>
      ) : (
        <div className="mt-6 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {machines.map((m) => (
            <MachineCard key={m.machine_id} m={m} />
          ))}
        </div>
      )}
    </main>
  );
}
