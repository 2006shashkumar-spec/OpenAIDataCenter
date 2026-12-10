const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const KEY = process.env.NEXT_PUBLIC_DASHBOARD_API_KEY ?? "";

export type ProcessInfo = {
  name: string;
  pid: number;
  cpu_percent: number;
  memory_percent: number;
};

export type MetricPoint = {
  timestamp: string;
  cpu_percent: number;
  ram_percent: number;
  disk_percent: number;
  net_sent_per_sec?: number | null;
  net_recv_per_sec?: number | null;
  load_avg_1m?: number | null;
  temperature_c?: number | null;
  top_cpu_processes?: ProcessInfo[];
  top_mem_processes?: ProcessInfo[];
};

export type Health = {
  machine_id: string;
  hostname: string;
  platform: string;
  data_source: "REAL" | "SIMULATED";
  status: "HEALTHY" | "WARNING" | "CRITICAL" | "OFFLINE" | "NO_DATA";
  score: number | null;
  reasons: string[];
  last_seen: string | null;
  temperature: string;
  shares_resources_with: string | null;
  latest: MetricPoint | null;
};

export type SystemStatus = {
  service: string;
  storage: string;
  storage_ok: boolean;
  operating_mode: string;
  real_remediation_enabled: boolean;
  open_alerts: number;
  open_incidents: number;
  simulator_running: boolean;
  ws_clients: number;
};

export type AlertItem = {
  alert_id: string;
  machine_id: string;
  hostname: string;
  data_source: "REAL" | "SIMULATED";
  severity: "INFO" | "WARNING" | "CRITICAL";
  source: string;
  title: string;
  description: string;
  reasons: string[];
  status: "OPEN" | "ACKNOWLEDGED" | "RESOLVED";
  occurrence_count: number;
  created_at: string;
  updated_at: string;
};

export type TraceEntry = {
  agent: string;
  status: string;
  summary: string;
  evidence: string[];
};

export type IncidentRecord = {
  incident_id: string;
  machine_id: string;
  hostname: string;
  data_source: "REAL" | "SIMULATED";
  orchestrator: string;
  status: string;
  severity: string;
  summary: string;
  primary_cause: string;
  confidence: number;
  hypotheses: { cause: string; category: string; confidence: number; evidence: string[] }[];
  llm_narrative?: string | null;
  anomaly_summary: Record<string, unknown>;
  correlation_summary: {
    shared_host_contention: boolean;
    correlated_machines: { hostname: string; relationship: string; cpu_correlation: number | null }[];
    notes: string[];
  };
  remediation_plan: {
    recommended_action: string;
    description: string;
    risk: string;
    reversible: boolean;
    rollback: string;
    executed: boolean;
    approved_by?: string;
    safety_decision: {
      allowed_to_execute: boolean;
      execution_mode: string;
      reason: string;
      blast_radius_pct: number;
      requires_human_approval: boolean;
    };
  };
  grounding_verification?: {
    grounded: boolean;
    total_claims: number;
    verified_claims: number;
    hallucinated_evidence_rate: number;
    unresolvable_ids: string[];
  };
  falsification_report?: {
    verdict: string;
    falsified: boolean;
    entropy_before_bits: number;
    checks_performed: { check_id: string; info_gain_bits: number; finding: string; evidence_id: string }[];
    counter_evidence: string[];
  };
  recovery_control?: {
    attribution: string;
    reason: string;
    pre_mean: number | null;
    observed_post_mean: number | null;
    predicted_no_action_mean: number | null;
    delta_vs_no_action: number | null;
  };
  reasoning_trace: TraceEntry[];
  created_at: string;
};

export type ForecastResponse = {
  machine_id: string;
  data_source: "REAL" | "SIMULATED";
  ready: boolean;
  sample_count: number;
  reason?: string;
  highest_breach_risk: number;
  warnings?: string[];
  forecasts: Record<
    string,
    {
      current: number;
      ewma: number;
      slope_per_step: number;
      warn_threshold: number;
      crit_threshold: number;
      horizons: {
        horizon_minutes: number;
        predicted: number;
        lower_90: number;
        upper_90: number;
        warning_breach_prob: number;
      }[];
    }
  >;
};

export type ResearchResponse = {
  machine_id: string;
  data_source: "REAL" | "SIMULATED";
  sample_count: number;
  abstention: boolean;
  abstention_reason: string | null;
  drift: {
    ready: boolean;
    drift_detected: boolean;
    recommendation?: string;
    reason?: string;
    metrics: Record<
      string,
      { psi: number; mean_shift_z: number; reference_mean: number; recent_mean: number; drift_detected: boolean }
    >;
  };
  change_points: {
    metric: string;
    index: number;
    timestamp: string | null;
    before_mean: number;
    after_mean: number;
    shift_z: number;
  }[];
  latest_attribution: Record<string, { z_score: number; share: number }>;
};

export type EvaluationReport = {
  data_source: string;
  evaluation_protocol: string;
  seed: number;
  total_evaluated_samples: number;
  anomaly_detection: {
    precision: number;
    recall: number;
    f1: number;
    accuracy: number;
    false_positive_rate: number;
    roc_auc: number | null;
    confusion_matrix: { tp: number; fp: number; tn: number; fn: number };
    mean_detection_lead_steps: number;
  };
  threshold_only_baseline?: {
    precision: number;
    recall: number;
    f1: number;
    false_positive_rate: number;
  };
  root_cause_and_grounding?: {
    ground_truth_cases: number;
    root_cause_top1_accuracy: number;
    root_cause_top3_accuracy: number;
    hallucinated_evidence_rate: number;
    adversarial_unresolvable_caught: boolean;
    simulator_prediction_error_mae: number | null;
  };
  abstention?: {
    total_cases: number;
    correct: number;
    abstention_correctness: number;
  };
  forecasting: {
    cpu_mae: number | null;
    cpu_rmse: number | null;
    ram_mae: number | null;
    ram_rmse: number | null;
  };
  per_scenario: {
    episode_id: string;
    evaluated_samples: number;
    positives: number;
    tp: number;
    fp: number;
    tn: number;
    fn: number;
    precision: number;
    recall: number;
    fpr: number;
  }[];
  limitations: string[];
};

export type SimulatorStatus = {
  running: boolean;
  tick_count: number;
  interval_seconds: number;
  operating_mode: string;
  real_remediation_enabled: boolean;
  topology: { machine_id: string; hostname: string; role: string; rack: string; depends_on: string[] }[];
  active_faults: { machine_id: string; fault_type: string; intensity: number; ticks_elapsed: number }[];
  available_faults: string[];
  action_catalog: Record<string, { risk: string; reversible: boolean; description: string; rollback: string }>;
};

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = {
    "X-API-Key": KEY,
    "Content-Type": "application/json",
    ...(init?.headers ?? {}),
  };
  const r = await fetch(`${BASE}${path}`, { ...init, headers, cache: "no-store" });
  if (!r.ok) {
    const txt = await r.text().catch(() => "");
    throw new Error(`API ${r.status}: ${txt || r.statusText}`);
  }
  return r.json();
}

export const getStatus = () => apiFetch<SystemStatus>("/api/v1/status");
export const getMachines = (dataSource?: string) =>
  apiFetch<Health[]>(dataSource ? `/api/v1/machines?data_source=${dataSource}` : "/api/v1/machines");
export const getMachineHealth = (id: string) => apiFetch<Health>(`/api/v1/machines/${id}/health`);
export const getMachineMetrics = (id: string, minutes = 60) =>
  apiFetch<{ machine_id: string; count: number; metrics: MetricPoint[] }>(
    `/api/v1/machines/${id}/metrics?minutes=${minutes}&limit=200`
  );
export const getMachineBaseline = (id: string) =>
  apiFetch<{
    machine_id: string;
    sample_count: number;
    min_samples: number;
    baseline_ready: boolean;
    features: Record<string, { count: number; mean: number; std: number; median: number; p95: number }>;
  }>(`/api/v1/machines/${id}/baseline`);
export const getMachineAnomalies = (id: string) =>
  apiFetch<{ machine_id: string; count: number; anomalies: Record<string, unknown>[] }>(
    `/api/v1/machines/${id}/anomalies?limit=30`
  );
export const getMachineForecast = (id: string) => apiFetch<ForecastResponse>(`/api/v1/machines/${id}/forecast`);
export const getMachineResearch = (id: string) => apiFetch<ResearchResponse>(`/api/v1/machines/${id}/research`);

export const getAlerts = (params?: { status?: string; data_source?: string }) => {
  const qs = new URLSearchParams();
  if (params?.status) qs.set("status", params.status);
  if (params?.data_source) qs.set("data_source", params.data_source);
  const s = qs.toString();
  return apiFetch<{ count: number; alerts: AlertItem[] }>(`/api/v1/alerts${s ? `?${s}` : ""}`);
};
export const acknowledgeAlert = (id: string) =>
  apiFetch<AlertItem>(`/api/v1/alerts/${id}/acknowledge`, { method: "POST" });
export const resolveAlert = (id: string) =>
  apiFetch<AlertItem>(`/api/v1/alerts/${id}/resolve`, { method: "POST" });

export const analyzeIncident = (machine_id: string, alert_id?: string) =>
  apiFetch<IncidentRecord>("/api/v1/incidents/analyze", {
    method: "POST",
    body: JSON.stringify({ machine_id, alert_id }),
  });
export const getIncidents = () => apiFetch<{ count: number; incidents: IncidentRecord[] }>("/api/v1/incidents");
export const approveRemediation = (incidentId: string, actionId?: string) =>
  apiFetch<{ incident: IncidentRecord; execution: Record<string, unknown> }>(
    `/api/v1/incidents/${incidentId}/approve-remediation`,
    { method: "POST", body: JSON.stringify({ action_id: actionId, approved_by: "dashboard-operator" }) }
  );

export const getEvaluation = (refresh = false) =>
  apiFetch<EvaluationReport>(`/api/v1/ml/evaluation?refresh=${refresh}`);

export const getSimulatorStatus = () => apiFetch<SimulatorStatus>("/api/v1/simulator/status");
export const startSimulator = (interval_seconds = 3) =>
  apiFetch<SimulatorStatus>("/api/v1/simulator/start", {
    method: "POST",
    body: JSON.stringify({ interval_seconds }),
  });
export const stopSimulator = () => apiFetch<SimulatorStatus>("/api/v1/simulator/stop", { method: "POST" });
export const stepSimulator = (steps = 1) =>
  apiFetch<Record<string, unknown>>("/api/v1/simulator/step", {
    method: "POST",
    body: JSON.stringify({ steps }),
  });
export const injectSimulatorFault = (machine_id: string, fault_type: string, intensity = 1.0) =>
  apiFetch<Record<string, unknown>>("/api/v1/simulator/inject", {
    method: "POST",
    body: JSON.stringify({ machine_id, fault_type, intensity }),
  });
export const resetSimulator = () => apiFetch<SimulatorStatus>("/api/v1/simulator/reset", { method: "POST" });
export const remediateSimulator = (machine_id: string, action_id: string, human_approved = true) =>
  apiFetch<Record<string, unknown>>("/api/v1/simulator/remediate", {
    method: "POST",
    body: JSON.stringify({ machine_id, action_id, human_approved }),
  });
export const getAuditLogs = () =>
  apiFetch<{ logs: { ts: string; actor: string; action: string; detail: Record<string, unknown> }[] }>(
    "/api/v1/audit?limit=30"
  );
export const getEgressLogs = () =>
  apiFetch<{
    count: number;
    egress_logs: {
      timestamp: string;
      machine_id: string;
      hostname?: string;
      endpoint: string;
      http_status: number;
      fields_sent: string[];
      process_count: number;
      redacted_locally: boolean;
      local_log_path?: string;
    }[];
  }>("/api/v1/egress?limit=50");
export const getSettingsSummary = () => apiFetch<Record<string, unknown>>("/api/v1/settings");
export const getSimulatorCutPoint = () => apiFetch<Record<string, unknown>>("/api/v1/simulator/cut-point");
export const getSimulatorCalibration = () => apiFetch<Record<string, unknown>>("/api/v1/simulator/calibration");
export const verifyIncidentRecovery = (incidentId: string) =>
  apiFetch<{ incident: IncidentRecord; recovery_control: Record<string, unknown> }>(
    `/api/v1/incidents/${incidentId}/verify-recovery`,
    { method: "POST" }
  );

export function connectLiveStream(
  onEvent: (msg: { type: string; payload: unknown }) => void,
  onStatusChange?: (connected: boolean) => void
): () => void {
  const wsBase = BASE.replace(/^http/, "ws");
  let ws: WebSocket | null = null;
  let closed = false;
  let timer: ReturnType<typeof setTimeout> | null = null;

  const connect = () => {
    if (closed) return;
    try {
      ws = new WebSocket(`${wsBase}/ws/live?api_key=${encodeURIComponent(KEY)}`);
      ws.onopen = () => onStatusChange?.(true);
      ws.onmessage = (ev) => {
        try {
          onEvent(JSON.parse(ev.data));
        } catch {
          // ignore malformed frame
        }
      };
      ws.onclose = () => {
        onStatusChange?.(false);
        if (!closed) timer = setTimeout(connect, 4000);
      };
      ws.onerror = () => {
        ws?.close();
      };
    } catch {
      onStatusChange?.(false);
    }
  };
  connect();

  return () => {
    closed = true;
    if (timer) clearTimeout(timer);
    ws?.close();
  };
}
