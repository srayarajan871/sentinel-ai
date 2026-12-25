"""End-to-end Phase 4 investigation evaluation against isolated ground_truth.json."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import time
from typing import Any

from sqlalchemy.orm import Session

from backend.agents.workflow import run_investigation
from backend.core.ollama_client import LLMProvider
from backend.core.resource_monitor import capture_memory_snapshot
from backend.schemas.investigation import InvestigationRunRequest


def _macro_prf1(y_true: list[str], y_pred: list[str]) -> dict[str, float]:
    labels = sorted(set(y_true) | set(y_pred))
    precisions: list[float] = []
    recalls: list[float] = []
    f1s: list[float] = []
    for label in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == label and p == label)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != label and p == label)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == label and p != label)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        precisions.append(prec)
        recalls.append(rec)
        f1s.append(f1)
    n = max(1, len(labels))
    return {
        "accuracy": round(sum(1 for t, p in zip(y_true, y_pred) if t == p) / max(1, len(y_true)), 4),
        "macro_precision": round(sum(precisions) / n, 4),
        "macro_recall": round(sum(recalls) / n, 4),
        "macro_f1": round(sum(f1s) / n, 4),
    }


def evaluate_investigations(
    db: Session,
    ground_truth_path: Path,
    use_llm: bool = False,
    llm_provider: LLMProvider | None = None,
) -> dict[str, Any]:
    """Run all known ground-truth scenarios strictly without leaking labels into queries."""
    gt = json.loads(ground_truth_path.read_text(encoding="utf-8"))
    scenarios = gt["scenarios"]

    y_true: list[str] = []
    y_pred: list[str] = []
    tx_recalls: list[float] = []
    log_recalls: list[float] = []
    doc_recalls: list[float] = []
    latencies_ms: list[float] = []
    modes: Counter[str] = Counter()
    ungrounded_total = 0
    completed_count = 0
    per_scenario: list[dict[str, Any]] = []

    peak_rss = capture_memory_snapshot().process_rss_mb or 0.0

    for scn in scenarios:
        # Query exposes only corporate ID + observed tx_ids (mimicking an engineer ticket),
        # NEVER expected category, root cause, log refs, or doc IDs.
        corp = scn["primary_corporate_id"]
        tx_list = scn["affected_transaction_ids"]
        query = (
            f"Why are transactions associated with corporate ID {corp} "
            f"({', '.join(tx_list[:3])}) failing, and what is the probable root cause?"
        )
        req = InvestigationRunRequest(
            query=query,
            corporate_id=corp,
            tx_ids=tx_list,
            use_llm=use_llm,
            top_k_docs=3,
            max_tx_evidence=15,
            max_log_evidence=20,
        )
        t0 = time.perf_counter()
        report = run_investigation(db=db, request=req, llm_provider=llm_provider)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        latencies_ms.append(elapsed_ms)

        cur_rss = capture_memory_snapshot().process_rss_mb or 0.0
        peak_rss = max(peak_rss, cur_rss)

        completed_count += 1
        modes[report.synthesis_mode] += 1
        ungrounded_total += report.ungrounded_citations_stripped

        expected_cat = scn["incident_category"]
        pred_cat = report.error_category
        y_true.append(expected_cat)
        y_pred.append(pred_cat)

        exp_tx = set(tx_list)
        got_tx = set(report.affected_transaction_ids)
        tx_rec = len(exp_tx & got_tx) / max(1, len(exp_tx))
        tx_recalls.append(tx_rec)

        exp_logs = set(scn["relevant_log_refs"])
        got_logs = {l.log_ref_id for l in report.application_log_evidence if l.log_ref_id}
        log_rec = len(exp_logs & got_logs) / max(1, len(exp_logs))
        log_recalls.append(log_rec)

        exp_docs = set(scn["relevant_doc_ids"])
        got_docs = {d.doc_id for d in report.documentation_references}
        doc_rec = len(exp_docs & got_docs) / max(1, len(exp_docs))
        doc_recalls.append(doc_rec)

        per_scenario.append(
            {
                "scenario_id": scn["scenario_id"],
                "expected_category": expected_cat,
                "predicted_category": pred_cat,
                "correct": expected_cat == pred_cat,
                "confidence_score": report.confidence.score,
                "confidence_label": report.confidence.label,
                "tx_recall": round(tx_rec, 4),
                "log_recall": round(log_rec, 4),
                "doc_recall": round(doc_rec, 4),
                "synthesis_mode": report.synthesis_mode,
                "latency_ms": elapsed_ms,
            }
        )

    cls_metrics = _macro_prf1(y_true, y_pred)
    n = max(1, len(scenarios))
    return {
        "scenario_count": len(scenarios),
        "completion_rate": round(completed_count / n, 4),
        "synthesis_modes": dict(modes),
        "classification": cls_metrics,
        "evidence_attribution": {
            "avg_tx_id_recall": round(sum(tx_recalls) / n, 4),
            "avg_log_ref_recall": round(sum(log_recalls) / n, 4),
            "avg_doc_id_recall": round(sum(doc_recalls) / n, 4),
            "ungrounded_citations_stripped": ungrounded_total,
            "unsupported_claim_rate": round(ungrounded_total / n, 4),
        },
        "performance": {
            "avg_investigation_latency_ms": round(sum(latencies_ms) / n, 2),
            "peak_rss_mb": round(peak_rss, 2),
        },
        "per_scenario": per_scenario,
    }
