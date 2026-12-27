"""Offline chess/security packet simulations for the admin dashboard."""

from __future__ import annotations

import base64
import os
import tempfile
import time
from pathlib import Path
from typing import Literal

import chess
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from security.admin_panel.auth import require_admin_auth, require_ip_whitelist
from security.anomaly.anomaly_logger import AnomalyLogger
from security.anomaly.packet_simulator import PacketSimulator

router = APIRouter()
DEFAULT_GAME_MOVES = "e4 e5 Nf3 Nc6 Bb5 a6"


class SimulationRequest(BaseModel):
    scenario: Literal[
        "actual_game",
        "broken_game",
        "replay_attack",
        "brute_force",
        "port_scan",
        "benign_traffic",
    ]
    moves: str = Field(default=DEFAULT_GAME_MOVES, max_length=2_000)


def _database_path() -> str:
    return os.getenv("SECURITY_DB_PATH", "./data/security_events.sqlite")


@router.post("/admin/simulations/run")
async def run_simulation(
    request: SimulationRequest,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
) -> dict:
    """Generate an offline PCAP and record simulated detector outcomes."""
    started_ns = time.perf_counter_ns()
    event_logger = AnomalyLogger(db_path=_database_path())
    simulator = PacketSimulator(anomaly_logger=event_logger)
    invalid_move: str | None = None

    if request.scenario in {"actual_game", "broken_game"}:
        moves = [move for move in request.moves.split() if move]
        if not moves:
            raise HTTPException(422, "Enter at least one SAN move.")

        board = chess.Board()
        for ply, move in enumerate(moves, start=1):
            try:
                board.push_san(move)
            except ValueError:
                if request.scenario == "actual_game":
                    raise HTTPException(422, f"Illegal chess move at ply {ply}.") from None
                invalid_move = move
                simulator.generate_chess_game_packets(
                    [move],
                    room_id="BROKEN_DEMO",
                    base_time=time.time() + (ply - 1) * 0.1,
                )
                break
            simulator.generate_chess_game_packets(
                [move],
                room_id="ACTUAL_DEMO" if request.scenario == "actual_game" else "BROKEN_DEMO",
                base_time=time.time() + (ply - 1) * 0.1,
            )

        if request.scenario == "broken_game" and invalid_move is None:
            invalid_move = "e2e5"
            simulator.generate_chess_game_packets(
                [invalid_move],
                room_id="BROKEN_DEMO",
                base_time=time.time() + len(moves) * 0.1,
            )
    elif request.scenario == "replay_attack":
        simulator.generate_replay_attack_packets()
    elif request.scenario == "brute_force":
        simulator.generate_brute_force_packets(attempts=12)
    elif request.scenario == "port_scan":
        simulator.generate_port_scan_packets(ports=list(range(20, 40)))
    else:
        simulator.generate_benign_traffic(count=10)

    detector_results = simulator.process_through_detectors()
    elapsed_ms = round((time.perf_counter_ns() - started_ns) / 1_000_000, 6)
    if invalid_move is not None:
        event_logger.log_event(
            event_type="INVALID_CHESS_MOVE_BLOCKED",
            source_ip=ip,
            severity="MEDIUM",
            destination="/admin/simulations/run",
            details={
                "scenario": request.scenario,
                "move": invalid_move,
                "operation_ms": elapsed_ms,
                "simulated": True,
            },
        )

    event_logger.log_event(
        event_type="SECURITY_SIMULATION_RUN",
        source_ip=ip,
        severity="LOW",
        destination="/admin/simulations/run",
        details={
            "scenario": request.scenario,
            "packets_generated": detector_results["total_packets"],
            "operation_ms": elapsed_ms,
            "detector_results": detector_results,
            "simulated_only": True,
        },
    )

    with tempfile.TemporaryDirectory(prefix="caissaminds-sim-") as temp_dir:
        pcap_path = Path(temp_dir) / f"{request.scenario}.pcap"
        capture = simulator.export_to_pcap(str(pcap_path))
        pcap_b64 = base64.b64encode(pcap_path.read_bytes()).decode("ascii")

    return {
        "scenario": request.scenario,
        "packets_generated": capture["packets_exported"],
        "pcap_filename": f"caissaminds-{request.scenario}.pcap",
        "pcap_b64": pcap_b64,
        "detector_results": detector_results,
        "operation_ms": elapsed_ms,
        "invalid_move": invalid_move,
        "simulated_only": True,
    }
