"""Integration tests for offline_replay.py behind REPLAY_ENGINE."""

from __future__ import annotations

import hashlib
import json
import socket
import struct
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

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


def test_corrupt_and_truncated_pcap_header_raises(tmp_path: Path) -> None:
    trunc = tmp_path / "trunc.pcap"
    trunc.write_bytes(b"\xd4\xc3\xb2")
    with pytest.raises(ValueError, match="truncated"):
        analyze_pcap_replays(trunc, engine="python")

    bad_magic = tmp_path / "bad_magic.pcap"
    bad_magic.write_bytes(struct.pack("<IHHiIII", 0xDEADBEEF, 2, 4, 0, 0, 65535, 1))
    with pytest.raises(ValueError, match="magic"):
        analyze_pcap_replays(bad_magic, engine="python")


def test_unsupported_linktype_raises(tmp_path: Path) -> None:
    pcap = tmp_path / "raw_ip.pcap"
    with pcap.open("wb") as fh:
        fh.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 101))
    with pytest.raises(ValueError, match="linktype"):
        analyze_pcap_replays(pcap, engine="python")


def test_options_df_bit_padding_and_caplen_truncation(tmp_path: Path) -> None:
    eth = b"\x00" * 12 + struct.pack("!H", 0x0800)
    payload = b"opt"
    ip_opts = b"\x01" * 4
    tcp_opts = b"\x01" * 4
    total_len = 24 + 24 + len(payload)
    ip = (
        struct.pack(
            "!BBHHHBBH4s4s",
            0x46, 0, total_len, 1, 0x4000, 64, 6, 0,
            socket.inet_aton("192.0.2.10"), socket.inet_aton("127.0.0.1"),
        )
        + ip_opts
    )
    tcp = struct.pack("!HHLLBBHHH", 50000, 8000, 1, 0, 0x60, 0x18, 65535, 0, 0) + tcp_opts
    opt_padded = eth + ip + tcp + payload + (b"\x00" * 10)
    truncated_frame = _make_packet(b"cut")[:-1]

    pcap = tmp_path / "options.pcap"
    _write_pcap(
        pcap,
        [
            (10.0, opt_padded),
            (11.0, _make_packet(b"opt")),
            (12.0, truncated_frame),
        ],
    )
    res = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100, engine="python")
    assert res["summary"]["packets_total"] == 3
    assert res["summary"]["packets_analyzed"] == 2
    assert res["summary"]["packets_skipped"] == 1
    assert [r["payload_len"] for r in res["results"]] == [3, 3]
    assert [r["is_replay"] for r in res["results"]] == [False, True]


def test_4096_exact_vs_4097_oversized_python_wrapper(tmp_path: Path) -> None:
    p4096 = b"A" * 4096
    p4097 = b"B" * 4097
    pcap = tmp_path / "sizes.pcap"
    _write_pcap(
        pcap,
        [
            (10.0, _make_packet(p4096)),
            (11.0, _make_packet(p4096)),
            (12.0, _make_packet(p4097)),
            (13.0, _make_packet(p4097)),
        ],
    )
    res = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100, engine="python")
    assert [r["payload_len"] for r in res["results"]] == [4096, 4096, 4097, 4097]
    assert [r["is_replay"] for r in res["results"]] == [False, True, False, True]
    assert res["results"][0]["sha256"] == hashlib.sha256(p4096).hexdigest()
    assert res["results"][2]["sha256"] == hashlib.sha256(p4097).hexdigest()


def test_truncated_packet_record_in_pcap(tmp_path: Path) -> None:
    pcap = tmp_path / "trunc_rec.pcap"
    _write_pcap(pcap, [(10.0, _make_packet(b"ok"))])
    with pcap.open("ab") as fh:
        fh.write(struct.pack("<IIII", 11, 0, 500, 500) + b"short")
    res = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100, engine="python")
    assert res["summary"]["packets_total"] == 1
    assert res["summary"]["packets_analyzed"] == 1


def test_invalid_replay_engine_falls_through_to_python(tmp_path: Path, monkeypatch, caplog) -> None:
    pcap = tmp_path / "invalid_eng.pcap"
    _write_pcap(pcap, [(10.0, _make_packet(b"e4"))])
    monkeypatch.setenv("REPLAY_ENGINE", "invalid-engine")
    with caplog.at_level("WARNING"):
        res = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100)
    assert res["engine"] == "python"
    assert res["fallback_used"] is True
    assert any("invalid-engine" in rec.message for rec in caplog.records)


def test_cpp_timeout_oserror_and_bad_json_fall_back(tmp_path: Path, monkeypatch) -> None:
    pcap = tmp_path / "fallback_errs.pcap"
    _write_pcap(pcap, [(10.0, _make_packet(b"Nf3")), (11.0, _make_packet(b"Nf3"))])
    fake_bin = tmp_path / "replay_detector"
    fake_bin.write_text("stub", encoding="utf-8")
    monkeypatch.setenv("REPLAY_ENGINE", "cpp")
    monkeypatch.setenv("REPLAY_CPP_BIN", str(fake_bin))

    for side_effect in [
        subprocess.TimeoutExpired(cmd=[str(fake_bin)], timeout=1.0),
        OSError("exec format error"),
        subprocess.CompletedProcess([], 0, "{not-json\n", ""),
    ]:
        with patch("security.anomaly.offline_replay.subprocess.run", side_effect=side_effect) if isinstance(side_effect, Exception) else patch("security.anomaly.offline_replay.subprocess.run", return_value=side_effect):
            res = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100)
            assert res["engine"] == "python"
            assert res["fallback_used"] is True
            assert [r["is_replay"] for r in res["results"]] == [False, True]


def test_raw_non_ascii_payload_sha256_matches_raw_bytes(tmp_path: Path) -> None:
    """Contract (docs/design/contracts.md s3): SHA-256 over raw TCP payload bytes."""
    payload = b"\x80\xff"
    pcap = tmp_path / "binary.pcap"
    _write_pcap(pcap, [(10.0, _make_packet(payload))])
    res = analyze_pcap_replays(pcap, window_seconds=60.0, max_hashes=100, engine="python")
    assert res["results"][0]["sha256"] == hashlib.sha256(payload).hexdigest()
