"""Binary .cmw weight export/loader and ONNX export (contracts.md §2)."""

from __future__ import annotations

import inspect
import math
import struct
from pathlib import Path

import numpy as np
import torch

from ml.encoding import INPUT_SIZE
from ml.model import ChessEvalMLP, HIDDEN1_SIZE, HIDDEN2_SIZE, OUTPUT_SIZE

CMW_MAGIC = b"CMW1"
CMW_VERSION = 1
CMW_ACTIVATION_ID = 1  # ReLU, ReLU, tanh
CMW_HEADER_FORMAT = "<4sIIIIIII"  # 32 bytes
CMW_HEADER_SIZE = struct.calcsize(CMW_HEADER_FORMAT)
CMW_EXPECTED_FLOATS = (
    HIDDEN1_SIZE * INPUT_SIZE
    + HIDDEN1_SIZE
    + HIDDEN2_SIZE * HIDDEN1_SIZE
    + HIDDEN2_SIZE
    + OUTPUT_SIZE * HIDDEN2_SIZE
    + OUTPUT_SIZE
)
CMW_EXPECTED_FILE_SIZE = CMW_HEADER_SIZE + CMW_EXPECTED_FLOATS * 4  # 832,804 bytes


def export_cmw(model: ChessEvalMLP, output_path: str | Path) -> Path:
    """Write model parameters to little-endian CMW1 binary format."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    tensors = [
        model.fc1.weight.detach().cpu().numpy().astype("<f4", copy=False).reshape(-1),
        model.fc1.bias.detach().cpu().numpy().astype("<f4", copy=False).reshape(-1),
        model.fc2.weight.detach().cpu().numpy().astype("<f4", copy=False).reshape(-1),
        model.fc2.bias.detach().cpu().numpy().astype("<f4", copy=False).reshape(-1),
        model.fc3.weight.detach().cpu().numpy().astype("<f4", copy=False).reshape(-1),
        model.fc3.bias.detach().cpu().numpy().astype("<f4", copy=False).reshape(-1),
    ]
    payload = np.concatenate(tensors)
    if payload.size != CMW_EXPECTED_FLOATS:
        raise ValueError(f"Unexpected tensor element count: {payload.size} != {CMW_EXPECTED_FLOATS}")
    if not np.all(np.isfinite(payload)):
        raise ValueError("Model weights contain NaN or Inf values.")

    header = struct.pack(
        CMW_HEADER_FORMAT,
        CMW_MAGIC,
        CMW_VERSION,
        INPUT_SIZE,
        HIDDEN1_SIZE,
        HIDDEN2_SIZE,
        OUTPUT_SIZE,
        CMW_ACTIVATION_ID,
        0,
    )
    with path.open("wb") as fh:
        fh.write(header)
        fh.write(payload.tobytes())
    return path


def load_cmw(input_path: str | Path) -> ChessEvalMLP:
    """Load and strictly validate a CMW1 binary weight file."""
    path = Path(input_path)
    raw = path.read_bytes()
    if len(raw) < CMW_HEADER_SIZE:
        raise ValueError("CMW file is shorter than 32-byte header.")
    magic, version, in_sz, h1_sz, h2_sz, out_sz, act_id, _reserved = struct.unpack_from(
        CMW_HEADER_FORMAT, raw, 0
    )
    if magic != CMW_MAGIC:
        raise ValueError(f"Invalid CMW magic: {magic!r}")
    if version != CMW_VERSION:
        raise ValueError(f"Unsupported CMW version: {version}")
    if (in_sz, h1_sz, h2_sz, out_sz) != (INPUT_SIZE, HIDDEN1_SIZE, HIDDEN2_SIZE, OUTPUT_SIZE):
        raise ValueError(f"Unexpected CMW dimensions: {(in_sz, h1_sz, h2_sz, out_sz)}")
    if act_id != CMW_ACTIVATION_ID:
        raise ValueError(f"Unsupported CMW activation_id: {act_id}")
    if len(raw) != CMW_EXPECTED_FILE_SIZE:
        raise ValueError(f"Unexpected CMW file size: {len(raw)} != {CMW_EXPECTED_FILE_SIZE}")

    arr = np.frombuffer(raw, dtype="<f4", offset=CMW_HEADER_SIZE)
    if not np.all(np.isfinite(arr)):
        raise ValueError("CMW weights contain NaN or Inf values.")

    model = ChessEvalMLP(in_sz, h1_sz, h2_sz)
    idx = 0
    with torch.no_grad():
        for tensor, shape in (
            (model.fc1.weight, (h1_sz, in_sz)),
            (model.fc1.bias, (h1_sz,)),
            (model.fc2.weight, (h2_sz, h1_sz)),
            (model.fc2.bias, (h2_sz,)),
            (model.fc3.weight, (out_sz, h2_sz)),
            (model.fc3.bias, (out_sz,)),
        ):
            size = math.prod(shape)
            tensor.copy_(torch.from_numpy(arr[idx : idx + size].copy()).reshape(shape))
            idx += size
    model.eval()
    return model


def write_synthetic_cmw(output_path: str | Path, seed: int = 42) -> tuple[Path, ChessEvalMLP]:
    """Generate a deterministic fixed-seed CMW file for tests (never commit it)."""
    gen = torch.Generator().manual_seed(seed)
    model = ChessEvalMLP()
    with torch.no_grad():
        for param in model.parameters():
            param.copy_(torch.randn(param.shape, generator=gen) * 0.05)
    model.eval()
    return export_cmw(model, output_path), model


def export_onnx(model: ChessEvalMLP, output_path: str | Path, opset_version: int = 17) -> Path:
    """Export ChessEvalMLP to ONNX format (requires `onnx` package)."""
    try:
        import onnx  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("ONNX export requires the `onnx` package (install requirements-ml.txt).") from exc

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    model.eval()
    dummy = torch.zeros((1, INPUT_SIZE), dtype=torch.float32)
    export_kwargs = {
        "input_names": ["features"],
        "output_names": ["score"],
        "dynamic_axes": {"features": {0: "batch"}, "score": {0: "batch"}},
        "opset_version": opset_version,
    }
    if "dynamo" in inspect.signature(torch.onnx.export).parameters:
        export_kwargs["dynamo"] = False
    torch.onnx.export(model, dummy, str(path), **export_kwargs)
    return path
