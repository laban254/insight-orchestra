import re
import threading
import time
from collections.abc import Callable
from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import require_role, require_user
from app.services.user_store import Role, UserRecord
from app.services.workspace_store import get_workspace_store

router = APIRouter(prefix="/workspaces", tags=["workspaces"])
_store = get_workspace_store()

# Auth posture: with AUTH_ENABLED=False (the default, single-tenant/localhost
# case) these routes stay exactly as unauthenticated as before — every
# read/write/list reaches every workspace, same as always. Once auth is on,
# reads require any signed-in role, writes require member/admin (see
# require_role below), and every workspace belongs to the user who created it:
# members see and change only their own, admins see all. Workspaces saved
# before ownership existed have no owner and are therefore admin-only. Other
# users' workspaces answer 404, not 403, so ids can't be probed. The
# /sessions/share size cap (MAX_SHARE_BYTES) is the one hard limit that applies
# regardless.

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


# updatedAt drives list ordering and eviction; rapid saves can land in the
# same millisecond, so keep the timestamp strictly monotonic.
def _make_monotonic_ms() -> Callable[[], int]:
    lock = threading.Lock()
    last = 0

    def now_ms() -> int:
        nonlocal last
        with lock:
            now = int(time.time() * 1000)
            if now <= last:
                now = last + 1
            last = now
            return now

    return now_ms


_now_ms = _make_monotonic_ms()


def _acting_user(user: object) -> UserRecord | None:
    """The signed-in user, or None when auth is off (or the dependency wasn't resolved)."""
    return cast(UserRecord, user) if isinstance(user, dict) else None


def _can_access(record: dict[str, Any] | None, user: UserRecord | None) -> bool:
    if user is None:  # auth disabled: single-tenant, everything is shared
        return True
    if user["role"] == Role.ADMIN.value:
        return True
    if record is None:
        return False
    return record.get("ownerId") == user["id"]


def _validate_id(workspace_id: str) -> str:
    if not _ID_RE.match(workspace_id):
        raise HTTPException(status_code=400, detail="Invalid workspace id.")
    return workspace_id


class WorkspaceUpsert(BaseModel):
    datasetName: str = Field(min_length=1, max_length=200)
    # Opaque dataset-registry id. Records written before the registry
    # existed carry an empty string; the UI treats those as unloadable
    # rather than restoring a workspace whose data it can't reach.
    datasetId: str = Field(default="", max_length=64)
    createdAt: int | None = None
    state: dict


@router.get("")
async def list_workspaces(_user: UserRecord | None = Depends(require_user)):
    """List saved workspaces (metadata only), most recently updated first."""
    user = _acting_user(_user)
    metas = [m for m in _store.list_metas() if _can_access(m, user)]
    return {"workspaces": [{k: v for k, v in m.items() if k != "ownerId"} for m in metas]}


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: str, _user: UserRecord | None = Depends(require_user)):
    """Fetch a full workspace record (metadata + saved state)."""
    record = _store.get(_validate_id(workspace_id))
    if record is None or not _can_access(record, _acting_user(_user)):
        raise HTTPException(status_code=404, detail="Workspace not found.")
    return record


@router.put("/{workspace_id}")
async def upsert_workspace(
    workspace_id: str,
    payload: WorkspaceUpsert,
    _user: UserRecord | None = Depends(require_role(Role.MEMBER)),
):
    """Create or update a workspace. The saved state replaces any previous one."""
    _validate_id(workspace_id)
    user = _acting_user(_user)
    now_ms = _now_ms()
    existing = _store.get(workspace_id)
    if existing is not None and not _can_access(existing, user):
        raise HTTPException(status_code=404, detail="Workspace not found.")
    owner = (existing or {}).get("ownerId") or (user["id"] if user else None)
    record = {
        "ownerId": owner,
        "id": workspace_id,
        "datasetName": payload.datasetName,
        "datasetId": payload.datasetId,
        "createdAt": payload.createdAt or (existing or {}).get("createdAt") or now_ms,
        "updatedAt": now_ms,
        "state": payload.state,
    }
    return _store.upsert(record)


@router.delete("/{workspace_id}")
async def delete_workspace(
    workspace_id: str, _user: UserRecord | None = Depends(require_role(Role.MEMBER))
):
    """Delete a saved workspace."""
    _validate_id(workspace_id)
    existing = _store.get(workspace_id)
    if existing is not None and not _can_access(existing, _acting_user(_user)):
        raise HTTPException(status_code=404, detail="Workspace not found.")
    _store.delete(workspace_id)
    return {"status": "deleted"}
