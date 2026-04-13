"""
jenkins_fetch.py — Jenkins API Client
=======================================
All Jenkins REST API calls: jobs, builds, plugins, nodes, queue,
credentials, system info, create/delete/trigger operations.

Uses Jenkins REST API with Basic Auth (user + API token).
"""

import json
import re
import time
import urllib3
import requests
import xml.etree.ElementTree as ET
from config import JENKINS_URL, JENKINS_PROXY, SSL_VERIFY, INTERNAL_TIMEOUT

# Suppress InsecureRequestWarning when SSL_VERIFY is off
if not SSL_VERIFY:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# ── Session (auth injected at login) ─────────────────────────
_session = requests.Session()
_session.verify = SSL_VERIFY
if JENKINS_PROXY:
    _session.proxies = {"http": JENKINS_PROXY, "https": JENKINS_PROXY}

_authenticated = False
_current_user = ""


def _json(obj) -> str:
    return json.dumps(obj, indent=2, default=str)


def _cutoff_ms(time_range: str) -> int:
    """Convert time_range like '24h', '7d', '30m' to epoch-ms cutoff."""
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
    tr = time_range.strip().lower()
    for suffix, mult in units.items():
        if tr.endswith(suffix):
            try:
                val = int(tr[:-len(suffix)])
                return int((time.time() - val * mult) * 1000)
            except ValueError:
                break
    # Default 24h
    return int((time.time() - 86400) * 1000)


def _api(path: str, method: str = "GET", data=None, headers=None,
         params=None, timeout: int = INTERNAL_TIMEOUT) -> dict:
    """Make an authenticated Jenkins API call."""
    if not _authenticated:
        return {"error": "Not logged in. Please provide Jenkins credentials first."}
    url = f"{JENKINS_URL}{path}"
    try:
        if method == "GET":
            resp = _session.get(url, params=params, timeout=timeout)
        elif method == "POST":
            resp = _session.post(url, data=data, headers=headers,
                                 params=params, timeout=timeout)
        else:
            return {"error": f"Unsupported method: {method}"}

        if resp.status_code == 403:
            return {"error": "Access denied — check Jenkins credentials/permissions."}
        if resp.status_code == 404:
            return {"error": f"Not found: {path}"}
        if resp.status_code >= 400:
            return {"error": f"Jenkins returned {resp.status_code}: {resp.text[:200]}"}

        # Some endpoints return empty (e.g. trigger build)
        if not resp.text.strip():
            return {"status": "ok", "code": resp.status_code}

        # Try JSON first, fall back to text
        try:
            return resp.json()
        except Exception:
            return {"raw": resp.text[:2000]}
    except requests.exceptions.Timeout:
        return {"error": f"Jenkins request timed out after {timeout}s"}
    except requests.exceptions.ConnectionError:
        return {"error": f"Cannot connect to Jenkins at {JENKINS_URL}"}
    except Exception as e:
        return {"error": str(e)[:200]}


def login(username: str, token: str) -> str:
    """Authenticate with Jenkins using username + API token."""
    global _authenticated, _current_user
    _session.auth = (username, token)
    try:
        resp = _session.get(f"{JENKINS_URL}/me/api/json", timeout=INTERNAL_TIMEOUT)
        if resp.status_code == 200:
            user_data = resp.json()
            _authenticated = True
            _current_user = user_data.get("fullName", username)
            return _json({
                "status": "authenticated",
                "user": _current_user,
                "id": user_data.get("id", username),
            })
        else:
            _authenticated = False
            return _json({"error": f"Login failed (HTTP {resp.status_code}). Check username and API token."})
    except Exception as e:
        _authenticated = False
        return _json({"error": f"Login failed: {str(e)[:150]}"})


def is_authenticated() -> bool:
    return _authenticated


def get_current_user() -> str:
    return _current_user


def get_my_permissions() -> str:
    """Get current user's permissions and accessible jobs in Jenkins."""
    if not _authenticated:
        return _json({"error": "Not logged in."})

    # Get user info from /me/api/json
    user_info = _api("/me/api/json")
    if "error" in user_info:
        return _json(user_info)

    # Get all jobs and check which ones this user can access
    all_jobs = _api("/api/json")
    accessible_jobs = []
    for j in all_jobs.get("jobs", []):
        color = j.get("color", "")
        status = ("SUCCESS" if "blue" in color else "FAILED" if "red" in color
                  else "UNSTABLE" if "yellow" in color else "DISABLED" if "disabled" in color
                  else "BUILDING" if "anime" in color else color.upper() or "UNKNOWN")
        accessible_jobs.append({"name": j.get("name", ""), "status": status})

    # Check specific permissions by probing API endpoints
    perms = {
        "view_jobs": True,  # If we got here, we can view
        "trigger_builds": False,
        "create_jobs": False,
        "delete_jobs": False,
        "manage_plugins": False,
        "manage_nodes": False,
        "view_credentials": False,
    }

    # Test trigger permission (crumb fetch implies access)
    crumb = _get_crumb()
    if crumb:
        perms["trigger_builds"] = True
        perms["create_jobs"] = True
        perms["delete_jobs"] = True

    # Test plugin access
    plugin_resp = _api("/pluginManager/api/json")
    if "error" not in plugin_resp:
        perms["manage_plugins"] = True

    # Test node access
    node_resp = _api("/computer/api/json")
    if "error" not in node_resp:
        perms["manage_nodes"] = True

    # Test credential access
    cred_resp = _api("/credentials/store/system/domain/_/api/json")
    if "error" not in cred_resp:
        perms["view_credentials"] = True

    return _json({
        "user": user_info.get("fullName", _current_user),
        "id": user_info.get("id", ""),
        "description": user_info.get("description", ""),
        "jenkins_url": JENKINS_URL,
        "permissions": perms,
        "accessible_jobs": accessible_jobs,
        "total_jobs": len(accessible_jobs),
        "ai_access_policy": {
            "scope": "authenticated_user_only",
            "can_view": "Only jobs your Jenkins account has access to",
            "can_trigger": perms.get("trigger_builds", False),
            "can_create": perms.get("create_jobs", False),
            "can_delete": perms.get("delete_jobs", False),
            "cannot_do": [
                "View jobs outside your Jenkins permissions",
                "Access other users' credentials or tokens",
                "Modify system configuration without admin role",
                "Access build secrets or environment variables",
            ],
            "security": "API token in RAM only, auto-cleared after session ends",
            "audit": "All sensitive actions (trigger, create, delete) are logged and emailed to AI Admin",
        },
    })


# ══════════════════════════════════════════════════════════════
# SYSTEM INFO
# ══════════════════════════════════════════════════════════════

def get_server_info() -> str:
    """Get Jenkins server version and basic info."""
    result = _api("/api/json")
    if "error" in result:
        return _json(result)
    return _json({
        "url": result.get("primaryView", {}).get("url", JENKINS_URL),
        "mode": result.get("mode", ""),
        "description": result.get("description", ""),
        "numExecutors": result.get("numExecutors", 0),
        "views": [v.get("name") for v in result.get("views", [])],
        "jobs_count": len(result.get("jobs", [])),
    })


def get_system_health() -> str:
    """Get overall Jenkins health — queue, executors, nodes."""
    info = _api("/api/json")
    queue = _api("/queue/api/json")
    nodes = _api("/computer/api/json")

    health = {
        "jobs_total": len(info.get("jobs", [])),
        "queue_size": len(queue.get("items", [])) if "items" in queue else 0,
    }

    if "computer" in nodes:
        computers = nodes["computer"]
        health["nodes_total"] = len(computers)
        health["nodes_online"] = sum(1 for n in computers if not n.get("offline", True))
        health["nodes_offline"] = sum(1 for n in computers if n.get("offline", True))
        health["executors_busy"] = sum(
            sum(1 for e in n.get("executors", []) if e.get("currentExecutable"))
            for n in computers
        )
        health["executors_idle"] = sum(
            sum(1 for e in n.get("executors", []) if not e.get("currentExecutable"))
            for n in computers
        )
    return _json(health)


# ══════════════════════════════════════════════════════════════
# JOBS
# ══════════════════════════════════════════════════════════════

def list_jobs(folder: str = "") -> str:
    """List all jobs (optionally in a folder)."""
    path = f"/job/{folder}/api/json" if folder else "/api/json"
    result = _api(path)
    if "error" in result:
        return _json(result)
    jobs = []
    for j in result.get("jobs", []):
        job = {
            "name": j.get("name", ""),
            "url": j.get("url", ""),
            "color": j.get("color", ""),  # blue=success, red=fail, yellow=unstable
        }
        # Map color to status
        color = j.get("color", "")
        if "blue" in color:
            job["status"] = "SUCCESS"
        elif "red" in color:
            job["status"] = "FAILED"
        elif "yellow" in color:
            job["status"] = "UNSTABLE"
        elif "disabled" in color:
            job["status"] = "DISABLED"
        elif "anime" in color:
            job["status"] = "BUILDING"
        elif "notbuilt" in color:
            job["status"] = "NEVER_BUILT"
        else:
            job["status"] = color.upper() if color else "UNKNOWN"

        jobs.append(job)
    return _json({"jobs": jobs, "total": len(jobs)})


def get_job_info(job_name: str) -> str:
    """Get detailed info about a specific job."""
    path = _job_path(job_name)
    result = _api(f"{path}/api/json")
    if "error" in result:
        return _json(result)

    builds = result.get("builds", [])[:10]  # last 10 builds
    health = result.get("healthReport", [])

    return _json({
        "name": result.get("name", job_name),
        "fullName": result.get("fullDisplayName", job_name),
        "description": result.get("description", ""),
        "buildable": result.get("buildable", False),
        "color": result.get("color", ""),
        "url": result.get("url", ""),
        "lastBuild": result.get("lastBuild", {}).get("number"),
        "lastSuccessfulBuild": result.get("lastSuccessfulBuild", {}).get("number"),
        "lastFailedBuild": result.get("lastFailedBuild", {}).get("number"),
        "lastStableBuild": result.get("lastStableBuild", {}).get("number"),
        "healthReport": [{"score": h.get("score"), "description": h.get("description")} for h in health],
        "recent_builds": [{"number": b.get("number"), "url": b.get("url")} for b in builds],
        "inQueue": result.get("inQueue", False),
    })


def get_job_builds(job_name: str, count: int = 10, time_range: str = "") -> str:
    """Get the last N builds of a job with status and duration.
    If time_range is given (e.g. '24h', '7d'), only returns builds within that window."""
    path = _job_path(job_name)
    # Fetch extra builds so we can filter by time and still return enough
    fetch_count = count * 5 if time_range else count
    result = _api(f"{path}/api/json?tree=builds[number,result,timestamp,duration,displayName,building]{{0,{fetch_count}}}")
    if "error" in result:
        return _json(result)

    cutoff = _cutoff_ms(time_range) if time_range else 0
    builds = []
    for b in result.get("builds", []):
        ts = b.get("timestamp", 0) or 0
        if cutoff and ts < cutoff:
            continue
        duration_ms = b.get("duration", 0)
        builds.append({
            "number": b.get("number"),
            "result": b.get("result", "BUILDING" if b.get("building") else "UNKNOWN"),
            "duration": f"{duration_ms // 1000}s" if duration_ms else "N/A",
            "timestamp": ts,
            "displayName": b.get("displayName", ""),
        })
        if len(builds) >= count:
            break
    return _json({"job": job_name, "time_range": time_range or "all",
                   "builds": builds, "total": len(builds)})


def get_build_info(job_name: str, build_number: int) -> str:
    """Get detailed info about a specific build."""
    path = _job_path(job_name)
    result = _api(f"{path}/{build_number}/api/json")
    if "error" in result:
        return _json(result)

    return _json({
        "job": job_name,
        "number": result.get("number"),
        "result": result.get("result", "BUILDING" if result.get("building") else "UNKNOWN"),
        "duration": f"{result.get('duration', 0) // 1000}s",
        "estimatedDuration": f"{result.get('estimatedDuration', 0) // 1000}s",
        "timestamp": result.get("timestamp"),
        "displayName": result.get("displayName", ""),
        "description": result.get("description", ""),
        "building": result.get("building", False),
        "url": result.get("url", ""),
        "builtOn": result.get("builtOn", ""),
        "causes": [
            c.get("shortDescription", "")
            for a in result.get("actions", [])
            for c in a.get("causes", [])
        ],
        "artifacts": [a.get("fileName") for a in result.get("artifacts", [])],
    })


def get_build_console(job_name: str, build_number: int, tail: int = 100) -> str:
    """Get console output of a build (last N lines)."""
    path = _job_path(job_name)
    result = _api(f"{path}/{build_number}/consoleText")
    if "error" in result:
        return _json(result)

    text = result.get("raw", "")
    lines = text.strip().split("\n")
    if len(lines) > tail:
        lines = lines[-tail:]
        text = f"... (showing last {tail} lines) ...\n" + "\n".join(lines)
    else:
        text = "\n".join(lines)

    return _json({"job": job_name, "build": build_number, "console": text, "lines": len(lines)})


def get_failed_builds(job_name: str, count: int = 10, time_range: str = "") -> str:
    """Get recent failed builds for a job. If time_range given, only within that window."""
    path = _job_path(job_name)
    fetch_count = count * 5 if time_range else count * 3
    result = _api(f"{path}/api/json?tree=builds[number,result,timestamp,duration]{{0,{fetch_count}}}")
    if "error" in result:
        return _json(result)

    cutoff = _cutoff_ms(time_range) if time_range else 0
    failed = []
    for b in result.get("builds", []):
        ts = b.get("timestamp", 0) or 0
        if cutoff and ts < cutoff:
            continue
        if b.get("result") in ("FAILURE", "UNSTABLE", "ABORTED"):
            failed.append({
                "number": b.get("number"),
                "result": b.get("result"),
                "duration": f"{b.get('duration', 0) // 1000}s",
                "timestamp": ts,
            })
            if len(failed) >= count:
                break

    return _json({"job": job_name, "time_range": time_range or "all",
                   "failed_builds": failed, "total": len(failed)})


def get_successful_builds(job_name: str, count: int = 5, time_range: str = "") -> str:
    """Get recent successful builds for a job. If time_range given, only within that window."""
    path = _job_path(job_name)
    fetch_count = count * 5 if time_range else count * 3
    result = _api(f"{path}/api/json?tree=builds[number,result,timestamp,duration]{{0,{fetch_count}}}")
    if "error" in result:
        return _json(result)

    cutoff = _cutoff_ms(time_range) if time_range else 0
    success = []
    for b in result.get("builds", []):
        ts = b.get("timestamp", 0) or 0
        if cutoff and ts < cutoff:
            continue
        if b.get("result") == "SUCCESS":
            success.append({
                "number": b.get("number"),
                "result": "SUCCESS",
                "duration": f"{b.get('duration', 0) // 1000}s",
                "timestamp": ts,
            })
            if len(success) >= count:
                break

    return _json({"job": job_name, "time_range": time_range or "all",
                   "successful_builds": success, "total": len(success)})


# ══════════════════════════════════════════════════════════════
# TRIGGER / CREATE / DELETE JOBS
# ══════════════════════════════════════════════════════════════

def trigger_build(job_name: str, parameters: dict = None) -> str:
    """Trigger a build for a job (with optional parameters)."""
    path = _job_path(job_name)
    crumb = _get_crumb()
    headers = {}
    if crumb:
        headers[crumb["crumbRequestField"]] = crumb["crumb"]

    if parameters:
        endpoint = f"{path}/buildWithParameters"
        result = _api(endpoint, method="POST", params=parameters, headers=headers)
    else:
        endpoint = f"{path}/build"
        result = _api(endpoint, method="POST", headers=headers)

    if "error" in result:
        return _json(result)
    return _json({"status": "triggered", "job": job_name, "message": f"Build triggered for {job_name}"})


def create_job(job_name: str, job_type: str = "freestyle") -> str:
    """Create a new Jenkins job (freestyle or pipeline)."""
    crumb = _get_crumb()
    headers = {"Content-Type": "application/xml"}
    if crumb:
        headers[crumb["crumbRequestField"]] = crumb["crumb"]

    if job_type == "pipeline":
        config_xml = _pipeline_template(job_name)
    else:
        config_xml = _freestyle_template(job_name)

    result = _api(
        f"/createItem?name={requests.utils.quote(job_name)}",
        method="POST", data=config_xml, headers=headers
    )
    if "error" in result:
        return _json(result)
    return _json({"status": "created", "job": job_name, "type": job_type,
                   "url": f"{JENKINS_URL}/job/{job_name}/"})


def delete_job(job_name: str) -> str:
    """Delete a Jenkins job."""
    path = _job_path(job_name)
    crumb = _get_crumb()
    headers = {}
    if crumb:
        headers[crumb["crumbRequestField"]] = crumb["crumb"]

    result = _api(f"{path}/doDelete", method="POST", headers=headers)
    if "error" in result:
        return _json(result)
    return _json({"status": "deleted", "job": job_name})


def disable_job(job_name: str) -> str:
    """Disable a Jenkins job."""
    path = _job_path(job_name)
    crumb = _get_crumb()
    headers = {}
    if crumb:
        headers[crumb["crumbRequestField"]] = crumb["crumb"]
    result = _api(f"{path}/disable", method="POST", headers=headers)
    if "error" in result:
        return _json(result)
    return _json({"status": "disabled", "job": job_name})


def enable_job(job_name: str) -> str:
    """Enable a Jenkins job."""
    path = _job_path(job_name)
    crumb = _get_crumb()
    headers = {}
    if crumb:
        headers[crumb["crumbRequestField"]] = crumb["crumb"]
    result = _api(f"{path}/enable", method="POST", headers=headers)
    if "error" in result:
        return _json(result)
    return _json({"status": "enabled", "job": job_name})


# ══════════════════════════════════════════════════════════════
# PLUGINS
# ══════════════════════════════════════════════════════════════

def list_plugins(filter_text: str = "") -> str:
    """List installed Jenkins plugins."""
    result = _api("/pluginManager/api/json?depth=1")
    if "error" in result:
        return _json(result)

    plugins = []
    for p in result.get("plugins", []):
        name = p.get("shortName", "")
        display = p.get("longName", name)
        if filter_text and filter_text.lower() not in name.lower() and filter_text.lower() not in display.lower():
            continue
        plugins.append({
            "name": name,
            "displayName": display,
            "version": p.get("version", ""),
            "enabled": p.get("enabled", False),
            "active": p.get("active", False),
            "hasUpdate": p.get("hasUpdate", False),
        })

    plugins.sort(key=lambda x: x["displayName"])
    return _json({"plugins": plugins, "total": len(plugins)})


def install_plugin(plugin_name: str) -> str:
    """Install a Jenkins plugin by short name."""
    crumb = _get_crumb()
    headers = {"Content-Type": "application/xml"}
    if crumb:
        headers[crumb["crumbRequestField"]] = crumb["crumb"]

    xml_data = f'<jenkins><install plugin="{plugin_name}@latest" /></jenkins>'
    result = _api("/pluginManager/installNecessaryPlugins", method="POST",
                  data=xml_data, headers=headers)
    if "error" in result:
        return _json(result)
    return _json({"status": "installing", "plugin": plugin_name,
                   "message": f"Plugin '{plugin_name}' installation started. Jenkins may need a restart."})


def get_available_plugins(query: str = "") -> str:
    """Search available plugins in Jenkins Update Center."""
    result = _api("/pluginManager/api/json?depth=1")
    if "error" in result:
        # Try the update center
        pass
    # This is limited — Jenkins doesn't have a great search API
    # Return installed + note about update center
    return _json({
        "note": f"Search '{query}' in Jenkins → Manage Jenkins → Plugins → Available for full list.",
        "tip": f"To install: say 'install plugin {query}'"
    })


# ══════════════════════════════════════════════════════════════
# NODES / AGENTS
# ══════════════════════════════════════════════════════════════

def list_nodes() -> str:
    """List all Jenkins nodes/agents."""
    result = _api("/computer/api/json?depth=1")
    if "error" in result:
        return _json(result)

    nodes = []
    for n in result.get("computer", []):
        executors = n.get("executors", [])
        busy = sum(1 for e in executors if e.get("currentExecutable"))
        nodes.append({
            "name": n.get("displayName", ""),
            "offline": n.get("offline", True),
            "temporarilyOffline": n.get("temporarilyOffline", False),
            "executors": len(executors),
            "busy": busy,
            "idle": len(executors) - busy,
            "offlineCause": (n.get("offlineCauseReason") or "")[:100],
        })
    return _json({"nodes": nodes, "total": len(nodes)})


# ══════════════════════════════════════════════════════════════
# QUEUE
# ══════════════════════════════════════════════════════════════

def get_queue() -> str:
    """Get the current build queue."""
    result = _api("/queue/api/json")
    if "error" in result:
        return _json(result)

    items = []
    for item in result.get("items", []):
        items.append({
            "id": item.get("id"),
            "task": item.get("task", {}).get("name", ""),
            "why": item.get("why", ""),
            "stuck": item.get("stuck", False),
            "blocked": item.get("blocked", False),
            "buildable": item.get("buildable", False),
            "inQueueSince": item.get("inQueueSince"),
        })
    return _json({"queue": items, "total": len(items)})


# ══════════════════════════════════════════════════════════════
# CREDENTIALS
# ══════════════════════════════════════════════════════════════

def list_credentials(store: str = "system") -> str:
    """List Jenkins credentials (IDs only — secrets are never shown)."""
    result = _api(f"/credentials/store/{store}/domain/_/api/json?depth=1")
    if "error" in result:
        return _json(result)

    creds = []
    for c in result.get("credentials", []):
        creds.append({
            "id": c.get("id", ""),
            "displayName": c.get("displayName", ""),
            "typeName": c.get("typeName", ""),
            "description": c.get("description", ""),
        })
    return _json({"credentials": creds, "total": len(creds)})


# ══════════════════════════════════════════════════════════════
# VIEWS
# ══════════════════════════════════════════════════════════════

def list_views() -> str:
    """List all Jenkins views."""
    result = _api("/api/json")
    if "error" in result:
        return _json(result)

    views = []
    for v in result.get("views", []):
        views.append({
            "name": v.get("name", ""),
            "url": v.get("url", ""),
        })
    return _json({"views": views, "total": len(views)})


# ══════════════════════════════════════════════════════════════
# SEARCH ACROSS JOBS
# ══════════════════════════════════════════════════════════════

def search_jobs(query: str) -> str:
    """Search jobs by name pattern."""
    result = _api("/api/json")
    if "error" in result:
        return _json(result)

    matched = []
    q = query.lower()
    for j in result.get("jobs", []):
        name = j.get("name", "")
        if q in name.lower():
            color = j.get("color", "")
            status = "SUCCESS" if "blue" in color else "FAILED" if "red" in color else color.upper()
            matched.append({"name": name, "status": status, "url": j.get("url", "")})

    return _json({"query": query, "results": matched, "total": len(matched)})


def get_all_failed_jobs() -> str:
    """Get all jobs currently in FAILED state."""
    result = _api("/api/json")
    if "error" in result:
        return _json(result)

    failed = []
    for j in result.get("jobs", []):
        color = j.get("color", "")
        if "red" in color:
            failed.append({"name": j.get("name", ""), "url": j.get("url", "")})

    return _json({"failed_jobs": failed, "total": len(failed)})


def get_all_building_jobs() -> str:
    """Get all jobs currently building."""
    result = _api("/api/json")
    if "error" in result:
        return _json(result)

    building = []
    for j in result.get("jobs", []):
        color = j.get("color", "")
        if "anime" in color:
            building.append({"name": j.get("name", ""), "url": j.get("url", "")})

    return _json({"building_jobs": building, "total": len(building)})


# ═══════════════════════════════════════════════════════════════
#  EXTENDED JENKINS TOOLS (from avisangle/jenkins-mcp-server)
#  Pipeline status, Artifacts, Folder info
# ═══════════════════════════════════════════════════════════════

def get_pipeline_status(job_name: str) -> str:
    """Get detailed pipeline stage/step status for the last build of a pipeline job."""
    path = _job_path(job_name)
    # Get last build number first
    job = _api(f"{path}/api/json")
    if "error" in job:
        return _json(job)
    last_build = job.get("lastBuild", {})
    if not last_build:
        return _json({"error": "No builds found", "job": job_name})
    build_num = last_build.get("number")
    # Workflow API for pipeline stages
    wf = _api(f"{path}/{build_num}/wfapi/describe")
    if "error" in wf:
        return _json({"job": job_name, "build": build_num, "note": "Pipeline API unavailable, may not be a pipeline job", "error": wf["error"]})
    stages = []
    for s in wf.get("stages", []):
        stages.append({
            "name": s.get("name"),
            "status": s.get("status"),
            "duration_ms": s.get("durationMillis", 0),
        })
    return _json({
        "job": job_name, "build": build_num,
        "status": wf.get("status"), "duration_ms": wf.get("durationMillis", 0),
        "stages": stages,
    })


def list_build_artifacts(job_name: str, build_number: int = 0) -> str:
    """List artifacts for a specific build (default: last build)."""
    path = _job_path(job_name)
    if build_number == 0:
        job = _api(f"{path}/api/json")
        if "error" in job:
            return _json(job)
        last = job.get("lastBuild", {})
        if not last:
            return _json({"error": "No builds found"})
        build_number = last.get("number")
    build = _api(f"{path}/{build_number}/api/json")
    if "error" in build:
        return _json(build)
    artifacts = []
    for a in build.get("artifacts", []):
        artifacts.append({
            "filename": a.get("fileName"),
            "path": a.get("relativePath"),
            "url": f"{JENKINS_URL}{path}/{build_number}/artifact/{a.get('relativePath', '')}",
        })
    return _json({"job": job_name, "build": build_number, "artifacts": artifacts, "total": len(artifacts)})


def get_folder_info(folder_name: str) -> str:
    """Get info about a Jenkins folder — its jobs, views, and description."""
    path = _job_path(folder_name)
    result = _api(f"{path}/api/json")
    if "error" in result:
        return _json(result)
    jobs = [{"name": j.get("name"), "color": j.get("color"), "url": j.get("url")}
            for j in result.get("jobs", [])]
    return _json({
        "folder": folder_name,
        "description": result.get("description", ""),
        "jobs": jobs,
        "total_jobs": len(jobs),
    })


# ══════════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════════

def _job_path(job_name: str) -> str:
    """Convert job name to URL path (handles folders like 'folder/job')."""
    parts = job_name.strip("/").split("/")
    return "/job/" + "/job/".join(parts)


def _get_crumb() -> dict:
    """Get Jenkins CSRF crumb for POST requests."""
    try:
        resp = _session.get(f"{JENKINS_URL}/crumbIssuer/api/json", timeout=INTERNAL_TIMEOUT)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return {}


def _freestyle_template(name: str) -> str:
    """Minimal freestyle job XML config."""
    return f"""<?xml version='1.1' encoding='UTF-8'?>
<project>
  <description>Created by Jenkins AI — {name}</description>
  <keepDependencies>false</keepDependencies>
  <properties/>
  <scm class="hudson.scm.NullSCM"/>
  <canRoam>true</canRoam>
  <disabled>false</disabled>
  <blockBuildWhenDownstreamBuilding>false</blockBuildWhenDownstreamBuilding>
  <blockBuildWhenUpstreamBuilding>false</blockBuildWhenUpstreamBuilding>
  <triggers/>
  <concurrentBuild>false</concurrentBuild>
  <builders>
    <hudson.tasks.Shell>
      <command>echo "Hello from {name}"</command>
    </hudson.tasks.Shell>
  </builders>
  <publishers/>
  <buildWrappers/>
</project>"""


def _pipeline_template(name: str) -> str:
    """Minimal pipeline job XML config."""
    return f"""<?xml version='1.1' encoding='UTF-8'?>
<flow-definition plugin="workflow-job">
  <description>Created by Jenkins AI — {name}</description>
  <keepDependencies>false</keepDependencies>
  <properties/>
  <definition class="org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition" plugin="workflow-cps">
    <script>
pipeline {{
    agent any
    stages {{
        stage('Hello') {{
            steps {{
                echo 'Hello from {name}'
            }}
        }}
    }}
}}
    </script>
    <sandbox>true</sandbox>
  </definition>
  <triggers/>
  <disabled>false</disabled>
</flow-definition>"""
