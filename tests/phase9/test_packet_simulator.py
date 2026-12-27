"""
TECHNICAL: Unit and integration tests for PacketSimulator and binary PCAP generation.
PLAIN ENGLISH: Tests that the network packet simulator creates valid Wireshark .pcap
               files and triggers anomaly detectors properly.
Phase: 9 | Sprint: 9-1 | ISL Topic: 4 & 7
"""

import os
import struct
import time
import pytest
from security.anomaly.anomaly_logger import AnomalyLogger
from security.anomaly.packet_simulator import PacketSimulator, PCAP_MAGIC_NUMBER, SimulatedPacket


@pytest.fixture
def sim(tmp_path):
    db_path = str(tmp_path / "sim_test_events.sqlite")
    al = AnomalyLogger(db_path=db_path)
    return PacketSimulator(anomaly_logger=al)


def test_packet_simulator_generates_packets(sim):
    """Verifies that all packet generation routines produce valid SimulatedPacket objects."""
    p_scan = sim.generate_port_scan_packets(ports=[80, 443, 8000])
    p_bf = sim.generate_brute_force_packets(attempts=5)
    p_replay = sim.generate_replay_attack_packets(move_san="e4")
    p_benign = sim.generate_benign_traffic(count=3)

    assert len(p_scan) == 3
    assert len(p_bf) == 5
    assert len(p_replay) == 2
    assert len(p_benign) == 3
    assert len(sim.packets) == 13

    for p in sim.packets:
        assert isinstance(p, SimulatedPacket)
        assert p.src_ip
        assert p.dst_ip
        assert p.dst_port > 0
        raw = p.to_raw_frame()
        # Ethernet (14) + IPv4 (20) + TCP (20) = 54 bytes minimum
        assert len(raw) >= 54


def test_export_pcap_creates_valid_libpcap_file(sim, tmp_path):
    """Verifies that export_to_pcap writes valid Libpcap binary format readable by Wireshark."""
    pcap_path = str(tmp_path / "traffic_capture.pcap")
    sim.generate_port_scan_packets(ports=[22, 80, 443, 8000, 9000])
    sim.generate_replay_attack_packets()

    res = sim.export_to_pcap(pcap_path)

    assert os.path.exists(res["path"])
    assert res["packets_exported"] == 7
    assert res["file_size_bytes"] > 0
    assert res["format"] == "Standard Libpcap (Wireshark 2.4)"

    # Verify standard Libpcap global header
    with open(pcap_path, "rb") as f:
        magic, v_maj, v_min = struct.unpack("<IHH", f.read(8))
        assert magic == PCAP_MAGIC_NUMBER
        assert v_maj == 2
        assert v_min == 4


def test_process_through_detectors_catches_attacks(sim):
    """Verifies that simulated packets correctly trigger detectors and record security alerts."""
    sim.generate_port_scan_packets(ports=list(range(20, 40)))  # 20 ports -> exceeds threshold 15
    sim.generate_brute_force_packets(attempts=12)             # 12 attempts -> exceeds threshold 10
    sim.generate_replay_attack_packets()                      # 2 packets -> 2nd is duplicate replay

    stats = sim.process_through_detectors()

    assert stats["total_packets"] == 34
    assert stats["port_scan_alerts"] >= 1
    assert stats["brute_force_blocks"] >= 1
    assert stats["replay_blocks"] >= 1

    events = sim.logger.get_recent_events(limit=50)
    event_types = {e["event_type"] for e in events}
    assert "PORT_SCAN" in event_types
    assert "BRUTE_FORCE" in event_types
    assert "REPLAY_ATTACK" in event_types


def test_dynamic_timestamps_differ_according_to_time(sim):
    """Verifies that sequential packet batches have progressing execution timestamps."""
    t0 = time.time()
    batch1 = sim.generate_port_scan_packets(ports=[80, 443], base_time=t0)
    batch2 = sim.generate_port_scan_packets(ports=[8000, 9000], base_time=t0 + 2.5)

    assert batch1[0].timestamp < batch2[0].timestamp
    assert batch2[0].timestamp - batch1[0].timestamp >= 2.0
