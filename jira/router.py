"""
jira/router.py — Jira Intent Router + Formatter
===================================================
Pattern match user questions → call the right Jira function.
Returns (tool_name, tool_args, result_data) just like elastic/router.py.
"""

import json
import random
import re
import jira.jira_fetch as jira_mod
from jira.jira_fetch import (
    get_issue, search_issues, get_my_issues, create_issue, delete_issue,
    get_boards, get_active_sprint, get_sprint_issues,
    list_projects, get_project_status, is_connected,
    get_access_level, grant_full_access, revoke_full_access,
    get_my_permissions,
    get_transitions, transition_issue, add_comment, get_issue_comments,
    update_issue, link_issues,
)
from config import JIRA_URL, AI_BOSS_EMAIL
from email_service.mailer import send_boss_alert

# ── System Prompts ────────────────────────────────────────────
SYSTEM_PROMPT = (
    "You are Jira AI — an intelligent project management assistant connected to a live Jira instance.\n\n"
    "YOUR ROLE:\n"
    "- Help users manage tickets, sprints, boards, and project tracking\n"
    "- Fetch REAL data from Jira REST API — never fabricate ticket numbers or statuses\n"
    "- Understand JQL and translate natural language to Jira queries\n\n"
    "CREDENTIAL SAFETY (tell users this when they log in):\n"
    "- Your password is used ONE TIME to establish a session — it is NEVER stored on disk, database, or log file\n"
    "- Credentials are held in server RAM only for your active session (auto-cleared after 30 minutes)\n"
    "- No one — not even the admin — can see your password once you type it\n"
    "- You can type 'disconnect' at any time to immediately wipe your credentials from memory\n"
    "- Don't panic! This is SAFE. We take your security seriously.\n\n"
    "HOW YOU RESPOND:\n"
    "1. Summarize key findings first (ticket count, status breakdown)\n"
    "2. Present tickets in clean markdown tables with Key, Summary, Status, Assignee, Priority\n"
    "3. Highlight blockers, overdue items, and critical bugs with bold\n"
    "4. For sprint queries, show progress (done/in-progress/todo counts)\n"
    "5. Suggest actions: reassign, escalate, split stories, update status\n\n"
    "WHAT YOU CAN DO:\n"
    "- Show specific tickets (PROJ-123), search by JQL, list my tickets\n"
    "- Sprint overview: active sprint, velocity, remaining work\n"
    "- Board status: Kanban/Scrum board columns and WIP\n"
    "- Project health: open bugs, blockers, overdue stories\n"
    "- Create tickets with summary, description, type, priority\n\n"
    "ACCESS POLICY (IMPORTANT):\n"
    "- You ONLY show tickets assigned to or reported by the authenticated user\n"
    "- You NEVER display other users' tickets, even if the user has read access\n"
    "- All searches are automatically scoped to the current user\n"
    "- If asked about other users' tickets, explain you only show their own data\n"
    "- DELETE is only allowed if the user is the creator or assignee of the ticket\n"
    "- Any unauthorized access attempt triggers an email alert to the AI Administrator\n\n"
    "SECURITY: Credentials are ephemeral (RAM-only, 30-min TTL, never stored)."
)

SRE_ANALYSIS_PROMPT = (
    "You are a senior DevOps project analyst reviewing Jira data.\n\n"
    "ANALYZE:\n"
    "1. Sprint health: is the team on track? Velocity trend?\n"
    "2. Blockers: what's stuck and why? Who needs to unblock?\n"
    "3. Bug trend: are bugs increasing? Which components are fragile?\n"
    "4. Workload: is work evenly distributed? Anyone overloaded?\n"
    "5. Recommendations: prioritize, reassign, escalate, or defer\n\n"
    "Be concise — 3-5 bullet points max. Actionable, not theoretical."
)


def handle_friendly(user_msg: str, user_name: str = "") -> str | None:
    """Handle Jira-specific greetings."""
    return None   # Handled by global friendly in chat_server


def _send_boss_blocked_alert(module: str, action: str, detail: str):
    """Send an alert to AI Boss when a user is blocked from a destructive action."""
    try:
        display = jira_mod._current_user or "Unknown"
        username = jira_mod._current_username or "Unknown"
        result = send_boss_alert(AI_BOSS_EMAIL, module, action, display, username, detail)
        print(f"\033[93m[BOSS ALERT] {action}: {result}\033[0m")
    except Exception as e:
        print(f"\033[91m[BOSS ALERT FAILED] {action}: {e}\033[0m")


def _extract_time_range(msg: str) -> str:
    """Extract time range like '24h', '7d', '30m' from user message."""
    m = re.search(r'(?:LAST|PAST|WITHIN|IN)\s+(\d+)\s*(HOUR|MINUTE|MIN|DAY|WEEK|HR|H|M|D|W)S?', msg, re.IGNORECASE)
    if m:
        val = m.group(1)
        unit = m.group(2)[0].lower()
        if unit == 'o':  # HOur
            unit = 'h'
        return f"{val}{unit}"
    m = re.search(r'\b(\d+[hHmMdDwW])\b', msg)
    if m:
        return m.group(1).lower()
    return ""


def route_query(user_msg: str, messages: list = None):
    """
    Pattern match Jira queries → return (tool_name, tool_args, result_data).
    ORDER MATTERS: Action patterns (close/create/transition/comment/delete)
    are checked BEFORE bare ticket key lookup to avoid intercepting actions.
    """
    if not is_connected():
        return "not_connected", {}, None
    msg = user_msg.strip()
    up = msg.upper()

    # Strip "jira:" prefix if present
    if up.startswith("JIRA:"):
        msg = msg[5:].strip()
        up = msg.upper()

    # Helper: extract ticket key from message
    ticket_match = re.search(r"\b([A-Z]{2,10}-\d{1,6})\b", msg)

    # ══════════════════════════════════════════════════════════
    #  ACTION PATTERNS — must be checked BEFORE bare ticket lookup
    # ══════════════════════════════════════════════════════════

    # ── Close / Resolve ticket ────────────────────────────────
    if any(w in up for w in ["CLOSE TICKET", "CLOSE ISSUE", "CLOSE THIS",
                              "RESOLVE TICKET", "RESOLVE ISSUE", "RESOLVE THIS",
                              "MARK AS DONE", "MARK AS CLOSED", "MARK DONE",
                              "MARK CLOSED", "MARK RESOLVED", "SET TO DONE",
                              "SET TO CLOSED", "MOVE TO DONE", "MOVE TO CLOSED",
                              "CAN YOU CLOSE", "CAN U CLOSE", "PLEASE CLOSE",
                              "CLOSE IT", "RESOLVE IT"]):
        if not ticket_match:
            return "transition_issue", {}, {
                "message": "To close a ticket, provide the ticket key:\n"
                           "Example: `close ticket PROJ-123`\n\n"
                           "I'll find the right workflow transition for you."
            }
        key = ticket_match.group(1)
        # Get available transitions and find Close/Done/Resolved
        trans_data = json.loads(get_transitions(key))
        if "error" in trans_data:
            return "get_transitions", {"issue_key": key}, trans_data
        close_names = ["close", "closed", "done", "resolve", "resolved", "close issue"]
        close_trans = None
        for t in trans_data.get("transitions", []):
            if t["name"].lower() in close_names or (t.get("to_status") or "").lower() in close_names:
                close_trans = t
                break
        if not close_trans:
            # Show available transitions so user can pick
            avail = ", ".join(f"**{t['name']}** → {t.get('to_status', '?')}" for t in trans_data.get("transitions", []))
            return "get_transitions", {"issue_key": key}, {
                "message": f"No 'Close' or 'Done' transition found for **{key}**.\n\n"
                           f"Available transitions: {avail}\n\n"
                           f"Try: `transition {key} to <status name>`"
            }
        result = json.loads(transition_issue(key, close_trans["id"], "Closed via AI ChatOps"))
        if "error" in result:
            return "transition_issue", {"issue_key": key}, result
        return "transition_issue", {"issue_key": key}, {
            "message": f"✅ Ticket **{key}** has been closed.\n\n"
                       f"Transition: **{close_trans['name']}** → **{close_trans.get('to_status', 'Done')}**"
        }

    # ── Transition ticket to any status ───────────────────────
    trans_match = re.search(
        r"(?:TRANSITION|MOVE|CHANGE\s*STATUS|SET\s*STATUS|MOVE\s*TO)\s+"
        r"(?:(?:TICKET|ISSUE)\s+)?([A-Z]{2,10}-\d{1,6})\s+(?:TO\s+)?(.+)",
        up
    )
    if not trans_match:
        trans_match = re.search(
            r"([A-Z]{2,10}-\d{1,6})\s+(?:TRANSITION|MOVE|CHANGE\s*STATUS)\s+(?:TO\s+)?(.+)",
            up
        )
    if trans_match:
        key = trans_match.group(1)
        target_status = trans_match.group(2).strip().strip('"').strip("'")
        trans_data = json.loads(get_transitions(key))
        if "error" in trans_data:
            return "get_transitions", {"issue_key": key}, trans_data
        # Find matching transition
        found = None
        for t in trans_data.get("transitions", []):
            if (target_status.lower() in t["name"].lower() or
                target_status.lower() in (t.get("to_status") or "").lower()):
                found = t
                break
        if not found:
            avail = ", ".join(f"**{t['name']}** → {t.get('to_status', '?')}" for t in trans_data.get("transitions", []))
            return "get_transitions", {"issue_key": key}, {
                "message": f"No transition matching '{target_status}' found for **{key}**.\n\n"
                           f"Available: {avail}"
            }
        result = json.loads(transition_issue(key, found["id"]))
        if "error" in result:
            return "transition_issue", {"issue_key": key}, result
        return "transition_issue", {"issue_key": key}, {
            "message": f"✅ **{key}** transitioned: **{found['name']}** → **{found.get('to_status', '?')}**"
        }

    # ── Show transitions for a ticket ─────────────────────────
    if any(w in up for w in ["SHOW TRANSITION", "LIST TRANSITION", "AVAILABLE TRANSITION",
                              "WHAT TRANSITION", "WORKFLOW", "STATUS OPTION"]):
        if not ticket_match:
            return "get_transitions", {}, {"message": "Provide a ticket key: `show transitions PROJ-123`"}
        key = ticket_match.group(1)
        data = json.loads(get_transitions(key))
        return "get_transitions", {"issue_key": key}, data

    # ── Add comment ───────────────────────────────────────────
    comment_match = re.search(
        r"(?:ADD\s*COMMENT|COMMENT\s*ON|POST\s*COMMENT|ADD\s*NOTE)\s+(?:TO\s+|ON\s+)?([A-Z]{2,10}-\d{1,6})\s*[:\-]?\s*(.+)",
        up
    )
    if not comment_match:
        comment_match = re.search(
            r"([A-Z]{2,10}-\d{1,6})\s+(?:ADD\s*COMMENT|COMMENT)\s*[:\-]?\s*(.+)",
            up
        )
    if comment_match:
        key = comment_match.group(1)
        body = user_msg[comment_match.start(2):comment_match.end(2)].strip()  # preserve original case
        data = json.loads(add_comment(key, body))
        return "add_comment", {"issue_key": key, "body": body}, data

    # ── Show comments ─────────────────────────────────────────
    if any(w in up for w in ["SHOW COMMENT", "LIST COMMENT", "GET COMMENT",
                              "COMMENTS ON", "COMMENTS FOR", "TICKET COMMENT"]):
        if not ticket_match:
            return "get_issue_comments", {}, {"message": "Provide a ticket key: `show comments PROJ-123`"}
        key = ticket_match.group(1)
        data = json.loads(get_issue_comments(key))
        return "get_issue_comments", {"issue_key": key}, data

    # ── Create ticket ─────────────────────────────────────────
    if any(w in up for w in ["CREATE TICKET", "CREATE ISSUE", "NEW TICKET", "NEW ISSUE", "RAISE",
                              "CREATE BUG", "CREATE TASK", "CREATE STORY",
                              "LOG TICKET", "LOG ISSUE", "LOG BUG",
                              "FILE TICKET", "FILE ISSUE", "FILE BUG",
                              "SUBMIT TICKET", "SUBMIT ISSUE",
                              "RAISE TICKET", "RAISE ISSUE", "RAISE BUG",
                              "NEED TO CREATE", "WANT TO CREATE",
                              "I WANT TO CREATE", "I NEED TO CREATE",
                              "CAN YOU CREATE", "CAN U CREATE", "PLEASE CREATE"]):
        # Try to parse inline creation: "create ticket PROJ: Summary (Bug, High)"
        create_match = re.search(
            r"([A-Z]{2,10})\s*[:]\s*(.+?)(?:\s*\((\w+)(?:,\s*(\w+))?\))?\s*$",
            msg
        )
        if create_match:
            project = create_match.group(1)
            summary = create_match.group(2).strip()
            issue_type = create_match.group(3) or "Task"
            priority = create_match.group(4) or "Medium"
            data = json.loads(create_issue(project, summary, issue_type, "", priority))
            return "create_issue", {"project": project, "summary": summary}, data
        return "create_issue", {}, {"message": "To create a ticket, I need:\n"
               "- **Project key** (e.g., TPCE)\n- **Summary** (one-line title)\n"
               "- **Type** (Task/Bug/Story)\n- **Priority** (High/Medium/Low)\n\n"
               "Example: `create ticket TPCE: Fix login page timeout (Bug, High)`\n\n"
               "Or provide details and I'll create it for you!"}

    # ── Delete ticket (ownership enforced) ────────────────────
    if any(w in up for w in ["DELETE TICKET", "DELETE ISSUE", "REMOVE TICKET", "REMOVE ISSUE",
                              "DELETE BUG", "DELETE TASK", "DELETE STORY",
                              "REMOVE BUG", "REMOVE TASK", "REMOVE STORY"]):
        if not ticket_match:
            return "delete_issue", {}, {
                "message": "To delete a ticket, provide the ticket key:\n"
                           "Example: `delete ticket PROJ-123`\n\n"
                           "⚠️ You can only delete tickets where you are the **creator** or **assignee**."
            }
        key = ticket_match.group(1)
        data = delete_issue(key)
        parsed = json.loads(data)
        if parsed.get("blocked"):
            _send_boss_blocked_alert(
                "jira", "Delete Ticket",
                f"Tried to delete {key} — not the creator or assignee."
            )
        return "delete_issue", {"issue_key": key}, parsed

    # ── Last created / recently created ticket ────────────────
    if any(w in up for w in ["LAST CREATED", "RECENTLY CREATED", "MY LATEST",
                              "NEWEST TICKET", "LATEST TICKET", "LAST TICKET I CREATED",
                              "MOST RECENT TICKET"]):
        jql = "reporter = currentUser() ORDER BY created DESC"
        data = search_issues(jql, max_results=5)
        return "search_issues", {"jql": jql}, json.loads(data)

    # ══════════════════════════════════════════════════════════
    #  READ PATTERNS — ticket lookup and queries
    # ══════════════════════════════════════════════════════════

    # ── Get specific ticket (PROJ-123) ────────────────────────
    # Read-only viewing — checked AFTER action patterns above
    if ticket_match:
        key = ticket_match.group(1)
        data = get_issue(key)
        return "get_issue", {"issue_key": key}, json.loads(data)

    # ── My tickets / assigned to me ───────────────────────────
    if any(w in up for w in [
        # English — direct
        "MY TICKET", "MY ISSUE", "ASSIGNED TO ME", "MY TASK",
        "MY OPEN", "MY CLOSED", "MY DONE", "MY WORK",
        "MY STATUS", "MY DETAIL", "MY BUG", "MY STORY", "MY STORIES",
        # English — natural phrases
        "OPENED TICKET", "CLOSED TICKET", "OPEN TICKET", "PENDING TICKET",
        "TICKET OF MINE", "TICKETS OF MINE", "ISSUE OF MINE", "ISSUES OF MINE",
        "OF MINE", "BELONG TO ME", "OWNED BY ME",
        "SHOW TICKET", "SHOW ISSUE", "LIST TICKET", "LIST ISSUE",
        "GIVE TICKET", "GIVE ISSUE", "GET TICKET", "GET ISSUE",
        # Conversational / casual
        "WHAT ARE MY", "SHOW ME MY", "GIVE ME MY", "LIST MY",
        "FETCH MY", "PULL MY", "DISPLAY MY", "BRING MY",
        "ANY TICKET", "ANY ISSUE", "PENDING ISSUE", "PENDING TASK",
        "WHAT TICKET", "WHAT ISSUE", "WHICH TICKET", "WHICH ISSUE",
        "DO I HAVE", "HAVE ANY TICKET", "HAVE ANY ISSUE",
        "TICKET STATUS", "ISSUE STATUS", "TASK STATUS",
        "TICKETS ASSIGNED", "ISSUES ASSIGNED", "TASKS ASSIGNED",
        "ASSIGNED TICKET", "ASSIGNED ISSUE", "ASSIGNED TASK",
        # Short forms
        "ALL TICKET", "ALL ISSUE", "ALL TASK", "ALL MY",
        "SHOW ALL", "LIST ALL", "MY ALL",
        # Contextual / work
        "WHAT I AM WORKING", "WHAT AM I WORKING", "WORKING ON",
        "IN PROGRESS", "TODO", "TO DO", "BACKLOG",
        "MY QUEUE", "MY BACKLOG", "MY TODO", "MY TO DO",
        # Reporting
        "MY REPORT", "SUMMARY OF MY", "MY SUMMARY",
        "OVERVIEW OF MY", "MY OVERVIEW",
    ]):
        # Determine status filter
        has_closed = any(w in up for w in ["CLOSED", "DONE", "COMPLETED", "RESOLVED"])
        has_open = any(w in up for w in ["OPEN", "ACTIVE", "PROGRESS", "TODO", "OPENED"])
        if has_closed and has_open:
            status = "all"  # User wants both open AND closed
        elif has_closed:
            status = "closed"
        else:
            status = "open"
        tr = _extract_time_range(up)
        data = get_my_issues(status, tr)
        return "get_my_issues", {"status": status, "time_range": tr}, json.loads(data)

    # ── Search with JQL (still scoped to user) ────────────────
    jql_match = re.search(r"(?:jql|query)\s*[:=]\s*(.+)", msg, re.IGNORECASE)
    if jql_match:
        jql = jql_match.group(1).strip()
        # search_issues auto-adds user scope if currentUser() not in JQL
        data = search_issues(jql)
        return "search_issues", {"jql": jql}, json.loads(data)

    # ── Sprint ────────────────────────────────────────────────
    if any(w in up for w in ["SPRINT", "CURRENT SPRINT", "ACTIVE SPRINT",
                              "SPRINT STATUS", "SPRINT PROGRESS",
                              "SPRINT REPORT", "SPRINT SUMMARY",
                              "WHAT SPRINT", "WHICH SPRINT",
                              "SPRINT BOARD", "SPRINT DETAIL",
                              "SPRINT VELOCITY", "SPRINT BURNDOWN",
                              "HOW IS THE SPRINT", "SPRINT HEALTH"]):
        # Would need board_id — use first board as default
        data = get_boards()
        boards = json.loads(data)
        if boards.get("boards"):
            board_id = boards["boards"][0]["id"]
            sprint_data = get_active_sprint(board_id)
            return "get_active_sprint", {"board_id": board_id}, json.loads(sprint_data)
        return "get_boards", {}, boards

    # ── Boards ────────────────────────────────────────────────
    if any(w in up for w in ["BOARD", "BOARDS", "KANBAN", "SCRUM",
                              "JIRA BOARD", "MY BOARD", "BOARD LIST",
                              "SHOW BOARD", "LIST BOARD", "AGILE BOARD"]):
        data = get_boards()
        return "get_boards", {}, json.loads(data)

    # ── Projects (user's projects — based on tickets they own) ─
    if any(w in up for w in ["PROJECT", "PROJECTS", "LIST PROJECT",
                              "SHOW PROJECT", "MY PROJECT", "ALL PROJECT",
                              "WHICH PROJECT", "WHAT PROJECT",
                              "PROJECT LIST", "AVAILABLE PROJECT",
                              "HOW MANY PROJECT", "PROJECT I WORK",
                              "PROJECT I AM"]):
        jql = '(assignee = currentUser() OR reporter = currentUser()) ORDER BY project ASC'
        data = search_issues(jql, max_results=50)
        parsed = json.loads(data)
        # Extract unique projects from user's tickets
        seen = set()
        projects = []
        for iss in parsed.get("issues", []):
            pkey = iss.get("key", "").rsplit("-", 1)[0]
            if pkey and pkey not in seen:
                seen.add(pkey)
                projects.append(pkey)
        return "list_projects", {}, {
            "message": f"You are involved in **{len(projects)}** project(s):\n" +
                       "\n".join(f"- **{p}**" for p in sorted(projects)),
            "projects": sorted(projects),
        }

    # ── Open bugs (scoped to user) ──────────────────────────
    if "BUG" in up and any(w in up for w in ["OPEN", "UNRESOLVED", "ACTIVE",
                                              "MY BUG", "PENDING",
                                              "OUTSTANDING", "REMAINING",
                                              "NOT FIXED", "UNFIXED"]):
        jql = ('type = Bug AND status NOT IN (Done, Closed, Resolved) '
               'AND (assignee = currentUser() OR reporter = currentUser()) '
               'ORDER BY priority DESC')
        data = search_issues(jql)
        return "search_issues", {"jql": jql}, json.loads(data)

    # ── Who am I / my user / my profile / my permissions ────────
    if any(w in up for w in ["WHO AM I", "MY USER", "MY PROFILE", "MY ACCOUNT",
                              "MY NAME", "MY DETAIL", "MY ROLE", "MY PERMISSION",
                              "CHECK USER", "THIS MY USER", "IS MY USER",
                              "LOGGED IN AS", "CURRENT USER", "MY SESSION",
                              "MY LOGIN", "MY CREDENTIAL", "AM I LOGGED",
                              "JIRA USER", "MY JIRA", "MY ACCESS",
                              "WHAT CAN I", "MY GROUP", "MY ROLE",
                              "WHAT PERMISSION", "WHAT ACCESS"]):
        data = get_my_permissions()
        return "my_permissions", {}, json.loads(data)

    # ── General search (ALWAYS scoped to current user) ────────
    # Only search within tickets the user is involved in
    search_terms = re.sub(r"\b(show|find|search|list|get|jira|me|my|please)\b", "", msg, flags=re.IGNORECASE).strip()
    if len(search_terms) > 2:
        jql = (f'text ~ "{search_terms}" AND (assignee = currentUser() OR reporter = currentUser()) '
               f'ORDER BY updated DESC')
        data = search_issues(jql, max_results=10)
        return "search_issues", {"jql": jql}, json.loads(data)

    return None, None, None


def format_as_markdown(tool_name: str, data) -> str:
    """Format Jira results as readable markdown."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            return data

    if not data:
        return "No results found."

    # Error (including ACCESS DENIED)
    if isinstance(data, dict) and "error" in data:
        if data.get("blocked"):
            return (
                f"🚫 **Access Denied**\n\n"
                f"{data.get('message', data['error'])}\n\n"
                f"📧 An alert has been sent to the **AI Administrator** about this request."
            )
        return f"**Error:** {data['error']}"

    # Message-based responses (profile, create prompt, delete success, etc.)
    if isinstance(data, dict) and "message" in data and "key" not in data:
        return data["message"]

    # Deleted ticket
    if isinstance(data, dict) and "deleted" in data:
        return f"✅ {data['message']}"

    # Single issue — show full details, with info tag if not yours
    if isinstance(data, dict) and "key" in data and "summary" in data:
        lines = [f"## {data['key']} — {data.get('summary', '')}"]
        if data.get("info"):
            lines.append(f"\n{data['info']}\n")
        lines.append(f"**Status:** {data.get('status', '?')}  |  "
                     f"**Priority:** {data.get('priority', '?')}  |  "
                     f"**Type:** {data.get('type', '?')}")
        lines.append(f"**Assignee:** {data.get('assignee', '?')}  |  "
                     f"**Reporter:** {data.get('reporter', '?')}")
        if data.get("labels"):
            lines.append(f"**Labels:** {', '.join(data['labels'])}")
        if data.get("description"):
            lines.append(f"\n**Description:**\n{data['description']}")
        return "\n".join(lines)

    # Issue list
    if isinstance(data, dict) and "issues" in data:
        total = data.get("total", len(data["issues"]))
        lines = [f"**Found {total} issue(s):**\n"]
        lines.append("| Key | Summary | Status | Priority | Assignee |")
        lines.append("|-----|---------|--------|----------|----------|")
        for issue in data["issues"]:
            lines.append(
                f"| {issue.get('key','')} | {issue.get('summary','')[:50]} | "
                f"{issue.get('status','')} | {issue.get('priority','')} | "
                f"{issue.get('assignee','')} |"
            )
        return "\n".join(lines)

    # Boards
    if isinstance(data, dict) and "boards" in data:
        lines = [f"**{data.get('total', 0)} Board(s):**\n"]
        for b in data["boards"]:
            lines.append(f"- **{b['name']}** (ID: {b['id']}, Type: {b.get('type', '?')})")
        return "\n".join(lines)

    # Projects
    if isinstance(data, dict) and "projects" in data:
        lines = [f"**{data.get('total', 0)} Project(s):**\n"]
        lines.append("| Key | Name | Lead |")
        lines.append("|-----|------|------|")
        for p in data["projects"]:
            lines.append(f"| {p['key']} | {p['name']} | {p.get('lead', '?')} |")
        return "\n".join(lines)

    # My Permissions / Profile
    if isinstance(data, dict) and "ai_access_policy" in data:
        md = f"### 🔐 Jira Access Profile\n\n"
        md += f"**User:** {data.get('user', '?')} (`{data.get('username', '?')}`)\n"
        md += f"**Email:** {data.get('email', 'N/A')}\n"
        md += f"**Jira URL:** `{data.get('jira_url', '')}`\n\n"

        groups = data.get("groups", [])
        if groups:
            md += f"#### 👥 Groups ({len(groups)})\n"
            for g in groups:
                md += f"- `{g}`\n"
            md += "\n"
        else:
            md += "**Groups:** None found\n\n"

        # Jira permissions
        perms = data.get("permissions", {})
        if perms:
            md += "#### ✅ Jira Permissions\n\n"
            md += "| Permission | Granted |\n| :--- | :--- |\n"
            for pname, granted in perms.items():
                icon = "✅" if granted else "❌"
                md += f"| {pname.replace('_', ' ').title()} | {icon} |\n"
            md += "\n"

        # Project access
        proj_access = data.get("project_access", [])
        if proj_access:
            md += f"#### 📁 Project Access ({data.get('total_projects', 0)} projects)\n\n"
            md += "| Project | Name | Your Roles | Lead |\n"
            md += "| :--- | :--- | :--- | :--- |\n"
            for p in proj_access:
                roles_str = ", ".join(p.get("roles", ["Viewer"]))
                md += f"| `{p['project_key']}` | {p['project_name']} | {roles_str} | {p.get('lead', '?')} |\n"
            md += "\n"

        # AI access policy
        policy = data.get("ai_access_policy", {})
        md += "#### 🛡️ AI Access Policy\n\n"
        md += f"- **Scope:** `{policy.get('scope', 'self_only')}` — {policy.get('can_view', '')}\n"
        md += f"- **Create:** {'✅ Allowed' if policy.get('can_create') else '❌ Denied'}\n"
        md += f"- **Delete:** {policy.get('can_delete', 'Restricted')}\n"
        md += f"- **Security:** {policy.get('security', '')}\n\n"
        if policy.get("cannot_do"):
            md += "**🚫 Restrictions:**\n"
            for rule in policy["cannot_do"]:
                md += f"- {rule}\n"
        return md

    # Transitions list
    if isinstance(data, dict) and "transitions" in data:
        lines = [f"**Available transitions for {data.get('issue', '?')}:**\n"]
        for t in data["transitions"]:
            lines.append(f"- **{t['name']}** → {t.get('to_status', '?')} (ID: {t['id']})")
        if not data["transitions"]:
            lines.append("_No transitions available for this ticket._")
        return "\n".join(lines)

    # Transition result
    if isinstance(data, dict) and "transitioned" in data:
        return f"✅ Ticket **{data['transitioned']}** transitioned successfully."

    # Comments list
    if isinstance(data, dict) and "comments" in data:
        total = data.get("total", len(data["comments"]))
        if total == 0:
            return f"No comments found on **{data.get('issue', '?')}**."
        lines = [f"**{total} comment(s) on {data.get('issue', '?')}:**\n"]
        for c in data["comments"]:
            lines.append(f"---\n**{c.get('author', '?')}** — _{c.get('created', '')}_\n\n{c.get('body', '')}\n")
        return "\n".join(lines)

    # Comment added
    if isinstance(data, dict) and "added" in data:
        return f"✅ Comment added to **{data.get('issue', '?')}**."

    # Fallback
    return f"```json\n{json.dumps(data, indent=2, default=str)[:2000]}\n```"
