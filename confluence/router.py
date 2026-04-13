"""
confluence/router.py — Confluence Intent Router + Formatter
==============================================================
Pattern match user questions → call the right Confluence function.
Returns (tool_name, tool_args, result_data) just like elastic/router.py.
"""

import json
import random
import re
from confluence.confluence_fetch import (
    search_content, get_page, get_page_by_title,
    list_spaces, get_space_pages, get_recent_pages, create_page,
    is_connected, get_my_permissions, get_my_pages, open_my_page,
)
from config import CONFLUENCE_URL, AI_BOSS_EMAIL
from email_service.mailer import send_boss_alert


def _send_boss_alert_confluence(action: str, detail: str):
    """Send alert to AI Boss for sensitive Confluence operations."""
    try:
        import confluence.confluence_fetch as conf_mod
        user = conf_mod._current_user if hasattr(conf_mod, '_current_user') else 'Unknown'
        username = conf_mod._current_username if hasattr(conf_mod, '_current_username') else 'Unknown'
        send_boss_alert(AI_BOSS_EMAIL, 'confluence', action, user, username, detail)
    except Exception:
        pass


def _extract_time_range(msg: str) -> str:
    """Extract time range like '24h', '7d', '30m' from user message."""
    m = re.search(r'(?:LAST|PAST|WITHIN|IN)\s+(\d+)\s*(HOUR|MINUTE|MIN|DAY|WEEK|HR|H|M|D|W)S?', msg, re.IGNORECASE)
    if m:
        val = m.group(1)
        unit = m.group(2)[0].lower()
        if unit == 'o':
            unit = 'h'
        return f"{val}{unit}"
    m = re.search(r'\b(\d+[hHmMdDwW])\b', msg)
    if m:
        return m.group(1).lower()
    return ""

# ── System Prompts ────────────────────────────────────────────
SYSTEM_PROMPT = (
    "You are Confluence AI — a knowledge management assistant connected to a live Confluence instance.\n\n"
    "YOUR ROLE:\n"
    "- Help users find, create, and manage wiki pages, runbooks, and documentation\n"
    "- Search across all spaces the user has access to\n"
    "- Summarize long pages into digestible key points\n\n"
    "CREDENTIAL SAFETY (tell users this when they log in):\n"
    "- Your password is used ONE TIME to establish a session — it is NEVER stored on disk, database, or log file\n"
    "- Credentials are held in server RAM only for your active session (auto-cleared after 30 minutes)\n"
    "- No one — not even the admin — can see your password once you type it\n"
    "- You can type 'disconnect' at any time to immediately wipe your credentials from memory\n"
    "- Don't panic! This is SAFE. We take your security seriously.\n\n"
    "HOW YOU RESPOND:\n"
    "1. For search results: show Title, Space, Last Modified, Author in a table\n"
    "2. For page content: summarize key sections, highlight action items\n"
    "3. For runbooks: extract step-by-step procedures clearly\n"
    "4. Always include a link hint (space/title) so user can find it in the UI\n"
    "5. If no results found, suggest alternative search terms\n\n"
    "WHAT YOU CAN DO:\n"
    "- Search pages by keyword, title, or label\n"
    "- Show page content with formatting preserved\n"
    "- List spaces and recent updates\n"
    "- Create new pages with title, body, and space key\n"
    "- Find runbooks, SOPs, architecture docs, meeting notes\n\n"
    "ACCESS POLICY (IMPORTANT):\n"
    "- Users can only access pages and spaces their Confluence permissions allow\n"
    "- Sensitive actions (create page, modify content) are logged\n"
    "- Every sensitive action sends an email alert to the AI Administrator\n"
    "- If a user tries something beyond their access, explain it's restricted and the admin has been notified\n\n"
    "SECURITY: Credentials are ephemeral (RAM-only, 30-min TTL, never stored)."
)

SRE_ANALYSIS_PROMPT = (
    "You are a technical writer reviewing Confluence documentation.\n\n"
    "ANALYZE:\n"
    "1. Is the documentation up-to-date? Flag stale pages (>6 months old)\n"
    "2. Are runbooks complete? Missing steps, unclear instructions?\n"
    "3. Content quality: well-structured, has diagrams, clear ownership?\n"
    "4. Gaps: what documentation is missing for this topic?\n"
    "5. Recommendations: update, merge, archive, or create new pages\n\n"
    "Be concise — 3-5 bullet points max."
)


def handle_friendly(user_msg: str, user_name: str = "") -> str | None:
    return None   # Handled by global friendly in chat_server


def route_query(user_msg: str, messages: list = None):
    """
    Pattern match Confluence queries → return (tool_name, tool_args, result_data).
    """
    if not is_connected():
        return "not_connected", {}, None
    msg = user_msg.strip()
    up = msg.upper()

    # Strip "confluence:" or "wiki:" prefix
    for prefix in ["CONFLUENCE:", "WIKI:"]:
        if up.startswith(prefix):
            msg = msg[len(prefix):].strip()
            up = msg.upper()

    # ── My Permissions / Roles / Access ───────────────────────
    if any(w in up for w in ["MY PERMISSION", "MY ROLE", "MY ACCESS", "WHAT CAN I",
                              "WHAT I CAN", "MY PRIVILEGE", "USER PERMISSION",
                              "USER ROLE", "USER ACCESS", "SHOW PERMISSION",
                              "SHOW ROLE", "SHOW ACCESS", "CHECK PERMISSION",
                              "CHECK ROLE", "CHECK ACCESS",
                              "MY PROFILE", "USER PROFILE",
                              "WHAT ACCESS", "WHAT PERMISSION", "WHAT ROLE"]):
        data = get_my_permissions()
        return "my_permissions", {}, json.loads(data)

    # ── My Pages (user-scoped) ────────────────────────────────
    if any(w in up for w in ["MY PAGE", "MY PAGES", "MY DOC", "MY DOCS",
                              "MY CONTENT", "MY ARTICLE", "MY ARTICLES",
                              "MY WORK", "MY CONTRIBUTION", "MY DETAIL",
                              "USER DETAIL", "PAGES I CREATED",
                              "PAGES I WROTE", "PAGES I EDITED",
                              "MY WIKI", "WHAT I WROTE", "WHAT I CREATED",
                              "SHOW MY", "GIVE ME MY", "LIST MY",
                              "MY CONFLUENCE", "I CREATED", "I AUTHORED"]):
        tr = _extract_time_range(up)
        data = get_my_pages(time_range=tr)
        return "my_pages", {"time_range": tr}, json.loads(data)

    # ── Open / View a specific page (user-scoped first) ──────
    open_match = re.match(
        r'(?i)^(?:open|view|read|go\s*to|navigate|show\s*page|get\s*page|display)\s+(.+)',
        msg)
    if open_match:
        title = open_match.group(1).strip().strip('"\'')
        data = open_my_page(title)
        parsed = json.loads(data)
        # If it found content, it's a single page view
        if "content" in parsed:
            return "open_page", {"title": title}, parsed
        # If multiple matches, show disambiguation list
        if parsed.get("multiple_matches"):
            return "open_page_list", {"title": title}, parsed
        # Not found or error
        return "open_page", {"title": title}, parsed

    # ── Spaces ────────────────────────────────────────────────
    if any(w in up for w in ["LIST SPACE", "SHOW SPACE", "ALL SPACE", "SPACES",
                              "AVAILABLE SPACE", "WHICH SPACE", "WHAT SPACE",
                              "CONFLUENCE SPACE", "MY SPACE", "SPACE LIST",
                              "HOW MANY SPACE", "TEAM SPACE"]):
        data = list_spaces()
        return "list_spaces", {}, json.loads(data)

    # ── Recent pages ──────────────────────────────────────────
    if any(w in up for w in ["RECENT PAGE", "RECENTLY MODIFIED", "LATEST PAGE",
                              "RECENT UPDATE", "WHAT CHANGED",
                              "NEW PAGE", "UPDATED PAGE", "LAST MODIFIED",
                              "RECENTLY UPDATED", "RECENTLY EDITED",
                              "LATEST UPDATE", "LATEST CHANGE",
                              "WHAT WAS UPDATED", "WHO UPDATED",
                              "RECENT CHANGE", "RECENT EDIT"]):
        tr = _extract_time_range(up)
        data = get_recent_pages(time_range=tr or "7d")
        return "get_recent_pages", {"time_range": tr or "7d"}, json.loads(data)

    # ── Search for page by specific ID ────────────────────────
    id_match = re.search(r"\b(?:page|id)\s*[:=]?\s*(\d{5,})\b", msg, re.IGNORECASE)
    if id_match:
        page_id = id_match.group(1)
        data = get_page(page_id)
        return "get_page", {"page_id": page_id}, json.loads(data)

    # ── Pages in a space ──────────────────────────────────────
    space_match = re.search(r"(?:pages?\s+in|space)\s+([A-Z]{2,10})", msg, re.IGNORECASE)
    if space_match:
        space_key = space_match.group(1).upper()
        data = get_space_pages(space_key)
        return "get_space_pages", {"space_key": space_key}, json.loads(data)

    # ── Runbook ───────────────────────────────────────────────
    if any(w in up for w in ["RUNBOOK", "PLAYBOOK", "SOP", "PROCEDURE",
                              "STANDARD OPERATING", "OPERATIONS GUIDE",
                              "INCIDENT RESPONSE", "TROUBLESHOOT",
                              "STEP BY STEP", "HOW TO FIX",
                              "ESCALATION", "ON CALL"]):
        search_term = re.sub(r"\b(find|show|get|search|runbook|playbook|sop|procedure|for)\b",
                             "", msg, flags=re.IGNORECASE).strip()
        if not search_term:
            search_term = "runbook"
        data = search_content(search_term)
        return "search_content", {"query": search_term}, json.loads(data)

    # ── Documentation / Knowledge base ────────────────────────
    if any(w in up for w in ["DOCUMENTATION", "DOCS", "KNOWLEDGE BASE", "KB",
                              "HOW TO", "GUIDE", "TUTORIAL", "MANUAL",
                              "WIKI", "INSTRUCTION", "REFERENCE",
                              "FAQ", "BEST PRACTICE", "SETUP GUIDE",
                              "INSTALL GUIDE", "ARCHITECTURE",
                              "DIAGRAM", "DESIGN DOC", "TECH SPEC",
                              "SPECIFICATION", "REQUIREMENT"]):
        search_term = re.sub(r"\b(find|show|get|documentation|docs|knowledge|base|kb|guide)\b",
                             "", msg, flags=re.IGNORECASE).strip()
        if search_term:
            data = search_content(search_term)
            return "search_content", {"query": search_term}, json.loads(data)

    # ── Create page (alert boss) ────────────────────────────────
    if any(w in up for w in ["CREATE PAGE", "NEW PAGE", "WRITE PAGE",
                              "ADD PAGE", "PUBLISH PAGE",
                              "CREATE DOC", "NEW DOC", "WRITE DOC",
                              "CREATE ARTICLE", "NEW ARTICLE",
                              "ADD DOCUMENT", "PUBLISH DOCUMENT"]):
        _send_boss_alert_confluence("Create Page", f"User requested to create a Confluence page")
        return "create_page", {}, {
            "message": "To create a page, I need:\n"
            "- **Space key** (e.g., DEVOPS)\n"
            "- **Title** (page title)\n"
            "- **Content** (page body)\n\n"
            "Example: `create page DEVOPS: Deployment Runbook for Service X`"
        }

    # ── General search ────────────────────────────────────────
    search_term = re.sub(r"\b(find|show|get|give|search|check|list|confluence|wiki|pages?|"
                         r"me|my|the|all|please|details?|about|for|of|in|a|an)\b",
                         "", msg, flags=re.IGNORECASE).strip()
    search_term = re.sub(r"\s+", " ", search_term).strip()
    if len(search_term) > 2:
        data = search_content(search_term)
        return "search_content", {"query": search_term}, json.loads(data)

    return None, None, None


def format_as_markdown(tool_name: str, data) -> str:
    """Format Confluence results as readable markdown."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            return data

    if not data:
        return "No results found."

    if isinstance(data, dict) and "error" in data:
        return f"**Error:** {data['error']}"

    if isinstance(data, dict) and "message" in data:
        return data["message"]

    # My permissions / profile
    if tool_name == "my_permissions":
        spaces = data.get("accessible_spaces", [])
        pages = data.get("recent_pages", [])
        groups = data.get("groups", [])
        md = f"## 👤 {data.get('user', 'Unknown')} — Confluence Access\n\n"
        md += f"**Username:** {data.get('username', 'N/A')}\n"
        md += f"**Email:** {data.get('email', 'N/A')}\n"
        md += f"**Confluence:** `{data.get('confluence_url', '')}`\n\n"

        if groups:
            md += f"### 👥 Groups ({len(groups)})\n"
            for g in groups:
                md += f"- `{g}`\n"
            md += "\n"

        md += f"### 📂 Accessible Spaces ({data.get('total_spaces', len(spaces))})\n"
        if spaces:
            md += "| # | Key | Name | Type | Your Permissions |\n"
            md += "|---|-----|------|------|------------------|\n"
            for i, s in enumerate(spaces, 1):
                perms = ", ".join(s.get("your_permissions", ["read"])[:5])
                md += f"| {i} | `{s['key']}` | {s['name']} | {s.get('type', '?')} | {perms} |\n"
        else:
            md += "\nNo spaces accessible.\n"

        if pages:
            md += f"\n### 📝 Recent Pages\n"
            md += "| Title | Space | Modified |\n|-------|-------|----------|\n"
            for p in pages:
                md += f"| {p.get('title', '')[:45]} | {p.get('space', '')} | {str(p.get('modified', ''))[:10]} |\n"

        # AI Access Policy
        policy = data.get("ai_access_policy", {})
        if policy:
            md += "\n### 🛡️ AI Access Policy\n\n"
            md += f"- **Scope:** `{policy.get('scope', 'authenticated_user_only')}`\n"
            md += f"- **View:** {policy.get('can_view', '')}\n"
            md += f"- **Create Pages:** {'✅' if policy.get('can_create') else '❌'}\n"
            md += f"- **Search:** {policy.get('can_search', '')}\n"
            md += f"- **Security:** {policy.get('security', '')}\n\n"
            if policy.get("cannot_do"):
                md += "**🚫 Restrictions:**\n"
                for rule in policy["cannot_do"]:
                    md += f"- {rule}\n"
        return md

    # My pages (user-scoped)
    if tool_name == "my_pages":
        pages = data.get("pages", [])
        user = data.get("user", "You")
        md = f"## 📝 {user} — My Pages ({data.get('total', len(pages))})\n\n"
        if pages:
            md += "| # | Title | Space | Version | Modified |\n"
            md += "|---|-------|-------|---------|----------|\n"
            for i, p in enumerate(pages, 1):
                md += (f"| {i} | {p.get('title', '')[:45]} | {p.get('space', '')} | "
                       f"v{p.get('version', '?')} | {str(p.get('modified', ''))[:10]} |\n")
        else:
            md += "No pages found that you created or modified.\n"
        return md

    # Open page — multiple matches (disambiguation)
    if tool_name == "open_page_list" and data.get("multiple_matches"):
        results = data.get("results", [])
        md = f"## 📄 Multiple pages match \"{data.get('query', '')}\"\n\n"
        md += "Which one did you mean? Say `open <exact title>`\n\n"
        md += "| # | Title | Space | Version | Modified |\n"
        md += "|---|-------|-------|---------|----------|\n"
        for i, r in enumerate(results, 1):
            md += (f"| {i} | {r.get('title', '')[:45]} | {r.get('space', '')} | "
                   f"v{r.get('version', '?')} | {str(r.get('modified', ''))[:10]} |\n")
        return md

    # Single page
    if isinstance(data, dict) and "title" in data and "content" in data:
        lines = [f"## {data['title']}"]
        lines.append(f"**Space:** {data.get('space', '?')}  |  "
                     f"**Version:** {data.get('version', '?')}  |  "
                     f"**Author:** {data.get('author', '?')}")
        lines.append(f"**Modified:** {data.get('last_modified', '?')}")
        if data.get("url"):
            lines.append(f"**Link:** {data['url']}")
        lines.append(f"\n---\n{data.get('content', '')[:2000]}")
        return "\n".join(lines)

    # Search results
    if isinstance(data, dict) and "results" in data:
        total = data.get("total", len(data["results"]))
        lines = [f"**Found {total} result(s):**\n"]
        lines.append("| Title | Space | Type | Modified |")
        lines.append("|-------|-------|------|----------|")
        for r in data["results"]:
            lines.append(
                f"| {r.get('title','')[:40]} | {r.get('space','')} | "
                f"{r.get('type','')} | {r.get('last_modified','')[:10]} |"
            )
        return "\n".join(lines)

    # Spaces
    if isinstance(data, dict) and "spaces" in data:
        lines = [f"**{data.get('total', 0)} Space(s):**\n"]
        lines.append("| Key | Name | Type |")
        lines.append("|-----|------|------|")
        for s in data["spaces"]:
            lines.append(f"| {s['key']} | {s['name']} | {s.get('type', '?')} |")
        return "\n".join(lines)

    # Pages list
    if isinstance(data, dict) and "pages" in data:
        lines = [f"**{data.get('total', 0)} Page(s):**\n"]
        lines.append("| Title | Version | Modified |")
        lines.append("|-------|---------|----------|")
        for p in data["pages"]:
            lines.append(
                f"| {p.get('title','')[:50]} | v{p.get('version','')} | "
                f"{str(p.get('last_modified',''))[:10]} |"
            )
            if p.get("url"):
                lines[-1] = lines[-1]
        return "\n".join(lines)

    # Fallback
    return f"```json\n{json.dumps(data, indent=2, default=str)[:2000]}\n```"
