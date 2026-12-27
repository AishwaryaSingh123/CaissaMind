"""
TECHNICAL: Network Packet Simulator and PCAP Engine.
           Generates synthetic layer-2/3/4 network packets (Ethernet, IPv4, TCP, HTTP, WS)
           and writes standard binary Libpcap (.pcap) capture files readable by Wireshark.
           Enables realistic offline PCAP testing and demonstration of packet analysis
           pipelines (ISL Topic 4 & Topic 7) without requiring external sniffing privileges.

PLAIN ENGLISH: Creates simulated network traffic packets and exports real Wireshark .pcap
               files to test intrusion detection, port scans, and replay defenses.


"""

from __future__ import annotations

import json
import os
import random
import socket
import struct
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, List, Optional

from security.anomaly.anomaly_logger import AnomalyLogger
from security.anomaly.brute_force_detector import BruteForceDetector
from security.anomaly.ip_fingerprinter import IPFingerprinter
from security.anomaly.port_scan_detector import PortScanDetector
from security.anomaly.replay_attack_detector import ReplayAttackDetector


# Standard Libpcap Header constants
PCAP_MAGIC_NUMBER = 0xA1B2C3D4  # Standard Little-Endian Libpcap magic
PCAP_VERSION_MAJOR = 2
PCAP_VERSION_MINOR = 4
LINKTYPE_ETHERNET = 1
SNAPLEN_DEFAULT = 65535


def _calc_ip_checksum(header: bytes) -> int:
    """Computes standard 16-bit one's complement Internet checksum for IPv4 headers."""
    if len(header) % 2 != 0:
        header += b"\x00"
    s = sum(struct.unpack(f"!{len(header) // 2}H", header))
    s = (s >> 16) + (s & 0xFFFF)
    s += s >> 16
    return ~s & 0xFFFF


@dataclass
class SimulatedPacket:
    """
    TECHNICAL: Dataclass representing a synthesized TCP/IP network packet.
    PLAIN ENGLISH: A single network communication message with source, destination, and data.
    """
    src_ip: str
    dst_ip: str
    src_port: int
    dst_port: int
    protocol: str = "TCP"  # "TCP", "HTTP", "WS", "SYN_SCAN"
    flags: str = "PSH,ACK"  # "SYN", "ACK", "PSH,ACK", "FIN", "RST"
    payload: bytes = b""
    timestamp: float = field(default_factory=time.time)

    def to_raw_frame(self) -> bytes:
        """
        TECHNICAL: Serializes simulated packet into standard Ethernet II + IPv4 + TCP binary frame.
        PLAIN ENGLISH: Converts the packet data into authentic binary bytes formatted for Wireshark.
        """
        # 1. Ethernet Header (14 bytes)
        dst_mac = b"\x00\x50\x56\xc0\x00\x08"  # Standard VMware / Virtual Gateway MAC
        src_mac = b"\x00\x0c\x29\x12\x34\x56"  # Host interface MAC
        ethertype = b"\x08\x00"  # IPv4
        eth_header = dst_mac + src_mac + ethertype

        # 2. IPv4 Header (20 bytes)
        ver_ihl = 0x45  # IPv4, 5 x 32-bit words = 20 bytes
        tos = 0x00
        total_len = 20 + 20 + len(self.payload)
        packet_id = random.randint(1, 65535)
        flags_frag = 0x4000  # DF (Don't Fragment) flag
        ttl = 64
        proto = socket.IPPROTO_TCP  # 6
        try:
            saddr = socket.inet_aton(self.src_ip)
        except OSError:
            saddr = socket.inet_aton("127.0.0.1")
        try:
            daddr = socket.inet_aton(self.dst_ip)
        except OSError:
            daddr = socket.inet_aton("127.0.0.1")

        ip_prelim = struct.pack(
            "!BBHHHBBH4s4s",
            ver_ihl,
            tos,
            total_len,
            packet_id,
            flags_frag,
            ttl,
            proto,
            0,  # Zero checksum for calculation
            saddr,
            daddr,
        )
        checksum = _calc_ip_checksum(ip_prelim)
        ip_header = struct.pack(
            "!BBHHHBBH4s4s",
            ver_ihl,
            tos,
            total_len,
            packet_id,
            flags_frag,
            ttl,
            proto,
            checksum,
            saddr,
            daddr,
        )

        # 3. TCP Header (20 bytes)
        flags_num = 0
        if "FIN" in self.flags:
            flags_num |= 0x01
        if "SYN" in self.flags:
            flags_num |= 0x02
        if "RST" in self.flags:
            flags_num |= 0x04
        if "PSH" in self.flags:
            flags_num |= 0x08
        if "ACK" in self.flags:
            flags_num |= 0x10

        seq = random.randint(100000, 9999999)
        ack = random.randint(100000, 9999999) if "ACK" in self.flags else 0
        data_offset = (5 << 4)  # 5 words = 20 bytes
        window_size = 64240

        tcp_header = struct.pack(
            "!HHIIBBHHH",
            self.src_port,
            self.dst_port,
            seq,
            ack,
            data_offset,
            flags_num,
            window_size,
            0,  # TCP checksum (optional in libpcap capture)
            0,  # Urgent pointer
        )

        return eth_header + ip_header + tcp_header + self.payload


class PacketSimulator:
    """
    TECHNICAL: Synthesizes network traffic streams and exports binary Libpcap files.
               Allows automated validation of security IDS/IPS systems.
    PLAIN ENGLISH: An automated network traffic generator that creates real PCAP
                   files for testing Wireshark and the intrusion detection system.
    """

    def __init__(self, anomaly_logger: Optional[AnomalyLogger] = None):
        self.logger = anomaly_logger or AnomalyLogger()
        self.packets: List[SimulatedPacket] = []

    def clear(self) -> None:
        """Clears buffered packets."""
        self.packets.clear()

    def generate_port_scan_packets(
        self,
        attacker_ip: str = "192.0.2.155",
        target_ip: str = "127.0.0.1",
        ports: Optional[List[int]] = None,
        base_time: Optional[float] = None,
    ) -> List[SimulatedPacket]:
        """
        TECHNICAL: Simulates an Nmap-style TCP SYN stealth port scan across target ports.
        PLAIN ENGLISH: Creates packets representing an attacker scanning multiple ports.
        """
        scan_ports = ports or [21, 22, 23, 25, 53, 80, 110, 143, 443, 3000, 3306, 5432, 6379, 8000, 9000]
        t = base_time or time.time()
        packets = []

        for p in scan_ports:
            # SYN probe from randomized high port
            src_p = random.randint(40000, 65000)
            pkt = SimulatedPacket(
                src_ip=attacker_ip,
                dst_ip=target_ip,
                src_port=src_p,
                dst_port=p,
                protocol="SYN_SCAN",
                flags="SYN",
                payload=b"",
                timestamp=t,
            )
            packets.append(pkt)
            t += random.uniform(0.01, 0.05)  # Realistic rapid scan spacing

        self.packets.extend(packets)
        return packets

    def generate_brute_force_packets(
        self,
        attacker_ip: str = "198.51.100.42",
        target_ip: str = "127.0.0.1",
        target_port: int = 8000,
        attempts: int = 12,
        base_time: Optional[float] = None,
    ) -> List[SimulatedPacket]:
        """
        TECHNICAL: Simulates rapid HTTP POST authentication credential stuffing packets.
        PLAIN ENGLISH: Creates packets representing an attacker attempting repeated password guesses.
        """
        t = base_time or time.time()
        packets = []

        for i in range(1, attempts + 1):
            src_p = 50000 + (i % 1000)
            payload_str = (
                f"POST /auth/login HTTP/1.1\r\n"
                f"Host: {target_ip}:{target_port}\r\n"
                f"User-Agent: Hydra/9.5 (Kali Linux)\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: 48\r\n\r\n"
                f'{{"email":"victim_{i}@chess.com","password":"guess_{i}"}}'
            )
            pkt = SimulatedPacket(
                src_ip=attacker_ip,
                dst_ip=target_ip,
                src_port=src_p,
                dst_port=target_port,
                protocol="HTTP",
                flags="PSH,ACK",
                payload=payload_str.encode("utf-8"),
                timestamp=t,
            )
            packets.append(pkt)
            t += random.uniform(0.05, 0.15)

        self.packets.extend(packets)
        return packets

    def generate_replay_attack_packets(
        self,
        attacker_ip: str = "203.0.113.88",
        target_ip: str = "127.0.0.1",
        target_port: int = 8000,
        move_san: str = "Nf3",
        base_time: Optional[float] = None,
    ) -> List[SimulatedPacket]:
        """
        TECHNICAL: Simulates legitimate chess move packet followed by captured duplicate replay packet.
        PLAIN ENGLISH: Creates a legitimate chess move packet and then an attacker re-sending that same packet.
        """
        t = base_time or time.time()
        packets = []

        move_payload = (
            f'{{"action":"move","san":"{move_san}","ply":14,"room_id":"RM_TOURNAMENT"}}'
        ).encode("utf-8")

        # 1. Original valid transmission
        p1 = SimulatedPacket(
            src_ip=attacker_ip,
            dst_ip=target_ip,
            src_port=54321,
            dst_port=target_port,
            protocol="WS",
            flags="PSH,ACK",
            payload=move_payload,
            timestamp=t,
        )
        packets.append(p1)

        # 2. Malicious retransmission (exact duplicate payload)
        t += 0.85
        p2 = SimulatedPacket(
            src_ip=attacker_ip,
            dst_ip=target_ip,
            src_port=54322,
            dst_port=target_port,
            protocol="WS",
            flags="PSH,ACK",
            payload=move_payload,
            timestamp=t,
        )
        packets.append(p2)

        self.packets.extend(packets)
        return packets

    def generate_benign_traffic(
        self,
        client_ip: str = "192.168.1.100",
        target_ip: str = "127.0.0.1",
        count: int = 10,
        base_time: Optional[float] = None,
    ) -> List[SimulatedPacket]:
        """
        TECHNICAL: Synthesizes legitimate background traffic (health checks, moves, profile queries).
        PLAIN ENGLISH: Creates normal player web requests to mix with attack traffic in the capture.
        """
        t = base_time or time.time()
        packets = []
        endpoints = [
            "/health",
            "/api/analysis/opening?fen=rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR%20b%20KQkq%20e3%200%201",
            "/api/puzzles/daily",
            "/users/profile",
        ]

        for i in range(count):
            ep = endpoints[i % len(endpoints)]
            payload = f"GET {ep} HTTP/1.1\r\nHost: {target_ip}:8000\r\nUser-Agent: CaissaMinds-WebClient/2.0\r\n\r\n".encode("utf-8")
            pkt = SimulatedPacket(
                src_ip=client_ip,
                dst_ip=target_ip,
                src_port=48000 + i,
                dst_port=8000,
                protocol="HTTP",
                flags="PSH,ACK",
                payload=payload,
                timestamp=t,
            )
            packets.append(pkt)
            t += random.uniform(0.1, 0.3)

        self.packets.extend(packets)
        return packets

    def generate_chess_game_packets(
        self,
        moves: List[str],
        client_ip: str = "192.0.2.25",
        target_ip: str = "127.0.0.1",
        target_port: int = 8000,
        room_id: str = "DEMO_ROOM",
        base_time: Optional[float] = None,
    ) -> List[SimulatedPacket]:
        """Create WebSocket-like packets for a sequence of chess moves."""
        if not moves:
            raise ValueError("At least one chess move is required.")
        timestamp = base_time or time.time()
        packets: List[SimulatedPacket] = []
        for ply, move_san in enumerate(moves, start=1):
            payload = (
                f'{{"action":"move","san":{json.dumps(move_san)},'
                f'"ply":{ply},"room_id":{json.dumps(room_id)}}}'
            ).encode("utf-8")
            packets.append(
                SimulatedPacket(
                    src_ip=client_ip,
                    dst_ip=target_ip,
                    src_port=48000 + (ply % 10000),
                    dst_port=target_port,
                    protocol="WS",
                    flags="PSH,ACK",
                    payload=payload,
                    timestamp=timestamp,
                )
            )
            timestamp += 0.1
        self.packets.extend(packets)
        return packets

    def export_to_pcap(self, filepath: str, packets: Optional[List[SimulatedPacket]] = None) -> dict:
        """
        TECHNICAL: Writes packet list to standard Libpcap binary format (.pcap).
                   Creates directory structure if missing.
        PLAIN ENGLISH: Saves the generated packets as an authentic Wireshark .pcap file.
        """
        pkts = packets if packets is not None else self.packets
        os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)

        # Global Libpcap Header (24 bytes)
        global_hdr = struct.pack(
            "<IHHiIII",
            PCAP_MAGIC_NUMBER,
            PCAP_VERSION_MAJOR,
            PCAP_VERSION_MINOR,
            0,  # GMT to local correction
            0,  # Accuracy of timestamps
            SNAPLEN_DEFAULT,  # Max length of captured packets
            LINKTYPE_ETHERNET,  # Data link type (1 = Ethernet)
        )

        with open(filepath, "wb") as f:
            f.write(global_hdr)

            for p in pkts:
                raw_frame = p.to_raw_frame()
                ts_sec = int(p.timestamp)
                ts_usec = int((p.timestamp - ts_sec) * 1_000_000)
                frame_len = len(raw_frame)

                # Packet record header (16 bytes)
                pkt_hdr = struct.pack("<IIII", ts_sec, ts_usec, frame_len, frame_len)
                f.write(pkt_hdr)
                f.write(raw_frame)

        file_size = os.path.getsize(filepath)
        start_ts = datetime.fromtimestamp(pkts[0].timestamp, tz=timezone.utc).isoformat() if pkts else None
        end_ts = datetime.fromtimestamp(pkts[-1].timestamp, tz=timezone.utc).isoformat() if pkts else None

        return {
            "path": filepath,
            "packets_exported": len(pkts),
            "file_size_bytes": file_size,
            "capture_start": start_ts,
            "capture_end": end_ts,
            "format": "Standard Libpcap (Wireshark 2.4)",
            "isl_topic": "Topic 7: Traffic Analysis & Packet Simulation",
        }

    def process_through_detectors(self, packets: Optional[List[SimulatedPacket]] = None) -> dict:
        """
        TECHNICAL: Feeds simulated packets through the security anomaly detectors,
                   producing dynamic security events in SQLite with precise execution timestamps.
        PLAIN ENGLISH: Analyzes the simulated packets with our security detectors to catch attacks.
        """
        pkts = packets if packets is not None else self.packets
        bf_detector = BruteForceDetector(self.logger)
        replay_detector = ReplayAttackDetector(self.logger)
        port_detector = PortScanDetector(self.logger)
        fingerprinter = IPFingerprinter(self.logger)

        stats = {
            "total_packets": len(pkts),
            "port_scan_alerts": 0,
            "brute_force_blocks": 0,
            "replay_blocks": 0,
            "banned_blocks": 0,
        }

        for p in pkts:
            # 1. Port scan inspection
            if p.protocol == "SYN_SCAN" or "SYN" in p.flags:
                res = port_detector.record_connection(p.src_ip, p.dst_port)
                if res.get("is_scan"):
                    stats["port_scan_alerts"] += 1

            # 2. HTTP Brute force inspection
            elif p.protocol == "HTTP" and b"/auth/login" in p.payload:
                res = bf_detector.record_attempt(p.src_ip, "/auth/login", success=False)
                if res.get("blocked"):
                    stats["brute_force_blocks"] += 1

            # 3. WebSocket Replay inspection
            elif p.protocol == "WS" and b'"action":"move"' in p.payload:
                res = replay_detector.check_message(p.payload.decode("utf-8", errors="ignore"), p.src_ip)
                if res.get("is_replay"):
                    stats["replay_blocks"] += 1

        return stats
