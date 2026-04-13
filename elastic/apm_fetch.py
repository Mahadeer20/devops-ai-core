"""
apm_fetch.py — APM Metrics Fetcher
====================================
All APM-related queries: service overview, service detail,
uptime/heartbeat, host metrics (CPU/memory/disk).
"""

import json
import urllib3
from elasticsearch import Elasticsearch
from config import ES_URL, ES_USER, ES_PASSWORD

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ── Config (same as elk_fetch) ────────────────────────────────

es = Elasticsearch(
    ES_URL,
    basic_auth=(ES_USER, ES_PASSWORD),
    verify_certs=False,
    ssl_show_warn=False,
    request_timeout=30,
    max_retries=2,
    retry_on_timeout=True,
)


# ── Helpers ───────────────────────────────────────────────────
def _json(obj) -> str:
    return json.dumps(obj, indent=2, default=str)


def _time_expr(time_range: str) -> str:
    mapping = {
        "5s": "5 seconds", "10s": "10 seconds", "30s": "30 seconds",
        "1m": "1 minute", "2m": "2 minutes", "5m": "5 minutes",
        "10m": "10 minutes", "15m": "15 minutes", "30m": "30 minutes",
        "1h": "1 hour", "2h": "2 hours", "6h": "6 hours",
        "12h": "12 hours", "24h": "24 hours",
        "1d": "1 day", "3d": "3 days", "7d": "7 days",
    }
    return mapping.get(time_range.lower(), "1 hour")


def _esql_to_dicts(response) -> list:
    cols = [c["name"] for c in response.get("columns", [])]
    rows = response.get("values", [])
    return [dict(zip(cols, row)) for row in rows]


# ══════════════════════════════════════════════════════════════
# APM TOOLS
# ══════════════════════════════════════════════════════════════

def get_apm_overview(time_range: str = "1h") -> str:
    """Get ALL APM services with avg/p95 latency, throughput (rpm), and failed transaction rate.
    time_range: '15m','30m','1h','6h','24h','7d'
    Use when user asks 'what services are running', 'show APM overview', or 'show all services'."""
    tr = _time_expr(time_range)
    query = f"""
FROM traces-apm-*
| WHERE @timestamp > NOW() - {tr}
  AND transaction.type IS NOT NULL
| EVAL is_failure = CASE(event.outcome == "failure", 1, 0)
| STATS
    avg_latency_ms    = AVG(transaction.duration.us) / 1000,
    p95_latency_ms    = PERCENTILE(transaction.duration.us, 95) / 1000,
    total_requests    = COUNT(*),
    failed_count      = SUM(is_failure),
    throughput_rpm    = COUNT(*) / 60
  BY service.name, transaction.type
| EVAL error_rate_pct = ROUND(failed_count * 100.0 / total_requests, 2)
| SORT total_requests DESC
"""
    try:
        resp = es.esql.query(body={"query": query})
        rows = _esql_to_dicts(resp)
        return _json({
            "time_range": time_range,
            "service_count": len(set(r.get("service.name") for r in rows)),
            "services": rows,
        })
    except Exception as e:
        return _json({"error": str(e), "hint": "Check if traces-apm-* indices exist"})


def get_service_detail(service_name: str, time_range: str = "1h") -> str:
    """Deep-dive into a single APM service: top transactions by latency,
    p50/p95/p99 breakdown, error rate per transaction.
    Use when user asks about a specific service."""
    tr = _time_expr(time_range)
    query = f"""
FROM traces-apm-*
| WHERE @timestamp > NOW() - {tr}
  AND service.name == "{service_name}"
| EVAL is_failure = CASE(event.outcome == "failure", 1, 0)
| STATS
    count       = COUNT(*),
    avg_ms      = ROUND(AVG(transaction.duration.us) / 1000, 2),
    p50_ms      = ROUND(PERCENTILE(transaction.duration.us, 50) / 1000, 2),
    p95_ms      = ROUND(PERCENTILE(transaction.duration.us, 95) / 1000, 2),
    p99_ms      = ROUND(PERCENTILE(transaction.duration.us, 99) / 1000, 2),
    errors      = SUM(is_failure)
  BY transaction.name
| EVAL error_rate_pct = ROUND(errors * 100.0 / count, 2)
| SORT p95_ms DESC
| LIMIT 30
"""
    try:
        resp = es.esql.query(body={"query": query})
        rows = _esql_to_dicts(resp)
        return _json({"service": service_name, "time_range": time_range, "transactions": rows})
    except Exception as e:
        return _json({"error": str(e), "service": service_name})


def get_uptime_status(time_range: str = "10m", status_filter: str = "") -> str:
    """Get uptime status of all monitored services from Heartbeat/Synthetics.
    Shows: monitor name, URL, status (up/down), avg response time, availability %.
    status_filter: 'up' or 'down' (leave empty for all)"""
    tr = _time_expr(time_range)
    status_clause = f'\n  AND monitor.status == "{status_filter}"' if status_filter else ""
    query = f"""
FROM heartbeat-*
| WHERE @timestamp > NOW() - {tr}{status_clause}
| EVAL is_up = CASE(monitor.status == "up", 1, 0), is_down = CASE(monitor.status == "down", 1, 0)
| STATS
    last_status     = LAST(monitor.status),
    avg_response_ms = ROUND(AVG(http.response.duration.us) / 1000, 2),
    up_checks       = SUM(is_up),
    down_checks     = SUM(is_down),
    total_checks    = COUNT(*)
  BY monitor.name, monitor.id, url.full
| EVAL availability_pct = ROUND(up_checks * 100.0 / total_checks, 2)
| SORT availability_pct ASC
"""
    try:
        resp = es.esql.query(body={"query": query})
        rows = _esql_to_dicts(resp)
        down = [r for r in rows if r.get("last_status") == "down"]
        return _json({"time_range": time_range, "total_monitors": len(rows),
                       "down_count": len(down), "monitors": rows})
    except Exception as e:
        return _json({"error": str(e), "hint": "Check heartbeat-* indices"})


def get_host_metrics(time_range: str = "15m", host_name: str = "") -> str:
    """Get CPU, memory, and disk usage for all hosts (or one specific host).
    Data from Metricbeat / Elastic Agent metrics."""
    tr = _time_expr(time_range)
    host_clause = f'\n  AND host.name == "{host_name}"' if host_name else ""
    query = f"""
FROM metrics-system.*,metricbeat-*
| WHERE @timestamp > NOW() - {tr}{host_clause}
| STATS
    cpu_pct     = ROUND(AVG(system.cpu.total.norm.pct) * 100, 2),
    mem_pct     = ROUND(AVG(system.memory.actual.used.pct) * 100, 2),
    mem_used_gb = ROUND(AVG(system.memory.actual.used.bytes) / 1073741824, 2),
    disk_pct    = ROUND(AVG(system.filesystem.used.pct) * 100, 2)
  BY host.name
| SORT cpu_pct DESC
"""
    try:
        resp = es.esql.query(body={"query": query})
        rows = _esql_to_dicts(resp)
        return _json({"time_range": time_range, "host_count": len(rows), "hosts": rows})
    except Exception as e:
        return _json({"error": str(e), "hint": "Check metrics-system.* indices"})


def get_apm_metrics():
    """Quick health check — returns list of dicts with service health for the last 15m.
    Used by the intent-based main.py for 'system health' queries."""
    tr = _time_expr("15m")
    query = f"""
FROM traces-apm-*
| WHERE @timestamp > NOW() - {tr}
  AND transaction.type IS NOT NULL
| EVAL is_failure = CASE(event.outcome == "failure", 1, 0)
| STATS
    avg_latency_ms = AVG(transaction.duration.us) / 1000,
    p95_latency_ms = PERCENTILE(transaction.duration.us, 95) / 1000,
    total          = COUNT(*),
    failed         = SUM(is_failure)
  BY service.name
| EVAL fail_rate_pct = ROUND(failed * 100.0 / total, 2)
| SORT total DESC
"""
    try:
        resp = es.esql.query(body={"query": query})
        rows = _esql_to_dicts(resp)
        metrics = []
        for r in rows:
            p95 = r.get("p95_latency_ms", 0) or 0
            fail = r.get("fail_rate_pct", 0) or 0
            metrics.append({
                "name": r.get("service.name", "unknown"),
                "latency": f"{p95:.0f}ms",
                "fail_rate": f"{fail:.1f}%",
                "is_critical": p95 > 5000 or fail > 10,
            })
        return metrics
    except Exception:
        return []


def get_slow_services(time_range: str = "1h", threshold_ms: float = 100) -> str:
    """Get ONLY slow services — sorted by P95 latency DESC.
    Shows services with P95 > threshold_ms."""
    tr = _time_expr(time_range)
    query = f"""
FROM traces-apm-*
| WHERE @timestamp > NOW() - {tr}
  AND transaction.type IS NOT NULL
| EVAL is_failure = CASE(event.outcome == "failure", 1, 0)
| STATS
    avg_latency_ms    = ROUND(AVG(transaction.duration.us) / 1000, 2),
    p95_latency_ms    = ROUND(PERCENTILE(transaction.duration.us, 95) / 1000, 2),
    p99_latency_ms    = ROUND(PERCENTILE(transaction.duration.us, 99) / 1000, 2),
    total_requests    = COUNT(*),
    failed_count      = SUM(is_failure)
  BY service.name, transaction.type
| EVAL error_rate_pct = ROUND(failed_count * 100.0 / total_requests, 2)
| SORT p95_latency_ms DESC
"""
    try:
        resp = es.esql.query(body={"query": query})
        rows = _esql_to_dicts(resp)
        slow = [r for r in rows if (r.get("p95_latency_ms") or 0) > threshold_ms]
        return _json({
            "time_range": time_range, "threshold_ms": threshold_ms,
            "total_services": len(set(r.get("service.name") for r in rows)),
            "slow_count": len(slow),
            "slow_services": slow,
            "all_services": rows,
        })
    except Exception as e:
        return _json({"error": str(e), "hint": "Check traces-apm-* indices"})


def get_error_services(time_range: str = "1h") -> str:
    """Get services with ERRORS — from APM error index, sorted by error count DESC.
    Combines error counts from logs-apm.error-* with overview from traces."""
    tr = _time_expr(time_range)
    # Get error counts from the error index (where errors actually live)
    error_query = f"""
FROM logs-apm.error-*
| WHERE @timestamp > NOW() - {tr}
| STATS
    error_count = COUNT(*)
  BY service.name
| SORT error_count DESC
"""
    try:
        resp = es.esql.query(body={"query": error_query})
        error_rows = _esql_to_dicts(resp)
        # Filter out services with 0 errors
        error_rows = [r for r in error_rows if (r.get("error_count") or 0) > 0]
        return _json({
            "time_range": time_range,
            "services_with_errors": len(error_rows),
            "services": error_rows,
        })
    except Exception as e:
        return _json({"error": str(e)})


def get_throughput_summary(time_range: str = "1h") -> str:
    """Get throughput summary — requests per minute per service, sorted by RPM."""
    tr = _time_expr(time_range)
    # Calculate minutes from time_range for RPM
    mins_map = {"5s": 5/60, "10s": 10/60, "30s": 0.5,
                "1m": 1, "2m": 2, "5m": 5, "10m": 10,
                "15m": 15, "30m": 30, "1h": 60, "2h": 120, "6h": 360,
                "12h": 720, "24h": 1440, "1d": 1440, "3d": 4320, "7d": 10080}
    mins = mins_map.get(time_range.lower(), 60)
    query = f"""
FROM traces-apm-*
| WHERE @timestamp > NOW() - {tr}
  AND transaction.type IS NOT NULL
| STATS
    total_requests = COUNT(*),
    avg_latency_ms = ROUND(AVG(transaction.duration.us) / 1000, 2)
  BY service.name
| EVAL rpm = ROUND(total_requests * 1.0 / {mins}, 1)
| SORT rpm DESC
"""
    try:
        resp = es.esql.query(body={"query": query})
        rows = _esql_to_dicts(resp)
        total_rpm = sum(r.get("rpm", 0) or 0 for r in rows)
        return _json({
            "time_range": time_range, "minutes": mins,
            "total_services": len(rows), "total_rpm": round(total_rpm, 1),
            "services": rows,
        })
    except Exception as e:
        return _json({"error": str(e)})
