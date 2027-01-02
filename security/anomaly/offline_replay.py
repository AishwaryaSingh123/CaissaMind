"""Offline .pcap replay analysis dispatcher behind REPLAY_ENGINE.

TECHNICAL: Dispatches offline Ethernet/IPv4/TCP replay analysis to either the
           Python ReplayAttackDetector (default) or the C++17 replay_detector
           CLI binary when REPLAY_ENGINE=cpp. If the C++ binary is missing,
           times out, or exits non-zero, falls back safely to Python and logs
           a warning. Uses exact .pcap packet timestamps for both engines.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import struct
import subprocess
from pathlib import Path
from typing import Any

from security.anomaly import replay_attack_detector as rad

logger = logging.getLogger("caissaminds.security.offline_replay")

DEFAULT_CPP_BIN = "native/replay/build/replay_detector"
DEFAULT_SUBPROCESS_TIMEOUT = 30.0


class _NullLogger:
    """No-op logger used during pure offline replay analysis."""

    def log_event(self, *args: Any, **kwargs: Any) -> None:
        return None


def _parse_eth_ipv4_tcp(frame: bytes) -> tuple[str, str, int, int, bytes] | None:
    """Bounds-checked Ethernet -> IPv4 (non-fragmented) -> TCP payload parser."""
    if len(frame) < 14:
        return None
    ethertype = struct.unpack_from("!H", frame, 12)[0]
    if ethertype != 0x0800:
        return None
    if len(frame) - 14 < 20:
        return None
    ver_ihl = frame[14]
    version = ver_ihl >> 4
    ihl = (ver_ihl & 0x0F) * 4
    if version != 4 or ihl < 20:
        return None
    total_len = struct.unpack_from("!H", frame, 16)[0]
    if total_len < ihl or total_len > len(frame) - 14:
        return None
    flags_frag = struct.unpack_from("!H", frame, 20)[0]
    if (flags_frag & 0x3FFF) != 0:
        return None
    if frame[23] != 6:
        return None
    tcp_offset = 14 + ihl
    tcp_seg_len = total_len - ihl
    if tcp_seg_len < 20:
        return None
    data_offset = (frame[tcp_offset + 12] >> 4) * 4
    if data_offset < 20 or data_offset > tcp_seg_len:
        return None
    payload = frame[tcp_offset + data_offset : 14 + total_len]
    if not payload:
        return None
    src_ip = socket.inet_ntoa(frame[26:30])
    dst_ip = socket.inet_ntoa(frame[30:34])
    src_port, dst_port = struct.unpack_from("!HH", frame, tcp_offset)
    return src_ip, dst_ip, src_port, dst_port, payload


def _iter_pcap_packets(pcap_path: Path) -> list[tuple[float, bytes]]:
    """Libpcap reader supporting LE/BE microsecond and nanosecond headers (DLT_EN10MB only)."""
    data = pcap_path.read_bytes()
    if len(data) < 24:
        raise ValueError("PCAP file is truncated (shorter than global header).")
    raw_magic = struct.unpack_from("<I", data, 0)[0]
    magic_table = {
        0xA1B2C3D4: ("<", 1_000_000.0),      # little-endian, microseconds
        0xD4C3B2A1: (">", 1_000_000.0),      # big-endian, microseconds
        0xA1B23C4D: ("<", 1_000_000_000.0),  # little-endian, nanoseconds
        0x4D3CB2A1: (">", 1_000_000_000.0),  # big-endian, nanoseconds
    }
    if raw_magic not in magic_table:
        raise ValueError(f"Unsupported PCAP magic: {hex(raw_magic)}")
    endian, subsec_scale = magic_table[raw_magic]
    linktype = struct.unpack_from(f"{endian}I", data, 20)[0]
    if linktype != 1:
        raise ValueError(f"Unsupported PCAP linktype: {linktype} (expected 1)")

    offset = 24
    packets: list[tuple[float, bytes]] = []
    while offset < len(data):
        if offset + 16 > len(data):
            logger.warning("Truncated PCAP packet record header at offset %d; stopping.", offset)
            break
        ts_sec, ts_sub, incl_len, _orig_len = struct.unpack_from(f"{endian}IIII", data, offset)
        offset += 16
        if offset + incl_len > len(data):
            logger.warning("Truncated PCAP packet record payload at offset %d; stopping.", offset)
            break
        ts = float(ts_sec) + float(ts_sub) / subsec_scale
        packets.append((ts, data[offset : offset + incl_len]))
        offset += incl_len
    return packets


def _analyze_with_python(
    pcap_path: Path,
    window_seconds: float,
    max_hashes: int,
) -> dict[str, Any]:
    packets = _iter_pcap_packets(pcap_path)
    detector = rad.ReplayAttackDetector(
        _NullLogger(),
        window_seconds=float(window_seconds),
        max_hashes=int(max_hashes),
    )
    results: list[dict[str, Any]] = []
    skipped = 0
    replays = 0

    for idx, (ts, frame) in enumerate(packets):
        parsed = _parse_eth_ipv4_tcp(frame)
        if parsed is None:
            skipped += 1
            continue
        src_ip, dst_ip, src_port, dst_port, payload = parsed
        res = detector.check_bytes(payload, src_ip, timestamp=ts)
        if res["is_replay"]:
            replays += 1
        results.append(
            {
                "index": idx,
                "ts": ts,
                "src_ip": src_ip,
                "dst_ip": dst_ip,
                "src_port": src_port,
                "dst_port": dst_port,
                "payload_len": len(payload),
                "sha256": res["message_hash"],
                "is_replay": bool(res["is_replay"]),
                "reason": "replay" if res["is_replay"] else "new",
            }
        )

    return {
        "engine": "python",
        "fallback_used": False,
        "results": results,
        "summary": {
            "packets_total": len(packets),
            "packets_analyzed": len(results),
            "packets_skipped": skipped,
            "replays": replays,
        },
    }


def _analyze_with_cpp(
    pcap_path: Path,
    cpp_bin: str,
    window_seconds: float,
    max_hashes: int,
    max_entry_bytes: int,
    timeout: float,
) -> dict[str, Any]:
    proc = subprocess.run(
        [
            cpp_bin,
            "--pcap", str(pcap_path),
            "--window", str(window_seconds),
            "--max-hashes", str(max_hashes),
            "--max-entry-bytes", str(max_entry_bytes),
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"replay_detector exited with code {proc.returncode}: {proc.stderr.strip()}")
    rows = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    summary = json.loads(proc.stderr.strip()) if proc.stderr.strip() else {}
    return {
        "engine": "cpp",
        "fallback_used": False,
        "results": rows,
        "summary": summary,
    }


def analyze_pcap_replays(
    pcap_path: str | Path,
    *,
    window_seconds: float | None = None,
    max_hashes: int | None = None,
    max_entry_bytes: int = 4096,
    engine: str | None = None,
    cpp_bin: str | None = None,
    timeout: float = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Run offline .pcap replay detection using REPLAY_ENGINE (default: python)."""
    path = Path(pcap_path)
    selected = (engine if engine is not None else os.getenv("REPLAY_ENGINE", "python")).strip().lower()
    win = float(window_seconds if window_seconds is not None else rad.REPLAY_WINDOW_SECONDS)
    cap = int(max_hashes if max_hashes is not None else rad.MAX_HASHES)

    if selected == "cpp":
        binary = cpp_bin if cpp_bin is not None else os.getenv("REPLAY_CPP_BIN", DEFAULT_CPP_BIN)
        if Path(binary).is_file():
            try:
                return _analyze_with_cpp(path, binary, win, cap, max_entry_bytes, timeout)
            except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
                logger.warning("C++ replay engine failed (%s); falling back to Python.", exc)
        else:
            logger.warning("C++ replay binary not found at %s; falling back to Python.", binary)
        out = _analyze_with_python(path, win, cap)
        out["fallback_used"] = True
        return out

    if selected not in ("python", "cpp"):
        logger.warning("Unknown REPLAY_ENGINE=%r; falling back to Python.", selected)
        out = _analyze_with_python(path, win, cap)
        out["fallback_used"] = True
        return out

    return _analyze_with_python(path, win, cap)
