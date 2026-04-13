"""
confluence_fetch.py — Confluence REST API Client (Session Auth)
=================================================================
Credentials injected at runtime via connect().
Never stored on disk — ephemeral in-memory only.
Uses same username/password as Jira (YourCompany SSO).
"""

import json
import re
from html import unescape


def _html_to_markdown(html: str, max_len: int = 4000) -> str:
    """Convert Confluence storage HTML to readable markdown.
    Handles tables, headings, lists, links, bold, italic, code, line breaks."""
    if not html:
        return ""
    text = html

    # Decode HTML entities first
    text = unescape(text)

    # Headings
    for i in range(1, 7):
        text = re.sub(rf"<h{i}[^>]*>(.*?)</h{i}>", rf"\n{'#' * i} \1\n", text, flags=re.DOTALL | re.IGNORECASE)

    # Bold / italic / code
    text = re.sub(r"<strong[^>]*>(.*?)</strong>", r"**\1**", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<b[^>]*>(.*?)</b>", r"**\1**", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<em[^>]*>(.*?)</em>", r"*\1*", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<i[^>]*>(.*?)</i>", r"*\1*", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<code[^>]*>(.*?)</code>", r"`\1`", text, flags=re.DOTALL | re.IGNORECASE)

    # Links
    text = re.sub(r'<a[^>]*href="([^"]*)"[^>]*>(.*?)</a>', r'[\2](\1)', text, flags=re.DOTALL | re.IGNORECASE)

    # Lists
    text = re.sub(r"<li[^>]*>(.*?)</li>", r"- \1\n", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"</?[uo]l[^>]*>", "\n", text, flags=re.IGNORECASE)

    # Line breaks and paragraphs
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</?p[^>]*>", "\n", text, flags=re.IGNORECASE)

    # ── Table conversion ──
    # Extract tables and convert to markdown tables
    def _convert_table(match):
        table_html = match.group(0)
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, re.DOTALL | re.IGNORECASE)
        if not rows:
            return ""
        md_rows = []
        for row in rows:
            # Get header cells or data cells
            cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.DOTALL | re.IGNORECASE)
            # Strip remaining tags inside cells
            clean_cells = [re.sub(r"<[^>]+>", "", c).strip().replace("|", "∣") for c in cells]
            if clean_cells:
                md_rows.append("| " + " | ".join(clean_cells) + " |")
        if not md_rows:
            return ""
        # Add separator after first row (treat as header)
        result = md_rows[0] + "\n"
        result += "| " + " | ".join(["---"] * md_rows[0].count("|")) + " |\n"
        result += "\n".join(md_rows[1:])
        return "\n" + result + "\n"

    text = re.sub(r"<table[^>]*>.*?</table>", _convert_table, text, flags=re.DOTALL | re.IGNORECASE)

    # Remove any remaining tags
    text = re.sub(r"<[^>]+>", "", text)

    # Clean up excessive whitespace
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = text.strip()

    return text[:max_len]
import urllib3
import requests
from config import CONFLUENCE_URL, CORPORATE_PROXY, SSL_VERIFY, EXTERNAL_TIMEOUT

# Suppress InsecureRequestWarning when SSL_VERIFY is off
if not SSL_VERIFY:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# ── Session ───────────────────────────────────────────────────
_session = requests.Session()
_session.headers.update({
    "Content-Type": "application/json",
    "Accept": "application/json",
})
_session.verify = SSL_VERIFY
if CORPORATE_PROXY:
    _session.proxies = {"http": CORPORATE_PROXY, "https": CORPORATE_PROXY}

_connected = False
_current_user = ""
_current_username = ""


def connect(username: str, password: str) -> str:
    """Inject user credentials for this session. Returns status message."""
    global _connected, _current_user, _current_username
    _session.auth = (username, password)
    try:
        resp = _session.get(f"{CONFLUENCE_URL}/rest/api/user/current", timeout=EXTERNAL_TIMEOUT)
        if resp.status_code == 200:
            data = resp.json()
            _connected = True
            _current_user = data.get("displayName", username)
            _current_username = data.get("username", username)
            return json.dumps({
                "status": "connected",
                "user": _current_user,
            })
        else:
            _session.auth = None
            return json.dumps({"error": f"Authentication failed (HTTP {resp.status_code})"})
    except Exception as e:
        _session.auth = None
        return json.dumps({"error": f"Connection failed: {e}"})


def disconnect():
    """Clear credentials from memory."""
    global _connected, _current_user, _current_username
    _session.auth = None
    _connected = False
    _current_user = ""
    _current_username = ""


def is_connected() -> bool:
    return _connected


def get_my_permissions() -> str:
    """Get current user's full permission profile:
    - User identity & groups
    - Accessible spaces with permissions
    - What they CAN and CANNOT do in this AI session"""
    if not _connected:
        return _json({"error": "Not connected."})

    # Get current user info
    user_data = _api("user/current?expand=details")

    # Get user's groups
    groups = []
    groups_data = _api(f"user/memberof?username={_current_username}")
    if "error" not in groups_data:
        for g in groups_data.get("results", []):
            groups.append(g.get("name", ""))

    # Get spaces the user can access with permissions
    spaces_data = _api("space?limit=100&expand=permissions")
    spaces = []
    if "results" in spaces_data:
        for s in spaces_data["results"]:
            space_perms = []
            for p in s.get("permissions", []):
                if p.get("subjects", {}).get("user", {}).get("results"):
                    for u in p["subjects"]["user"]["results"]:
                        if u.get("username") == _current_username:
                            space_perms.append(p.get("operation", {}).get("operation", ""))
                if p.get("subjects", {}).get("group", {}).get("results"):
                    for g in p["subjects"]["group"]["results"]:
                        if g.get("name") in groups:
                            space_perms.append(p.get("operation", {}).get("operation", ""))
            spaces.append({
                "key": s.get("key", ""),
                "name": s.get("name", ""),
                "type": s.get("type", ""),
                "your_permissions": list(set(space_perms)) if space_perms else ["read"],
            })

    # Get recent pages created/modified by this user (CQL scoped)
    my_pages = _get_user_pages(limit=10)

    return _json({
        "user": user_data.get("displayName", _current_user),
        "username": user_data.get("username", _current_username),
        "email": user_data.get("email", ""),
        "type": user_data.get("type", ""),
        "groups": groups,
        "confluence_url": CONFLUENCE_URL,
        "accessible_spaces": spaces,
        "total_spaces": len(spaces),
        "recent_pages": my_pages,
        "ai_access_policy": {
            "scope": "authenticated_user_only",
            "can_view": "Only pages in spaces your account has access to",
            "can_create": True,
            "can_search": "Content visible to your account only",
            "cannot_do": [
                "View pages in restricted spaces you don't have access to",
                "Access other users' personal spaces",
                "Modify pages without write permission in that space",
                "Access admin-only settings or configurations",
            ],
            "security": "Credentials in RAM only, auto-cleared after 30 min",
        },
    })


def get_my_pages(limit: int = 25, time_range: str = "") -> str:
    """Get pages created or last modified by the current user (CQL scoped).
    If time_range given (e.g. '7d', '24h'), only shows pages modified within that window."""
    if not _connected:
        return _json({"error": "Not connected."})
    pages = _get_user_pages(limit=limit, time_range=time_range)
    return _json({"user": _current_user, "time_range": time_range or "all",
                   "total": len(pages), "pages": pages})


def _confluence_date_cql(time_range: str) -> str:
    """Convert time_range to Confluence CQL date clause.
    Confluence CQL supports: lastmodified >= now('-7d'), etc."""
    tr = time_range.strip().lower()
    # Map to CQL-compatible duration
    mapping = {
        "15m": "15m", "30m": "30m", "1h": "1h", "2h": "2h",
        "6h": "6h", "12h": "12h", "24h": "24h",
        "1d": "1d", "3d": "3d", "7d": "7d", "14d": "14d", "30d": "30d",
    }
    cql_val = mapping.get(tr, tr)
    return f"lastmodified >= now('-{cql_val}')"


def _get_user_pages(limit: int = 25, time_range: str = "") -> list:
    """Internal: fetch pages where creator or contributor is current user.
    If time_range given, adds lastmodified date filter."""
    username = _current_username
    if not username:
        return []

    date_clause = f" AND {_confluence_date_cql(time_range)}" if time_range else ""
    # CQL: pages created by current user OR last modified by current user
    cql = (f'(creator = "{username}" OR contributor = "{username}") AND type = "page"'
           f'{date_clause} ORDER BY lastmodified DESC')
    data = _api(f"content/search?cql={requests.utils.quote(cql)}&limit={limit}"
                f"&expand=space,version")
    if "error" in data:
        # Fallback: try with currentUser() macro
        cql_fallback = f'creator = currentUser() AND type = "page"{date_clause} ORDER BY lastmodified DESC'
        data = _api(f"content/search?cql={requests.utils.quote(cql_fallback)}&limit={limit}"
                    f"&expand=space,version")
        if "error" in data:
            return []

    pages = []
    for p in data.get("results", []):
        version = p.get("version", {})
        pages.append({
            "id": p.get("id", ""),
            "title": p.get("title", ""),
            "space": p.get("space", {}).get("key", ""),
            "type": p.get("type", "page"),
            "version": version.get("number", ""),
            "modified_by": version.get("by", {}).get("displayName", ""),
            "modified": version.get("when", ""),
            "url": f"{CONFLUENCE_URL}{p.get('_links', {}).get('webui', '')}",
        })
    return pages


def _json(obj) -> str:
    return json.dumps(obj, indent=2, default=str)


def _api(path: str, method: str = "GET", data: dict = None, timeout: int = EXTERNAL_TIMEOUT) -> dict:
    """Call Confluence REST API."""
    if not _connected:
        return {"error": "Not connected. Use: confluence login <username> <password>"}
    url = f"{CONFLUENCE_URL}/rest/api/{path}"
    try:
        resp = _session.request(method=method, url=url, json=data, timeout=timeout)
        if resp.status_code >= 400:
            return {"error": f"HTTP {resp.status_code}: {resp.text[:500]}"}
        return resp.json() if resp.text else {}
    except Exception as e:
        return {"error": str(e)}


# ═══════════════════════════════════════════════════════════════
#  SEARCH
# ═══════════════════════════════════════════════════════════════

def search_content(query: str, content_type: str = "page", limit: int = 15) -> str:
    """CQL-based search across Confluence."""
    cql = f'type="{content_type}" AND text~"{query}"'
    data = _api(f"content/search?cql={requests.utils.quote(cql)}&limit={limit}")
    if "error" in data:
        return _json(data)
    results = []
    for r in data.get("results", []):
        results.append({
            "id": r.get("id"),
            "title": r.get("title"),
            "type": r.get("type"),
            "space": r.get("space", {}).get("key", ""),
            "url": f"{CONFLUENCE_URL}{r.get('_links', {}).get('webui', '')}",
        })
    return _json({"total": data.get("totalSize", len(results)), "results": results})


def get_page(page_id: str) -> str:
    """Get a Confluence page by ID."""
    data = _api(f"content/{page_id}?expand=body.storage,space,version")
    if "error" in data:
        return _json(data)
    body_html = data.get("body", {}).get("storage", {}).get("value", "")
    text = _html_to_markdown(body_html)
    return _json({
        "id": data.get("id"),
        "title": data.get("title"),
        "space": data.get("space", {}).get("key"),
        "version": data.get("version", {}).get("number"),
        "url": f"{CONFLUENCE_URL}{data.get('_links', {}).get('webui', '')}",
        "content": text,
    })


def get_page_by_title(space_key: str, title: str) -> str:
    """Find a page by exact title in a space."""
    cql = f'space="{space_key}" AND title="{title}"'
    data = _api(f"content/search?cql={requests.utils.quote(cql)}&limit=1")
    if "error" in data:
        return _json(data)
    results = data.get("results", [])
    if not results:
        return _json({"message": f"No page found: '{title}' in space {space_key}"})
    return get_page(results[0]["id"])


def open_my_page(title: str) -> str:
    """Open a page by title, scoped to current user first, then global fallback.
    Prioritizes: exact match in user's pages → fuzzy match in user's pages → exact global."""
    if not _connected:
        return _json({"error": "Not connected."})

    title_clean = title.strip()
    username = _current_username

    # 1. Try exact title match scoped to user
    if username:
        cql = f'(creator = "{username}" OR contributor = "{username}") AND title = "{title_clean}" AND type = "page"'
        data = _api(f"content/search?cql={requests.utils.quote(cql)}&limit=1"
                    f"&expand=body.storage,space,version")
        if "error" not in data and data.get("results"):
            page = data["results"][0]
            return _format_page_result(page)

    # 2. Try fuzzy title match scoped to user (title contains the search term)
    if username:
        cql = f'(creator = "{username}" OR contributor = "{username}") AND title ~ "{title_clean}" AND type = "page"'
        data = _api(f"content/search?cql={requests.utils.quote(cql)}&limit=5"
                    f"&expand=body.storage,space,version")
        if "error" not in data and data.get("results"):
            # If only one result, open it directly
            if len(data["results"]) == 1:
                return _format_page_result(data["results"][0])
            # Multiple matches — return list so user can pick
            results = []
            for r in data["results"]:
                results.append({
                    "id": r.get("id", ""),
                    "title": r.get("title", ""),
                    "space": r.get("space", {}).get("key", ""),
                    "version": r.get("version", {}).get("number", ""),
                    "modified": r.get("version", {}).get("when", ""),
                })
            return _json({"multiple_matches": True, "total": len(results),
                          "results": results, "query": title_clean})

    # 3. Global exact title match (fallback)
    cql = f'title = "{title_clean}" AND type = "page"'
    data = _api(f"content/search?cql={requests.utils.quote(cql)}&limit=1"
                f"&expand=body.storage,space,version")
    if "error" not in data and data.get("results"):
        return _format_page_result(data["results"][0])

    return _json({"message": f"No page found with title: '{title_clean}'"})


def _format_page_result(page_data: dict) -> str:
    """Format a single page result with full content."""
    body_html = page_data.get("body", {}).get("storage", {}).get("value", "")
    text = _html_to_markdown(body_html) if body_html else ""
    version = page_data.get("version", {})
    return _json({
        "id": page_data.get("id"),
        "title": page_data.get("title"),
        "space": page_data.get("space", {}).get("key"),
        "version": version.get("number"),
        "author": version.get("by", {}).get("displayName", ""),
        "last_modified": version.get("when", ""),
        "url": f"{CONFLUENCE_URL}{page_data.get('_links', {}).get('webui', '')}",
        "content": text,
    })


# ═══════════════════════════════════════════════════════════════
#  SPACE OPERATIONS
# ═══════════════════════════════════════════════════════════════

def list_spaces(limit: int = 50) -> str:
    """List all Confluence spaces."""
    data = _api(f"space?limit={limit}")
    if "error" in data:
        return _json(data)
    spaces = [{"key": s["key"], "name": s["name"], "type": s.get("type")}
              for s in data.get("results", [])]
    return _json({"total": len(spaces), "spaces": spaces})


def get_space_pages(space_key: str, limit: int = 25) -> str:
    """Get pages in a space."""
    data = _api(f"space/{space_key}/content/page?limit={limit}&expand=version")
    if "error" in data:
        return _json(data)
    pages = []
    for p in data.get("page", {}).get("results", data.get("results", [])):
        pages.append({
            "id": p.get("id"),
            "title": p.get("title"),
            "version": p.get("version", {}).get("number"),
        })
    return _json({"space": space_key, "total": len(pages), "pages": pages})


def get_recent_pages(limit: int = 10, time_range: str = "7d") -> str:
    """Get recently modified pages within a time window (default 7 days)."""
    date_cql = _confluence_date_cql(time_range)
    cql = f'type = "page" AND {date_cql} ORDER BY lastmodified DESC'
    data = _api(f"content/search?cql={requests.utils.quote(cql)}&limit={limit}&expand=space,version")
    if "error" in data:
        # Fallback without date filter
        data = _api(f"content?type=page&orderby=lastmodified desc&limit={limit}&expand=space,version")
        if "error" in data:
            return _json(data)
    pages = []
    for p in data.get("results", []):
        pages.append({
            "id": p.get("id"),
            "title": p.get("title"),
            "space": p.get("space", {}).get("key"),
            "version": p.get("version", {}).get("number"),
            "modified": p.get("version", {}).get("when"),
        })
    return _json({"time_range": time_range, "total": len(pages), "pages": pages})


def create_page(space_key: str, title: str, body: str, parent_id: str = None) -> str:
    """Create a new Confluence page."""
    payload = {
        "type": "page",
        "title": title,
        "space": {"key": space_key},
        "body": {
            "storage": {
                "value": f"<p>{body}</p>",
                "representation": "storage",
            }
        },
    }
    if parent_id:
        payload["ancestors"] = [{"id": parent_id}]
    data = _api("content", method="POST", data=payload)
    if "error" in data:
        return _json(data)
    return _json({
        "created": data.get("id"),
        "title": data.get("title"),
        "url": f"{CONFLUENCE_URL}{data.get('_links', {}).get('webui', '')}",
    })


# ═══════════════════════════════════════════════════════════════
#  EXTENDED CONFLUENCE TOOLS (from sooperset/mcp-atlassian)
#  Update, Delete, Comments, Labels
# ═══════════════════════════════════════════════════════════════

def update_page(page_id: str, title: str, body: str, version_comment: str = "") -> str:
    """Update a Confluence page. Automatically increments the version number.
    body: the new page body in storage format (HTML)."""
    # Get current version first
    current = _api(f"content/{page_id}?expand=version,space")
    if isinstance(current, dict) and "error" in current:
        return _json(current)
    current_version = current.get("version", {}).get("number", 1)
    payload = {
        "id": page_id,
        "type": "page",
        "title": title,
        "space": {"key": current.get("space", {}).get("key", "")},
        "body": {
            "storage": {
                "value": body,
                "representation": "storage",
            }
        },
        "version": {
            "number": current_version + 1,
            "message": version_comment or "Updated via DevOps AI",
        },
    }
    data = _api(f"content/{page_id}", method="PUT", data=payload)
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    return _json({"updated": page_id, "title": title, "version": current_version + 1})


def delete_page(page_id: str) -> str:
    """Delete a Confluence page by ID. USE WITH CAUTION."""
    data = _api(f"content/{page_id}", method="DELETE")
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    return _json({"deleted": page_id})


def add_page_comment(page_id: str, comment_body: str) -> str:
    """Add a comment to a Confluence page."""
    payload = {
        "type": "comment",
        "container": {"id": page_id, "type": "page"},
        "body": {
            "storage": {
                "value": f"<p>{comment_body}</p>",
                "representation": "storage",
            }
        },
    }
    data = _api("content", method="POST", data=payload)
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    return _json({"page": page_id, "comment_id": data.get("id"), "added": True})


def get_page_comments(page_id: str, limit: int = 25) -> str:
    """Get comments on a Confluence page."""
    data = _api(f"content/{page_id}/child/comment?limit={limit}&expand=body.storage,version")
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    comments = []
    for c in data.get("results", []):
        body_html = c.get("body", {}).get("storage", {}).get("value", "")
        comments.append({
            "id": c.get("id"),
            "author": c.get("version", {}).get("by", {}).get("displayName", "Unknown"),
            "body": _html_to_markdown(body_html, max_len=500),
            "created": c.get("version", {}).get("when"),
        })
    return _json({"page": page_id, "total": len(comments), "comments": comments})


def get_page_labels(page_id: str) -> str:
    """Get labels attached to a Confluence page."""
    data = _api(f"content/{page_id}/label")
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    labels = [{"name": l.get("name"), "prefix": l.get("prefix")}
              for l in data.get("results", [])]
    return _json({"page": page_id, "labels": labels, "total": len(labels)})


def add_page_label(page_id: str, label_name: str) -> str:
    """Add a label to a Confluence page."""
    data = _api(f"content/{page_id}/label", method="POST", data=[{"name": label_name, "prefix": "global"}])
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    return _json({"page": page_id, "label": label_name, "added": True})
