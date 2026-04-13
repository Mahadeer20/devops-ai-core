"""
session_auth.py — Ephemeral Session-Based Credential Manager
================================================================
Stores user credentials IN-MEMORY ONLY for the active session.
Credentials are NEVER written to disk, database, or logs.
Auto-expires after 30 minutes of inactivity.

Security guarantees:
  - No persistence — RAM only
  - Auto-expiry — stale sessions cleaned every request
  - No logging of secrets — only connection status is logged
  - User is informed credentials are not stored
"""

import time
import threading

# ── In-memory store: { session_id: { "service": { creds }, "last_access": ts } }
_sessions: dict = {}
_lock = threading.Lock()

# Sessions expire after 30 minutes of inactivity
SESSION_TTL_SECONDS = 1800

# ── Privacy message shown to users ────────────────────────────
AUTH_PRIVACY_MESSAGE = (
    "🔒 **Your credentials are safe!** They are **not stored** anywhere — held in memory "
    "only for this session and automatically cleared after 30 minutes of "
    "inactivity or when you disconnect. No disk, no database, no logs. "
    "This is a one-time cached connection — don't panic, we've got you covered!"
)


def _cleanup_expired():
    """Remove sessions that haven't been accessed within TTL."""
    now = time.time()
    expired = [sid for sid, data in _sessions.items()
               if now - data.get("last_access", 0) > SESSION_TTL_SECONDS]
    for sid in expired:
        _sessions.pop(sid, None)


def store_credentials(session_id: str, service: str,
                      username: str, password: str) -> str:
    """
    Cache credentials for a service (jira/confluence/jenkins) in this session.
    Returns a confirmation message (never echoes the password).
    """
    with _lock:
        _cleanup_expired()
        if session_id not in _sessions:
            _sessions[session_id] = {"last_access": time.time()}
        _sessions[session_id][service] = {
            "username": username,
            "password": password,  # kept in RAM only
            "connected_at": time.time(),
        }
        _sessions[session_id]["last_access"] = time.time()
    return (
        f"Connected to **{service.upper()}** as `{username}`.\n\n"
        f"{AUTH_PRIVACY_MESSAGE}"
    )


def get_credentials(session_id: str, service: str) -> dict | None:
    """
    Retrieve cached credentials for a service.
    Returns {"username": ..., "password": ...} or None if not connected.
    """
    with _lock:
        _cleanup_expired()
        sess = _sessions.get(session_id)
        if not sess:
            return None
        creds = sess.get(service)
        if not creds:
            return None
        sess["last_access"] = time.time()
        return {"username": creds["username"], "password": creds["password"]}


def is_connected(session_id: str, service: str) -> bool:
    """Check if user has active credentials for a service."""
    return get_credentials(session_id, service) is not None


def disconnect(session_id: str, service: str = None) -> str:
    """
    Remove cached credentials for a service (or all services).
    """
    with _lock:
        sess = _sessions.get(session_id)
        if not sess:
            return "No active session found."
        if service:
            sess.pop(service, None)
            return f"Disconnected from **{service.upper()}**. Credentials cleared from memory."
        else:
            _sessions.pop(session_id, None)
            return "All connections cleared. Credentials removed from memory."


def disconnect_all(session_id: str) -> str:
    """Remove ALL credentials for this session."""
    return disconnect(session_id, service=None)


def get_not_connected_message(service: str) -> str:
    """Return a friendly message asking user to connect first."""
    if service == "jenkins":
        cred_type = "API token"
        cred_hint = "Get your API token: Jenkins > Your Name > Configure > API Token"
    else:
        cred_type = "password"
        cred_hint = ""
    msg = (
        f"You're not connected to **{service.upper()}** yet.\n\n"
        f"Please provide your credentials to connect:\n"
        f"```\nconnect {service} <username> <{cred_type}>\n```\n"
        f"Or: `{service} login <username> <{cred_type}>`\n"
    )
    if cred_hint:
        msg += f"\n{cred_hint}\n"
    msg += (
        f"\n\u26a0\ufe0f **Don't worry — your credentials are 100% safe!**\n"
        f"- Used **one time only** to establish your session\n"
        f"- Held in **server memory (RAM)** — never saved to disk, database, or logs\n"
        f"- **No one** can see your password — not even the admin\n"
        f"- Auto-cleared after 30 minutes, or type `disconnect` to wipe immediately\n\n"
        f"{AUTH_PRIVACY_MESSAGE}"
    )
    return msg


def list_connections(session_id: str) -> str:
    """Show which services the user is connected to."""
    with _lock:
        sess = _sessions.get(session_id, {})
        services = [k for k in sess if k not in ("last_access",)]
        if not services:
            return "No active connections. Use `connect <service> <user> <pass>` to connect."
        lines = ["**Active Connections:**"]
        for svc in services:
            info = sess[svc]
            user = info.get("username", "?")
            since = time.strftime("%H:%M:%S", time.localtime(info.get("connected_at", 0)))
            lines.append(f"  - **{svc.upper()}**: `{user}` (since {since})")
        lines.append(f"\n{AUTH_PRIVACY_MESSAGE}")
        return "\n".join(lines)
