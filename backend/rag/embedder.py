"""Lazy-loaded ONNX Runtime embedder for all-MiniLM-L6-v2 (zero PyTorch)."""

from __future__ import annotations

import gc
import logging
from pathlib import Path
from typing import Protocol

import numpy as np


logger = logging.getLogger(__name__)

DEFAULT_HF_REPO = "sentence-transformers/all-MiniLM-L6-v2"
PREFERRED_ONNX_FILES = (
    "onnx/model_qint8_avx512_vnni.onnx",
    "onnx/model_quint8_avx2.onnx",
    "onnx/model.onnx",
)


class TextEmbedder(Protocol):
    """Protocol allowing deterministic mock embedders in automated tests."""

    model_name: str

    @property
    def is_loaded(self) -> bool: ...

    def embed(self, texts: list[str], batch_size: int = 16) -> np.ndarray: ...

    def unload(self) -> None: ...


class OnnxMiniLMEmbedder:
    """CPU-only ONNX Runtime wrapper for sentence-transformers/all-MiniLM-L6-v2.

    Avoids PyTorch and transformers completely. Loads model files lazily on
    first call to embed() and supports explicit unload() for LOW_MEMORY_MODE.
    """

    def __init__(
        self,
        model_name: str = "all-MiniLM-L6-v2",
        repo_id: str = DEFAULT_HF_REPO,
        cache_dir: Path | None = None,
        max_length: int = 256,
        intra_op_threads: int = 2,
    ) -> None:
        self.model_name = model_name
        self.repo_id = repo_id
        self.cache_dir = cache_dir
        self.max_length = max_length
        self.intra_op_threads = intra_op_threads
        self._session = None
        self._tokenizer = None
        self._input_names: set[str] = set()
        self.onnx_variant: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._session is not None and self._tokenizer is not None

    def _download_artifacts(self) -> tuple[str, str]:
        from huggingface_hub import hf_hub_download

        kwargs = {"cache_dir": str(self.cache_dir)} if self.cache_dir else {}
        tokenizer_path = hf_hub_download(repo_id=self.repo_id, filename="tokenizer.json", **kwargs)

        # Prefer compact quantized ONNX model for 8 GB RAM compatibility.
        model_path = None
        for candidate in ("onnx/model_quint8_avx2.onnx", "onnx/model.onnx"):
            try:
                model_path = hf_hub_download(repo_id=self.repo_id, filename=candidate, **kwargs)
                self.onnx_variant = candidate
                break
            except Exception as exc:
                logger.debug("ONNX candidate %s unavailable: %s", candidate, exc)
                continue

        if model_path is None:
            raise RuntimeError(f"Could not download an ONNX model file from {self.repo_id}.")
        return model_path, tokenizer_path

    def load(self) -> None:
        """Lazily load tokenizer and CPU ONNX Runtime session."""
        if self.is_loaded:
            return
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model_path, tokenizer_path = self._download_artifacts()

        tokenizer = Tokenizer.from_file(tokenizer_path)
        tokenizer.enable_truncation(max_length=self.max_length)
        tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = self.intra_op_threads
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        session = ort.InferenceSession(
            model_path,
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self._tokenizer = tokenizer
        self._session = session
        self._input_names = {inp.name for inp in session.get_inputs()}
        logger.info("Loaded ONNX embedder %s (%s)", self.model_name, self.onnx_variant)

    def embed(self, texts: list[str], batch_size: int = 16) -> np.ndarray:
        """Encode texts in small batches into L2-normalized float32 vectors."""
        if not texts:
            return np.zeros((0, 384), dtype=np.float32)

        self.load()
        assert self._session is not None and self._tokenizer is not None

        all_vecs: list[np.ndarray] = []
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            encodings = self._tokenizer.encode_batch(batch)
            input_ids = np.array([enc.ids for enc in encodings], dtype=np.int64)
            attention_mask = np.array([enc.attention_mask for enc in encodings], dtype=np.int64)

            feeds: dict[str, np.ndarray] = {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
            }
            if "token_type_ids" in self._input_names:
                feeds["token_type_ids"] = np.array(
                    [enc.type_ids for enc in encodings], dtype=np.int64
                )

            token_embeddings = self._session.run(None, feeds)[0]
            mask_expanded = np.expand_dims(attention_mask, axis=-1).astype(np.float32)
            sum_embeddings = np.sum(token_embeddings * mask_expanded, axis=1)
            sum_mask = np.clip(mask_expanded.sum(axis=1), a_min=1e-9, a_max=None)
            pooled = (sum_embeddings / sum_mask).astype(np.float32)

            norms = np.linalg.norm(pooled, axis=1, keepdims=True)
            norms = np.clip(norms, a_min=1e-9, a_max=None)
            all_vecs.append(pooled / norms)

        return np.vstack(all_vecs).astype(np.float32)

    def unload(self) -> None:
        """Release ONNX Runtime session and tokenizer memory immediately."""
        if self._session is not None or self._tokenizer is not None:
            self._session = None
            self._tokenizer = None
            self._input_names.clear()
            gc.collect()
            logger.info("Unloaded ONNX embedder %s", self.model_name)
