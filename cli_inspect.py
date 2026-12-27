#!/usr/bin/env python3
"""
TECHNICAL: Unified Security Database & XML CLI Inspector.
           Provides formatted command-line access to SQLite events,
           distinct incident categories, and XML analysis reports.
           Solves the issue of repetitive raw SQLite dumps by offering
           distinct event filtering, latest-first sorting, and XML parsing.

PLAIN ENGLISH: A friendly terminal tool to view your security database
               and XML reports without getting flooded by duplicate rows.

Usage:
  python cli_inspect.py --distinct      # Show 1 row per unique attack type
  python cli_inspect.py --latest 10     # Show the 10 newest incidents
  python cli_inspect.py --stats         # Show total counts by attack & severity
  python cli_inspect.py --type SQLI     # Search events by type keyword
  python cli_inspect.py --xml           # Pretty-print the XML report in CLI
  python cli_inspect.py --pcap          # Show binary PCAP capture details
"""

import argparse
import json
import os
import sqlite3
import sys
import xml.etree.ElementTree as ET

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


DEFAULT_DB_PATH = "./data/security_events.sqlite"
DEFAULT_XML_PATH = "./data/reports/pcap_analysis_report.xml"
DEFAULT_PCAP_PATH = "./data/reports/simulated_attack_traffic.pcap"


def format_table(headers: list[str], rows: list[list[str]], col_widths: list[int] = None) -> str:
    """Renders formatted ASCII table with clean borders."""
    if not rows:
        return "  (No records found)\n"
    
    num_cols = len(headers)
    if not col_widths:
        col_widths = [len(h) for h in headers]
        for row in rows:
            for i in range(num_cols):
                val_len = len(str(row[i])) if i < len(row) else 0
                if val_len > col_widths[i]:
                    col_widths[i] = min(val_len, 60)  # cap at 60 chars

    sep = "+" + "+".join("-" * (w + 2) for w in col_widths) + "+"
    hdr_line = "|" + "|".join(f" {headers[i]:<{col_widths[i]}} " for i in range(num_cols)) + "|"
    
    out = [sep, hdr_line, sep]
    for row in rows:
        row_str = "|" + "|".join(f" {str(row[i])[:col_widths[i]]:<{col_widths[i]}} " for i in range(num_cols)) + "|"
        out.append(row_str)
    out.append(sep)
    return "\n".join(out)


def show_distinct_events(db_path: str):
    """Shows the most recent instance of each distinct event type."""
    if not os.path.exists(db_path):
        print(f"[-] Database not found at {db_path}")
        return

    with sqlite3.connect(db_path) as conn:
        query = """
            SELECT id, timestamp, event_type, source_ip, severity, details
            FROM security_events
            WHERE id IN (
                SELECT MAX(id)
                FROM security_events
                GROUP BY event_type
            )
            ORDER BY id DESC;
        """
        rows = conn.execute(query).fetchall()

    print("\n" + "=" * 80)
    print(f" [*] DISTINCT SECURITY EVENT TYPES (1 latest sample per type - Total {len(rows)} types)")
    print("=" * 80)

    formatted_rows = []
    for r in rows:
        r_id, ts, ev_type, ip, sev, det = r
        try:
            det_obj = json.loads(det)
            time_diff = det_obj.get("time_difference", "-")
            other_items = {k: v for k, v in det_obj.items() if k not in ["time_difference", "attack_time", "defense_time"]}
            summary = ", ".join(f"{k}={v}" for k, v in list(other_items.items())[:2])
        except Exception:
            time_diff = "-"
            summary = str(det)[:30]
        formatted_rows.append([str(r_id), ts[:19].replace("T", " "), ev_type, ip or "Local", sev, time_diff, summary])

    print(format_table(["ID", "Timestamp (UTC)", "Event Type", "Source IP", "Severity", "Δt (Latency)", "Details Sample"], formatted_rows, [5, 19, 24, 15, 9, 14, 30]))


def show_latest_events(db_path: str, limit: int = 15):
    """Shows newest events ordered by ID descending."""
    if not os.path.exists(db_path):
        print(f"[-] Database not found at {db_path}")
        return

    with sqlite3.connect(db_path) as conn:
        query = f"""
            SELECT id, timestamp, event_type, source_ip, severity, details
            FROM security_events
            ORDER BY id DESC
            LIMIT {limit};
        """
        rows = conn.execute(query).fetchall()

    print("\n" + "=" * 80)
    print(f" [*] LATEST {len(rows)} SECURITY INCIDENTS (Chronological Descending)")
    print("=" * 80)

    formatted_rows = []
    for r in rows:
        r_id, ts, ev_type, ip, sev, det = r
        try:
            det_obj = json.loads(det)
            time_diff = det_obj.get("time_difference", "-")
            other_items = {k: v for k, v in det_obj.items() if k not in ["time_difference", "attack_time", "defense_time"]}
            summary = ", ".join(f"{k}={v}" for k, v in list(other_items.items())[:2])
        except Exception:
            time_diff = "-"
            summary = str(det)[:30]
        formatted_rows.append([str(r_id), ts[:19].replace("T", " "), ev_type, ip or "Local", sev, time_diff, summary])

    print(format_table(["ID", "Timestamp (UTC)", "Event Type", "Source IP", "Severity", "Δt (Latency)", "Details"], formatted_rows, [5, 19, 24, 15, 9, 14, 30]))


def show_stats(db_path: str):
    """Shows aggregated statistics by incident type and severity."""
    if not os.path.exists(db_path):
        print(f"[-] Database not found at {db_path}")
        return

    with sqlite3.connect(db_path) as conn:
        total = conn.execute("SELECT count(*) FROM security_events;").fetchone()[0]
        by_type = conn.execute("SELECT event_type, count(*) FROM security_events GROUP BY event_type ORDER BY count(*) DESC;").fetchall()
        by_sev = conn.execute("SELECT severity, count(*) FROM security_events GROUP BY severity ORDER BY count(*) DESC;").fetchall()
        top_ips = conn.execute("SELECT source_ip, count(*) FROM security_events WHERE source_ip != '' GROUP BY source_ip ORDER BY count(*) DESC LIMIT 5;").fetchall()

    print("\n" + "=" * 80)
    print(f" [*] SECURITY DATABASE TELEMETRY SUMMARY (Total Records: {total})")
    print("=" * 80)

    print("\n[+] Breakdown by Event Type:")
    type_rows = [[t[0], str(t[1]), f"{(t[1]/total)*100:.1f}%"] for t in by_type]
    print(format_table(["Incident Type", "Occurrences", "Percentage"], type_rows, [32, 12, 12]))

    print("\n[+] Breakdown by Severity:")
    sev_rows = [[s[0], str(s[1]), f"{(s[1]/total)*100:.1f}%"] for s in by_sev]
    print(format_table(["Severity", "Occurrences", "Percentage"], sev_rows, [15, 12, 12]))

    if top_ips:
        print("\n[+] Top Attacker / Source IPs:")
        ip_rows = [[ip[0], str(ip[1])] for ip in top_ips]
        print(format_table(["Source IP Address", "Incident Count"], ip_rows, [25, 15]))


def filter_by_type(db_path: str, keyword: str):
    """Filters events matching keyword in event_type."""
    if not os.path.exists(db_path):
        print(f"[-] Database not found at {db_path}")
        return

    with sqlite3.connect(db_path) as conn:
        query = """
            SELECT id, timestamp, event_type, source_ip, severity, details
            FROM security_events
            WHERE event_type LIKE ?
            ORDER BY id DESC
            LIMIT 25;
        """
        rows = conn.execute(query, (f"%{keyword}%",)).fetchall()

    print("\n" + "=" * 80)
    print(f" [*] EVENTS MATCHING KEYWORD: '{keyword}' (Found {len(rows)} records)")
    print("=" * 80)

    formatted_rows = []
    for r in rows:
        r_id, ts, ev_type, ip, sev, det = r
        try:
            det_obj = json.loads(det)
            time_diff = det_obj.get("time_difference", "-")
            other_items = {k: v for k, v in det_obj.items() if k not in ["time_difference", "attack_time", "defense_time"]}
            summary = ", ".join(f"{k}={v}" for k, v in list(other_items.items())[:2])
        except Exception:
            time_diff = "-"
            summary = str(det)
        formatted_rows.append([str(r_id), ts[:19].replace("T", " "), ev_type, ip or "Local", sev, time_diff, summary[:35]])

    print(format_table(["ID", "Timestamp (UTC)", "Event Type", "Source IP", "Severity", "Δt (Latency)", "Details"], formatted_rows, [5, 19, 24, 15, 9, 14, 35]))


def inspect_xml(xml_path: str):
    """Parses and prints the XML report structure and events in CLI."""
    if not os.path.exists(xml_path):
        print(f"[-] XML Report not found at {xml_path}")
        return

    tree = ET.parse(xml_path)
    root = tree.getroot()

    print("\n" + "=" * 80)
    print(f" [*] XML REPORT INSPECTION: {xml_path}")
    print("=" * 80)
    print(f"  • Root Tag        : <{root.tag}>")
    print(f"  • Application     : {root.get('application')}")
    print(f"  • Exported At     : {root.get('exported_at')}")
    print(f"  • ISL Topic       : {root.get('isl_topic')}")
    print(f"  • Capture Tool    : {root.get('capture_tool')}")
    print(f"  • Total Events    : {root.get('total_events')}")

    summary = root.find("summary")
    if summary is not None:
        print("\n  [Summary Attributes]")
        for child in summary:
            if child.tag != "events_by_type":
                print(f"    - {child.tag:<20}: {child.text}")

        types_el = summary.find("events_by_type")
        if types_el is not None:
            print("\n  [Events by Type from XML]")
            t_rows = [[el.get("name"), el.get("count")] for el in types_el.findall("type")]
            print(format_table(["Event Name", "Count in XML"], t_rows, [30, 15]))

    events_el = root.find("captured_events")
    if events_el is not None:
        sample_events = events_el.findall("event")[:10]
        print(f"\n  [Captured Events Sample (Showing {len(sample_events)} of {len(events_el)})]")
        ev_rows = []
        for ev in sample_events:
            ts = ev.findtext("timestamp", "")[:19].replace("T", " ")
            ev_t = ev.findtext("event_type", "")
            ip = ev.findtext("source_ip", "")
            sev = ev.findtext("severity", "")
            time_diff = ev.findtext("time_difference", "-")
            det = ev.findtext("details", "")
            try:
                det_obj = json.loads(det)
                if time_diff == "-" and "time_difference" in det_obj:
                    time_diff = det_obj["time_difference"]
                other = {k: v for k, v in det_obj.items() if k not in ["time_difference", "attack_time", "defense_time"]}
                det_str = ", ".join(f"{k}={v}" for k, v in list(other.items())[:2])
            except Exception:
                det_str = str(det)[:35]
            ev_rows.append([ts, ev_t, ip or "Local", sev, time_diff, det_str[:35]])
        print(format_table(["Timestamp (UTC)", "Type", "Source IP", "Severity", "Δt (Latency)", "Details"], ev_rows, [19, 22, 15, 9, 14, 35]))


def inspect_pcap(pcap_path: str):
    """Inspects binary PCAP capture file."""
    if not os.path.exists(pcap_path):
        print(f"[-] PCAP file not found at {pcap_path}")
        return

    import struct
    size = os.path.getsize(pcap_path)
    with open(pcap_path, "rb") as f:
        magic, maj, min_v, _, _, snaplen, linktype = struct.unpack("<IHHiIII", f.read(24))

    print("\n" + "=" * 80)
    print(f" [*] BINARY PCAP FILE INSPECTION: {pcap_path}")
    print("=" * 80)
    print(f"  • File Size       : {size} bytes ({size / 1024:.2f} KB)")
    print(f"  • Magic Number    : {hex(magic)} ({'Valid Libpcap' if magic == 0xa1b2c3d4 else 'Unknown'})")
    print(f"  • Version         : {maj}.{min_v}")
    print(f"  • Snap Length     : {snaplen} bytes")
    print(f"  • Link Layer Type : {linktype} (1 = LINKTYPE_ETHERNET)")
    print("  • Compatibility   : Ready to open directly in Wireshark, tshark, or tcpdump.")


def inspect_pcap_sqlite(db_path: str = "./data/reports/pcap_summary.sqlite"):
    """Inspects PCAP summary SQLite database generated from PCAP exports."""
    if not os.path.exists(db_path):
        print(f"[-] PCAP SQLite database not found at {db_path}")
        return

    with sqlite3.connect(db_path) as conn:
        print("\n" + "=" * 80)
        print(f" [*] PCAP SQLITE SUMMARY INSPECTION: {db_path}")
        print("=" * 80)

        # 1. Summary table
        try:
            sum_rows = conn.execute("SELECT generated_at, capture_interface, total_events, brute_force_count, replay_count, port_scan_count, other_count FROM pcap_summary ORDER BY id DESC LIMIT 1;").fetchall()
            if sum_rows:
                r = sum_rows[0]
                print(f"  • Generated At      : {r[0]}")
                print(f"  • Interface         : {r[1]}")
                print(f"  • Total PCAP Events : {r[2]}")
                print(f"  • Brute Force Events: {r[3]}")
                print(f"  • Replay Attacks    : {r[4]}")
                print(f"  • Port Scans        : {r[5]}")
                print(f"  • Other Incidents   : {r[6]}")
        except Exception as e:
            print(f"  [-] Error reading pcap_summary table: {e}")

        # 2. Events table with time_difference column
        try:
            events = conn.execute("SELECT id, timestamp, event_type, source_ip, severity, time_difference, details FROM pcap_events ORDER BY timestamp DESC, id DESC LIMIT 15;").fetchall()
            print(f"\n  [PCAP Events Table (Latest {len(events)} rows, time_difference column)]")
            formatted = []
            for ev in events:
                e_id, ts, ev_type, ip, sev, time_diff, det = ev
                try:
                    det_obj = json.loads(det)
                    other = {k: v for k, v in det_obj.items() if k not in ["time_difference", "attack_time", "defense_time"]}
                    summary = ", ".join(f"{k}={v}" for k, v in list(other.items())[:2])
                except Exception:
                    summary = str(det)[:30]
                formatted.append([str(e_id), ts[:19].replace("T", " "), ev_type, ip or "Local", sev, time_diff or "-", summary[:30]])
            print(format_table(["ID", "Timestamp (UTC)", "Event Type", "Source IP", "Severity", "Δt (Latency)", "Details"], formatted, [5, 19, 24, 15, 9, 14, 30]))
        except Exception as e:
            print(f"  [-] Error reading pcap_events table: {e}")


def main():
    parser = argparse.ArgumentParser(description="CaissaMinds Security DB & XML Inspector")
    parser.add_argument("--distinct", action="store_true", help="Show 1 sample per distinct incident type")
    parser.add_argument("--latest", type=int, nargs="?", const=15, help="Show N latest events (default: 15)")
    parser.add_argument("--stats", action="store_true", help="Show summary counts and breakdowns")
    parser.add_argument("--type", type=str, help="Filter incidents by type name or keyword")
    parser.add_argument("--xml", action="store_true", help="Inspect XML analysis report in CLI")
    parser.add_argument("--pcap", action="store_true", help="Inspect binary PCAP capture file")
    parser.add_argument("--pcap-db", action="store_true", help="Inspect PCAP summary SQLite database (pcap_summary.sqlite)")
    parser.add_argument("--db-path", type=str, default=DEFAULT_DB_PATH, help="Path to SQLite events DB")
    parser.add_argument("--xml-path", type=str, default=DEFAULT_XML_PATH, help="Path to XML report")

    args = parser.parse_args()

    # If no flags passed, show distinct and stats as default friendly view
    if len(sys.argv) == 1:
        show_stats(args.db_path)
        show_distinct_events(args.db_path)
        print("\nTip: Run 'python cli_inspect.py --help' for options like --xml, --latest, --type.")
        return

    if args.stats:
        show_stats(args.db_path)
    if args.distinct:
        show_distinct_events(args.db_path)
    if args.latest:
        show_latest_events(args.db_path, args.latest)
    if args.type:
        filter_by_type(args.db_path, args.type)
    if args.xml:
        inspect_xml(args.xml_path)
    if args.pcap:
        inspect_pcap(DEFAULT_PCAP_PATH)
    if args.pcap_db:
        inspect_pcap_sqlite()


if __name__ == "__main__":
    main()
