"""Safety Engine for remediation governance, blast-radius, and calibration risk budgets.

Default posture:
- OPERATING_MODE = "observe"
- REAL_REMEDIATION_ENABLED = False
Real machine remediation is NEVER executed unless OPERATING_MODE == "controlled",
REAL_REMEDIATION_ENABLED is True, the action is allowlisted, blast radius passes,
and an explicit operator approval is recorded. High model/rehearsal confidence
NEVER overrides a Safety Engine rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..simulation.calibration import get_calibration_summary

ACTION_CATALOG: dict[str, dict[str, Any]] = {
    "inspect_only": {
        "risk": "NONE",
        "reversible": True,
        "description": "Read-only diagnostic verification; makes no state changes.",
        "rollback": "No rollback required.",
    },
    "clear_temp_cache": {
        "risk": "LOW",
        "reversible": True,
        "description": "Purge temporary cache files / buffers to relieve RAM or disk pressure.",
        "rollback": "Caches repopulate automatically on demand.",
    },
    "rotate_logs": {
        "risk": "LOW",
        "reversible": True,
        "description": "Compress and rotate oversized application logs to free disk space.",
        "rollback": "Archived logs remain readable in rotated storage.",
    },
    "throttle_batch_job": {
        "risk": "MEDIUM",
        "reversible": True,
        "description": "Lower CPU/IO priority (nice/cgroups) of background batch workers.",
        "rollback": "Restore default cgroup/priority limits.",
    },
    "restart_noncritical_service": {
        "risk": "MEDIUM",
        "reversible": True,
        "description": "Gracefully restart a leaking or wedged worker service.",
        "rollback": "Service supervisor restores previous unit state.",
    },
    "scale_worker_pool": {
        "risk": "MEDIUM",
        "reversible": True,
        "description": "Shift load across healthy worker instances to relieve saturation.",
        "rollback": "Revert worker pool replica count.",
    },
    "quarantine_noisy_pod": {
        "risk": "HIGH",
        "reversible": True,
        "description": "Drain and isolate a misbehaving workload causing cascading contention.",
        "rollback": "Uncordon and re-admit workload after health verification.",
    },
}

_RISK_ORDER = {"NONE": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}


@dataclass(frozen=True)
class SafetyDecision:
    allowed_to_execute: bool
    execution_mode: str  # "DRY_RUN_ONLY" | "SIMULATED_EXECUTION" | "CONTROLLED_REAL_EXECUTION" | "BLOCKED"
    reason: str
    action_id: str
    risk: str
    blast_radius_pct: float
    requires_human_approval: bool
    calibration_risk_budget: str = "LOW"
    rehearsal_trust: float = 0.5

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed_to_execute": self.allowed_to_execute,
            "execution_mode": self.execution_mode,
            "reason": self.reason,
            "action_id": self.action_id,
            "risk": self.risk,
            "blast_radius_pct": self.blast_radius_pct,
            "requires_human_approval": self.requires_human_approval,
            "calibration_risk_budget": self.calibration_risk_budget,
            "rehearsal_trust": self.rehearsal_trust,
        }


class SafetyEngine:
    """Evaluates proposed remediation plans against mode, allowlist, blast radius, and calibration budget."""

    def __init__(self, max_blast_radius_pct: float = 40.0) -> None:
        self.max_blast_radius_pct = max_blast_radius_pct

    def evaluate(
        self,
        settings: Any,
        store: Any,
        machine: dict[str, Any],
        action_id: str,
        human_approved: bool = False,
        actor: str = "remediation-agent",
    ) -> SafetyDecision:
        cal = get_calibration_summary(store)
        budget = cal["tightened_risk_budget"]
        trust = cal["rehearsal_trust"]

        meta = ACTION_CATALOG.get(action_id)
        if meta is None:
            decision = SafetyDecision(
                allowed_to_execute=False,
                execution_mode="BLOCKED",
                reason=f"Action '{action_id}' is not in the Safety Engine allowlist.",
                action_id=action_id,
                risk="UNKNOWN",
                blast_radius_pct=100.0,
                requires_human_approval=True,
                calibration_risk_budget=budget,
                rehearsal_trust=trust,
            )
            store.audit_log(actor, "safety_blocked_unknown_action", decision.to_dict())
            return decision

        total_machines = max(len(store.list_machines()), 1)
        dependents = [
            m for m in store.list_machines() if m.get("host_machine_id") == machine["machine_id"]
        ]
        affected_count = 1 + len(dependents)
        blast_pct = round((affected_count / total_machines) * 100.0, 1)
        risk = meta["risk"]
        data_source = machine.get("data_source", "REAL")
        mode = settings.operating_mode

        if action_id == "inspect_only":
            return SafetyDecision(
                allowed_to_execute=True,
                execution_mode="DRY_RUN_ONLY",
                reason="Read-only inspection is always safe.",
                action_id=action_id,
                risk="NONE",
                blast_radius_pct=0.0,
                requires_human_approval=False,
                calibration_risk_budget=budget,
                rehearsal_trust=trust,
            )

        if blast_pct > self.max_blast_radius_pct and total_machines > 2 and risk == "HIGH":
            decision = SafetyDecision(
                allowed_to_execute=False,
                execution_mode="BLOCKED",
                reason=(
                    f"Blast radius {blast_pct}% exceeds safety cap {self.max_blast_radius_pct}% "
                    f"({affected_count}/{total_machines} machines affected)."
                ),
                action_id=action_id,
                risk=risk,
                blast_radius_pct=blast_pct,
                requires_human_approval=True,
                calibration_risk_budget=budget,
                rehearsal_trust=trust,
            )
            store.audit_log(actor, "safety_blocked_blast_radius", decision.to_dict())
            return decision

        if mode == "observe":
            return SafetyDecision(
                allowed_to_execute=False,
                execution_mode="DRY_RUN_ONLY",
                reason="OPERATING_MODE=observe: remediation execution is disabled; dry-run plan only.",
                action_id=action_id,
                risk=risk,
                blast_radius_pct=blast_pct,
                requires_human_approval=True,
                calibration_risk_budget=budget,
                rehearsal_trust=trust,
            )

        if data_source == "SIMULATED" and mode in ("simulate", "controlled"):
            # Tightened calibration risk budget restricts unapproved actions above budget
            exceeds_budget = _RISK_ORDER.get(risk, 3) > _RISK_ORDER.get(budget, 1)
            needs_approval = (risk == "HIGH" or exceeds_budget) and not human_approved
            if needs_approval:
                return SafetyDecision(
                    allowed_to_execute=False,
                    execution_mode="DRY_RUN_ONLY",
                    reason=(
                        f"Action risk ({risk}) exceeds tightened calibration risk budget ({budget}); "
                        "explicit human approval required."
                    ),
                    action_id=action_id,
                    risk=risk,
                    blast_radius_pct=blast_pct,
                    requires_human_approval=True,
                    calibration_risk_budget=budget,
                    rehearsal_trust=trust,
                )
            return SafetyDecision(
                allowed_to_execute=True,
                execution_mode="SIMULATED_EXECUTION",
                reason=f"Allowed on SIMULATED node under OPERATING_MODE={mode} (rehearsal_trust={trust}).",
                action_id=action_id,
                risk=risk,
                blast_radius_pct=blast_pct,
                requires_human_approval=False,
                calibration_risk_budget=budget,
                rehearsal_trust=trust,
            )

        # REAL machine path — never overridden by model/rehearsal confidence
        if mode != "controlled" or not settings.real_remediation_enabled:
            decision = SafetyDecision(
                allowed_to_execute=False,
                execution_mode="BLOCKED",
                reason=(
                    "Real-machine remediation is locked (requires OPERATING_MODE=controlled "
                    "and REAL_REMEDIATION_ENABLED=true)."
                ),
                action_id=action_id,
                risk=risk,
                blast_radius_pct=blast_pct,
                requires_human_approval=True,
                calibration_risk_budget=budget,
                rehearsal_trust=trust,
            )
            store.audit_log(actor, "safety_blocked_real_remediation", decision.to_dict())
            return decision

        if not human_approved:
            return SafetyDecision(
                allowed_to_execute=False,
                execution_mode="DRY_RUN_ONLY",
                reason="Real-machine remediation requires explicit operator approval.",
                action_id=action_id,
                risk=risk,
                blast_radius_pct=blast_pct,
                requires_human_approval=True,
                calibration_risk_budget=budget,
                rehearsal_trust=trust,
            )

        decision = SafetyDecision(
            allowed_to_execute=True,
            execution_mode="CONTROLLED_REAL_EXECUTION",
            reason="Approved under controlled mode with REAL_REMEDIATION_ENABLED=true.",
            action_id=action_id,
            risk=risk,
            blast_radius_pct=blast_pct,
            requires_human_approval=False,
            calibration_risk_budget=budget,
            rehearsal_trust=trust,
        )
        store.audit_log(actor, "safety_approved_controlled_action", decision.to_dict())
        return decision
