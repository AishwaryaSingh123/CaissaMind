"""Tests for Wave 0 DEFECT-5: LE/BE and microsecond/nanosecond .pcap parsing."""

from __future__ import annotations

import socket
import struct
from pathlib import Path

import pytest

from security.anomaly.offline_replay import _iter_pcap_packets


def _eth_ipv4_tcp_frame(payload: bytes) -> bytes:
    eth = b"\x00" * 12 + b"\x08\x00"
    total_len = 20 + 20 + len(payload)
    ip = struct.pack(
        "!BBHHHBBH4s4s",
        0x45, 0, total_len, 0, 0x4000, 64, 6, 0,
        socket.inet_aton("10.0.0.1"),
        socket.inet_aton("10.0.0.2"),
    )
    tcp = struct.pack("!HHIIBBHHH", 12345, 8000, 1, 0, 0x50, 0x18, 65535, 0, 0)
    return eth + ip + tcp + payload


def _write_pcap(path: Path, magic: int, endian: str, ts_sec: int, ts_sub: int, frame: bytes) -> None:
    hdr = struct.pack(f"{endian}IHHiIII", magic, 2, 4, 0, 0, 65535, 1)
    rec = struct.pack(f"{endian}IIII", ts_sec, ts_sub, len(frame), len(frame))
    path.write_bytes(hdr + rec + frame)


@pytest.mark.parametrize(
    "magic,endian,ts_sub,expected_frac",
    [
        (0xA1B2C3D4, "<", 500_000, 0.5),       # LE microsecond
        (0xA1B2C3D4, ">", 250_000, 0.25),      # BE microsecond (bytes D4 C3 B2 A1)
        (0xA1B23C4D, "<", 500_000_000, 0.5),   # LE nanosecond
        (0xA1B23C4D, ">", 250_000_000, 0.25),  # BE nanosecond (bytes 4D 3C B2 A1)
    ],
)
def test_iter_pcap_supports_all_four_magics(tmp_path: Path, magic: int, endian: str, ts_sub: int, expected_frac: float):
    frame = _eth_ipv4_tcp_frame(b"e2e4")
    pcap = tmp_path / "sample.pcap"
    _write_pcap(pcap, magic, endian, 1_700_000_000, ts_sub, frame)

    packets = _iter_pcap_packets(pcap)
    assert len(packets) == 1
    ts, raw = packets[0]
    assert abs(ts - (1_700_000_000 + expected_frac)) < 1e-6
    assert raw == frame


def test_iter_pcap_warns_and_stops_on_truncated_record_payload(tmp_path: Path, caplog):
    frame = _eth_ipv4_tcp_frame(b"e2e4")
    hdr = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
    rec = struct.pack("<IIII", 1_700_000_000, 0, len(frame) + 10, len(frame) + 10)
    pcap = tmp_path / "trunc.pcap"
    pcap.write_bytes(hdr + rec + frame)

    with caplog.at_level("WARNING"):
        packets = _iter_pcap_packets(pcap)
    assert packets == []
    assert any("Truncated PCAP" in r.message for r in caplog.records)
