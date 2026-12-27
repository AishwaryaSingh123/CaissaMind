"""Training loop and honest baseline comparison on the untouched test split."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

from ml.encoding import encode_position
from ml.export import export_cmw
from ml.labels import compute_metrics
from ml.model import ChessEvalMLP, LinearBaseline, MaterialBaseline


def encode_dataset(rows: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    x = np.stack([encode_position(r["fen"]) for r in rows]).astype(np.float32)
    y = np.asarray([float(r["target_y"]) for r in rows], dtype=np.float32)
    return x, y


def train_and_evaluate(
    rows: list[dict],
    *,
    output_dir: str | Path | None = None,
    epochs: int = 15,
    batch_size: int = 64,
    lr: float = 1e-3,
    seed: int = 42,
) -> dict[str, Any]:
    """Train Material, Linear, and ChessEvalMLP on train split and report untouched test metrics."""
    torch.manual_seed(seed)
    np.random.seed(seed)

    train_rows = [r for r in rows if r["split"] == "train"]
    val_rows = [r for r in rows if r["split"] == "val"]
    test_rows = [r for r in rows if r["split"] == "test"]
    if not train_rows or not val_rows or not test_rows:
        raise ValueError("Dataset must contain non-empty train, val, and test splits.")

    x_train, y_train = encode_dataset(train_rows)
    x_val, y_val = encode_dataset(val_rows)
    x_test, y_test = encode_dataset(test_rows)

    # Baselines on exact same target y and split
    material = MaterialBaseline().fit(x_train, y_train)
    linear = LinearBaseline().fit(x_train, y_train)

    model = ChessEvalMLP()
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    loss_fn = nn.MSELoss()
    loader = DataLoader(
        TensorDataset(torch.from_numpy(x_train), torch.from_numpy(y_train).unsqueeze(1)),
        batch_size=batch_size,
        shuffle=True,
    )

    best_val_loss = float("inf")
    best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
    val_x_t = torch.from_numpy(x_val)
    val_y_t = torch.from_numpy(y_val).unsqueeze(1)

    for _epoch in range(epochs):
        model.train()
        for bx, by in loader:
            optimizer.zero_grad()
            loss = loss_fn(model(bx), by)
            loss.backward()
            optimizer.step()
        model.eval()
        with torch.no_grad():
            v_loss = float(loss_fn(model(val_x_t), val_y_t).item())
        if v_loss < best_val_loss:
            best_val_loss = v_loss
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}

    model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        mlp_test_pred = model(torch.from_numpy(x_test)).squeeze(1).numpy()

    report: dict[str, Any] = {
        "splits": {"train": len(train_rows), "val": len(val_rows), "test": len(test_rows)},
        "target_units": "tanh(clip(cp_stm, -1500, 1500) / 400.0) in [-1, 1]",
        "material_baseline": compute_metrics(y_test, material.predict(x_test)),
        "linear_baseline": compute_metrics(y_test, linear.predict(x_test)),
        "mlp": compute_metrics(y_test, mlp_test_pred),
        "best_val_mse": round(best_val_loss, 6),
    }

    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        export_cmw(model, out / "eval_model.cmw")
        (out / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report
