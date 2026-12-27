"""Integration tests for offline_replay.py behind REPLAY_ENGINE."""

from __future__ import annotations

import json
import socket
import struct
import subprocess
from pathlib import Path
from unittest.mock import patch

from security.anomaly.offline_replay import analyze_pcap_replays


def _make_packet(payload: bytes, flags_frag: int = 0) -> bytes:
    eth = b"\x00" * 12 + struct.pack("!H", 0x0800)
    total_len = 20 + 20 + len(payload)
    ip = struct.pack(
        "!BBHHHBBH4s4s",
        0x45, 0, total_len, 1, flags_frag, 64, 6, 0,
        socket.inet_aton("192.0.2.10"), socket.inet_aton("127.0.0.1"),
    )
    tcp = struct.pack("!HHLLBBHHH", 50000, 8000, 1, 0, 0x50, 0x18, 65535, 0, 0)
    return eth + ip + tcp + payload


def _write_pcap(path: Path, packets: list[tuple[float, bytes]]) -> None:
    with path.open("wb") as fh:
        fh.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        for ts, frame in packets:
            sec = int(ts)
            usec = int(round((ts - sec) * 1_000_000))
            fh.write(struct.pack("<IIII", sec, usec, len(frame), len(frame)))
            fh.write(frame)


def test_default_missing_and_python_setting(tmp_path: Path, monkeypatch) -> None:
    pcap = tmp_path / "sample.pcap"
    _write_pcap(
        pcap,
        [
            (10.0, _make_packet(b"e4")),
            (11.0, _make_packet(b"frag", flags_frag=0x2000)),
            (12.0, _make_packet(b"e4")),
        ],
    )
    monkeypatch.delenv("REPLAY_ENGINE", raising=False)
    res_missing = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100)
    assert res_missing["engine"] == "python"
    assert res_missing["fallback_used"] is False
    assert [r["is_replay"] for r in res_missing["results"]] == [False, True]
    assert res_missing["summary"]["packets_skipped"] == 1

    monkeypatch.setenv("REPLAY_ENGINE", "python")
    res_off = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100)
    assert res_off["engine"] == "python"
    assert res_off["fallback_used"] is False


def test_cpp_missing_binary_falls_back_to_python(tmp_path: Path, monkeypatch) -> None:
    pcap = tmp_path / "fallback.pcap"
    _write_pcap(pcap, [(10.0, _make_packet(b"Nf3")), (11.0, _make_packet(b"Nf3"))])
    monkeypatch.setenv("REPLAY_ENGINE", "cpp")
    monkeypatch.setenv("REPLAY_CPP_BIN", str(tmp_path / "does_not_exist"))

    res = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100)
    assert res["engine"] == "python"
    assert res["fallback_used"] is True
    assert [r["is_replay"] for r in res["results"]] == [False, True]


def test_cpp_failure_falls_back_to_python(tmp_path: Path, monkeypatch) -> None:
    pcap = tmp_path / "err.pcap"
    _write_pcap(pcap, [(10.0, _make_packet(b"d4")), (11.0, _make_packet(b"d4"))])
    fake_bin = tmp_path / "replay_detector"
    fake_bin.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")

    monkeypatch.setenv("REPLAY_ENGINE", "cpp")
    monkeypatch.setenv("REPLAY_CPP_BIN", str(fake_bin))
    with patch(
        "security.anomaly.offline_replay.subprocess.run",
        return_value=subprocess.CompletedProcess([], 1, "", "boom"),
    ):
        res = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100)
    assert res["engine"] == "python"
    assert res["fallback_used"] is True
    assert [r["is_replay"] for r in res["results"]] == [False, True]


def test_cpp_engine_used_when_binary_succeeds(tmp_path: Path, monkeypatch) -> None:
    pcap = tmp_path / "ok.pcap"
    _write_pcap(pcap, [(10.0, _make_packet(b"c4"))])
    fake_bin = tmp_path / "replay_detector"
    fake_bin.write_text("stub", encoding="utf-8")

    stdout = json.dumps({"index": 0, "ts": 10.0, "is_replay": False, "sha256": "a" * 64, "reason": "new"}) + "\n"
    stderr = json.dumps({"packets_total": 1, "packets_analyzed": 1, "packets_skipped": 0, "replays": 0}) + "\n"

    monkeypatch.setenv("REPLAY_ENGINE", "cpp")
    monkeypatch.setenv("REPLAY_CPP_BIN", str(fake_bin))
    with patch(
        "security.anomaly.offline_replay.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout, stderr),
    ):
        res = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100)
    assert res["engine"] == "cpp"
    assert res["fallback_used"] is False
    assert res["results"][0]["reason"] == "new"
