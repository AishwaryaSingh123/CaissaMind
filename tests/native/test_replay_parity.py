"""Parity tests between Python ReplayAttackDetector and C++ replay_detector.

Generates .pcap fixtures at runtime (never committed) covering:
- normal replay
- expiry boundary (== active, > expired)
- full-table eviction before lookup
- replay does not refresh timestamp or FIFO position
- backwards timestamps
- large/oversized payloads (> 4096 B)
- IPv4 fragments and malformed packets (skipped cleanly)
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from security.anomaly import replay_attack_detector as rad


def _make_eth_ipv4_tcp(
    payload: bytes,
    *,
    src_ip: str = "192.0.2.10",
    dst_ip: str = "127.0.0.1",
    src_port: int = 50000,
    dst_port: int = 8000,
    flags_frag: int = 0,
    protocol: int = 6,
    ethertype: int = 0x0800,
) -> bytes:
    import socket

    eth = b"\x00" * 12 + struct.pack("!H", ethertype)
    total_len = 20 + 20 + len(payload)
    ip = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0,
        total_len,
        1,
        flags_frag,
        64,
        protocol,
        0,
        socket.inet_aton(src_ip),
        socket.inet_aton(dst_ip),
    )
    tcp = struct.pack("!HHLLBBHHH", src_port, dst_port, 1, 0, 0x50, 0x18, 65535, 0, 0)
    return eth + ip + tcp + payload


def _write_pcap(path: Path, packets: list[tuple[float, bytes]]) -> None:
    with path.open("wb") as fh:
        fh.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        for ts, frame in packets:
            sec = int(ts)
            usec = int(round((ts - sec) * 1_000_000))
            if usec == 1_000_000:
                sec += 1
                usec = 0
            fh.write(struct.pack("<IIII", sec, usec, len(frame), len(frame)))
            fh.write(frame)


class _DummyLogger:
    def log_event(self, *args, **kwargs) -> None:
        pass


def _find_cpp_binary() -> str | None:
    env_bin = os.getenv("REPLAY_CPP_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    default = Path("native/replay/build/replay_detector")
    if default.exists():
        return str(default)
    return None


def test_python_and_cpp_replay_parity(tmp_path: Path, monkeypatch) -> None:
    cpp_bin = _find_cpp_binary()
    if cpp_bin is None:
        pytest.fail("C++ replay_detector binary not found; build native/replay first.")

    max_hashes = 3
    window = 60.0
    pcap_path = tmp_path / "parity.pcap"

    big_payload = b"L" * 5000  # > 4096 bytes (oversized for C++ raw storage)
    raw_packets: list[tuple[float, bytes]] = [
        # Normal replay & expiry boundary
        (100.000000, _make_eth_ipv4_tcp(b"move:e4")),
        (130.000000, _make_eth_ipv4_tcp(b"move:e4")),   # replay (no refresh)
        (160.000000, _make_eth_ipv4_tcp(b"move:e4")),   # exact boundary == 60.0 -> replay
        (160.001000, _make_eth_ipv4_tcp(b"move:e4")),   # expired -> new
        # Skipped packets (fragment, UDP, empty)
        (161.000000, _make_eth_ipv4_tcp(b"frag", flags_frag=0x2000)),
        (162.000000, _make_eth_ipv4_tcp(b"udp", protocol=17)),
        (163.000000, _make_eth_ipv4_tcp(b"")),
        # Full table (max_hashes=3): fill [A, B, C], replay A -> evicts A before lookup -> new
        (200.000000, _make_eth_ipv4_tcp(b"A")),
        (201.000000, _make_eth_ipv4_tcp(b"B")),
        (202.000000, _make_eth_ipv4_tcp(b"C")),
        (203.000000, _make_eth_ipv4_tcp(b"A")),         # evicted before lookup -> False
        # Backwards timestamp
        (180.000000, _make_eth_ipv4_tcp(b"back")),      # kept (180 - 201 < 0)
        (185.000000, _make_eth_ipv4_tcp(b"back")),      # replay
        # Large / oversized payload (> 4096 B)
        (300.000000, _make_eth_ipv4_tcp(big_payload)),
        (301.000000, _make_eth_ipv4_tcp(big_payload)),  # replay_digest_only -> True
        # Non-ASCII raw bytes (must match byte-for-byte, no latin1/UTF-8 transcoding)
        (302.000000, _make_eth_ipv4_tcp(b"\x80\xff\xfe\x00replay")),
        (303.000000, _make_eth_ipv4_tcp(b"\x80\xff\xfe\x00replay")),
    ]
    _write_pcap(pcap_path, raw_packets)

    proc = subprocess.run(
        [
            cpp_bin,
            "--pcap", str(pcap_path),
            "--window", str(window),
            "--max-hashes", str(max_hashes),
            "--max-entry-bytes", "4096",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    cpp_rows = [json.loads(line) for line in proc.stdout.strip().splitlines()]
    summary = json.loads(proc.stderr.strip())
    assert summary["packets_skipped"] == 3
    assert summary["oversized"] == 2

    # Run Python ReplayAttackDetector with EXACT same pcap timestamps, raw bytes, and max_hashes.
    detector = rad.ReplayAttackDetector(_DummyLogger(), window_seconds=window, max_hashes=max_hashes)

    py_rows = []
    analyzed_packets = [
        (ts, b"move:e4") if i in (0, 1, 2, 3) else
        (ts, b"A") if i in (7, 10) else
        (ts, b"B") if i == 8 else
        (ts, b"C") if i == 9 else
        (ts, b"back") if i in (11, 12) else
        (ts, big_payload) if i in (13, 14) else
        (ts, b"\x80\xff\xfe\x00replay")
        for i, (ts, _) in enumerate(raw_packets)
        if i not in (4, 5, 6)
    ]
    for ts, payload in analyzed_packets:
        res = detector.check_bytes(payload, "192.0.2.10", timestamp=ts)
        py_rows.append({"is_replay": res["is_replay"], "sha256": res["message_hash"]})

    assert len(cpp_rows) == len(py_rows)
    for i, (c, p) in enumerate(zip(cpp_rows, py_rows)):
        assert c["is_replay"] == p["is_replay"], f"mismatch at packet {i}: cpp={c} py={p}"
        assert c["sha256"] == p["sha256"], f"hash mismatch at packet {i}: cpp={c} py={p}"
