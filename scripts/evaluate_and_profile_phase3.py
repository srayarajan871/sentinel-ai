"""Evaluate Phase 3 RAG retrieval (FTS5, ONNX semantic, hybrid) and profile memory."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy.orm import sessionmaker

from backend.core.resource_monitor import capture_memory_snapshot
from backend.database.session import create_sqlite_engine, init_db
from backend.evaluation.retrieval_eval import evaluate_retrieval_modes
from backend.rag.embedder import OnnxMiniLMEmbedder
from backend.rag.service import build_vector_index, ingest_documents_directory


def run_phase3_eval_and_profile(
    docs_dir: Path,
    ground_truth_path: Path,
    index_dir: Path,
    output_json: Path,
    output_csv: Path,
    skip_onnx: bool = False,
) -> dict:
    baseline_mem = capture_memory_snapshot()

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "profile_phase3.db"
        engine = create_sqlite_engine(f"sqlite:///{db_path.as_posix()}")
        fts5_ok = init_db(engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

        try:
            with SessionLocal() as db:
                t0 = time.perf_counter()
                ingest_res = ingest_documents_directory(db, docs_dir)
                ingest_ms = round((time.perf_counter() - t0) * 1000, 2)
                post_ingest_mem = capture_memory_snapshot()

                modes: tuple = ("fts",)
                embedder = None
                index_build = None
                loaded_mem = None
                unloaded_mem = None

                if not skip_onnx:
                    embedder = OnnxMiniLMEmbedder(model_name="all-MiniLM-L6-v2")
                    index_build = build_vector_index(
                        db=db,
                        embedder=embedder,
                        index_dir=index_dir,
                        batch_size=16,
                        unload_after=False,
                    )
                    loaded_mem = capture_memory_snapshot()
                    modes = ("fts", "semantic", "hybrid")

                eval_results = evaluate_retrieval_modes(
                    db=db,
                    ground_truth_path=ground_truth_path,
                    modes=modes,
                    k_values=(1, 3, 5),
                    embedder=embedder,
                    index_dir=index_dir,
                )
                unloaded_mem = capture_memory_snapshot()

            with engine.begin() as conn:
                conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE);")
            db_size_kb = round(db_path.stat().st_size / 1024, 2)
        finally:
            engine.dispose()

    rss_vals = [
        m.process_rss_mb
        for m in (baseline_mem, post_ingest_mem, loaded_mem, unloaded_mem)
        if m is not None and m.process_rss_mb is not None
    ]

    result = {
        "phase": "phase_3_rag",
        "fts5_available": fts5_ok,
        "embedding_backend": "none_skipped" if skip_onnx else "onnx_runtime_cpu",
        "onnx_variant": embedder.onnx_variant if embedder else None,
        "vector_backend": "numpy_cosine",
        "documents": {
            "documents_received": ingest_res.ingestion_run.records_received,
            "documents_indexed": len(ingest_res.documents_indexed),
            "total_chunks_created": ingest_res.total_chunks_created,
            "errors": ingest_res.errors,
            "ingest_time_ms": ingest_ms,
            "sqlite_fts_db_size_kb": db_size_kb,
        },
        "vector_index": index_build.model_dump() if index_build else None,
        "memory_mb": {
            "baseline_rss_mb": baseline_mem.process_rss_mb,
            "post_doc_ingest_rss_mb": post_ingest_mem.process_rss_mb,
            "onnx_loaded_rss_mb": loaded_mem.process_rss_mb if loaded_mem else None,
            "post_unload_rss_mb": unloaded_mem.process_rss_mb if unloaded_mem else None,
            "peak_observed_rss_mb": max(rss_vals) if rss_vals else None,
        },
        "retrieval_evaluation": eval_results,
    }

    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(result, indent=2), encoding="utf-8")

    # Export flat CSV comparison table.
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["mode", "k", "precision_at_k", "recall_at_k", "mrr", "avg_latency_ms"])
        for mode_name, stats in eval_results["modes"].items():
            for k_label, km in stats["metrics_by_k"].items():
                writer.writerow(
                    [mode_name, k_label, km["precision"], km["recall"], stats["mrr"], stats["avg_latency_ms"]]
                )

    return result


def main() -> None:
    docs_dir = ROOT_DIR / "datasets" / "documentation"
    gt_path = ROOT_DIR / "datasets" / "generated" / "ground_truth.json"
    index_dir = ROOT_DIR / "datasets" / "rag_index"
    out_json = ROOT_DIR / "benchmarks" / "phase3_retrieval_eval.json"
    out_csv = ROOT_DIR / "benchmarks" / "phase3_retrieval_eval.csv"
    skip_onnx = "--fts-only" in sys.argv
    result = run_phase3_eval_and_profile(docs_dir, gt_path, index_dir, out_json, out_csv, skip_onnx=skip_onnx)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
