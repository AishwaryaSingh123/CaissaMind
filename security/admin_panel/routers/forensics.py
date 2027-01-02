"""
TECHNICAL: Admin panel endpoint for volatile data capture using psutil.
           Captures: running processes, active network connections,
           open file handles, memory usage, CPU usage.
           Stored as a forensic snapshot in JSON file.
           ISL coverage: Topic 6 (Windows Forensics — Capturing
           Volatile Data, partially applicable to Linux/Docker).
PLAIN ENGLISH: When you click 'Capture Volatile Data' in the admin
               panel, this takes a snapshot of everything running
               on the server right now — processes, connections,
               memory usage. Like a crime scene photograph of the
               server's current state. Useful if you catch an attack
               in progress.
Phase: 9 | Sprint: 9-1
"""
import psutil
import json
import os
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from security.admin_panel.auth import require_ip_whitelist, require_admin_auth

router = APIRouter()
FORENSICS_DIR = os.getenv("FORENSICS_DIR", "./data/forensics")


@router.get("/admin/forensics/capture")
async def capture_volatile_data(
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Captures system volatile data using psutil.
               Saves snapshot to JSON file with timestamp.
               Returns captured data in response.
    PLAIN ENGLISH: Takes a snapshot of everything currently
                   running on the server.
    Phase: 9 | Sprint: 9-1
    """
    os.makedirs(FORENSICS_DIR, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()

    # Capture processes safely
    processes = []
    for p in psutil.process_iter(['pid', 'name', 'status']):
        try:
            info = p.info
            processes.append({
                "pid": info.get("pid", 0),
                "name": info.get("name", "unknown"),
                "status": info.get("status", "unknown"),
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if len(processes) >= 50:
            break

    # Capture network connections safely (never report unavailable data as empty/zero)
    connections = None
    connections_status = "available"
    connections_error = None
    try:
        connections = []
        for c in psutil.net_connections()[:30]:
            connections.append({
                "fd": c.fd,
                "family": str(c.family),
                "type": str(c.type),
                "laddr": f"{c.laddr.ip}:{c.laddr.port}"
                         if c.laddr else "",
                "raddr": f"{c.raddr.ip}:{c.raddr.port}"
                         if c.raddr else "",
                "status": c.status
            })
    except (psutil.AccessDenied, PermissionError, RuntimeError, OSError) as exc:
        connections = None
        connections_status = "unavailable"
        connections_error = f"Network connections unavailable: {exc}"

    # Memory and CPU
    mem = psutil.virtual_memory()
    snapshot = {
        "timestamp": timestamp,
        "captured_by": ip,
        "processes": processes,
        "network_connections": connections,
        "network_connections_status": connections_status,
        "network_connections_error": connections_error,
        "memory": {
            "total_gb": round(mem.total / 1e9, 2),
            "available_gb": round(mem.available / 1e9, 2),
            "percent_used": mem.percent
        },
        "cpu_percent": psutil.cpu_percent(interval=0.1),
    }

    # Disk — handle Windows vs Linux path
    try:
        disk = psutil.disk_usage('/')
        snapshot["disk_usage"] = {
            "total_gb": round(disk.total / 1e9, 2),
            "free_gb": round(disk.free / 1e9, 2),
            "percent_used": disk.percent
        }
    except Exception:
        try:
            disk = psutil.disk_usage('C:\\')
            snapshot["disk_usage"] = {
                "total_gb": round(disk.total / 1e9, 2),
                "free_gb": round(disk.free / 1e9, 2),
                "percent_used": disk.percent
            }
        except Exception:
            snapshot["disk_usage"] = {"error": "Could not read disk"}

    # Save snapshot
    filename = f"volatile_{timestamp.replace(':', '-')}.json"
    filepath = os.path.join(FORENSICS_DIR, filename)
    with open(filepath, 'w') as f:
        json.dump(snapshot, f, indent=2)

    return {
        "snapshot": snapshot,
        "saved_to": filepath,
        "isl_topic": "Topic 6: Capturing Volatile Data"
    }


@router.get("/admin/forensics/snapshots")
async def list_forensic_snapshots(
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Lists all saved forensic snapshot files.
    PLAIN ENGLISH: Shows all previously captured snapshots.
    Phase: 9 | Sprint: 9-1
    """
    if not os.path.exists(FORENSICS_DIR):
        return {"snapshots": [], "total": 0}
    files = sorted(
        [f for f in os.listdir(FORENSICS_DIR) if f.endswith('.json')],
        reverse=True
    )
    return {"snapshots": files, "total": len(files)}
