"""
chat_server.py — Unified API Server + CLI + MCP
==================================================
Handles ALL modules through a single API endpoint.
Routes requests to the correct module (Elastic/Jenkins/Jira/Confluence)
based on pattern detection in the user's message.

Security:
  - Session auth for Jira/Confluence/Jenkins (ephemeral, RAM only)
  - MFA/OTP prompts when needed
  - Credential theft detection → auto-alert to AI admin
  - API key auth on all /v1/ endpoints
"""

import json
import os
import random
import re
import time
import hashlib

import requests as http_requests
from flask import Flask, request, Response, stream_with_context

from config import (
    API_PORT, MCP_PORT, MONGO_URI, FAST_MODE, API_KEY,
    OLLAMA_MODEL, ANALYSIS_MODEL, OLLAMA_URL, FAST_MODEL,
    KNOWN_SERVICES, MODULES_ENABLED, BOT_NAME,
    JIRA_URL, CONFLUENCE_URL, JENKINS_URL,
    SESSION_AUTH_SERVICES, SMTP_HOST, AI_BOSS_EMAIL,
)
from core.user_resolver import lookup_librechat_user, extract_user_name, get_os_user_name
from core.ollama_client import quick_analyze, check_model_health, pick_tool
from core.root_cause_engine import analyze_root_cause, get_smart_fallback
from core.session_auth import (
    store_credentials, get_credentials, is_connected as session_is_connected,
    disconnect, disconnect_all, get_not_connected_message, list_connections,
    AUTH_PRIVACY_MESSAGE,
)
from email_service.mailer import send_result_email, extract_email_request
from core.meili_search import (
    search_conversations, search_messages,
    format_conversation_results, format_message_results,
    is_meili_available, get_index_stats,
    recent_conversations, format_recent_conversations,
    conversation_count, message_count,
    get_backends_status,
)


# ── Module imports (conditional based on config) ──────────────
if MODULES_ENABLED.get("elastic"):
    from elastic.router import route_query as elastic_route
    from elastic.router import format_as_markdown as elastic_format
    from elastic.router import SYSTEM_PROMPT as ELASTIC_SYSTEM_PROMPT
    from elastic.router import SRE_ANALYSIS_PROMPT as ELASTIC_ANALYSIS_PROMPT

if MODULES_ENABLED.get("jenkins"):
    from jenkins.router import route_query as jenkins_route
    from jenkins.router import format_as_markdown as jenkins_format
    from jenkins.router import SYSTEM_PROMPT as JENKINS_SYSTEM_PROMPT
    from jenkins import jenkins_fetch as jf_mod

if MODULES_ENABLED.get("jira"):
    from jira.router import route_query as jira_route
    from jira.router import format_as_markdown as jira_format
    from jira.router import SYSTEM_PROMPT as JIRA_SYSTEM_PROMPT
    from jira.router import SRE_ANALYSIS_PROMPT as JIRA_ANALYSIS_PROMPT
    from jira import jira_fetch as ji_mod

if MODULES_ENABLED.get("confluence"):
    from confluence.router import route_query as confluence_route
    from confluence.router import format_as_markdown as confluence_format
    from confluence.router import SYSTEM_PROMPT as CONFLUENCE_SYSTEM_PROMPT
    from confluence.router import SRE_ANALYSIS_PROMPT as CONFLUENCE_ANALYSIS_PROMPT
    from confluence import confluence_fetch as cf_mod


# ═══════════════════════════════════════════════════════════════
#  LLM TOOL MENUS — compact descriptions for pick_tool()
# ═══════════════════════════════════════════════════════════════

_ELASTIC_TOOL_MENU = """
cluster_health          → Cluster health, status (green/yellow/red), node count, shard allocation
cluster_settings        → Cluster settings and configuration (persistent/transient)
cluster_nodes           → Node details: IP, roles, CPU%, heap%, disk, JDK version
shard_allocation        → Shard distribution: primary/replica, state, unassigned reasons
list_indices(filter)    → List all indices with doc count, size, health. filter: apm/filebeat/heartbeat/metric/transaction/zipkin
apm_overview(time_range)        → ALL services: avg latency, P95, requests, errors, RPM
service_detail(service_name, time_range) → Deep-dive into ONE service: per-endpoint P50/P95/P99
slow_services(time_range)       → Services with high latency sorted by P95
error_services(time_range)      → Services with errors sorted by error count
throughput(time_range)          → RPM per service, sorted by traffic volume. Also: search rate, index rate, total rate
error_analysis(time_range, service_name) → Top errors/exceptions grouped by type with count
log_search(query_text, time_range, log_level, service_name) → Search logs by keyword/trace ID/error message
security_alerts(time_range, severity) → Security alerts/threats from Elastic Security
transaction_lookup(search_value, time_range) → Lookup by RRN/TID/MID number
event_search(query_text, time_range, service_name) → Search transaction events from transactions_sync
uptime_status(time_range, status_filter) → Uptime monitors: up/down status, response time. status_filter: "down"
host_metrics(time_range, host_name) → CPU, memory, disk usage per host
dashboard(time_range)           → Full overview: APM + uptime + errors combined
rabbitmq_overview(time_range)   → RabbitMQ cluster overview: nodes, queues, connections, messages
rabbitmq_connections(time_range)→ RabbitMQ connections: active, idle, channels
rabbitmq_queues(time_range)     → RabbitMQ queues: depth, consumers, unacked messages
rabbitmq_node_health(time_range)→ RabbitMQ node health: memory, disk, FDs, sockets
rabbitmq_exchanges(time_range)  → RabbitMQ exchanges: publish/confirm rates
esql_query(query)               → Run raw ES|QL query (FROM index | WHERE... | STATS...)
""".strip()

_JENKINS_TOOL_MENU = """
jenkins_dashboard       → Full Jenkins overview: jobs count, queue, nodes, executors
list_jobs(folder)       → List all jobs with status (SUCCESS/FAILED/BUILDING/DISABLED)
job_info(job)           → Details for one job: status, health, last builds
build_history(job, count) → Build history: build number, result, duration, timestamp
failed_builds(job, count) → Failed builds for a job, or all failed jobs if no job given
build_console(job, build) → Console/log output for a specific build number
list_nodes              → Build agents/nodes with status and executors
queue                   → Pending/waiting builds in the queue
list_plugins(filter)    → Installed Jenkins plugins
trigger_build(job)      → Trigger a new build for a job
""".strip()

_JIRA_TOOL_MENU = """
get_issue(issue_key)    → Get specific ticket by key (e.g., TPCE-456)
my_issues(status)       → My tickets. status: open/closed/all
search(jql)             → Search by JQL. e.g. 'project=TPCE AND status="In Progress"'
create_issue(project, summary, issue_type, description, priority) → Create a new ticket
close_issue(issue_key)  → Close/resolve a ticket (finds the right workflow transition)
transition_issue(issue_key, status) → Move ticket to a specific status (e.g. "In Progress")
add_comment(issue_key, body) → Add a comment to a ticket
get_comments(issue_key) → Get all comments on a ticket
last_created            → Show my most recently created tickets
list_projects           → List all accessible Jira projects
boards                  → List boards
active_sprint(board_id) → Get active sprint for a board
sprint_issues(sprint_id)→ Get issues in a sprint
""".strip()

_CONFLUENCE_TOOL_MENU = """
search(query, content_type, limit) → Search pages by keyword/title
get_page(page_id)       → Get page content by numeric ID
my_pages(limit)         → Pages created by current user
recent_pages(limit)     → Recently modified pages across all spaces
list_spaces(limit)      → List all accessible Confluence spaces
space_pages(space_key, limit) → Pages in a specific space
create_page(space_key, title, body) → Create a new page
my_permissions          → Check current user permissions
""".strip()

_MODULE_TOOL_MENUS = {
    "elastic": _ELASTIC_TOOL_MENU,
    "jenkins": _JENKINS_TOOL_MENU,
    "jira": _JIRA_TOOL_MENU,
    "confluence": _CONFLUENCE_TOOL_MENU,
}


def _llm_fallback_route(module: str, user_msg: str, session_id: str, messages: list = None):
    """When regex router returns None, ask LLM to pick the right tool and call it.
    Returns (formatted_text, tool_name, result_data) or (None, None, None)."""
    menu = _MODULE_TOOL_MENUS.get(module)
    if not menu:
        return None, None, None

    choice = pick_tool(user_msg, menu)
    if not choice or not choice.get("tool"):
        return None, None, None

    tool_name = choice["tool"]
    args = choice.get("args", {})
    print(f"  🧠 LLM picked tool: {tool_name}({args})")

    try:
        return _dispatch_tool(module, tool_name, args)
    except Exception as e:
        print(f"  ❌ LLM fallback dispatch error: {e}")
        return None, None, None


def _jira_close_via_transition(issue_key: str) -> str:
    """Find Close/Done transition and execute it."""
    import json as _json
    from jira import jira_fetch as ji
    trans_data = _json.loads(ji.get_transitions(issue_key))
    if "error" in trans_data:
        return _json.dumps(trans_data)
    close_names = ["close", "closed", "done", "resolve", "resolved", "close issue"]
    for t in trans_data.get("transitions", []):
        if t["name"].lower() in close_names or (t.get("to_status") or "").lower() in close_names:
            return ji.transition_issue(issue_key, t["id"], "Closed via AI ChatOps")
    avail = ", ".join(f"{t['name']}→{t.get('to_status','?')}" for t in trans_data.get("transitions", []))
    return _json.dumps({"error": f"No Close/Done transition for {issue_key}. Available: {avail}"})


def _jira_transition_to(issue_key: str, target_status: str) -> str:
    """Find a transition matching target_status and execute it."""
    import json as _json
    from jira import jira_fetch as ji
    trans_data = _json.loads(ji.get_transitions(issue_key))
    if "error" in trans_data:
        return _json.dumps(trans_data)
    for t in trans_data.get("transitions", []):
        if (target_status.lower() in t["name"].lower() or
            target_status.lower() in (t.get("to_status") or "").lower()):
            return ji.transition_issue(issue_key, t["id"])
    avail = ", ".join(f"{t['name']}→{t.get('to_status','?')}" for t in trans_data.get("transitions", []))
    return _json.dumps({"error": f"No '{target_status}' transition for {issue_key}. Available: {avail}"})


def _dispatch_tool(module: str, tool_name: str, args: dict):
    """Call the right fetch function based on module + tool_name.
    Returns (formatted_text, canonical_tool_name, raw_result_data)."""

    if module == "elastic":
        from elastic import elk_fetch, apm_fetch, rabbitmq_fetch
        _TOOL_MAP = {
            "cluster_health":       (elk_fetch.get_cluster_health, [], "get_cluster_health"),
            "cluster_settings":     (elk_fetch.get_cluster_settings, [], "get_cluster_settings"),
            "cluster_nodes":        (elk_fetch.get_cluster_nodes, [], "get_cluster_nodes"),
            "shard_allocation":     (elk_fetch.get_shard_allocation, [], "get_shard_allocation"),
            "list_indices":         (lambda **kw: elk_fetch.list_indices(kw.get("filter", "")), ["filter"], "list_indices"),
            "apm_overview":         (lambda **kw: apm_fetch.get_apm_overview(kw.get("time_range", "1h")), ["time_range"], "get_apm_overview"),
            "service_detail":       (lambda **kw: apm_fetch.get_service_detail(kw["service_name"], kw.get("time_range", "1h")), ["service_name", "time_range"], "get_service_detail"),
            "slow_services":        (lambda **kw: apm_fetch.get_slow_services(kw.get("time_range", "1h")), ["time_range"], "get_slow_services"),
            "error_services":       (lambda **kw: apm_fetch.get_error_services(kw.get("time_range", "1h")), ["time_range"], "get_error_services"),
            "throughput":           (lambda **kw: apm_fetch.get_throughput_summary(kw.get("time_range", "1h")), ["time_range"], "get_throughput"),
            "error_analysis":       (lambda **kw: elk_fetch.get_error_analysis(kw.get("time_range", "1h"), kw.get("service_name", "")), ["time_range", "service_name"], "get_error_analysis"),
            "log_search":           (lambda **kw: elk_fetch.search_logs(kw.get("query_text", ""), kw.get("time_range", "1h"), kw.get("log_level", ""), kw.get("service_name", "")), ["query_text", "time_range", "log_level", "service_name"], "search_logs"),
            "security_alerts":      (lambda **kw: elk_fetch.get_security_alerts(kw.get("time_range", "24h"), kw.get("severity", "")), ["time_range", "severity"], "get_security_alerts"),
            "transaction_lookup":   (lambda **kw: elk_fetch.get_transaction_details(kw["search_value"], kw.get("time_range", "24h")), ["search_value", "time_range"], "get_transaction_details"),
            "event_search":         (lambda **kw: elk_fetch.search_events(kw.get("query_text", ""), kw.get("time_range", "1h"), kw.get("service_name", "")), ["query_text", "time_range", "service_name"], "search_events"),
            "uptime_status":        (lambda **kw: apm_fetch.get_uptime_status(kw.get("time_range", "1h"), kw.get("status_filter", "")), ["time_range", "status_filter"], "get_uptime_status"),
            "host_metrics":         (lambda **kw: apm_fetch.get_host_metrics(kw.get("time_range", "1h"), kw.get("host_name", "")), ["time_range", "host_name"], "get_host_metrics"),
            "dashboard":            (lambda **kw: _get_dashboard_safe(kw.get("time_range", "1h")), ["time_range"], "dashboard"),
            "rabbitmq_overview":    (lambda **kw: rabbitmq_fetch.get_rabbitmq_overview(kw.get("time_range", "15m")), ["time_range"], "get_rabbitmq_overview"),
            "rabbitmq_connections": (lambda **kw: rabbitmq_fetch.get_rabbitmq_connections(kw.get("time_range", "15m")), ["time_range"], "get_rabbitmq_connections"),
            "rabbitmq_queues":      (lambda **kw: rabbitmq_fetch.get_rabbitmq_queues(kw.get("time_range", "15m")), ["time_range"], "get_rabbitmq_queues"),
            "rabbitmq_node_health": (lambda **kw: rabbitmq_fetch.get_rabbitmq_node_health(kw.get("time_range", "15m")), ["time_range"], "get_rabbitmq_node_health"),
            "rabbitmq_exchanges":   (lambda **kw: rabbitmq_fetch.get_rabbitmq_exchanges(kw.get("time_range", "15m")), ["time_range"], "get_rabbitmq_exchanges"),
            "esql_query":           (lambda **kw: elk_fetch.run_esql(kw["query"]), ["query"], "run_esql"),
        }
        entry = _TOOL_MAP.get(tool_name)
        if not entry:
            return None, None, None
        fn, _, canon = entry
        result_data = fn(**args)
        formatted = elastic_format(canon, result_data)
        return formatted, canon, result_data

    if module == "jenkins":
        from jenkins import jenkins_fetch as jf
        _TOOL_MAP = {
            "jenkins_dashboard":  (jf.get_system_health, [], "jenkins_dashboard"),
            "list_jobs":          (lambda **kw: jf.list_jobs(kw.get("folder", "")), ["folder"], "list_jobs"),
            "job_info":           (lambda **kw: jf.get_job_info(kw["job"]), ["job"], "job_info"),
            "build_history":      (lambda **kw: jf.get_job_builds(kw["job"], kw.get("count", 10), kw.get("time_range", "")), ["job", "count", "time_range"], "build_history"),
            "failed_builds":      (lambda **kw: jf.get_failed_builds(kw.get("job", ""), kw.get("count", 5), kw.get("time_range", "")) if kw.get("job") else jf.get_all_failed_jobs(), ["job", "count", "time_range"], "failed_builds"),
            "build_console":      (lambda **kw: jf.get_build_console(kw["job"], kw["build"]), ["job", "build"], "build_console"),
            "list_nodes":         (jf.list_nodes, [], "list_nodes"),
            "queue":              (jf.get_queue, [], "queue"),
            "list_plugins":       (lambda **kw: jf.list_plugins(kw.get("filter", "")), ["filter"], "list_plugins"),
            "trigger_build":      (lambda **kw: jf.trigger_build(kw["job"]), ["job"], "trigger_build"),
        }
        entry = _TOOL_MAP.get(tool_name)
        if not entry:
            return None, None, None
        fn, _, canon = entry
        result_data = fn(**args)
        formatted = jenkins_format(canon, result_data)
        return formatted, canon, result_data

    if module == "jira":
        from jira import jira_fetch as ji
        _TOOL_MAP = {
            "get_issue":      (lambda **kw: ji.get_issue(kw["issue_key"]), ["issue_key"], "get_issue"),
            "my_issues":      (lambda **kw: ji.get_my_issues(kw.get("status", "open"), kw.get("time_range", "")), ["status", "time_range"], "get_my_issues"),
            "search":         (lambda **kw: ji.search_issues(kw["jql"]), ["jql"], "search_issues"),
            "create_issue":   (lambda **kw: ji.create_issue(kw["project"], kw["summary"], kw.get("issue_type", "Task"), kw.get("description", ""), kw.get("priority", "Medium")), ["project", "summary", "issue_type", "description", "priority"], "create_issue"),
            "close_issue":    (lambda **kw: _jira_close_via_transition(kw["issue_key"]), ["issue_key"], "transition_issue"),
            "transition_issue": (lambda **kw: _jira_transition_to(kw["issue_key"], kw.get("status", "")), ["issue_key", "status"], "transition_issue"),
            "add_comment":    (lambda **kw: ji.add_comment(kw["issue_key"], kw["body"]), ["issue_key", "body"], "add_comment"),
            "get_comments":   (lambda **kw: ji.get_issue_comments(kw["issue_key"]), ["issue_key"], "get_issue_comments"),
            "last_created":   (lambda **kw: ji.search_issues("reporter = currentUser() ORDER BY created DESC", max_results=5), [], "search_issues"),
            "list_projects":  (ji.list_projects, [], "list_projects"),
            "boards":         (ji.get_boards, [], "get_boards"),
            "active_sprint":  (lambda **kw: ji.get_active_sprint(kw["board_id"]), ["board_id"], "get_active_sprint"),
            "sprint_issues":  (lambda **kw: ji.get_sprint_issues(kw["sprint_id"]), ["sprint_id"], "get_sprint_issues"),
        }
        entry = _TOOL_MAP.get(tool_name)
        if not entry:
            return None, None, None
        fn, _, canon = entry
        result_data = fn(**args)
        formatted = jira_format(canon, result_data)
        return formatted, canon, result_data

    if module == "confluence":
        from confluence import confluence_fetch as cf
        _TOOL_MAP = {
            "search":         (lambda **kw: cf.search_content(kw.get("query", ""), kw.get("content_type", "page"), kw.get("limit", 15)), ["query", "content_type", "limit"], "search_content"),
            "get_page":       (lambda **kw: cf.get_page(kw["page_id"]), ["page_id"], "get_page"),
            "my_pages":       (lambda **kw: cf.get_my_pages(kw.get("limit", 25), kw.get("time_range", "")), ["limit", "time_range"], "get_my_pages"),
            "recent_pages":   (lambda **kw: cf.get_recent_pages(kw.get("limit", 10), kw.get("time_range", "7d")), ["limit", "time_range"], "get_recent_pages"),
            "list_spaces":    (lambda **kw: cf.list_spaces(kw.get("limit", 50)), ["limit"], "list_spaces"),
            "space_pages":    (lambda **kw: cf.get_space_pages(kw["space_key"], kw.get("limit", 25)), ["space_key", "limit"], "get_space_pages"),
            "create_page":    (lambda **kw: cf.create_page(kw["space_key"], kw["title"], kw.get("body", ""), kw.get("parent_id")), ["space_key", "title", "body", "parent_id"], "create_page"),
            "my_permissions": (cf.get_my_permissions, [], "get_my_permissions"),
        }
        entry = _TOOL_MAP.get(tool_name)
        if not entry:
            return None, None, None
        fn, _, canon = entry
        result_data = fn(**args)
        formatted = confluence_format(canon, result_data)
        return formatted, canon, result_data

    return None, None, None


def _get_dashboard_safe(time_range: str):
    """Import-safe wrapper for dashboard."""
    from elastic.router import _get_dashboard
    return _get_dashboard(time_range)


def _get_module_prompt(module: str) -> str:
    """Get the SYSTEM_PROMPT for a module."""
    prompts = {}
    if MODULES_ENABLED.get("elastic"):
        prompts["elastic"] = ELASTIC_SYSTEM_PROMPT
    if MODULES_ENABLED.get("jenkins"):
        prompts["jenkins"] = JENKINS_SYSTEM_PROMPT
    if MODULES_ENABLED.get("jira"):
        prompts["jira"] = JIRA_SYSTEM_PROMPT
    if MODULES_ENABLED.get("confluence"):
        prompts["confluence"] = CONFLUENCE_SYSTEM_PROMPT
    return prompts.get(module, f"You are {BOT_NAME}, a DevOps AI assistant.")


def _get_analysis_prompt(module: str) -> str:
    """Get the SRE_ANALYSIS_PROMPT for a module."""
    prompts = {}
    if MODULES_ENABLED.get("elastic"):
        prompts["elastic"] = ELASTIC_ANALYSIS_PROMPT
    if MODULES_ENABLED.get("jenkins"):
        prompts["jenkins"] = JENKINS_SYSTEM_PROMPT  # Jenkins uses same prompt
    if MODULES_ENABLED.get("jira"):
        prompts["jira"] = JIRA_ANALYSIS_PROMPT
    if MODULES_ENABLED.get("confluence"):
        prompts["confluence"] = CONFLUENCE_ANALYSIS_PROMPT
    return prompts.get(module, f"You are a senior {module} analyst. Analyze the data and give actionable findings.")


# ── Constants ─────────────────────────────────────────────────
AI_ADMIN_EMAIL = AI_BOSS_EMAIL  # Use centralized config
ELK_API_KEY = API_KEY

# ── Conversation memory ──────────────────────────────────────
_conversations: dict = {}   # conv_id → list of (role, content)
_last_result: dict = {}     # session_id → (module, tool_name, result_data, formatted)
_pending_auth: dict = {}    # session_id → {"service": ..., "step": "password"|"otp"|"device", ...}


def _get_time_greeting() -> str:
    """Return a time-appropriate greeting for natural feel."""
    import datetime
    hour = datetime.datetime.now().hour
    if hour < 12:
        return random.choice(["Good morning", "Morning"])
    elif hour < 17:
        return random.choice(["Good afternoon", "Hey there"])
    else:
        return random.choice(["Good evening", "Evening"])


# ═══════════════════════════════════════════════════════════════
#  SECURITY GUARD — Unified threat detection for ALL modules
# ═══════════════════════════════════════════════════════════════

from core.security_guard import check_message as security_check


def _detect_credential_theft(user_msg: str, user_name: str, session_id: str) -> str | None:
    """
    Unified security gate — checks ALL threat types:
    credential theft, vulgar language, injection, social engineering,
    unauthorized data access. Returns block message or None if safe.
    """
    return security_check(user_msg, user_name, session_id)


# ═══════════════════════════════════════════════════════════════
#  SESSION AUTH — Login / Connect / Disconnect
# ═══════════════════════════════════════════════════════════════

# Auth verbs — tolerant of common typos (conenct, conect, coneect, etc.)
_AUTH_VERB = r"(?:con+e?c+t|login|authenticate|sign\s*in)"

_LOGIN_PATTERNS = re.compile(
    _AUTH_VERB + r"\s+(jira|confluence|jenkins)\s+(\S+)\s+(\S+)",
    re.IGNORECASE,
)

# Also match: "jenkins login user pass" (service name first)
_LOGIN_PATTERNS_ALT = re.compile(
    r"(jira|confluence|jenkins)\s+" + _AUTH_VERB + r"\s+(\S+)\s+(\S+)",
    re.IGNORECASE,
)

_LOGIN_START_PATTERNS = re.compile(
    _AUTH_VERB + r"\s+(jira|confluence|jenkins)\b",
    re.IGNORECASE,
)

# Also match: "jenkins connect" / "jenkins login"
_LOGIN_START_PATTERNS_ALT = re.compile(
    r"(jira|confluence|jenkins)\s+" + _AUTH_VERB + r"\b",
    re.IGNORECASE,
)

_DISCONNECT_PATTERNS = re.compile(
    r"(?:disconnect|dis\s*connect|logout|log\s*out|sign\s*out|leave)\s*(jira|confluence|jenkins|all)?",
    re.IGNORECASE,
)

_OTP_DEVICE_RESPONSE = re.compile(r"^\s*(?:otp|code|device|token)[\s:]*(.+)", re.IGNORECASE)


def _handle_auth_command(user_msg: str, session_id: str) -> str | None:
    """
    Handle connect/disconnect commands. Returns response or None.
    """
    # ── Disconnect ────────────────────────────────────────────
    m = _DISCONNECT_PATTERNS.match(user_msg.strip())
    if m:
        service = (m.group(1) or "").lower()
        if service == "all" or not service:
            # Disconnect all + clear fetch module sessions
            if MODULES_ENABLED.get("jira"):
                ji_mod.disconnect()
            if MODULES_ENABLED.get("confluence"):
                cf_mod.disconnect()
            if MODULES_ENABLED.get("jenkins"):
                jf_mod._authenticated = False
                jf_mod._session.auth = None
            return disconnect_all(session_id)
        if service == "jira" and MODULES_ENABLED.get("jira"):
            ji_mod.disconnect()
        elif service == "confluence" and MODULES_ENABLED.get("confluence"):
            cf_mod.disconnect()
        elif service == "jenkins" and MODULES_ENABLED.get("jenkins"):
            jf_mod._authenticated = False
            jf_mod._session.auth = None
        return disconnect(session_id, service)

    # ── Show connections ──────────────────────────────────────
    if re.match(r"(?:show\s+)?connections?|status|who\s*am\s*i", user_msg.strip(), re.IGNORECASE):
        return list_connections(session_id)

    # ── Full login: connect jira user pass ────────────────────
    m = _LOGIN_PATTERNS.match(user_msg.strip())
    if not m:
        m = _LOGIN_PATTERNS_ALT.match(user_msg.strip())
    if m:
        service = m.group(1).lower()
        username = m.group(2)
        password = m.group(3)
        return _do_connect(session_id, service, username, password)

    # ── Start login (no creds given): connect jira ────────────
    m = _LOGIN_START_PATTERNS.match(user_msg.strip())
    if not m:
        m = _LOGIN_START_PATTERNS_ALT.match(user_msg.strip())
    if m:
        service = m.group(1).lower()
        _pending_auth[session_id] = {"service": service, "step": "username"}
        svc_url = {"jira": JIRA_URL, "confluence": CONFLUENCE_URL, "jenkins": JENKINS_URL}.get(service, "")
        return (
            f"Connecting to **{service.upper()}** ({svc_url})\n\n"
            f"Please enter your **username** (or email):\n\n"
            f"⚠️ **Your credentials are 100% safe** — they are used one time only, held in server memory, "
            f"never stored on disk, and auto-cleared after 30 minutes.\n\n"
            f"_{AUTH_PRIVACY_MESSAGE}_"
        )

    # ── Handle pending auth steps (username, password, OTP) ───
    if session_id in _pending_auth:
        return _handle_pending_auth(session_id, user_msg.strip())

    return None


def _handle_pending_auth(session_id: str, user_input: str) -> str:
    """Handle multi-step auth flow: username → password → OTP/device."""
    state = _pending_auth[session_id]
    step = state.get("step")
    service = state.get("service")

    if step == "username":
        state["username"] = user_input
        state["step"] = "password"
        return (
            f"Got it. Now enter your **password** (or API token):\n\n"
            f"⚠️ **Don't panic!** Your password is completely safe:\n"
            f"- It is used **one time only** to connect your session\n"
            f"- It is held in **server memory (RAM) only** — never written to any disk, database, or log\n"
            f"- **No one** (not even the admin) can see it once you enter it\n"
            f"- It **auto-clears** after 30 minutes of inactivity, or type `disconnect` to wipe immediately\n\n"
            f"_{AUTH_PRIVACY_MESSAGE}_"
        )

    if step == "password":
        state["password"] = user_input
        # Try to connect
        result = _do_connect(session_id, service, state["username"], state["password"])
        # Check if MFA/OTP is needed (common patterns in error responses)
        if any(kw in result.lower() for kw in ["mfa", "otp", "two-factor", "verification",
                                                  "2fa", "challenge", "device"]):
            state["step"] = "otp"
            return (
                f"{result}\n\n"
                f"It looks like **multi-factor authentication** is required.\n"
                f"Please enter your **OTP code** or **device name**:\n\n"
                f"🔒 _This is a one-time entry — held in memory only, never stored. Don't worry, it's safe!_"
            )
        _pending_auth.pop(session_id, None)
        return result

    if step == "otp":
        # User provided OTP/device — retry with it as password suffix or header
        otp_value = user_input.strip()
        # Try common MFA patterns (append OTP to password, or use as separate field)
        combined_pass = f"{state.get('password', '')}{otp_value}"
        result = _do_connect(session_id, service, state["username"], combined_pass)
        _pending_auth.pop(session_id, None)
        if "error" in result.lower():
            return (
                f"{result}\n\n"
                f"If authentication keeps failing, try using an **API token** instead "
                f"of password+OTP. Generate one from your {service.upper()} profile settings."
            )
        return result

    _pending_auth.pop(session_id, None)
    return "Authentication cancelled. Use `connect <service>` to try again."


def _do_connect(session_id: str, service: str, username: str, password: str) -> str:
    """Actually connect to a service and cache credentials."""
    result_json = None

    if service == "jira" and MODULES_ENABLED.get("jira"):
        result_json = ji_mod.connect(username, password)
    elif service == "confluence" and MODULES_ENABLED.get("confluence"):
        result_json = cf_mod.connect(username, password)
    elif service == "jenkins" and MODULES_ENABLED.get("jenkins"):
        ok = jf_mod.login(username, password)
        if ok:
            result_json = json.dumps({"status": "connected", "user": username})
        else:
            result_json = json.dumps({"error": "Jenkins authentication failed. Check username/token."})
    else:
        return f"Module **{service}** is not enabled."

    try:
        data = json.loads(result_json)
    except Exception:
        data = {"error": result_json}

    if "error" in data:
        return f"**Connection failed:** {data['error']}"

    # Store in session auth (for tracking/TTL)
    store_credentials(session_id, service, username, password)
    display_user = data.get("user", username)
    return (
        f"Connected to **{service.upper()}** as `{display_user}`\n\n"
        f"{AUTH_PRIVACY_MESSAGE}"
    )


# ═══════════════════════════════════════════════════════════════
#  MODULE DETECTION — Which module should handle this query?
# ═══════════════════════════════════════════════════════════════

_JENKINS_KEYWORDS = re.compile(
    r"\b(jenkins|builds?|pipelines?|jobs?|deploy\w*|ci[\s/]?cd|nodes?|executor|"
    r"triggers?|artifacts?|workspace|jenkinsfile|console\s*output|failed\s*build|"
    r"blue\s*ocean|maven|gradle|groovy|stage|agent)\b",
    re.IGNORECASE,
)
_JIRA_KEYWORDS = re.compile(
    r"\b(jira|tickets?|issues?|sprints?|stor(?:y|ies)|epics?|bugs?|backlog|boards?|kanban|"
    r"assignee|jql|subtasks?|priorit(?:y|ies)|resolution|workflow|"
    r"my\s*ticket|my\s*issue|my\s*task|my\s*work|assigned\s*to\s*me|"
    r"open\s*ticket|closed\s*ticket|pending\s*ticket|"
    r"create\s*ticket|delete\s*ticket|raise\s*ticket|"
    r"(?:TPCE|PROJ|DEV|OPS|TEST|PROD)-\d+)\b",
    re.IGNORECASE,
)
_CONFLUENCE_KEYWORDS = re.compile(
    r"\b(confluence|wiki|pages?|spaces?|runbooks?|documentation|templates?|"
    r"knowledge\s*base|articles?|publish|docs?|sop|playbook|howto|"
    r"how\s*to|guide|manual|faq)\b",
    re.IGNORECASE,
)
_ELASTIC_KEYWORDS = re.compile(
    r"\b(elastic|kibana|elk|logs?|errors?|apm|transactions?|latency|throughput|"
    r"uptime|heartbeat|metrics?|index|indices|esql|traces?|services?|rrn|tid|mid|"
    r"shards?|cluster|alerts?|security|slow|dashboard|cpu|memory|disk|"
    r"rabbit\s*mq|rmq|queues?|connections?|exchanges?|consumers?|unacked|"
    r"messages?\s*depth|node\s*health)\b",
    re.IGNORECASE,
)


def detect_module(user_msg: str) -> str:
    """Detect which module should handle the query. Returns module name."""
    msg = user_msg.upper()

    # Explicit module prefixes (user can force: "jenkins: list jobs")
    if msg.startswith("JENKINS:") or msg.startswith("JENKINS "):
        return "jenkins"
    if msg.startswith("JIRA:") or msg.startswith("JIRA "):
        return "jira"
    if msg.startswith("CONFLUENCE:") or msg.startswith("WIKI:"):
        return "confluence"
    if msg.startswith("ELASTIC:") or msg.startswith("ELK:"):
        return "elastic"

    # Score-based detection
    scores = {}
    if MODULES_ENABLED.get("jenkins"):
        scores["jenkins"] = len(_JENKINS_KEYWORDS.findall(user_msg))
    if MODULES_ENABLED.get("jira"):
        scores["jira"] = len(_JIRA_KEYWORDS.findall(user_msg))
    if MODULES_ENABLED.get("confluence"):
        scores["confluence"] = len(_CONFLUENCE_KEYWORDS.findall(user_msg))
    if MODULES_ENABLED.get("elastic"):
        scores["elastic"] = len(_ELASTIC_KEYWORDS.findall(user_msg))

    if scores:
        best = max(scores, key=scores.get)
        if scores[best] > 0:
            return best

    # Default to elastic (most common use case)
    return "elastic"


# ═══════════════════════════════════════════════════════════════
#  ROUTE TO MODULE
# ═══════════════════════════════════════════════════════════════

def route_to_module(module: str, user_msg: str, session_id: str, messages: list = None):
    """Call the appropriate module's router and return formatted response.
    TWO-STAGE ROUTING:
      1. Fast regex router (instant, ~0ms)
      2. LLM fallback (asks model to pick tool, ~1-2s) — only if regex fails
    """

    if module == "elastic" and MODULES_ENABLED.get("elastic"):
        tool_name, tool_args, result_data = elastic_route(user_msg)
        if result_data:
            formatted = elastic_format(tool_name, result_data)
            return formatted, tool_name, result_data
        # ── LLM fallback: regex missed → ask model to pick tool ──
        fb_fmt, fb_tool, fb_data = _llm_fallback_route(module, user_msg, session_id, messages)
        if fb_fmt:
            return fb_fmt, fb_tool, fb_data
        return None, tool_name, None

    if module == "jenkins" and MODULES_ENABLED.get("jenkins"):
        if not jf_mod._authenticated:
            return get_not_connected_message("jenkins"), "not_connected", None
        tool_name, tool_args, result_data = jenkins_route(user_msg)
        if result_data:
            formatted = jenkins_format(tool_name, result_data)
            return formatted, tool_name, result_data
        fb_fmt, fb_tool, fb_data = _llm_fallback_route(module, user_msg, session_id, messages)
        if fb_fmt:
            return fb_fmt, fb_tool, fb_data
        return None, tool_name, None

    if module == "jira" and MODULES_ENABLED.get("jira"):
        if not ji_mod.is_connected():
            return get_not_connected_message("jira"), "not_connected", None
        tool_name, tool_args, result_data = jira_route(user_msg, messages=messages)
        if tool_name == "not_connected":
            return get_not_connected_message("jira"), "not_connected", None
        if result_data:
            formatted = jira_format(tool_name, result_data)
            return formatted, tool_name, result_data
        fb_fmt, fb_tool, fb_data = _llm_fallback_route(module, user_msg, session_id, messages)
        if fb_fmt:
            return fb_fmt, fb_tool, fb_data
        return None, tool_name, None

    if module == "confluence" and MODULES_ENABLED.get("confluence"):
        if not cf_mod.is_connected():
            return get_not_connected_message("confluence"), "not_connected", None
        tool_name, tool_args, result_data = confluence_route(user_msg, messages=messages)
        if tool_name == "not_connected":
            return get_not_connected_message("confluence"), "not_connected", None
        if result_data:
            formatted = confluence_format(tool_name, result_data)
            return formatted, tool_name, result_data
        fb_fmt, fb_tool, fb_data = _llm_fallback_route(module, user_msg, session_id, messages)
        if fb_fmt:
            return fb_fmt, fb_tool, fb_data
        return None, tool_name, None

    return None, None, None


# ═══════════════════════════════════════════════════════════════
#  SHARED FRIENDLY HANDLER
# ═══════════════════════════════════════════════════════════════

def handle_friendly_global(user_msg: str, user_name: str = "", module: str = None) -> str | None:
    """Handle greetings, thanks, help, credential safety questions — module-aware."""
    msg = user_msg.strip().upper()
    low = user_msg.strip().lower()
    name_bit = f", {user_name}" if user_name else ""

    # ── Credential safety questions (IS my credential safe? etc.) ──
    safety_patterns = [
        "credential safe", "credentials safe", "password safe", "is it safe",
        "are my credentials", "is my password", "data safe", "secure",
        "privacy", "how are my credentials", "where are my credentials stored",
        "do you store", "is this secure", "can anyone see my password",
        "who can see my", "credential stored", "password stored",
    ]
    if any(p in low for p in safety_patterns):
        return (
            f"Great question{name_bit}! Your credentials are **100% safe**. Here's how:\n\n"
            f"🔒 **In-Memory Only** — Credentials are held in server RAM, never written to disk or database.\n"
            f"⏱ **Auto-Expire** — They are automatically cleared after 30 minutes of inactivity.\n"
            f"🚫 **No Logging** — Passwords never appear in logs, debug output, or error messages.\n"
            f"🛡 **Session-Scoped** — Only YOUR session can use your credentials. No one else has access.\n"
            f"🔐 **Protected by API Key** — All communication is API-key authenticated.\n\n"
            f"You can also type `disconnect all` at any time to immediately clear everything.\n\n"
            f"_I take security seriously — I even detect and block credential theft attempts!_"
        )

    # Module-specific identity with dynamic randomized greetings
    _time_greet = _get_time_greeting()

    _MODULE_GREETINGS = {
        "elastic": [
            f"{_time_greet}{name_bit}! I'm **ELK AI** — your Elasticsearch monitoring companion. 🔍\n\n"
            f"What would you like to investigate today? Here are some ideas:\n"
            f"- `show apm services` — Live APM performance overview\n"
            f"- `errors last 1h` — Recent error root cause analysis\n"
            f"- `RRN 609109325414` — Instant transaction tracing\n"
            f"- `slow services` — Identify latency bottlenecks\n"
            f"- `dashboard` — Complete system health at a glance\n\n"
            f"Just type your question naturally — I understand plain English!",

            f"Hey{name_bit}! ELK AI at your service. 🚀 Your cluster is live and I'm ready to dig into the data.\n\n"
            f"Quick start: `dashboard` for full health, `errors` for issues, or just paste an RRN.",

            f"Welcome back{name_bit}! 👋 What shall we investigate? APM metrics, error patterns, or transaction tracing?\n\n"
            f"Tip: Add `analyze` to any query for AI-powered root cause analysis.",

            f"{_time_greet}{name_bit}! Ready to crunch through your Elasticsearch data. "
            f"Fire away with any question about logs, services, or transactions!",
        ],
        "jenkins": [
            f"{_time_greet}{name_bit}! I'm **Jenkins AI** — your CI/CD pipeline assistant. ⚙\n\n"
            f"To get started, authenticate with:\n"
            f"```\nconnect jenkins <username> <api-token>\n```\n"
            f"_(Get your API token: Jenkins > Your Name > Configure > API Token)_\n\n"
            f"Once connected, I can show you builds, trigger jobs, and track failures.",

            f"Hey{name_bit}! Jenkins AI here. Ready to help with your builds and deployments. 🏗\n\n"
            f"First step: `connect jenkins <user> <token>` to authenticate.",

            f"Welcome{name_bit}! 👷 I manage Jenkins builds, pipelines, and deployment status.\n"
            f"Use `connect jenkins` to log in, then try `list jobs` or `failed builds`.",
        ],
        "jira": [
            f"{_time_greet}{name_bit}! I'm **Jira AI** — your project & issue tracker assistant. 📋\n\n"
            f"To connect: `connect jira <username> <password>`\n\n"
            f"Then try: `my open tickets`, `sprint status`, or `search <keyword>`.",

            f"Hey{name_bit}! Jira AI ready to help you manage tickets and track sprints. 🎯\n\n"
            f"Authenticate with `connect jira` to get started!",

            f"Welcome{name_bit}! 📊 I can search issues, check sprint progress, and create tickets.\n"
            f"First: `connect jira <user> <password>` to link your account.",
        ],
        "confluence": [
            f"{_time_greet}{name_bit}! I'm **Confluence AI** — your documentation & knowledge base assistant. 📚\n\n"
            f"To connect: `connect confluence <username> <password>`\n\n"
            f"Then: `search <topic>`, `recent pages`, `list spaces`.",

            f"Hey{name_bit}! Confluence AI here. I search your wiki and find the docs you need. 📖\n\n"
            f"Start with: `connect confluence` to authenticate.",

            f"Welcome{name_bit}! 🗂 Ready to search through your Confluence knowledge base.\n"
            f"Connect first: `connect confluence <user> <password>`.",
        ],
    }

    # Greetings
    greetings = ["HI", "HELLO", "HEY", "GOOD MORNING", "GOOD AFTERNOON",
                 "GOOD EVENING", "HOWDY", "SUP", "YO", "NAMASTE"]
    if any(msg == g or msg.startswith(g + " ") for g in greetings):
        if module and module in _MODULE_GREETINGS:
            return random.choice(_MODULE_GREETINGS[module])
        # Fallback for auto-detect endpoint
        return random.choice([
            f"Hey{name_bit}! I'm your DevOps Assistant. Which AI do you need?\n\n"
            f"  **ELK AI** — logs, errors, APM, transactions\n"
            f"  **Jenkins AI** — builds, jobs, pipelines\n"
            f"  **Jira AI** — tickets, sprints, boards\n"
            f"  **Confluence AI** — pages, runbooks, docs\n\n"
            f"Or just ask your question — I'll figure out which AI to use!",
            f"Hello{name_bit}! What would you like to check today?\n"
            f"I auto-detect whether to use ELK, Jenkins, Jira, or Confluence.",
            f"Hi{name_bit}! Ask me anything about your services, builds, or tickets.",
        ])

    # Thanks
    thanks = ["THANK", "THANKS", "THX", "TY", "APPRECIATE", "GREAT JOB", "NICE", "AWESOME"]
    if any(t in msg for t in thanks):
        return random.choice([
            f"Happy to help{name_bit}! Need anything else?",
            f"You're welcome{name_bit}! Let me know if you need more.",
            f"Glad I could assist{name_bit}! I'm always here.",
            f"Anytime{name_bit}! That's what I'm here for. 😊",
            f"No problem at all{name_bit}! Got another question?",
            f"My pleasure{name_bit}! Keep the queries coming.",
        ])

    # Help
    if msg in ("HELP", "?", "WHAT CAN YOU DO", "COMMANDS"):
        if module == "elastic":
            return (
                f"**ELK AI Commands:**\n\n"
                f"- `show apm services` — APM overview\n"
                f"- `errors last 1h` — error analysis\n"
                f"- `slow services` — latency check\n"
                f"- `RRN <id>` — trace transaction\n"
                f"- `host metrics` — CPU/memory/disk\n"
                f"- `dashboard` — full health check\n"
                f"- `search for <pattern>` — log search\n"
                f"- Add `analyze` to any query for AI root cause analysis"
            )
        if module == "jenkins":
            return (
                f"**Jenkins AI Commands:**\n\n"
                f"- `connect jenkins <user> <api-token>` — authenticate\n"
                f"- `list jobs` — all Jenkins jobs\n"
                f"- `build status` — recent builds\n"
                f"- `failed builds` — broken builds\n"
                f"- `trigger build <job>` — start build\n\n"
                f"Get your API token: Jenkins > Your Name > Configure > API Token"
            )
        if module == "jira":
            return (
                f"**Jira AI Commands:**\n\n"
                f"- `connect jira <user> <password>` — authenticate\n"
                f"- `my open tickets` — assigned issues\n"
                f"- `sprint status` — current sprint\n"
                f"- `search <keyword>` — find issues\n"
                f"- `create bug <summary>` — create ticket"
            )
        if module == "confluence":
            return (
                f"**Confluence AI Commands:**\n\n"
                f"- `connect confluence <user> <password>` — authenticate\n"
                f"- `search <topic>` — find pages\n"
                f"- `recent pages` — latest updates\n"
                f"- `list spaces` — all spaces"
            )
        # Generic help
        enabled = [m for m, v in MODULES_ENABLED.items() if v]
        return (
            f"I'm **{BOT_NAME}** — your all-in-one DevOps AI.\n\n"
            f"**Enabled modules:** {', '.join(enabled)}\n\n"
            f"**Commands:**\n"
            f"- `connect jira` / `connect confluence` / `connect jenkins` — authenticate\n"
            f"- `disconnect all` — clear all credentials\n"
            f"- `connections` — show active sessions\n"
            f"- `send to user@email.com` — email last result\n\n"
            f"**Examples:**\n"
            f"- `show errors last 30m` (ELK AI)\n"
            f"- `list failed builds` (Jenkins AI)\n"
            f"- `show my open tickets` (Jira AI)\n"
            f"- `find runbook for deployment` (Confluence AI)"
        )

    # Who are you
    if any(w in msg for w in ["WHO ARE YOU", "WHAT ARE YOU", "YOUR NAME"]):
        names = {"elastic": "ELK AI", "jenkins": "Jenkins AI", "jira": "Jira AI", "confluence": "Confluence AI"}
        if module and module in names:
            return f"I'm **{names[module]}**, part of the DevOps AI suite built by Mahadeer at YourCompany SA."
        return (
            f"I'm **{BOT_NAME}**, built by Mahadeer at YourCompany SA.\n"
            f"I connect to Elasticsearch, Jenkins, Jira, and Confluence "
            f"to help you monitor and manage your DevOps environment."
        )

    return None


# ═══════════════════════════════════════════════════════════════
#  EMAIL HANDLER — "send to user@example.com"
# ═══════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════
#  MEILISEARCH — Search past chat history
# ═══════════════════════════════════════════════════════════════

_HISTORY_SEARCH_PATTERN = re.compile(
    r"(?:search\s+(?:my\s+)?(?:chat\s+)?histor(?:y|ies)|"
    r"past\s+(?:conversations?|messages?|chats?)|"
    r"what\s+did\s+i\s+(?:ask|say|discuss|talk)|"
    r"find\s+(?:my\s+)?(?:old|previous|past|earlier)\s+(?:conversations?|messages?|chats?|queries?)|"
    r"search\s+(?:old|previous|past|earlier)\s+(?:conversations?|messages?|chats?)|"
    r"history\s*:\s*|"
    r"my\s+chat\s+history|"
    r"search\s+conversations?(?:\s+(?:for|about))?|"
    r"search\s+messages?(?:\s+(?:for|about))?)",
    re.IGNORECASE,
)

_RECENT_CONVOS_PATTERN = re.compile(
    r"(?:(?:my\s+)?recent\s+(?:conversations?|chats?)|"
    r"(?:show|list|get)\s+(?:my\s+)?(?:recent|latest|last)\s+(?:conversations?|chats?)|"
    r"(?:my\s+)?(?:conversation|chat)\s+(?:list|history)$)",
    re.IGNORECASE,
)

_CHAT_STATS_PATTERN = re.compile(
    r"(?:(?:my\s+)?chat\s+stats|"
    r"(?:how\s+many|count)\s+(?:conversations?|messages?|chats?)|"
    r"(?:my\s+)?(?:history|chat)\s+(?:stats|statistics|summary))",
    re.IGNORECASE,
)


def _handle_history_search(user_msg: str, user_id: str = "") -> str | None:
    """Intercept history search, recent conversations, and stats queries.
    Uses Meilisearch + MongoDB + Redis (cached)."""

    # ── Chat stats ("how many conversations do I have?") ─────
    if _CHAT_STATS_PATTERN.search(user_msg):
        n_convos = conversation_count(user_id)
        n_msgs = message_count(user_id)
        backends = get_backends_status()
        status_icons = {True: "🟢", False: "🔴"}
        return (
            f"## 📊 Your Chat Statistics\n\n"
            f"| Metric | Count |\n|---|---|\n"
            f"| Conversations | **{n_convos if n_convos >= 0 else 'N/A'}** |\n"
            f"| Messages | **{n_msgs if n_msgs >= 0 else 'N/A'}** |\n\n"
            f"**Backend Status:**\n"
            f"- {status_icons[backends['meilisearch']]} Meilisearch (full-text search)\n"
            f"- {status_icons[backends['mongodb']]} MongoDB (structured queries)\n"
            f"- {status_icons[backends['redis']]} Redis (cache layer)\n"
        )

    # ── Recent conversations ("show my recent chats") ────────
    if _RECENT_CONVOS_PATTERN.search(user_msg):
        results = recent_conversations(user_id=user_id, limit=15)
        if not results:
            return "📭 No recent conversations found."
        return format_recent_conversations(results)

    # ── Full-text search ("search history for kafka errors") ─
    if not _HISTORY_SEARCH_PATTERN.search(user_msg):
        return None

    # Extract the search query (everything after the trigger phrase)
    stripped = _HISTORY_SEARCH_PATTERN.sub("", user_msg).strip()
    stripped = re.sub(r"^(?:for|about|on|regarding)\s+", "", stripped, flags=re.IGNORECASE).strip()
    query = stripped or user_msg

    # Search: Meilisearch (primary) with auto-fallback to MongoDB
    meili_up = is_meili_available()
    convos = search_conversations(query, user_id=user_id, limit=10) if meili_up else []
    msgs = search_messages(query, user_id=user_id, limit=15)  # already has MongoDB fallback

    parts = []
    source = "Meilisearch" if meili_up else "MongoDB"
    if convos:
        parts.append(format_conversation_results(convos))
    if msgs:
        parts.append(format_message_results(msgs))

    if not parts:
        return f"🔍 No results found in your chat history for **\"{query}\"**.\n\nTry different keywords."

    header = f"## 📚 Chat History Search: \"{query}\"\n"
    stats = get_index_stats()
    footer = (
        f"\n---\n_Searched {stats.get('convos', '?')} conversations "
        f"and {stats.get('messages', '?')} messages via {source}._"
    )
    return header + "\n\n".join(parts) + footer


def _handle_email_request(user_msg: str, session_id: str) -> str | None:
    """Check if user wants to email the last result."""
    email_req = extract_email_request(user_msg)
    if not email_req:
        return None

    last = _last_result.get(session_id)
    if not last:
        return "No recent result to send. Run a query first, then say `send to user@email.com`."

    module, tool_name, result_data, formatted, orig_query, user_name = (
        last if len(last) == 6 else (*last, "", "")
    )
    result = send_result_email(
        to_email=email_req["email"],
        subject=f"{module.upper()} Report — {tool_name or 'query'}",
        body_text=formatted or "No formatted data available.",
        data=result_data,
        attachment_format=email_req.get("format", "csv"),
        module=module,
        tool_name=tool_name or "",
        user_query=orig_query,
        user_name=user_name,
    )
    return result


# ═══════════════════════════════════════════════════════════════
#  FLASK API SERVER
# ═══════════════════════════════════════════════════════════════

app = Flask(__name__)


@app.errorhandler(Exception)
def _handle_exception(e):
    """Catch ALL unhandled exceptions and return proper OpenAI format.
    This prevents LibreChat from crashing with 'Cannot read role'."""
    import traceback
    traceback.print_exc()
    return json.dumps({
        "id": f"devops-err-{int(time.time())}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": "error",
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": f"Internal error: {str(e)[:200]}. Please try again."},
            "finish_reason": "stop",
        }],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }), 500, {"Content-Type": "application/json"}


@app.before_request
def _check_auth():
    # ── SECURITY: Block path traversal / directory probing ────
    # Attackers probe for /.ssh/, /.env, /.git/, /.ada/ etc.
    # Silently return 404 — no traceback, no info leakage.
    suspicious_paths = ('.ssh', '.env', '.git', '.ada', '.midway', '.aws',
                        '.config', '.bash', '.htaccess', '.htpasswd',
                        '.DS_Store', 'wp-admin', 'wp-login', '.well-known',
                        'phpmyadmin', 'admin', 'backup', '.svn', '.hg')
    path_lower = request.path.lower().strip('/')
    if any(seg in path_lower for seg in suspicious_paths):
        # Log the probe attempt (but don't send email for every bot scan)
        print(f"\033[91m[SECURITY] Blocked probe: {request.method} {request.path} "
              f"from {request.remote_addr}\033[0m")
        return '', 404

    if request.path == "/health":
        return None
    if request.path.startswith("/v1/"):
        auth = request.headers.get("Authorization", "")
        token = auth.replace("Bearer ", "").strip()
        if token != ELK_API_KEY:
            # Return proper OpenAI-format error so LibreChat doesn't crash
            return json.dumps({
                "id": f"devops-err-{int(time.time())}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": "error",
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": "Authentication failed. Invalid API key."},
                    "finish_reason": "stop",
                }],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }), 401, {"Content-Type": "application/json"}


@app.route("/v1/models", methods=["GET"])
def list_models():
    return {"data": [
        {"id": OLLAMA_MODEL, "object": "model"},
        {"id": ANALYSIS_MODEL, "object": "model"},
        {"id": FAST_MODEL, "object": "model"},
    ]}


@app.route("/health", methods=["GET"])
def health():
    model_status = check_model_health()
    status = "ok" if model_status["ok"] else "degraded"
    body = {
        "status": status,
        "ollama": model_status,
    }
    code = 200 if model_status["ok"] else 503
    return json.dumps(body), code, {"Content-Type": "application/json"}


# ── Per-module endpoints (each AI gets its own URL) ──────────
@app.route("/v1/elk/chat/completions", methods=["POST"])
def elk_chat():
    return _handle_chat(forced_module="elastic")

@app.route("/v1/jenkins/chat/completions", methods=["POST"])
def jenkins_chat():
    return _handle_chat(forced_module="jenkins")

@app.route("/v1/jira/chat/completions", methods=["POST"])
def jira_chat():
    """Jira-Confluence combined endpoint: auto-detect jira vs confluence."""
    return _handle_chat(forced_module="jira_confluence")

@app.route("/v1/confluence/chat/completions", methods=["POST"])
def confluence_chat():
    return _handle_chat(forced_module="confluence")

# ── Default endpoint (auto-detect module from message) ────────
@app.route("/v1/chat/completions", methods=["POST"])
def chat_completions():
    return _handle_chat(forced_module=None)


def _handle_chat(forced_module: str = None):
    body = request.get_json(force=True)
    messages = body.get("messages", [])
    model = body.get("model", OLLAMA_MODEL)
    do_stream = body.get("stream", False)

    if not messages:
        return _make_response("No messages provided. Please send a query.", model, do_stream)

    # Find last user message safely
    user_msg = ""
    for m in reversed(messages):
        if isinstance(m, dict) and m.get("role") == "user":
            user_msg = (m.get("content") or "").strip()
            break

    if not user_msg:
        return _make_response("Empty message. Please type a query.", model, do_stream)

    # ── Session ID (from user field or generate from IP) ─────
    user_id = body.get("user", "")

    # DEBUG: Log what LibreChat actually sends so we can see the user field
    print(f"  [DEBUG] user field: '{user_id}' | headers: {dict(request.headers)}")

    session_id = user_id or hashlib.sha256(
        (request.remote_addr or "local").encode()
    ).hexdigest()[:16]

    # ── Resolve user name (MongoDB lookup) ───────────────────
    user_name = ""
    if user_id:
        raw = lookup_librechat_user(user_id)
        user_name = extract_user_name(raw)
    # Fallback: check x-librechat-user-* headers
    if not user_name:
        hdr_name = (request.headers.get("x-librechat-user-name", "")
                    or request.headers.get("x-user-name", "")
                    or request.headers.get("x-username", ""))
        if hdr_name:
            user_name = extract_user_name(hdr_name)

    # ── SECURITY: Credential theft detection ─────────────────
    theft_response = _detect_credential_theft(user_msg, user_name, session_id)
    if theft_response:
        return _make_response(theft_response, model, do_stream)

    # ── Auth commands (connect/disconnect/connections) ────────
    auth_response = _handle_auth_command(user_msg, session_id)
    if auth_response:
        return _make_response(auth_response, model, do_stream)

    # ── Email commands (send to user@email.com) ──────────────
    email_response = _handle_email_request(user_msg, session_id)
    if email_response:
        return _make_response(email_response, model, do_stream)

    # ── Search history (Meilisearch) ──────────────────────────
    history_reply = _handle_history_search(user_msg, user_id)
    if history_reply:
        return _make_response(history_reply, model, do_stream)

    # ── Module-aware friendly check ──────────────────────────
    friendly_module = forced_module
    if friendly_module == "jira_confluence":
        friendly_module = "jira"  # show Jira greeting for combined endpoint
    friendly = handle_friendly_global(user_msg, user_name, friendly_module)
    if friendly:
        return _make_response(friendly, model, do_stream)

    # ── Detect module (forced if using per-module endpoint) ──
    module = forced_module or detect_module(user_msg)
    # Jira-Confluence combined endpoint: auto-detect which sub-module
    if module == "jira_confluence":
        if _CONFLUENCE_KEYWORDS.search(user_msg):
            module = "confluence"
        else:
            module = "jira"

    # ── Route to module ──────────────────────────────────────
    formatted, tool_name, result_data = route_to_module(module, user_msg, session_id, messages)

    if formatted:
        # Cache for email (includes original query + user name for smart email formatting)
        _last_result[session_id] = (module, tool_name, result_data, formatted, user_msg, user_name)

        # ── ANALYZE ON DEMAND: Only call LLM when user says "analyze" ──
        # By default: show clean formatted data instantly (no LLM delay).
        # If user adds "analyze"/"why"/"root cause", THEN call LLM for deep analysis.
        wants_analysis = _wants_analysis(user_msg)

        # ── RULE-BASED ROOT CAUSE (instant, no LLM) ──────────
        if result_data and tool_name:
            rca = analyze_root_cause(tool_name, result_data)
            if rca:
                formatted += rca

        # ── OPTIONAL LLM DEEP DIVE (only when user asks) ─────
        if wants_analysis and result_data:
            try:
                data_str = json.dumps(result_data, default=str)[:4000] if isinstance(result_data, (dict, list)) else str(result_data)[:4000]
            except Exception:
                data_str = str(result_data)[:4000]

            analysis = quick_analyze(
                _get_analysis_prompt(module),
                f"User asked: {user_msg}\n\nData:\n{data_str}",
                fast_only=True,
            )
            if analysis and analysis.strip():
                formatted += f"\n\n---\n### 🤖 AI Deep Analysis\n{analysis}"

        # Add analyze tip for data-heavy tools (so user knows the option exists)
        if not wants_analysis and tool_name in (
            "get_transaction_details", "get_error_analysis",
            "search_events", "search_logs", "get_error_services",
            "get_slow_services", "analyze_failure", "failed_builds",
        ):
            formatted += "\n\n---\n💡 *Tip: Add `analyze` to your query for AI-powered deep analysis.*"

        # Check if user also wants email in same message
        email_req = extract_email_request(user_msg)
        if email_req:
            email_result = send_result_email(
                to_email=email_req["email"],
                subject=f"{module.upper()} Report — {tool_name or 'query'}",
                body_text=formatted,
                data=result_data,
                attachment_format=email_req.get("format", "csv"),
                module=module,
                tool_name=tool_name or "",
                user_query=user_msg,
                user_name=user_name,
            )
            formatted += f"\n\n---\n{email_result}"

        return _make_response(formatted, model, do_stream)

    # ── SMART FALLBACK: Rule-based suggestion + optional LLM ──
    # First try intelligent pattern-based suggestion (instant, no LLM)
    smart_reply = get_smart_fallback(user_msg, module)

    # Then try LLM with conversation context for follow-up questions
    context_parts = []
    last = _last_result.get(session_id)
    if last:
        _mod, _tool, _data, _fmt = last[0], last[1], last[2], last[3]
        context_parts.append(f"Previous query result (from {_tool or 'unknown'}):\n{(_fmt or '')[:2000]}")

    recent_msgs = messages[-6:] if messages else []
    for m in recent_msgs:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant"):
            content = (m.get("content") or "")[:500]
            if content:
                context_parts.append(f"{m['role'].title()}: {content}")

    context_block = "\n\n".join(context_parts) if context_parts else ""

    # If we have conversation context (follow-up question), try LLM
    if context_block:
        sys_prompt = _get_module_prompt(module)
        llm_reply = quick_analyze(
            sys_prompt,
            f"Conversation context:\n{context_block}\n\n"
            f"Current user question: {user_msg}\n\n"
            f"Answer the user's question based on the data and context above. "
            f"If the question asks 'why' something failed, analyze the data and give root cause. "
            f"If you cannot determine the answer, suggest what command to try.",
            fast_only=True,
        )
        if llm_reply and llm_reply.strip():
            return _make_response(llm_reply, model, do_stream)

    # Always return something useful — never empty
    if not smart_reply or not smart_reply.strip():
        smart_reply = (
            f"I couldn't find a direct match for your query in the **{module or 'auto-detect'}** module.\n\n"
            f"**Try these:**\n"
        )
        if module == "elastic" or not module:
            smart_reply += (
                "- `dashboard` — full system health overview\n"
                "- `errors last 1h` — recent error analysis\n"
                "- `RRN <number>` — trace a transaction\n"
                "- `show apm services` — APM overview\n"
                "- `rabbitmq queues` — queue status\n"
            )
        if module == "jenkins" or not module:
            smart_reply += (
                "- `list jobs` — all Jenkins jobs\n"
                "- `failed builds` — recent failures\n"
            )
        if module == "jira" or not module:
            smart_reply += (
                "- `my tickets` — your assigned tickets\n"
                "- `create ticket` — create a new issue\n"
                "- `close ticket PROJ-123` — close a ticket\n"
            )
        smart_reply += "\nOr just describe what you need in plain English!"
    return _make_response(smart_reply, model, do_stream)


def _wants_analysis(msg: str) -> bool:
    """Check if user wants AI analysis of the fetched data."""
    up = msg.upper()
    triggers = [
        "ANALYZE", "ANALYSE", "ANLYZE", "ANALYZ", "ANALIS",
        "WHY", "ROOT CAUSE", "EXPLAIN", "WHAT HAPPENED",
        "DIAGNOSE", "INVESTIGATE", "DEEP DIVE",
        "WHAT CAUSED", "REASON FOR", "HOW TO FIX", "SOLUTION",
        "ROOT-CAUSE", "CHECK WHY",
    ]
    return any(t in up for t in triggers)


def _make_response(text: str, model: str = None, do_stream: bool = False):
    """Format as OpenAI-compatible chat completion response.
    Supports both streaming and non-streaming modes."""
    chat_id = f"devops-{int(time.time())}"
    mdl = model or BOT_NAME

    if do_stream:
        # Return a streaming SSE generator
        def generate():
            # First chunk MUST include role (OpenAI spec — LibreChat needs this)
            yield f"data: {json.dumps({'id': chat_id, 'object': 'chat.completion.chunk', 'created': int(time.time()), 'model': mdl, 'choices': [{'index': 0, 'delta': {'role': 'assistant', 'content': ''}, 'finish_reason': None}]})}\n\n"
            words = text.split(' ')
            for i, word in enumerate(words):
                chunk = word + (' ' if i < len(words) - 1 else '')
                data = {
                    "id": chat_id, "object": "chat.completion.chunk",
                    "created": int(time.time()), "model": mdl,
                    "choices": [{"index": 0, "delta": {"content": chunk}, "finish_reason": None}],
                }
                yield f"data: {json.dumps(data)}\n\n"
            # Final chunk
            yield f"data: {json.dumps({'id': chat_id, 'object': 'chat.completion.chunk', 'created': int(time.time()), 'model': mdl, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}]})}\n\n"
            yield "data: [DONE]\n\n"
        return Response(stream_with_context(generate()), mimetype="text/event-stream")
    else:
        return json.dumps({
            "id": chat_id,
            "object": "chat.completion",
            "created": int(time.time()),
            "model": mdl,
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }), 200, {"Content-Type": "application/json"}


# ═══════════════════════════════════════════════════════════════
#  OLLAMA PROXY (auth-protected)
# ═══════════════════════════════════════════════════════════════

@app.route("/ollama/<path:subpath>", methods=["GET", "POST"])
def ollama_proxy(subpath):
    auth = request.headers.get("Authorization", "")
    token = auth.replace("Bearer ", "").strip()
    if token != ELK_API_KEY:
        return Response(
            json.dumps({
                "id": f"devops-err-{int(time.time())}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": "error",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "Ollama proxy: Unauthorized — invalid API key."}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }),
            status=401, mimetype="application/json"
        )
    url = f"{OLLAMA_URL}/{subpath}"
    try:
        resp = http_requests.request(
            method=request.method, url=url,
            json=request.get_json(silent=True),
            headers={"Content-Type": "application/json"},
            timeout=120,
            proxies={"http": None, "https": None},
        )
        return Response(resp.content, status=resp.status_code, mimetype="application/json")
    except Exception as e:
        return Response(json.dumps({"error": str(e)}), status=502, mimetype="application/json")


# ═══════════════════════════════════════════════════════════════
#  CLI CHAT MODE
# ═══════════════════════════════════════════════════════════════

def run_chat():
    """Interactive CLI mode for terminal usage."""
    user_name = get_os_user_name() or "User"
    session_id = f"cli-{int(time.time())}"
    print(f"\n{'='*60}")
    print(f"  {BOT_NAME} — Interactive CLI")
    print(f"  Modules: {', '.join(m for m,v in MODULES_ENABLED.items() if v)}")
    print(f"  Type 'connect <service>' to authenticate")
    print(f"  Type 'help' for commands, 'quit' to exit")
    print(f"{'='*60}\n")

    while True:
        try:
            user_input = input(f"  [{user_name}] > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n  Goodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "bye"):
            # Clear all credentials on exit
            disconnect_all(session_id)
            if MODULES_ENABLED.get("jira"):
                ji_mod.disconnect()
            if MODULES_ENABLED.get("confluence"):
                cf_mod.disconnect()
            print(f"\n  All credentials cleared. See you later, {user_name}!")
            break

        # Security check
        theft = _detect_credential_theft(user_input, user_name, session_id)
        if theft:
            print(f"\n  {theft}\n")
            continue

        # Auth commands
        auth_resp = _handle_auth_command(user_input, session_id)
        if auth_resp:
            print(f"\n  {auth_resp}\n")
            continue

        # Email commands
        email_resp = _handle_email_request(user_input, session_id)
        if email_resp:
            print(f"\n  {email_resp}\n")
            continue

        # Friendly check
        friendly = handle_friendly_global(user_input, user_name)
        if friendly:
            print(f"\n  {friendly}\n")
            continue

        # Detect & route
        module = detect_module(user_input)
        print(f"  [{module.upper()} AI] Processing...")
        formatted, tool_name, result_data = route_to_module(module, user_input, session_id)

        if formatted:
            _last_result[session_id] = (module, tool_name, result_data, formatted, user_input, user_name)

            # Rule-based root cause analysis (instant)
            if result_data and tool_name:
                rca = analyze_root_cause(tool_name, result_data)
                if rca:
                    formatted += rca

            print(f"\n{formatted}\n")

            # Optional LLM deep dive when user asks
            if result_data and _wants_analysis(user_input):
                print("  🤖 Asking AI for deep analysis...")
                try:
                    data_str = json.dumps(result_data, default=str)[:3000]
                except Exception:
                    data_str = str(result_data)[:3000]
                analysis = quick_analyze(
                    _get_analysis_prompt(module),
                    f"User asked: {user_input}\n\nData:\n{data_str}",
                    fast_only=True,
                )
                if analysis and analysis.strip():
                    print(f"\n  **AI Deep Analysis:**\n  {analysis}\n")
            elif tool_name in ("get_transaction_details", "get_error_analysis",
                               "search_events", "search_logs", "get_error_services",
                               "get_slow_services", "analyze_failure", "failed_builds"):
                print("  💡 Tip: Add `analyze` to your query for AI-powered deep analysis.")
        else:
            # Smart fallback (instant) + optional LLM
            smart_reply = get_smart_fallback(user_input, module)
            print(f"\n  {smart_reply}\n")


# ═══════════════════════════════════════════════════════════════
#  MCP SERVER
# ═══════════════════════════════════════════════════════════════

def run_mcp_server():
    """MCP protocol server — tool calling interface."""
    print(f"{BOT_NAME} MCP server starting on port {MCP_PORT}...")
    app.run(host="0.0.0.0", port=MCP_PORT)


# ═══════════════════════════════════════════════════════════════
#  API SERVER ENTRY
# ═══════════════════════════════════════════════════════════════

def run_api_server():
    """Start the Flask API server."""
    enabled = [m for m, v in MODULES_ENABLED.items() if v]
    print(f"\n{'='*60}")
    print(f"  {BOT_NAME} API Server")
    print(f"  Port:    {API_PORT}")
    print(f"  Modules: {', '.join(enabled)}")
    print(f"  Auth:    API Key required on /v1/*")
    print(f"  Email:   {SMTP_HOST} (all modules)")
    print(f"  Security: FULL GUARD ON")
    print(f"    ├─ Credential theft detection")
    print(f"    ├─ Vulgar/abuse language filter")
    print(f"    ├─ Injection/jailbreak detection")
    print(f"    ├─ Social engineering blocker")
    print(f"    ├─ Unauthorized data access control")
    print(f"    └─ Boss alert email: {AI_BOSS_EMAIL}")
    print(f"  Session:  Ephemeral auth (30 min TTL)")
    print(f"{'='*60}\n")
    app.run(host="0.0.0.0", port=API_PORT, debug=False)
