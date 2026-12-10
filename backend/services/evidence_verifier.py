"""Deterministic Evidence-Grounding Verifier (Addendum C.1).

Every AI conclusion (hypothesis and reasoning-trace step) must cite stored
evidence IDs. This deterministic checker resolves each cited ID against the
authoritative store and rejects uncited or unresolvable (hallucinated) claims.
"""
from __future__ import annotations

from typing import Any


def resolve_evidence_id(store: Any, evidence_id: str) -> bool:
    """Return True iff `evidence_id` exists in the authoritative store."""
    if not evidence_id or not isinstance(evidence_id, str):
        return False
    if store.get_evidence(evidence_id) is not None:
        return True
    if store.get_machine(evidence_id) is not None:
        return True
    if store.get_alert(evidence_id) is not None:
        return True
    return False


def verify_incident_grounding(store: Any, incident: dict[str, Any]) -> dict[str, Any]:
    """Deterministically verify that every hypothesis and trace step cites valid evidence."""
    hypotheses = incident.get("hypotheses") or []
    trace = incident.get("reasoning_trace") or []

    total_claims = 0
    verified_claims = 0
    uncited_claims: list[str] = []
    unresolvable_ids: list[str] = []
    all_cited: list[str] = []

    for idx, hyp in enumerate(hypotheses):
        total_claims += 1
        cited = list(hyp.get("cited_evidence_ids") or [])
        label = f"hypothesis[{idx}]: {hyp.get('cause', 'unknown')}"
        if not cited:
            uncited_claims.append(label)
            continue
        all_cited.extend(cited)
        bad = [eid for eid in cited if not resolve_evidence_id(store, eid)]
        if bad:
            unresolvable_ids.extend(bad)
        else:
            verified_claims += 1

    for idx, step in enumerate(trace):
        if step.get("status") == "error":
            continue
        total_claims += 1
        cited = list(step.get("cited_evidence_ids") or [])
        label = f"trace[{idx}] ({step.get('agent', 'unknown')})"
        if not cited:
            uncited_claims.append(label)
            continue
        all_cited.extend(cited)
        bad = [eid for eid in cited if not resolve_evidence_id(store, eid)]
        if bad:
            unresolvable_ids.extend(bad)
        else:
            verified_claims += 1

    hallucinated_count = len(uncited_claims) + len(unresolvable_ids)
    denom = max(total_claims, 1)
    rate = round(min(1.0, hallucinated_count / denom), 4)

    return {
        "grounded": len(uncited_claims) == 0 and len(unresolvable_ids) == 0 and total_claims > 0,
        "total_claims": total_claims,
        "verified_claims": verified_claims,
        "uncited_claims": uncited_claims,
        "unresolvable_ids": sorted(set(unresolvable_ids)),
        "cited_evidence_count": len(set(all_cited)),
        "hallucinated_evidence_rate": rate,
    }


def filter_ungrounded_hypotheses(store: Any, hypotheses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Reject any hypothesis whose cited evidence IDs are empty or unresolvable."""
    kept: list[dict[str, Any]] = []
    for h in hypotheses:
        cited = list(h.get("cited_evidence_ids") or [])
        if cited and all(resolve_evidence_id(store, eid) for eid in cited):
            kept.append(h)
    return kept
