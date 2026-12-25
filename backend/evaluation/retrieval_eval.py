"""Retrieval evaluation metrics (Precision@K, Recall@K, MRR) against isolated ground truth."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from backend.rag.embedder import TextEmbedder
from backend.rag.service import search_documents
from backend.schemas.rag import SearchMode


def build_scenario_query(scenario: dict[str, Any]) -> str:
    """Build a realistic incident query without leaking expected DOC-xxx IDs."""
    category = scenario["incident_category"].replace("_", " ")
    service = scenario["primary_service"].replace("-", " ")
    corp = scenario["primary_corporate_id"]
    return f"Investigate {category} errors affecting {corp} in {service} and identify remediation steps"


def evaluate_retrieval_modes(
    db: Session,
    ground_truth_path: Path,
    modes: tuple[SearchMode, ...] = ("fts", "semantic", "hybrid"),
    k_values: tuple[int, ...] = (1, 3, 5),
    embedder: TextEmbedder | None = None,
    index_dir: Path | None = None,
) -> dict[str, Any]:
    """Evaluate retrieval quality across scenarios using isolated ground_truth.json."""
    gt = json.loads(ground_truth_path.read_text(encoding="utf-8"))
    scenarios = gt["scenarios"]
    max_k = max(k_values)

    results_by_mode: dict[str, Any] = {}
    for mode in modes:
        per_k_precision: dict[int, list[float]] = {k: [] for k in k_values}
        per_k_recall: dict[int, list[float]] = {k: [] for k in k_values}
        reciprocal_ranks: list[float] = []
        latencies_ms: list[float] = []

        for scn in scenarios:
            relevant_docs = set(scn["relevant_doc_ids"])
            query = build_scenario_query(scn)
            resp = search_documents(
                db=db,
                query=query,
                mode=mode,
                top_k=max(max_k * 2, 10),
                embedder=embedder,
                index_dir=index_dir,
                unload_after=False,  # Keep loaded across eval loop, unload once at end.
            )
            latencies_ms.append(resp.latency_ms)

            # Deduplicate retrieved doc_ids while preserving rank order.
            ranked_docs: list[str] = []
            for item in resp.results:
                if item.doc_id not in ranked_docs:
                    ranked_docs.append(item.doc_id)

            rr = 0.0
            for rank_idx, doc_id in enumerate(ranked_docs, start=1):
                if doc_id in relevant_docs:
                    rr = 1.0 / rank_idx
                    break
            reciprocal_ranks.append(rr)

            for k in k_values:
                top_docs = ranked_docs[:k]
                hits = sum(1 for d in top_docs if d in relevant_docs)
                per_k_precision[k].append(hits / k)
                per_k_recall[k].append(hits / max(1, len(relevant_docs)))

        results_by_mode[mode] = {
            "queries_evaluated": len(scenarios),
            "mrr": round(sum(reciprocal_ranks) / max(1, len(reciprocal_ranks)), 4),
            "avg_latency_ms": round(sum(latencies_ms) / max(1, len(latencies_ms)), 2),
            "metrics_by_k": {
                f"@{k}": {
                    "precision": round(sum(per_k_precision[k]) / max(1, len(per_k_precision[k])), 4),
                    "recall": round(sum(per_k_recall[k]) / max(1, len(per_k_recall[k])), 4),
                }
                for k in k_values
            },
        }

    if embedder is not None:
        embedder.unload()

    return {
        "scenario_count": len(scenarios),
        "k_values": list(k_values),
        "modes": results_by_mode,
    }
