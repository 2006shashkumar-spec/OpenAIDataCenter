"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { connectLiveStream, getStatus, SystemStatus } from "../services/api";

const LINKS = [
  { href: "/", label: "Overview" },
  { href: "/alerts", label: "Alerts" },
  { href: "/incidents", label: "AI Incidents" },
  { href: "/simulator", label: "Simulator & Safety" },
  { href: "/research", label: "ML Evaluation" },
  { href: "/settings", label: "Settings & Security" },
];

export default function Navbar() {
  const pathname = usePathname();
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [wsConnected, setWsConnected] = useState(false);

  useEffect(() => {
    const refresh = () => getStatus().then(setStatus).catch(() => {});
    refresh();
    const t = setInterval(refresh, 6000);
    const stopWs = connectLiveStream(() => refresh(), setWsConnected);
    return () => {
      clearInterval(t);
      stopWs();
    };
  }, []);

  return (
    <header className="border-b border-slate-800 bg-slate-900/90 backdrop-blur">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-3">
        <div className="flex items-center gap-6">
          <Link href="/" className="text-lg font-bold tracking-tight text-white">
            OpsGenie<span className="text-sky-400">-Lite</span>
          </Link>
          <nav className="flex flex-wrap items-center gap-1">
            {LINKS.map((l) => {
              const active = l.href === "/" ? pathname === "/" : pathname.startsWith(l.href);
              return (
                <Link
                  key={l.href}
                  href={l.href}
                  className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                    active ? "bg-sky-600 text-white" : "text-slate-300 hover:bg-slate-800 hover:text-white"
                  }`}
                >
                  {l.label}
                  {l.href === "/alerts" && status && status.open_alerts > 0 && (
                    <span className="ml-1.5 rounded-full bg-red-600 px-1.5 py-0.5 text-xs text-white">
                      {status.open_alerts}
                    </span>
                  )}
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <span
            className={`rounded-full px-2.5 py-1 font-medium ${
              wsConnected ? "bg-emerald-950 text-emerald-300 border border-emerald-800" : "bg-slate-800 text-slate-300"
            }`}
          >
            {wsConnected ? "WS Live" : "Polling"}
          </span>
          {status && (
            <span className="rounded-full border border-slate-700 bg-slate-800 px-2.5 py-1 text-slate-200">
              mode: <strong>{status.operating_mode}</strong>
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
