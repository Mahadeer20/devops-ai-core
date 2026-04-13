"""
mcp_server.py — True MCP (Model Context Protocol) SSE Server
================================================================
Exposes ALL DevOps AI tools via MCP SSE protocol on port 60000.
LibreChat connects to http://<host>:60000/sse for tool discovery
and calls tools via JSON-RPC over SSE.

Uses fastmcp for the MCP protocol implementation.

TOOL NAMING CONVENTION:
  - Each tool has a clear, unique name that describes exactly what it does
  - Descriptions include keywords the LLM will see in user queries
  - Every tool returns formatted markdown + root cause analysis
"""

import json
import os
import sys

from fastmcp import FastMCP

from config import (
    MCP_PORT, MODULES_ENABLED, BOT_NAME, API_KEY,
    OLLAMA_URL, OLLAMA_MODEL, ANALYSIS_MODEL,
)

# ── Create MCP server ────────────────────────────────────────
mcp = FastMCP(
    name="DevOps-AI",
    instructions=(
        f"You are {BOT_NAME}, a DevOps AI assistant connected to a live Elasticsearch 9.x cluster, "
        "Jenkins CI/CD, Jira, Confluence, and RabbitMQ. "
        "You help engineers monitor infrastructure, analyze errors, trace transactions, "
        "and manage DevOps workflows. "
        "ALWAYS call a tool to fetch real data — NEVER fabricate data or make up numbers. "
        "Present results in clean markdown tables with clear summaries. "
        "When multiple tools could help, call the most specific one first. "
        "\n\nTOOL SELECTION GUIDE:\n"
        "- Cluster health/status/nodes/settings → use cluster_* tools\n"
        "- Service performance/latency/error rates → use apm_* tools\n"
        "- Log searching/severity/keywords → use log_search tool\n"
        "- Errors/exceptions/stack traces → use error_analysis tool\n"
        "- Transaction by RRN/TID/MID → use transaction_lookup tool\n"
        "- Infrastructure CPU/memory/disk → use host_metrics tool\n"
        "- Uptime/availability/down monitors → use uptime_status tool\n"
        "- RabbitMQ → use rabbitmq_* tools\n"
        "- Indices/data stores → use index_list tool\n"
        "- Custom ES|QL queries → use esql_query tool\n"
        "- Full system overview → use dashboard tool\n"
        "- Send email/report → use email_send_report tool\n"
        "- Detect email intent → use email_parse_intent tool\n"
        "- Security alert to boss → use email_boss_alert tool\n"
        "- Index CRUD (create/delete/mappings) → use es_create_index, es_delete_index, es_index_detail, es_index_mappings\n"
        "- Document CRUD → use es_index_document, es_get_document, es_delete_document, es_delete_by_query\n"
        "- Alias management → use es_list_aliases, es_get_alias, es_put_alias, es_delete_alias\n"
        "- Text analysis/tokenizer → use es_analyze_text\n"
        "- Pipeline status/stages → use jenkins_pipeline_status\n"
        "- Build artifacts → use jenkins_list_artifacts\n"
        "- Jenkins folders → use jenkins_folder_info\n"
        "- Create/update/transition Jira issues → use jira_create_issue, jira_update_issue, jira_transition_issue\n"
        "- Comment on Jira issues → use jira_add_comment, jira_get_comments\n"
        "- Link issues → use jira_link_issues\n"
        "- Jira boards/sprints → use jira_boards, jira_sprint_issues\n"
        "- Create/update/delete Confluence pages → use confluence_create_page, confluence_update_page, confluence_delete_page\n"
        "- Confluence comments → use confluence_add_comment, confluence_get_comments\n"
        "- Confluence labels → use confluence_get_labels, confluence_add_label\n"
    ),
)


# ═══════════════════════════════════════════════════════════════
#  ELASTIC / APM TOOLS
# ═══════════════════════════════════════════════════════════════

if MODULES_ENABLED.get("elastic"):
    from elastic.apm_fetch import (
        get_apm_overview, get_service_detail, get_uptime_status,
        get_host_metrics, get_slow_services, get_error_services,
        get_throughput_summary,
    )
    from elastic.elk_fetch import (
        search_logs, get_transaction_details, get_security_alerts,
        search_events, get_error_analysis, list_indices,
        get_cluster_health, get_cluster_settings, get_cluster_nodes,
        get_shard_allocation, run_esql, run_search,
        # Extended ES tools
        get_index_detail, create_index, delete_index,
        index_document, get_document, delete_document, delete_by_query,
        list_aliases, get_alias, put_alias, delete_alias,
        analyze_text, get_cluster_stats, get_index_mappings,
    )
    from elastic.rabbitmq_fetch import (
        get_rabbitmq_overview, get_rabbitmq_connections,
        get_rabbitmq_queues, get_rabbitmq_node_health,
        get_rabbitmq_exchanges,
    )
    from elastic.router import format_as_markdown as elastic_format
    from elastic.router import _get_dashboard
    from core.root_cause_engine import analyze_root_cause

    # ══════════════════════════════════════════════════════════
    # CLUSTER MANAGEMENT TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def cluster_health() -> str:
        """Get Elasticsearch cluster health and status. Returns cluster name, status (green/yellow/red),
        number of nodes, number of data nodes, active/unassigned/relocating shards, pending tasks,
        total indices count, total documents, and storage size.
        USE FOR: cluster health, cluster status, is cluster healthy, how many nodes, shard allocation,
        unassigned shards, cluster overview, Elasticsearch status."""
        data = get_cluster_health()
        return elastic_format("get_cluster_health", data)

    @mcp.tool()
    def cluster_settings() -> str:
        """Get ALL Elasticsearch cluster settings (persistent and transient).
        Returns shard allocation settings, recovery settings, routing configuration,
        rebalancing settings, and any custom cluster-level configuration.
        USE FOR: cluster settings, cluster configuration, fetch settings, allocation settings,
        cluster config, show settings, what are the cluster settings."""
        data = get_cluster_settings()
        return elastic_format("get_cluster_settings", data)

    @mcp.tool()
    def cluster_nodes() -> str:
        """Get detailed information about ALL Elasticsearch cluster nodes.
        Returns node name, IP address, roles (master/data/ingest), heap usage %, RAM usage %,
        CPU %, load averages (1m/5m/15m), disk total, disk used %, JDK version.
        USE FOR: node information, node details, list nodes, cluster nodes, node stats, 
        node resource usage, Elasticsearch nodes, how many nodes, node health,
        detailed node information, node CPU, node memory, node disk."""
        data = get_cluster_nodes()
        return elastic_format("get_cluster_nodes", data)

    @mcp.tool()
    def shard_allocation() -> str:
        """Get shard allocation across the Elasticsearch cluster. Shows every shard: which index,
        shard number, primary or replica, state (STARTED/UNASSIGNED/RELOCATING), document count,
        size, and which node it's on. Lists unassigned shards with reasons.
        USE FOR: shard allocation, unassigned shards, replica status, shard distribution,
        primary shards, shard health, replication status, shard problems."""
        data = get_shard_allocation()
        return elastic_format("get_shard_allocation", data)

    # ══════════════════════════════════════════════════════════
    # INDEX MANAGEMENT TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def index_list(filter: str = "") -> str:
        """List ALL Elasticsearch indices with document count, storage size, and health status.
        Optional filter to narrow by type: 'apm', 'filebeat', 'heartbeat', 'metrics', 'transactions',
        'zipkin', 'onboard', 'alert', 'security'.
        USE FOR: list indices, show indices, all indices, what indices exist, index health,
        index status, how many indices, data sources, available data, index list, 
        what data do we have, document count, index size."""
        data = list_indices(filter=filter)
        formatted = elastic_format("list_indices", data)
        return formatted

    # ══════════════════════════════════════════════════════════
    # APM / SERVICE PERFORMANCE TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def apm_overview(time_range: str = "1h") -> str:
        """Get APM overview for ALL services — shows each service with average latency (ms),
        P95 latency, total requests, failed count, throughput (RPM), and error rate %.
        USE FOR: all services, service overview, APM overview, what services are running,
        service health, service performance, error rates and latency, transaction latency,
        how many services, active services, service list, transaction performance,
        fetch service error rates, retrieve APM transactions, service error rates and latency data."""
        data = get_apm_overview(time_range=time_range)
        formatted = elastic_format("get_apm_overview", data)
        rca = analyze_root_cause("get_apm_overview", data)
        return formatted + (rca or "")

    @mcp.tool()
    def service_detail(service_name: str, time_range: str = "1h") -> str:
        """Deep-dive into ONE specific service — per-endpoint/transaction breakdown with
        P50/P95/P99 latency percentiles, request count, and error rate per transaction name.
        USE FOR: detail for [service], service breakdown, endpoint performance,
        transaction breakdown, P95 P99 for [service], how is [service] performing,
        check [service], [service] latency, [service] errors."""
        data = get_service_detail(service_name=service_name, time_range=time_range)
        formatted = elastic_format("get_service_detail", data)
        rca = analyze_root_cause("get_service_detail", data)
        return formatted + (rca or "")

    @mcp.tool()
    def slow_services(time_range: str = "1h", threshold_ms: int = 100) -> str:
        """Get ONLY slow services sorted by P95 latency — shows services exceeding the threshold.
        USE FOR: slow services, high latency, latency issues, performance problems,
        bottleneck, which service is slow, response time issues, sluggish, degraded."""
        data = get_slow_services(time_range=time_range, threshold_ms=threshold_ms)
        formatted = elastic_format("get_slow_services", data)
        rca = analyze_root_cause("get_slow_services", data)
        return formatted + (rca or "")

    @mcp.tool()
    def error_services(time_range: str = "1h") -> str:
        """Get services WITH ERRORS sorted by error count — shows which services are failing most.
        USE FOR: which service has errors, failing services, error rate by service,
        unhealthy services, problematic services, services with failures."""
        data = get_error_services(time_range=time_range)
        formatted = elastic_format("get_error_services", data)
        rca = analyze_root_cause("get_error_services", data)
        return formatted + (rca or "")

    @mcp.tool()
    def throughput(time_range: str = "1h") -> str:
        """Get throughput summary — requests per minute (RPM) per service, sorted by traffic volume.
        USE FOR: throughput, RPM, requests per minute, traffic, busiest service, API hits,
        how much traffic, request count, TPS, load, capacity."""
        data = get_throughput_summary(time_range=time_range)
        formatted = elastic_format("get_throughput", data)
        rca = analyze_root_cause("get_throughput", data)
        return formatted + (rca or "")

    # ══════════════════════════════════════════════════════════
    # UPTIME & HOST METRICS TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def uptime_status(time_range: str = "1h", status_filter: str = "") -> str:
        """Get uptime/heartbeat status for ALL monitored services — shows monitor name, URL,
        up/down status, average response time (ms), and availability percentage.
        Set status_filter='down' to show only down services.
        USE FOR: uptime, which services are down, availability, heartbeat, monitors,
        is [service] responding, down monitors, outage, downtime, connectivity,
        health check, service down, site down."""
        data = get_uptime_status(time_range=time_range, status_filter=status_filter)
        formatted = elastic_format("get_uptime_status", data)
        rca = analyze_root_cause("get_uptime_status", data)
        return formatted + (rca or "")

    @mcp.tool()
    def host_metrics(time_range: str = "1h", host_name: str = "") -> str:
        """Get infrastructure metrics from Metricbeat — CPU usage %, memory usage %,
        memory used (GB), and disk usage % for all hosts (or a specific host).
        USE FOR: CPU usage, memory usage, disk usage, host metrics, infrastructure,
        server load, resource usage, RAM, storage, disk space, high CPU, low memory,
        disk full, machine metrics, VM metrics, CPU statistics, node CPU,
        get CPU usage statistics for each node."""
        data = get_host_metrics(time_range=time_range, host_name=host_name)
        formatted = elastic_format("get_host_metrics", data)
        rca = analyze_root_cause("get_host_metrics", data)
        return formatted + (rca or "")

    # ══════════════════════════════════════════════════════════
    # LOG & ERROR SEARCH TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def log_search(query_text: str, time_range: str = "1h", log_level: str = "", service_name: str = "") -> str:
        """Search ALL log indices (filebeat, application logs, APM logs) by keyword, trace ID,
        or error message. Returns matching log entries with timestamp, message, log level,
        service name, host, and trace ID.
        Set log_level to filter: 'ERROR', 'WARN', 'INFO', 'DEBUG'.
        Set service_name to filter to one service.
        USE FOR: search logs, find in logs, grep logs, log search, search for [keyword],
        find [error message], show logs, get logs, filter logs, logs with severity level,
        error logs, warning logs, INFO logs, DEBUG logs, find trace ID, search keyword,
        check logs, recent logs, latest logs, application logs, get logs with severity,
        logs with certain severity level, find errors in logs, log level."""
        data = search_logs(query_text=query_text, time_range=time_range, log_level=log_level, service_name=service_name)
        formatted = elastic_format("search_logs", data)
        rca = analyze_root_cause("search_logs", data)
        return formatted + (rca or "")

    @mcp.tool()
    def error_analysis(time_range: str = "1h", service_name: str = "") -> str:
        """Get TOP errors and exceptions from APM — grouped by error type with count,
        message, and affected service. Shows the most frequent error types.
        USE FOR: errors, exceptions, top errors, find top error messages, what errors are happening,
        error analysis, stack traces, recently errors, most frequent errors, error count,
        NullPointerException, ORA errors, 500 errors, top error messages in logs,
        find the top error messages, what went wrong, critical errors."""
        data = get_error_analysis(time_range=time_range, service_name=service_name)
        formatted = elastic_format("get_error_analysis", data)
        rca = analyze_root_cause("get_error_analysis", data)
        return formatted + (rca or "")

    @mcp.tool()
    def security_alerts(time_range: str = "24h", severity: str = "") -> str:
        """Get security alerts from Elastic Security — threats, anomalies, endpoint detections.
        Filter by severity: 'critical', 'high', 'medium', 'low'.
        USE FOR: security alerts, threats, SIEM, detections, malware, intrusion,
        suspicious activity, attacks, vulnerabilities, anomalies."""
        data = get_security_alerts(time_range=time_range, severity=severity)
        return elastic_format("get_security_alerts", data)

    # ══════════════════════════════════════════════════════════
    # TRANSACTION TRACING TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def transaction_lookup(search_value: str, time_range: str = "24h") -> str:
        """Look up a specific transaction by RRN, TID, or MID. Returns full transaction details:
        status (SUCCESS/FAILURE), application, destination, event, DB response, error details,
        TID, MID, RRN, correlation ID, server info, and timestamp.
        USE FOR: RRN [number], TID [number], MID [number], find transaction, trace transaction,
        payment lookup, transaction details, search transaction."""
        data = get_transaction_details(search_value=search_value, time_range=time_range)
        formatted = elastic_format("get_transaction_details", data)
        rca = analyze_root_cause("get_transaction_details", data)
        return formatted + (rca or "")

    @mcp.tool()
    def event_search(query_text: str, time_range: str = "1h", service_name: str = "") -> str:
        """Search transaction events from transactions_sync and filebeat indices.
        Extracts structured fields: APPLICATION, EVENT, DESTINATION, RRN, TID, MID,
        DB_RESPONSE, API_RESPONSE, TIME_TAKEN_MS, CORRELATION_ID.
        USE FOR: search events, transaction events, failed transactions, event search,
        FAILURE events, sync status, destination result, data pushed."""
        data = search_events(query_text=query_text, time_range=time_range, service_name=service_name)
        formatted = elastic_format("search_events", data)
        rca = analyze_root_cause("search_events", data)
        return formatted + (rca or "")

    # ══════════════════════════════════════════════════════════
    # CUSTOM QUERY TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def esql_query(query: str) -> str:
        """Execute a raw ES|QL query against Elasticsearch. Use ES|QL syntax:
        FROM index-pattern | WHERE condition | STATS aggregation BY field | SORT field | LIMIT n.
        Example: FROM traces-apm-* | STATS count = COUNT(*) BY service.name | SORT count DESC
        USE FOR: ES|QL query, ESQL, custom query, run query, analytics query, FROM."""
        return run_esql(query)

    @mcp.tool()
    def dsl_query(index: str, query_dsl: str, size: int = 20) -> str:
        """Execute a raw Elasticsearch Query DSL (JSON) search on any index.
        query_dsl: valid JSON string for the 'query' part of the search body.
        USE FOR: custom search, raw query, Query DSL, advanced search, JSON query."""
        return run_search(index, query_dsl, size)

    # ══════════════════════════════════════════════════════════
    # DASHBOARD — COMBINED OVERVIEW
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def dashboard(time_range: str = "1h") -> str:
        """Get a FULL system dashboard — combines APM services overview, uptime status,
        and error analysis into one comprehensive report. Shows everything at a glance.
        USE FOR: dashboard, full report, system health, overall status, what's happening,
        health check, complete status, give me everything, system overview, current state,
        status report, health report, any problems, any issues."""
        data = _get_dashboard(time_range)
        formatted = elastic_format("dashboard", data)
        rca = analyze_root_cause("dashboard", data)
        return formatted + (rca or "")

    # ══════════════════════════════════════════════════════════
    # RABBITMQ TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def rabbitmq_overview(time_range: str = "15m") -> str:
        """Get RabbitMQ cluster overview — total nodes, connections, queues, messages, consumers,
        message rates, and cluster health status.
        USE FOR: RabbitMQ overview, RabbitMQ status, RabbitMQ health, RabbitMQ dashboard."""
        data = get_rabbitmq_overview(time_range=time_range)
        formatted = elastic_format("get_rabbitmq_overview", data)
        rca = analyze_root_cause("get_rabbitmq_overview", data)
        return formatted + (rca or "")

    @mcp.tool()
    def rabbitmq_connections(time_range: str = "15m") -> str:
        """Get RabbitMQ connections — channel count, state, idle/active connections, connected clients.
        USE FOR: RabbitMQ connections, active connections, idle connections, who is connected,
        how many connections, connection count, currently active connections."""
        data = get_rabbitmq_connections(time_range=time_range)
        formatted = elastic_format("get_rabbitmq_connections", data)
        rca = analyze_root_cause("get_rabbitmq_connections", data)
        return formatted + (rca or "")

    @mcp.tool()
    def rabbitmq_queues(time_range: str = "15m") -> str:
        """Get RabbitMQ queues — message depth, consumers, unacked messages, backed up queues.
        USE FOR: RabbitMQ queues, queue depth, message count, pending messages, unacknowledged,
        no consumers, backed up, stuck queue, queue health."""
        data = get_rabbitmq_queues(time_range=time_range)
        formatted = elastic_format("get_rabbitmq_queues", data)
        rca = analyze_root_cause("get_rabbitmq_queues", data)
        return formatted + (rca or "")

    @mcp.tool()
    def rabbitmq_node_health(time_range: str = "15m") -> str:
        """Get RabbitMQ node health — memory, disk, file descriptors, sockets, erlang processes.
        USE FOR: RabbitMQ node, RabbitMQ memory, RabbitMQ disk, node health, RabbitMQ resources."""
        data = get_rabbitmq_node_health(time_range=time_range)
        formatted = elastic_format("get_rabbitmq_node_health", data)
        rca = analyze_root_cause("get_rabbitmq_node_health", data)
        return formatted + (rca or "")

    @mcp.tool()
    def rabbitmq_exchanges(time_range: str = "15m") -> str:
        """Get RabbitMQ exchanges with publish/confirm/return message rates.
        USE FOR: RabbitMQ exchanges, exchange rates, message routing, publish rates."""
        data = get_rabbitmq_exchanges(time_range=time_range)
        return elastic_format("get_rabbitmq_exchanges", data)

    # ══════════════════════════════════════════════════════════
    # EXTENDED ES TOOLS — INDEX CRUD
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def es_index_detail(index_name: str) -> str:
        """Get mappings, settings, and aliases for a specific Elasticsearch index.
        USE FOR: index details, index mappings, index settings, index aliases, describe index,
        what fields are in [index], index schema, index info."""
        return get_index_detail(index_name)

    @mcp.tool()
    def es_index_mappings(index_name: str) -> str:
        """Get field mappings for an index — field names, types, analyzers.
        USE FOR: field types, mapping, schema, what fields, field list, field name types."""
        return get_index_mappings(index_name)

    @mcp.tool()
    def es_create_index(index_name: str, mappings: str = "", settings: str = "") -> str:
        """Create a new Elasticsearch index with optional mappings and settings (JSON strings).
        USE FOR: create index, new index, add index, make index."""
        return create_index(index_name, mappings=mappings, settings=settings)

    @mcp.tool()
    def es_delete_index(index_name: str) -> str:
        """Delete an Elasticsearch index. CAUTION: This is irreversible!
        USE FOR: delete index, remove index, drop index."""
        return delete_index(index_name)

    @mcp.tool()
    def es_cluster_stats() -> str:
        """Get high-level cluster statistics — node counts, index counts, doc totals, storage size.
        USE FOR: cluster stats, cluster statistics, total docs, total indices, storage size,
        how much data, cluster summary."""
        return get_cluster_stats()

    # ══════════════════════════════════════════════════════════
    # EXTENDED ES TOOLS — DOCUMENT CRUD
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def es_index_document(index_name: str, document: str, doc_id: str = "") -> str:
        """Index (create or update) a document. document must be a valid JSON string.
        USE FOR: index document, add document, create document, insert document,
        write to index, put document."""
        return index_document(index_name, document=document, doc_id=doc_id)

    @mcp.tool()
    def es_get_document(index_name: str, doc_id: str) -> str:
        """Get a single document by ID from an Elasticsearch index.
        USE FOR: get document, fetch document, read document, document by ID."""
        return get_document(index_name, doc_id=doc_id)

    @mcp.tool()
    def es_delete_document(index_name: str, doc_id: str) -> str:
        """Delete a document by ID from an Elasticsearch index.
        USE FOR: delete document, remove document."""
        return delete_document(index_name, doc_id=doc_id)

    @mcp.tool()
    def es_delete_by_query(index_name: str, query_json: str) -> str:
        """Delete documents matching a Query DSL. query_json is the 'query' part as JSON.
        USE FOR: delete by query, bulk delete, delete matching documents."""
        return delete_by_query(index_name, query_json=query_json)

    # ══════════════════════════════════════════════════════════
    # EXTENDED ES TOOLS — ALIASES
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def es_list_aliases() -> str:
        """List all index aliases across the cluster.
        USE FOR: list aliases, show aliases, all aliases, alias list."""
        return list_aliases()

    @mcp.tool()
    def es_get_alias(index_name: str) -> str:
        """Get alias information for a specific index.
        USE FOR: index alias, alias for [index], show alias."""
        return get_alias(index_name)

    @mcp.tool()
    def es_put_alias(index_name: str, alias_name: str) -> str:
        """Create or update an alias for an index.
        USE FOR: create alias, add alias, put alias, set alias."""
        return put_alias(index_name, alias_name=alias_name)

    @mcp.tool()
    def es_delete_alias(index_name: str, alias_name: str) -> str:
        """Delete an alias from an index.
        USE FOR: delete alias, remove alias."""
        return delete_alias(index_name, alias_name=alias_name)

    # ══════════════════════════════════════════════════════════
    # EXTENDED ES TOOLS — ANALYSIS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def es_analyze_text(text: str, analyzer: str = "standard", index_name: str = "") -> str:
        """Analyze text using an ES analyzer — shows token breakdown (useful for debugging search).
        Analyzers: standard, simple, whitespace, keyword, pattern, language-specific.
        USE FOR: analyze text, tokenize, tokenizer, how is text analyzed,
        debug search, search analyzer, text analysis."""
        return analyze_text(text, analyzer=analyzer, index_name=index_name)


# ═══════════════════════════════════════════════════════════════
#  JENKINS TOOLS
# ═══════════════════════════════════════════════════════════════

if MODULES_ENABLED.get("jenkins"):
    from jenkins import jenkins_fetch as jf

    @mcp.tool()
    def jenkins_list_jobs(folder: str = "") -> str:
        """List all Jenkins jobs with their status (SUCCESS/FAILED/UNSTABLE/BUILDING/DISABLED).
        Optionally filter by folder name.
        USE FOR: list jobs, all jobs, Jenkins jobs, show jobs, job status, which jobs exist,
        search jobs, what builds are there."""
        data = jf.list_jobs(folder=folder)
        return json.dumps(json.loads(data) if isinstance(data, str) else data, indent=2, default=str)

    @mcp.tool()
    def jenkins_job_info(job: str) -> str:
        """Get detailed info about a specific Jenkins job — status, last build numbers,
        health report, description, buildable flag, recent builds.
        USE FOR: job info, job details, job status, show job [name], check job [name],
        what is the status of [job], job health."""
        data = jf.get_job_info(job)
        return json.dumps(json.loads(data) if isinstance(data, str) else data, indent=2, default=str)

    @mcp.tool()
    def jenkins_build_history(job: str, count: int = 10) -> str:
        """Get build history for a Jenkins job — build number, result, duration, timestamp.
        USE FOR: build history, last builds, recent builds, build log, build status for [job],
        how many builds, build duration, build trend."""
        data = jf.get_job_builds(job, count=count)
        return json.dumps(json.loads(data) if isinstance(data, str) else data, indent=2, default=str)

    @mcp.tool()
    def jenkins_failed_builds(job: str = "", count: int = 5) -> str:
        """Get failed builds for a specific job, or ALL failed jobs if no job specified.
        USE FOR: failed builds, build failures, why did [job] fail, which builds failed,
        show all failed jobs, failing jobs, broken builds."""
        if job:
            data = jf.get_failed_builds(job, count=count)
        else:
            data = jf.get_all_failed_jobs()
        return json.dumps(json.loads(data) if isinstance(data, str) else data, indent=2, default=str)

    @mcp.tool()
    def jenkins_build_console(job: str, build: int) -> str:
        """Get console output / log for a specific Jenkins build.
        USE FOR: console log, build log, console output, show log for build [number],
        why did build fail, build output, build error."""
        data = jf.get_build_console(job, build)
        return json.dumps(json.loads(data) if isinstance(data, str) else data, indent=2, default=str)

    @mcp.tool()
    def jenkins_list_nodes() -> str:
        """List Jenkins build agents (nodes) with status, executors, and resource info.
        USE FOR: Jenkins nodes, agents, executors, which nodes are online/offline,
        node status, build agents, how many executors."""
        data = jf.list_nodes()
        return json.dumps(json.loads(data) if isinstance(data, str) else data, indent=2, default=str)

    @mcp.tool()
    def jenkins_queue() -> str:
        """Get Jenkins build queue — shows pending/waiting builds.
        USE FOR: build queue, pending builds, waiting builds, how many builds in queue,
        what is queued, builds waiting."""
        data = jf.get_queue()
        return json.dumps(json.loads(data) if isinstance(data, str) else data, indent=2, default=str)

    @mcp.tool()
    def jenkins_list_plugins(filter: str = "") -> str:
        """List installed Jenkins plugins, optionally filtered by name.
        USE FOR: plugins, installed plugins, show plugins, search plugins, Jenkins extensions."""
        data = jf.list_plugins(filter=filter)
        return json.dumps(json.loads(data) if isinstance(data, str) else data, indent=2, default=str)

    @mcp.tool()
    def jenkins_dashboard() -> str:
        """Get full Jenkins dashboard — system health with job count, queue size,
        nodes online/offline, executors busy/idle.
        USE FOR: Jenkins dashboard, Jenkins health, Jenkins overview, Jenkins status,
        Jenkins system info, how is Jenkins doing."""
        data = jf.get_system_health()
        return json.dumps(json.loads(data) if isinstance(data, str) else data, indent=2, default=str)

    # ══════════════════════════════════════════════════════════
    # EXTENDED JENKINS TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def jenkins_trigger_build(job: str, parameters: str = "") -> str:
        """Trigger a Jenkins build for a job. Optional parameters as JSON string.
        USE FOR: trigger build, run build, start build, kick off build, launch job,
        trigger [job], build [job], run [job]."""
        params = json.loads(parameters) if parameters else None
        return _safe_json(jf.trigger_build(job, parameters=params))

    @mcp.tool()
    def jenkins_search_jobs(query: str) -> str:
        """Search Jenkins jobs by name.
        USE FOR: find job, search job, which job, job search, look for job."""
        return _safe_json(jf.search_jobs(query))

    @mcp.tool()
    def jenkins_build_info(job: str, build: int) -> str:
        """Get detailed info about a specific build — result, duration, parameters, changes.
        USE FOR: build info, build details, build [number] for [job], build result."""
        return _safe_json(jf.get_build_info(job, build))

    @mcp.tool()
    def jenkins_pipeline_status(job: str) -> str:
        """Get pipeline stage/step status for the last build — shows stage names, durations, pass/fail.
        USE FOR: pipeline status, pipeline stages, stage status, which stage failed,
        pipeline result, pipeline steps, stage duration."""
        return _safe_json(jf.get_pipeline_status(job))

    @mcp.tool()
    def jenkins_list_artifacts(job: str, build: int = 0) -> str:
        """List build artifacts for a specific build (default: last build).
        USE FOR: build artifacts, download artifact, list artifacts, job artifacts,
        build outputs, what was produced."""
        return _safe_json(jf.list_build_artifacts(job, build_number=build))

    @mcp.tool()
    def jenkins_folder_info(folder: str) -> str:
        """Get info about a Jenkins folder — its jobs, views, and description.
        USE FOR: folder info, folder jobs, what's in folder, folder contents."""
        return _safe_json(jf.get_folder_info(folder))

    @mcp.tool()
    def jenkins_create_job(job_name: str, job_type: str = "freestyle") -> str:
        """Create a new Jenkins job (freestyle or pipeline).
        USE FOR: create job, new job, add job, make pipeline, create pipeline."""
        return _safe_json(jf.create_job(job_name, job_type=job_type))

    @mcp.tool()
    def jenkins_delete_job(job_name: str) -> str:
        """Delete a Jenkins job. CAUTION: Irreversible!
        USE FOR: delete job, remove job."""
        return _safe_json(jf.delete_job(job_name))

    @mcp.tool()
    def jenkins_disable_job(job_name: str) -> str:
        """Disable a Jenkins job.
        USE FOR: disable job, deactivate job, pause job."""
        return _safe_json(jf.disable_job(job_name))

    @mcp.tool()
    def jenkins_enable_job(job_name: str) -> str:
        """Enable a previously disabled Jenkins job.
        USE FOR: enable job, activate job, resume job."""
        return _safe_json(jf.enable_job(job_name))

    @mcp.tool()
    def jenkins_server_info() -> str:
        """Get Jenkins server version and basic system info.
        USE FOR: Jenkins version, server info, Jenkins info."""
        return _safe_json(jf.get_server_info())

    @mcp.tool()
    def jenkins_all_building() -> str:
        """Get all currently building jobs.
        USE FOR: what's building, currently running, active builds, running builds."""
        return _safe_json(jf.get_all_building_jobs())

    @mcp.tool()
    def jenkins_list_views() -> str:
        """List all Jenkins views.
        USE FOR: Jenkins views, list views, show views."""
        return _safe_json(jf.list_views())


# ═══════════════════════════════════════════════════════════════
#  JIRA TOOLS
# ═══════════════════════════════════════════════════════════════

def _safe_json(data) -> str:
    """Safely convert data to JSON string — handles str and dict."""
    if isinstance(data, str):
        try:
            return json.dumps(json.loads(data), indent=2, default=str)
        except Exception:
            return data
    return json.dumps(data, indent=2, default=str)


if MODULES_ENABLED.get("jira"):
    from jira import jira_fetch as ji

    @mcp.tool()
    def jira_get_issue(issue_key: str) -> str:
        """Get a specific Jira ticket by key (e.g., PROJ-123, TPCE-456).
        Returns: summary, status, assignee, priority, description, comments, labels, components.
        USE FOR: show ticket [KEY], get issue [KEY], PROJ-123, ticket details, issue details."""
        return _safe_json(ji.get_issue(issue_key))

    @mcp.tool()
    def jira_my_issues(status: str = "open") -> str:
        """Get Jira tickets assigned to the current user. Filter by status: 'open', 'closed', 'all'.
        USE FOR: my tickets, my issues, assigned to me, my tasks, my open tickets,
        my closed tickets, what's assigned to me, my Jira tickets, my work."""
        return _safe_json(ji.get_my_issues(status=status))

    @mcp.tool()
    def jira_search(jql: str) -> str:
        """Search Jira issues using JQL (Jira Query Language) — auto-scoped to current user.
        Examples: 'status = "In Progress"', 'priority = High', 'labels = deployment',
        'created >= -7d', 'text ~ "login bug"'.
        USE FOR: search Jira, find issues, search tickets, JQL query, find bugs,
        search by label, search by component, advanced search, find tickets about [topic]."""
        return _safe_json(ji.search_issues(jql=jql))

    @mcp.tool()
    def jira_list_projects() -> str:
        """List all Jira projects the current user has access to.
        USE FOR: list projects, my projects, available projects, Jira projects, which projects."""
        return _safe_json(ji.list_projects())

    # ══════════════════════════════════════════════════════════
    # EXTENDED JIRA TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def jira_create_issue(project: str, summary: str, issue_type: str = "Task", description: str = "", priority: str = "Medium") -> str:
        """Create a new Jira issue in a project.
        USE FOR: create ticket, new issue, create bug, create task, open ticket,
        raise issue, new Jira ticket, file bug, create story."""
        return _safe_json(ji.create_issue(project, summary, issue_type=issue_type, description=description, priority=priority))

    @mcp.tool()
    def jira_update_issue(issue_key: str, fields_json: str) -> str:
        """Update fields on an existing Jira issue. fields_json is a JSON string of fields to update.
        Example: '{"summary": "New title", "priority": {"name": "High"}}'
        USE FOR: update ticket, edit issue, change priority, change summary, modify issue, update Jira."""
        return _safe_json(ji.update_issue(issue_key, fields_json))

    @mcp.tool()
    def jira_get_transitions(issue_key: str) -> str:
        """Get available workflow transitions for a Jira issue — shows what status changes are possible.
        USE FOR: available transitions, what statuses can I move to, workflow transitions, next status."""
        return _safe_json(ji.get_transitions(issue_key))

    @mcp.tool()
    def jira_transition_issue(issue_key: str, transition_id: str, comment: str = "") -> str:
        """Transition a Jira issue to a new status. Use jira_get_transitions to find the transition_id.
        USE FOR: move issue, change status, transition ticket, close issue, reopen issue,
        move to done, move to in progress, resolve issue."""
        return _safe_json(ji.transition_issue(issue_key, transition_id, comment=comment))

    @mcp.tool()
    def jira_add_comment(issue_key: str, body: str) -> str:
        """Add a comment to a Jira issue.
        USE FOR: comment on ticket, add comment, add note, post comment to issue."""
        return _safe_json(ji.add_comment(issue_key, body))

    @mcp.tool()
    def jira_get_comments(issue_key: str) -> str:
        """Get all comments on a Jira issue.
        USE FOR: show comments, get comments, issue comments, ticket comments, read comments."""
        return _safe_json(ji.get_issue_comments(issue_key))

    @mcp.tool()
    def jira_link_issues(inward_key: str, outward_key: str, link_type: str = "Relates") -> str:
        """Link two Jira issues together. Types: 'Relates', 'Blocks', 'Clones', 'Duplicate'.
        USE FOR: link issues, relate issues, block issue, duplicate issue, connect tickets."""
        return _safe_json(ji.link_issues(inward_key, outward_key, link_type=link_type))

    @mcp.tool()
    def jira_boards() -> str:
        """List all Jira Scrum/Kanban boards.
        USE FOR: list boards, show boards, Scrum boards, Kanban boards, agile boards."""
        return _safe_json(ji.get_boards())

    @mcp.tool()
    def jira_sprint_issues(sprint_id: int) -> str:
        """Get all issues in a specific sprint.
        USE FOR: sprint issues, sprint tasks, sprint backlog, what's in sprint, sprint tickets."""
        return _safe_json(ji.get_sprint_issues(sprint_id))

    @mcp.tool()
    def jira_project_status(project_key: str, time_range: str = "") -> str:
        """Get issue count by status for a project — To Do, In Progress, In Review, Done.
        USE FOR: project status, project breakdown, how many tickets, project progress, burndown."""
        return _safe_json(ji.get_project_status(project_key, time_range=time_range))


# ═══════════════════════════════════════════════════════════════
#  CONFLUENCE TOOLS
# ═══════════════════════════════════════════════════════════════

if MODULES_ENABLED.get("confluence"):
    from confluence import confluence_fetch as cf

    @mcp.tool()
    def confluence_search(query: str) -> str:
        """Search Confluence pages by keyword, title, or label. Returns matching pages with
        title, space, last modified date, and author.
        USE FOR: search Confluence, find page, search documentation, search for [keyword],
        find runbook, search wiki, find knowledge base article, search docs."""
        return _safe_json(cf.search_content(query=query))

    @mcp.tool()
    def confluence_list_spaces() -> str:
        """List all accessible Confluence spaces with name, key, and type.
        USE FOR: list spaces, show spaces, available spaces, Confluence spaces, which spaces."""
        return _safe_json(cf.list_spaces())

    @mcp.tool()
    def confluence_recent_pages() -> str:
        """Get recently modified Confluence pages across all accessible spaces.
        USE FOR: recent pages, recently updated, latest pages, what was changed recently,
        recent activity, my pages, recently modified."""
        return _safe_json(cf.get_recent_pages())

    @mcp.tool()
    def confluence_get_page(page_id: str) -> str:
        """Get a specific Confluence page by its numeric ID. Returns full page content.
        USE FOR: show page [ID], get page [ID], open page, page content, page details."""
        return _safe_json(cf.get_page(page_id=page_id))

    # ══════════════════════════════════════════════════════════
    # EXTENDED CONFLUENCE TOOLS
    # ══════════════════════════════════════════════════════════

    @mcp.tool()
    def confluence_get_page_by_title(space_key: str, title: str) -> str:
        """Find a Confluence page by its title in a specific space.
        USE FOR: find page by title, get page by name, page in space, look up page."""
        return _safe_json(cf.get_page_by_title(space_key, title))

    @mcp.tool()
    def confluence_space_pages(space_key: str, limit: int = 25) -> str:
        """List pages in a specific Confluence space.
        USE FOR: pages in space, space content, list pages in [space], space pages."""
        return _safe_json(cf.get_space_pages(space_key, limit=limit))

    @mcp.tool()
    def confluence_create_page(space_key: str, title: str, body: str, parent_id: str = "") -> str:
        """Create a new Confluence page in a space.
        USE FOR: create page, new page, add page, write page, new wiki page."""
        return _safe_json(cf.create_page(space_key, title, body, parent_id=parent_id or None))

    @mcp.tool()
    def confluence_update_page(page_id: str, title: str, body: str, version_comment: str = "") -> str:
        """Update an existing Confluence page (auto-increments version).
        USE FOR: update page, edit page, modify page, change page content."""
        return _safe_json(cf.update_page(page_id, title, body, version_comment=version_comment))

    @mcp.tool()
    def confluence_delete_page(page_id: str) -> str:
        """Delete a Confluence page. CAUTION: Irreversible!
        USE FOR: delete page, remove page."""
        return _safe_json(cf.delete_page(page_id))

    @mcp.tool()
    def confluence_add_comment(page_id: str, comment_body: str) -> str:
        """Add a comment to a Confluence page.
        USE FOR: comment on page, add page comment, post comment."""
        return _safe_json(cf.add_page_comment(page_id, comment_body))

    @mcp.tool()
    def confluence_get_comments(page_id: str) -> str:
        """Get all comments on a Confluence page.
        USE FOR: page comments, show comments, read comments on page."""
        return _safe_json(cf.get_page_comments(page_id))

    @mcp.tool()
    def confluence_get_labels(page_id: str) -> str:
        """Get labels on a Confluence page.
        USE FOR: page labels, show labels, tags on page."""
        return _safe_json(cf.get_page_labels(page_id))

    @mcp.tool()
    def confluence_add_label(page_id: str, label_name: str) -> str:
        """Add a label/tag to a Confluence page.
        USE FOR: add label, tag page, label page."""
        return _safe_json(cf.add_page_label(page_id, label_name))


# ═══════════════════════════════════════════════════════════════
#  EMAIL TOOLS
# ═══════════════════════════════════════════════════════════════

from email_service.mailer import send_result_email, send_boss_alert, extract_email_request

@mcp.tool()
def email_send_report(
    to_email: str,
    subject: str,
    body: str,
    module: str = "",
    tool_name: str = "",
    user_query: str = "",
    attachment_format: str = "csv",
) -> str:
    """Send an email report with optional CSV/JSON attachment.
    The body should contain the formatted results to email.
    Module can be: elastic, jenkins, jira, confluence.
    USE FOR: send email, mail results, email report, send to email,
    forward results, share report, mail this to, send details to."""
    return send_result_email(
        to_email=to_email,
        subject=subject,
        body_text=body,
        data=None,
        attachment_format=attachment_format,
        module=module,
        tool_name=tool_name,
        user_query=user_query,
    )


@mcp.tool()
def email_boss_alert(
    module: str,
    action: str,
    user_display: str,
    username: str,
    detail: str,
) -> str:
    """Send a security alert email to the AI Boss when unauthorized access is detected.
    USE FOR: alert boss, notify admin, security alert email, unauthorized access alert."""
    from config import AI_BOSS_EMAIL
    return send_boss_alert(
        boss_email=AI_BOSS_EMAIL,
        module=module,
        action=action,
        user_display=user_display,
        username=username,
        detail=detail,
    )


@mcp.tool()
def email_parse_intent(message: str) -> str:
    """Parse a user message for email intent — detects email address and format (csv/json).
    Returns JSON with email and format if found, or 'no email intent' if not.
    USE FOR: check if user wants email, extract email from message, detect email request."""
    result = extract_email_request(message)
    if result:
        return json.dumps(result, indent=2)
    return json.dumps({"intent": "none", "message": "No email intent detected in the message."})


# ═══════════════════════════════════════════════════════════════
#  RUN MCP SERVER
# ═══════════════════════════════════════════════════════════════

def run():
    """Start the MCP SSE server on MCP_PORT."""
    enabled = [m for m, v in MODULES_ENABLED.items() if v]
    print(f"\n{'='*60}")
    print(f"  {BOT_NAME} — MCP Server (SSE)")
    print(f"  Port:    {MCP_PORT}")
    print(f"  SSE URL: http://0.0.0.0:{MCP_PORT}/sse")
    print(f"  Modules: {', '.join(enabled)}")
    tools = len(mcp._tool_manager._tools) if hasattr(mcp, '_tool_manager') else "?"
    print(f"  Tools:   {tools} registered")
    print(f"{'='*60}\n")
    mcp.run(transport="sse", host="0.0.0.0", port=MCP_PORT)
