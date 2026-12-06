"""Transparent rule-based health scoring (pure functions, no I/O).
Phase 3 adds ML on top; these rules remain as the reliable fallback."""
from datetime import datetime, timezone
from typing import Optional

# (warning, critical) thresholds in percent
THRESHOLDS = {"cpu_percent": (80, 95), "ram_percent": (85, 95), "disk_percent": (85, 95)}
PENALTY = {"WARNING": 15, "CRITICAL": 35}
LABELS = {"cpu_percent": "CPU", "ram_percent": "RAM", "disk_percent": "Disk"}


def score_metrics(sample: dict) -> tuple[int, str, list[str]]:
    score, reasons, worst = 100, [], "HEALTHY"
    for key, (warn, crit) in THRESHOLDS.items():
        v = sample.get(key)
        if v is None:
            continue
        if v >= crit:
            score -= PENALTY["CRITICAL"]; worst = "CRITICAL"
            reasons.append(f"{LABELS[key]} at {v:.1f}% (critical >= {crit}%)")
        elif v >= warn:
            score -= PENALTY["WARNING"]
            if worst != "CRITICAL":
                worst = "WARNING"
            reasons.append(f"{LABELS[key]} at {v:.1f}% (warning >= {warn}%)")
    return max(score, 0), worst, reasons


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def evaluate_health(latest: Optional[dict], last_seen: Optional[datetime],
                    stale_seconds: int, now: Optional[datetime] = None):
    """Returns (status, score, reasons). Never guesses when data is missing."""
    now = now or datetime.now(timezone.utc)
    if latest is None or last_seen is None:
        return "NO_DATA", None, ["No metrics received yet"]
    age = (now - _aware(last_seen)).total_seconds()
    if age > stale_seconds:
        return "OFFLINE", None, [f"No data for {int(age)}s (stale > {stale_seconds}s)"]
    score, status, reasons = score_metrics(latest)
    return status, score, reasons or ["All monitored metrics within thresholds"]
