# CaissaMinds ML Data Card — Part B

## Source Archive
- **Dataset:** Lichess Open Database — Standard Rated Games
- **URL:** `https://database.lichess.org/standard/lichess_db_standard_rated_2013-01.pgn.zst`
- **Month:** `2013-01`
- **Licence:** Creative Commons CC0 1.0 Universal (Public Domain Dedication) — verified from `https://database.lichess.org/`
- **Archive size:** `17,761,302` bytes
- **Archive SHA-256:** `aa40b3671fa3cf1072eb182892cd90b0e1e003a4a5943492f64b77e7f3fd1635`
- **Storage:** Local only under gitignored `ml/data/` (never committed)

## Labelling Spec
- **Engine:** Local `bin/stockfish.exe` (`103,046,300` bytes)
- **Perspective & target:** Side-to-move POV (`score.pov(board.turn)`), forced mate → exact `±10000 cp`, clipped to `[-1500, +1500] cp`, scaled via `y = tanh(cp / 400.0) ∈ [-1, 1]`
- **Model architecture (unchanged `CMW1` contract):** `ChessEvalMLP` (`780 -> 256 -> 32 -> 1`, ReLU/ReLU/tanh, `208,193` params, `832,804` bytes)
- **Split method:** Deterministic game-level split (`80/10/10`, `seed=42`) followed by cross-split `canonical_fen_key` deduplication (`0` shared `game_id`s or `fen_key`s across splits)

---

## Run 1 — 2,000-Position Pilot (`depth = 8`)
- **Games:** `400` read → `254` unique games (`max_positions_per_game = 8`, `min_ply = 8`)
- **Split sizes:** `train = 1,636`, `val = 196`, `test = 168` (`zero_leakage = True`)
- **Labelling:** `1` thread, `depth = 8`, `10.11 s` (`197.89 pos/s`), `mate_count = 70`, `y_mean = 0.044604`, `y_std = 0.682937`
- **Training:** `Adam(lr=1e-3)`, `epochs = 25`, `batch_size = 64`, `3.74 s`, `best_val_mse = 0.304634`
- **Untouched test set (`n = 168`, units `y ∈ [-1, 1]`):**

| Model | MAE ↓ | RMSE ↓ | Sign Accuracy ↑ | Spearman ↑ |
| --- | ---: | ---: | ---: | ---: |
| Material baseline | **0.333062** | **0.461002** | 0.547619 | **0.788578** |
| Linear baseline | 0.448906 | 0.582848 | 0.755952 | 0.614870 |
| `ChessEvalMLP` | 0.412794 | 0.590355 | **0.797619** | 0.627282 |

---

## Run 2 — 50,000-Position Scaled Run (`depth = 12`)
- **Games:** `12,000` read → `8,451` unique games (`max_positions_per_game = 6`, `min_ply = 8`)
- **Split sizes:** `train = 40,032`, `val = 5,027`, `test = 4,941` (`zero_leakage = True`)
- **Labelling:** `6` single-threaded Stockfish workers (`Hash = 64`), `depth = 12`, `252.80 s` (**`197.78 pos/s`**), `mate_count = 1,622`, `y_mean = 0.049961`, `y_std = 0.677881`
- **Training:** `AdamW(lr=1e-3, weight_decay=1e-4)` + `CosineAnnealingLR`, `epochs = 30`, `batch_size = 256`, `25.87 s`, `best_val_mse = 0.173762` (`best_epoch = 6`)
- **Artifacts (gitignored):** `ml/data/scaled_50k_d12/eval_model.cmw` (`832,804` bytes), `ml/data/scaled_50k_d12/parity_1000.jsonl` (1,000 untouched test positions for Part C parity)
- **Untouched test set (`n = 4,941`, units `y ∈ [-1, 1]`):**

| Model | MAE ↓ | RMSE ↓ | Sign Accuracy ↑ | Spearman ↑ |
| --- | ---: | ---: | ---: | ---: |
| Material baseline | 0.317701 | 0.452473 | 0.518721 | 0.750072 |
| Linear baseline | 0.354609 | 0.459113 | 0.780814 | 0.756544 |
| **`ChessEvalMLP`** | **0.294142** | **0.423748** | **0.787492** | **0.775897** |

## Honest Interpretation
- Scaling from `2,000` (`depth=8`) to `50,000` (`depth=12`) positions cut `best_val_mse` from **`0.3046` → `0.1738`** and flipped the result: **`ChessEvalMLP` now beats both `MaterialBaseline` and `LinearBaseline` on every single metric** (`MAE`, `RMSE`, `sign_accuracy`, and `spearman`) without changing the `CMW1` contract.
- Early stopping selected **epoch 6** (`val_mse` drifted to `0.1895` by epoch 30), indicating that a larger corpus (e.g., 150k–250k positions from a recent Lichess month) or stronger regularization would yield further gains.
- **Caveat:** `2013-01` contains early-era Lichess games.
