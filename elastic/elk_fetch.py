"""
elk_fetch.py — Elasticsearch Data Fetcher
==========================================
All ELK query functions: indices, logs, security alerts, ES|QL, Query DSL,
transaction lookups (RRN/TID/MID), and error analysis.
"""

import json
import re
import urllib3
from elasticsearch import Elasticsearch
from config import ES_URL, ES_USER, ES_PASSWORD

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ── Config ────────────────────────────────────────────────────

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


# ── Connection check ─────────────────────────────────────────
def check_connection():
    """Check ELK connectivity and return cluster info."""
    try:
        info = es.info()
        cluster = info["cluster_name"]
        version = info["version"]["number"]
        indices = es.cat.indices(
            index="traces-apm-*,filebeat-*,heartbeat-*,metrics-*,.alerts-*",
            h="index,docs.count", s="index", format="json", expand_wildcards="open",
        )
        categories = {}
        for idx in indices:
            name = idx.get("index", "")
            count = int(idx.get("docs.count") or 0)
            key = ("apm" if "apm" in name else "logs" if ("filebeat" in name or "logs-" in name)
                   else "heartbeat" if "heartbeat" in name else "metrics" if "metrics" in name
                   else "alerts" if "alerts" in name else None)
            if key:
                categories[key] = categories.get(key, 0) + count
        return {"connected": True, "cluster": cluster, "version": version, "categories": categories}
    except Exception as e:
        return {"connected": False, "error": str(e)}


# ══════════════════════════════════════════════════════════════
# CLUSTER-LEVEL FUNCTIONS
# ══════════════════════════════════════════════════════════════

def get_cluster_health() -> str:
    """Get Elasticsearch cluster health: status (green/yellow/red), node count,
    shard allocation, active/unassigned shards, relocating shards, pending tasks."""
    try:
        health = es.cluster.health()
        stats = es.cluster.stats()
        return _json({
            "cluster_name": health.get("cluster_name"),
            "status": health.get("status"),
            "number_of_nodes": health.get("number_of_nodes"),
            "number_of_data_nodes": health.get("number_of_data_nodes"),
            "active_primary_shards": health.get("active_primary_shards"),
            "active_shards": health.get("active_shards"),
            "relocating_shards": health.get("relocating_shards"),
            "initializing_shards": health.get("initializing_shards"),
            "unassigned_shards": health.get("unassigned_shards"),
            "pending_tasks": health.get("number_of_pending_tasks"),
            "active_shards_percent": health.get("active_shards_percent_as_number"),
            "indices_count": stats.get("indices", {}).get("count", 0),
            "total_docs": stats.get("indices", {}).get("docs", {}).get("count", 0),
            "total_store_size": stats.get("indices", {}).get("store", {}).get("size_in_bytes", 0),
        })
    except Exception as e:
        return _json({"error": str(e)})


def get_cluster_settings() -> str:
    """Get Elasticsearch cluster settings: persistent and transient settings,
    including allocation, recovery, routing, and rebalancing configuration."""
    try:
        settings = es.cluster.get_settings(include_defaults=False, flat_settings=True)
        return _json({
            "persistent": settings.get("persistent", {}),
            "transient": settings.get("transient", {}),
        })
    except Exception as e:
        return _json({"error": str(e)})


def get_cluster_nodes() -> str:
    """Get detailed Elasticsearch node information: node name, IP, roles,
    heap usage, CPU load, disk available, OS info, JVM version."""
    try:
        resp = es.cat.nodes(
            h="name,ip,heap.percent,ram.percent,cpu,load_1m,load_5m,load_15m,"
              "node.role,master,disk.total,disk.used_percent,jdk",
            format="json",
        )
        nodes = []
        for n in resp:
            nodes.append({
                "name": n.get("name"),
                "ip": n.get("ip"),
                "roles": n.get("node.role"),
                "is_master": n.get("master") == "*",
                "heap_percent": n.get("heap.percent"),
                "ram_percent": n.get("ram.percent"),
                "cpu_percent": n.get("cpu"),
                "load_1m": n.get("load_1m"),
                "load_5m": n.get("load_5m"),
                "load_15m": n.get("load_15m"),
                "disk_total": n.get("disk.total"),
                "disk_used_percent": n.get("disk.used_percent"),
                "jdk": n.get("jdk"),
            })
        return _json({"node_count": len(nodes), "nodes": nodes})
    except Exception as e:
        return _json({"error": str(e)})


def get_shard_allocation() -> str:
    """Get shard allocation across the cluster: index, shard number, primary/replica,
    state, node, size, documents. Shows unassigned shards."""
    try:
        resp = es.cat.shards(
            h="index,shard,prirep,state,docs,store,node,unassigned.reason",
            s="state,index",
            format="json",
        )
        shards = []
        unassigned = []
        for s in resp:
            entry = {
                "index": s.get("index"),
                "shard": s.get("shard"),
                "type": "primary" if s.get("prirep") == "p" else "replica",
                "state": s.get("state"),
                "docs": s.get("docs"),
                "size": s.get("store"),
                "node": s.get("node"),
            }
            if s.get("state") == "UNASSIGNED":
                entry["reason"] = s.get("unassigned.reason", "")
                unassigned.append(entry)
            shards.append(entry)
        return _json({
            "total_shards": len(shards),
            "unassigned_count": len(unassigned),
            "unassigned_shards": unassigned[:30],
            "all_shards": shards[:100],
        })
    except Exception as e:
        return _json({"error": str(e)})


# ══════════════════════════════════════════════════════════════
# TOOL FUNCTIONS
# ══════════════════════════════════════════════════════════════

def list_indices(filter: str = "") -> str:
    """List all Elasticsearch indices with document counts and sizes.
    Use filter to narrow results (e.g. 'apm', 'filebeat', 'heartbeat', 'metrics')."""
    resp = es.cat.indices(
        index=f"*{filter}*" if filter else "*",
        h="index,docs.count,store.size,health",
        s="docs.count:desc",
        format="json",
        expand_wildcards="open",
    )
    indices = [
        {"index": r.get("index"), "docs": r.get("docs.count"),
         "size": r.get("store.size"), "health": r.get("health")}
        for r in resp if not r.get("index", "").startswith(".")
    ]
    return _json({"total": len(indices), "indices": indices[:60]})


def search_logs(query_text: str, time_range: str = "1h",
                log_level: str = "", service_name: str = "", size: int = 50) -> str:
    """Search ALL log indices (filebeat-*, logs-*, apm logs) for:
    - A trace ID / transaction ID / request ID
    - A keyword or error message (e.g. 'connection refused')
    - Any log content
    log_level: ERROR, WARN, INFO, DEBUG
    service_name: filter to one service"""
    must = [
        {"bool": {
            "should": [
                {"multi_match": {"query": query_text,
                                 "fields": ["message", "error.message", "log.original", "*"],
                                 "type": "best_fields", "lenient": True}},
                {"term": {"trace.id": query_text}},
                {"term": {"transaction.id": query_text}},
                {"term": {"error.id": query_text}},
                {"term": {"labels.request_id": query_text}},
            ],
            "minimum_should_match": 1,
        }},
        {"range": {"@timestamp": {"gte": f"now-{time_range}", "lte": "now"}}},
    ]
    if log_level:
        must.append({"term": {"log.level": log_level.upper()}})
    if service_name:
        must.append({"term": {"service.name.keyword": service_name}})

    try:
        resp = es.search(
            index="logs-*,filebeat-*,.ds-logs-*,apm-*,transactions_sync-*",
            body={"query": {"bool": {"must": must}},
                  "sort": [{"@timestamp": "desc"}], "size": size,
                  "_source": ["@timestamp", "message", "error.message",
                              "log.level", "service.name", "host.name",
                              "trace.id", "transaction.id", "error.id",
                              "http.request.method", "http.response.status_code",
                              "event.outcome", "labels"]},
            ignore_unavailable=True,
        )
        hits = resp["hits"]["hits"]
        return _json({"query": query_text, "total_matches": resp["hits"]["total"]["value"],
                       "returned": len(hits), "time_range": time_range,
                       "logs": [h["_source"] for h in hits]})
    except Exception as e:
        return _json({"error": str(e), "query": query_text})


def get_transaction_details(search_value: str, time_range: str = "24h") -> str:
    """Search for a transaction by RRN, TID, MID, or any ID in transaction logs.
    Returns: status, application, destination, event, DB response, TID, MID, RRN, server info.
    time_range: e.g. '5m', '1h', '24h' — limits search window."""
    try:
        indices = "transactions_sync-*,filebeat-*"

        # Multi-strategy search: try match_phrase first, then wildcard, then query_string
        search_strategies = [
            # Strategy 1: Exact phrase match (fastest, works when message is analyzed text)
            [{"match_phrase": {"message": search_value}}],
            # Strategy 2: Wildcard on message.keyword or message (works for keyword fields)
            [{"query_string": {"query": f"*{search_value}*", "fields": ["message", "message.keyword"], "analyze_wildcard": True}}],
            # Strategy 3: Multi-match across all fields (catches structured fields like TID, RRN)
            [{"multi_match": {"query": search_value, "fields": ["message", "message.keyword", "TID", "RRN", "MID", "tid", "rrn", "mid", "labels.*", "transaction.id"], "type": "phrase"}}],
        ]

        # Time windows to try: user-requested first, then expand if not found
        time_windows = [time_range]
        if time_range not in ("7d", "30d"):
            time_windows.append("7d")
        if "30d" not in time_windows:
            time_windows.append("30d")

        resp = None
        used_time_range = time_range
        for tw in time_windows:
            for strategy in search_strategies:
                query = {
                    "bool": {
                        "must": strategy + [
                            {"range": {"@timestamp": {"gte": f"now-{tw}", "lte": "now"}}},
                        ],
                        "should": [
                            {"match_phrase": {"message": {"query": "EXCEPTION_OCCURED", "boost": 1000.0}}},
                            {"match_phrase": {"message": {"query": "java.lang.NullPointerException", "boost": 1000.0}}},
                            {"match_phrase": {"message": {"query": "DB_RESPONSE", "boost": 500.0}}},
                            {"match_phrase": {"message": "FAIL"}},
                            {"match_phrase": {"message": "ERROR"}},
                        ]
                    }
                }
                try:
                    resp = es.search(index=indices, body={
                        "query": query, "size": 5,
                        "sort": [{"_score": {"order": "desc"}}, {"@timestamp": {"order": "desc"}}]
                    }, ignore_unavailable=True)
                except Exception:
                    resp = None
                if resp and resp["hits"]["hits"]:
                    used_time_range = tw
                    break
            if resp and resp["hits"]["hits"]:
                break

        if not resp or not resp["hits"]["hits"]:
            return _json({"error": "No transaction found", "search_value": search_value,
                          "hint": f"No logs matching '{search_value}' in transactions_sync-* or filebeat-*. "
                                  f"Searched up to last 30d with multiple strategies. Check if the ID is correct."})

        time_range = used_time_range
        results = []
        for hit_data in resp["hits"]["hits"]:
            hit = hit_data["_source"]
            msg = hit.get("message", "")
            if isinstance(msg, list):
                msg = msg[0]
            # Extract all [KEY: value] or [KEY= value] pairs from the log line
            pattern = r"\[([A-Z0-9_]+)[:=]\s*(.*?)\](?=\s*\[|$)"
            extracted = {k.strip(): v.strip() for k, v in re.findall(pattern, msg)}
            corr_id = extracted.get("CORRELATION_ID", "")
            if "-" in corr_id:
                parts = corr_id.split('-')
                if len(parts) >= 5:
                    extracted["MID"] = extracted.get("MID") or parts[1]
                    extracted["TID"] = extracted.get("TID") or parts[2]
            db_resp = extracted.get("DB_RESPONSE", "")
            event = extracted.get("EVENT", "")

            # If DB_RESPONSE not in brackets, extract known error patterns from raw log
            if not db_resp or db_resp == "N/A":
                err_patterns = [
                    r"(java\.sql\.\w+Exception:\s*ORA-\d+[^\]\[\n]{0,120})",
                    r"(java\.\w+\.\w*Exception[^\]\[\n]{0,120})",
                    r"(ORA-\d+:\s*[^\]\[\n]{0,120})",
                    r"(SQL\w*Error[^\]\[\n]{0,100})",
                    r"(NullPointerException[^\]\[\n]{0,80})",
                    r"(Connection\s*(?:refused|reset|timed?\s*out)[^\]\[\n]{0,80})",
                    r"(TIMEOUT[^\]\[\n]{0,80})",
                ]
                for ep in err_patterns:
                    em = re.search(ep, msg, re.IGNORECASE)
                    if em:
                        db_resp = em.group(1).strip()
                        break

            # Determine status from DB_RESPONSE + EVENT + message content
            fail_indicators = ["EXCEPTION", "NULLPOINTER", "FAIL", "ERROR", "ORA-",
                               "SQLSYNTAX", "TIMEOUT", "REFUSED", "REJECTED"]
            combined = (db_resp + " " + event + " " + msg).upper()
            is_fail = any(k in combined for k in fail_indicators)
            # Determine destination result from event name
            dest_status = "N/A"
            if "DATA_SENT_TO_DESTINATION_DB" in event:
                dest_status = "Sent to DB"
            elif "DATA_SENT_TO_DESTINATION_API" in event:
                dest_status = "Sent to API"
            elif "DATA_SENT_TO_CUSTOM_DESTINATION" in event:
                dest_status = "Sent to Custom"
            elif "EXCEPTION_OCCURED" in event:
                dest_status = "EXCEPTION"
            elif event:
                dest_status = event
            results.append({
                "status": "FAILURE" if is_fail else "SUCCESS",
                "application": extracted.get("APPLICATION", "N/A"),
                "destination": extracted.get("DESTINATION", "N/A"),
                "destination_result": dest_status,
                "event": event or "N/A",
                "db_response": db_resp or "N/A",
                "tid": extracted.get("TID", "N/A"),
                "mid": extracted.get("MID", "N/A"),
                "rrn": extracted.get("RRN", "N/A"),
                "bank_code": extracted.get("BANK_CODE", ""),
                "correlation_id": corr_id or "N/A",
                "server_name": extracted.get("SERVER_NAME", "N/A"),
                "server_ip": extracted.get("SERVER_IP", "N/A"),
                "reference_url": extracted.get("REFERENCE_URL", "N/A"),
                "remote_addr": extracted.get("REMOTE_ADDR", ""),
                "timestamp": hit.get("@timestamp", "N/A"),
                "index": hit_data.get("_index", ""),
                "message_snippet": msg[:600],
            })

        # Deduplicate — keep unique records by (status, event, destination, db_response)
        seen = set()
        unique = []
        for r in results:
            key = (r["status"], r["event"], r["destination"], r.get("db_response", "")[:80])
            if key not in seen:
                seen.add(key)
                unique.append(r)
        results = unique

        return _json({"search_value": search_value, "time_range": time_range, "total_found": len(results), "transactions": results})
    except Exception as e:
        return _json({"error": str(e), "search_value": search_value})


def get_security_alerts(time_range: str = "24h", severity: str = "") -> str:
    """Get security alerts from Elastic Security / Endpoint.
    severity: 'critical','high','medium','low' (optional)"""
    must = [{"range": {"@timestamp": {"gte": f"now-{time_range}", "lte": "now"}}}]
    if severity:
        must.append({"term": {"kibana.alert.severity": severity.lower()}})
    try:
        resp = es.search(
            index=".alerts-security.alerts-*,.siem-signals-*",
            body={
                "query": {"bool": {"must": must}},
                "aggs": {
                    "by_severity": {"terms": {"field": "kibana.alert.severity", "size": 10}},
                    "by_rule": {"terms": {"field": "kibana.alert.rule.name", "size": 20}},
                },
                "sort": [{"@timestamp": "desc"}], "size": 30,
                "_source": ["@timestamp", "kibana.alert.severity",
                            "kibana.alert.rule.name", "kibana.alert.reason",
                            "host.name", "user.name", "process.name", "event.action"],
            },
            ignore_unavailable=True,
        )
        buckets_sev = resp["aggregations"]["by_severity"]["buckets"]
        buckets_rule = resp["aggregations"]["by_rule"]["buckets"]
        hits = resp["hits"]["hits"]
        return _json({
            "time_range": time_range,
            "total_alerts": resp["hits"]["total"]["value"],
            "by_severity": {b["key"]: b["doc_count"] for b in buckets_sev},
            "top_rules": {b["key"]: b["doc_count"] for b in buckets_rule[:10]},
            "recent_alerts": [h["_source"] for h in hits],
        })
    except Exception as e:
        return _json({"error": str(e), "hint": "Check .alerts-security.* indices"})


def run_esql(query: str) -> str:
    """Execute a raw ES|QL query against Elasticsearch.
    Syntax: FROM index | WHERE ... | STATS ... BY ... | SORT ... | LIMIT ..."""
    try:
        resp = es.esql.query(body={"query": query})
        rows = _esql_to_dicts(resp)
        return _json({"rows": len(rows), "results": rows})
    except Exception as e:
        return _json({"error": str(e), "query": query})


def run_search(index: str, query_dsl: str, size: int = 20) -> str:
    """Run a raw Elasticsearch Query DSL search on any index.
    query_dsl: valid JSON string for the 'query' part."""
    try:
        body = json.loads(query_dsl) if isinstance(query_dsl, str) else query_dsl
        resp = es.search(
            index=index,
            body={"query": body, "size": size, "sort": [{"@timestamp": "desc"}]},
            ignore_unavailable=True,
        )
        hits = resp["hits"]["hits"]
        return _json({"index": index, "total": resp["hits"]["total"]["value"],
                       "returned": len(hits), "results": [h["_source"] for h in hits]})
    except Exception as e:
        return _json({"error": str(e), "index": index})


def search_events(query_text: str, time_range: str = "1h", service_name: str = "") -> str:
    """Search transaction events from transactions_sync-* and filebeat-* indices.
    Extracts structured fields: APPLICATION, EVENT, DESTINATION, RRN, TID, MID,
    DB_RESPONSE, API_RESPONSE, TIME_TAKEN_MS, CORRELATION_ID, etc."""
    must = [
        {"range": {"@timestamp": {"gte": f"now-{time_range}", "lte": "now"}}},
    ]
    # Add search terms
    search_terms = re.sub(r"(?i)\b(event|events|search|show|find|last|analyze|analyse)\b", "", query_text).strip()
    if search_terms:
        must.append({"match_phrase": {"message": search_terms}})

    try:
        resp = es.search(
            index="transactions_sync-*,filebeat-*",
            body={
                "query": {"bool": {"must": must}},
                "size": 30,
                "sort": [{"@timestamp": {"order": "desc"}}],
            },
            ignore_unavailable=True,
        )
        hits = resp["hits"]["hits"]
        events = []
        for hit in hits:
            src = hit.get("_source", {})
            msg = src.get("message", "")
            if isinstance(msg, list):
                msg = msg[0]
            # Extract structured fields from [KEY: VALUE] pattern
            pattern = r"\[([A-Z0-9_]+):\s*(.*?)\](?=\s*\[|$)"
            extracted = {k.strip(): v.strip() for k, v in re.findall(pattern, msg)}

            # Detect status
            db_resp = extracted.get("DB_RESPONSE", "")
            api_resp = extracted.get("API_RESPONSE", "")
            is_error = any(k in (db_resp + api_resp + msg).upper()
                           for k in ["ERROR", "EXCEPTION", "FAIL", "ORA-", "TIMEOUT", "RESET", "REFUSED"])

            # Parse log level and timestamp from message
            log_match = re.match(r"[\d-]+ [\d:,]+ (\w+)\s+(\S+)", msg)
            log_level = log_match.group(1) if log_match else ""
            log_name = log_match.group(2) if log_match else ""

            time_taken = extracted.get("TIME_TAKEN_MS", "")

            events.append({
                "timestamp": src.get("@timestamp", "N/A"),
                "status": "ERROR" if is_error else "OK",
                "log_level": log_level,
                "log_name": log_name,
                "application": extracted.get("APPLICATION", "N/A"),
                "event": extracted.get("EVENT", "N/A"),
                "destination": extracted.get("DESTINATION", "N/A"),
                "rrn": extracted.get("RRN", ""),
                "tid": extracted.get("TID", ""),
                "mid": extracted.get("MID", ""),
                "correlation_id": extracted.get("CORRELATION_ID", ""),
                "db_response": db_resp[:100] if db_resp else "",
                "api_response": api_resp[:100] if api_resp else "",
                "time_taken_ms": time_taken,
                "server_ip": extracted.get("SERVER_IP", ""),
                "remote_host": extracted.get("REMOTE_HOST", ""),
                "reference_url": extracted.get("REFERENCE_URL", ""),
            })

        # Summary stats
        error_count = sum(1 for e in events if e["status"] == "ERROR")
        apps = list(set(e["application"] for e in events if e["application"] != "N/A"))
        event_types = list(set(e["event"] for e in events if e["event"] != "N/A"))

        return _json({
            "time_range": time_range,
            "total_matches": resp["hits"]["total"]["value"],
            "returned": len(events),
            "error_count": error_count,
            "applications": apps,
            "event_types": event_types,
            "events": events,
        })
    except Exception as e:
        return _json({"error": str(e)})


def get_error_analysis(time_range: str = "1h", service_name: str = "") -> str:
    """Get top errors and exceptions from APM error indices.
    Shows: error type, message, count, affected service."""
    tr = _time_expr(time_range)
    svc_clause = f'\n  AND service.name == "{service_name}"' if service_name else ""
    query = f"""
FROM logs-apm.error-*,apm-*-error-*
| WHERE @timestamp > NOW() - {tr}{svc_clause}
| STATS
    count = COUNT(*),
    last_seen = MAX(@timestamp)
  BY error.exception.type, error.exception.message, service.name
| SORT count DESC
| LIMIT 30
"""
    try:
        resp = es.esql.query(body={"query": query})
        rows = _esql_to_dicts(resp)
        return _json({"time_range": time_range, "service": service_name or "all", "top_errors": rows})
    except Exception as e:
        return _json({"error": str(e), "hint": "Check logs-apm.error-* indices"})


# ═══════════════════════════════════════════════════════════════
#  EXTENDED ES TOOLS (from cr7258/elasticsearch-mcp-server)
#  Index CRUD, Document CRUD, Alias ops, Analyzer, Mappings
# ═══════════════════════════════════════════════════════════════

def get_index_detail(index_name: str) -> str:
    """Get mappings, settings, and aliases for a specific index."""
    try:
        resp = es.indices.get(index=index_name)
        result = {}
        for idx, info in resp.items():
            result[idx] = {
                "mappings": info.get("mappings", {}),
                "settings": info.get("settings", {}),
                "aliases": info.get("aliases", {}),
            }
        return _json(result)
    except Exception as e:
        return _json({"error": str(e)})


def create_index(index_name: str, mappings: str = "", settings: str = "") -> str:
    """Create a new Elasticsearch index with optional mappings and settings (JSON strings)."""
    try:
        body = {}
        if mappings:
            body["mappings"] = json.loads(mappings)
        if settings:
            body["settings"] = json.loads(settings)
        resp = es.indices.create(index=index_name, body=body if body else None)
        return _json({"created": index_name, "acknowledged": resp.get("acknowledged", True)})
    except Exception as e:
        return _json({"error": str(e)})


def delete_index(index_name: str) -> str:
    """Delete an Elasticsearch index. USE WITH CAUTION."""
    try:
        resp = es.indices.delete(index=index_name)
        return _json({"deleted": index_name, "acknowledged": resp.get("acknowledged", True)})
    except Exception as e:
        return _json({"error": str(e)})


def index_document(index_name: str, document: str, doc_id: str = "") -> str:
    """Index (create/update) a document. document must be a valid JSON string."""
    try:
        doc = json.loads(document)
        kwargs = {"index": index_name, "document": doc}
        if doc_id:
            kwargs["id"] = doc_id
        resp = es.index(**kwargs)
        return _json({"result": resp.get("result"), "id": resp.get("_id"), "index": index_name})
    except Exception as e:
        return _json({"error": str(e)})


def get_document(index_name: str, doc_id: str) -> str:
    """Get a single document by ID from an index."""
    try:
        resp = es.get(index=index_name, id=doc_id)
        return _json({"id": resp["_id"], "index": resp["_index"], "source": resp["_source"]})
    except Exception as e:
        return _json({"error": str(e)})


def delete_document(index_name: str, doc_id: str) -> str:
    """Delete a document by ID from an index."""
    try:
        resp = es.delete(index=index_name, id=doc_id)
        return _json({"result": resp.get("result"), "id": doc_id, "index": index_name})
    except Exception as e:
        return _json({"error": str(e)})


def delete_by_query(index_name: str, query_json: str) -> str:
    """Delete documents matching a Query DSL. query_json is the 'query' part as JSON string."""
    try:
        q = json.loads(query_json)
        resp = es.delete_by_query(index=index_name, body={"query": q})
        return _json({"deleted": resp.get("deleted", 0), "index": index_name})
    except Exception as e:
        return _json({"error": str(e)})


def list_aliases() -> str:
    """List all index aliases across the cluster."""
    try:
        resp = es.cat.aliases(format="json")
        aliases = [{"alias": a["alias"], "index": a["index"], "filter": a.get("filter", "-"),
                     "routing_index": a.get("routing.index", "-")} for a in resp]
        return _json({"total": len(aliases), "aliases": aliases[:100]})
    except Exception as e:
        return _json({"error": str(e)})


def get_alias(index_name: str) -> str:
    """Get alias information for a specific index."""
    try:
        resp = es.indices.get_alias(index=index_name)
        return _json(resp)
    except Exception as e:
        return _json({"error": str(e)})


def put_alias(index_name: str, alias_name: str) -> str:
    """Create or update an alias for an index."""
    try:
        resp = es.indices.put_alias(index=index_name, name=alias_name)
        return _json({"acknowledged": resp.get("acknowledged", True), "index": index_name, "alias": alias_name})
    except Exception as e:
        return _json({"error": str(e)})


def delete_alias(index_name: str, alias_name: str) -> str:
    """Delete an alias from an index."""
    try:
        resp = es.indices.delete_alias(index=index_name, name=alias_name)
        return _json({"acknowledged": resp.get("acknowledged", True), "deleted_alias": alias_name})
    except Exception as e:
        return _json({"error": str(e)})


def analyze_text(text: str, analyzer: str = "standard", index_name: str = "") -> str:
    """Analyze text using a specified analyzer. Returns tokens produced by the analyzer.
    Useful for debugging search queries and understanding tokenization."""
    try:
        body = {"text": text, "analyzer": analyzer}
        kwargs = {"body": body}
        if index_name:
            kwargs["index"] = index_name
        resp = es.indices.analyze(**kwargs)
        tokens = [{"token": t["token"], "start": t["start_offset"], "end": t["end_offset"],
                    "type": t["type"], "position": t["position"]} for t in resp.get("tokens", [])]
        return _json({"analyzer": analyzer, "text": text, "token_count": len(tokens), "tokens": tokens})
    except Exception as e:
        return _json({"error": str(e)})


def get_cluster_stats() -> str:
    """Get high-level cluster statistics — node counts, index counts, doc counts, storage size."""
    try:
        resp = es.cluster.stats()
        nodes = resp.get("nodes", {})
        indices = resp.get("indices", {})
        return _json({
            "cluster_name": resp.get("cluster_name"),
            "status": resp.get("status"),
            "node_count": nodes.get("count", {}).get("total", 0),
            "index_count": indices.get("count", 0),
            "doc_count": indices.get("docs", {}).get("count", 0),
            "store_size": indices.get("store", {}).get("size_in_bytes", 0),
            "jvm_heap_used": nodes.get("jvm", {}).get("mem", {}).get("heap_used_in_bytes", 0),
        })
    except Exception as e:
        return _json({"error": str(e)})


def get_index_mappings(index_name: str) -> str:
    """Get field mappings for a specific index — shows field names, types, analyzers."""
    try:
        resp = es.indices.get_mapping(index=index_name)
        return _json(resp)
    except Exception as e:
        return _json({"error": str(e)})
