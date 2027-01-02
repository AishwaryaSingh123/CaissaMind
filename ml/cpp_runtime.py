"""In-process ctypes wrapper around libcm_inference.so (zero JSON/subprocess overhead)."""

from __future__ import annotations

import ctypes
import math
import os
from pathlib import Path
from typing import Any

import numpy as np

from ml.encoding import encode_position
from ml.labels import target_to_cp_approx

DEFAULT_LIB_PATH = "native/inference/build/libcm_inference.so"

_cached_lib: ctypes.CDLL | None = None
_cached_lib_path: str | None = None
_cached_handle: ctypes.c_void_p | None = None
_cached_model_key: tuple[str, float] | None = None


def _load_library(lib_path: str | None = None) -> ctypes.CDLL:
    global _cached_lib, _cached_lib_path
    resolved = lib_path or os.getenv("CM_INFER_LIB", DEFAULT_LIB_PATH)
    if _cached_lib is not None and _cached_lib_path == resolved:
        return _cached_lib
    if not Path(resolved).is_file():
        raise FileNotFoundError(f"C++ inference shared library not found at {resolved}.")
    lib = ctypes.CDLL(resolved)
    lib.cm_model_load.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t]
    lib.cm_model_load.restype = ctypes.c_void_p
    lib.cm_model_free.argtypes = [ctypes.c_void_p]
    lib.cm_model_free.restype = None
    lib.cm_model_has_avx2_fma.argtypes = []
    lib.cm_model_has_avx2_fma.restype = ctypes.c_int
    lib.cm_model_resolve_backend.argtypes = [ctypes.c_char_p]
    lib.cm_model_resolve_backend.restype = ctypes.c_char_p
    lib.cm_model_eval_sparse.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint16),
        ctypes.c_size_t,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_float),
    ]
    lib.cm_model_eval_sparse.restype = ctypes.c_int
    _cached_lib = lib
    _cached_lib_path = resolved
    return lib


class CppEvalEngine:
    """Managed handle wrapper for in-process CMW1 evaluation."""

    def __init__(self, cmw_path: str | Path, lib_path: str | None = None) -> None:
        self._lib = _load_library(lib_path)
        err_buf = ctypes.create_string_buffer(256)
        handle = self._lib.cm_model_load(str(cmw_path).encode("utf-8"), err_buf, len(err_buf))
        if not handle:
            raise RuntimeError(err_buf.value.decode("utf-8", errors="replace") or "Failed to load CMW1 model.")
        self._handle = ctypes.c_void_p(handle)

    def close(self) -> None:
        if getattr(self, "_handle", None):
            self._lib.cm_model_free(self._handle)
            self._handle = None

    def __del__(self) -> None:
        self.close()

    def resolve_backend(self, requested: str = "auto") -> str:
        return self._lib.cm_model_resolve_backend(requested.encode("utf-8")).decode("utf-8")

    def has_avx2_fma(self) -> bool:
        return bool(self._lib.cm_model_has_avx2_fma())

    def eval_indices(self, active_indices: np.ndarray, backend: str = "auto") -> float:
        arr = np.ascontiguousarray(active_indices, dtype=np.uint16)
        out = ctypes.c_float(0.0)
        ptr = arr.ctypes.data_as(ctypes.POINTER(ctypes.c_uint16)) if arr.size else ctypes.POINTER(ctypes.c_uint16)()
        rc = self._lib.cm_model_eval_sparse(
            self._handle,
            ptr,
            arr.size,
            backend.encode("utf-8"),
            ctypes.byref(out),
        )
        if rc != 0:
            raise ValueError(f"cm_model_eval_sparse rejected input or backend={backend!r} (rc={rc}).")
        return float(out.value)


def _get_cached_handle(cmw_path: Path, lib_path: str | None = None) -> tuple[ctypes.CDLL, ctypes.c_void_p]:
    global _cached_handle, _cached_model_key
    lib = _load_library(lib_path)
    mtime = cmw_path.stat().st_mtime
    key = (str(cmw_path.resolve()), mtime)
    if _cached_handle is not None and _cached_model_key == key:
        return lib, _cached_handle
    if _cached_handle is not None:
        lib.cm_model_free(_cached_handle)
        _cached_handle = None
    err_buf = ctypes.create_string_buffer(256)
    handle = lib.cm_model_load(str(cmw_path).encode("utf-8"), err_buf, len(err_buf))
    if not handle:
        raise RuntimeError(err_buf.value.decode("utf-8", errors="replace") or "Failed to load CMW1 model.")
    _cached_handle = ctypes.c_void_p(handle)
    _cached_model_key = key
    return lib, _cached_handle


def evaluate_fen_cpp(
    fen: str,
    cmw_path: str | None = None,
    *,
    lib_path: str | None = None,
    backend: str = "auto",
) -> dict[str, Any]:
    """Evaluate a FEN string in-process using libcm_inference.so."""
    resolved = cmw_path if cmw_path is not None else os.getenv("CM_CMW_PATH", "")
    if not resolved or not Path(resolved).is_file():
        raise FileNotFoundError("CMW1 model file is missing or CM_CMW_PATH is not configured.")
    lib, handle = _get_cached_handle(Path(resolved), lib_path=lib_path)
    features = encode_position(fen)
    active = np.ascontiguousarray(np.flatnonzero(features > 0.5), dtype=np.uint16)
    out = ctypes.c_float(0.0)
    ptr = active.ctypes.data_as(ctypes.POINTER(ctypes.c_uint16)) if active.size else ctypes.POINTER(ctypes.c_uint16)()
    rc = lib.cm_model_eval_sparse(handle, ptr, active.size, backend.encode("utf-8"), ctypes.byref(out))
    if rc != 0:
        raise RuntimeError(f"C++ inference failed with code {rc}.")
    score_norm = float(out.value)
    if not math.isfinite(score_norm):
        raise RuntimeError(f"C++ model returned non-finite score: {score_norm!r}")
    actual = lib.cm_model_resolve_backend(backend.encode("utf-8")).decode("utf-8")
    import chess

    board = chess.Board(fen)
    return {
        "fen": fen,
        "score_norm": round(score_norm, 6),
        "score_cp_approx": target_to_cp_approx(score_norm),
        "side_to_move": "white" if board.turn == chess.WHITE else "black",
        "model_version": "v1",
        "backend": f"cpp:{actual}",
        "experimental": True,
    }
