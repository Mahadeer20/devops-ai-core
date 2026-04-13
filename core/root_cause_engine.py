"""
root_cause_engine.py — Rule-Based Root Cause Analysis
======================================================
Multi-signal correlation engine that detects root causes WITHOUT any LLM.
Works instantly on any hardware — zero latency, zero hallucination.

Coverage:
  - Transaction failures → DB errors, timeouts, connection issues
  - APM anomalies → P95 spikes, error rate correlations, cascading failures
  - Infrastructure → CPU/memory/disk pressure → service degradation
  - RabbitMQ → queue depth, idle connections, consumer starvation
  - Cross-signal → errors + host pressure, latency + errors, queue + consumer
"""

import json
import re


# ══════════════════════════════════════════════════════════════
# ROOT CAUSE RULE DEFINITIONS
# ══════════════════════════════════════════════════════════════

_ORACLE_CODES = {
    "ORA-00001": ("Unique constraint violation", "Duplicate key insert — check if transaction was already processed (replay/retry)"),
    "ORA-00060": ("Deadlock detected", "Two sessions locking same rows — check concurrent batch jobs or retry logic"),
    "ORA-00942": ("Table or view does not exist", "Missing table — check if migration ran or schema name is correct"),
    "ORA-01400": ("Cannot insert NULL", "Required column is NULL — check input mapping/validation"),
    "ORA-01403": ("No data found", "SELECT returned 0 rows — expected record doesn't exist, check data flow upstream"),
    "ORA-01422": ("Exact fetch returns more than 1 row", "Query expected 1 row but got multiple — add WHERE filter or use LIMIT"),
    "ORA-01438": ("Value larger than specified precision", "Numeric overflow — input number has too many digits for column"),
    "ORA-01555": ("Snapshot too old", "Long query + UNDO exhaustion — increase UNDO tablespace or optimize query"),
    "ORA-01653": ("Unable to extend table", "Tablespace full — add datafile or enable autoextend"),
    "ORA-02291": ("Integrity constraint violated - parent key not found", "FK violation — referenced record doesn't exist, check insert order"),
    "ORA-04031": ("Unable to allocate shared memory", "SGA exhausted — shared pool fragmentation, restart or increase SGA"),
    "ORA-06502": ("PL/SQL numeric or value error", "Data type mismatch — VARCHAR too small, NUMBER overflow, or NULL in arithmetic"),
    "ORA-12154": ("TNS could not resolve connect identifier", "Database alias not found — check tnsnames.ora or connection string"),
    "ORA-12170": ("TNS connect timeout", "DB connection timeout — network issue or DB listener not responding"),
    "ORA-12516": ("TNS listener could not find available handler", "All DB connections used — increase max sessions or connection pool"),
    "ORA-12541": ("TNS no listener", "DB listener is down — restart Oracle listener"),
    "ORA-12899": ("Value too large for column", "String too long — input exceeds column VARCHAR2 size"),
    "ORA-20000": ("Application-defined error", "Custom PL/SQL exception — check stored procedure error handling logic"),
}

_ERROR_PATTERNS = {
    # Connection issues
    r"(?i)connection\s*refused": {
        "cause": "Downstream service is not accepting connections",
        "fix": "Check if the target service is running. Verify port is open: `netstat -tlnp | grep <port>`",
        "severity": "CRITICAL",
    },
    r"(?i)connection\s*(?:timed?\s*out|timeout)": {
        "cause": "Network timeout reaching downstream service",
        "fix": "Check network connectivity, firewall rules, and target service health. May need to increase timeout or check load balancer",
        "severity": "HIGH",
    },
    r"(?i)socket\s*(?:closed|reset|broken)": {
        "cause": "Connection forcibly closed by remote end",
        "fix": "Target service crashed or killed the connection. Check target service logs and resource usage",
        "severity": "HIGH",
    },
    r"(?i)connection\s*pool\s*(?:exhausted|empty|full)": {
        "cause": "All connections in the pool are in use",
        "fix": "Increase pool size, check for connection leaks (connections not returned), or reduce concurrent load",
        "severity": "HIGH",
    },
    # SSL/TLS
    r"(?i)PKIX|certificate|CertPath|SSL|TLS\s*handshake": {
        "cause": "SSL/TLS certificate issue — untrusted, expired, or hostname mismatch",
        "fix": "Import the certificate into the Java truststore: `keytool -importcert -file cert.pem -keystore cacerts`",
        "severity": "HIGH",
    },
    # Java errors
    r"(?i)NullPointer(?:Exception)?": {
        "cause": "Code tried to use a null reference — missing data or uninitialized object",
        "fix": "Check the stack trace for the exact line. Add null checks for the failing object. Common: missing config, empty DB result",
        "severity": "MEDIUM",
    },
    r"(?i)OutOfMemory(?:Error)?": {
        "cause": "JVM heap exhausted — application consuming too much memory",
        "fix": "Increase heap (`-Xmx`), check for memory leaks (HashMap growing unchecked, unclosed streams), or add GC logging",
        "severity": "CRITICAL",
    },
    r"(?i)StackOverflow(?:Error)?": {
        "cause": "Infinite recursion or deeply nested call chain",
        "fix": "Check for circular references in code. Add recursion depth limit. Increase stack size (`-Xss`) as temporary fix",
        "severity": "HIGH",
    },
    r"(?i)ClassNotFound|NoClassDefFound": {
        "cause": "Missing dependency/JAR file",
        "fix": "Check classpath. Verify the JAR is deployed. Common after upgrade — dependency version conflict",
        "severity": "HIGH",
    },
    r"(?i)(?:Kafka|kafka).*(?:lag|timeout|offset|rebalance)": {
        "cause": "Kafka consumer is lagging or disconnected from broker",
        "fix": "Check consumer group status: `kafka-consumer-groups --describe`. Verify broker health",
        "severity": "HIGH",
    },
    # HTTP errors
    r"(?i)(?:status|HTTP)\s*(?:code\s*)?502": {
        "cause": "Bad Gateway — upstream server returned invalid response",
        "fix": "Check the upstream service (behind load balancer/proxy). Common: service crashed or JVM GC pause",
        "severity": "CRITICAL",
    },
    r"(?i)(?:status|HTTP)\s*(?:code\s*)?503": {
        "cause": "Service Unavailable — server overloaded or in maintenance",
        "fix": "Check service health, resource usage, and if deployment is in progress",
        "severity": "CRITICAL",
    },
    r"(?i)(?:status|HTTP)\s*(?:code\s*)?504": {
        "cause": "Gateway Timeout — backend took too long to respond",
        "fix": "Check backend latency, DB queries, connection pool. Increase timeout on proxy/LB if latency is expected",
        "severity": "HIGH",
    },
    r"(?i)(?:status|HTTP)\s*(?:code\s*)?500": {
        "cause": "Internal Server Error — unhandled exception in application",
        "fix": "Check application logs for the stack trace. This is a code-level bug or unhandled edge case",
        "severity": "HIGH",
    },
    # Duplicate/replay
    r"(?i)(?:duplicate|already\s*processed|already\s*exists)": {
        "cause": "Duplicate transaction — same data submitted twice",
        "fix": "Check if retry mechanism is re-sending. Implement idempotency key. Verify dedup logic",
        "severity": "MEDIUM",
    },
    r"(?i)INVALID_TID|terminal.*not.*registered": {
        "cause": "Terminal ID not registered in the system",
        "fix": "Register the TID in admin panel. May be a new terminal or TID was deactivated",
        "severity": "MEDIUM",
    },
}

# Severity scoring
_SEVERITY_ORDER = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "HEALTHY": 0}


# ══════════════════════════════════════════════════════════════
# PUBLIC API
# ══════════════════════════════════════════════════════════════

def analyze_root_cause(tool_name: str, raw_json: str) -> str:
    """
    Rule-based root cause analysis.
    Returns markdown analysis or empty string if data is healthy.
    """
    try:
        data = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
    except (json.JSONDecodeError, TypeError):
        return ""
    if isinstance(data, dict) and "error" in data:
        return ""

    findings = []

    # Dispatch to specialized analyzers
    if tool_name == "get_transaction_details":
        findings = _analyze_transactions(data)
    elif tool_name in ("get_error_analysis", "get_error_services"):
        findings = _analyze_errors(data, tool_name)
    elif tool_name in ("get_slow_services", "get_apm_overview"):
        findings = _analyze_latency(data, tool_name)
    elif tool_name == "get_service_detail":
        findings = _analyze_service(data)
    elif tool_name == "get_uptime_status":
        findings = _analyze_uptime(data)
    elif tool_name == "get_host_metrics":
        findings = _analyze_hosts(data)
    elif tool_name in ("search_events", "search_logs"):
        findings = _analyze_logs(data, tool_name)
    elif tool_name == "get_throughput":
        findings = _analyze_throughput(data)
    elif tool_name == "dashboard":
        findings = _analyze_dashboard(data)
    elif tool_name == "get_rabbitmq_overview":
        findings = _analyze_rmq_overview(data)
    elif tool_name == "get_rabbitmq_connections":
        findings = _analyze_rmq_connections(data)
    elif tool_name == "get_rabbitmq_queues":
        findings = _analyze_rmq_queues(data)
    elif tool_name == "get_rabbitmq_node_health":
        findings = _analyze_rmq_nodes(data)

    if not findings:
        return ""

    # Sort by severity and build markdown
    findings.sort(key=lambda f: _SEVERITY_ORDER.get(f.get("severity", "LOW"), 0), reverse=True)
    overall_severity = findings[0]["severity"]

    sev_icons = {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡", "LOW": "🟢", "HEALTHY": "✅"}
    md = f"\n\n---\n### 🧠 Root Cause Analysis\n"
    md += f"**Severity: {sev_icons.get(overall_severity, '❓')} {overall_severity}**\n\n"

    for i, f in enumerate(findings, 1):
        icon = sev_icons.get(f["severity"], "❓")
        md += f"**{i}. {icon} {f['title']}**\n"
        md += f"- **Root Cause:** {f['cause']}\n"
        md += f"- **Fix:** {f['fix']}\n"
        if f.get("detail"):
            md += f"- **Detail:** {f['detail']}\n"
        md += "\n"

    if len(findings) > 1:
        md += "**Priority:** Fix in the order listed above (highest severity first).\n"

    return md


# ══════════════════════════════════════════════════════════════
# SPECIALIZED ANALYZERS
# ══════════════════════════════════════════════════════════════

def _analyze_transactions(data: dict) -> list:
    """Analyze RRN/TID/MID transaction lookup results."""
    findings = []
    txns = data.get("transactions", [data]) if "transactions" in data else [data]
    failures = [t for t in txns if t.get("status") == "FAILURE"]

    if not failures:
        return []

    for t in failures:
        db_resp = str(t.get("db_response", "") or "")
        snippet = str(t.get("message_snippet", "") or "")
        err_reason = str(t.get("error_reason", "") or "")
        combined = f"{db_resp} {snippet} {err_reason}"
        dest = t.get("destination", "unknown")
        event = t.get("event", "unknown")

        # Check Oracle error codes
        ora_match = re.search(r"(ORA-\d{5})", combined)
        if ora_match:
            code = ora_match.group(1)
            info = _ORACLE_CODES.get(code, ("Oracle database error", "Check Oracle alert log and stored procedure"))
            findings.append({
                "severity": "HIGH",
                "title": f"Oracle Error {code} on destination `{dest}`",
                "cause": info[0],
                "fix": info[1],
                "detail": f"Event: `{event}`, DB Response: `{db_resp[:120]}`",
            })
            continue

        # Check error patterns
        matched = False
        for pattern, info in _ERROR_PATTERNS.items():
            if re.search(pattern, combined):
                findings.append({
                    "severity": info["severity"],
                    "title": f"{info['cause'][:50]} → destination `{dest}`",
                    "cause": info["cause"],
                    "fix": info["fix"],
                    "detail": f"Event: `{event}`",
                })
                matched = True
                break

        if not matched and (db_resp or err_reason):
            # Generic failure with some info
            findings.append({
                "severity": "MEDIUM",
                "title": f"Transaction failed on `{dest}` — event `{event}`",
                "cause": f"Destination returned error: `{(db_resp or err_reason)[:100]}`",
                "fix": f"Check logs on `{dest}` service for this transaction. Verify the input data format and destination availability",
                "detail": None,
            })

    # Check if multiple failures hit same destination → systemic issue
    dest_counts = {}
    for t in failures:
        d = t.get("destination", "unknown")
        dest_counts[d] = dest_counts.get(d, 0) + 1
    for dest, count in dest_counts.items():
        if count >= 2:
            findings.insert(0, {
                "severity": "CRITICAL",
                "title": f"Systemic failure: {count} transactions failed on `{dest}`",
                "cause": "Multiple transactions hitting the same error on one destination indicates a service-level issue, not a single bad transaction",
                "fix": f"Investigate `{dest}` directly — check its logs, DB connectivity, and service health before processing more transactions",
                "detail": None,
            })

    return findings


def _analyze_errors(data: dict, tool_name: str) -> list:
    """Analyze error analysis / error services results."""
    findings = []

    if tool_name == "get_error_analysis":
        errors = data.get("top_errors", [])
        if not errors:
            return []

        total = sum(e.get("count", 0) or 0 for e in errors)
        services_hit = len(set(e.get("service.name", "") for e in errors if e.get("service.name")))

        for e in errors[:5]:
            etype = str(e.get("error.exception.type", ""))
            emsg = str(e.get("error.exception.message", ""))
            svc = e.get("service.name", "unknown")
            count = e.get("count", 0) or 0
            combined = f"{etype} {emsg}"

            ora_match = re.search(r"(ORA-\d{5})", combined)
            if ora_match:
                code = ora_match.group(1)
                info = _ORACLE_CODES.get(code, ("Oracle DB error", "Check stored procedure and data flow"))
                findings.append({
                    "severity": "HIGH" if count > 50 else "MEDIUM",
                    "title": f"`{svc}`: {code} — {count} occurrences",
                    "cause": info[0],
                    "fix": info[1],
                    "detail": f"Message: `{emsg[:100]}`",
                })
                continue

            for pattern, info in _ERROR_PATTERNS.items():
                if re.search(pattern, combined):
                    findings.append({
                        "severity": info["severity"] if count > 20 else "MEDIUM",
                        "title": f"`{svc}`: {info['cause'][:40]} — {count} occurrences",
                        "cause": info["cause"],
                        "fix": info["fix"],
                        "detail": f"Type: `{etype}`, Message: `{emsg[:80]}`",
                    })
                    break

        if services_hit > 3:
            findings.insert(0, {
                "severity": "CRITICAL",
                "title": f"Widespread errors across {services_hit} services ({total:,} total)",
                "cause": "Multiple services erroring simultaneously suggests a shared dependency failure (database, network, config, or shared library)",
                "fix": "Check shared infrastructure: database health, network connectivity, config server, and recent deployments",
                "detail": None,
            })

    elif tool_name == "get_error_services":
        svcs = data.get("services", [])
        if not svcs:
            return []
        worst = svcs[0]
        count = worst.get("error_count", 0) or 0
        svc = worst.get("service.name", "unknown")
        if count > 500:
            findings.append({
                "severity": "CRITICAL",
                "title": f"`{svc}` producing {count:,} errors — likely broken",
                "cause": "Extremely high error count indicates the service is fundamentally malfunctioning or a downstream dependency is down",
                "fix": f"Check `{svc}` logs immediately. Likely needs restart or rollback if recently deployed",
                "detail": f"Run: `errors for {svc}` to see the exact error types",
            })
        elif count > 50:
            findings.append({
                "severity": "HIGH",
                "title": f"`{svc}` has elevated error count ({count:,})",
                "cause": "Significant but not catastrophic — could be intermittent issues or specific error-prone request pattern",
                "fix": f"Run `detail for {svc}` to see which endpoints are failing",
                "detail": None,
            })

    return findings


def _analyze_latency(data: dict, tool_name: str) -> list:
    """Analyze slow services or APM overview for latency issues."""
    findings = []

    svcs = data.get("slow_services", data.get("services", []))
    if not svcs:
        return []

    for s in svcs[:5]:
        p95 = s.get("p95_latency_ms", 0) or 0
        p99 = s.get("p99_latency_ms", 0) or 0
        avg = s.get("avg_latency_ms", 0) or 0
        err = s.get("error_rate_pct", 0) or 0
        svc = s.get("service.name", "unknown")
        reqs = s.get("total_requests", 0) or 0

        issues = []

        # P95 heuristics
        if p95 > 10000:
            issues.append({
                "severity": "CRITICAL",
                "title": f"`{svc}` P95 at {p95:.0f}ms — severely degraded",
                "cause": "Extreme latency — likely DB query bottleneck, connection pool saturation, or downstream timeout",
                "fix": f"1. Check `{svc}` thread dump for blocked threads\n  2. Check DB slow query log\n  3. Run `host metrics` to check CPU/memory pressure",
                "detail": f"Avg: {avg:.0f}ms, P95: {p95:.0f}ms, P99: {p99:.0f}ms, Requests: {reqs:,}",
            })
        elif p95 > 3000:
            issues.append({
                "severity": "HIGH",
                "title": f"`{svc}` P95 at {p95:.0f}ms — above threshold",
                "cause": "High latency — likely slow DB queries, heavy processing, or external call delays",
                "fix": f"Check `{svc}` endpoints: `detail for {svc}` to find which API is slowest",
                "detail": f"Avg: {avg:.0f}ms, P95: {p95:.0f}ms",
            })

        # P99/P95 divergence → intermittent spikes
        if p99 > 0 and p95 > 0 and p99 > p95 * 4 and p99 > 2000:
            issues.append({
                "severity": "HIGH",
                "title": f"`{svc}` shows intermittent spikes (P99={p99:.0f}ms vs P95={p95:.0f}ms)",
                "cause": "Large P99/P95 gap means occasional extreme slowness — typical of GC pauses, connection pool waits, or thread pool exhaustion",
                "fix": "Enable GC logging (`-verbose:gc`). Check JVM heap usage. Monitor thread pool utilization",
                "detail": None,
            })

        # High latency + high error rate → cascading failure
        if p95 > 3000 and err > 5:
            issues.append({
                "severity": "CRITICAL",
                "title": f"`{svc}` is both slow ({p95:.0f}ms) AND erroring ({err}%)",
                "cause": "Slow + erroring = cascading failure. Timeouts on downstream calls likely causing both symptoms",
                "fix": "Check circuit breakers, connection pools, and downstream health. May need to scale or restart",
                "detail": None,
            })

        findings.extend(issues)

    return findings


def _analyze_service(data: dict) -> list:
    """Analyze service detail (endpoint breakdown)."""
    findings = []
    txns = data.get("transactions", [])
    svc = data.get("service", "unknown")

    high_err = [t for t in txns if (t.get("error_rate_pct", 0) or 0) > 5]
    high_lat = [t for t in txns if (t.get("p95_ms", 0) or 0) > 5000]

    for t in high_err[:3]:
        name = (t.get("transaction.name") or "unknown")[:50]
        err = t.get("error_rate_pct", 0) or 0
        count = t.get("count", 0) or 0
        findings.append({
            "severity": "HIGH" if err > 20 else "MEDIUM",
            "title": f"`{svc}` endpoint `{name}` — {err}% error rate ({count:,} requests)",
            "cause": f"High failure rate on specific endpoint — likely a code bug, missing handler, or downstream issue for this particular API",
            "fix": f"Search logs: `search for {name[:30]}` to find the actual exceptions",
            "detail": None,
        })

    for t in high_lat[:3]:
        name = (t.get("transaction.name") or "unknown")[:50]
        p95 = t.get("p95_ms", 0) or 0
        p99 = t.get("p99_ms", 0) or 0
        findings.append({
            "severity": "HIGH" if p95 > 10000 else "MEDIUM",
            "title": f"`{svc}` endpoint `{name}` — P95 {p95}ms",
            "cause": "Specific endpoint is slow — check its DB queries, external calls, or heavy computation",
            "fix": f"Search APM for traces: check if a specific DB query or external call within `{name}` is the bottleneck",
            "detail": f"P95: {p95}ms, P99: {p99}ms",
        })

    return findings


def _analyze_uptime(data: dict) -> list:
    """Analyze uptime/heartbeat results."""
    findings = []
    monitors = data.get("monitors", [])
    down = [m for m in monitors if m.get("last_status") == "down"]

    for m in down:
        name = m.get("monitor.name", "unknown")
        url = m.get("url.full", "N/A")
        avail = m.get("availability_pct", 0) or 0
        findings.append({
            "severity": "CRITICAL" if avail < 50 else "HIGH",
            "title": f"`{name}` is DOWN (availability: {avail}%)",
            "cause": f"Service at `{url}` is not responding to health checks",
            "fix": f"1. Check if the service process is running\n  2. Check if port is open: `curl -v {url}`\n  3. Check host resource usage and logs",
            "detail": None,
        })

    if len(down) > 2:
        findings.insert(0, {
            "severity": "CRITICAL",
            "title": f"{len(down)} monitors DOWN simultaneously",
            "cause": "Multiple services down — likely shared infrastructure issue (network, load balancer, host crash)",
            "fix": "Check the hosting infrastructure first — network connectivity, load balancer health, shared host status",
            "detail": None,
        })

    return findings


def _analyze_hosts(data: dict) -> list:
    """Analyze host metrics for resource pressure."""
    findings = []
    hosts = data.get("hosts", [])

    for h in hosts:
        host = h.get("host.name", "unknown")
        cpu = h.get("cpu_pct", 0) or 0
        mem = h.get("mem_pct", 0) or 0
        disk = h.get("disk_pct", 0) or 0

        if cpu > 90:
            findings.append({
                "severity": "CRITICAL",
                "title": f"`{host}` CPU at {cpu}% — saturated",
                "cause": "CPU fully utilized — processes are queuing. This degrades ALL services on this host",
                "fix": f"1. Find the culprit: `top -c` on `{host}`\n  2. Scale out or move workloads\n  3. Check for runaway processes or infinite loops",
                "detail": None,
            })
        elif cpu > 80:
            findings.append({
                "severity": "HIGH",
                "title": f"`{host}` CPU at {cpu}% — approaching limit",
                "cause": "High CPU pressure — may cause intermittent latency spikes",
                "fix": f"Monitor trend. If climbing, plan to scale before it hits 100%",
                "detail": None,
            })

        if mem > 95:
            findings.append({
                "severity": "CRITICAL",
                "title": f"`{host}` memory at {mem}% — OOM risk",
                "cause": "Almost no free memory — kernel OOM killer may terminate processes",
                "fix": f"1. Check what's eating memory: `ps aux --sort=-%mem | head`\n  2. Look for memory leaks in Java (heap dump)\n  3. Consider adding swap as emergency buffer",
                "detail": None,
            })
        elif mem > 85:
            findings.append({
                "severity": "HIGH",
                "title": f"`{host}` memory at {mem}% — high usage",
                "cause": "Elevated memory usage — GC pressure likely, potential OOM if load increases",
                "fix": "Check JVM heap settings and application memory patterns. Consider increasing physical memory",
                "detail": None,
            })

        if disk > 95:
            findings.append({
                "severity": "CRITICAL",
                "title": f"`{host}` disk at {disk}% — almost full",
                "cause": "Disk nearly full — services will crash when they can't write logs, temp files, or DB data",
                "fix": f"1. Clean old logs: `find /var/log -mtime +7 -delete`\n  2. Check large files: `du -sh /* | sort -rh | head`\n  3. Enable log rotation if not already",
                "detail": None,
            })
        elif disk > 90:
            findings.append({
                "severity": "HIGH",
                "title": f"`{host}` disk at {disk}% — near capacity",
                "cause": "Disk filling up — must act before it hits 100%",
                "fix": "Rotate logs, clean temp files, archive old data",
                "detail": None,
            })

    # Cross-signal: if multiple hosts are stressed → infra issue
    high_cpu = [h for h in hosts if (h.get("cpu_pct", 0) or 0) > 80]
    high_mem = [h for h in hosts if (h.get("mem_pct", 0) or 0) > 85]
    if len(high_cpu) > 2 or len(high_mem) > 2:
        findings.insert(0, {
            "severity": "CRITICAL",
            "title": f"Infrastructure-wide stress: {len(high_cpu)} high-CPU, {len(high_mem)} high-memory hosts",
            "cause": "Multiple hosts under pressure simultaneously — likely a traffic spike, batch job, or DDoS",
            "fix": "Check if there's a traffic surge. Review batch job schedules. Consider horizontal scaling",
            "detail": None,
        })

    return findings


def _analyze_logs(data: dict, tool_name: str) -> list:
    """Analyze log search or event search results."""
    findings = []

    if tool_name == "search_events":
        events = data.get("events", [])
        error_count = data.get("error_count", 0)
        total = data.get("total_matches", 0)
        if error_count > 0 and total > 0:
            rate = error_count / max(total, 1) * 100
            errors = [e for e in events if e.get("status") == "ERROR"]

            if rate > 50:
                severity = "CRITICAL"
            elif rate > 20:
                severity = "HIGH"
            else:
                severity = "MEDIUM"

            findings.append({
                "severity": severity,
                "title": f"{error_count}/{total} events failed ({rate:.1f}% failure rate)",
                "cause": "Significant portion of transactions are failing",
                "fix": "Check the error details below. Common: DB errors, timeout to downstream, invalid input data",
                "detail": None,
            })

            # Analyze individual error events for patterns
            for ev in errors[:3]:
                db = ev.get("db_response") or ev.get("api_response") or ""
                dest = ev.get("destination", "unknown")
                if db:
                    for pattern, info in _ERROR_PATTERNS.items():
                        if re.search(pattern, db):
                            findings.append({
                                "severity": info["severity"],
                                "title": f"Event error on `{dest}`: {info['cause'][:50]}",
                                "cause": info["cause"],
                                "fix": info["fix"],
                                "detail": f"Response: `{db[:80]}`",
                            })
                            break

    elif tool_name == "search_logs":
        logs = data.get("logs", [])
        total = data.get("total_matches", 0)
        if total > 100:
            error_logs = [l for l in logs if (l.get("log.level", "") or "").upper() == "ERROR"]
            if len(error_logs) > len(logs) * 0.5:
                findings.append({
                    "severity": "HIGH",
                    "title": f"{total:,} matching logs — majority are errors",
                    "cause": "High error concentration in search results",
                    "fix": "Narrow down: try adding the service name or a more specific error message to the search",
                    "detail": None,
                })

    return findings


def _analyze_throughput(data: dict) -> list:
    """Analyze throughput patterns."""
    findings = []
    svcs = data.get("services", [])
    total_rpm = data.get("total_rpm", 0)

    if total_rpm == 0:
        findings.append({
            "severity": "CRITICAL",
            "title": "Zero throughput — no traffic at all",
            "cause": "No transactions are being processed. Either traffic routing is broken or all services are down",
            "fix": "1. Check load balancer / API gateway\n  2. Verify DNS resolution\n  3. Check uptime monitors: `uptime`",
            "detail": None,
        })

    # Check for single-service dominance (>80% of traffic)
    if svcs and total_rpm > 0:
        top = svcs[0]
        top_rpm = top.get("rpm", 0) or 0
        if top_rpm / max(total_rpm, 1) > 0.8:
            findings.append({
                "severity": "MEDIUM",
                "title": f"`{top.get('service.name', '?')}` handles {top_rpm}/{total_rpm} RPM ({top_rpm/max(total_rpm,1)*100:.0f}%)",
                "cause": "Single service handling majority of traffic — single point of failure",
                "fix": "Ensure this service has adequate scaling, redundancy, and circuit breakers",
                "detail": None,
            })

    return findings


def _analyze_dashboard(data: dict) -> list:
    """Cross-signal analysis from dashboard data."""
    findings = []
    sections = data.get("sections", {})

    # Gather signals
    apm = sections.get("apm", {})
    uptime = sections.get("uptime", {})
    errors = sections.get("errors", {})

    err_svcs = []
    slow_svcs = []
    down_monitors = uptime.get("down_count", 0) if "error" not in uptime else 0

    if "error" not in apm:
        for s in apm.get("services", []):
            if (s.get("error_rate_pct", 0) or 0) > 5:
                err_svcs.append(s.get("service.name", "?"))
            if (s.get("p95_latency_ms", 0) or 0) > 5000:
                slow_svcs.append(s.get("service.name", "?"))

    error_types = len(errors.get("top_errors", [])) if "error" not in errors else 0

    # Cross-signal correlations
    issues_total = len(err_svcs) + len(slow_svcs) + down_monitors + error_types

    if down_monitors > 0 and len(err_svcs) > 0:
        overlap = set(err_svcs)
        findings.append({
            "severity": "CRITICAL",
            "title": f"Services DOWN + erroring — possible cascading failure",
            "cause": f"{down_monitors} monitors down AND {len(err_svcs)} services erroring. A core dependency may be down, causing ripple effects",
            "fix": "1. Check shared infrastructure (DB, message queue, network)\n  2. Identify which service went down FIRST (check timestamps)\n  3. Fix the root service, downstream should recover",
            "detail": f"Erroring: {', '.join(err_svcs[:5])}",
        })

    if len(slow_svcs) > 0 and len(err_svcs) > 0:
        findings.append({
            "severity": "HIGH",
            "title": f"{len(slow_svcs)} slow + {len(err_svcs)} erroring services",
            "cause": "Latency and errors together — usually indicates resource exhaustion or a slow downstream dependency that's causing timeouts",
            "fix": "Run `host metrics` to check infrastructure, then `errors last 1h` for error details",
            "detail": None,
        })

    if issues_total == 0:
        findings.append({
            "severity": "HEALTHY",
            "title": "System is healthy — no issues detected",
            "cause": "All services are responding normally with acceptable latency and error rates",
            "fix": "No action needed. Continue monitoring",
            "detail": None,
        })

    return findings


# ══════════════════════════════════════════════════════════════
# RABBITMQ ANALYZERS
# ══════════════════════════════════════════════════════════════

def _analyze_rmq_overview(data: dict) -> list:
    findings = []
    nodes = data.get("nodes", [])
    for n in nodes:
        mem_limit = n.get("mem_limit_mb", 1)
        mem_used = n.get("mem_used_mb", 0)
        if mem_limit > 0 and mem_used / mem_limit > 0.8:
            findings.append({
                "severity": "HIGH",
                "title": f"RabbitMQ node `{n.get('node', '?')}` memory at {mem_used}/{mem_limit} MB",
                "cause": "Memory approaching limit — RabbitMQ will trigger flow control and block publishers",
                "fix": "Clear accumulated messages, add consumers, or increase RabbitMQ memory limit",
                "detail": None,
            })
    return findings


def _analyze_rmq_connections(data: dict) -> list:
    findings = []
    total = data.get("total_connections", 0)
    idle = data.get("idle_count", 0)

    if idle > 0:
        pct = round(idle * 100 / max(total, 1), 1)
        severity = "HIGH" if pct > 50 else "MEDIUM"
        findings.append({
            "severity": severity,
            "title": f"{idle}/{total} connections idle ({pct}%)",
            "cause": "Idle connections waste FD and memory. Often caused by: app not closing connections, stale consumers, or misconfigured pool",
            "fix": "1. Set connection heartbeat timeout in RabbitMQ config\n  2. Check application connection pool settings\n  3. Look for applications that connect but never consume or publish",
            "detail": None,
        })

    conns = data.get("connections_by_channels", [])
    if conns and conns[0].get("channels", 0) > 50:
        top = conns[0]
        findings.append({
            "severity": "MEDIUM",
            "title": f"Connection `{top.get('name', '?')[:30]}` has {top['channels']} channels",
            "cause": "Excessive channels on single connection — may indicate channel leak or poor pooling",
            "fix": "Check if the application creates a new channel per message (bad pattern). Should reuse channels",
            "detail": None,
        })

    return findings


def _analyze_rmq_queues(data: dict) -> list:
    findings = []
    no_consumers = data.get("queues_without_consumers", 0)
    by_depth = data.get("queues_by_depth", [])
    high_unacked = data.get("high_unacked_queues", [])

    if no_consumers > 0:
        findings.append({
            "severity": "HIGH",
            "title": f"{no_consumers} queue(s) have NO consumers — messages piling up",
            "cause": "Producer is sending messages but no consumer is listening. Possible: consumer crashed, not deployed, or misconfigured routing key",
            "fix": "1. Check if consumer application is running\n  2. Verify queue binding (routing key) matches publisher\n  3. Check consumer logs for connection errors",
            "detail": None,
        })

    if by_depth:
        top = by_depth[0]
        msgs = top.get("messages_total", 0)
        if msgs > 10000:
            findings.append({
                "severity": "CRITICAL",
                "title": f"Queue `{top.get('name', '?')}` has {msgs:,} messages backed up",
                "cause": "Severe backlog — consumers can't keep up with producers. May cause memory exhaustion on RabbitMQ node",
                "fix": "1. Scale up consumers\n  2. Check consumer processing speed — a slow downstream may be the bottleneck\n  3. If messages are old/stale, consider purging",
                "detail": None,
            })
        elif msgs > 1000:
            findings.append({
                "severity": "HIGH",
                "title": f"Queue `{top.get('name', '?')}` has {msgs:,} messages",
                "cause": "Queue is filling up — consumer is slower than producer",
                "fix": "Add more consumer instances or optimize consumer processing speed",
                "detail": None,
            })

    if high_unacked:
        top = high_unacked[0]
        unacked = top.get("messages_unacked", 0)
        if unacked > 100:
            findings.append({
                "severity": "HIGH",
                "title": f"Queue `{top.get('name', '?')}` has {unacked:,} unacknowledged messages",
                "cause": "Consumer fetched messages but hasn't ACKed them. Possible: consumer stuck, processing timeout, or manual ACK not sent",
                "fix": "Check consumer prefetch count (`prefetch_count`). If too high, consumer fetches more than it can process. Reduce prefetch or fix consumer logic",
                "detail": None,
            })

    return findings


def _analyze_rmq_nodes(data: dict) -> list:
    findings = []
    for n in data.get("nodes", []):
        name = n.get("node", "?")

        if n.get("mem_pct", 0) > 80:
            findings.append({
                "severity": "CRITICAL" if n["mem_pct"] > 90 else "HIGH",
                "title": f"Node `{name}` memory at {n['mem_pct']}%",
                "cause": "RabbitMQ will trigger flow control at memory limit — all publishers will be blocked",
                "fix": "1. Purge old queues\n  2. Add consumers to drain backed-up queues\n  3. Increase `vm_memory_high_watermark` (default 0.4)\n  4. Check for memory leak in queue mirroring",
                "detail": None,
            })

        if n.get("fd_pct", 0) > 80:
            findings.append({
                "severity": "HIGH",
                "title": f"Node `{name}` file descriptors at {n['fd_pct']}% ({n.get('fd_used',0)}/{n.get('fd_total',0)})",
                "cause": "Running out of file descriptors — new connections will be rejected",
                "fix": f"Increase FD limit: `ulimit -n 65536`. Close idle connections. Current: {n.get('fd_used',0)}/{n.get('fd_total',0)}",
                "detail": None,
            })

        if n.get("sockets_pct", 0) > 80:
            findings.append({
                "severity": "HIGH",
                "title": f"Node `{name}` sockets at {n['sockets_pct']}%",
                "cause": "Socket limit approaching — no more client connections can be accepted",
                "fix": "Close idle connections, increase `rabbit_max_connections`, or increase FD limit",
                "detail": None,
            })

        if n.get("run_queue", 0) > 10:
            findings.append({
                "severity": "HIGH",
                "title": f"Node `{name}` Erlang run queue at {n['run_queue']}",
                "cause": "Erlang schedulers are overloaded — processes are queuing for CPU time. Degrades all RabbitMQ operations",
                "fix": "Add more CPU cores or reduce load. Check if a single queue is consuming all resources",
                "detail": None,
            })

        if n.get("disk_free_gb", 999) < 1:
            findings.append({
                "severity": "CRITICAL",
                "title": f"Node `{name}` disk free only {n.get('disk_free_gb', 0)} GB",
                "cause": "RabbitMQ will trigger disk alarm and block ALL publishers when disk drops below threshold",
                "fix": "Free disk space immediately. Clean mnesia data, old logs. Increase disk or move to larger partition",
                "detail": None,
            })

    return findings


# ══════════════════════════════════════════════════════════════
# SMART FALLBACK — when no pattern matches, suggest commands
# ══════════════════════════════════════════════════════════════

_FALLBACK_PATTERNS = [
    # Transaction-related
    (r"(?i)(?:last|recent|latest)\s*(?:transaction|txn|payment|transfer)", {
        "response": "To find recent transactions, try:\n\n"
                    "- `RRN <number>` — lookup by RRN\n"
                    "- `TID <terminal-id>` — lookup by Terminal ID\n"
                    "- `events last 30m` — recent transaction events\n"
                    "- `search for FAILURE last 1h` — find failed transactions",
    }),
    # Failure-related
    (r"(?i)(?:fail|failure|failed|broken|crash|down|dead|not\s*working|issue|problem)", {
        "response": "To investigate failures:\n\n"
                    "- `errors last 1h` — top error analysis\n"
                    "- `failing services` — services with high error rates\n"
                    "- `uptime` — which monitors are down\n"
                    "- `slow services` — latency issues\n"
                    "- `dashboard` — full system health at a glance",
    }),
    # Performance-related
    (r"(?i)(?:perform|speed|fast|slow|laten|lag|delay|respon)", {
        "response": "To check performance:\n\n"
                    "- `slow services` — find high-latency services\n"
                    "- `detail for <service>` — per-endpoint latency breakdown\n"
                    "- `host metrics` — CPU/memory/disk\n"
                    "- `throughput` — requests per minute",
    }),
    # Jenkins-related
    (r"(?i)(?:build|deploy|pipeline|cicd|ci.cd|release|jenkins)", {
        "response": "For build/deployment queries, use Jenkins AI:\n\n"
                    "- `connect jenkins <user> <api-token>` — authenticate first\n"
                    "- `list jobs` — all Jenkins jobs\n"
                    "- `failed builds` — broken builds\n"
                    "- `build status` — recent builds",
    }),
    # Jira-related
    (r"(?i)(?:ticket|issue|sprint|story|bug|task|jira|backlog|kanban|board)", {
        "response": "For ticket/issue queries, use Jira AI:\n\n"
                    "- `connect jira <user> <password>` — authenticate first\n"
                    "- `my open tickets` — your assigned issues\n"
                    "- `sprint status` — current sprint progress\n"
                    "- `search <keyword>` — find issues",
    }),
    # Confluence-related
    (r"(?i)(?:page|docs?|wiki|runbook|knowledge|confluenc|article|how\s*to|guide)", {
        "response": "For documentation queries, use Confluence AI:\n\n"
                    "- `connect confluence <user> <password>` — authenticate first\n"
                    "- `search <topic>` — find pages\n"
                    "- `my pages` — your pages\n"
                    "- `recent pages` — latest updates",
    }),
    # RabbitMQ-related
    (r"(?i)(?:rabbit|rmq|queue|consumer|producer|message\s*broker|amqp)", {
        "response": "For RabbitMQ monitoring:\n\n"
                    "- `rabbitmq` — cluster overview\n"
                    "- `rabbitmq connections` — connection details\n"
                    "- `rabbitmq queues` — queue depths & consumers\n"
                    "- `rabbitmq node health` — memory, FD, disk\n"
                    "- `rabbitmq exchanges` — message routing",
    }),
    # Monitoring/general
    (r"(?i)(?:monitor|alert|check|status|health|running|alive)", {
        "response": "Quick health checks:\n\n"
                    "- `dashboard` — full system overview\n"
                    "- `uptime` — service availability\n"
                    "- `show all services` — APM overview\n"
                    "- `host metrics` — infrastructure health\n"
                    "- `security alerts` — threat detection",
    }),
]


def get_smart_fallback(user_msg: str, module: str = "elastic") -> str:
    """When no route matches, intelligently suggest what the user probably wants.
    Returns a helpful suggestion instead of calling LLM."""
    msg = user_msg.strip()

    for pattern, data in _FALLBACK_PATTERNS:
        if re.search(pattern, msg):
            return data["response"]

    # Generic fallback with module awareness
    mod_tips = {
        "elastic": "Try: `dashboard`, `errors`, `slow services`, `RRN <number>`, or `help` for all commands.",
        "jenkins": "Try: `list jobs`, `failed builds`, `build status`, or `help` for all commands.",
        "jira": "Try: `my open tickets`, `sprint status`, `search <keyword>`, or `help`.",
        "confluence": "Try: `search <topic>`, `my pages`, `recent pages`, or `help`.",
    }
    tip = mod_tips.get(module, "Type `help` to see all available commands.")

    return (f"I didn't find a specific match for that query, but I can help!\n\n"
            f"{tip}\n\n"
            f"💡 You can ask questions in plain English — I understand natural language.")
