"""
TECHNICAL: Admin panel endpoint for security metrics dashboard.
           Aggregates detector statistics for display.
           ISL coverage: Topic 7 (Traffic Analysis metrics).
PLAIN ENGLISH: The admin dashboard that shows security statistics —
               how many attacks detected, how many IPs blocked,
               system health status.
Phase: 9 | Sprint: 9-1
"""
from fastapi import APIRouter, Depends
from security.admin_panel.auth import require_ip_whitelist

router = APIRouter()

# Detector references — set from main.py
_detectors: dict = {}


def set_detectors(detectors: dict) -> None:
    """
    TECHNICAL: Sets references to active detector instances.
    PLAIN ENGLISH: Connects this router to the security detectors.
    Phase: 9 | Sprint: 9-1
    """
    global _detectors
    _detectors = detectors


@router.get("/admin/metrics")
async def get_all_metrics(
    ip: str = Depends(require_ip_whitelist)
):
    """
    TECHNICAL: Aggregates stats from all active detectors.
               Returns combined metrics for admin dashboard.
    PLAIN ENGLISH: Returns a complete overview of security status.
    Phase: 9 | Sprint: 9-1
    """
    metrics = {}
    for name, detector in _detectors.items():
        if hasattr(detector, 'get_stats'):
            metrics[name] = detector.get_stats()
    return {"metrics": metrics, "detectors_active": len(_detectors)}


@router.get("/admin/metrics/brute_force")
async def get_brute_force_metrics(
    ip: str = Depends(require_ip_whitelist)
):
    """
    TECHNICAL: Returns brute force detector-specific metrics.
    PLAIN ENGLISH: Shows brute force detection stats.
    Phase: 9 | Sprint: 9-1
    """
    detector = _detectors.get("brute_force")
    if detector:
        return {"brute_force": detector.get_stats()}
    return {"brute_force": None, "message": "Detector not active"}


@router.get("/admin/metrics/replay")
async def get_replay_metrics(
    ip: str = Depends(require_ip_whitelist)
):
    """
    TECHNICAL: Returns replay attack detector-specific metrics.
    PLAIN ENGLISH: Shows replay detection stats.
    Phase: 9 | Sprint: 9-1
    """
    detector = _detectors.get("replay")
    if detector:
        return {
            "replay": {
                "window_size": detector.get_window_size(),
                "replay_count": detector.get_replay_count()
            }
        }
    return {"replay": None, "message": "Detector not active"}


@router.get("/admin/metrics/port_scan")
async def get_port_scan_metrics(
    ip: str = Depends(require_ip_whitelist)
):
    """
    TECHNICAL: Returns port scan detector-specific metrics.
    PLAIN ENGLISH: Shows port scan detection stats.
    Phase: 9 | Sprint: 9-1
    """
    detector = _detectors.get("port_scan")
    if detector:
        return {"port_scan": detector.get_stats()}
    return {"port_scan": None, "message": "Detector not active"}


@router.get("/admin/metrics/fingerprint")
async def get_fingerprint_metrics(
    ip: str = Depends(require_ip_whitelist)
):
    """
    TECHNICAL: Returns IP fingerprinter-specific metrics.
    PLAIN ENGLISH: Shows fingerprinting stats.
    Phase: 9 | Sprint: 9-1
    """
    detector = _detectors.get("fingerprint")
    if detector:
        return {"fingerprint": detector.get_stats()}
    return {"fingerprint": None, "message": "Detector not active"}
