"""
rabbitmq_fetch.py — RabbitMQ Metrics Fetcher
==============================================
All RabbitMQ-related queries from Metricbeat data in Elasticsearch:
  - Overview (nodes, connections, queues, messages)
  - Connections (highest, idle/unused, by node)
  - Queues (highest depth, consumers, unacked)
  - Node health (memory, disk, file descriptors, sockets)
  - Exchanges & message rates
"""

import json
import urllib3
from elasticsearch import Elasticsearch
from config import ES_URL, ES_USER, ES_PASSWORD

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ── Config (same ES client) ──────────────────────────────────

es = Elasticsearch(
    ES_URL,
    basic_auth=(ES_USER, ES_PASSWORD),
    verify_certs=False,
    ssl_show_warn=False,
    request_timeout=30,
    max_retries=2,
    retry_on_timeout=True,
)

# ── Metricbeat RabbitMQ index pattern ─────────────────────────
_RMQ_INDEX = "metricbeat-*"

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


# ══════════════════════════════════════════════════════════════
# RABBITMQ TOOLS
# ══════════════════════════════════════════════════════════════

def get_rabbitmq_overview(time_range: str = "15m") -> str:
    """Get RabbitMQ cluster overview: node count, total connections,
    total queues, total messages, consumers.  Compares start vs end of
    time window so different ranges show different resource deltas.
    Use when user asks 'rabbitmq overview', 'rabbitmq status', 'show rabbitmq'."""
    body = {
        "size": 0,
        "query": {
            "bool": {
                "filter": [
                    {"range": {"@timestamp": {"gte": f"now-{time_range}"}}},
                    {"term": {"metricset.module": "rabbitmq"}},
                ]
            }
        },
        "aggs": {
            "by_node": {
                "terms": {"field": "rabbitmq.node.name", "size": 50},
                "aggs": {
                    "latest": {
                        "top_hits": {
                            "size": 1,
                            "sort": [{"@timestamp": "desc"}],
                            "_source": [
                                "rabbitmq.node.*",
                                "host.name",
                                "@timestamp",
                            ],
                        }
                    },
                    "earliest": {
                        "top_hits": {
                            "size": 1,
                            "sort": [{"@timestamp": "asc"}],
                            "_source": [
                                "rabbitmq.node.mem.used.bytes",
                                "rabbitmq.node.gc.num.count",
                                "rabbitmq.node.io.read.bytes",
                                "rabbitmq.node.io.write.bytes",
                                "@timestamp",
                            ],
                        }
                    },
                    "min_ts": {"min": {"field": "@timestamp"}},
                    "max_ts": {"max": {"field": "@timestamp"}},
                }
            },
            "total_connections": {
                "filter": {"term": {"metricset.name": "connection"}},
                "aggs": {"unique": {"cardinality": {"field": "rabbitmq.connection.name"}}}
            },
            "total_queues": {
                "filter": {"term": {"metricset.name": "queue"}},
                "aggs": {"unique": {"cardinality": {"field": "rabbitmq.queue.name"}}}
            },
            "doc_count": {"value_count": {"field": "@timestamp"}},
        }
    }
    try:
        resp = es.search(index=_RMQ_INDEX, body=body)
        aggs = resp.get("aggregations", {})
        nodes = []
        for bucket in aggs.get("by_node", {}).get("buckets", []):
            hit = bucket["latest"]["hits"]["hits"][0]["_source"] if bucket["latest"]["hits"]["hits"] else {}
            node_data = hit.get("rabbitmq", {}).get("node", {})
            early_hit = bucket["earliest"]["hits"]["hits"][0]["_source"] if bucket["earliest"]["hits"]["hits"] else {}
            early_node = early_hit.get("rabbitmq", {}).get("node", {})
            mem_now = (node_data.get("mem", {}).get("used", {}).get("bytes", 0) or 0)
            mem_start = (early_node.get("mem", {}).get("used", {}).get("bytes", 0) or 0)
            gc_now = node_data.get("gc", {}).get("num", {}).get("count", 0) or 0
            gc_start = early_node.get("gc", {}).get("num", {}).get("count", 0) or 0
            nodes.append({
                "node": bucket["key"],
                "host": hit.get("host", {}).get("name", "N/A"),
                "uptime_days": round((node_data.get("uptime", 0) or 0) / 86400000, 1),
                "mem_used_mb": round(mem_now / 1048576, 1),
                "mem_limit_mb": round((node_data.get("mem", {}).get("limit", {}).get("bytes", 0) or 0) / 1048576, 1),
                "mem_delta_mb": round((mem_now - mem_start) / 1048576, 2),
                "fd_used": node_data.get("fd", {}).get("used", 0),
                "fd_total": node_data.get("fd", {}).get("total", 0),
                "sockets_used": node_data.get("socket", {}).get("used", 0),
                "sockets_total": node_data.get("socket", {}).get("total", 0),
                "disk_free_mb": round((node_data.get("disk", {}).get("free", {}).get("bytes", 0) or 0) / 1048576, 1),
                "proc_used": node_data.get("proc", {}).get("used", 0),
                "proc_total": node_data.get("proc", {}).get("total", 0),
                "run_queue": node_data.get("run", {}).get("queue", 0),
                "gc_count": gc_now,
                "gc_delta": max(gc_now - gc_start, 0),
                "first_seen": bucket.get("min_ts", {}).get("value_as_string", ""),
                "last_seen": bucket.get("max_ts", {}).get("value_as_string", ""),
            })
        total_conn = aggs.get("total_connections", {}).get("unique", {}).get("value", 0)
        total_queues = aggs.get("total_queues", {}).get("unique", {}).get("value", 0)
        data_points = aggs.get("doc_count", {}).get("value", 0)
        return _json({
            "time_range": time_range,
            "data_points_in_window": data_points,
            "node_count": len(nodes),
            "total_connections": total_conn,
            "total_queues": total_queues,
            "nodes": nodes,
        })
    except Exception as e:
        return _json({"error": str(e), "hint": "Check if metricbeat-* indices have rabbitmq data"})


def get_rabbitmq_connections(time_range: str = "15m") -> str:
    """Get all RabbitMQ connections with channel count, state, sent/received rates.
    Shows: highest channel connections, idle connections, connection details.
    Compares start vs end of time window to show changes (new/closed connections, traffic delta).
    Use when user asks 'rabbitmq connections', 'highest connection', 'unused connection', 'idle connection'."""
    body = {
        "size": 0,
        "query": {
            "bool": {
                "filter": [
                    {"range": {"@timestamp": {"gte": f"now-{time_range}"}}},
                    {"term": {"metricset.name": "connection"}},
                ]
            }
        },
        "aggs": {
            "by_connection": {
                "terms": {"field": "rabbitmq.connection.name", "size": 200},
                "aggs": {
                    "latest": {
                        "top_hits": {
                            "size": 1,
                            "sort": [{"@timestamp": "desc"}],
                            "_source": [
                                "rabbitmq.connection.*",
                                "rabbitmq.node.name",
                                "host.name",
                                "@timestamp",
                            ],
                        }
                    },
                    "earliest": {
                        "top_hits": {
                            "size": 1,
                            "sort": [{"@timestamp": "asc"}],
                            "_source": [
                                "rabbitmq.connection.octet_count.*",
                                "rabbitmq.connection.channels",
                                "@timestamp",
                            ],
                        }
                    },
                    "min_ts": {"min": {"field": "@timestamp"}},
                    "max_ts": {"max": {"field": "@timestamp"}},
                }
            }
        }
    }
    try:
        resp = es.search(index=_RMQ_INDEX, body=body)
        buckets = resp.get("aggregations", {}).get("by_connection", {}).get("buckets", [])
        connections = []
        for bucket in buckets:
            hit = bucket["latest"]["hits"]["hits"][0]["_source"] if bucket["latest"]["hits"]["hits"] else {}
            conn = hit.get("rabbitmq", {}).get("connection", {})
            channels = conn.get("channels", 0) or 0
            state = conn.get("state", "unknown")
            octet_count = conn.get("octet_count", {})
            sent = octet_count.get("sent", 0) or 0
            received = octet_count.get("received", 0) or 0

            # Compare earliest vs latest for traffic delta
            early_hit = bucket["earliest"]["hits"]["hits"][0]["_source"] if bucket["earliest"]["hits"]["hits"] else {}
            early_conn = early_hit.get("rabbitmq", {}).get("connection", {})
            early_octet = early_conn.get("octet_count", {})
            early_sent = early_octet.get("sent", 0) or 0
            early_received = early_octet.get("received", 0) or 0
            delta_sent = sent - early_sent
            delta_received = received - early_received

            connections.append({
                "name": bucket["key"],
                "node": hit.get("rabbitmq", {}).get("node", {}).get("name", "N/A"),
                "host": conn.get("host", "N/A"),
                "port": conn.get("port", "N/A"),
                "vhost": conn.get("vhost", "/"),
                "user": conn.get("user", "N/A"),
                "state": state,
                "channels": channels,
                "sent_bytes": sent,
                "received_bytes": received,
                "sent_mb": round(sent / 1048576, 2),
                "received_mb": round(received / 1048576, 2),
                "delta_sent_mb": round(max(delta_sent, 0) / 1048576, 2),
                "delta_received_mb": round(max(delta_received, 0) / 1048576, 2),
                "type": conn.get("type", "N/A"),
                "frame_max": conn.get("frame_max", 0),
                "packet_count_sent": conn.get("packet_count", {}).get("sent", 0) or 0,
                "packet_count_received": conn.get("packet_count", {}).get("received", 0) or 0,
                "packet_count_pending": conn.get("packet_count", {}).get("pending", 0) or 0,
                "peer_host": conn.get("peer", {}).get("host", "N/A"),
                "peer_port": conn.get("peer", {}).get("port", "N/A"),
                "first_seen": bucket.get("min_ts", {}).get("value_as_string", ""),
                "last_seen": bucket.get("max_ts", {}).get("value_as_string", ""),
            })
        # Sort by channels DESC for "highest connection"
        by_channels = sorted(connections, key=lambda c: c["channels"], reverse=True)
        # Idle/unused: state != running OR channels == 0 OR zero traffic delta in window
        idle = [c for c in connections if c["channels"] == 0
                or c["state"] not in ("running",)
                or (c["delta_sent_mb"] == 0 and c["delta_received_mb"] == 0)]

        # Per-user connection summary
        user_counts = {}
        for c in connections:
            u = c.get("user", "N/A")
            if u not in user_counts:
                user_counts[u] = {"connections": 0, "channels": 0, "sent_mb": 0.0, "received_mb": 0.0, "vhosts": set()}
            user_counts[u]["connections"] += 1
            user_counts[u]["channels"] += c.get("channels", 0)
            user_counts[u]["sent_mb"] += c.get("delta_sent_mb", 0)
            user_counts[u]["received_mb"] += c.get("delta_received_mb", 0)
            user_counts[u]["vhosts"].add(c.get("vhost", "/"))
        users_summary = []
        for u, info in sorted(user_counts.items(), key=lambda x: x[1]["connections"], reverse=True):
            users_summary.append({
                "user": u,
                "connections": info["connections"],
                "total_channels": info["channels"],
                "traffic_sent_mb": round(info["sent_mb"], 2),
                "traffic_received_mb": round(info["received_mb"], 2),
                "vhosts": list(info["vhosts"]),
            })

        # Per-vhost summary
        vhost_counts = {}
        for c in connections:
            v = c.get("vhost", "/")
            if v not in vhost_counts:
                vhost_counts[v] = {"connections": 0, "channels": 0}
            vhost_counts[v]["connections"] += 1
            vhost_counts[v]["channels"] += c.get("channels", 0)
        vhosts_summary = [{"vhost": v, **info} for v, info in sorted(vhost_counts.items(), key=lambda x: x[1]["connections"], reverse=True)]

        return _json({
            "time_range": time_range,
            "total_connections": len(connections),
            "idle_count": len(idle),
            "connections_by_channels": by_channels[:30],
            "idle_connections": idle[:30],
            "users_summary": users_summary,
            "vhosts_summary": vhosts_summary,
        })
    except Exception as e:
        return _json({"error": str(e), "hint": "Check if metricbeat-* has rabbitmq.connection data"})


def get_rabbitmq_queues(time_range: str = "15m") -> str:
    """Get all RabbitMQ queues with message depth, consumers, unacked messages.
    Compares start vs end of time window to show depth changes.
    Shows: highest queue depth, queues without consumers, unacked messages.
    Use when user asks 'rabbitmq queues', 'highest queue', 'queue depth', 'unacked', 'no consumer'."""
    body = {
        "size": 0,
        "query": {
            "bool": {
                "filter": [
                    {"range": {"@timestamp": {"gte": f"now-{time_range}"}}},
                    {"term": {"metricset.name": "queue"}},
                ]
            }
        },
        "aggs": {
            "by_queue": {
                "terms": {"field": "rabbitmq.queue.name", "size": 200},
                "aggs": {
                    "latest": {
                        "top_hits": {
                            "size": 1,
                            "sort": [{"@timestamp": "desc"}],
                            "_source": [
                                "rabbitmq.queue.*",
                                "rabbitmq.node.name",
                                "host.name",
                                "@timestamp",
                            ],
                        }
                    },
                    "earliest": {
                        "top_hits": {
                            "size": 1,
                            "sort": [{"@timestamp": "asc"}],
                            "_source": [
                                "rabbitmq.queue.messages.*",
                                "@timestamp",
                            ],
                        }
                    },
                }
            }
        }
    }
    try:
        resp = es.search(index=_RMQ_INDEX, body=body)
        buckets = resp.get("aggregations", {}).get("by_queue", {}).get("buckets", [])
        queues = []
        for bucket in buckets:
            hit = bucket["latest"]["hits"]["hits"][0]["_source"] if bucket["latest"]["hits"]["hits"] else {}
            q = hit.get("rabbitmq", {}).get("queue", {})
            messages = q.get("messages", {})
            total_msgs = messages.get("total", {}).get("count", 0) or 0
            ready_msgs = messages.get("ready", {}).get("count", 0) or 0
            unacked = messages.get("unacknowledged", {}).get("count", 0) or 0
            consumers = q.get("consumers", {}).get("count", 0) or 0
            mem_bytes = q.get("memory", {}).get("bytes", 0) or 0

            # Compare earliest vs latest for depth delta
            early_hit = bucket["earliest"]["hits"]["hits"][0]["_source"] if bucket["earliest"]["hits"]["hits"] else {}
            early_q = early_hit.get("rabbitmq", {}).get("queue", {}).get("messages", {})
            early_total = early_q.get("total", {}).get("count", 0) or 0
            delta_msgs = total_msgs - early_total
            queues.append({
                "name": bucket["key"],
                "node": hit.get("rabbitmq", {}).get("node", {}).get("name", "N/A"),
                "vhost": q.get("vhost", "/"),
                "state": q.get("state", "unknown"),
                "messages_total": total_msgs,
                "messages_ready": ready_msgs,
                "messages_unacked": unacked,
                "consumers": consumers,
                "memory_mb": round(mem_bytes / 1048576, 2),
                "delta_msgs": delta_msgs,
                "durable": q.get("durable", False),
                "auto_delete": q.get("auto_delete", False),
                "exclusive": q.get("exclusive", False),
            })
        # Sort by total messages DESC for "highest queue"
        by_depth = sorted(queues, key=lambda q: q["messages_total"], reverse=True)
        # No consumers
        no_consumers = [q for q in queues if q["consumers"] == 0]
        # High unacked
        high_unacked = sorted([q for q in queues if q["messages_unacked"] > 0],
                              key=lambda q: q["messages_unacked"], reverse=True)
        return _json({
            "time_range": time_range,
            "total_queues": len(queues),
            "queues_without_consumers": len(no_consumers),
            "queues_with_unacked": len(high_unacked),
            "queues_by_depth": by_depth[:30],
            "no_consumer_queues": no_consumers[:20],
            "high_unacked_queues": high_unacked[:20],
        })
    except Exception as e:
        return _json({"error": str(e), "hint": "Check if metricbeat-* has rabbitmq.queue data"})


def get_rabbitmq_node_health(time_range: str = "15m") -> str:
    """Get detailed RabbitMQ node health: memory, disk, FD, sockets, erlang processes.
    Compares start vs end of time window for resource usage deltas.
    Use when user asks 'rabbitmq node health', 'rabbitmq memory', 'rabbitmq disk'."""
    body = {
        "size": 0,
        "query": {
            "bool": {
                "filter": [
                    {"range": {"@timestamp": {"gte": f"now-{time_range}"}}},
                    {"term": {"metricset.name": "node"}},
                ]
            }
        },
        "aggs": {
            "by_node": {
                "terms": {"field": "rabbitmq.node.name", "size": 50},
                "aggs": {
                    "latest": {
                        "top_hits": {
                            "size": 1,
                            "sort": [{"@timestamp": "desc"}],
                            "_source": [
                                "rabbitmq.node.*",
                                "host.name",
                                "@timestamp",
                            ],
                        }
                    },
                    "earliest": {
                        "top_hits": {
                            "size": 1,
                            "sort": [{"@timestamp": "asc"}],
                            "_source": [
                                "rabbitmq.node.mem.used.bytes",
                                "rabbitmq.node.fd.used",
                                "rabbitmq.node.socket.used",
                                "rabbitmq.node.proc.used",
                                "rabbitmq.node.gc.num.count",
                                "rabbitmq.node.gc.reclaimed.bytes",
                                "rabbitmq.node.io.read.bytes",
                                "rabbitmq.node.io.write.bytes",
                                "@timestamp",
                            ],
                        }
                    },
                    "min_ts": {"min": {"field": "@timestamp"}},
                    "max_ts": {"max": {"field": "@timestamp"}},
                }
            }
        }
    }
    try:
        resp = es.search(index=_RMQ_INDEX, body=body)
        buckets = resp.get("aggregations", {}).get("by_node", {}).get("buckets", [])
        nodes = []
        for bucket in buckets:
            hit = bucket["latest"]["hits"]["hits"][0]["_source"] if bucket["latest"]["hits"]["hits"] else {}
            n = hit.get("rabbitmq", {}).get("node", {})
            early_hit = bucket["earliest"]["hits"]["hits"][0]["_source"] if bucket["earliest"]["hits"]["hits"] else {}
            en = early_hit.get("rabbitmq", {}).get("node", {})

            mem_used = n.get("mem", {}).get("used", {}).get("bytes", 0) or 0
            mem_limit = n.get("mem", {}).get("limit", {}).get("bytes", 0) or 0
            mem_pct = round(mem_used * 100.0 / mem_limit, 1) if mem_limit > 0 else 0
            mem_start = en.get("mem", {}).get("used", {}).get("bytes", 0) or 0

            fd_used = n.get("fd", {}).get("used", 0) or 0
            fd_total = n.get("fd", {}).get("total", 0) or 0
            fd_pct = round(fd_used * 100.0 / fd_total, 1) if fd_total > 0 else 0
            fd_start = en.get("fd", {}).get("used", 0) or 0

            sock_used = n.get("socket", {}).get("used", 0) or 0
            sock_total = n.get("socket", {}).get("total", 0) or 0
            sock_pct = round(sock_used * 100.0 / sock_total, 1) if sock_total > 0 else 0
            sock_start = en.get("socket", {}).get("used", 0) or 0

            proc_used = n.get("proc", {}).get("used", 0) or 0
            proc_total = n.get("proc", {}).get("total", 0) or 0
            proc_pct = round(proc_used * 100.0 / proc_total, 1) if proc_total > 0 else 0
            proc_start = en.get("proc", {}).get("used", 0) or 0

            gc_now = n.get("gc", {}).get("num", {}).get("count", 0) or 0
            gc_start = en.get("gc", {}).get("num", {}).get("count", 0) or 0
            gc_reclaimed_now = n.get("gc", {}).get("reclaimed", {}).get("bytes", 0) or 0
            gc_reclaimed_start = en.get("gc", {}).get("reclaimed", {}).get("bytes", 0) or 0

            io_read_now = n.get("io", {}).get("read", {}).get("bytes", 0) or 0
            io_write_now = n.get("io", {}).get("write", {}).get("bytes", 0) or 0
            io_read_start = en.get("io", {}).get("read", {}).get("bytes", 0) or 0
            io_write_start = en.get("io", {}).get("write", {}).get("bytes", 0) or 0

            nodes.append({
                "node": bucket["key"],
                "host": hit.get("host", {}).get("name", "N/A"),
                "mem_used_mb": round(mem_used / 1048576, 1),
                "mem_limit_mb": round(mem_limit / 1048576, 1),
                "mem_pct": mem_pct,
                "mem_delta_mb": round((mem_used - mem_start) / 1048576, 2),
                "mem_alarm": n.get("mem", {}).get("alarm", False),
                "disk_free_gb": round((n.get("disk", {}).get("free", {}).get("bytes", 0) or 0) / 1073741824, 2),
                "disk_free_limit_gb": round((n.get("disk", {}).get("free", {}).get("limit", {}).get("bytes", 0) or 0) / 1073741824, 2),
                "disk_alarm": n.get("disk", {}).get("free", {}).get("limit", {}).get("enabled", False),
                "fd_used": fd_used,
                "fd_total": fd_total,
                "fd_pct": fd_pct,
                "fd_delta": fd_used - fd_start,
                "sockets_used": sock_used,
                "sockets_total": sock_total,
                "sockets_pct": sock_pct,
                "sockets_delta": sock_used - sock_start,
                "proc_used": proc_used,
                "proc_total": proc_total,
                "proc_pct": proc_pct,
                "proc_delta": proc_used - proc_start,
                "uptime_days": round((n.get("uptime", 0) or 0) / 86400000, 1),
                "gc_count": gc_now,
                "gc_delta": max(gc_now - gc_start, 0),
                "gc_bytes_reclaimed": gc_reclaimed_now,
                "gc_reclaimed_delta": max(gc_reclaimed_now - gc_reclaimed_start, 0),
                "run_queue": n.get("run", {}).get("queue", 0),
                "io_read_bytes": io_read_now,
                "io_write_bytes": io_write_now,
                "io_read_delta_mb": round(max(io_read_now - io_read_start, 0) / 1048576, 2),
                "io_write_delta_mb": round(max(io_write_now - io_write_start, 0) / 1048576, 2),
                "first_seen": bucket.get("min_ts", {}).get("value_as_string", ""),
                "last_seen": bucket.get("max_ts", {}).get("value_as_string", ""),
            })
        return _json({
            "time_range": time_range,
            "node_count": len(nodes),
            "nodes": nodes,
        })
    except Exception as e:
        return _json({"error": str(e), "hint": "Check if metricbeat-* has rabbitmq.node data"})


def get_rabbitmq_exchanges(time_range: str = "15m") -> str:
    """Get RabbitMQ exchanges with message publish/confirm/return rates.
    Compares start vs end of time window for message throughput deltas.
    Use when user asks 'rabbitmq exchanges', 'exchange rate', 'message rate'."""
    body = {
        "size": 0,
        "query": {
            "bool": {
                "filter": [
                    {"range": {"@timestamp": {"gte": f"now-{time_range}"}}},
                    {"term": {"metricset.name": "exchange"}},
                ]
            }
        },
        "aggs": {
            "by_exchange": {
                "terms": {"field": "rabbitmq.exchange.name", "size": 100},
                "aggs": {
                    "latest": {
                        "top_hits": {
                            "size": 1,
                            "sort": [{"@timestamp": "desc"}],
                            "_source": [
                                "rabbitmq.exchange.*",
                                "rabbitmq.node.name",
                                "host.name",
                                "@timestamp",
                            ],
                        }
                    },
                    "earliest": {
                        "top_hits": {
                            "size": 1,
                            "sort": [{"@timestamp": "asc"}],
                            "_source": [
                                "rabbitmq.exchange.messages.publish_in.count",
                                "rabbitmq.exchange.messages.publish_out.count",
                                "@timestamp",
                            ],
                        }
                    },
                    "min_ts": {"min": {"field": "@timestamp"}},
                    "max_ts": {"max": {"field": "@timestamp"}},
                }
            }
        }
    }
    try:
        resp = es.search(index=_RMQ_INDEX, body=body)
        buckets = resp.get("aggregations", {}).get("by_exchange", {}).get("buckets", [])
        exchanges = []
        for bucket in buckets:
            hit = bucket["latest"]["hits"]["hits"][0]["_source"] if bucket["latest"]["hits"]["hits"] else {}
            ex = hit.get("rabbitmq", {}).get("exchange", {})
            msgs_in = ex.get("messages", {}).get("publish_in", {}).get("count", 0) or 0
            msgs_out = ex.get("messages", {}).get("publish_out", {}).get("count", 0) or 0

            early_hit = bucket["earliest"]["hits"]["hits"][0]["_source"] if bucket["earliest"]["hits"]["hits"] else {}
            early_ex = early_hit.get("rabbitmq", {}).get("exchange", {})
            early_in = early_ex.get("messages", {}).get("publish_in", {}).get("count", 0) or 0
            early_out = early_ex.get("messages", {}).get("publish_out", {}).get("count", 0) or 0

            exchanges.append({
                "name": bucket["key"] or "(default)",
                "node": hit.get("rabbitmq", {}).get("node", {}).get("name", "N/A"),
                "type": ex.get("type", "N/A"),
                "durable": ex.get("durable", False),
                "auto_delete": ex.get("auto_delete", False),
                "internal": ex.get("internal", False),
                "messages_publish_in": msgs_in,
                "messages_publish_out": msgs_out,
                "delta_publish_in": max(msgs_in - early_in, 0),
                "delta_publish_out": max(msgs_out - early_out, 0),
                "first_seen": bucket.get("min_ts", {}).get("value_as_string", ""),
                "last_seen": bucket.get("max_ts", {}).get("value_as_string", ""),
            })
        by_traffic = sorted(exchanges, key=lambda e: e["delta_publish_in"], reverse=True)
        return _json({
            "time_range": time_range,
            "total_exchanges": len(exchanges),
            "exchanges": by_traffic[:30],
        })
    except Exception as e:
        return _json({"error": str(e), "hint": "Check if metricbeat-* has rabbitmq.exchange data"})
