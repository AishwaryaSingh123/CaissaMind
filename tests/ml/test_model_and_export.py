"""Tests for ChessEvalMLP overfit, baselines, .cmw export/validation, and ONNX parity."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import chess
import numpy as np
import pytest
import torch

from ml.encoding import INPUT_SIZE, encode_position
from ml.export import (
    CMW_EXPECTED_FILE_SIZE,
    export_onnx,
    load_cmw,
    write_synthetic_cmw,
)
from ml.model import ChessEvalMLP, LinearBaseline, MaterialBaseline
from ml.train import train_and_evaluate


def test_tiny_batch_overfit() -> None:
    torch.manual_seed(0)
    fens = [
        chess.STARTING_FEN,
        "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
        "4k3/8/8/8/8/8/4Q3/4K3 w - - 0 1",
        "4k3/4q3/8/8/8/8/8/4K3 w - - 0 1",
        "4k3/8/8/8/8/8/4R3/4K3 w - - 0 1",
        "4k3/4r3/8/8/8/8/8/4K3 w - - 0 1",
        "4k3/8/8/8/8/8/4N3/4K3 w - - 0 1",
        "4k3/4n3/8/8/8/8/8/4K3 w - - 0 1",
    ]
    x = torch.from_numpy(np.stack([encode_position(f) for f in fens]))
    y = torch.tensor([[0.0], [0.05], [0.95], [-0.95], [0.85], [-0.85], [0.55], [-0.55]], dtype=torch.float32)

    model = ChessEvalMLP()
    opt = torch.optim.Adam(model.parameters(), lr=5e-3)
    loss_fn = torch.nn.MSELoss()
    for _ in range(120):
        opt.zero_grad()
        loss = loss_fn(model(x), y)
        loss.backward()
        opt.step()

    assert float(loss_fn(model(x), y).item()) < 0.01


def test_cmw_export_roundtrip_and_corruption_rejection(tmp_path: Path) -> None:
    cmw_path, orig = write_synthetic_cmw(tmp_path / "weights.cmw", seed=123)
    assert cmw_path.stat().st_size == CMW_EXPECTED_FILE_SIZE

    loaded = load_cmw(cmw_path)
    x = torch.from_numpy(encode_position(chess.STARTING_FEN).reshape(1, INPUT_SIZE))
    with torch.no_grad():
        assert torch.allclose(orig(x), loaded(x), atol=1e-7)

    # Wrong magic
    bad_magic = tmp_path / "bad_magic.cmw"
    raw = bytearray(cmw_path.read_bytes())
    raw[0:4] = b"NOPE"
    bad_magic.write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="magic"):
        load_cmw(bad_magic)

    # Truncated
    truncated = tmp_path / "truncated.cmw"
    truncated.write_bytes(cmw_path.read_bytes()[:-4])
    with pytest.raises(ValueError, match="size"):
        load_cmw(truncated)

    # NaN weight
    nan_file = tmp_path / "nan.cmw"
    raw_nan = bytearray(cmw_path.read_bytes())
    raw_nan[32:36] = np.float32("nan").tobytes()
    nan_file.write_bytes(bytes(raw_nan))
    with pytest.raises(ValueError, match="NaN"):
        load_cmw(nan_file)


def test_cmw_corruption_extra_cases(tmp_path: Path) -> None:
    import struct

    cmw_path, _ = write_synthetic_cmw(tmp_path / "base.cmw", seed=99)
    base_bytes = cmw_path.read_bytes()

    # Shorter than 32-byte header
    short = tmp_path / "short.cmw"
    short.write_bytes(b"CMW1" + b"\x00" * 10)
    with pytest.raises(ValueError, match="header"):
        load_cmw(short)

    # +1 trailing garbage byte
    extra = tmp_path / "extra.cmw"
    extra.write_bytes(base_bytes + b"\x00")
    with pytest.raises(ValueError, match="size"):
        load_cmw(extra)

    # Unsupported version
    bad_ver = tmp_path / "bad_ver.cmw"
    raw = bytearray(base_bytes)
    struct.pack_into("<I", raw, 4, 2)
    bad_ver.write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="version"):
        load_cmw(bad_ver)

    # Mismatched input_size dimension
    bad_dim = tmp_path / "bad_dim.cmw"
    raw = bytearray(base_bytes)
    struct.pack_into("<I", raw, 8, 768)
    bad_dim.write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="dimensions"):
        load_cmw(bad_dim)

    # Unsupported activation_id
    bad_act = tmp_path / "bad_act.cmw"
    raw = bytearray(base_bytes)
    struct.pack_into("<I", raw, 24, 9)
    bad_act.write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="activation"):
        load_cmw(bad_act)

    # +Inf / -Inf weight
    for val in (np.float32("inf"), np.float32("-inf")):
        inf_file = tmp_path / "inf.cmw"
        raw = bytearray(base_bytes)
        raw[32:36] = val.tobytes()
        inf_file.write_bytes(bytes(raw))
        with pytest.raises(ValueError, match="NaN|Inf"):
            load_cmw(inf_file)


def test_baselines_and_training_report_same_target(tmp_path: Path) -> None:
    rows = []
    specs = [
        ("4k3/8/8/8/8/8/4Q3/4K3 w - - 0 1", 0.95),
        ("4k3/4q3/8/8/8/8/8/4K3 w - - 0 1", -0.95),
        ("4k3/8/8/8/8/8/4R3/4K3 w - - 0 1", 0.85),
        ("4k3/4r3/8/8/8/8/8/4K3 w - - 0 1", -0.85),
        ("4k3/8/8/8/8/8/4B3/4K3 w - - 0 1", 0.55),
        ("4k3/4b3/8/8/8/8/8/4K3 w - - 0 1", -0.55),
        (chess.STARTING_FEN, 0.05),
        ("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", 0.02),
    ]
    for i, (fen, y) in enumerate(specs):
        split = "train" if i < 4 else ("val" if i < 6 else "test")
        rows.append({"game_id": i, "split": split, "fen": fen, "target_y": y})

    report = train_and_evaluate(rows, output_dir=tmp_path / "out", epochs=2, batch_size=2, seed=1)
    for key in ("material_baseline", "linear_baseline", "mlp"):
        assert set(report[key].keys()) == {"mae", "rmse", "sign_accuracy", "spearman", "count"}
        assert report[key]["count"] == 2
    assert (tmp_path / "out" / "eval_model.cmw").stat().st_size == CMW_EXPECTED_FILE_SIZE


def test_onnx_export_parity(tmp_path: Path) -> None:
    if importlib.util.find_spec("onnx") is None:
        pytest.fail("`onnx` package is missing; install requirements-ml.txt to verify ONNX parity.")
    import onnxruntime as ort

    _, model = write_synthetic_cmw(tmp_path / "tmp.cmw", seed=7)
    onnx_path = export_onnx(model, tmp_path / "model.onnx")

    x = np.stack([encode_position(chess.STARTING_FEN), encode_position("4k3/8/8/8/8/8/4Q3/4K3 w - - 0 1")])
    with torch.no_grad():
        pt_out = model(torch.from_numpy(x)).numpy()

    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    ort_out = session.run(None, {"features": x})[0]
    assert np.max(np.abs(pt_out - ort_out)) < 1e-5
