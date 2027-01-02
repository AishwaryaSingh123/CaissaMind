"""
PostgreSQL/SQLite opening-tree and blunder lookup service (replaces Neo4j).

TECHNICAL: Uses canonical FEN (first 4 fields) as unique node key so move-order
transpositions merge naturally into a DAG via opening_edges. Indexed per-user
blunders in opening_blunders attach directly to each canonical node.

Wave: 3 | Relational opening tree + blunder correlation
"""

from __future__ import annotations

from typing import Any

import chess
from sqlalchemy.orm import Session

from backend.models.opening_tree import OpeningBlunder, OpeningEdge, OpeningNode


def canonical_fen(fen: str) -> str:
    """Returns canonical 4-field FEN (board, turn, castling, en-passant)."""
    board = chess.Board(fen)
    return " ".join(board.fen().split()[:4])


def get_or_create_node(
    db: Session,
    fen: str,
    *,
    eco: str | None = None,
    name: str = "Unknown Position",
    path: str = "root",
    depth: int = 0,
) -> OpeningNode:
    cfen = canonical_fen(fen)
    node = db.query(OpeningNode).filter(OpeningNode.position_fen == cfen).first()
    if node is not None:
        return node
    node = OpeningNode(position_fen=cfen, eco=eco, name=name, path=path, depth=depth)
    db.add(node)
    db.flush()
    return node


def add_opening_transition(
    db: Session,
    parent_fen: str,
    san: str,
    *,
    eco: str | None = None,
    child_name: str | None = None,
    games_count: int = 1,
    avg_eval_cp: float | None = None,
) -> OpeningEdge:
    """Adds a legal SAN transition from parent_fen to its canonical child position."""
    board = chess.Board(parent_fen)
    move = board.parse_san(san)
    parent = get_or_create_node(db, parent_fen)
    board.push(move)
    child_fen = board.fen()
    child_path = f"{parent.path}.{san.replace('+', '').replace('#', '').replace('=', '_')}"
    child = get_or_create_node(
        db,
        child_fen,
        eco=eco or parent.eco,
        name=child_name or f"{parent.name} ({san})",
        path=child_path[:512],
        depth=parent.depth + 1,
    )
    edge = (
        db.query(OpeningEdge)
        .filter(OpeningEdge.parent_id == parent.id, OpeningEdge.san == san)
        .first()
    )
    if edge is None:
        edge = OpeningEdge(
            parent_id=parent.id,
            child_id=child.id,
            san=san,
            games_count=games_count,
            avg_eval_cp=avg_eval_cp,
        )
        db.add(edge)
    else:
        edge.games_count += games_count
        if avg_eval_cp is not None:
            edge.avg_eval_cp = avg_eval_cp
    db.commit()
    db.refresh(edge)
    return edge


def record_opening_blunder(
    db: Session,
    user_id: int,
    fen: str,
    blunder_move: str,
    best_move: str,
    eval_drop_cp: int,
    *,
    game_id: int | None = None,
    eco: str | None = None,
    opening_name: str = "Unknown Position",
) -> OpeningBlunder:
    node = get_or_create_node(db, fen, eco=eco, name=opening_name)
    blunder = OpeningBlunder(
        node_id=node.id,
        user_id=user_id,
        game_id=game_id,
        blunder_move=blunder_move,
        best_move=best_move,
        eval_drop_cp=eval_drop_cp,
    )
    db.add(blunder)
    db.commit()
    db.refresh(blunder)
    return blunder


def lookup_opening_tree(
    db: Session,
    fen: str,
    user_id: int,
    *,
    max_depth: int = 2,
) -> dict[str, Any]:
    """Returns canonical node, outgoing move continuations (BFS), and user's blunders."""
    cfen = canonical_fen(fen)
    node = db.query(OpeningNode).filter(OpeningNode.position_fen == cfen).first()
    if node is None:
        return {
            "found": False,
            "canonicalFen": cfen,
            "node": None,
            "continuations": [],
            "userBlunders": [],
        }

    edges = (
        db.query(OpeningEdge)
        .filter(OpeningEdge.parent_id == node.id)
        .order_by(OpeningEdge.games_count.desc())
        .all()
    )
    child_ids = [e.child_id for e in edges]
    child_map = (
        {n.id: n for n in db.query(OpeningNode).filter(OpeningNode.id.in_(child_ids)).all()}
        if child_ids
        else {}
    )

    # Collect descendant node ids up to max_depth (cycle-safe) for blunder aggregation
    visited: set[int] = {node.id}
    frontier: list[int] = [node.id]
    for _ in range(max(0, max_depth)):
        if not frontier:
            break
        next_edges = db.query(OpeningEdge).filter(OpeningEdge.parent_id.in_(frontier)).all()
        next_frontier: list[int] = []
        for ne in next_edges:
            if ne.child_id not in visited:
                visited.add(ne.child_id)
                next_frontier.append(ne.child_id)
        frontier = next_frontier

    blunders = (
        db.query(OpeningBlunder)
        .filter(OpeningBlunder.user_id == user_id, OpeningBlunder.node_id.in_(list(visited)))
        .order_by(OpeningBlunder.eval_drop_cp.desc())
        .limit(20)
        .all()
    )

    return {
        "found": True,
        "canonicalFen": cfen,
        "node": {
            "id": node.id,
            "eco": node.eco,
            "name": node.name,
            "path": node.path,
            "depth": node.depth,
        },
        "continuations": [
            {
                "san": e.san,
                "gamesCount": e.games_count,
                "avgEvalCp": e.avg_eval_cp,
                "targetFen": child_map[e.child_id].position_fen if e.child_id in child_map else None,
                "targetName": child_map[e.child_id].name if e.child_id in child_map else None,
            }
            for e in edges
        ],
        "userBlunders": [
            {
                "id": b.id,
                "nodeId": b.node_id,
                "blunderMove": b.blunder_move,
                "bestMove": b.best_move,
                "evalDropCp": b.eval_drop_cp,
                "gameId": b.game_id,
                "createdAt": b.created_at.isoformat(),
            }
            for b in blunders
        ],
    }
