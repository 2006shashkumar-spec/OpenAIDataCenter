"""Storage layer with two interchangeable backends:
- MongoStore: persistent (default). Creates indexes and a TTL retention index.
- MemoryStore: non-persistent fallback for tests / when MongoDB is unavailable.
Both expose the same methods so the API never depends on the backend."""
from datetime import datetime, timezone
from typing import Any, Optional
import uuid


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_machine_id() -> str:
    return "m-" + uuid.uuid4().hex[:12]


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class MemoryStore:
    kind = "memory"

    def __init__(self):
        self.machines: dict[str, dict] = {}
        self.metrics: list[dict] = []
        self.baselines: dict[str, dict] = {}
        self.anomalies: list[dict] = []
        self.alerts: dict[str, dict] = {}
        self.incidents: dict[str, dict] = {}
        self.evidence: dict[str, dict] = {}
        self.egress_audits: list[dict] = []
        self.calibrations: list[dict] = []
        self.audit: list[dict] = []

    def ping(self) -> bool:
        return True

    # ---- Machines & Metrics ----
    def create_machine(self, doc: dict) -> None:
        self.machines[doc["machine_id"]] = dict(doc)

    def get_machine(self, machine_id: str) -> Optional[dict]:
        m = self.machines.get(machine_id)
        return dict(m) if m else None

    def list_machines(self) -> list[dict]:
        return [dict(m) for m in self.machines.values()]

    def touch_machine(self, machine_id: str, when: datetime) -> None:
        self.machines[machine_id]["last_seen"] = when

    def insert_metric(self, doc: dict) -> None:
        self.metrics.append(dict(doc))

    def latest_metric(self, machine_id: str) -> Optional[dict]:
        rows = [m for m in self.metrics if m["machine_id"] == machine_id]
        return max(rows, key=lambda r: r["timestamp"]) if rows else None

    def metric_history(self, machine_id: str, since: datetime, limit: int) -> list[dict]:
        rows = [m for m in self.metrics if m["machine_id"] == machine_id and m["timestamp"] >= since]
        return sorted(rows, key=lambda r: r["timestamp"])[-limit:]

    def recent_metrics(self, machine_id: str, limit: int = 200) -> list[dict]:
        rows = [m for m in self.metrics if m["machine_id"] == machine_id]
        return sorted(rows, key=lambda r: r["timestamp"])[-limit:]

    # ---- Baselines & Anomalies ----
    def upsert_baseline(self, machine_id: str, doc: dict) -> None:
        self.baselines[machine_id] = {"machine_id": machine_id, **doc}

    def get_baseline(self, machine_id: str) -> Optional[dict]:
        b = self.baselines.get(machine_id)
        return dict(b) if b else None

    def insert_anomaly(self, doc: dict) -> None:
        self.anomalies.append(dict(doc))
        if len(self.anomalies) > 5000:
            self.anomalies = self.anomalies[-3000:]

    def list_anomalies(self, machine_id: Optional[str] = None, limit: int = 100) -> list[dict]:
        rows = [a for a in self.anomalies if machine_id is None or a.get("machine_id") == machine_id]
        return sorted(rows, key=lambda r: r["timestamp"], reverse=True)[:limit]

    # ---- Alerts ----
    def create_alert(self, doc: dict) -> None:
        self.alerts[doc["alert_id"]] = dict(doc)

    def get_alert(self, alert_id: str) -> Optional[dict]:
        a = self.alerts.get(alert_id)
        return dict(a) if a else None

    def update_alert(self, alert_id: str, patch: dict) -> Optional[dict]:
        if alert_id not in self.alerts:
            return None
        self.alerts[alert_id].update(patch)
        return dict(self.alerts[alert_id])

    def find_active_alert(self, machine_id: str, dedup_key: str) -> Optional[dict]:
        for a in self.alerts.values():
            if (
                a.get("machine_id") == machine_id
                and a.get("dedup_key") == dedup_key
                and a.get("status") in ("OPEN", "ACKNOWLEDGED")
            ):
                return dict(a)
        return None

    def list_alerts(
        self,
        status: Optional[str] = None,
        severity: Optional[str] = None,
        machine_id: Optional[str] = None,
        data_source: Optional[str] = None,
        limit: int = 200,
    ) -> list[dict]:
        rows = list(self.alerts.values())
        if status:
            rows = [r for r in rows if r.get("status") == status]
        if severity:
            rows = [r for r in rows if r.get("severity") == severity]
        if machine_id:
            rows = [r for r in rows if r.get("machine_id") == machine_id]
        if data_source:
            rows = [r for r in rows if r.get("data_source") == data_source]
        return [dict(r) for r in sorted(rows, key=lambda x: x["updated_at"], reverse=True)[:limit]]

    # ---- Incidents (LangGraph investigations) ----
    def create_incident(self, doc: dict) -> None:
        self.incidents[doc["incident_id"]] = dict(doc)

    def get_incident(self, incident_id: str) -> Optional[dict]:
        inc = self.incidents.get(incident_id)
        return dict(inc) if inc else None

    def update_incident(self, incident_id: str, patch: dict) -> Optional[dict]:
        if incident_id not in self.incidents:
            return None
        self.incidents[incident_id].update(patch)
        return dict(self.incidents[incident_id])

    def list_incidents(self, machine_id: Optional[str] = None, limit: int = 100) -> list[dict]:
        rows = [i for i in self.incidents.values() if machine_id is None or i.get("machine_id") == machine_id]
        return [dict(r) for r in sorted(rows, key=lambda x: x["created_at"], reverse=True)[:limit]]

    # ---- Evidence Registry, Egress Audits & Simulator Calibrations ----
    def register_evidence(self, evidence_id: str, doc: dict) -> None:
        self.evidence[evidence_id] = {"evidence_id": evidence_id, **doc}

    def get_evidence(self, evidence_id: str) -> Optional[dict]:
        ev = self.evidence.get(evidence_id)
        return dict(ev) if ev else None

    def insert_egress_audit(self, doc: dict) -> None:
        self.egress_audits.append(dict(doc))
        if len(self.egress_audits) > 2000:
            self.egress_audits = self.egress_audits[-1000:]

    def list_egress_audits(self, machine_id: Optional[str] = None, limit: int = 100) -> list[dict]:
        rows = [e for e in self.egress_audits if machine_id is None or e.get("machine_id") == machine_id]
        return list(reversed(rows[-limit:]))

    def insert_calibration(self, doc: dict) -> None:
        self.calibrations.append(dict(doc))

    def list_calibrations(self, action_id: Optional[str] = None, limit: int = 200) -> list[dict]:
        rows = [c for c in self.calibrations if action_id is None or c.get("action_id") == action_id]
        return list(reversed(rows[-limit:]))

    # ---- Audit Logs ----
    def audit_log(self, actor: str, action: str, detail: dict) -> None:
        self.audit.append({"ts": utcnow(), "actor": actor, "action": action, "detail": detail})

    def list_audit_logs(self, limit: int = 100) -> list[dict]:
        return [dict(a) for a in reversed(self.audit[-limit:])]


class MongoStore:
    kind = "mongo"

    def __init__(self, uri: str, db_name: str, retention_days: int):
        from pymongo import MongoClient, ASCENDING, DESCENDING
        self.client = MongoClient(uri, serverSelectionTimeoutMS=3000, tz_aware=True)
        self.db = self.client[db_name]
        self.db.machines.create_index([("machine_id", ASCENDING)], unique=True)
        self.db.machine_metrics.create_index([("machine_id", ASCENDING), ("timestamp", DESCENDING)])
        # Retention policy: MongoDB deletes raw metrics automatically.
        self.db.machine_metrics.create_index(
            [("timestamp", ASCENDING)], expireAfterSeconds=retention_days * 86400)
        self.db.baselines.create_index([("machine_id", ASCENDING)], unique=True)
        self.db.anomalies.create_index([("machine_id", ASCENDING), ("timestamp", DESCENDING)])
        self.db.anomalies.create_index(
            [("timestamp", ASCENDING)], expireAfterSeconds=retention_days * 86400)
        self.db.alerts.create_index([("alert_id", ASCENDING)], unique=True)
        self.db.alerts.create_index([("machine_id", ASCENDING), ("status", ASCENDING)])
        self.db.incidents.create_index([("incident_id", ASCENDING)], unique=True)
        self.db.incidents.create_index([("created_at", DESCENDING)])
        self.db.evidence.create_index([("evidence_id", ASCENDING)], unique=True)
        self.db.egress_audits.create_index([("machine_id", ASCENDING), ("timestamp", DESCENDING)])
        self.db.calibrations.create_index([("action_id", ASCENDING), ("timestamp", DESCENDING)])
        self.db.audit_logs.create_index([("ts", DESCENDING)])

    def ping(self) -> bool:
        try:
            self.client.admin.command("ping")
            return True
        except Exception:
            return False

    def create_machine(self, doc):
        self.db.machines.insert_one(dict(doc))

    def get_machine(self, machine_id):
        return self.db.machines.find_one({"machine_id": machine_id}, {"_id": 0})

    def list_machines(self):
        return list(self.db.machines.find({}, {"_id": 0}))

    def touch_machine(self, machine_id, when):
        self.db.machines.update_one({"machine_id": machine_id}, {"$set": {"last_seen": when}})

    def insert_metric(self, doc):
        self.db.machine_metrics.insert_one(dict(doc))

    def latest_metric(self, machine_id):
        return self.db.machine_metrics.find_one(
            {"machine_id": machine_id}, {"_id": 0}, sort=[("timestamp", -1)])

    def metric_history(self, machine_id, since, limit):
        cur = self.db.machine_metrics.find(
            {"machine_id": machine_id, "timestamp": {"$gte": since}}, {"_id": 0}
        ).sort("timestamp", -1).limit(limit)
        return list(reversed(list(cur)))

    def recent_metrics(self, machine_id: str, limit: int = 200) -> list[dict]:
        cur = self.db.machine_metrics.find(
            {"machine_id": machine_id}, {"_id": 0}
        ).sort("timestamp", -1).limit(limit)
        return list(reversed(list(cur)))

    def upsert_baseline(self, machine_id: str, doc: dict) -> None:
        self.db.baselines.update_one(
            {"machine_id": machine_id},
            {"$set": {"machine_id": machine_id, **doc}},
            upsert=True,
        )

    def get_baseline(self, machine_id: str) -> Optional[dict]:
        return self.db.baselines.find_one({"machine_id": machine_id}, {"_id": 0})

    def insert_anomaly(self, doc: dict) -> None:
        self.db.anomalies.insert_one(dict(doc))

    def list_anomalies(self, machine_id: Optional[str] = None, limit: int = 100) -> list[dict]:
        q: dict[str, Any] = {}
        if machine_id:
            q["machine_id"] = machine_id
        return list(self.db.anomalies.find(q, {"_id": 0}).sort("timestamp", -1).limit(limit))

    def create_alert(self, doc: dict) -> None:
        self.db.alerts.insert_one(dict(doc))

    def get_alert(self, alert_id: str) -> Optional[dict]:
        return self.db.alerts.find_one({"alert_id": alert_id}, {"_id": 0})

    def update_alert(self, alert_id: str, patch: dict) -> Optional[dict]:
        self.db.alerts.update_one({"alert_id": alert_id}, {"$set": patch})
        return self.get_alert(alert_id)

    def find_active_alert(self, machine_id: str, dedup_key: str) -> Optional[dict]:
        return self.db.alerts.find_one(
            {"machine_id": machine_id, "dedup_key": dedup_key, "status": {"$in": ["OPEN", "ACKNOWLEDGED"]}},
            {"_id": 0},
        )

    def list_alerts(
        self,
        status: Optional[str] = None,
        severity: Optional[str] = None,
        machine_id: Optional[str] = None,
        data_source: Optional[str] = None,
        limit: int = 200,
    ) -> list[dict]:
        q: dict[str, Any] = {}
        if status:
            q["status"] = status
        if severity:
            q["severity"] = severity
        if machine_id:
            q["machine_id"] = machine_id
        if data_source:
            q["data_source"] = data_source
        return list(self.db.alerts.find(q, {"_id": 0}).sort("updated_at", -1).limit(limit))

    def create_incident(self, doc: dict) -> None:
        self.db.incidents.insert_one(dict(doc))

    def get_incident(self, incident_id: str) -> Optional[dict]:
        return self.db.incidents.find_one({"incident_id": incident_id}, {"_id": 0})

    def update_incident(self, incident_id: str, patch: dict) -> Optional[dict]:
        self.db.incidents.update_one({"incident_id": incident_id}, {"$set": patch})
        return self.get_incident(incident_id)

    def list_incidents(self, machine_id: Optional[str] = None, limit: int = 100) -> list[dict]:
        q: dict[str, Any] = {}
        if machine_id:
            q["machine_id"] = machine_id
        return list(self.db.incidents.find(q, {"_id": 0}).sort("created_at", -1).limit(limit))

    def register_evidence(self, evidence_id: str, doc: dict) -> None:
        self.db.evidence.update_one(
            {"evidence_id": evidence_id},
            {"$set": {"evidence_id": evidence_id, **doc}},
            upsert=True,
        )

    def get_evidence(self, evidence_id: str) -> Optional[dict]:
        return self.db.evidence.find_one({"evidence_id": evidence_id}, {"_id": 0})

    def insert_egress_audit(self, doc: dict) -> None:
        self.db.egress_audits.insert_one(dict(doc))

    def list_egress_audits(self, machine_id: Optional[str] = None, limit: int = 100) -> list[dict]:
        q: dict[str, Any] = {}
        if machine_id:
            q["machine_id"] = machine_id
        return list(self.db.egress_audits.find(q, {"_id": 0}).sort("timestamp", -1).limit(limit))

    def insert_calibration(self, doc: dict) -> None:
        self.db.calibrations.insert_one(dict(doc))

    def list_calibrations(self, action_id: Optional[str] = None, limit: int = 200) -> list[dict]:
        q: dict[str, Any] = {}
        if action_id:
            q["action_id"] = action_id
        return list(self.db.calibrations.find(q, {"_id": 0}).sort("timestamp", -1).limit(limit))

    def audit_log(self, actor, action, detail):
        self.db.audit_logs.insert_one(
            {"ts": utcnow(), "actor": actor, "action": action, "detail": detail})

    def list_audit_logs(self, limit: int = 100) -> list[dict]:
        return list(self.db.audit_logs.find({}, {"_id": 0}).sort("ts", -1).limit(limit))


def build_store(settings):
    if settings.storage_backend == "memory":
        return MemoryStore()
    store = MongoStore(settings.mongodb_uri, settings.mongodb_db, settings.metrics_retention_days)
    if not store.ping():
        raise RuntimeError(
            "MongoDB unreachable at the configured MONGODB_URI. Start MongoDB or set "
            "STORAGE_BACKEND=memory for a non-persistent run.")
    return store
