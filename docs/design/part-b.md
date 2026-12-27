# Part B Design — PyTorch Chess Position Evaluator

Branch: `feat/nn-evaluator`
Status: **DRAFT — awaiting approval** (no code written yet)
Owner folder: `ml/` (requirements: `requirements-ml.txt`, CI: `.github/workflows/ci-ml.yml`, tests: `tests/ml/`)
Shared contract: [contracts.md](./contracts.md)

---

## 1. Goal & Scope
Train a small, readable PyTorch MLP position evaluator on Stockfish-labelled positions from the Lichess open game database, compare it honestly against two simple baselines, export both ONNX and the `.cmw` binary weight file for Part C, and expose it behind an experimental FastAPI endpoint.

**In scope:**
- **Dataset:** Lichess open standard rated games database (`https://database.lichess.org/` — verify and record exact month and **CC0 1.0** licence in `ml/data_card.md` when downloading). **Never commit datasets or `.pgn`/`.zst`/`.parquet`/`.cmw`/`.onnx` artifacts.**
- **Pilot first:** Start with a **2,000-position pilot** sampled across distinct games before scaling to a larger set (e.g., 50k–100k positions).
- **Labelling:** Fixed Stockfish depth (e.g., `depth=8` for pilot, configurable via CLI) using existing `bin/stockfish.exe` / `STOCKFISH_PATH`. Score always recorded from the **side to move's perspective** (`score.pov(board.turn)`).
- **Split rule:** Split **by game ID** (train/val/test, e.g. `80/10/10`), then deduplicate positions by normalized board FEN across splits so **zero positions are shared** between train, val, and test.
- **Encoding & network (exact match to [contracts.md](./contracts.md)):**
  - `INPUT_SIZE = 780` (`768` piece-square + `4` castling + `8` en passant one-hot **only when `board.has_legal_en_passant()` is True**), side-to-move view (if Black to move: mirror rank `r -> 7 - r`, swap piece colors).
  - Target: mate → `±10000 cp`, clip to `[-1500, +1500] cp`, scale `y = tanh(cp_clipped / 400.0)` ∈ `[-1, +1]`.
  - MLP: `780 -> 256 (ReLU) -> 32 (ReLU) -> 1 (tanh)`.
- **Baselines (same target `y`, same game split, same metrics):**
  1. **Material count baseline:** Standard piece values (`P=1, N=3, B=3, R=5, Q=9`) from side-to-move view, mapped through a single fitted scale factor `tanh(alpha * mat_diff)`.
  2. **Linear model baseline:** Ridge regression (or `Linear(780, 1)` + `tanh`) on the exact same `780`-dim features and target `y`.
- **Evaluation metrics on untouched test set:**
  - `MAE` and `RMSE` in **scaled target units `y ∈ [-1, +1]`** (primary comparison unit).
  - `sign_accuracy` (`sign(pred) == sign(y)`, with clear threshold/handling for exact `0.0`).
  - `spearman` rank correlation.
  - Report honestly even if the MLP barely beats or trails baselines!
- **Exports:**
  - ONNX model (`eval_model.onnx`, opset 17, verified against PyTorch with `onnxruntime`).
  - Binary `.cmw` weight file (`CMW1` header, exact **`832,804` bytes**, row-major `float32`, validated against header/size/no-NaN).
- **API Integration (Team 5, separate small commit to `backend/routers/analysis.py`):**
  - `GET /analysis/nn?fen=...` behind `NN_EVAL_ENABLED` (default `false`) and `NN_MODEL_PATH`.
  - Returns **`503`** when `NN_EVAL_ENABLED=false` **or** model file missing/unreadable.
  - Returns **`422`** on invalid FEN (or `len > _MAX_FEN_LEN`).
  - Rate-limited `@limiter.limit("120/minute")`, matching existing guest analysis endpoints.
  - Backend continues to start and pass all tests when `torch`/`onnxruntime` are **not** installed (lazy import only when enabled!).

**Out of scope:**
- Replacing Stockfish or existing `/analysis/engine` path.
- NNUE incremental accumulator training, self-play RL, GPU cluster training.
- Committing real datasets, `.onnx`, `.pt`, or `.cmw` files (including synthetic test `.cmw` files — always generated dynamically in tests!).

---

## 2. File Layout (`ml/` & `tests/ml/`)
```text
requirements-ml.txt          # Separate from backend/requirements.txt (torch, onnx, onnxruntime, numpy, scipy, python-chess, zstandard)
ml/
├── __init__.py
├── encoding.py              # Pure python-chess -> float32[780] encoder + sparse indices helper
├── labels.py                # Mate mapping, clipping, tanh scaling (side-to-move POV)
├── dataset.py               # Lichess PGN reader, game-level split, FEN dedup, Stockfish labeller CLI
├── model.py                 # ChessEvalMLP(780 -> 256 -> 32 -> 1) + baselines (material, linear)
├── train.py                 # Training loop, seed control, validation early-stop, metric reporting JSON
├── export.py                # Export .onnx + .cmw ("CMW1" 832,804 bytes) + synthetic test weight generator
└── runtime.py               # Lazy ONNX Runtime loader used by /analysis/nn (no torch needed at serving time!)
tests/ml/
├── test_encoding.py         # Start pos, mirroring symmetry, castling, legal vs non-legal EP, invalid FEN
├── test_leakage.py          # Game-level split + cross-split FEN dedup guarantees zero leakage
├── test_model_and_export.py # Tiny-batch overfit, ONNX parity, .cmw header/size/round-trip, corrupt checks
└── test_nn_endpoint.py      # /analysis/nn: feature off (503), missing model (503), invalid FEN (422), mocked ok (200)
```

---

## 3. Serving & Dependency Design
- `requirements-ml.txt` is **separate** from `backend/requirements.txt` so fresh backend clones stay fast and lightweight.
- `ml/runtime.py` uses **`onnxruntime`** (lazy import inside `load_session()`) rather than requiring full PyTorch at API runtime.
- `backend/routers/analysis.py` imports `ml/runtime.py` **only inside** `/analysis/nn` when `NN_EVAL_ENABLED=true`.
- Update `.gitignore` (small separate commit) to ignore `*.cmw`, `*.onnx`, `*.pt`, `*.zst`, and `ml/data/`.

---

## 4. Risks & Mitigations
| Risk | Mitigation |
|---|---|
| Train/test leakage (repeated openings or transpositions) | Split by game ID **before** extracting positions, then deduplicate normalized FENs across splits (enforced by unit test). |
| Perspective bug (White vs Black sign flip) | `score.pov(board.turn)` + vertical rank mirror & color swap; unit test verifies `encode(mirror(board)) == encode(board)` and negated eval on mirrored positions. |
| En passant encoding mismatch with Part C | Set `772 + ep_file` **only** when `board.has_legal_en_passant()` is `True`; test both a double push *without* legal capture (all zeros) and *with* legal capture (single `1.0`). |
| Large files or datasets accidentally committed | Add `ml/data/`, `*.cmw`, `*.onnx`, `*.pt`, `*.zst` to `.gitignore`; generate test weights dynamically in `tmp_path`. |
| PyTorch / Python 3.14 wheel availability | Check exact `cp314-win_amd64` wheel support for `torch`, `onnx`, `onnxruntime` **before** pinning `requirements-ml.txt`; run training/CI on Python 3.12 if needed. |
| Slow Stockfish labelling on CPU | Pilot 2,000 positions at fixed `depth=8` first, measure positions/sec, then decide scale target. |
| Model barely beats baselines | Report exact `MAE`, `RMSE`, `sign_accuracy`, and `spearman` for material, linear, and MLP on the untouched test set with zero cherry-picking. |

---

## 5. Test Plan (for Testing Team Gate)
1. **Encoding:** Starting position exact active indices (`32` pieces + `4` castling + `0` EP = `36` non-zeros); Black-to-move mirror identity; legal EP vs double-push-no-capture EP; invalid FEN raises `ValueError`.
2. **Labels:** `+M3 -> +10000 -> tanh(1500/400)`, `-M2 -> -10000 -> tanh(-1500/400)`, `0 cp -> 0.0`, side-to-move POV.
3. **Leakage:** Synthetic multi-game PGN with shared opening positions verifies game-level split + zero cross-split FEN overlap.
4. **Tiny-batch overfit:** MLP drives MSE on 8 fixed positions near `0.0` within a small number of epochs.
5. **ONNX & `.cmw` export:** PyTorch vs ONNX Runtime max abs diff `< 1e-5` on 64 random boards; `.cmw` file size exactly `832,804` bytes, magic `"CMW1"`, zero `NaN`/`Inf`.
6. **Endpoint:** `NN_EVAL_ENABLED=false` → `503`; enabled with missing `NN_MODEL_PATH` → `503`; invalid FEN → `422`; valid mocked runtime → `200` with contract schema and `experimental: true`.
7. **Baseline comparison:** Material, linear, and MLP evaluated on the exact same untouched test split and `y` target.
8. **Mutation check (Testing Team):** Flip Black color-swap (or remove `has_legal_en_passant()` check) and confirm the matching test fails, then restore.
