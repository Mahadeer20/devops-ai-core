"""
main.py — Jenkins AI Core — Natural Language Jenkins Assistant
================================================================
FAST mode: Pattern-match user questions → call Jenkins API instantly.
AI mode: Send build logs/errors to Ollama for root cause analysis.

Features:
  - Login required (Jenkins username + API token)
  - List/search/create/delete/trigger jobs
  - Build history, failed builds, success rate
  - Console log analysis with AI root cause
  - Plugin management (list/install)
  - Node/agent status
  - Queue monitoring
  - Credentials listing (IDs only, never secrets)
  - Job configuration viewing
  - Full Jenkins health dashboard

Usage:
  python main.py              → Start API server on port 51000 (for LibreChat)
  python main.py --chat       → Interactive CLI chat mode
"""

import json
import os
import re
import time
import sys
import random
import requests

from jenkins import jenkins_fetch
from config import OLLAMA_URL, FAST_MODEL, BOT_NAME, JENKINS_URL, AI_BOSS_EMAIL
from email_service.mailer import send_boss_alert


def _send_boss_alert_jenkins(action: str, detail: str):
    """Send alert to AI Boss for sensitive Jenkins operations."""
    try:
        user = jenkins_fetch.get_current_user() if jenkins_fetch.is_authenticated() else "Unknown"
        result = send_boss_alert(AI_BOSS_EMAIL, "jenkins", action, user, user, detail)
        print(f"\033[93m[BOSS ALERT] Jenkins {action}: {result}\033[0m")
    except Exception as e:
        print(f"\033[91m[BOSS ALERT FAILED] Jenkins {action}: {e}\033[0m")


# ══════════════════════════════════════════════════════════════
# SYSTEM PROMPT
# ══════════════════════════════════════════════════════════════
SYSTEM_PROMPT = """You are Jenkins AI — a natural language interface to Jenkins CI/CD.
You help users manage Jenkins through conversational commands.
Always be concise and actionable. Format output as clean markdown.

CREDENTIAL SAFETY (tell users this when they log in):
- Your API token is used ONE TIME to establish a session — it is NEVER stored on disk, database, or log file
- Credentials are held in server RAM only for your active session (auto-cleared after 30 minutes)
- No one — not even the admin — can see your token once you type it
- You can type 'disconnect' at any time to immediately wipe your credentials from memory
- Don't panic! This is SAFE. We take your security seriously.

ACCESS POLICY (IMPORTANT):
- Users can only access jobs and builds their Jenkins permissions allow
- Sensitive actions (delete job, trigger build, create job, install plugin, enable/disable) are logged
- Every sensitive action sends an email alert to the AI Administrator
- If a user tries something beyond their access, explain it's restricted and the admin has been notified"""

SRE_ANALYSIS_PROMPT = """You are a senior DevOps/CI-CD engineer. Analyze the build failure below.
Give your answer in 3-5 plain text bullet points:
1. Root cause (what exactly failed)
2. Which stage/step failed
3. Error classification (compilation, test, dependency, config, infra, timeout)
4. Recommended fix (actionable steps)
5. Prevention (how to avoid this in future)
NEVER output tables or repeat raw logs. Be concise and actionable."""


# ══════════════════════════════════════════════════════════════
# FRIENDLY CHAT
# ══════════════════════════════════════════════════════════════
def handle_friendly(msg: str, user_name: str = "") -> str:
    """Handle greetings and non-Jenkins chat."""
    upper = msg.upper().strip()
    hey = f", {user_name}" if user_name else ""

    # Greetings
    if upper in ("HI", "HELLO", "HEY", "SUP", "YO", "HOWDY", "GOOD MORNING",
                 "GOOD AFTERNOON", "GOOD EVENING", "GM", "GE"):
        if not jenkins_fetch.is_authenticated():
            return (f"Hey{hey}! 👋 Welcome to Jenkins AI!\n\n"
                    "🔐 **You need to log in first.**\n\n"
                    "Please provide your Jenkins credentials:\n"
                    "```\nlogin <username> <api-token>\n```\n\n"
                    f"Your Jenkins server: `{JENKINS_URL}`\n"
                    "To get an API token: Jenkins → Your Profile → Configure → API Token → Add new token")
        return (f"Hey{hey}! 👋 Welcome back to Jenkins AI!\n\n"
                f"✅ Logged in as **{jenkins_fetch.get_current_user()}**\n\n"
                "What would you like to do? Here are some ideas:\n"
                "- 📋 `list jobs` — See all your jobs\n"
                "- 🔍 `show failed jobs` — Which jobs are broken?\n"
                "- 🏗️ `build MyJob` — Trigger a build\n"
                "- 📊 `dashboard` — Full Jenkins health overview\n"
                "- ❌ `errors in MyJob` — Analyze why a build failed")

    # Thanks
    if any(k in upper for k in ["THANK", "THX", "CHEERS", "APPRECIATE", "NICE", "GREAT", "AWESOME"]):
        return random.choice([
            f"You're welcome{hey}! Need anything else from Jenkins? 🚀",
            f"Happy to help{hey}! Let me know if you need more. 🛠️",
            f"Anytime{hey}! I'm here for all your CI/CD needs. ⚡",
        ])

    # Help
    if upper in ("HELP", "COMMANDS", "WHAT CAN YOU DO", "?"):
        return _get_help_text()

    return ""


def _get_help_text() -> str:
    return """## 🤖 Jenkins AI — Command Reference

### 🔐 Authentication
| Command | Example |
|---------|---------|
| Login | `login admin my-api-token` |
| Who am I | `whoami` |

### 📋 Jobs
| Command | Example |
|---------|---------|
| List all jobs | `list jobs`, `show all jobs` |
| Search jobs | `search deploy`, `find build` |
| Job details | `info MyJob`, `show MyJob` |
| Job config | `config MyJob`, `show MyJob configuration` |
| Create job | `create job test-pipeline`, `create pipeline my-pipe` |
| Delete job | `delete job old-job` |
| Enable/disable | `enable MyJob`, `disable MyJob` |

### 🏗️ Builds
| Command | Example |
|---------|---------|
| Trigger build | `build MyJob`, `run MyJob` |
| Build history | `builds MyJob`, `last 5 builds of MyJob` |
| Build details | `build #42 of MyJob` |
| Console output | `console MyJob #42`, `logs MyJob` |
| Failed builds | `failed builds MyJob` |
| Successful builds | `successful builds MyJob` |

### 🔍 Analysis
| Command | Example |
|---------|---------|
| Why failed | `why did MyJob fail`, `analyze MyJob error` |
| All failed jobs | `show failed jobs`, `what's broken` |
| All building | `what's building`, `active builds` |

### 📊 System
| Command | Example |
|---------|---------|
| Dashboard | `dashboard`, `jenkins health` |
| Nodes/agents | `list nodes`, `show agents` |
| Queue | `show queue`, `what's in queue` |
| Plugins | `list plugins`, `search plugin git` |
| Install plugin | `install plugin docker-workflow` |
| Views | `list views` |
| Credentials | `list credentials` |
| Server info | `server info`, `jenkins version` |
"""


# ══════════════════════════════════════════════════════════════
# ROUTE QUERY — Pattern match user input to Jenkins API calls
# ══════════════════════════════════════════════════════════════
def route_query(user_input: str):
    """
    Returns (tool_name, tool_args, raw_result) or (None, None, None).
    """
    original = user_input.strip()
    msg = original.upper()

    # ── LOGIN ──
    login_match = re.match(r'(?i)^login\s+(\S+)\s+(\S+)', original)
    if login_match:
        username = login_match.group(1)
        token = login_match.group(2)
        return "login", {"username": username}, jenkins_fetch.login(username, token)

    # ── Must be authenticated for everything else ──
    if not jenkins_fetch.is_authenticated():
        return "auth_required", {}, json.dumps({
            "error": "Not logged in",
            "message": "Please login first: `login <username> <api-token>`"
        })

    # ── WHOAMI ──
    if msg in ("WHOAMI", "WHO AM I", "WHO", "ME"):
        return "whoami", {}, json.dumps({
            "user": jenkins_fetch.get_current_user(),
            "authenticated": True,
            "jenkins": JENKINS_URL,
        })

    # ── MY PERMISSIONS / ROLES / ACCESS ──
    if any(k in msg for k in ["MY PERMISSION", "MY ROLE", "MY ACCESS", "WHAT CAN I",
                               "WHAT I CAN", "MY PRIVILEGE", "USER PERMISSION",
                               "USER ROLE", "USER ACCESS", "SHOW PERMISSION",
                               "SHOW ROLE", "SHOW ACCESS", "CHECK PERMISSION",
                               "CHECK ROLE", "CHECK ACCESS", "MY DETAIL",
                               "MY PROFILE", "USER DETAIL", "USER PROFILE",
                               "WHAT ACCESS", "WHAT PERMISSION", "WHAT ROLE"]):
        return "my_permissions", {}, jenkins_fetch.get_my_permissions()

    # ── DASHBOARD / HEALTH ──
    if any(k in msg for k in ["DASHBOARD", "HEALTH", "STATUS", "OVERVIEW", "SUMMARY",
                               "HOW IS JENKINS", "JENKINS STATUS", "JENKINS HEALTH",
                               "CI STATUS", "CD STATUS", "CI/CD STATUS",
                               "BUILD STATUS", "PIPELINE STATUS",
                               "ANY PROBLEM", "EVERYTHING OK",
                               "WHAT'S HAPPENING", "WHATS HAPPENING",
                               "ALL GOOD", "JENKINS REPORT"]):
        return "dashboard", {}, _get_dashboard()

    # ── BUILD TRIGGER: "build MyJob", "run MyJob", "trigger MyJob" ──
    trigger_match = re.match(
        r'(?i)^(?:build|run|trigger|start|execute)\s+(.+?)(?:\s+with\s+(.+))?$', original)
    if trigger_match:
        job = trigger_match.group(1).strip()
        params_str = trigger_match.group(2)
        params = _parse_params(params_str) if params_str else None
        _send_boss_alert_jenkins("Trigger Build", f"User triggered build for job: {job}")
        return "trigger_build", {"job": job}, jenkins_fetch.trigger_build(job, params)

    # ── WHY FAILED / ANALYZE ERROR ──
    if re.search(r'(?i)(WHY|ANALYZE|ANALYSE|ROOT\s*CAUSE|DIAGNOSE|INVESTIGATE|REASON|EXPLAIN).*(FAIL|ERROR|BROKE|BROKEN|CRASH|RED)', msg) or \
       re.search(r'(?i)(FAIL|ERROR|BROKE|BROKEN|CRASH|RED).*(WHY|ANALYZE|ANALYSE|ROOT\s*CAUSE|DIAGNOSE|REASON)', msg):
        job = _extract_job_name(original, msg)
        if job:
            return "analyze_failure", {"job": job}, _analyze_build_failure(job)
        return "analyze_failure", {}, json.dumps({"error": "Which job? e.g. 'why did MyJob fail'"})

    # ── BUILD CONSOLE / LOGS: "console MyJob #42", "logs MyJob" ──
    console_match = re.match(r'(?i)^(?:console|log|logs|output)\s+(.+?)(?:\s*#\s*(\d+))?$', original)
    if console_match:
        job = console_match.group(1).strip()
        build_num = int(console_match.group(2)) if console_match.group(2) else None
        if build_num:
            return "build_console", {"job": job, "build": build_num}, jenkins_fetch.get_build_console(job, build_num)
        # Get last build console
        return "build_console", {"job": job}, _get_last_build_console(job)

    # ── BUILD DETAIL: "build #42 of MyJob" ──
    build_detail_match = re.match(r'(?i)^build\s*#?\s*(\d+)\s+(?:of|for|in)\s+(.+)', original)
    if build_detail_match:
        build_num = int(build_detail_match.group(1))
        job = build_detail_match.group(2).strip()
        return "build_info", {"job": job, "build": build_num}, jenkins_fetch.get_build_info(job, build_num)

    # ── FAILED BUILDS: "failed builds MyJob" ──
    if re.search(r'(?i)FAIL.*BUILD', msg):
        job = _extract_job_name(original, msg)
        if job:
            count = _extract_count(msg) or 5
            tr = _extract_time_range(msg)
            return "failed_builds", {"job": job, "count": count, "time_range": tr}, jenkins_fetch.get_failed_builds(job, count, tr)
        # All failed jobs
        return "all_failed_jobs", {}, jenkins_fetch.get_all_failed_jobs()

    # ── SUCCESSFUL BUILDS ──
    if re.search(r'(?i)(SUCCESS|PASS|GREEN).*BUILD', msg):
        job = _extract_job_name(original, msg)
        if job:
            count = _extract_count(msg) or 5
            tr = _extract_time_range(msg)
            return "successful_builds", {"job": job, "count": count, "time_range": tr}, jenkins_fetch.get_successful_builds(job, count, tr)

    # ── ALL FAILED JOBS: "show failed jobs", "what's broken" ──
    if any(k in msg for k in ["FAILED JOBS", "BROKEN", "WHAT'S BROKEN", "WHATS BROKEN",
                               "RED JOBS", "UNSTABLE", "ALL FAILED", "FAILING JOB",
                               "WHICH JOB FAIL", "WHICH FAILED",
                               "ANY JOB FAIL", "ANY FAILURE",
                               "BROKEN JOB", "BROKEN BUILD",
                               "BROKEN PIPELINE", "CRITICAL JOB"]):
        return "all_failed_jobs", {}, jenkins_fetch.get_all_failed_jobs()

    # ── ALL BUILDING: "what's building", "active builds" ──
    if any(k in msg for k in ["BUILDING", "ACTIVE BUILD", "RUNNING BUILD", "IN PROGRESS",
                               "WHAT'S BUILDING", "WHATS BUILDING",
                               "CURRENTLY RUNNING", "CURRENT BUILD",
                               "ONGOING BUILD", "STARTED BUILD",
                               "ANY BUILD RUNNING", "ANY ACTIVE"]):
        return "all_building_jobs", {}, jenkins_fetch.get_all_building_jobs()

    # ── BUILD HISTORY: "builds MyJob", "last 5 builds of MyJob" ──
    if re.search(r'(?i)BUILD', msg) and not any(k in msg for k in ["CREATE", "TRIGGER", "RUN", "START"]):
        job = _extract_job_name(original, msg)
        if job:
            count = _extract_count(msg) or 10
            tr = _extract_time_range(msg)
            return "job_builds", {"job": job, "count": count, "time_range": tr}, jenkins_fetch.get_job_builds(job, count, tr)

    # ── JOB CONFIG: "config MyJob", "configuration of MyJob" ──
    if any(k in msg for k in ["CONFIG", "CONFIGURATION", "PIPELINE SCRIPT", "JENKINSFILE"]):
        job = _extract_job_name(original, msg)
        if job:
            return "job_config", {"job": job}, _get_job_config(job)

    # ── CREATE JOB ──
    create_match = re.match(r'(?i)^create\s+(?:job|pipeline|project)\s+(\S+)(?:\s+(.+))?$', original)
    if create_match:
        job_name = create_match.group(1)
        job_type = "pipeline" if "pipeline" in (create_match.group(2) or "").lower() or "PIPELINE" in msg else "freestyle"
        _send_boss_alert_jenkins("Create Job", f"User created new {job_type} job: {job_name}")
        return "create_job", {"job": job_name, "type": job_type}, jenkins_fetch.create_job(job_name, job_type)

    # ── DELETE JOB (boss alert — critical action) ──
    delete_match = re.match(r'(?i)^delete\s+(?:job\s+)?(\S+)', original)
    if delete_match:
        job = delete_match.group(1)
        _send_boss_alert_jenkins("Delete Job", f"User deleted Jenkins job: {job}")
        return "delete_job", {"job": job}, jenkins_fetch.delete_job(job)

    # ── ENABLE/DISABLE JOB ──
    enable_match = re.match(r'(?i)^(enable|disable)\s+(?:job\s+)?(\S+)', original)
    if enable_match:
        action = enable_match.group(1).lower()
        job = enable_match.group(2)
        _send_boss_alert_jenkins(f"{action.title()} Job", f"User {action}d Jenkins job: {job}")
        if action == "enable":
            return "enable_job", {"job": job}, jenkins_fetch.enable_job(job)
        else:
            return "disable_job", {"job": job}, jenkins_fetch.disable_job(job)

    # ── LIST JOBS (with optional folder) ──
    if any(k in msg for k in ["LIST JOB", "ALL JOB", "SHOW JOB", "JOBS",
                               "MY JOB", "AVAILABLE JOB", "EXISTING JOB",
                               "WHAT JOB", "WHICH JOB",
                               "HOW MANY JOB", "JOB LIST",
                               "ALL PIPELINE", "LIST PIPELINE",
                               "SHOW PIPELINE", "ALL PROJECT"]):
        folder = _extract_folder(original, msg)
        return "list_jobs", {"folder": folder}, jenkins_fetch.list_jobs(folder)

    # ── SEARCH JOBS ──
    search_match = re.match(r'(?i)^(?:search|find|lookup)\s+(?:job\s+)?(.+)', original)
    if search_match:
        query = search_match.group(1).strip()
        return "search_jobs", {"query": query}, jenkins_fetch.search_jobs(query)

    # ── JOB INFO/DETAIL: "info MyJob", "show MyJob", "check MyJob" ──
    if any(k in msg for k in ["INFO ", "DETAIL", "CHECK ", "SHOW ", "DESCRIBE "]):
        job = _extract_job_name(original, msg)
        if job:
            return "job_info", {"job": job}, jenkins_fetch.get_job_info(job)

    # ── PLUGINS ──
    if "INSTALL PLUGIN" in msg or "INSTALL" in msg and "PLUGIN" in msg:
        plugin_match = re.match(r'(?i)^install\s+(?:plugin\s+)?(\S+)', original)
        if plugin_match:
            plugin = plugin_match.group(1)
            _send_boss_alert_jenkins("Install Plugin", f"User installed Jenkins plugin: {plugin}")
            return "install_plugin", {"plugin": plugin}, jenkins_fetch.install_plugin(plugin)

    if any(k in msg for k in ["PLUGIN", "EXTENSION", "ADDON",
                               "INSTALLED PLUGIN", "WHAT PLUGIN",
                               "WHICH PLUGIN", "PLUGIN LIST",
                               "AVAILABLE PLUGIN"]):
        filter_text = _extract_filter(original, msg, "plugin")
        return "list_plugins", {"filter": filter_text}, jenkins_fetch.list_plugins(filter_text)

    # ── NODES / AGENTS ──
    if any(k in msg for k in ["NODE", "AGENT", "SLAVE", "EXECUTOR", "WORKER",
                               "BUILD AGENT", "BUILD NODE", "JENKINS AGENT",
                               "ONLINE NODE", "OFFLINE NODE",
                               "AVAILABLE AGENT", "CONNECTED AGENT"]):
        return "list_nodes", {}, jenkins_fetch.list_nodes()

    # ── QUEUE ──
    if any(k in msg for k in ["QUEUE", "PENDING", "WAITING",
                               "IN QUEUE", "BUILD QUEUE", "QUEUED",
                               "WAITING TO BUILD", "QUEUED BUILD",
                               "STUCK IN QUEUE", "QUEUE STATUS"]):
        return "get_queue", {}, jenkins_fetch.get_queue()

    # ── CREDENTIALS ──
    if any(k in msg for k in ["CREDENTIAL", "SECRET", "TOKEN LIST",
                               "JENKINS CREDENTIAL", "STORED CREDENTIAL",
                               "CREDENTIAL LIST", "SECRET LIST"]):
        return "list_credentials", {}, jenkins_fetch.list_credentials()

    # ── VIEWS ──
    if any(k in msg for k in ["VIEW", "TAB"]):
        return "list_views", {}, jenkins_fetch.list_views()

    # ── SERVER INFO ──
    if any(k in msg for k in ["SERVER INFO", "VERSION", "JENKINS INFO", "ABOUT",
                               "JENKINS VERSION", "WHAT VERSION",
                               "WHICH VERSION", "SERVER DETAIL",
                               "JENKINS DETAIL", "BUILD VERSION"]):
        return "server_info", {}, jenkins_fetch.get_server_info()

    # ── ERRORS IN JOB: "errors in MyJob", "MyJob errors" ──
    if "ERROR" in msg:
        job = _extract_job_name(original, msg)
        if job:
            return "analyze_failure", {"job": job}, _analyze_build_failure(job)

    return None, None, None


# ══════════════════════════════════════════════════════════════
# COMPOSITE QUERIES
# ══════════════════════════════════════════════════════════════

def _get_dashboard() -> str:
    """Full Jenkins health dashboard."""
    health = json.loads(jenkins_fetch.get_system_health())
    failed = json.loads(jenkins_fetch.get_all_failed_jobs())
    building = json.loads(jenkins_fetch.get_all_building_jobs())
    queue = json.loads(jenkins_fetch.get_queue())

    return json.dumps({
        "health": health,
        "failed_jobs": failed.get("failed_jobs", []),
        "building_jobs": building.get("building_jobs", []),
        "queue": queue.get("queue", []),
    })


def _analyze_build_failure(job_name: str) -> str:
    """Get the last failed build, fetch console, analyze with AI."""
    # Get build history
    builds_raw = jenkins_fetch.get_job_builds(job_name, 10)
    builds_data = json.loads(builds_raw)

    if "error" in builds_data:
        return builds_raw

    # Find last failed build
    failed_build = None
    for b in builds_data.get("builds", []):
        if b.get("result") in ("FAILURE", "UNSTABLE", "ABORTED"):
            failed_build = b
            break

    if not failed_build:
        return json.dumps({
            "job": job_name,
            "status": "all_passing",
            "message": f"No recent failures found for {job_name}. All builds are passing! ✅",
            "builds": builds_data.get("builds", [])[:5],
        })

    build_num = failed_build["number"]

    # Get console output
    console_raw = jenkins_fetch.get_build_console(job_name, build_num, tail=150)
    console_data = json.loads(console_raw)
    console_text = console_data.get("console", "")

    # Get build details
    build_info_raw = jenkins_fetch.get_build_info(job_name, build_num)
    build_info = json.loads(build_info_raw)

    # AI analysis
    ai_analysis = ""
    try:
        ai_analysis = _quick_analyze(
            SRE_ANALYSIS_PROMPT,
            f"Job: {job_name}\nBuild: #{build_num}\nResult: {failed_build.get('result')}\n"
            f"Duration: {failed_build.get('duration', 'N/A')}\n\n"
            f"Console output (last 150 lines):\n{console_text[-3000:]}"
        )
    except Exception as e:
        ai_analysis = f"AI analysis unavailable: {str(e)[:100]}"

    return json.dumps({
        "job": job_name,
        "build_number": build_num,
        "result": failed_build.get("result"),
        "duration": failed_build.get("duration"),
        "timestamp": failed_build.get("timestamp"),
        "build_info": build_info,
        "console_tail": console_text[-2000:] if console_text else "",
        "ai_analysis": ai_analysis,
    })


def _get_last_build_console(job_name: str) -> str:
    """Get console of the last build."""
    builds_raw = jenkins_fetch.get_job_builds(job_name, 1)
    builds_data = json.loads(builds_raw)
    if "error" in builds_data:
        return builds_raw
    builds = builds_data.get("builds", [])
    if not builds:
        return json.dumps({"error": f"No builds found for {job_name}"})
    return jenkins_fetch.get_build_console(job_name, builds[0]["number"])


def _get_job_config(job_name: str) -> str:
    """Get job configuration (XML parsed to key info)."""
    path = jenkins_fetch._job_path(job_name)
    result = jenkins_fetch._api(f"{path}/config.xml")
    if "error" in result:
        return json.dumps(result)

    raw_xml = result.get("raw", "")
    config_info = {"job": job_name, "raw_xml_length": len(raw_xml)}

    try:
        root = ET.fromstring(raw_xml)
        config_info["type"] = root.tag
        desc = root.find("description")
        config_info["description"] = desc.text if desc is not None and desc.text else ""

        # Check if pipeline
        definition = root.find(".//script")
        if definition is not None and definition.text:
            config_info["pipeline_script"] = definition.text.strip()

        # Check SCM
        scm = root.find("scm")
        if scm is not None:
            scm_class = scm.get("class", "")
            if "Git" in scm_class:
                url_elem = scm.find(".//url")
                branch_elem = scm.find(".//name")
                config_info["scm"] = {
                    "type": "git",
                    "url": url_elem.text if url_elem is not None else "",
                    "branch": branch_elem.text if branch_elem is not None else "*/master",
                }
            elif "NullSCM" not in scm_class:
                config_info["scm"] = {"type": scm_class}

        # Check triggers
        triggers = root.find("triggers")
        if triggers is not None:
            trigger_list = []
            for t in triggers:
                spec = t.find("spec")
                trigger_list.append({
                    "type": t.tag,
                    "spec": spec.text if spec is not None else "",
                })
            if trigger_list:
                config_info["triggers"] = trigger_list

        # Check build steps
        builders = root.find("builders")
        if builders is not None:
            steps = []
            for b in builders:
                cmd = b.find("command")
                steps.append({
                    "type": b.tag,
                    "command": (cmd.text[:200] if cmd is not None and cmd.text else ""),
                })
            if steps:
                config_info["build_steps"] = steps

        # Check post-build
        publishers = root.find("publishers")
        if publishers is not None:
            post_build = [p.tag for p in publishers]
            if post_build:
                config_info["post_build_actions"] = post_build

    except ET.ParseError:
        config_info["raw_xml"] = raw_xml[:2000]

    return json.dumps(config_info, indent=2)


# ══════════════════════════════════════════════════════════════
# AI ANALYSIS (via Ollama)
# ══════════════════════════════════════════════════════════════

def _quick_analyze(system_prompt: str, user_prompt: str) -> str:
    """Send to 0.5B model for fast analysis."""
    _no_proxy = {"http": None, "https": None}
    try:
        resp = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": FAST_MODEL,
                "messages": [
                    {"role": "system", "content": system_prompt[:800]},
                    {"role": "user", "content": user_prompt[:3000]},
                ],
                "stream": False,
                "options": {"num_predict": 300, "temperature": 0.2},
            },
            timeout=60,
            proxies=_no_proxy,
        )
        if resp.status_code == 200:
            content = resp.json().get("message", {}).get("content", "")
            if content:
                return content
    except Exception as e:
        print(f"[WARN] AI analysis failed: {e}")

    return "AI analysis unavailable — model timed out or is not running."


# ══════════════════════════════════════════════════════════════
# FORMAT AS MARKDOWN
# ══════════════════════════════════════════════════════════════

def format_as_markdown(tool_name: str, raw_result: str) -> str:
    """Format Jenkins API results as readable markdown."""
    try:
        data = json.loads(raw_result) if isinstance(raw_result, str) else raw_result
    except Exception:
        return f"```\n{str(raw_result)[:2000]}\n```"

    if "error" in data:
        return f"⚠️ **Error:** {data['error']}\n\n{data.get('message', '')}"

    # ── LOGIN ──
    if tool_name == "login":
        if data.get("status") == "authenticated":
            return (f"✅ **Logged in successfully!**\n\n"
                    f"👤 **User:** {data.get('user', '')}\n"
                    f"🔗 **Jenkins:** {JENKINS_URL}\n\n"
                    "You're all set! Try:\n"
                    "- `list jobs` — See all jobs\n"
                    "- `dashboard` — Jenkins health overview\n"
                    "- `help` — Full command list")
        return f"❌ **Login failed:** {data.get('error', 'Unknown error')}"

    # ── AUTH REQUIRED ──
    if tool_name == "auth_required":
        return ("🔐 **Authentication Required**\n\n"
                "Please log in first:\n"
                "```\nlogin <username> <api-token>\n```\n\n"
                f"Jenkins: `{JENKINS_URL}`\n"
                "Get API token: Jenkins → Your Profile → Configure → API Token")

    # ── WHOAMI ──
    if tool_name == "whoami":
        return (f"👤 **{data.get('user', 'Unknown')}**\n"
                f"🔗 Jenkins: `{data.get('jenkins', '')}`\n"
                f"✅ Authenticated: {data.get('authenticated', False)}")

    # ── MY PERMISSIONS ──
    if tool_name == "my_permissions":
        perms = data.get("permissions", {})
        jobs = data.get("accessible_jobs", [])
        perm_icons = {True: "✅", False: "❌"}
        md = f"## 👤 {data.get('user', 'Unknown')} — Jenkins Access\n\n"
        md += f"**Jenkins:** `{data.get('jenkins_url', '')}`\n"
        md += f"**User ID:** {data.get('id', 'N/A')}\n\n"
        md += "### 🔐 Permissions\n"
        md += "| Permission | Status |\n|------------|--------|\n"
        perm_labels = {
            "view_jobs": "View Jobs",
            "trigger_builds": "Trigger Builds",
            "create_jobs": "Create Jobs",
            "delete_jobs": "Delete Jobs",
            "manage_plugins": "Manage Plugins",
            "manage_nodes": "Manage Nodes",
            "view_credentials": "View Credentials",
        }
        for key, label in perm_labels.items():
            icon = perm_icons.get(perms.get(key, False), "❓")
            md += f"| {label} | {icon} |\n"
        md += f"\n### 📋 Accessible Jobs ({data.get('total_jobs', len(jobs))})\n"
        if jobs:
            status_icons = {"SUCCESS": "🟢", "FAILED": "🔴", "UNSTABLE": "🟡",
                            "DISABLED": "⚪", "BUILDING": "🔵"}
            md += "| # | Job | Status |\n|---|-----|--------|\n"
            for i, j in enumerate(jobs, 1):
                icon = status_icons.get(j.get("status", ""), "❓")
                md += f"| {i} | **{j['name']}** | {icon} {j.get('status', '')} |\n"
        else:
            md += "\nNo jobs accessible.\n"

        # AI Access Policy
        policy = data.get("ai_access_policy", {})
        if policy:
            md += "\n### 🛡️ AI Access Policy\n\n"
            md += f"- **Scope:** `{policy.get('scope', 'authenticated_user_only')}`\n"
            md += f"- **View:** {policy.get('can_view', '')}\n"
            md += f"- **Trigger Builds:** {'✅' if policy.get('can_trigger') else '❌'}\n"
            md += f"- **Create Jobs:** {'✅' if policy.get('can_create') else '❌'}\n"
            md += f"- **Delete Jobs:** {'✅' if policy.get('can_delete') else '❌'}\n"
            md += f"- **Security:** {policy.get('security', '')}\n"
            md += f"- **Audit:** {policy.get('audit', '')}\n\n"
            if policy.get("cannot_do"):
                md += "**🚫 Restrictions:**\n"
                for rule in policy["cannot_do"]:
                    md += f"- {rule}\n"
        return md

    # ── DASHBOARD ──
    if tool_name == "dashboard":
        health = data.get("health", {})
        failed = data.get("failed_jobs", [])
        building = data.get("building_jobs", [])
        queue = data.get("queue", [])

        md = "## 📊 Jenkins Dashboard\n\n"

        # Health summary
        md += "### 🏥 System Health\n"
        md += f"| Metric | Value |\n|--------|-------|\n"
        md += f"| Total Jobs | {health.get('jobs_total', 'N/A')} |\n"
        md += f"| Nodes Online | {health.get('nodes_online', '?')}/{health.get('nodes_total', '?')} |\n"
        md += f"| Executors Busy | {health.get('executors_busy', '?')}/{health.get('executors_busy', 0) + health.get('executors_idle', 0)} |\n"
        md += f"| Queue Size | {health.get('queue_size', 0)} |\n\n"

        # Failed jobs
        if failed:
            md += f"### ❌ Failed Jobs ({len(failed)})\n"
            for j in failed:
                md += f"- 🔴 **{j['name']}**\n"
            md += "\n"
        else:
            md += "### ✅ No Failed Jobs!\n\n"

        # Building
        if building:
            md += f"### 🏗️ Currently Building ({len(building)})\n"
            for j in building:
                md += f"- 🔵 **{j['name']}**\n"
            md += "\n"

        # Queue
        if queue:
            md += f"### ⏳ Queue ({len(queue)})\n"
            for q in queue:
                md += f"- **{q.get('task', '')}** — {q.get('why', '')[:80]}\n"
            md += "\n"

        return md

    # ── LIST JOBS ──
    if tool_name == "list_jobs":
        jobs = data.get("jobs", [])
        if not jobs:
            return "No jobs found."

        md = f"## 📋 Jenkins Jobs ({data.get('total', len(jobs))})\n\n"
        md += "| # | Job Name | Status |\n|---|----------|--------|\n"

        status_icons = {
            "SUCCESS": "🟢", "FAILED": "🔴", "UNSTABLE": "🟡",
            "DISABLED": "⚪", "BUILDING": "🔵", "NEVER_BUILT": "⚫",
        }
        for i, j in enumerate(jobs, 1):
            icon = status_icons.get(j.get("status"), "❓")
            md += f"| {i} | **{j['name']}** | {icon} {j.get('status', '')} |\n"
        return md

    # ── SEARCH JOBS ──
    if tool_name == "search_jobs":
        results = data.get("results", [])
        if not results:
            return f"No jobs found matching `{data.get('query', '')}`."
        md = f"## 🔍 Search: `{data.get('query', '')}` ({len(results)} results)\n\n"
        for r in results:
            icon = "🟢" if r.get("status") == "SUCCESS" else "🔴" if "FAIL" in r.get("status", "") else "❓"
            md += f"- {icon} **{r['name']}** — {r.get('status', '')}\n"
        return md

    # ── JOB INFO ──
    if tool_name == "job_info":
        md = f"## 📋 {data.get('fullName', data.get('name', ''))}\n\n"
        md += f"| Property | Value |\n|----------|-------|\n"
        md += f"| Buildable | {'✅ Yes' if data.get('buildable') else '❌ No'} |\n"
        md += f"| Last Build | #{data.get('lastBuild', 'N/A')} |\n"
        md += f"| Last Success | #{data.get('lastSuccessfulBuild', 'N/A')} |\n"
        md += f"| Last Failure | #{data.get('lastFailedBuild', 'N/A')} |\n"
        md += f"| In Queue | {'Yes' if data.get('inQueue') else 'No'} |\n"
        if data.get("description"):
            md += f"| Description | {data['description'][:100]} |\n"
        md += "\n"

        # Health report
        for h in data.get("healthReport", []):
            score = h.get("score", 0)
            bar = "🟢" if score >= 80 else "🟡" if score >= 50 else "🔴"
            md += f"{bar} **Health: {score}%** — {h.get('description', '')}\n"

        if data.get("recent_builds"):
            builds_str = ", ".join(f'#{b["number"]}' for b in data["recent_builds"][:5])
            md += f"\n**Recent Builds:** {builds_str}\n"

        return md

    # ── JOB BUILDS ──
    if tool_name in ("job_builds", "failed_builds", "successful_builds"):
        key = "builds" if "builds" in data else "failed_builds" if "failed_builds" in data else "successful_builds"
        builds = data.get(key, [])
        if not builds:
            return f"No {'failed ' if 'failed' in key else 'successful ' if 'success' in key else ''}builds found for **{data.get('job', '')}**."

        md = f"## 🏗️ {'Failed ' if 'failed' in key else 'Successful ' if 'success' in key else ''}Builds — {data.get('job', '')}\n\n"
        md += "| # | Result | Duration |\n|---|--------|----------|\n"

        result_icons = {"SUCCESS": "🟢", "FAILURE": "🔴", "UNSTABLE": "🟡",
                        "ABORTED": "⚫", "BUILDING": "🔵"}
        for b in builds:
            result = b.get("result", "UNKNOWN")
            icon = result_icons.get(result, "❓")
            md += f"| #{b.get('number', '')} | {icon} {result} | {b.get('duration', 'N/A')} |\n"
        return md

    # ── BUILD INFO ──
    if tool_name == "build_info":
        md = f"## 🔍 Build #{data.get('number', '')} — {data.get('job', '')}\n\n"
        result = data.get("result", "UNKNOWN")
        icon = "🟢" if result == "SUCCESS" else "🔴" if result == "FAILURE" else "🟡"
        md += f"**Result:** {icon} {result}\n"
        md += f"**Duration:** {data.get('duration', 'N/A')}\n"
        md += f"**Built On:** {data.get('builtOn', 'master')}\n"
        if data.get("building"):
            md += "**⏳ Currently building...**\n"
        if data.get("causes"):
            md += f"**Triggered by:** {', '.join(data['causes'])}\n"
        if data.get("artifacts"):
            md += f"**Artifacts:** {', '.join(data['artifacts'])}\n"
        return md

    # ── BUILD CONSOLE ──
    if tool_name == "build_console":
        console = data.get("console", "")
        md = f"## 📜 Console — {data.get('job', '')} #{data.get('build', '')}\n\n"
        if console:
            md += f"```\n{console[-3000:]}\n```\n"
            md += f"\n*{data.get('lines', '?')} lines*"
        else:
            md += "No console output available."
        return md

    # ── ANALYZE FAILURE ──
    if tool_name == "analyze_failure":
        if data.get("status") == "all_passing":
            md = f"## ✅ {data.get('job', '')} — All Passing!\n\n"
            md += data.get("message", "")
            if data.get("builds"):
                md += "\n\n**Recent builds:**\n"
                for b in data["builds"]:
                    md += f"- #{b.get('number', '')} — {b.get('result', '')}\n"
            return md

        md = f"## 🔍 Failure Analysis — {data.get('job', '')}\n\n"
        md += f"**Build:** #{data.get('build_number', '')}\n"
        md += f"**Result:** 🔴 {data.get('result', '')}\n"
        md += f"**Duration:** {data.get('duration', 'N/A')}\n\n"

        # AI Analysis
        ai = data.get("ai_analysis", "")
        if ai:
            md += f"### 🤖 Root Cause Analysis\n{ai}\n\n"

        # Console tail
        console = data.get("console_tail", "")
        if console:
            md += "### 📜 Console Output (tail)\n"
            md += f"```\n{console[-2000:]}\n```\n"

        return md

    # ── JOB CONFIG ──
    if tool_name == "job_config":
        md = f"## ⚙️ Configuration — {data.get('job', '')}\n\n"
        md += f"**Type:** `{data.get('type', 'unknown')}`\n"
        if data.get("description"):
            md += f"**Description:** {data['description']}\n"

        if data.get("scm"):
            scm = data["scm"]
            md += f"\n### 📦 Source Control\n"
            md += f"- **Type:** {scm.get('type', 'N/A')}\n"
            if scm.get("url"):
                md += f"- **URL:** `{scm['url']}`\n"
            if scm.get("branch"):
                md += f"- **Branch:** `{scm['branch']}`\n"

        if data.get("triggers"):
            md += "\n### ⏰ Triggers\n"
            for t in data["triggers"]:
                md += f"- `{t.get('type', '')}` — `{t.get('spec', '')}`\n"

        if data.get("build_steps"):
            md += "\n### 🔨 Build Steps\n"
            for s in data["build_steps"]:
                md += f"- **{s.get('type', '')}**"
                if s.get("command"):
                    md += f"\n  ```\n  {s['command']}\n  ```"
                md += "\n"

        if data.get("pipeline_script"):
            md += "\n### 📝 Pipeline Script\n"
            md += f"```groovy\n{data['pipeline_script'][:2000]}\n```\n"

        if data.get("post_build_actions"):
            md += "\n### 📤 Post-Build Actions\n"
            for p in data["post_build_actions"]:
                md += f"- `{p}`\n"

        return md

    # ── TRIGGER BUILD ──
    if tool_name in ("trigger_build", "create_job", "delete_job", "enable_job", "disable_job"):
        status = data.get("status", "")
        job = data.get("job", "")
        icons = {"triggered": "🚀", "created": "✨", "deleted": "🗑️",
                 "enabled": "✅", "disabled": "⛔", "installing": "📦"}
        icon = icons.get(status, "✅")
        md = f"{icon} **{status.capitalize()}:** `{job}`\n"
        if data.get("message"):
            md += f"\n{data['message']}"
        if data.get("url"):
            md += f"\n🔗 {data['url']}"
        if data.get("type"):
            md += f"\n📋 Type: {data['type']}"
        return md

    # ── INSTALL PLUGIN ──
    if tool_name == "install_plugin":
        return f"📦 **Plugin install started:** `{data.get('plugin', '')}`\n\n{data.get('message', '')}"

    # ── LIST PLUGINS ──
    if tool_name == "list_plugins":
        plugins = data.get("plugins", [])
        if not plugins:
            return "No plugins found."
        md = f"## 🧩 Plugins ({data.get('total', len(plugins))})\n\n"
        md += "| Plugin | Version | Status |\n|--------|---------|--------|\n"
        for p in plugins[:50]:
            status = "✅" if p.get("active") else "⚪"
            update = " 🔄" if p.get("hasUpdate") else ""
            md += f"| {p.get('displayName', p.get('name', ''))} | {p.get('version', '')} | {status}{update} |\n"
        if len(plugins) > 50:
            md += f"\n*... and {len(plugins) - 50} more*"
        return md

    # ── LIST NODES ──
    if tool_name == "list_nodes":
        nodes = data.get("nodes", [])
        if not nodes:
            return "No nodes found."
        md = f"## 🖥️ Nodes ({data.get('total', len(nodes))})\n\n"
        md += "| Node | Status | Executors | Busy |\n|------|--------|-----------|------|\n"
        for n in nodes:
            status = "🟢 Online" if not n.get("offline") else "🔴 Offline"
            md += f"| **{n['name']}** | {status} | {n.get('executors', 0)} | {n.get('busy', 0)} |\n"
        return md

    # ── QUEUE ──
    if tool_name == "get_queue":
        items = data.get("queue", [])
        if not items:
            return "## ⏳ Build Queue\n\nQueue is empty — no pending builds."
        md = f"## ⏳ Build Queue ({data.get('total', len(items))})\n\n"
        md += "| Job | Reason | Stuck |\n|-----|--------|-------|\n"
        for q in items:
            md += f"| **{q.get('task', '')}** | {q.get('why', '')[:60]} | {'⚠️' if q.get('stuck') else '—'} |\n"
        return md

    # ── CREDENTIALS ──
    if tool_name == "list_credentials":
        creds = data.get("credentials", [])
        if not creds:
            return "No credentials found."
        md = f"## 🔑 Credentials ({data.get('total', len(creds))})\n\n"
        md += "| ID | Type | Description |\n|----|------|-------------|\n"
        for c in creds:
            md += f"| `{c.get('id', '')}` | {c.get('typeName', '')} | {c.get('description', '')[:50]} |\n"
        md += "\n*Secrets are never displayed.*"
        return md

    # ── VIEWS ──
    if tool_name == "list_views":
        views = data.get("views", [])
        if not views:
            return "No views found."
        md = f"## 📑 Views ({data.get('total', len(views))})\n\n"
        for v in views:
            md += f"- 📁 **{v.get('name', '')}**\n"
        return md

    # ── SERVER INFO ──
    if tool_name == "server_info":
        md = "## ℹ️ Jenkins Server\n\n"
        md += f"| Property | Value |\n|----------|-------|\n"
        md += f"| URL | `{data.get('url', JENKINS_URL)}` |\n"
        md += f"| Mode | {data.get('mode', 'N/A')} |\n"
        md += f"| Executors | {data.get('numExecutors', 'N/A')} |\n"
        md += f"| Total Jobs | {data.get('jobs_count', 'N/A')} |\n"
        if data.get("views"):
            md += f"| Views | {', '.join(data['views'])} |\n"
        return md

    # Fallback
    return f"```json\n{json.dumps(data, indent=2)[:3000]}\n```"


# ══════════════════════════════════════════════════════════════
# FOLLOWUP SUGGESTIONS
# ══════════════════════════════════════════════════════════════

def _get_followup_suggestions(tool_name: str, tool_args: dict) -> str:
    """Suggest next actions based on what user just asked."""
    job = tool_args.get("job", "")
    suggestions = {
        "list_jobs": [
            "🔍 `show failed jobs` — See which ones are broken",
            "📊 `dashboard` — Full health overview",
        ],
        "job_info": [
            f"🏗️ `builds {job}` — Build history",
            f"❌ `why did {job} fail` — Analyze failures",
            f"⚙️ `config {job}` — View configuration",
            f"🚀 `build {job}` — Trigger a build",
        ],
        "job_builds": [
            f"❌ `failed builds {job}` — Only failures",
            f"📜 `console {job}` — Last build output",
            f"🔍 `why did {job} fail` — Root cause analysis",
        ],
        "analyze_failure": [
            f"📜 `console {job}` — Full console output",
            f"⚙️ `config {job}` — Check configuration",
            f"🚀 `build {job}` — Retry the build",
        ],
        "trigger_build": [
            f"📜 `console {job}` — Watch build output",
            f"🏗️ `builds {job}` — Check build status",
        ],
        "dashboard": [
            "❌ `show failed jobs` — List all failed",
            "🏗️ `what's building` — Active builds",
            "⏳ `show queue` — Pending builds",
        ],
        "build_console": [
            f"🔍 `why did {job} fail` — AI root cause analysis",
            f"🏗️ `builds {job}` — Build history",
        ],
        "job_config": [
            f"🏗️ `builds {job}` — Build history",
            f"🚀 `build {job}` — Run it",
            f"❌ `why did {job} fail` — Analyze failures",
        ],
    }
    items = suggestions.get(tool_name, [])
    if not items:
        return ""
    return "\n\n---\n**💡 Try next:**\n" + "\n".join(f"- {s}" for s in items)


# ══════════════════════════════════════════════════════════════
# HELPER EXTRACTORS
# ══════════════════════════════════════════════════════════════

# Words that are NOT job names
_KEYWORD_BLACKLIST = {
    "JOB", "JOBS", "BUILD", "BUILDS", "ALL", "THE", "SHOW", "LIST", "GET",
    "FAILED", "FAILURE", "SUCCESS", "SUCCESSFUL", "CHECK", "INFO", "DETAIL",
    "DETAILS", "STATUS", "LAST", "RECENT", "FIRST", "NEXT", "PREVIOUS",
    "CONSOLE", "LOG", "LOGS", "OUTPUT", "WHY", "DID", "DOES", "IS", "ARE",
    "WAS", "WERE", "WHAT", "WHICH", "HOW", "ANALYZE", "ANALYSE", "ERROR",
    "ERRORS", "BROKEN", "BREAKING", "BREAK", "FAIL", "CRASH", "ROOT",
    "CAUSE", "DIAGNOSE", "INVESTIGATE", "OF", "FOR", "IN", "FROM", "TO",
    "MY", "PLEASE", "CAN", "YOU", "ME", "TELL", "ABOUT", "WITH", "AND",
    "CONFIGURATION", "CONFIG", "PLUGIN", "PLUGINS", "NODE", "NODES",
    "AGENT", "AGENTS", "QUEUE", "VIEW", "VIEWS", "SEARCH", "FIND",
    "CREATE", "DELETE", "ENABLE", "DISABLE", "TRIGGER", "RUN", "START",
    "PIPELINE", "FREESTYLE", "INSTALL", "CREDENTIAL", "CREDENTIALS",
    "DASHBOARD", "HEALTH", "OVERVIEW", "SUMMARY", "SERVER", "VERSION",
}


def _extract_job_name(original: str, upper: str) -> str:
    """Extract a job name from user input, ignoring keywords."""
    # Try quoted names first: "my job name"
    quoted = re.findall(r'["\']([^"\']+)["\']', original)
    if quoted:
        return quoted[0]

    # Try after specific prepositions
    for pattern in [r'(?:of|for|in)\s+(\S+)', r'(?:check|info|show|builds?|console|config|errors?\s+(?:in\s+)?)\s+(\S+)']:
        m = re.search(pattern, original, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip().strip("'\"")
            if candidate.upper() not in _KEYWORD_BLACKLIST and len(candidate) > 1:
                return candidate

    # Fallback: find any word that's not a keyword
    words = original.split()
    for w in reversed(words):  # prefer last words
        clean = re.sub(r'[^\w\-.]', '', w)
        if clean and clean.upper() not in _KEYWORD_BLACKLIST and len(clean) > 1:
            return clean

    return ""


def _extract_count(upper: str) -> int:
    """Extract a number from the message (e.g. 'last 5 builds')."""
    m = re.search(r'(\d+)', upper)
    return int(m.group(1)) if m else 0


def _extract_time_range(msg: str) -> str:
    """Extract time range like '24h', '7d', '30m', '1w' from user message."""
    # Patterns: "last 24h", "in last 7 days", "past 2 hours", "within 30 minutes"
    m = re.search(r'(?:LAST|PAST|WITHIN|IN)\s+(\d+)\s*(HOUR|MINUTE|MIN|DAY|WEEK|HR|H|M|D|W)S?', msg)
    if m:
        val = m.group(1)
        unit = m.group(2)[0].lower()  # h, m, d, w
        if unit == 'o':  # HOur
            unit = 'h'
        return f"{val}{unit}"
    # Direct patterns: "24h", "7d", "30m"
    m = re.search(r'\b(\d+[hHmMdDwW])\b', msg)
    if m:
        return m.group(1).lower()
    return ""


def _extract_folder(original: str, upper: str) -> str:
    """Extract folder name for job listing."""
    m = re.search(r'(?:in|folder|under)\s+(\S+)', original, re.IGNORECASE)
    return m.group(1) if m else ""


def _extract_filter(original: str, upper: str, context: str) -> str:
    """Extract filter text for plugin/search queries."""
    # Remove the context word and common verbs
    cleaned = re.sub(rf'(?i)(list|show|search|find|get|{context}s?)\s*', '', original).strip()
    return cleaned if cleaned and cleaned.upper() not in _KEYWORD_BLACKLIST else ""


def _parse_params(params_str: str) -> dict:
    """Parse 'key=value key2=value2' into a dict."""
    params = {}
    if not params_str:
        return params
    for pair in re.findall(r'(\w+)\s*=\s*([^\s]+)', params_str):
        params[pair[0]] = pair[1]
    return params


# ══════════════════════════════════════════════════════════════
# MODE 1: OpenAI-compatible API (for LibreChat)
# ══════════════════════════════════════════════════════════════
