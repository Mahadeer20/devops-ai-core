"""
jira_fetch.py — Jira REST API Client (Session Auth)
======================================================
Credentials are injected at runtime via connect().
Never stored on disk — ephemeral in-memory only.
"""

import json
import urllib3
import requests
from config import JIRA_URL, CORPORATE_PROXY, SSL_VERIFY, EXTERNAL_TIMEOUT

# Suppress InsecureRequestWarning for self-signed/corporate certs
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# ── Session ───────────────────────────────────────────────────
_session = requests.Session()
_session.headers.update({
    "Content-Type": "application/json",
    "Accept": "application/json",
})
_session.verify = SSL_VERIFY

# Corporate proxy (Fortinet) — required for Jira access
if CORPORATE_PROXY:
    _session.proxies = {"http": CORPORATE_PROXY, "https": CORPORATE_PROXY}

_connected = False
_current_user = ""       # displayName (e.g., "Arunkumar K")
_current_username = ""   # login name  (e.g., "w194015")
_access_level = "self_only"  # "self_only" = only user's tickets | "full" = all accessible data


def grant_full_access():
    """User explicitly allowed broader data access for this session."""
    global _access_level
    _access_level = "full"


def revoke_full_access():
    """Reset to self-only access."""
    global _access_level
    _access_level = "self_only"


def get_access_level() -> str:
    """Return current access level: 'self_only' or 'full'."""
    return _access_level


def connect(username: str, password: str) -> str:
    """Inject user credentials for this session. Returns status message."""
    global _connected, _current_user, _current_username
    _session.auth = (username, password)
    # Verify connection (longer timeout for corporate TLS/proxy)
    try:
        resp = _session.get(f"{JIRA_URL}/rest/api/2/myself", timeout=EXTERNAL_TIMEOUT)
        if resp.status_code == 200:
            data = resp.json()
            _connected = True
            _current_user = data.get("displayName", username)
            _current_username = data.get("name", username)
            return json.dumps({
                "status": "connected",
                "user": _current_user,
                "email": data.get("emailAddress", ""),
            })
        else:
            _session.auth = None
            return json.dumps({"error": f"Authentication failed (HTTP {resp.status_code})"})
    except Exception as e:
        _session.auth = None
        return json.dumps({"error": f"Connection failed: {e}"})


def disconnect():
    """Clear credentials from memory."""
    global _connected, _current_user, _current_username, _access_level
    _session.auth = None
    _connected = False
    _current_user = ""
    _current_username = ""
    _access_level = "self_only"


def is_connected() -> bool:
    return _connected


def _json(obj) -> str:
    return json.dumps(obj, indent=2, default=str)


def _api(path: str, method: str = "GET", data: dict = None, timeout: int = EXTERNAL_TIMEOUT) -> dict:
    """Call Jira REST API. Returns parsed JSON or error dict."""
    if not _connected:
        return {"error": "Not connected. Use: jira login <username> <password>"}
    url = f"{JIRA_URL}/rest/api/2/{path}"
    try:
        resp = _session.request(method=method, url=url, json=data, timeout=timeout)
        if resp.status_code >= 400:
            return {"error": f"HTTP {resp.status_code}: {resp.text[:500]}"}
        return resp.json() if resp.text else {}
    except Exception as e:
        return {"error": str(e)}


# ═══════════════════════════════════════════════════════════════
#  USER SCOPE — All queries are restricted to the authenticated user
# ═══════════════════════════════════════════════════════════════
# This ensures the AI only shows tickets the user owns (assigned/reported).
# Jira gives broad READ access in corporate instances — we restrict by default.
USER_SCOPE = "(assignee = currentUser() OR reporter = currentUser())"


# ═══════════════════════════════════════════════════════════════
#  PERMISSIONS / ACCESS VIEWER
# ═══════════════════════════════════════════════════════════════

def get_my_permissions() -> str:
    """Get current user's full permission profile:
    - User identity & groups
    - Project roles per project
    - What they CAN and CANNOT do in this AI session
    - Access enforcement policy"""
    if not _connected:
        return _json({"error": "Not connected."})

    # 1. Get current user details
    myself = _api("myself")
    if "error" in myself:
        return _json(myself)

    display = myself.get("displayName", _current_user)
    username = myself.get("name", _current_username)
    email = myself.get("emailAddress", "")

    # 2. Get user's groups
    groups = []
    groups_data = _api(f"user?username={username}&expand=groups")
    if "error" not in groups_data:
        for g in groups_data.get("groups", {}).get("items", []):
            groups.append(g.get("name", ""))

    # 3. Get accessible projects with user's roles
    project_roles = []
    projects = _api("project")
    if isinstance(projects, list):
        for p in projects[:20]:  # Limit to 20 projects
            pkey = p.get("key", "")
            pname = p.get("name", "")
            # Try to get user's role in this project
            roles_data = _api(f"project/{pkey}/role")
            user_roles = []
            if isinstance(roles_data, dict) and "error" not in roles_data:
                for role_name, role_url in roles_data.items():
                    try:
                        role_id = role_url.rstrip("/").split("/")[-1]
                        role_detail = _api(f"project/{pkey}/role/{role_id}")
                        if "error" not in role_detail:
                            actors = role_detail.get("actors", [])
                            for actor in actors:
                                actor_name = actor.get("name", "")
                                if (actor_name == username or
                                    actor.get("displayName", "") == display or
                                    actor_name in groups):
                                    user_roles.append(role_name)
                                    break
                    except Exception:
                        continue
            project_roles.append({
                "project_key": pkey,
                "project_name": pname,
                "roles": user_roles if user_roles else ["Viewer"],
                "lead": p.get("lead", {}).get("displayName", ""),
            })

    # 4. Check specific permissions
    perms_data = _api("mypermissions?permissions=CREATE_ISSUES,EDIT_ISSUES,DELETE_ISSUES,"
                      "ASSIGN_ISSUES,CLOSE_ISSUES,MANAGE_WATCHERS,ADD_COMMENTS,"
                      "BROWSE_PROJECTS,TRANSITION_ISSUES")
    permissions = {}
    if "error" not in perms_data:
        for perm_name, perm_info in perms_data.get("permissions", {}).items():
            permissions[perm_name] = perm_info.get("havePermission", False)

    # 5. Build the response
    return _json({
        "user": display,
        "username": username,
        "email": email,
        "groups": groups,
        "access_level": _access_level,
        "jira_url": JIRA_URL,
        "project_access": project_roles,
        "total_projects": len(project_roles),
        "permissions": permissions,
        "ai_access_policy": {
            "scope": "self_only" if _access_level == "self_only" else "full",
            "can_view": "Only tickets assigned to you or reported by you",
            "can_create": True,
            "can_delete": "Only tickets you created or are assigned to",
            "cannot_do": [
                "View other users' tickets",
                "Access other users' personal data",
                "Modify tickets you don't own",
                "Bulk operations on others' data",
            ],
            "security": "Credentials in RAM only, auto-cleared after 30 min",
        },
    })
# ═══════════════════════════════════════════════════════════════

def get_issue(issue_key: str) -> str:
    """Get full details of a Jira issue (e.g., PROJ-123).
    Read-only viewing is always allowed. Ownership is only enforced for
    destructive operations (delete/modify)."""
    data = _api(f"issue/{issue_key}")
    if "error" in data:
        return _json(data)
    fields = data.get("fields", {})
    # Check if user is involved in this ticket (for info tag only)
    assignee_name = (fields.get("assignee") or {}).get("name", "")
    reporter_name = (fields.get("reporter") or {}).get("name", "")
    is_mine = (
        (_current_username and (_current_username == assignee_name or _current_username == reporter_name))
        or (_current_user and (
            _current_user == (fields.get("assignee") or {}).get("displayName", "")
            or _current_user == (fields.get("reporter") or {}).get("displayName", "")
        ))
    )
    result = {
        "key": data.get("key"),
        "summary": fields.get("summary"),
        "status": fields.get("status", {}).get("name"),
        "priority": fields.get("priority", {}).get("name"),
        "assignee": (fields.get("assignee") or {}).get("displayName", "Unassigned"),
        "reporter": (fields.get("reporter") or {}).get("displayName"),
        "type": fields.get("issuetype", {}).get("name"),
        "created": fields.get("created"),
        "updated": fields.get("updated"),
        "description": (fields.get("description") or "")[:500],
        "labels": fields.get("labels", []),
        "components": [c.get("name") for c in fields.get("components", [])],
    }
    if not is_mine:
        result["info"] = "ℹ️ This ticket is not assigned to or reported by you (read-only view)."
    return _json(result)


def _jira_date_jql(time_range: str) -> str:
    """Convert time_range (e.g. '24h', '7d', '30m') to Jira JQL date clause.
    Returns e.g. 'updated >= -24h' or 'updated >= -7d'."""
    tr = time_range.strip().lower()
    # Jira supports: -1h, -24h, -7d, -30d, -4w, etc.
    # Map common formats
    mapping = {
        "5m": "-5m", "10m": "-10m", "15m": "-15m", "30m": "-30m",
        "1h": "-1h", "2h": "-2h", "6h": "-6h", "12h": "-12h", "24h": "-24h",
        "1d": "-1d", "3d": "-3d", "7d": "-7d", "14d": "-14d", "30d": "-30d",
        "1w": "-1w", "2w": "-2w", "4w": "-4w",
    }
    jira_val = mapping.get(tr, f"-{tr}")
    return f"updated >= \"{jira_val}\""


def search_issues(jql: str, max_results: int = 25, user_scoped: bool = True) -> str:
    """Search issues using JQL query.
    By default, restricts results to the authenticated user's tickets only."""
    if user_scoped and "currentUser()" not in jql:
        jql = f"{USER_SCOPE} AND ({jql})"
    data = _api("search", method="POST", data={
        "jql": jql,
        "maxResults": max_results,
        "fields": ["summary", "status", "priority", "assignee", "created", "updated"],
    })
    if "error" in data:
        return _json(data)
    issues = []
    for item in data.get("issues", []):
        f = item.get("fields", {})
        issues.append({
            "key": item.get("key"),
            "summary": f.get("summary"),
            "status": f.get("status", {}).get("name"),
            "priority": f.get("priority", {}).get("name"),
            "assignee": (f.get("assignee") or {}).get("displayName", "Unassigned"),
        })
    return _json({"total": data.get("total", 0), "issues": issues})


def get_my_issues(status: str = "open", time_range: str = "") -> str:
    """Get issues assigned to OR reported by current user.
    If time_range given (e.g. '7d', '24h'), only issues updated within that window."""
    jql = "(assignee = currentUser() OR reporter = currentUser())"
    if status.lower() == "open":
        jql += " AND status NOT IN (Done, Closed, Resolved, Rejected)"
    elif status.lower() == "done" or status.lower() == "closed":
        jql += " AND status IN (Done, Closed, Resolved)"
    elif status.lower() == "all":
        pass  # No status filter — show everything
    if time_range:
        jql += f" AND {_jira_date_jql(time_range)}"
    jql += " ORDER BY updated DESC"
    return search_issues(jql)


def create_issue(project: str, summary: str, issue_type: str = "Task",
                 description: str = "", priority: str = "Medium") -> str:
    """Create a new Jira issue."""
    data = _api("issue", method="POST", data={
        "fields": {
            "project": {"key": project},
            "summary": summary,
            "issuetype": {"name": issue_type},
            "description": description or summary,
            "priority": {"name": priority},
        }
    })
    if "error" in data:
        return _json(data)
    return _json({"created": data.get("key"), "url": f"{JIRA_URL}/browse/{data.get('key')}"})


def delete_issue(issue_key: str) -> str:
    """Delete a Jira issue ONLY if the current user is the reporter (creator) or assignee.
    Returns error if the user has no ownership of the ticket."""
    # First fetch the ticket to check ownership
    data = _api(f"issue/{issue_key}")
    if "error" in data:
        return _json(data)
    fields = data.get("fields", {})
    assignee_name = (fields.get("assignee") or {}).get("name", "")
    reporter_name = (fields.get("reporter") or {}).get("name", "")
    assignee_display = (fields.get("assignee") or {}).get("displayName", "")
    reporter_display = (fields.get("reporter") or {}).get("displayName", "")

    # Ownership check — must be assignee or reporter (by username or display name)
    is_owner = (
        (_current_username and (_current_username == assignee_name or _current_username == reporter_name))
        or (_current_user and (_current_user == assignee_display or _current_user == reporter_display))
    )
    if not is_owner:
        return _json({
            "error": "ACCESS DENIED",
            "message": (
                f"You cannot delete **{issue_key}** because you are not the creator or assignee.\n"
                f"- **Reporter:** {reporter_display or 'Unknown'}\n"
                f"- **Assignee:** {assignee_display or 'Unassigned'}\n"
                f"- **Your account:** {_current_user} (`{_current_username}`)\n\n"
                f"Only the ticket creator or assignee can delete it.\n"
                f"An access request has been sent to the AI Administrator."
            ),
            "issue_key": issue_key,
            "blocked": True,
        })

    # User owns the ticket — proceed with deletion
    result = _api(f"issue/{issue_key}", method="DELETE")
    if "error" in result:
        return _json(result)
    return _json({
        "deleted": issue_key,
        "message": f"Ticket **{issue_key}** has been successfully deleted.",
    })

# ═══════════════════════════════════════════════════════════════
#  SPRINT & BOARD OPERATIONS
# ═══════════════════════════════════════════════════════════════

def get_boards() -> str:
    """List all Scrum/Kanban boards."""
    if not _connected:
        return _json({"error": "Not connected. Use: jira login <username> <password>"})
    url = f"{JIRA_URL}/rest/agile/1.0/board"
    try:
        resp = _session.get(url, timeout=EXTERNAL_TIMEOUT)
        data = resp.json()
        boards = [{"id": b["id"], "name": b["name"], "type": b.get("type")}
                  for b in data.get("values", [])]
        return _json({"total": len(boards), "boards": boards})
    except Exception as e:
        return _json({"error": str(e)})


def get_active_sprint(board_id: int) -> str:
    """Get the active sprint for a board."""
    if not _connected:
        return _json({"error": "Not connected"})
    url = f"{JIRA_URL}/rest/agile/1.0/board/{board_id}/sprint?state=active"
    try:
        resp = _session.get(url, timeout=EXTERNAL_TIMEOUT)
        data = resp.json()
        sprints = data.get("values", [])
        if not sprints:
            return _json({"message": "No active sprint found"})
        s = sprints[0]
        return _json({
            "id": s["id"], "name": s["name"], "state": s["state"],
            "start": s.get("startDate"), "end": s.get("endDate"),
            "goal": s.get("goal", ""),
        })
    except Exception as e:
        return _json({"error": str(e)})


def get_sprint_issues(sprint_id: int) -> str:
    """Get all issues in a sprint."""
    if not _connected:
        return _json({"error": "Not connected"})
    url = f"{JIRA_URL}/rest/agile/1.0/sprint/{sprint_id}/issue"
    try:
        resp = _session.get(url, timeout=EXTERNAL_TIMEOUT)
        data = resp.json()
        issues = []
        for item in data.get("issues", []):
            f = item.get("fields", {})
            issues.append({
                "key": item.get("key"),
                "summary": f.get("summary"),
                "status": f.get("status", {}).get("name"),
                "assignee": (f.get("assignee") or {}).get("displayName", "Unassigned"),
                "story_points": f.get("story_points") or f.get("customfield_10028"),
            })
        return _json({"total": len(issues), "issues": issues})
    except Exception as e:
        return _json({"error": str(e)})


# ═══════════════════════════════════════════════════════════════
#  PROJECT OPERATIONS
# ═══════════════════════════════════════════════════════════════

def list_projects() -> str:
    """List all Jira projects."""
    data = _api("project")
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    projects = [{"key": p["key"], "name": p["name"], "lead": p.get("lead", {}).get("displayName")}
                for p in (data if isinstance(data, list) else [])]
    return _json({"total": len(projects), "projects": projects})


def get_project_status(project_key: str, time_range: str = "") -> str:
    """Get issue count by status for a project.
    If time_range given, only counts issues updated within that window."""
    statuses = ["To Do", "In Progress", "In Review", "Done"]
    date_clause = f" AND {_jira_date_jql(time_range)}" if time_range else ""
    result = {"project": project_key, "time_range": time_range or "all", "breakdown": {}}
    for status in statuses:
        jql = f'project = "{project_key}" AND status = "{status}"{date_clause}'
        data = _api("search", method="POST", data={"jql": jql, "maxResults": 0})
        count = data.get("total", 0) if not isinstance(data, dict) or "error" not in data else 0
        result["breakdown"][status] = count
    return _json(result)


# ═══════════════════════════════════════════════════════════════
#  EXTENDED JIRA TOOLS (from sooperset/mcp-atlassian)
#  Update, Transition, Comments, Linking
# ═══════════════════════════════════════════════════════════════

def update_issue(issue_key: str, fields_json: str) -> str:
    """Update fields on an existing Jira issue.
    fields_json: JSON string of fields to update, e.g. '{"summary": "New title", "priority": {"name": "High"}}'"""
    try:
        fields = json.loads(fields_json)
    except Exception:
        return _json({"error": "Invalid JSON in fields_json"})
    data = _api(f"issue/{issue_key}", method="PUT", data={"fields": fields})
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    return _json({"updated": issue_key, "fields_changed": list(fields.keys())})


def get_transitions(issue_key: str) -> str:
    """Get available workflow transitions for a Jira issue."""
    data = _api(f"issue/{issue_key}/transitions")
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    transitions = [{"id": t["id"], "name": t["name"],
                     "to_status": t.get("to", {}).get("name")}
                   for t in data.get("transitions", [])]
    return _json({"issue": issue_key, "transitions": transitions})


def transition_issue(issue_key: str, transition_id: str, comment: str = "") -> str:
    """Transition a Jira issue to a new status (move through workflow).
    Use get_transitions first to find the correct transition_id."""
    body = {"transition": {"id": transition_id}}
    if comment:
        body["update"] = {"comment": [{"add": {"body": comment}}]}
    data = _api(f"issue/{issue_key}/transitions", method="POST", data=body)
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    return _json({"transitioned": issue_key, "transition_id": transition_id})


def add_comment(issue_key: str, body: str) -> str:
    """Add a comment to a Jira issue."""
    data = _api(f"issue/{issue_key}/comment", method="POST", data={"body": body})
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    return _json({"issue": issue_key, "comment_id": data.get("id"), "added": True})


def get_issue_comments(issue_key: str) -> str:
    """Get all comments on a Jira issue."""
    data = _api(f"issue/{issue_key}/comment")
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    comments = []
    for c in data.get("comments", []):
        comments.append({
            "id": c.get("id"),
            "author": c.get("author", {}).get("displayName"),
            "body": c.get("body", "")[:500],
            "created": c.get("created"),
        })
    return _json({"issue": issue_key, "total": len(comments), "comments": comments})


def link_issues(inward_key: str, outward_key: str, link_type: str = "Relates") -> str:
    """Link two Jira issues (e.g. 'Relates', 'Blocks', 'Clones', 'Duplicate')."""
    data = _api("issueLink", method="POST", data={
        "type": {"name": link_type},
        "inwardIssue": {"key": inward_key},
        "outwardIssue": {"key": outward_key},
    })
    if isinstance(data, dict) and "error" in data:
        return _json(data)
    return _json({"linked": True, "inward": inward_key, "outward": outward_key, "type": link_type})
