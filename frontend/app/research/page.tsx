"use client";
import { useEffect, useState } from "react";
import { EvaluationReport, getEvaluation } from "../../services/api";

export default function ResearchPage() {
  const [report, setReport] = useState<EvaluationReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async (refresh = false) => {
    setLoading(true);
    try {
      const r = await getEvaluation(refresh);
      setReport(r);
      setError(null);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(false);
  }, []);

  return (
    <main className="mx-auto max-w-7xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Honest ML Evaluation &amp; Research Benchmark</h1>
          <p className="text-sm text-slate-400">
            Chronological train/test split on labelled synthetic episodes (no future data leakage).
          </p>
        </div>
        <button
          onClick={() => load(true)}
          disabled={loading}
          className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
        >
          {loading ? "Running Benchmark..." : "Re-run Evaluation"}
        </button>
      </div>

      {error && <p className="rounded border border-red-800 bg-red-950 p-3 text-sm text-red-300">{error}</p>}

      {report && (
        <>
          <div className="rounded-xl border border-amber-800/70 bg-amber-950/30 p-4 text-xs text-amber-200">
            <p className="font-semibold">Methodology &amp; Honesty Disclosure ({report.data_source})</p>
            <p className="mt-1">{report.evaluation_protocol}</p>
            <ul className="mt-2 list-disc pl-4">
              {report.limitations.map((l, i) => (
                <li key={i}>{l}</li>
              ))}
            </ul>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
              <p className="text-xs text-slate-400">Precision</p>
              <p className="mt-1 text-2xl font-bold text-sky-400">
                {(report.anomaly_detection.precision * 100).toFixed(1)}%
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
              <p className="text-xs text-slate-400">Recall</p>
              <p className="mt-1 text-2xl font-bold text-emerald-400">
                {(report.anomaly_detection.recall * 100).toFixed(1)}%
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
              <p className="text-xs text-slate-400">F1 Score</p>
              <p className="mt-1 text-2xl font-bold">{(report.anomaly_detection.f1 * 100).toFixed(1)}%</p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
              <p className="text-xs text-slate-400">False Positive Rate</p>
              <p className="mt-1 text-2xl font-bold text-amber-400">
                {(report.anomaly_detection.false_positive_rate * 100).toFixed(1)}%
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
              <p className="text-xs text-slate-400">ROC-AUC</p>
              <p className="mt-1 text-2xl font-bold">
                {report.anomaly_detection.roc_auc !== null ? report.anomaly_detection.roc_auc.toFixed(3) : "N/A"}
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
              <p className="text-xs text-slate-400">CPU / RAM Forecast MAE</p>
              <p className="mt-1 text-lg font-bold">
                {report.forecasting.cpu_mae ?? "-"} / {report.forecasting.ram_mae ?? "-"}%
              </p>
            </div>
          </div>

          {report.root_cause_and_grounding && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
                <p className="text-xs text-slate-400">RCA Top-1 Accuracy</p>
                <p className="mt-1 text-2xl font-bold text-emerald-400">
                  {(report.root_cause_and_grounding.root_cause_top1_accuracy * 100).toFixed(1)}%
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
                <p className="text-xs text-slate-400">RCA Top-3 Accuracy</p>
                <p className="mt-1 text-2xl font-bold text-sky-400">
                  {(report.root_cause_and_grounding.root_cause_top3_accuracy * 100).toFixed(1)}%
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
                <p className="text-xs text-slate-400">Hallucinated Evidence</p>
                <p className="mt-1 text-2xl font-bold text-emerald-400">
                  {(report.root_cause_and_grounding.hallucinated_evidence_rate * 100).toFixed(1)}%
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
                <p className="text-xs text-slate-400">Threshold Baseline F1 / FPR</p>
                <p className="mt-1 text-lg font-bold">
                  {report.threshold_only_baseline
                    ? `${(report.threshold_only_baseline.f1 * 100).toFixed(1)}% / ${(report.threshold_only_baseline.false_positive_rate * 100).toFixed(1)}%`
                    : "not measured"}
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
                <p className="text-xs text-slate-400">Abstention Correctness</p>
                <p className="mt-1 text-2xl font-bold text-sky-400">
                  {report.abstention ? `${(report.abstention.abstention_correctness * 100).toFixed(1)}%` : "not measured"}
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
                <p className="text-xs text-slate-400">Simulator Pred Error (MAE)</p>
                <p className="mt-1 text-2xl font-bold text-amber-300">
                  {report.root_cause_and_grounding.simulator_prediction_error_mae !== null
                    ? `${report.root_cause_and_grounding.simulator_prediction_error_mae}%`
                    : "not measured"}
                </p>
              </div>
            </div>
          )}

          <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
            <h2 className="mb-3 text-sm font-semibold">Per-Scenario Out-of-Sample Breakdown</h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-2">Scenario</th>
                    <th>Samples</th>
                    <th>Positives</th>
                    <th>TP / FP / TN / FN</th>
                    <th>Precision</th>
                    <th>Recall</th>
                    <th>FPR</th>
                  </tr>
                </thead>
                <tbody>
                  {report.per_scenario.map((s) => (
                    <tr key={s.episode_id} className="border-b border-slate-800/60">
                      <td className="py-2 font-mono">{s.episode_id}</td>
                      <td>{s.evaluated_samples}</td>
                      <td>{s.positives}</td>
                      <td className="font-mono">
                        {s.tp} / {s.fp} / {s.tn} / {s.fn}
                      </td>
                      <td>{(s.precision * 100).toFixed(1)}%</td>
                      <td>{(s.recall * 100).toFixed(1)}%</td>
                      <td>{(s.fpr * 100).toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </main>
  );
}
