"""
TECHNICAL: Admin panel endpoint for viewing and querying security logs.
           Provides real-time and historical security event access.
           ISL coverage: Topic 7 (Traffic Analysis dashboard).
PLAIN ENGLISH: The admin dashboard page that shows all security
               events — you can see brute force attempts, replay
               attacks, port scans, and everything else in real time.
Phase: 9 | Sprint: 9-1
"""
import os
from fastapi import APIRouter, Depends, Query
from security.admin_panel.auth import require_ip_whitelist, require_admin_auth
from security.anomaly.anomaly_logger import AnomalyLogger

router = APIRouter()

# Shared logger instance — initialised in main.py
_anomaly_logger: AnomalyLogger | None = None


def set_anomaly_logger(al: AnomalyLogger) -> None:
    """
    TECHNICAL: Sets the shared AnomalyLogger instance for this router.
    PLAIN ENGLISH: Connects this router to the security event database.
    Phase: 9 | Sprint: 9-1
    """
    global _anomaly_logger
    _anomaly_logger = al


def _get_logger() -> AnomalyLogger:
    """
    TECHNICAL: Returns the shared AnomalyLogger or creates a default.
    PLAIN ENGLISH: Gets the event logger, creating one if needed.
    Phase: 9 | Sprint: 9-1
    """
    global _anomaly_logger
    if _anomaly_logger is None:
        _anomaly_logger = AnomalyLogger()
    return _anomaly_logger


@router.get("/admin/logs/recent")
async def get_recent_logs(
    limit: int = Query(default=50, ge=1, le=500),
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Returns N most recent security events from SQLite.
               Requires both IP whitelist AND valid JWT (2-factor admin gate).
    PLAIN ENGLISH: Shows the latest security alerts — must be logged in as admin.
    Phase: 9-security
    """
    al = _get_logger()
    events = al.get_recent_events(limit)
    return {"events": events, "count": len(events)}


@router.get("/admin/logs/stats")
async def get_log_stats(
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Returns aggregate security event statistics.
               Requires both IP whitelist AND valid JWT.
    PLAIN ENGLISH: Shows a summary of all detected threats — must be logged in as admin.
    Phase: 9-security
    """
    al = _get_logger()
    stats = al.get_stats()
    return {"stats": stats}


@router.get("/admin/logs/export/xml")
async def export_logs_xml(
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Triggers XML export of security events.
               File saved to data/exports/ directory.
               Requires both IP whitelist AND valid JWT.
    PLAIN ENGLISH: Exports security events as an XML file — must be logged in as admin.
    Phase: 9-security
    """
    al = _get_logger()
    export_dir = os.getenv("EXPORT_DIR", "./data/exports")
    os.makedirs(export_dir, exist_ok=True)
    from datetime import datetime, timezone
    filename = f"security_events_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.xml"
    output_path = os.path.join(export_dir, filename)
    al.export_xml(output_path)
    return {
        "exported_to": output_path,
        "format": "XML",
        "isl_topic": "Topic 4: PCAP Analysis"
    }
