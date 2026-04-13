"""
mailer.py — SMTP Email Service for DevOps AI
================================================
Sends query results as plain text, CSV, or Excel attachment
to any email address the user specifies.

SMTP: smtp.your-provider.com:587 (TLS)
From: devops@your-domain.com

Usage:
    from email_service.mailer import send_result_email
    send_result_email("user@example.com", "ELK Report", body_text, csv_data)
"""

import csv
import io
import json
import smtplib
import socket
import re
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from datetime import datetime

from config import SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, BOT_NAME
from config import SMTP_PROXY_HOST, SMTP_PROXY_PORT


# ── SMTP over HTTP CONNECT proxy ────────────────────────────

def _connect_via_proxy(target_host: str, target_port: int, timeout: int = 30) -> socket.socket:
    """Open a TCP tunnel to target via HTTP CONNECT proxy."""
    sock = socket.create_connection((SMTP_PROXY_HOST, SMTP_PROXY_PORT), timeout=timeout)
    connect_req = (
        f"CONNECT {target_host}:{target_port} HTTP/1.1\r\n"
        f"Host: {target_host}:{target_port}\r\n"
        f"\r\n"
    )
    sock.sendall(connect_req.encode())
    sock.settimeout(timeout)
    response = b""
    while b"\r\n\r\n" not in response:
        chunk = sock.recv(4096)
        if not chunk:
            raise ConnectionError("Proxy closed connection before completing CONNECT")
        response += chunk
    status_line = response.split(b"\r\n")[0].decode()
    if "200" not in status_line:
        sock.close()
        raise ConnectionError(f"Proxy refused CONNECT tunnel: {status_line}")
    return sock


class _ProxySMTP(smtplib.SMTP):
    """SMTP client that routes through the corporate HTTP CONNECT proxy."""

    def _get_socket(self, host, port, timeout):
        return _connect_via_proxy(host, port, timeout)


def _get_smtp_connection(timeout: int = 30) -> smtplib.SMTP:
    """Return a connected & authenticated SMTP session (via proxy)."""
    server = _ProxySMTP(SMTP_HOST, SMTP_PORT, timeout=timeout)
    server.ehlo()
    server.starttls()
    server.ehlo()
    server.login(SMTP_USER, SMTP_PASSWORD)
    return server


# ── Module-specific email templates ──────────────────────────

_MODULE_HEADERS = {
    "elastic": "🔍 ELK / Elasticsearch Report",
    "jenkins": "⚙️ Jenkins CI/CD Report",
    "jira":    "📋 Jira Project Report",
    "confluence": "📚 Confluence Documentation Report",
    "security": "🛡 Security Alert",
}

_MODULE_FOOTERS = {
    "elastic": (
        "This report was generated from your live Elasticsearch/APM cluster.\n"
        "Data includes: APM services, transactions, errors, logs, uptime, and host metrics.\n"
        "For follow-up queries, use the DevOps Assistant chat."
    ),
    "jenkins": (
        "This report was generated from your Jenkins CI/CD server.\n"
        "Data includes: build status, job history, pipeline results, and failure analysis.\n"
        "For follow-up queries, use the DevOps Assistant chat."
    ),
    "jira": (
        "This report was generated from your Jira project tracker.\n"
        "Data includes: tickets, sprints, boards, project health, and issue search results.\n"
        "For follow-up queries, use the DevOps Assistant chat."
    ),
    "confluence": (
        "This report was generated from your Confluence knowledge base.\n"
        "Data includes: pages, spaces, search results, and documentation content.\n"
        "For follow-up queries, use the DevOps Assistant chat."
    ),
    "security": (
        "This is an automated security alert from the DevOps AI system.\n"
        "If you believe this is in error, contact the AI administrator."
    ),
}


def _build_smart_subject(module: str, tool_name: str, user_query: str) -> str:
    """Generate a descriptive email subject based on module, tool, and user query."""
    header = _MODULE_HEADERS.get(module, f"📊 {module.upper()} Report")

    # Map tool names to human-readable subjects
    tool_subjects = {
        # Elastic
        "get_apm_overview": "APM Service Overview",
        "get_service_detail": "Service Detail (Latency & Errors)",
        "get_error_analysis": "Error Analysis Report",
        "search_logs": "Log Search Results",
        "get_transaction_details": "Transaction Trace",
        "get_uptime_status": "Uptime / Health Check",
        "get_host_metrics": "Host Metrics (CPU/Memory/Disk)",
        "get_throughput_summary": "Throughput Summary (RPM)",
        "get_slow_services": "Slow Services Report",
        "get_error_services": "Error-Prone Services",
        "get_security_alerts": "Security Alerts",
        "list_indices": "Elasticsearch Indices",
        "run_esql": "Custom ES|QL Query Results",
        "search_events": "Transaction Event Search",
        "dashboard": "System Health Dashboard",
        # Jenkins
        "list_jobs": "Jenkins Jobs Overview",
        "get_job_builds": "Build History",
        "get_build_console": "Build Console Output",
        "get_failed_builds": "Failed Builds Report",
        "trigger_build": "Build Triggered",
        "analyze_failure": "Build Failure Analysis",
        "jenkins_dashboard": "Jenkins Health Dashboard",
        "list_nodes": "Jenkins Nodes/Agents",
        "get_queue": "Build Queue Status",
        # Jira
        "get_issue": "Jira Issue Details",
        "search_issues": "Jira Search Results",
        "get_my_issues": "My Jira Issues",
        "get_active_sprint": "Active Sprint Status",
        "get_sprint_issues": "Sprint Issues",
        "list_projects": "Jira Projects",
        "get_project_status": "Project Status Breakdown",
        "get_boards": "Jira Boards",
        # Confluence
        "search_content": "Confluence Search Results",
        "get_page": "Confluence Page Content",
        "list_spaces": "Confluence Spaces",
        "get_space_pages": "Space Pages",
        "get_recent_pages": "Recently Modified Pages",
    }

    tool_desc = tool_subjects.get(tool_name, tool_name or "Query Result")

    # Shorten user query for subject (max 60 chars)
    short_query = user_query[:60].strip() if user_query else ""
    if short_query:
        return f"{header} — {tool_desc} ({short_query})"
    return f"{header} — {tool_desc}"


def _build_smart_body(
    module: str,
    tool_name: str,
    user_query: str,
    formatted_result: str,
    user_name: str = "",
) -> str:
    """Build a well-formatted email body with context, result, and footer."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header = _MODULE_HEADERS.get(module, f"📊 {module.upper()} Report")
    footer = _MODULE_FOOTERS.get(module, "Generated by DevOps Assistant.")

    # Greeting
    greeting = f"Hi {user_name}," if user_name else "Hi,"

    body = (
        f"{header}\n"
        f"{'=' * len(header)}\n\n"
        f"{greeting}\n\n"
        f"Here are the results for your query:\n"
        f"  > \"{user_query}\"\n\n"
        f"Generated at: {timestamp}\n"
        f"Module: {module.upper()}\n"
        f"Tool: {tool_name or 'general query'}\n\n"
        f"{'─' * 60}\n"
        f"RESULTS\n"
        f"{'─' * 60}\n\n"
        f"{formatted_result}\n\n"
        f"{'─' * 60}\n\n"
        f"{footer}\n\n"
        f"---\n"
        f"Generated by {BOT_NAME}\n"
        f"Timestamp: {timestamp}\n"
        f"This is an automated email. Do not reply."
    )
    return body


def send_result_email(
    to_email: str,
    subject: str,
    body_text: str,
    data: dict | list | None = None,
    attachment_format: str = "csv",
    module: str = "",
    tool_name: str = "",
    user_query: str = "",
    user_name: str = "",
) -> str:
    """
    Send an email with optional CSV/JSON attachment.
    Now with smart module-aware formatting.

    Args:
        to_email:  Recipient email address
        subject:   Email subject line (overridden by smart subject if tool_name given)
        body_text: Plain text body (the formatted markdown result)
        data:      Raw data dict/list to attach as CSV or JSON
        attachment_format: "csv" or "json"
        module:    Which AI module generated this (elastic/jenkins/jira/confluence)
        tool_name: The tool that was called (for smart subject/body)
        user_query: Original user query (for context in the email)
        user_name: Name of requesting user (for greeting)

    Returns:
        Success/error message string
    """
    if not _is_valid_email(to_email):
        return f"❌ Invalid email address: `{to_email}`. Please provide a valid email."

    try:
        # ── Smart subject & body ─────────────────────────────
        if tool_name or user_query:
            subject = _build_smart_subject(module, tool_name, user_query)
            full_body = _build_smart_body(module, tool_name, user_query, body_text, user_name)
        else:
            # Fallback to simple format
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            full_body = (
                f"{body_text}\n\n"
                f"---\n"
                f"Generated by {BOT_NAME}"
                f"{f' ({module.upper()} module)' if module else ''}\n"
                f"Timestamp: {timestamp}\n"
                f"This is an automated email. Do not reply."
            )

        msg = MIMEMultipart()
        msg["From"] = f"{BOT_NAME} <{SMTP_USER}>"
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(full_body, "plain", "utf-8"))

        # ── Attachment ───────────────────────────────────────
        if data:
            if attachment_format == "csv":
                csv_bytes = _data_to_csv(data)
                if csv_bytes:
                    part = MIMEBase("application", "octet-stream")
                    part.set_payload(csv_bytes)
                    encoders.encode_base64(part)
                    fname = f"devops_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
                    part.add_header("Content-Disposition", f"attachment; filename={fname}")
                    msg.attach(part)
            else:
                json_str = json.dumps(data, indent=2, default=str)
                part = MIMEText(json_str, "plain", "utf-8")
                fname = f"devops_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
                part.add_header("Content-Disposition", f"attachment; filename={fname}")
                msg.attach(part)

        # ── Send via SMTP TLS (through proxy) ────────────────
        with _get_smtp_connection() as server:
            server.sendmail(SMTP_USER, to_email, msg.as_string())

        module_label = f" ({module.upper()})" if module else ""
        attach_label = f" with {attachment_format.upper()} attachment" if data else ""
        return (
            f"✅ **Email sent successfully!**\n"
            f"- **To:** `{to_email}`\n"
            f"- **Subject:** {subject}\n"
            f"- **Module:** {module.upper() or 'General'}{attach_label}\n"
        )

    except smtplib.SMTPAuthenticationError:
        return "SMTP authentication failed. Please contact admin."
    except smtplib.SMTPRecipientsRefused:
        return f"Email rejected for `{to_email}`. Please verify the address."
    except smtplib.SMTPException as e:
        return f"Email delivery failed: {e}"
    except Exception as e:
        return f"Failed to send email: {e}"


def _data_to_csv(data) -> bytes | None:
    """Convert dict/list data to CSV bytes."""
    try:
        buf = io.StringIO()
        writer = None

        if isinstance(data, list):
            # List of dicts → CSV rows
            rows = data
            if rows and isinstance(rows[0], dict):
                headers = list(rows[0].keys())
                writer = csv.DictWriter(buf, fieldnames=headers)
                writer.writeheader()
                for row in rows:
                    writer.writerow({k: str(v) for k, v in row.items()})
            else:
                writer = csv.writer(buf)
                for row in rows:
                    writer.writerow([str(row)])

        elif isinstance(data, dict):
            # Single dict → key-value pairs
            # Check if it contains a list (common pattern)
            for key, val in data.items():
                if isinstance(val, list) and val and isinstance(val[0], dict):
                    headers = list(val[0].keys())
                    writer = csv.DictWriter(buf, fieldnames=headers)
                    writer.writeheader()
                    for row in val:
                        writer.writerow({k: str(v) for k, v in row.items()})
                    break
            else:
                writer = csv.writer(buf)
                writer.writerow(["Key", "Value"])
                for k, v in data.items():
                    writer.writerow([str(k), str(v)])

        return buf.getvalue().encode("utf-8")
    except Exception:
        return None


def _is_valid_email(email: str) -> bool:
    """Basic email validation."""
    return bool(re.match(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$", email))


def extract_email_request(msg: str) -> dict | None:
    """
    Parse user message for email intent.
    Returns {"email": "user@x.com", "format": "csv"|"json"} or None.

    Patterns:
      - "send to user@example.com"
      - "email this to user@example.com"
      - "mail results to user@example.com as csv"
      - "send email user@example.com"
      - "send this details to user@example.com"
      - "forward report to user@example.com"
      - "share this with user@example.com"
      - "send to user@example.com as json"
    """
    patterns = [
        # "send/email/mail/forward/share ... to user@x.com"
        r"(?:send|email|mail|forward|share)\s+(?:this\s+|it\s+|results?\s+|report\s+|details?\s+|data\s+|the\s+|above\s+)?(?:to\s+|with\s+)?([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})",
        # "user@x.com send/email/mail"
        r"([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})\s+(?:send|email|mail|please)",
        # just an email after "send to" anywhere in the message
        r"(?:send|email|mail)\s+.*?([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})",
    ]
    for pat in patterns:
        m = re.search(pat, msg, re.IGNORECASE)
        if m:
            fmt = "csv"
            if re.search(r"\bjson\b", msg, re.IGNORECASE):
                fmt = "json"
            return {"email": m.group(1), "format": fmt}
    return None


# ═══════════════════════════════════════════════════════════════
#  AI BOSS ALERT — Notify admin of unauthorized access attempts
# ═══════════════════════════════════════════════════════════════

def send_boss_alert(
    boss_email: str,
    module: str,
    action: str,
    user_display: str,
    username: str,
    detail: str,
) -> str:
    """
    Send an alert email to the AI Boss when a user attempts an unauthorized action.

    Args:
        boss_email: Admin email to receive the alert
        module:     Which module (jira/jenkins/elastic/confluence)
        action:     What the user tried to do
        user_display: Display name of the user
        username:   Login username
        detail:     Extra context (ticket key, query, etc.)

    Returns:
        Success/error message string
    """
    if not boss_email or not _is_valid_email(boss_email):
        return "Boss email not configured."

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    subject = f"🛡 Access Alert — {module.upper()} — {action} by {user_display}"

    body = (
        f"🛡 DevOps AI — Unauthorized Access Attempt\n"
        f"{'=' * 50}\n\n"
        f"Timestamp : {timestamp}\n"
        f"Module    : {module.upper()}\n"
        f"Action    : {action}\n"
        f"User      : {user_display} ({username})\n\n"
        f"Detail:\n"
        f"  {detail}\n\n"
        f"{'─' * 50}\n"
        f"The user was blocked from performing this action.\n"
        f"If this request is legitimate, please grant access manually.\n\n"
        f"---\n"
        f"Automated alert from {BOT_NAME}\n"
        f"This is an automated email. Do not reply."
    )

    try:
        msg = MIMEMultipart()
        msg["From"] = f"{BOT_NAME} <{SMTP_USER}>"
        msg["To"] = boss_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain", "utf-8"))

        with _get_smtp_connection() as server:
            server.sendmail(SMTP_USER, boss_email, msg.as_string())

        return f"Alert sent to AI Boss ({boss_email})"
    except Exception as e:
        return f"Failed to send boss alert: {e}"
