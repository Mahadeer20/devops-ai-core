"""
user_resolver.py — Resolve user identity from MongoDB or OS
=============================================================
Used by chat_server.py to greet users by their real name.
"""

import getpass
import os
import re

from config import MONGO_URI


# ── Cache ─────────────────────────────────────────────────────
_user_name_cache: dict = {}


def lookup_librechat_user(user_id: str) -> str | None:
    """Resolve LibreChat user_id → display name.
    Handles multiple formats:
      - MongoDB ObjectId (24 hex chars)
      - Email address (user@domain)
      - Plain username string
    """
    if not user_id or not MONGO_URI:
        return None
    if user_id in _user_name_cache:
        return _user_name_cache[user_id]
    try:
        from pymongo import MongoClient
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
        db = client.get_database("librechat")

        user = None
        # Strategy 1: ObjectId lookup (24 hex chars)
        if re.fullmatch(r"[0-9a-fA-F]{24}", user_id):
            from bson import ObjectId
            user = db.users.find_one({"_id": ObjectId(user_id)})
        # Strategy 2: Email lookup
        if not user and "@" in user_id:
            user = db.users.find_one({"email": user_id})
        # Strategy 3: Username lookup
        if not user:
            user = db.users.find_one({"username": user_id})

        if user:
            name = user.get("name") or user.get("username") or user.get("email", "")
            _user_name_cache[user_id] = name
            return name
    except Exception as e:
        print(f"  [user_resolver] lookup error: {e}")
    return None


def extract_user_name(raw: str | None) -> str:
    """Parse email/display-name → friendly first name."""
    if not raw:
        return ""
    if "@" in raw:
        local = raw.split("@")[0]
        parts = re.split(r"[._\-]", local)
        return parts[0].capitalize() if parts else ""
    parts = raw.strip().split()
    return parts[0].capitalize() if parts else ""


def get_os_user_name() -> str:
    """Fallback: extract first name from OS username like 'w194136'.
    Skip generic/system usernames that aren't real names."""
    try:
        full = os.environ.get("USER_DISPLAY_NAME", "") or getpass.getuser()
        # Skip system/generic usernames — not real people
        if full.lower() in ("root", "admin", "administrator", "user", "ubuntu",
                            "centos", "ec2-user", "nobody", "daemon", "www-data"):
            return ""
        return extract_user_name(full)
    except Exception:
        return ""
