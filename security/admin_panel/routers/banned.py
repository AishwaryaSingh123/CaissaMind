"""
TECHNICAL: Admin panel endpoint for managing banned IPs and users.
           CRUD operations on persistent ban lists.
           ISL coverage: Topic 3 (Ban Management).
PLAIN ENGLISH: The admin page where you can see who is banned,
               add new bans, and remove existing bans.
Phase: 9 | Sprint: 9-1
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from security.admin_panel.auth import require_admin_auth, require_ip_whitelist
from security.database.banned_ips import BannedIPStore
from security.database.banned_users import BannedUserStore
from security.anomaly.anomaly_logger import AnomalyLogger

router = APIRouter()

# Shared stores — initialised in main.py
_ip_store: BannedIPStore | None = None
_user_store: BannedUserStore | None = None


def set_stores(ip_store: BannedIPStore, user_store: BannedUserStore) -> None:
    """
    TECHNICAL: Sets shared store instances for this router.
    PLAIN ENGLISH: Connects this router to the ban databases.
    Phase: 9 | Sprint: 9-1
    """
    global _ip_store, _user_store
    _ip_store = ip_store
    _user_store = user_store


def _get_ip_store() -> BannedIPStore:
    """
    TECHNICAL: Returns the shared BannedIPStore or creates default.
    PLAIN ENGLISH: Gets the IP ban database.
    Phase: 9 | Sprint: 9-1
    """
    global _ip_store
    if _ip_store is None:
        _ip_store = BannedIPStore()
    return _ip_store


def _get_user_store() -> BannedUserStore:
    """
    TECHNICAL: Returns the shared BannedUserStore or creates default.
    PLAIN ENGLISH: Gets the user ban database.
    Phase: 9 | Sprint: 9-1
    """
    global _user_store
    if _user_store is None:
        _user_store = BannedUserStore()
    return _user_store


class BanIPRequest(BaseModel):
    """
    TECHNICAL: Request body for banning an IP.
    PLAIN ENGLISH: Data needed to ban an IP address.
    Phase: 9 | Sprint: 9-1
    """
    ip_address: str
    reason: str = ""


class BanUserRequest(BaseModel):
    """
    TECHNICAL: Request body for banning a user.
    PLAIN ENGLISH: Data needed to ban a username.
    Phase: 9 | Sprint: 9-1
    """
    username: str
    reason: str = ""


@router.get("/admin/banned/ips")
async def list_banned_ips(
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Returns all banned IPs from persistent store.
    PLAIN ENGLISH: Shows the full IP ban list.
    Phase: 9 | Sprint: 9-1
    """
    store = _get_ip_store()
    return {"banned_ips": store.list_banned(), "total": store.count()}


@router.post("/admin/banned/ips")
async def ban_ip(
    req: BanIPRequest,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Adds IP to persistent ban list.
    PLAIN ENGLISH: Bans an IP address.
    Phase: 9 | Sprint: 9-1
    """
    store = _get_ip_store()
    success = store.ban_ip(req.ip_address, req.reason, banned_by=ip)
    if not success:
        raise HTTPException(400, f"IP {req.ip_address} already banned")
    AnomalyLogger().log_event(
        event_type="ADMIN_IP_BANNED", source_ip=ip, severity="MEDIUM",
        destination="/admin/banned/ips",
        details={"target_ip": req.ip_address, "reason": req.reason, "action": "IP_BANNED"},
    )
    return {"banned": True, "ip_address": req.ip_address}


@router.delete("/admin/banned/ips/{ip_address}")
async def unban_ip(
    ip_address: str,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Removes IP from persistent ban list.
    PLAIN ENGLISH: Unbans an IP address.
    Phase: 9 | Sprint: 9-1
    """
    store = _get_ip_store()
    success = store.unban_ip(ip_address)
    if not success:
        raise HTTPException(404, f"IP {ip_address} not found in ban list")
    AnomalyLogger().log_event(
        event_type="ADMIN_IP_UNBANNED", source_ip=ip, severity="LOW",
        destination=f"/admin/banned/ips/{ip_address}",
        details={"target_ip": ip_address, "action": "IP_UNBANNED"},
    )
    return {"unbanned": True, "ip_address": ip_address}


@router.get("/admin/banned/users")
async def list_banned_users(
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Returns all banned users from persistent store.
    PLAIN ENGLISH: Shows the full user ban list.
    Phase: 9 | Sprint: 9-1
    """
    store = _get_user_store()
    return {"banned_users": store.list_banned(), "total": store.count()}


@router.post("/admin/banned/users")
async def ban_user(
    req: BanUserRequest,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Adds user to persistent ban list.
    PLAIN ENGLISH: Bans a username.
    Phase: 9 | Sprint: 9-1
    """
    store = _get_user_store()
    success = store.ban_user(req.username, req.reason, banned_by=ip)
    if not success:
        raise HTTPException(400, f"User {req.username} already banned")
    AnomalyLogger().log_event(
        event_type="ADMIN_USER_BANNED", source_ip=ip, severity="MEDIUM",
        destination="/admin/banned/users",
        details={"target_user": req.username, "reason": req.reason, "action": "USER_BANNED"},
    )
    return {"banned": True, "username": req.username}


@router.delete("/admin/banned/users/{username}")
async def unban_user(
    username: str,
    ip: str = Depends(require_ip_whitelist),
    _auth: dict = Depends(require_admin_auth),
):
    """
    TECHNICAL: Removes user from persistent ban list.
    PLAIN ENGLISH: Unbans a username.
    Phase: 9 | Sprint: 9-1
    """
    store = _get_user_store()
    success = store.unban_user(username)
    if not success:
        raise HTTPException(404, f"User {username} not found in ban list")
    AnomalyLogger().log_event(
        event_type="ADMIN_USER_UNBANNED", source_ip=ip, severity="LOW",
        destination=f"/admin/banned/users/{username}",
        details={"target_user": username, "action": "USER_UNBANNED"},
    )
    return {"unbanned": True, "username": username}
