"""
meili_search.py — Chat history search (Meilisearch + MongoDB + Redis)
======================================================================
Three-layer architecture for searching LibreChat's history data:

  ┌─────────────┐   ┌───────────┐   ┌─────────────┐
  │ Meilisearch │   │  MongoDB  │   │    Redis    │
  │ full-text   │   │ structured│   │   cache     │
  │ search      │   │  queries  │   │  (5 min)    │
  └─────────────┘   └───────────┘   └─────────────┘

- Meilisearch: typo-tolerant full-text search on messages & conversations
- MongoDB:     recent conversations, message threads, conversation details
- Redis:       cache layer — repeated searches return instantly

LibreChat indexes:
  - `messages` index: messageId, conversationId, user, sender, text
  - `convos`   index: conversationId, title, user, tags

MongoDB collections (librechat DB):
  - messages:      {messageId, conversationId, user, sender, text, createdAt}
  - conversations: {conversationId, title, user, createdAt, updatedAt}
"""

import json
import hashlib
from datetime import datetime, timedelta, timezone

import requests as http_requests

from config import (
    MEILI_HOST, MEILI_MASTER_KEY,
    MONGO_URI, REDIS_URI, HISTORY_CACHE_TTL,
)


# ═══════════════════════════════════════════════════════════════
#  REDIS — cache layer (lazy init)
# ═══════════════════════════════════════════════════════════════

_redis_client = None
_redis_failed = False          # avoid retrying every call when Redis is down


def _get_redis():
    """Lazy-init Redis connection."""
    global _redis_client, _redis_failed
    if _redis_failed:
        return None
    if _redis_client is not None:
        return _redis_client
    try:
        import redis
        _redis_client = redis.from_url(REDIS_URI, decode_responses=True,
                                       socket_connect_timeout=2)
        _redis_client.ping()
        print(f"  [redis] Connected: {REDIS_URI}")
        return _redis_client
    except Exception as e:
        print(f"  [redis] Not available: {e}")
        _redis_failed = True
        return None


def _cache_key(prefix: str, query: str, user_id: str) -> str:
    raw = f"{prefix}:{user_id}:{query}".lower()
    return f"devops:hist:{hashlib.md5(raw.encode()).hexdigest()}"


def _cache_get(key: str):
    r = _get_redis()
    if not r:
        return None
    try:
        val = r.get(key)
        return json.loads(val) if val else None
    except Exception:
        return None


def _cache_set(key: str, data, ttl: int = None):
    r = _get_redis()
    if not r:
        return
    try:
        r.set(key, json.dumps(data, default=str), ex=ttl or HISTORY_CACHE_TTL)
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════════
#  MONGODB — structured queries (lazy init)
# ═══════════════════════════════════════════════════════════════

_mongo_db = None
_mongo_failed = False


def _get_mongo():
    """Lazy-init MongoDB connection to librechat DB."""
    global _mongo_db, _mongo_failed
    if _mongo_failed:
        return None
    if _mongo_db is not None:
        return _mongo_db
    if not MONGO_URI:
        return None
    try:
        from pymongo import MongoClient
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
        _mongo_db = client.get_database("librechat")
        # quick check
        _mongo_db.list_collection_names()
        print(f"  [mongo-hist] Connected: librechat DB")
        return _mongo_db
    except Exception as e:
        print(f"  [mongo-hist] Not available: {e}")
        _mongo_failed = True
        return None


def recent_conversations(user_id: str = "", limit: int = 10) -> list[dict]:
    """Get most recent conversations from MongoDB, sorted by updatedAt desc."""
    ck = _cache_key("recent_convos", f"limit={limit}", user_id)
    cached = _cache_get(ck)
    if cached is not None:
        return cached

    db = _get_mongo()
    if not db:
        return []
    try:
        filt = {}
        if user_id:
            filt["user"] = user_id
        cursor = db.conversations.find(
            filt,
            {"conversationId": 1, "title": 1, "updatedAt": 1, "createdAt": 1, "_id": 0},
        ).sort("updatedAt", -1).limit(limit)
        results = list(cursor)
        _cache_set(ck, results)
        return results
    except Exception as e:
        print(f"  [mongo-hist] recent_conversations error: {e}")
        return []


def conversation_messages(conversation_id: str, limit: int = 50) -> list[dict]:
    """Get messages for a specific conversation from MongoDB."""
    ck = _cache_key("conv_msgs", conversation_id, "")
    cached = _cache_get(ck)
    if cached is not None:
        return cached

    db = _get_mongo()
    if not db:
        return []
    try:
        cursor = db.messages.find(
            {"conversationId": conversation_id},
            {"messageId": 1, "sender": 1, "text": 1, "createdAt": 1, "_id": 0},
        ).sort("createdAt", 1).limit(limit)
        results = list(cursor)
        _cache_set(ck, results)
        return results
    except Exception as e:
        print(f"  [mongo-hist] conversation_messages error: {e}")
        return []


def conversation_count(user_id: str = "") -> int:
    """Count total conversations for a user."""
    db = _get_mongo()
    if not db:
        return -1
    try:
        filt = {"user": user_id} if user_id else {}
        return db.conversations.count_documents(filt)
    except Exception:
        return -1


def message_count(user_id: str = "") -> int:
    """Count total messages for a user."""
    db = _get_mongo()
    if not db:
        return -1
    try:
        filt = {"user": user_id} if user_id else {}
        return db.messages.count_documents(filt)
    except Exception:
        return -1


def mongo_text_search(query: str, user_id: str = "",
                      limit: int = 20) -> list[dict]:
    """Regex search in MongoDB messages (fallback when Meilisearch is down)."""
    ck = _cache_key("mongo_txt", query, user_id)
    cached = _cache_get(ck)
    if cached is not None:
        return cached

    db = _get_mongo()
    if not db:
        return []
    try:
        import re as _re
        filt = {"text": {"$regex": _re.escape(query), "$options": "i"}}
        if user_id:
            filt["user"] = user_id
        cursor = db.messages.find(
            filt,
            {"messageId": 1, "conversationId": 1, "sender": 1, "text": 1, "_id": 0},
        ).sort("createdAt", -1).limit(limit)
        results = list(cursor)
        _cache_set(ck, results)
        return results
    except Exception as e:
        print(f"  [mongo-hist] text search error: {e}")
        return []


# ═══════════════════════════════════════════════════════════════
#  MEILISEARCH — full-text search (fast, typo-tolerant)
# ═══════════════════════════════════════════════════════════════

def _meili_headers() -> dict:
    h = {"Content-Type": "application/json"}
    if MEILI_MASTER_KEY:
        h["Authorization"] = f"Bearer {MEILI_MASTER_KEY}"
    return h


def _search_index(index: str, query: str, user_id: str = "",
                  limit: int = 20) -> list[dict]:
    """Run a search against a Meilisearch index, with Redis cache."""
    ck = _cache_key(f"meili_{index}", query, user_id)
    cached = _cache_get(ck)
    if cached is not None:
        return cached

    url = f"{MEILI_HOST}/indexes/{index}/search"
    payload = {"q": query, "limit": limit}
    if user_id:
        payload["filter"] = f'user = "{user_id}"'
    try:
        resp = http_requests.post(url, json=payload, headers=_meili_headers(), timeout=5)
        resp.raise_for_status()
        hits = resp.json().get("hits", [])
        _cache_set(ck, hits)
        return hits
    except Exception as e:
        print(f"  [meili] search failed on '{index}': {e}")
        return []


# ── Public Meilisearch API ────────────────────────────────────

def search_conversations(query: str, user_id: str = "",
                         limit: int = 10) -> list[dict]:
    """Search conversation titles via Meilisearch."""
    return _search_index("convos", query, user_id=user_id, limit=limit)


def search_messages(query: str, user_id: str = "",
                    limit: int = 20) -> list[dict]:
    """Full-text search across all message content via Meilisearch."""
    hits = _search_index("messages", query, user_id=user_id, limit=limit)
    # If Meilisearch returned nothing, fallback to MongoDB regex search
    if not hits:
        hits = mongo_text_search(query, user_id=user_id, limit=limit)
    return hits


def is_meili_available() -> bool:
    """Check if Meilisearch is reachable."""
    try:
        resp = http_requests.get(f"{MEILI_HOST}/health", headers=_meili_headers(), timeout=3)
        return resp.status_code == 200
    except Exception:
        return False


def get_index_stats() -> dict:
    """Get document counts — tries Meilisearch first, falls back to MongoDB."""
    stats = {}
    for idx in ("messages", "convos"):
        try:
            resp = http_requests.get(
                f"{MEILI_HOST}/indexes/{idx}/stats",
                headers=_meili_headers(), timeout=3,
            )
            if resp.ok:
                stats[idx] = resp.json().get("numberOfDocuments", 0)
                continue
        except Exception:
            pass
        # Fallback: count from MongoDB
        db = _get_mongo()
        if db:
            col = "conversations" if idx == "convos" else idx
            try:
                stats[idx] = db[col].estimated_document_count()
            except Exception:
                stats[idx] = -1
        else:
            stats[idx] = -1
    return stats


# ═══════════════════════════════════════════════════════════════
#  FORMATTERS
# ═══════════════════════════════════════════════════════════════

def format_conversation_results(hits: list[dict]) -> str:
    """Format conversation search results as markdown."""
    if not hits:
        return "No matching conversations found."
    lines = ["### 🔍 Past Conversations\n"]
    for i, h in enumerate(hits, 1):
        title = h.get("title", "Untitled")
        tags = h.get("tags") or []
        tag_str = f"  `{'`, `'.join(tags)}`" if tags else ""
        updated = h.get("updatedAt", "")
        if updated:
            try:
                dt = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
                updated = f"  _(updated {dt.strftime('%b %d, %Y')})_"
            except Exception:
                updated = ""
        lines.append(f"**{i}.** {title}{tag_str}{updated}")
    lines.append(f"\n*Found {len(hits)} conversation(s).*")
    return "\n".join(lines)


def format_message_results(hits: list[dict]) -> str:
    """Format message search results as markdown."""
    if not hits:
        return "No matching messages found."
    lines = ["### 🔍 Past Messages\n"]
    for i, h in enumerate(hits, 1):
        sender = h.get("sender", "unknown")
        text = (h.get("text") or "")[:200]
        if len(h.get("text", "")) > 200:
            text += "…"
        cid = h.get("conversationId", "")[:8]
        lines.append(f"**{i}.** _{sender}_ (conv `{cid}…`): {text}\n")
    lines.append(f"*Found {len(hits)} message(s).*")
    return "\n".join(lines)


def format_recent_conversations(results: list[dict]) -> str:
    """Format recent conversations list from MongoDB."""
    if not results:
        return "No recent conversations found."
    lines = ["### 💬 Recent Conversations\n"]
    for i, c in enumerate(results, 1):
        title = c.get("title", "Untitled")
        updated = c.get("updatedAt") or c.get("createdAt", "")
        date_str = ""
        if updated:
            try:
                dt = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
                date_str = f"  _(last active {dt.strftime('%b %d, %H:%M')})_"
            except Exception:
                pass
        lines.append(f"**{i}.** {title}{date_str}")
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════
#  HEALTH — combined status
# ═══════════════════════════════════════════════════════════════

def get_backends_status() -> dict:
    """Check health of all three backends."""
    status = {
        "meilisearch": is_meili_available(),
        "mongodb": _get_mongo() is not None,
        "redis": _get_redis() is not None,
    }
    return status
