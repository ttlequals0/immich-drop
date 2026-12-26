"""
Immich Drop Uploader – Backend (FastAPI, simplified)
----------------------------------------------------
- Serves static frontend (no settings UI)
- Uploads to Immich using values from .env ONLY
- Duplicate checks (local SHA-1 DB + optional Immich bulk-check)
- WebSocket progress per session
- Ephemeral "Connected" banner via /api/ping
"""

from __future__ import annotations

import asyncio
import binascii
import io
import json
import hashlib
import os
import re
import secrets
import shutil
import time
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

import httpx
import logging
from fastapi import FastAPI, HTTPException, UploadFile, WebSocket, WebSocketDisconnect, Request, Form
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, RedirectResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.websockets import WebSocketState
from starlette.middleware.sessions import SessionMiddleware
from PIL import Image, ExifTags
try:
    import qrcode
except Exception:
    qrcode = None

from app.config import Settings, load_settings
from app import db, immich_client
from app.immich_client import to_immich_iso
from app.job_manager import cleanup_expired
from version import VERSION


# ---- Lifespan for shared resources ----
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle - initialize and cleanup shared resources."""
    logger.info(f"Starting immich-drop v{VERSION}")
    # Startup: create shared httpx client for connection pooling
    app.state.httpx_client = httpx.AsyncClient(timeout=30.0)

    async def _job_cleanup_loop():
        while True:
            await asyncio.sleep(60)
            with suppress(Exception):
                cleanup_expired()
            with suppress(Exception):
                cleanup_stale_chunks()

    cleanup_task = asyncio.create_task(_job_cleanup_loop())
    yield
    # Shutdown: stop background work and close the shared client
    cleanup_task.cancel()
    with suppress(asyncio.CancelledError):
        await cleanup_task
    await app.state.httpx_client.aclose()


# ---- App & static ----
app = FastAPI(title="Immich Drop Uploader (Python)", lifespan=lifespan)
# Wildcard origins must not be combined with credentials; the frontend is
# same-origin and API clients (iOS Shortcuts) do not use cookies.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global settings (read-only at runtime)
SETTINGS: Settings = load_settings()

# Basic logging setup using settings
logging.basicConfig(level=SETTINGS.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# Third-party libraries log large volumes at DEBUG; keep them at WARNING
# regardless of the app LOG_LEVEL. httpx stays at INFO: its one-line-per-request
# entries are the only record of individual Immich API calls.
for _noisy in ("PIL", "python_multipart", "httpcore", "urllib3", "websockets", "charset_normalizer"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.INFO)
logger = logging.getLogger("immich_drop")

# Cookie-based session for short-lived auth token storage (no persistence)
app.add_middleware(SessionMiddleware, secret_key=SETTINGS.session_secret, same_site="lax")

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

# Chunk upload storage
CHUNK_ROOT = os.getenv("CHUNK_DIR", "/data/chunks")
try:
    os.makedirs(CHUNK_ROOT, exist_ok=True)
except Exception:
    pass
_CHUNK_ROOT_RESOLVED = Path(CHUNK_ROOT).resolve()
_CHUNK_ROOT_PREFIX = str(_CHUNK_ROOT_RESOLVED) + os.sep
# Age at which abandoned chunk directories are swept
CHUNK_TTL_SECONDS = 6 * 60 * 60

# Album cache
ALBUM_ID: Optional[str] = None
# Lock to prevent concurrent album creation race conditions
_album_lock = asyncio.Lock()

def reset_album_cache() -> None:
    """Invalidate the cached Immich album id so next use re-resolves it."""
    global ALBUM_ID
    ALBUM_ID = None

# ---------- DB (local dedupe cache) ----------
# All tables (uploads, invites, platform_cookies, upload_events) are created
# once at startup in db.init_db().

db.configure(SETTINGS.state_db)
db.init_db()

def db_lookup_checksum(checksum: str) -> Optional[dict]:
    """Return a record for the given checksum if seen before (None if not)."""
    conn = db.connect()
    cur = conn.cursor()
    cur.execute("SELECT checksum, immich_asset_id FROM uploads WHERE checksum = ?", (checksum,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"checksum": row[0], "immich_asset_id": row[1]}
    return None

def db_lookup_device_asset(device_asset_id: str) -> bool:
    """True if a deviceAssetId has been uploaded by this service previously."""
    conn = db.connect()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM uploads WHERE device_asset_id = ?", (device_asset_id,))
    row = cur.fetchone()
    conn.close()
    return bool(row)

def db_insert_upload(checksum: str, filename: str, size: int, device_asset_id: str, immich_asset_id: Optional[str], created_at: str) -> None:
    """Insert a newly-uploaded asset into the local cache (ignore on duplicates)."""
    conn = db.connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO uploads (checksum, filename, size, device_asset_id, immich_asset_id, created_at) VALUES (?,?,?,?,?,?)",
        (checksum, filename, size, device_asset_id, immich_asset_id, created_at)
    )
    conn.commit()
    conn.close()

# ---------- WebSocket hub ----------

class SessionHub:
    """Holds WebSocket connections per session and broadcasts progress updates."""
    def __init__(self) -> None:
        self.sessions: Dict[str, List[WebSocket]] = {}

    async def connect(self, session_id: str, ws: WebSocket) -> None:
        """Register a newly accepted WebSocket under the given session id."""
        self.sessions.setdefault(session_id, []).append(ws)

    def _cleanup_closed(self, session_id: str) -> None:
        """Drop closed sockets and cleanup empty session buckets."""
        if session_id not in self.sessions:
            return
        self.sessions[session_id] = [w for w in self.sessions[session_id] if w.client_state == WebSocketState.CONNECTED]
        if not self.sessions[session_id]:
            del self.sessions[session_id]

    async def send(self, session_id: str, payload: dict) -> None:
        """Broadcast a JSON payload to all sockets for one session."""
        conns = self.sessions.get(session_id, [])
        for ws in list(conns):
            try:
                await ws.send_text(json.dumps(payload))
            except Exception:
                try:
                    await ws.close()
                except Exception:
                    pass
        self._cleanup_closed(session_id)

    async def disconnect(self, session_id: str, ws: WebSocket) -> None:
        """Remove a socket from the hub and close it (best-effort)."""
        if session_id in self.sessions and ws in self.sessions[session_id]:
            self.sessions[session_id].remove(ws)
            self._cleanup_closed(session_id)
        # Only try to close if the connection is still open
        if ws.client_state == WebSocketState.CONNECTED:
            try:
                await ws.close()
            except Exception:
                pass

hub = SessionHub()

# ---------- Helpers ----------

def sha1_hex(file_bytes: bytes) -> str:
    """Return SHA-1 hex digest of file_bytes."""
    h = hashlib.sha1()
    h.update(file_bytes)
    return h.hexdigest()

_ID_RE = re.compile(r"^[0-9a-fA-F][0-9a-fA-F\-]{0,63}$")


def _validate_id(value: Optional[str]) -> str:
    """Reject any session/item id that isn't UUID or short hex.

    Frontend now generates UUIDs via crypto.randomUUID(). We accept the legacy
    hex+dash shape for in-flight uploads from old tabs but block anything with
    path separators, dots, or other special characters.
    """
    v = (value or "").strip()
    if not v or not _ID_RE.match(v):
        raise HTTPException(status_code=400, detail="invalid id")
    return v


def sanitize_filename(name: Optional[str]) -> str:
    """Return a minimally sanitized filename that preserves the original name.

    - Removes control characters (\x00-\x1F, \x7F)
    - Replaces path separators ('/' and '\\') with underscore
    - Falls back to 'file' if empty
    Other Unicode characters and spaces are preserved.
    """
    if not name:
        return "file"
    cleaned_chars = []
    for ch in str(name):
        o = ord(ch)
        if o < 32 or o == 127:
            continue
        if ch in ('/', '\\'):
            cleaned_chars.append('_')
        else:
            cleaned_chars.append(ch)
    cleaned = ''.join(cleaned_chars).strip()
    return cleaned or "file"

def read_exif_datetimes(file_bytes: bytes):
    """
    Extract EXIF DateTimeOriginal / ModifyDate values when possible.
    Returns (created, modified) as datetime or (None, None) on failure.
    """
    created = modified = None
    try:
        with Image.open(io.BytesIO(file_bytes)) as im:
            exif = getattr(im, "_getexif", lambda: None)() or {}
            if exif:
                tags = {ExifTags.TAGS.get(k, k): v for k, v in exif.items()}
                dt_original = tags.get("DateTimeOriginal") or tags.get("CreateDate")
                dt_modified = tags.get("ModifyDate") or dt_original
                def parse_dt(s: str):
                    try:
                        return datetime.strptime(s, "%Y:%m:%d %H:%M:%S")
                    except Exception:
                        return None
                if isinstance(dt_original, str):
                    created = parse_dt(dt_original)
                if isinstance(dt_modified, str):
                    modified = parse_dt(dt_modified)
    except Exception:
        pass
    return created, modified

def immich_headers(request: Optional[Request] = None) -> dict:
    """Headers for Immich API calls using either session access token or API key."""
    headers = {"Accept": "application/json"}
    token = None
    try:
        if request is not None:
            token = request.session.get("accessToken")
    except Exception:
        token = None
    if token and request.session.get("isApiKey"):
        headers["x-api-key"] = token
    elif token:
        headers["Authorization"] = f"Bearer {token}"
    elif SETTINGS.immich_api_key:
        headers["x-api-key"] = SETTINGS.immich_api_key
    return headers

async def get_or_create_album(request: Optional[Request] = None, album_name_override: Optional[str] = None) -> Optional[str]:
    """Get existing album by name or create a new one. Returns album ID or None.

    Uses a lock to prevent race conditions when multiple concurrent uploads
    try to create the same album simultaneously.
    """
    global ALBUM_ID
    album_name = album_name_override if album_name_override is not None else SETTINGS.album_name
    # Skip if no album name configured
    if not album_name:
        return None
    # Return cached album ID if already fetched and using default settings name
    if album_name_override is None and ALBUM_ID:
        return ALBUM_ID

    # Use lock to prevent concurrent album creation race conditions
    async with _album_lock:
        # Double-check cache after acquiring lock (another request may have set it)
        if album_name_override is None and ALBUM_ID:
            return ALBUM_ID

        found_id = await immich_client.find_or_create_album(
            app.state.httpx_client,
            SETTINGS.normalized_base_url,
            immich_headers(request),
            album_name,
            description="Auto-created album for Immich Drop uploads",
        )
        if found_id and album_name_override is None:
            ALBUM_ID = found_id
            logger.info("Resolved album '%s' to ID: %s", album_name, ALBUM_ID)
        return found_id

async def add_asset_to_album(asset_id: str, request: Optional[Request] = None, album_id_override: Optional[str] = None, album_name_override: Optional[str] = None, headers_override: Optional[dict] = None) -> bool:
    """Add an asset to the configured album. Returns True on success."""
    album_id = album_id_override
    if not album_id:
        album_id = await get_or_create_album(request=request, album_name_override=album_name_override)
    if not album_id or not asset_id:
        return False
    return await immich_client.add_to_album(
        app.state.httpx_client, SETTINGS.normalized_base_url, headers_override or immich_headers(request), album_id, asset_id
    )

async def immich_ping() -> bool:
    """Best-effort reachability check against a few Immich endpoints."""
    if not SETTINGS.immich_api_key:
        return False
    return await immich_client.ping(app.state.httpx_client, SETTINGS.normalized_base_url, immich_headers())

async def immich_bulk_check(checks: List[dict]) -> Dict[str, dict]:
    """Try Immich bulk upload check; return map id->result (or empty on failure)."""
    return await immich_client.bulk_upload_check(
        app.state.httpx_client, SETTINGS.normalized_base_url, immich_headers(), checks
    )

async def send_progress(session_id: str, item_id: str, status: str, progress: int = 0, message: str = "", response_id: Optional[str] = None) -> None:
    """Push a progress update over WebSocket for one queue item."""
    await hub.send(session_id, {
        "item_id": item_id,
        "status": status,
        "progress": progress,
        "message": message,
        "responseId": response_id,
    })

# ---------- Routes ----------

@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """Serve the SPA (frontend/index.html) or redirect to login if disabled."""
    if not SETTINGS.public_upload_page_enabled:
        return RedirectResponse(url="/login")
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))

@app.get("/login", response_class=HTMLResponse)
async def login_page(_: Request) -> HTMLResponse:
    """Serve the login page."""
    return FileResponse(os.path.join(FRONTEND_DIR, "login.html"))

@app.get("/menu", response_class=HTMLResponse)
async def menu_page(request: Request) -> HTMLResponse:
    """Serve the menu page for creating invite links. Requires login."""
    if not request.session.get("accessToken"):
        return RedirectResponse(url="/login")
    return FileResponse(os.path.join(FRONTEND_DIR, "menu.html"))

try:
    with open(os.path.join(FRONTEND_DIR, "favicon.png"), "rb") as _f:
        _FAVICON_BYTES: Optional[bytes] = _f.read()
except Exception:
    _FAVICON_BYTES = None

@app.get("/favicon.ico")
async def favicon() -> Response:
    """Serve favicon from /static/favicon.png if present (avoids 404 noise)."""
    if _FAVICON_BYTES:
        return Response(content=_FAVICON_BYTES, media_type="image/png")
    return Response(status_code=204)

@app.post("/api/ping")
async def api_ping() -> dict:
    """Connectivity test endpoint used by the UI to display a temporary banner."""
    if not SETTINGS.test_connection_enabled:
        return {"ok": False, "disabled": True}
    return {
        "ok": await immich_ping(),
        "base_url": SETTINGS.normalized_base_url if SETTINGS.test_connection_show_hostname else None,
        "album_name": SETTINGS.album_name if SETTINGS.album_name else None,
    }

@app.get("/api/config")
async def api_config() -> dict:
    """Expose minimal public configuration flags for the frontend."""
    return {
        "public_upload_page_enabled": SETTINGS.public_upload_page_enabled,
        "chunked_uploads_enabled": SETTINGS.chunked_uploads_enabled,
        "chunk_size_mb": SETTINGS.chunk_size_mb,
        "version": VERSION,
        "social_media_uploads": SETTINGS.social_media_uploads,
        "test_connection_enabled": SETTINGS.test_connection_enabled,
    }

@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    """WebSocket endpoint for pushing per-item upload progress."""
    await ws.accept()
    try:
        init = await ws.receive_text()
        data = json.loads(init)
        session_id = data.get("session_id") or "default"
    except Exception:
        session_id = "default"
    # If this is the first socket for a (possibly new) session, reset album cache
    # so a freshly opened page can rotate the drop album by renaming the old one.
    if session_id not in hub.sessions:
        reset_album_cache()
    await hub.connect(session_id, ws)

    # keepalive to avoid proxy idle timeouts
    try:
        while True:
            msg_task = asyncio.create_task(ws.receive_text())
            keep_task = asyncio.create_task(asyncio.sleep(30))
            done, pending = await asyncio.wait({msg_task, keep_task}, return_when=asyncio.FIRST_COMPLETED)
            if msg_task in done:
                try:
                    _ = msg_task.result()
                except RuntimeError:
                    # Client disconnected during receive
                    break
            else:
                await ws.send_text('{"type":"ping"}')
            for t in pending:
                t.cancel()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await hub.disconnect(session_id, ws)

# ---------- Upload core (shared by whole-file and chunked paths) ----------

def check_invite_for_upload(request: Request, invite_token: str, session_id: str):
    """Validate a locally-created invite token for an upload attempt.

    Returns (error, album_id, album_name) where error is
    (ws_message, error_key, http_status) or None when the invite is usable.
    """
    # Reserved for API claims (authorize_extension_api); a client must not match it
    if str(session_id or "").startswith("extension-api"):
        return ("Invalid session", "invalid_invite", 403), None, None
    try:
        conn = db.connect()
        cur = conn.cursor()
        cur.execute("SELECT token, album_id, album_name, max_uses, used_count, expires_at, COALESCE(claimed,0), claimed_by_session, password_hash, COALESCE(disabled,0) FROM invites WHERE token = ?", (invite_token,))
        row = cur.fetchone()
        conn.close()
    except Exception as e:
        logger.exception("Invite lookup error: %s", e)
        row = None
    if not row:
        return ("Invalid invite token", "invalid_invite", 403), None, None
    _, album_id, album_name, max_uses, used_count, expires_at, claimed, claimed_by_session, password_hash, disabled = row
    # Admin deactivation check
    try:
        if int(disabled) == 1:
            return ("Invite disabled", "invite_disabled", 403), None, None
    except Exception:
        pass
    # If invite requires password, ensure this session is authorized
    if password_hash:
        try:
            ia = request.session.get("inviteAuth") or {}
            if not ia.get(invite_token):
                return ("Password required", "invite_password_required", 403), None, None
        except Exception:
            return ("Password required", "invite_password_required", 403), None, None
    # Expiry check
    if expires_at:
        try:
            if datetime.utcnow() > datetime.fromisoformat(expires_at):
                return ("Invite expired", "invite_expired", 403), None, None
        except Exception:
            pass
    # One-time claim or multi-use enforcement
    try:
        max_uses_int = int(max_uses) if max_uses is not None else -1
    except Exception:
        max_uses_int = -1
    if max_uses_int == 1:
        if claimed:
            # Allow same session to continue; block different sessions
            if claimed_by_session and claimed_by_session != session_id:
                return ("Invite already used", "invite_claimed", 403), None, None
        else:
            # Atomically claim the one-time invite to prevent concurrent use
            try:
                connc = db.connect()
                curc = connc.cursor()
                curc.execute(
                    "UPDATE invites SET claimed = 1, claimed_at = CURRENT_TIMESTAMP, claimed_by_session = ? WHERE token = ? AND (claimed IS NULL OR claimed = 0)",
                    (session_id, invite_token)
                )
                connc.commit()
                changed = connc.total_changes
                connc.close()
            except Exception as e:
                logger.exception("Invite claim failed: %s", e)
                return ("Invite claim failed", "invite_claim_failed", 500), None, None
            if changed == 0:
                # Someone else just claimed; re-check owner
                try:
                    conn2 = db.connect()
                    cur2 = conn2.cursor()
                    cur2.execute("SELECT claimed_by_session FROM invites WHERE token = ?", (invite_token,))
                    owner_row = cur2.fetchone()
                    conn2.close()
                    owner = owner_row[0] if owner_row else None
                except Exception:
                    owner = None
                if not owner or owner != session_id:
                    return ("Invite already used", "invite_claimed", 403), None, None
    else:
        # Usage check for multi-use (max_uses < 0 => indefinite)
        if (used_count or 0) >= (max_uses_int if max_uses_int >= 0 else 10**9):
            return ("Invite already used up", "invite_exhausted", 403), None, None
    return None, album_id, album_name

# ---------- Immich native Shared Links (immich-public-proxy compatible) ----------
# Lets a link created directly in Immich (Sharing -> Create link, with
# "Allow public user to upload" enabled) be used at /invite/{key} without any
# local invite record. Metadata (name/password/expiry/album) is always read
# live from Immich; the upload and album-add calls authenticate with the share
# key alone, matching the key-only trust model immich-public-proxy uses for
# viewing shares. The pre-upload duplicate check in process_upload still runs
# with the app's own credentials, so IMMICH_API_KEY is not made optional by
# this flow.

def _share_token_for(request: Request, key: str) -> Optional[str]:
    """This visitor's Immich unlock token for a password-protected share, if any.

    Stored per browser session by immich_share_auth. It must never live in the
    shared httpx client's cookie jar, which is process-wide.
    """
    try:
        return (request.session.get("immichShareTokens") or {}).get(key)
    except Exception:
        return None

def _immich_share_from_result(result: dict) -> dict:
    album = result.get("album") or {}
    return {
        "albumId": album.get("id"),
        "albumName": album.get("albumName"),
        "type": result.get("type"),
        "allowUpload": bool(result.get("allowUpload")),
        "expiresAt": result.get("expiresAt"),
        "description": result.get("description"),
    }

async def fetch_immich_share(request: Request, key: str) -> tuple[Optional[dict], int]:
    """Look up an Immich shared link by key, scoped to this visitor's session."""
    result, status = await immich_client.get_shared_link(
        app.state.httpx_client, SETTINGS.normalized_base_url, key, share_token=_share_token_for(request, key)
    )
    if status == 200 and result:
        return _immich_share_from_result(result), 200
    return None, status

async def check_immich_share_for_upload(request: Request, key: str):
    """Validate an Immich native Shared Link (by key) for an upload attempt.

    Returns (error, album_id, album_name, share_key) with the same error
    shape as check_invite_for_upload; share_key signals the caller to
    authenticate Immich calls with the share key instead of admin creds.
    """
    data, status = await fetch_immich_share(request, key)
    if status == 401:
        return ("Password required", "invite_password_required", 403), None, None, None
    if not data:
        return ("Invalid invite token", "invalid_invite", 403), None, None, None
    if data.get("type") != "ALBUM" or not data.get("albumId"):
        return ("Share does not target an album", "invalid_invite", 403), None, None, None
    if not data.get("allowUpload"):
        return ("Share does not allow uploads", "invite_disabled", 403), None, None, None
    expires_at = data.get("expiresAt")
    if expires_at:
        try:
            exp = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
            if datetime.now(timezone.utc) > exp:
                return ("Invite expired", "invite_expired", 403), None, None, None
        except Exception:
            pass
    return None, data.get("albumId"), data.get("albumName"), key

async def check_invite_or_share_for_upload(request: Request, invite_token: str, session_id: str):
    """Resolve an invite_token against local invites, falling back to an
    Immich native Shared Link key. Returns (error, album_id, album_name, share_key)."""
    try:
        conn = db.connect()
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM invites WHERE token = ?", (invite_token,))
        is_local = cur.fetchone() is not None
        conn.close()
    except Exception:
        is_local = False
    if is_local:
        error, album_id, album_name = check_invite_for_upload(request, invite_token, session_id)
        return error, album_id, album_name, None
    return await check_immich_share_for_upload(request, invite_token)

async def immich_share_info(key: str, request: Request) -> JSONResponse:
    """/api/invite/{token} fallback: describe an Immich native Shared Link.

    Mirrors the local-invite response shape so the existing invite.html page
    (same layout) renders it without any frontend changes.
    """
    data, status = await fetch_immich_share(request, key)
    if status == 401:
        return JSONResponse({
            "token": key,
            "albumId": None,
            "albumName": None,
            "name": None,
            "maxUses": -1,
            "used": 0,
            "remaining": None,
            "expiresAt": None,
            "oneTime": False,
            "claimed": False,
            "claimedAt": None,
            "expired": False,
            "active": True,
            "inactiveReason": None,
            "passwordRequired": True,
            "authorized": False,
        })
    if not data:
        return JSONResponse({"error": "not_found"}, status_code=404)
    expired = False
    if data.get("expiresAt"):
        try:
            expired = datetime.now(timezone.utc) > datetime.fromisoformat(str(data["expiresAt"]).replace("Z", "+00:00"))
        except Exception:
            pass
    active = data.get("type") == "ALBUM" and bool(data.get("albumId")) and bool(data.get("allowUpload")) and not expired
    reason = None
    if not active:
        reason = "expired" if expired else ("no_upload" if not data.get("allowUpload") else "invalid")
    return JSONResponse({
        "token": key,
        "albumId": data.get("albumId"),
        "albumName": data.get("albumName"),
        "name": data.get("description") or data.get("albumName"),
        "maxUses": -1,
        "used": 0,
        "remaining": None,
        "expiresAt": data.get("expiresAt"),
        "oneTime": False,
        "claimed": False,
        "claimedAt": None,
        "expired": expired,
        "active": active,
        "inactiveReason": (None if active else reason),
        "passwordRequired": False,
        "authorized": True,
    })

async def immich_share_auth(key: str, request: Request, provided_password: Optional[str]) -> JSONResponse:
    """/api/invite/{token}/auth fallback: validate a share password against Immich itself."""
    if not provided_password:
        return JSONResponse({"error": "invalid_password"}, status_code=403)
    result, share_token, status = await immich_client.shared_link_login(
        SETTINGS.normalized_base_url, key, provided_password
    )
    if status != 200 or not result:
        return JSONResponse({"error": "invalid_password"}, status_code=403)
    if not share_token:
        # Without the unlock token every later /shared-links/me is still 401,
        # so uploads would fail after an apparently successful password entry.
        logger.warning("Shared-link login for %s returned no unlock token", key)
        return JSONResponse({"error": "invalid_password"}, status_code=403)
    tokens = request.session.get("immichShareTokens") or {}
    tokens[key] = share_token
    request.session["immichShareTokens"] = tokens
    ia = request.session.get("inviteAuth") or {}
    ia[key] = True
    request.session["inviteAuth"] = ia
    return JSONResponse({"ok": True, "authorized": True})

def increment_invite_usage(invite_token: str) -> None:
    """Bump used_count after a successful upload (one-time stays at 1)."""
    try:
        conn = db.connect()
        cur = conn.cursor()
        cur.execute("SELECT max_uses FROM invites WHERE token = ?", (invite_token,))
        row_mu = cur.fetchone()
        try:
            mx = int(row_mu[0]) if row_mu and row_mu[0] is not None else None
        except Exception:
            mx = None
        if mx == 1:
            cur.execute("UPDATE invites SET used_count = 1 WHERE token = ?", (invite_token,))
        else:
            cur.execute("UPDATE invites SET used_count = used_count + 1 WHERE token = ?", (invite_token,))
        conn.commit()
        conn.close()
    except Exception as e:
        logger.exception("Failed to increment invite usage: %s", e)

def log_upload_event(request: Request, invite_token: Optional[str], fingerprint: Optional[str], filename: str, size: int, checksum: str, asset_id: Optional[str]) -> None:
    """Record uploader identity and file metadata (best-effort)."""
    try:
        ip = None
        try:
            ip = (request.client.host if request and request.client else None) or request.headers.get('x-forwarded-for')
        except Exception:
            ip = None
        ua = request.headers.get('user-agent', '') if request else ''
        conn = db.connect()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO upload_events (token, ip, user_agent, fingerprint, filename, size, checksum, immich_asset_id) VALUES (?,?,?,?,?,?,?,?)",
            (invite_token or '', ip, ua, fingerprint or '', filename, size, checksum, asset_id or None)
        )
        conn.commit()
        conn.close()
    except Exception:
        pass

async def process_upload(
    request: Request,
    *,
    raw: bytes,
    orig_name: str,
    content_type: Optional[str],
    item_id: str,
    session_id: str,
    last_modified: Optional[int],
    invite_token: Optional[str],
    fingerprint: Optional[str],
) -> JSONResponse:
    """Dedupe-check and forward one file to Immich, streaming progress via WS."""
    size = len(raw)
    checksum = sha1_hex(raw)

    exif_created, exif_modified = read_exif_datetimes(raw)
    created_at = exif_created or (datetime.fromtimestamp(last_modified / 1000, tz=timezone.utc) if last_modified else datetime.now(timezone.utc))
    modified_at = exif_modified or created_at
    created_iso = to_immich_iso(created_at)

    # Local dedupe key only; Immich v3 no longer accepts deviceAssetId/deviceId
    device_asset_id = f"{orig_name}-{last_modified or 0}-{size}"

    if db_lookup_checksum(checksum):
        await send_progress(session_id, item_id, "duplicate", 100, "Duplicate (by checksum - local cache)")
        return JSONResponse({"status": "duplicate", "id": None}, status_code=200)
    if db_lookup_device_asset(device_asset_id):
        await send_progress(session_id, item_id, "duplicate", 100, "Already uploaded from this device (local cache)")
        return JSONResponse({"status": "duplicate", "id": None}, status_code=200)

    await send_progress(session_id, item_id, "checking", 2, "Checking duplicates…")
    bulk = await immich_bulk_check([{"id": item_id, "checksum": checksum}])
    if bulk.get(item_id, {}).get("action") == "reject" and bulk[item_id].get("reason") == "duplicate":
        asset_id = bulk[item_id].get("assetId")
        db_insert_upload(checksum, orig_name, size, device_asset_id, asset_id, created_iso)
        await send_progress(session_id, item_id, "duplicate", 100, "Duplicate (server)", asset_id)
        return JSONResponse({"status": "duplicate", "id": asset_id}, status_code=200)

    # Invite token validation (if provided); falls back to an Immich native
    # Shared Link key when the token isn't a local invite (see
    # check_invite_or_share_for_upload).
    target_album_id: Optional[str] = None
    target_album_name: Optional[str] = None
    share_key: Optional[str] = None
    if invite_token:
        error, target_album_id, target_album_name, share_key = await check_invite_or_share_for_upload(request, invite_token, session_id)
        if error:
            msg, key, http_status = error
            await send_progress(session_id, item_id, "error", 100, msg)
            return JSONResponse({"error": key}, status_code=http_status)

    # Immich Shared Links authenticate purely via the key (allowUpload grants
    # write access); local invites keep using the app's own Immich credentials.
    upload_headers = immich_client.share_key_headers(share_key) if share_key else immich_headers(request)

    safe_name = sanitize_filename(orig_name)
    await send_progress(session_id, item_id, "uploading", 0, "Uploading…")

    def on_progress(pct: int) -> None:
        asyncio.create_task(send_progress(session_id, item_id, "uploading", pct))

    outcome = await immich_client.upload_asset(
        app.state.httpx_client,
        SETTINGS.normalized_base_url,
        upload_headers,
        file_bytes=raw,
        filename=safe_name,
        content_type=content_type or "application/octet-stream",
        checksum=checksum,
        created_at=created_at,
        modified_at=modified_at,
        progress=on_progress,
        timeout=300.0,
    )
    if not outcome.ok:
        if outcome.status_code == 0:
            logger.error("upload failed (session=%s item=%s): %s", session_id, item_id, outcome.error)
            await send_progress(session_id, item_id, "error", 100, "upload failed")
            return JSONResponse({"error": "upload failed"}, status_code=500)
        msg = outcome.error or "upload failed"
        await send_progress(session_id, item_id, "error", 100, msg)
        return JSONResponse({"error": msg}, status_code=400)

    asset_id = outcome.asset_id
    status = outcome.status or "created"
    db_insert_upload(checksum, orig_name, size, device_asset_id, asset_id, created_iso)

    # Add to album if configured (invite overrides .env)
    if asset_id:
        if invite_token:
            # Only add if invite specified an album; do not fallback to env default
            if target_album_id or target_album_name:
                if await add_asset_to_album(asset_id, request=request, album_id_override=target_album_id, album_name_override=target_album_name, headers_override=(upload_headers if share_key else None)):
                    status += f" (added to album '{target_album_name or target_album_id}')"
        elif SETTINGS.album_name:
            if await add_asset_to_album(asset_id, request=request):
                status += f" (added to album '{SETTINGS.album_name}')"

    await send_progress(session_id, item_id, "duplicate" if outcome.status == "duplicate" else "done", 100, status, asset_id)

    if invite_token and not share_key:
        increment_invite_usage(invite_token)
    log_upload_event(request, invite_token, fingerprint, orig_name, size, checksum, asset_id)
    return JSONResponse({"id": asset_id, "status": status}, status_code=200)

@app.post("/api/upload")
async def api_upload(
    request: Request,
    file: UploadFile,
    item_id: str = Form(...),
    session_id: str = Form(...),
    last_modified: Optional[int] = Form(None),
    invite_token: Optional[str] = Form(None),
    fingerprint: Optional[str] = Form(None),
):
    """Receive a file, check duplicates, forward to Immich; stream progress via WS."""
    raw = await file.read()
    return await process_upload(
        request,
        raw=raw,
        orig_name=file.filename or "file",
        content_type=file.content_type,
        item_id=item_id,
        session_id=session_id,
        last_modified=last_modified,
        invite_token=invite_token,
        fingerprint=fingerprint,
    )

# --------- Chunked upload endpoints ---------

def _chunk_dir(session_id: str, item_id: str) -> str:
    """Build a chunk-storage path that is provably inside CHUNK_ROOT.

    Each id is validated against `_ID_RE` directly at the call site (rather
    than only via `_validate_id`) so static analyzers see the regex match as
    a barrier guard before the path join.
    """
    sid = (session_id or "").strip()
    iid = (item_id or "").strip()
    if not _ID_RE.match(sid) or not _ID_RE.match(iid):
        raise HTTPException(status_code=400, detail="invalid id")
    path = os.path.normpath(os.path.join(_CHUNK_ROOT_PREFIX, sid, iid))
    if not path.startswith(_CHUNK_ROOT_PREFIX):
        raise HTTPException(status_code=400, detail="invalid id")
    return path


async def precheck_upload_token(request: Request, invite_token: Optional[str]) -> Optional[JSONResponse]:
    """Read-only check of a local invite or Immich share key; None means allowed."""
    if not invite_token:
        return None
    try:
        conn = db.connect()
        cur = conn.cursor()
        cur.execute(
            "SELECT expires_at, COALESCE(disabled,0), max_uses, COALESCE(used_count,0) FROM invites WHERE token = ?",
            (invite_token,),
        )
        row = cur.fetchone()
        conn.close()
    except Exception as e:
        logger.exception("Invite precheck failed: %s", e)
        return JSONResponse({"error": "invite_lookup_failed"}, status_code=500)
    if not row:
        # Not a local invite. Validate it as an Immich Shared Link key now;
        # returning None here would let any token write parts to disk.
        error, _album_id, _album_name, _share_key = await check_immich_share_for_upload(request, invite_token)
        if error:
            _msg, error_key, http_status = error
            return JSONResponse({"error": error_key}, status_code=http_status)
        return None
    expires_at, disabled, max_uses, used_count = row
    if int(disabled or 0) == 1:
        return JSONResponse({"error": "invite_disabled"}, status_code=403)
    if expires_at:
        with suppress(Exception):
            if datetime.utcnow() > datetime.fromisoformat(expires_at):
                return JSONResponse({"error": "invite_expired"}, status_code=403)
    try:
        max_uses_int = int(max_uses) if max_uses is not None else -1
    except (TypeError, ValueError):
        max_uses_int = -1
    if max_uses_int >= 0 and int(used_count or 0) >= max_uses_int and max_uses_int != 1:
        return JSONResponse({"error": "invite_exhausted"}, status_code=403)
    return None


async def authorize_extension_api(
    request: Request,
    invite_token: Optional[str],
    uses: int = 1,
    url: bool = False,
    session_id: Optional[str] = None,
) -> Optional[JSONResponse]:
    """Gate for /api/upload/{url,urls,batch,file,base64}.

    Without a token the routes are open unless API_UPLOAD_REQUIRE_AUTH, which
    then needs an admin session. A token is always validated and consumed here
    (`uses` = items in the call) and pins the target album via
    request.state.invite_album_id/_name, since these routes have no later
    claim step and upload with the server API key. `url` marks the URL-download
    routes, which a local invite must opt into.
    """
    if not invite_token:
        if not SETTINGS.api_upload_require_auth or request.session.get("accessToken"):
            return None
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    # "extension-api" marks claims made without a browser session; never accept it from a client
    if session_id and session_id.startswith("extension-api"):
        session_id = None
    try:
        conn = db.connect()
        cur = conn.cursor()
        cur.execute(
            "SELECT album_id, album_name, max_uses, COALESCE(used_count,0), expires_at, password_hash, COALESCE(disabled,0), COALESCE(allow_url_uploads,0) FROM invites WHERE token = ?",
            (invite_token,),
        )
        row = cur.fetchone()
    except Exception as e:
        logger.exception("Invite lookup failed: %s", e)
        return JSONResponse({"error": "invite_lookup_failed"}, status_code=500)
    if not row:
        conn.close()
        error, album_id, album_name, _share_key = await check_immich_share_for_upload(request, invite_token)
        if error:
            _msg, error_key, http_status = error
            return JSONResponse({"error": error_key}, status_code=http_status)
        request.state.invite_scoped = True
        request.state.invite_album_id = album_id
        request.state.invite_album_name = album_name
        return None
    album_id, album_name, max_uses, used_count, expires_at, password_hash, disabled, allow_url = row
    if int(disabled or 0) == 1:
        conn.close()
        return JSONResponse({"error": "invite_disabled"}, status_code=403)
    if url and not int(allow_url or 0):
        conn.close()
        return JSONResponse({"error": "invite_url_uploads_disabled"}, status_code=403)
    if password_hash and not (request.session.get("inviteAuth") or {}).get(invite_token):
        conn.close()
        return JSONResponse({"error": "invite_password_required"}, status_code=403)
    if expires_at:
        with suppress(Exception):
            if datetime.utcnow() > datetime.fromisoformat(expires_at):
                conn.close()
                return JSONResponse({"error": "invite_expired"}, status_code=403)
    try:
        max_uses_int = int(max_uses) if max_uses is not None else -1
    except (TypeError, ValueError):
        max_uses_int = -1
    try:
        if max_uses_int == 1:
            cur.execute(
                # The claiming browser session may keep using its one-time invite
                "UPDATE invites SET claimed = 1, claimed_at = COALESCE(claimed_at, CURRENT_TIMESTAMP), claimed_by_session = ?, used_count = 1 "
                "WHERE token = ? AND ((COALESCE(claimed,0) = 0 AND COALESCE(used_count,0) = 0) OR (? IS NOT NULL AND claimed_by_session = ?))",
                (session_id or f"extension-api:{secrets.token_hex(16)}", invite_token, session_id, session_id),
            )
            error_key = "invite_claimed"
        else:
            cur.execute(
                "UPDATE invites SET used_count = COALESCE(used_count,0) + ? "
                "WHERE token = ? AND (? < 0 OR COALESCE(used_count,0) + ? <= ?)",
                (uses, invite_token, max_uses_int, uses, max_uses_int),
            )
            error_key = "invite_exhausted"
        changed = cur.rowcount
        conn.commit()
        conn.close()
    except Exception as e:
        logger.exception("Invite consume failed: %s", e)
        return JSONResponse({"error": "invite_claim_failed"}, status_code=500)
    if changed == 0:
        return JSONResponse({"error": error_key}, status_code=403)
    request.state.invite_scoped = True
    request.state.invite_album_id = album_id
    request.state.invite_album_name = album_name
    return None


# Include URL/batch upload routes
from .api_routes import create_api_routes
api_router = create_api_routes(SETTINGS, authorize=authorize_extension_api)
app.include_router(api_router)


async def _guard_chunked_upload(request: Request, invite_token: Optional[str]) -> Optional[JSONResponse]:
    """Reject chunk writes before any bytes hit disk.

    Read-only: one-time invites are still claimed at completion. A token that
    is not a local invite is validated against Immich as a Shared Link key
    here rather than at completion, so an unrecognized token still cannot
    write parts to /data.
    """
    if not SETTINGS.chunked_uploads_enabled:
        return JSONResponse({"error": "chunked_uploads_disabled"}, status_code=403)
    return await precheck_upload_token(request, invite_token)


def cleanup_stale_chunks() -> int:
    """Delete chunk directories older than CHUNK_TTL_SECONDS."""
    removed = 0
    cutoff = time.time() - CHUNK_TTL_SECONDS
    for session_dir in Path(CHUNK_ROOT).glob("*"):
        if not session_dir.is_dir():
            continue
        for item_dir in session_dir.glob("*"):
            if not item_dir.is_dir():
                continue
            with suppress(Exception):
                if item_dir.stat().st_mtime < cutoff:
                    shutil.rmtree(item_dir)
                    removed += 1
        with suppress(Exception):
            session_dir.rmdir()  # only succeeds when empty
    if removed:
        logger.info("Removed %d stale chunk director%s", removed, "y" if removed == 1 else "ies")
    return removed

@app.post("/api/upload/chunk/init")
async def api_upload_chunk_init(request: Request) -> JSONResponse:
    """Initialize a chunked upload; creates a temp directory for incoming parts."""
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)
    item_id = (data or {}).get("item_id")
    session_id = (data or {}).get("session_id")
    if not item_id or not session_id:
        return JSONResponse({"error": "missing_ids"}, status_code=400)
    denied = await _guard_chunked_upload(request, (data or {}).get("invite_token"))
    if denied:
        return denied
    d = _chunk_dir(session_id, item_id)
    try:
        os.makedirs(d, exist_ok=True)
        # Write manifest for later use
        meta = {
            "name": (data or {}).get("name"),
            "size": (data or {}).get("size"),
            "last_modified": (data or {}).get("last_modified"),
            "invite_token": (data or {}).get("invite_token"),
            "content_type": (data or {}).get("content_type") or "application/octet-stream",
            "created_at": datetime.utcnow().isoformat(),
        }
        with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f)
    except Exception as e:
        logger.exception("Chunk init failed: %s", e)
        return JSONResponse({"error": "init_failed"}, status_code=500)
    return JSONResponse({"ok": True})

@app.post("/api/upload/chunk")
async def api_upload_chunk(
    request: Request,
    item_id: str = Form(...),
    session_id: str = Form(...),
    chunk_index: int = Form(...),
    total_chunks: int = Form(...),
    invite_token: Optional[str] = Form(None),
    chunk: UploadFile = Form(...),
) -> JSONResponse:
    """Receive a single chunk; write to disk under chunk directory."""
    denied = await _guard_chunked_upload(request, invite_token)
    if denied:
        return denied
    d = _chunk_dir(session_id, item_id)
    try:
        os.makedirs(d, exist_ok=True)
        # Persist invite token in meta if provided (for consistency)
        meta_path = os.path.join(d, "meta.json")
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                meta = {}
        else:
            meta = {}
        if invite_token:
            meta["invite_token"] = invite_token
        meta["total_chunks"] = int(total_chunks)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f)
        # Save chunk
        content = await chunk.read()
        with open(os.path.join(d, f"part_{int(chunk_index):06d}"), "wb") as f:
            f.write(content)
    except Exception as e:
        logger.exception("Chunk write failed: %s", e)
        return JSONResponse({"error": "chunk_write_failed"}, status_code=500)
    return JSONResponse({"ok": True})

@app.post("/api/upload/chunk/complete")
async def api_upload_chunk_complete(request: Request) -> JSONResponse:
    """Assemble all parts and run the regular upload flow to Immich."""
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)
    item_id = (data or {}).get("item_id")
    session_id = (data or {}).get("session_id")
    name = (data or {}).get("name")
    last_modified = (data or {}).get("last_modified")
    invite_token = (data or {}).get("invite_token")
    fingerprint = (data or {}).get("fingerprint")
    content_type = (data or {}).get("content_type") or "application/octet-stream"
    if not item_id or not session_id:
        return JSONResponse({"error": "missing_ids"}, status_code=400)
    d = _chunk_dir(session_id, item_id)
    meta_path = os.path.join(d, "meta.json")
    try:
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:
        meta = {}
    try:
        total_chunks = int(meta.get("total_chunks") or (data or {}).get("total_chunks") or 0)
    except (TypeError, ValueError):
        return JSONResponse({"error": "missing_total"}, status_code=400)
    if total_chunks <= 0:
        return JSONResponse({"error": "missing_total"}, status_code=400)
    # Prefer the name captured at init if request did not include it
    name = name or meta.get("name") or "upload.bin"

    # Verify all parts exist before consuming any (missing part => client can retry)
    for i in range(total_chunks):
        if not os.path.exists(os.path.join(d, f"part_{i:06d}")):
            return JSONResponse({"error": "missing_part", "index": i}, status_code=400)

    # Assemble by streaming parts into one file (avoids holding two copies in RAM)
    assembled_path = os.path.join(d, "assembled.bin")
    try:
        with open(assembled_path, "wb") as out:
            for i in range(total_chunks):
                p = os.path.join(d, f"part_{i:06d}")
                with open(p, "rb") as f:
                    while True:
                        buf = f.read(1024 * 1024)
                        if not buf:
                            break
                        out.write(buf)
                os.remove(p)
        with open(assembled_path, "rb") as f:
            raw = f.read()
    except Exception as e:
        logger.exception("Assemble failed: %s", e)
        return JSONResponse({"error": "assemble_failed"}, status_code=500)
    finally:
        for leftover in (assembled_path, meta_path):
            with suppress(Exception):
                os.remove(leftover)
        with suppress(Exception):
            os.rmdir(d)

    return await process_upload(
        request,
        raw=raw,
        orig_name=name,
        content_type=content_type,
        item_id=item_id,
        session_id=session_id,
        last_modified=last_modified,
        invite_token=invite_token,
        fingerprint=fingerprint,
    )

@app.post("/api/album/reset")
async def api_album_reset() -> dict:
    """Explicit trigger from the UI to clear cached album id."""
    reset_album_cache()
    return {"ok": True}

# ---------- Auth & Albums & Invites APIs ----------

@app.post("/api/login")
async def api_login(request: Request) -> JSONResponse:
    """Authenticate against Immich using email/password; store token in session."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)
    email = ((body or {}).get("email") or "").strip()
    password = ((body or {}).get("password") or "").strip()
    if not password:
        return JSONResponse({"error": "missing_credentials"}, status_code=400)
    client = app.state.httpx_client
    if not email:
        # No email: password field carries an Immich API key (OIDC users)
        try:
            r = await client.get(f"{SETTINGS.normalized_base_url}/users/me", headers={"x-api-key": password, "Accept": "application/json"}, timeout=15.0)
        except Exception as e:
            logger.exception("Login request failed: %s", e)
            return JSONResponse({"error": "login_failed"}, status_code=502)
        if r.status_code != 200:
            logger.warning("API key auth rejected: %s", r.status_code)
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        data = r.json() if r.content else {}
        token = password
        user_email = data.get("email")
        user_id = data.get("id")
        name = data.get("name") or user_email
        is_admin = data.get("isAdmin", False)
        is_api_key = True
    else:
        try:
            r = await client.post(f"{SETTINGS.normalized_base_url}/auth/login", headers={"Content-Type": "application/json", "Accept": "application/json"}, json={"email": email, "password": password}, timeout=15.0)
        except Exception as e:
            logger.exception("Login request failed: %s", e)
            return JSONResponse({"error": "login_failed"}, status_code=502)
        if r.status_code not in (200, 201):
            logger.warning("Auth rejected: %s - %s", r.status_code, r.text)
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        data = r.json() if r.content else {}
        token = data.get("accessToken")
        if not token:
            logger.warning("Auth response missing accessToken")
            return JSONResponse({"error": "invalid_response"}, status_code=502)
        user_email = data.get("userEmail")
        user_id = data.get("userId")
        name = data.get("name")
        is_admin = data.get("isAdmin", False)
        is_api_key = False
    # Store only token and basic info in cookie session
    request.session.update({
        "accessToken": token,
        "userEmail": user_email,
        "userId": user_id,
        "name": name,
        "isAdmin": is_admin,
        "isApiKey": is_api_key,
    })
    logger.info("User %s logged in", email or "<api-key>")
    return JSONResponse({"ok": True, "userEmail": user_email, "userId": user_id, "name": name, "isAdmin": is_admin})

@app.post("/api/logout")
async def api_logout(request: Request) -> dict:
    request.session.clear()
    return {"ok": True}

@app.get("/logout")
async def logout_get(request: Request) -> RedirectResponse:
    request.session.clear()
    return RedirectResponse(url="/login")

@app.get("/api/albums")
async def api_albums(request: Request) -> JSONResponse:
    """Return list of albums if authorized; logs on 401/403."""
    try:
        # Use shared httpx client from app state
        client = app.state.httpx_client
        r = await client.get(f"{SETTINGS.normalized_base_url}/albums", headers=immich_headers(request), timeout=10.0)
    except Exception as e:
        logger.exception("Albums request failed: %s", e)
        return JSONResponse({"error": "request_failed"}, status_code=502)
    if r.status_code == 200:
        return JSONResponse(r.json())
    if r.status_code in (401, 403):
        logger.warning("Album list not allowed: %s - %s", r.status_code, r.text)
        return JSONResponse({"error": "forbidden"}, status_code=403)
    return JSONResponse({"error": "unexpected_status", "status": r.status_code}, status_code=502)

@app.post("/api/albums")
async def api_albums_create(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)
    name = (body or {}).get("name")
    if not name:
        return JSONResponse({"error": "missing_name"}, status_code=400)
    try:
        # Use shared httpx client from app state
        client = app.state.httpx_client
        r = await client.post(f"{SETTINGS.normalized_base_url}/albums", headers={**immich_headers(request), "Content-Type": "application/json"}, json={"albumName": name}, timeout=10.0)
    except Exception as e:
        logger.exception("Create album failed: %s", e)
        return JSONResponse({"error": "request_failed"}, status_code=502)
    if r.status_code in (200, 201):
        return JSONResponse(r.json(), status_code=201)
    if r.status_code in (401, 403):
        logger.warning("Create album forbidden: %s - %s", r.status_code, r.text)
        return JSONResponse({"error": "forbidden"}, status_code=403)
    return JSONResponse({"error": "unexpected_status", "status": r.status_code, "body": r.text}, status_code=502)

# ---------- Invites (one-time/expiring links) ----------
# Tables are created at startup by db.init_db().

def hash_password(pw: str) -> str:
    """PBKDF2-SHA256 hash for invite passwords."""
    if not pw:
        return ""
    salt = os.urandom(16)
    iterations = 200_000
    dk = hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), salt, iterations)
    return f"pbkdf2_sha256${iterations}${binascii.hexlify(salt).decode()}${binascii.hexlify(dk).decode()}"

def verify_password(stored: str, pw: Optional[str]) -> bool:
    """Verify a password against a stored pbkdf2_sha256 hash."""
    if not pw:
        return False
    try:
        algo, iter_s, salt_hex, hash_hex = stored.split("$")
        if algo != 'pbkdf2_sha256':
            return False
        iterations = int(iter_s)
        salt = binascii.unhexlify(salt_hex)
        dk = hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), salt, iterations)
        return binascii.hexlify(dk).decode() == hash_hex
    except Exception:
        return False

@app.post("/api/invites")
async def api_invites_create(request: Request) -> JSONResponse:
    """Create an invite link for uploads with optional expiry and max uses."""
    # Require a logged-in session to create invites
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)
    album_id = (body or {}).get("albumId")
    album_name = (body or {}).get("albumName")
    max_uses = (body or {}).get("maxUses", 1)
    invite_password = (body or {}).get("password")
    expires_days = (body or {}).get("expiresDays")
    allow_url_uploads = 1 if (body or {}).get("allowUrlUploads") is True else 0
    # Normalize max_uses
    try:
        max_uses = int(max_uses)
    except Exception:
        max_uses = 1
    # Allow blank album for invites (no album association)
    if not album_name and SETTINGS.album_name and not album_id and album_name is not None:
        album_name = SETTINGS.album_name
    # If only album_name provided, resolve or create now to fix to an ID
    resolved_album_id = None
    if not album_id and album_name:
        resolved_album_id = await get_or_create_album(request=request, album_name_override=album_name)
    else:
        resolved_album_id = album_id
    # Compute expiry
    expires_at = None
    if expires_days is not None:
        try:
            days = int(expires_days)
            expires_at = (datetime.utcnow() + timedelta(days=days)).replace(microsecond=0).isoformat()
        except Exception:
            expires_at = None
    # Generate token
    import uuid
    token = uuid.uuid4().hex
    pw_hash = hash_password(invite_password or "") if (invite_password and str(invite_password).strip()) else None
    # Owner info from session
    owner_user_id = str(request.session.get("userId") or "")
    owner_email = str(request.session.get("userEmail") or "")
    owner_name = str(request.session.get("name") or "")
    # Friendly name: default to album + creation timestamp if not provided in future updates
    # Here we set a default immediately
    now_tag = datetime.utcnow().strftime("%Y%m%d-%H%M")
    default_link_name = f"{album_name or 'NoAlbum'}-{now_tag}"
    try:
        conn = db.connect()
        cur = conn.cursor()
        if pw_hash:
            cur.execute(
                "INSERT INTO invites (token, album_id, album_name, max_uses, expires_at, password_hash, owner_user_id, owner_email, owner_name, name, allow_url_uploads) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (token, resolved_album_id, album_name, max_uses, expires_at, pw_hash, owner_user_id, owner_email, owner_name, default_link_name, allow_url_uploads)
            )
        else:
            cur.execute(
                "INSERT INTO invites (token, album_id, album_name, max_uses, expires_at, owner_user_id, owner_email, owner_name, name, allow_url_uploads) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (token, resolved_album_id, album_name, max_uses, expires_at, owner_user_id, owner_email, owner_name, default_link_name, allow_url_uploads)
            )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.exception("Failed to create invite: %s", e)
        return JSONResponse({"error": "db_error"}, status_code=500)
    # Build absolute URL using PUBLIC_BASE_URL if set, else request base
    try:
        base_url = SETTINGS.public_base_url.strip().rstrip('/') if SETTINGS.public_base_url else str(request.base_url).rstrip('/')
    except Exception:
        base_url = str(request.base_url).rstrip('/')
    absolute = f"{base_url}/invite/{token}"
    return JSONResponse({
        "ok": True,
        "token": token,
        "url": f"/invite/{token}",
        "absoluteUrl": absolute,
        "albumId": resolved_album_id,
        "albumName": album_name,
        "maxUses": max_uses,
        "expiresAt": expires_at,
        "name": default_link_name,
        "allowUrlUploads": bool(allow_url_uploads),
    })

@app.get("/api/invites")
async def api_invites_list(request: Request) -> JSONResponse:
    """List invites owned by the logged-in user, with optional q/sort filters."""
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    owner_user_id = str(request.session.get("userId") or "")
    q = (request.query_params.get("q") or "").strip()
    sort = (request.query_params.get("sort") or "-created").strip()
    # Map sort tokens to SQL
    sort_sql = "created_at DESC"
    if sort in ("created", "+created"):
        sort_sql = "created_at ASC"
    elif sort in ("-created",):
        sort_sql = "created_at DESC"
    elif sort in ("expires", "+expires"):
        sort_sql = "expires_at ASC"
    elif sort in ("-expires",):
        sort_sql = "expires_at DESC"
    elif sort in ("name", "+name"):
        sort_sql = "name ASC"
    elif sort in ("-name",):
        sort_sql = "name DESC"
    try:
        conn = db.connect()
        cur = conn.cursor()
        if q:
            like = f"%{q}%"
            cur.execute(
                """
                SELECT token, name, album_id, album_name, max_uses, used_count, expires_at, COALESCE(claimed,0), COALESCE(disabled,0), created_at, COALESCE(allow_url_uploads,0)
                FROM invites
                WHERE owner_user_id = ? AND (
                    COALESCE(name,'') LIKE ? OR COALESCE(album_name,'') LIKE ? OR token LIKE ?
                )
                ORDER BY """ + sort_sql,
                (owner_user_id, like, like, like)
            )
        else:
            cur.execute(
                f"SELECT token, name, album_id, album_name, max_uses, used_count, expires_at, COALESCE(claimed,0), COALESCE(disabled,0), created_at, COALESCE(allow_url_uploads,0) FROM invites WHERE owner_user_id = ? ORDER BY {sort_sql}",
                (owner_user_id,)
            )
        rows = cur.fetchall()
        conn.close()
    except Exception as e:
        logger.exception("List invites failed: %s", e)
        return JSONResponse({"error": "db_error"}, status_code=500)
    items = []
    now = datetime.utcnow()
    for (token, name, album_id, album_name, max_uses, used_count, expires_at, claimed, disabled, created_at, allow_url) in rows:
        try:
            max_uses_int = int(max_uses) if max_uses is not None else -1
        except Exception:
            max_uses_int = -1
        remaining = None
        try:
            if max_uses_int >= 0:
                remaining = int(max_uses_int) - int(used_count or 0)
        except Exception:
            remaining = None
        expired = False
        if expires_at:
            try:
                expired = now > datetime.fromisoformat(expires_at)
            except Exception:
                expired = False
        inactive_reason = None
        active = True
        if (max_uses_int == 1 and claimed) or (remaining is not None and remaining <= 0):
            active = False
            inactive_reason = "claimed" if max_uses_int == 1 else "exhausted"
        if expired:
            active = False
            inactive_reason = inactive_reason or "expired"
        try:
            if int(disabled) == 1:
                active = False
                inactive_reason = "disabled"
        except Exception:
            pass
        items.append({
            "token": token,
            "name": name,
            "albumId": album_id,
            "albumName": album_name,
            "maxUses": max_uses,
            "used": used_count or 0,
            "remaining": remaining,
            "expiresAt": expires_at,
            "active": active,
            "inactiveReason": inactive_reason,
            "createdAt": created_at,
            "allowUrlUploads": bool(allow_url),
        })
    return JSONResponse({"items": items})

@app.patch("/api/invite/{token}")
async def api_invite_update(token: str, request: Request) -> JSONResponse:
    """Update invite fields: name, disabled, maxUses, expiresAt/expiresDays, password, allowUrlUploads, resetUsage."""
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        body = {}
    owner_user_id = str(request.session.get("userId") or "")
    # Build dynamic update
    fields = []
    params = []
    # Name
    if "name" in (body or {}):
        fields.append("name = ?")
        params.append(str((body or {}).get("name") or "").strip())
    # Disabled toggle
    if "disabled" in (body or {}):
        try:
            disabled = 1 if (bool((body or {}).get("disabled")) is True) else 0
        except Exception:
            disabled = 0
        fields.append("disabled = ?")
        params.append(disabled)
    # Max uses
    if "maxUses" in (body or {}):
        try:
            mu = int((body or {}).get("maxUses"))
        except Exception:
            mu = 1
        fields.append("max_uses = ?")
        params.append(mu)
    # Expiration
    if "expiresAt" in (body or {}) or "expiresDays" in (body or {}):
        expires_at = None
        if (body or {}).get("expiresAt"):
            try:
                # trust provided ISO string
                expires_at = str((body or {}).get("expiresAt"))
            except Exception:
                expires_at = None
        else:
            try:
                days = int((body or {}).get("expiresDays"))
                expires_at = (datetime.utcnow() + timedelta(days=days)).replace(microsecond=0).isoformat()
            except Exception:
                expires_at = None
        fields.append("expires_at = ?")
        params.append(expires_at)
    # Password
    if "password" in (body or {}):
        pw = str((body or {}).get("password") or "").strip()
        if pw:
            fields.append("password_hash = ?")
            params.append(hash_password(pw))
        else:
            fields.append("password_hash = NULL")
    if "allowUrlUploads" in (body or {}):
        fields.append("allow_url_uploads = ?")
        params.append(1 if (body or {}).get("allowUrlUploads") is True else 0)
    # Reset usage
    reset_usage = bool((body or {}).get("resetUsage"))
    try:
        if fields:
            conn = db.connect()
            cur = conn.cursor()
            cur.execute(
                f"UPDATE invites SET {', '.join(fields)} WHERE token = ? AND owner_user_id = ?",
                (*params, token, owner_user_id)
            )
            if reset_usage:
                cur.execute("UPDATE invites SET used_count = 0, claimed = 0, claimed_at = NULL, claimed_by_session = NULL WHERE token = ? AND owner_user_id = ?", (token, owner_user_id))
            conn.commit()
            updated = conn.total_changes
            conn.close()
        else:
            updated = 0
    except Exception as e:
        logger.exception("Invite update failed: %s", e)
        return JSONResponse({"error": "db_error"}, status_code=500)
    if updated == 0:
        return JSONResponse({"ok": False, "updated": 0}, status_code=404)
    return JSONResponse({"ok": True, "updated": updated})

@app.post("/api/invites/bulk")
async def api_invites_bulk(request: Request) -> JSONResponse:
    """Bulk enable/disable invites owned by current user. Body: {tokens:[], action:'disable'|'enable'}"""
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        body = {}
    tokens = list((body or {}).get("tokens") or [])
    action = str((body or {}).get("action") or "disable").lower().strip()
    if not tokens:
        return JSONResponse({"error": "missing_tokens"}, status_code=400)
    val = 1 if action == "disable" else 0
    owner_user_id = str(request.session.get("userId") or "")
    try:
        conn = db.connect()
        cur = conn.cursor()
        # Build query with correct number of placeholders
        placeholders = ",".join(["?"] * len(tokens))
        cur.execute(
            f"UPDATE invites SET disabled = ? WHERE owner_user_id = ? AND token IN ({placeholders})",
            (val, owner_user_id, *tokens)
        )
        conn.commit()
        changed = conn.total_changes
        conn.close()
    except Exception as e:
        logger.exception("Bulk update failed: %s", e)
        return JSONResponse({"error": "db_error"}, status_code=500)
    return JSONResponse({"ok": True, "updated": changed})

@app.post("/api/invites/delete")
async def api_invites_delete(request: Request) -> JSONResponse:
    """Hard delete invites owned by the current user and their upload logs.

    Body: { tokens: ["...", ...] }
    """
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        body = {}
    tokens = list((body or {}).get("tokens") or [])
    if not tokens:
        return JSONResponse({"error": "missing_tokens"}, status_code=400)
    owner_user_id = str(request.session.get("userId") or "")
    try:
        conn = db.connect()
        cur = conn.cursor()
        placeholders = ",".join(["?"] * len(tokens))
        # Delete upload events first to avoid orphan rows
        cur.execute(
            f"DELETE FROM upload_events WHERE token IN ({placeholders})",
            (*tokens,)
        )
        # Delete invites scoped to owner
        cur.execute(
            f"DELETE FROM invites WHERE owner_user_id = ? AND token IN ({placeholders})",
            (owner_user_id, *tokens)
        )
        conn.commit()
        changed = conn.total_changes
        conn.close()
    except Exception as e:
        logger.exception("Bulk delete failed: %s", e)
        return JSONResponse({"error": "db_error"}, status_code=500)
    return JSONResponse({"ok": True, "deleted": changed})

@app.get("/api/invite/{token}/uploads")
async def api_invite_uploads(token: str, request: Request) -> JSONResponse:
    """Return upload events for a given token (owner-only)."""
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    owner_user_id = str(request.session.get("userId") or "")
    try:
        conn = db.connect()
        cur = conn.cursor()
        # Verify ownership
        cur.execute("SELECT 1 FROM invites WHERE token = ? AND owner_user_id = ?", (token, owner_user_id))
        row = cur.fetchone()
        if not row:
            conn.close()
            return JSONResponse({"error": "forbidden"}, status_code=403)
        cur.execute("SELECT uploaded_at, ip, user_agent, fingerprint, filename, size, checksum, immich_asset_id FROM upload_events WHERE token = ? ORDER BY uploaded_at DESC LIMIT 500", (token,))
        rows = cur.fetchall()
        conn.close()
    except Exception as e:
        logger.exception("Fetch uploads failed: %s", e)
        return JSONResponse({"error": "db_error"}, status_code=500)
    items = []
    for uploaded_at, ip, ua, fp, filename, size, checksum, asset_id in rows:
        items.append({
            "uploadedAt": uploaded_at,
            "ip": ip,
            "userAgent": ua,
            "fingerprint": fp,
            "filename": filename,
            "size": size,
            "checksum": checksum,
            "assetId": asset_id,
        })
    return JSONResponse({"items": items})

@app.get("/invite/{token}", response_class=HTMLResponse)
async def invite_page(token: str, request: Request) -> HTMLResponse:
    return FileResponse(os.path.join(FRONTEND_DIR, "invite.html"))

@app.get("/api/invite/{token}")
async def api_invite_info(token: str, request: Request) -> JSONResponse:
    try:
        conn = db.connect()
        cur = conn.cursor()
        cur.execute("SELECT token, album_id, album_name, max_uses, used_count, expires_at, COALESCE(claimed,0), claimed_at, password_hash, COALESCE(disabled,0), name, COALESCE(allow_url_uploads,0) FROM invites WHERE token = ?", (token,))
        row = cur.fetchone()
        conn.close()
    except Exception as e:
        logger.exception("Invite info error: %s", e)
        return JSONResponse({"error": "db_error"}, status_code=500)
    if not row:
        return await immich_share_info(token, request)
    _, album_id, album_name, max_uses, used_count, expires_at, claimed, claimed_at, password_hash, disabled, link_name, allow_url = row
    
    # If we have an album_id but no album_name, try to fetch it from Immich
    if album_id and not album_name:
        try:
            client = app.state.httpx_client
            r = await client.get(f"{SETTINGS.normalized_base_url}/albums", headers=immich_headers(request), timeout=10.0)
            if r.status_code == 200:
                albums = r.json()
                for album in albums:
                    if album.get("id") == album_id:
                        album_name = album.get("albumName")
                        break
        except Exception as e:
            logger.exception("Error fetching album name: %s", e)
    
    # compute remaining
    remaining = None
    try:
        if max_uses is not None and int(max_uses) >= 0:
            remaining = int(max_uses) - int(used_count or 0)
    except Exception:
        remaining = None
    # compute state flags
    one_time = False
    try:
        one_time = int(max_uses) == 1 if max_uses is not None else False
    except Exception:
        pass
    expired = False
    if expires_at:
        try:
            expired = datetime.utcnow() > datetime.fromisoformat(expires_at)
        except Exception:
            pass
    deactivated = False
    reason = None
    if one_time and claimed:
        deactivated = True
        reason = "claimed"
    elif remaining is not None and remaining <= 0:
        deactivated = True
        reason = "exhausted"
    if expired:
        deactivated = True
        reason = reason or "expired"
    # Admin disabled flag
    try:
        if int(disabled) == 1:
            deactivated = True
            reason = "disabled"
    except Exception:
        pass
    active = not deactivated
    # Password requirement + authorization state
    password_required = bool(password_hash)
    authorized = False
    try:
        ia = request.session.get("inviteAuth") or {}
        authorized = ia.get(token, False)
    except Exception:
        pass
    return JSONResponse({
        "token": token,
        "albumId": album_id,
        "albumName": album_name,
        "name": link_name,
        "maxUses": max_uses,
        "used": used_count or 0,
        "remaining": remaining,
        "expiresAt": expires_at,
        "oneTime": one_time,
        "claimed": bool(claimed),
        "claimedAt": claimed_at,
        "expired": expired,
        "active": active,
        "inactiveReason": (None if active else (reason or "inactive")),
        "passwordRequired": password_required,
        "authorized": authorized,
        "allowUrlUploads": bool(allow_url) and SETTINGS.social_media_uploads,
    })

@app.post("/api/invite/{token}/auth")
async def api_invite_auth(token: str, request: Request) -> JSONResponse:
    """Validate a password for an invite token, and mark this session authorized if valid."""
    try:
        body = await request.json()
    except Exception:
        body = None
    provided = (body or {}).get("password") if isinstance(body, dict) else None
    try:
        conn = db.connect()
        cur = conn.cursor()
        cur.execute("SELECT password_hash FROM invites WHERE token = ?", (token,))
        row = cur.fetchone()
        conn.close()
    except Exception as e:
        logger.exception("Invite auth lookup error: %s", e)
        return JSONResponse({"error": "db_error"}, status_code=500)
    if not row:
        return await immich_share_auth(token, request, provided)
    password_hash = row[0]
    if not password_hash:
        # No password required; mark as authorized to simplify client flow
        ia = request.session.get("inviteAuth") or {}
        ia[token] = True
        request.session["inviteAuth"] = ia
        return JSONResponse({"ok": True, "authorized": True})
    if not verify_password(password_hash, provided):
        return JSONResponse({"error": "invalid_password"}, status_code=403)
    ia = request.session.get("inviteAuth") or {}
    ia[token] = True
    request.session["inviteAuth"] = ia
    return JSONResponse({"ok": True, "authorized": True})

@app.get("/api/qr", response_model=None)
async def api_qr(request: Request):
    """Generate a QR code PNG for a given text (query param 'text')."""
    text = request.query_params.get("text")
    if not text:
        return JSONResponse({"error": "missing_text"}, status_code=400)
    if qrcode is None:
        logger.warning("qrcode library not installed; cannot generate QR")
        return JSONResponse({"error": "qr_not_available"}, status_code=501)
    import io as _io
    img = qrcode.make(text)
    buf = _io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Response(content=buf.read(), media_type="image/png")

# ---------- Platform Cookies API ----------

from .cookie_manager import (
    db_list_cookies,
    db_upsert_cookie,
    db_delete_cookie,
    is_cookie_stale,
    PLATFORM_DOMAINS,
)

@app.get("/api/cookies")
async def api_cookies_list(request: Request) -> JSONResponse:
    """List all configured platform cookies. Requires admin login."""
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    cookies = db_list_cookies(SETTINGS.state_db)
    # Mask cookie values for security (show only first 40 chars)
    for c in cookies:
        if c.get("cookie_string") and len(c["cookie_string"]) > 40:
            c["cookie_preview"] = c["cookie_string"][:40] + "..."
        else:
            c["cookie_preview"] = c.get("cookie_string", "")
        c["is_stale"] = is_cookie_stale(c.get("updated_at", ""))
    return JSONResponse({"items": cookies, "platforms": list(PLATFORM_DOMAINS.keys())})

@app.post("/api/cookies")
async def api_cookies_upsert(request: Request) -> JSONResponse:
    """Create or update a platform cookie. Requires admin login."""
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)
    platform = (body or {}).get("platform", "").strip().lower()
    cookie_string = (body or {}).get("cookie_string", "").strip()
    if not platform:
        return JSONResponse({"error": "missing_platform"}, status_code=400)
    if not cookie_string:
        return JSONResponse({"error": "missing_cookie_string"}, status_code=400)
    if platform not in PLATFORM_DOMAINS:
        return JSONResponse({"error": "unsupported_platform", "supported": list(PLATFORM_DOMAINS.keys())}, status_code=400)
    success = db_upsert_cookie(SETTINGS.state_db, platform, cookie_string)
    if success:
        return JSONResponse({"ok": True, "platform": platform})
    return JSONResponse({"error": "save_failed"}, status_code=500)

@app.delete("/api/cookies/{platform}")
async def api_cookies_delete(request: Request, platform: str) -> JSONResponse:
    """Delete a platform cookie. Requires admin login."""
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    platform = platform.strip().lower()
    deleted = db_delete_cookie(SETTINGS.state_db, platform)
    if deleted:
        return JSONResponse({"ok": True, "deleted": platform})
    return JSONResponse({"error": "not_found"}, status_code=404)

# ---------- Reddit API credentials ----------

from .db import get_app_settings, set_app_settings, delete_app_settings
from .url_downloader import REDDIT_SETTING_KEYS

def _reddit_settings_payload() -> dict:
    stored = get_app_settings(SETTINGS.state_db, list(REDDIT_SETTING_KEYS))
    env_configured = bool(SETTINGS.gallery_dl_reddit_client_id)
    if stored.get("reddit_client_id"):
        source = "menu"
        client_id, agent = stored["reddit_client_id"], stored.get("reddit_user_agent", "")
        has_token = bool(stored.get("reddit_refresh_token"))
    elif env_configured:
        source = "env"
        client_id = SETTINGS.gallery_dl_reddit_client_id
        agent = SETTINGS.gallery_dl_reddit_user_agent
        has_token = bool(SETTINGS.gallery_dl_reddit_refresh_token)
    else:
        source, client_id, agent, has_token = "none", "", "", False
    return {
        "client_id": client_id,
        "user_agent": agent,
        "has_refresh_token": has_token,
        "source": source,
        "env_configured": env_configured,
    }

@app.get("/api/settings/reddit")
async def api_reddit_settings_get(request: Request) -> JSONResponse:
    """Reddit OAuth credential status (never the token). Requires admin login."""
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return JSONResponse(_reddit_settings_payload())

@app.post("/api/settings/reddit")
async def api_reddit_settings_set(request: Request) -> JSONResponse:
    """Save Reddit OAuth credentials. Requires admin login."""
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)
    body = body if isinstance(body, dict) else {}
    client_id = str(body.get("client_id") or "").strip()
    refresh_token = str(body.get("refresh_token") or "").strip()
    user_agent = str(body.get("user_agent") or "").strip()
    if not client_id:
        return JSONResponse({"error": "missing_client_id"}, status_code=400)
    if not refresh_token:
        stored = get_app_settings(SETTINGS.state_db, ["reddit_refresh_token"])
        refresh_token = stored.get("reddit_refresh_token", "")
    try:
        set_app_settings(SETTINGS.state_db, {
            "reddit_client_id": client_id,
            "reddit_refresh_token": refresh_token,
            "reddit_user_agent": user_agent,
        })
    except Exception:
        logger.exception("Failed to save Reddit settings")
        return JSONResponse({"error": "save_failed"}, status_code=500)
    return JSONResponse(_reddit_settings_payload())

@app.delete("/api/settings/reddit")
async def api_reddit_settings_delete(request: Request) -> JSONResponse:
    """Remove saved Reddit OAuth credentials. Requires admin login."""
    if not request.session.get("accessToken"):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        delete_app_settings(SETTINGS.state_db, list(REDDIT_SETTING_KEYS))
    except Exception:
        logger.exception("Failed to delete Reddit settings")
        return JSONResponse({"error": "delete_failed"}, status_code=500)
    return JSONResponse(_reddit_settings_payload())
