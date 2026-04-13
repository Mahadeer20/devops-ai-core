# DevOps AI ChatOps â€” Complete Prompt & Answer Reference

> **ChatOps = You type â†’ AI fetches LIVE data â†’ You get real-time answer**
>
> This is NOT a static FAQ. Every single answer below is **dynamically generated** by querying
> your actual infrastructure in real-time: Elasticsearch 9.x, Jenkins, Jira, Confluence, RabbitMQ.
>
> **How it works:**
> 1. You type a natural language query in LibreChat
> 2. The AI router pattern-matches your intent to the correct tool
> 3. The tool executes a LIVE API call (ES|QL, REST, Jira API, etc.)
> 4. Real-time data is formatted as markdown and returned
> 5. Root Cause Analysis engine auto-analyzes every result for anomalies
>
> **Deletion prompts excluded as requested.**

---

## PART 1: ELASTICSEARCH (100 Queries)

---

### 1.1 Cluster Health and Status (10 queries)

---

**Q1: Check the health of the entire Elasticsearch cluster.**

**You type:**
```
cluster health
```

**What happens behind the scenes:**
```
Router detects: "CLUSTER" + "HEALTH" keywords
   â†’ calls cluster_health()
      â†’ es.cluster.health()          â† LIVE API to ES at your-elk-host:9200
      â†’ es.cluster.stats()           â† LIVE API (doc counts, store size)
      â†’ Root Cause Engine analyzes result
      â†’ format_as_markdown() renders table
```

**You get back (real-time data):**
```markdown
### ðŸŸ¡ Elasticsearch Cluster Health

| Metric               | Value              |
| :---                 | :---               |
| **Cluster**          | UAT-ENV             |
| **Status**           | ðŸŸ¡ YELLOW          |
| **Nodes**            | 1 (data: 1)        |
| **Active Shards**    | 92 (primary: 46)   |
| **Unassigned Shards**| ðŸ”´ 46              |
| **Relocating**       | 0                  |
| **Pending Tasks**    | 0                  |
| **Active Shards %**  | 50%                |
| **Total Indices**    | 46                 |
| **Total Documents**  | 16,891,245         |
| **Store Size**       | 28.4 GB            |

ðŸ§  **Auto-Analysis:** Status YELLOW â€” 46 replica shards unassigned.
Single-node cluster cannot allocate replicas. Add a second data node
or set number_of_replicas=0 for non-critical indices.
```

---

**Q2: Fetch detailed cluster status including node statistics.**

**You type:**
```
cluster nodes
```

**What happens behind the scenes:**
```
Router detects: "CLUSTER" + "NODE" keywords
   â†’ calls cluster_nodes()
      â†’ es.cat.nodes(h="name,ip,heap.percent,ram.percent,cpu,load_1m,
         load_5m,load_15m,node.role,master,disk.total,disk.used_percent,
         jdk,shard")                   â† LIVE cat API
      â†’ Parses each node row into structured dict
      â†’ format_as_markdown() renders node table
```

**You get back (real-time data):**
```markdown
### ðŸ–¥ï¸ Elasticsearch Cluster Nodes (1 node)

| Node       | IP           | Roles | Master | Heap% | RAM% | CPU% | Load(1m) | Disk Used% | JDK    |
| :---       | :---         | :---  | :---   | ---:  | ---: | ---: | ---:     | ---:       | :---   |
| `es-node-1`| your-elk-host | dimr  | â­     | 45%   | 78%  | 12%  | 0.34     | 29%        | 21.0.1 |

ðŸ§  **Auto-Analysis:** All nodes healthy. Heap at 45% (safe zone).
CPU 12% â€” no pressure. Disk 29% â€” 71% free space remaining.
```

---

**Q3: Find the status of a specific index in the cluster.**

**You type:**
```
show indices filebeat
```

**What happens behind the scenes:**
```
Router detects: "INDEX/INDICES" keywords + filter word "filebeat"
   â†’ calls index_list(filter="filebeat")
      â†’ es.cat.indices(index="*filebeat*",
           h="index,docs.count,store.size,health",
           s="docs.count:desc")        â† LIVE cat API with wildcard filter
      â†’ Returns only indices matching "filebeat"
```

**You get back (real-time data):**
```markdown
### Elasticsearch Indices (matching: filebeat)

| Index                       | Docs        | Size    | Health |
| :---                        | ---:        | ---:    | :---   |
| `filebeat-8.17.3-2026.04`  | 11,389,821  | 17.7gb  | ðŸŸ¡ yellow |
| `filebeat-8.17.3-2026.03`  | 8,234,102   | 12.1gb  | ðŸŸ¡ yellow |
```

---

**Q4: Get detailed node information from the cluster.**

**You type:**
```
node details
```

**What happens behind the scenes:**
```
Router detects: "NODE" + "DETAIL/INFO" keywords
   â†’ calls cluster_nodes()
      â†’ es.cat.nodes() with full metric columns   â† LIVE API
      â†’ Returns: name, IP, roles (d=data, i=ingest, m=master, r=remote),
        is_master flag, heap%, RAM%, CPU%, load_1m/5m/15m,
        disk_total, disk_used%, JDK version, shard count per node
```

**You get back:** Same real-time node table as Q2. Every value refreshes on each query â€” heap%, CPU%, disk% change in real-time as your cluster workload shifts.

---

**Q5: Check the cluster's shard allocation.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
Router detects: "SHARD" + "ALLOCATION/BALANCE/DISTRIBUTE" keywords
   â†’ calls shard_allocation()
      â†’ es.cat.shards(h="index,shard,prirep,state,docs,store,
           node,unassigned.reason")    â† LIVE cat API
      â†’ Separates into: unassigned_shards[] + all_shards[]
      â†’ Counts totals, identifies reasons for unassignment
```

**You get back (real-time data):**
```markdown
### ðŸ”€ Shard Allocation (92 total, 46 unassigned)

#### âš  Unassigned Shards (46)

| Index                        | Shard | Type    | Reason        |
| :---                         | :---  | :---    | :---          |
| `filebeat-8.17.3-2026.04`   | 0     | replica | INDEX_CREATED |
| `transactions_sync-2026.04` | 0     | replica | INDEX_CREATED |
| `apm-traces-2026.04`        | 0     | replica | INDEX_CREATED |

#### Assigned Shards (first 100)

| Index                        | Shard | Type    | State      | Docs       | Size   | Node       |
| :---                         | :---  | :---    | :---       | ---:       | ---:   | :---       |
| `filebeat-8.17.3-2026.04`   | 0     | primary | ðŸŸ¢ STARTED | 11,389,821 | 17.7gb | es-node-1  |
| `transactions_sync-2026.04` | 0     | primary | ðŸŸ¢ STARTED | 2,831,659  | 4.7gb  | es-node-1  |

ðŸ§  **Auto-Analysis:** 46 unassigned replicas â€” all INDEX_CREATED reason.
Root cause: single-node cluster. Replicas need a second node. Not critical
for UAT but would be RED-flag in production.
```

---

**Q6: List the active nodes and their resource usage in the cluster.**

**You type:**
```
node resources
```

**What happens behind the scenes:**
```
Router detects: "NODE" + "RESOURCE/USAGE/MEMORY/CPU" keywords
   â†’ calls cluster_nodes()
      â†’ es.cat.nodes()                â† LIVE API â€” refreshes every call
      â†’ Also calls host_metrics() if Metricbeat installed
         â†’ ES|QL: FROM metrics-system.* | STATS cpu_pct, mem_pct, disk_pct BY host.name
```

**You get back:** Real-time table with each node's CPU%, RAM%, heap%, disk%, and load averages. If Metricbeat is running, you also get OS-level metrics (system CPU vs. JVM heap) for each host.

---

**Q7: Check for any unassigned shards in the cluster.**

**You type:**
```
unassigned shards
```

**What happens behind the scenes:**
```
Router detects: "UNASSIGNED" + "SHARD" keywords
   â†’ calls shard_allocation()
      â†’ es.cat.shards()               â† LIVE API
      â†’ Filters: state == "UNASSIGNED"
      â†’ Groups by reason: INDEX_CREATED, NODE_LEFT, ALLOCATION_FAILED, etc.
      â†’ Root Cause Engine flags severity based on count
```

**You get back:** Filtered list of ONLY unassigned shards with the reason column. In your cluster, all 46 are replicas with reason=INDEX_CREATED because it's a single-node setup.

---

**Q8: Find the number of currently active connections in the cluster.**

**You type:**
```
cluster connections
```

**What happens behind the scenes:**
```
Router detects: "CONNECTION" + "CLUSTER/ACTIVE" keywords
   â†’ calls cluster_health()
      â†’ es.cluster.health()           â† LIVE API â€” number_of_nodes, data nodes
      â†’ es.cluster.stats()            â† LIVE API â€” transport connections, HTTP connections
   â†’ Also calls cluster_nodes() for per-node connection info
```

**You get back:** Cluster health table showing active nodes (each node = active connection), plus transport-level stats. For RabbitMQ connections, the router detects "rabbit" keyword and routes differently.

---

**Q9: Get the number of indices currently present in the cluster.**

**You type:**
```
list indices
```

**What happens behind the scenes:**
```
Router detects: "LIST/SHOW" + "INDEX/INDICES" keywords
   â†’ calls index_list(filter="")
      â†’ es.cat.indices(index="*",
           h="index,docs.count,store.size,health",
           s="docs.count:desc")        â† LIVE cat API â€” ALL indices
      â†’ Excludes system indices (starting with .)
      â†’ Limits to 60 results
```

**You get back (real-time data):**
```markdown
### Elasticsearch Indices (46 total)

| Index                          | Docs        | Size    | Health |
| :---                           | ---:        | ---:    | :---   |
| `filebeat-8.17.3-2026.04`     | 11,389,821  | 17.7gb  | yellow |
| `transactions_sync-2026.04`   | 2,831,659   | 4.7gb   | yellow |
| `traces-apm-default-2026.04`  | 1,456,234   | 2.3gb   | yellow |
| `metricbeat-8.17.3-2026.04`   | 987,123     | 1.8gb   | yellow |
| ... (46 rows total, sorted by doc count) ...                     |
```

---

**Q10: Fetch the list of all cluster settings.**

**You type:**
```
cluster settings
```

**What happens behind the scenes:**
```
Router detects: "CLUSTER" + "SETTING/CONFIG" keywords
   â†’ calls cluster_settings()
      â†’ es.cluster.get_settings(include_defaults=False, flat_settings=True)  â† LIVE API
      â†’ Separates persistent vs transient settings
      â†’ format_as_markdown() renders categorized tables
```

**You get back (real-time data):**
```markdown
### âš™ï¸ Elasticsearch Cluster Settings

#### Persistent Settings
| Setting                                | Value |
| :---                                   | :---  |
| `cluster.routing.allocation.enable`    | all   |
| `cluster.max_shards_per_node`          | 1000  |
| `xpack.security.enabled`              | true  |

#### Transient Settings
No transient settings configured.
```


---

### 1.2 Indices Management (10 queries â€” skip delete)

---

**Q11: List all available indices in your Elasticsearch setup.**

**You type:**
```
list indices
```

**What happens behind the scenes:**
```
Router detects: "LIST/SHOW" + "INDEX/INDICES"
   â†’ calls index_list(filter="")
      â†’ es.cat.indices(index="*", h="index,docs.count,store.size,health",
           s="docs.count:desc")        â† LIVE cat API
      â†’ Filters out system indices (. prefix)
      â†’ Caps at 60 results, sorted by doc count DESC
```

**You get back (real-time):** Table of ALL user indices with live doc count, store size, and health. Counts change in real-time as new data is indexed.

---

**Q12: Check the status of specific indices.**

**You type:**
```
show indices transactions_sync
```

**What happens behind the scenes:**
```
Router detects: "INDEX" + filter word "transactions_sync"
   â†’ calls index_list(filter="transactions_sync")
      â†’ es.cat.indices(index="*transactions_sync*", ...)  â† LIVE wildcard filter
      â†’ Only returns matching indices
```

**You get back (real-time):**
```markdown
### Elasticsearch Indices (matching: transactions_sync)

| Index                          | Docs      | Size   | Health |
| :---                           | ---:      | ---:   | :---   |
| `transactions_sync-2026.04`   | 2,831,659 | 4.7gb  | yellow |
| `transactions_sync-2026.03`   | 2,100,234 | 3.2gb  | yellow |
```

---

**Q13: Get the settings of a specific index.**

**You type:**
```
FROM filebeat-* | LIMIT 0
```

**What happens behind the scenes:**
```
Router detects: starts with "FROM " â†’ ES|QL passthrough
   â†’ calls esql_query(query="FROM filebeat-* | LIMIT 0")
      â†’ es.esql.query()               â† LIVE ES|QL execution
      â†’ LIMIT 0 returns column metadata only (field names + types)
      â†’ Boss alert logged (raw query access)
```

**You get back (real-time):** Column listing showing all field names and types â€” equivalent to index mapping. For cluster-wide settings use `cluster settings`.

---

**Q14: Get the mapping of a specific index.**

**You type:**
```
FROM traces-apm-* | LIMIT 1
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix â†’ ES|QL passthrough
   â†’ calls esql_query()
      â†’ es.esql.query()               â† LIVE ES|QL
      â†’ Returns 1 sample document with ALL fields
      â†’ _esql_to_dicts() converts columnar response to readable dict
```

**You get back (real-time):** One live document showing every field: `@timestamp`, `service.name`, `transaction.name`, `transaction.duration.us`, `processor.event`, etc. â€” this IS the mapping.

---

**Q15: Create a new index with specified settings and mappings.**

> âš  **Write operation â€” blocked by ChatOps safety policy.** Use Kibana Dev Tools:
> `PUT /my-index { "settings": { "number_of_shards": 1 }, "mappings": {...} }`

---

**Q16: View index statistics like document count and size.**

**You type:**
```
show indices
```

**What happens behind the scenes:**
```
Router detects: "SHOW/LIST" + "INDEX"
   â†’ calls index_list()
      â†’ es.cat.indices()              â† LIVE cat API
      â†’ Each row: index name, docs.count (LIVE), store.size (LIVE), health
```

**You get back (real-time):** Every index with live doc count and size. If 50,000 new logs arrived since your last query 10 minutes ago, the count reflects that.

---

**Q17: Refresh an index to make recent changes available.**

> âš  **Write operation.** Use Kibana Dev Tools: `POST /index-name/_refresh`
> ES auto-refreshes every 1s by default â€” manual refresh rarely needed.

---

**Q18: List all index aliases in your cluster.**

**You type:**
```
FROM .kibana METADATA _index | STATS count = COUNT(*) BY _index | LIMIT 20
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix â†’ ES|QL passthrough
   â†’ calls esql_query()               â† LIVE ES|QL
```

**You get back (real-time):** Index groupings. For comprehensive alias listing use DSL query tool.

---

**Q19: Check the allocation of shards in an index.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
Router detects: "SHARD" + "ALLOCATION"
   â†’ calls shard_allocation()
      â†’ es.cat.shards()               â† LIVE API
      â†’ Per-index shard breakdown: primary/replica, node, size, state
      â†’ Unassigned shards flagged with reason codes
```

**You get back (real-time):** Per-shard details for every index â€” which node holds it, size, doc count, and state (STARTED/UNASSIGNED/RELOCATING/INITIALIZING).

---

**Q20: _(Delete index â€” skipped per request)_**

---

### 1.3 APM â€” Application Performance Monitoring (10 queries)

---

**Q21: Fetch all APM transactions across services.**

**You type:**
```
show all services
```

**What happens behind the scenes:**
```
Router detects: "SERVICE/APM/OVERVIEW" keywords
   â†’ calls apm_overview(time_range="1h")
      â†’ ES|QL on traces-apm-*:        â† LIVE query
        FROM traces-apm-*
        | WHERE @timestamp > NOW() - 1 hour AND transaction.type IS NOT NULL
        | EVAL is_failure = CASE(transaction.result == "HTTP 5xx", 1,
                                 transaction.result LIKE "FAIL*", 1, 0)
        | STATS avg_latency_ms = AVG(transaction.duration.us)/1000,
                p95_latency_ms = PERCENTILE(transaction.duration.us, 95)/1000,
                total_requests = COUNT(*),
                failed_count = SUM(is_failure),
                throughput_rpm = COUNT(*)/60
          BY service.name, transaction.type
        | EVAL error_rate_pct = ROUND(failed_count*100.0/total_requests, 2)
      â†’ Root Cause Engine auto-analyzes
      â†’ format_as_markdown() renders
```

**You get back (real-time data):**
```markdown
### ðŸ“Š APM Overview (last 1h) â€” 7 services

| Service                  | Type      | Avg     | P95      | Requests | Error% | RPM |
| :---                     | :---      | ---:    | ---:     | ---:     | ---:   | ---:|
| `CronSync`             | scheduled | 1402ms  | 4210ms   | 1,673    | 0.12%  | 27  |
| `WebPortal`                | request   | 50ms    | 125ms    | 605      | 0.0%   | 10  |
| `CronService`              | scheduled | 1946ms  | 4521ms   | 602      | 0.17%  | 10  |
| `WebApiService`              | request   | 124ms   | 129ms    | 116      | 0.0%   | 1   |
| `PartnerAPIs`               | request   | 2.7ms   | 3.3ms    | 10       | 0.0%   | 0   |
| `portal-backend`         | request   | 22ms    | 28ms     | 8        | 0.0%   | 0   |
| `ServiceB`  | messaging | 60ms    | 61ms     | 4        | 0.0%   | 0   |

ðŸ§  **Auto-Analysis:** CronService P95 at 4.5s â€” batch job bottleneck.
All error rates < 1% â€” services healthy.
```

---

**Q22: Get the error count for a specific service in APM.**

**You type:**
```
errors for WebApiService
```

**What happens behind the scenes:**
```
Router detects: "ERROR" + service name "WebApiService" (from KNOWN_SERVICES list)
   â†’ calls error_analysis(time_range="1h", service_name="WebApiService")
      â†’ ES bool query on logs-*,filebeat-*,transactions_sync-*:   â† LIVE
        must: [range @timestamp > now-1h, term service.name.keyword="WebApiService"]
        should: [match log.level "error", match log.level "fatal"]
      â†’ Aggregates by error.exception.type + error.exception.message
      â†’ Root Cause Engine assesses severity
```

**You get back (real-time):** Error table for that service ONLY â€” count per error type, message, and auto-generated root cause + fix suggestions. If zero errors, shows "âœ… No errors found."

---

**Q23: Retrieve transaction performance data for an APM service.**

**You type:**
```
detail for CronSync
```

**What happens behind the scenes:**
```
Router detects: service name "CronSync" + detail context
   â†’ calls service_detail(service_name="CronSync", time_range="1h")
      â†’ ES|QL on traces-apm-*:        â† LIVE query
        | WHERE service.name == "CronSync"
        | STATS count, avg_ms, p50_ms, p95_ms, p99_ms, errors
          BY transaction.name
        | EVAL error_rate_pct = ROUND(errors*100.0/count, 2)
        | SORT p95_ms DESC | LIMIT 30
```

**You get back (real-time data):**
```markdown
### ðŸ” Service: `CronSync` (last 1h)

| Transaction  | Count | Avg    | P50   | P95    | P99    | Error% |
| :---         | ---:  | ---:   | ---:  | ---:   | ---:   | ---:   |
| `CronSync` | 1,673 | 1402ms | 856ms | 4210ms | 8500ms | 0.12%  |

ðŸ§  **Auto-Analysis:** P50-to-P95 gap is 5x â€” bimodal latency pattern.
Some batches fast (856ms), some very slow (4.2s). Investigate data volume per batch.
```

---

**Q24: Fetch service error rates and transaction latency data.**

**You type:**
```
APM overview
```

**What happens behind the scenes:**
```
Router detects: "APM" + "OVERVIEW"
   â†’ calls apm_overview(time_range="1h")
      â†’ Same ES|QL as Q21 â€” single query returns BOTH latency + error_rate
```

**You get back (real-time):** Combined table with latency (avg + P95), request count, error rate, AND RPM per service â€” all from one live query.

---

**Q25: List spans for a specific APM transaction.**

**You type:**
```
FROM traces-apm-* | WHERE service.name == "CronSync" AND processor.event == "span" | STATS count = COUNT(*) BY span.type, span.subtype | SORT count DESC | LIMIT 20
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix â†’ ES|QL passthrough
   â†’ calls esql_query()               â† LIVE ES|QL direct execution
   â†’ Returns span type breakdown
   â†’ Boss alert sent (raw query access)
```

**You get back (real-time data):**
```markdown
| span.type | span.subtype | count |
| :---      | :---         | ---:  |
| db        | mysql        | 4,521 |
| http      | external     | 1,234 |
| app       | internal     | 856   |
```
â†’ 4,521 MySQL calls per hour explains the high latency.

---

**Q26: Get the average response time of transactions for a service.**

**You type:**
```
detail for WebApiService
```

**What happens behind the scenes:**
```
Router detects: service name "WebApiService" â†’ service_detail()
   â†’ ES|QL computes avg_ms, p50, p95, p99 PER transaction.name   â† LIVE
   â†’ Each endpoint gets its own latency breakdown
```

**You get back (real-time data):**
```markdown
### ðŸ” Service: `WebApiService` (last 1h)

| Transaction              | Count | Avg   | P50   | P95   | P99   | Error% |
| :---                     | ---:  | ---:  | ---:  | ---:  | ---:  | ---:   |
| `POST /api/transaction`  | 45    | 180ms | 150ms | 350ms | 500ms | 0.0%   |
| `GET /api/status`        | 38    | 12ms  | 10ms  | 25ms  | 40ms  | 0.0%   |
| `POST /api/reconcile`    | 33    | 245ms | 200ms | 400ms | 850ms | 0.0%   |
```

---

**Q27: Fetch error details from APM for a given time period.**

**You type:**
```
errors last 6h
```

**What happens behind the scenes:**
```
Router detects: "ERROR" + time extraction "6h"
   â†’ calls error_analysis(time_range="6h", service_name="")
      â†’ ES bool query across logs-*,filebeat-*,transactions_sync-*   â† LIVE
      â†’ Range: @timestamp > now-6h
      â†’ Aggregates: by error type, by service, by message
      â†’ Root Cause Engine: severity + fix recommendations
```

**You get back (real-time data):**
```markdown
### âŒ Error Analysis (last 6h, all services) â€” 523 errors

| Count  | Service                  | Error Type                  | Message            |
| ---:   | :---                     | :---                        | :---               |
| ðŸ”´ 498 | `WebPortal`               | `java.lang.Exception`       | DB not Connected   |
| ðŸŸ¡ 12  | `CronSync`            | `StackOverflowError`        | null               |
| ðŸŸ¡ 8   | `ServiceB` | `JsonParseException`        | Unrecognized token |
| ðŸŸ¡ 5   | `CronService`             | `StackOverflowError`        | null               |

ðŸ§  **Root Cause Analysis:** ðŸ”´ CRITICAL â€” 95% errors = DB connectivity.
Oracle DB unreachable from WebPortal. Check listener + network path.
```

---

**Q28: Get APM data for a service with high response times.**

**You type:**
```
slow services
```

**What happens behind the scenes:**
```
Router detects: "SLOW" + "SERVICE"
   â†’ calls slow_services(time_range="1h", threshold_ms=100)
      â†’ Runs apm_overview() ES|QL     â† LIVE query
      â†’ Client-side filter: p95_latency_ms > 100
      â†’ Sorts by P95 DESC (slowest first)
      â†’ Also lists fast services for comparison
```

**You get back (real-time data):**
```markdown
### ðŸ¢ Slow Services (last 1h, P95 > 100ms) â€” 3 of 7

| âš  Service        | Type      | Avg      | P95       | Requests | Error% |
| :---              | :---      | ---:     | ---:      | ---:     | ---:   |
| ðŸ”´ `CronService`   | scheduled | 1946ms   | **4521ms**| 602      | 0.17%  |
| ðŸ”´ `CronSync`  | scheduled | 1402ms   | **4210ms**| 1,673    | 0.12%  |
| ðŸŸ¡ `WebApiService`   | request   | 124ms    | **129ms** | 116      | 0.0%   |

âœ… **Fast:** PartnerAPIs (3ms), portal-backend (28ms), WebPortal (125ms), ServiceB (61ms)
```

---

**Q29: Get detailed APM service data for a specific user session.**

**You type:**
```
search for trace_id_abc123
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" â†’ log search mode
   â†’ calls log_search(query_text="trace_id_abc123", time_range="1h")
      â†’ ES multi_match on message, trace.id, error.message  â† LIVE
      â†’ Returns all log entries across ALL services matching that trace
      â†’ Shows complete request journey through microservices
```

**You get back (real-time):** Full trace across services â€” each log entry with `@timestamp`, `service.name`, `log.level`, `message`, showing the request path from entry to DB to response.

---

**Q30: Retrieve the performance of APM transactions in a specific time range.**

**You type:**
```
show all services last 6h
```

**What happens behind the scenes:**
```
Router detects: "SERVICE" + time extraction "6h"
   â†’ calls apm_overview(time_range="6h")
      â†’ ES|QL: WHERE @timestamp > NOW() - 6 hours   â† LIVE (6h window)
      â†’ Same aggregation: avg, p95, count, error_rate, RPM
```

**You get back (real-time):** Same APM table but with 6h window â€” higher request counts, more statistically significant percentiles.

---

### 1.4 Logs Monitoring (10 queries)

---

**Q31: Search logs from a specific host in your system.**

**You type:**
```
search for wl-esbtest02
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" â†’ log search mode
   â†’ calls log_search(query_text="wl-esbtest02", time_range="1h")
      â†’ ES bool query on logs-*,filebeat-*,apm-*,transactions_sync-*:  â† LIVE
        must: multi_match(query="wl-esbtest02",
              fields=["message","error.message","log.original","host.name"])
        range: @timestamp > now-1h
      â†’ Returns up to 50 matching entries
      â†’ Root Cause Engine analyzes patterns
```

**You get back (real-time data):**
```markdown
### ðŸ” Log Search: "wl-esbtest02" (last 1h) â€” 245 matches (showing 50)

| Timestamp           | Level | Service      | Message                          |
| :---                | :---  | :---         | :---                             |
| 2026-04-12T10:34:12 | ERROR | `WebPortal`   | DB not Connected                 |
| 2026-04-12T10:33:58 | INFO  | `CronSync`| Processing batch 1234            |
| 2026-04-12T10:33:45 | WARN  | `WebApiService` | Connection pool running low      |
| ...                 | ...   | ...          | ...                              |

ðŸ§  **Auto-Analysis:** 45 ERROR-level entries detected in 245 results.
Dominant error: "DB not Connected" â€” check Oracle DB connectivity to this host.
```

---

**Q32: Search for logs containing a specific message.**

**You type:**
```
search for "connection refused"
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" â†’ log search
   â†’ calls log_search(query_text="connection refused", time_range="1h")
      â†’ ES multi_match across message fields     â† LIVE query
      â†’ match_phrase for exact "connection refused"
      â†’ Returns logs from ALL services containing this phrase
```

**You get back (real-time):** Every log entry mentioning "connection refused" â€” timestamp, service, level, full message. Root Cause Engine flags if count is abnormal.

---

**Q33: Get logs with a certain severity level (e.g., errors).**

**You type:**
```
search for ERROR level logs
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "ERROR" + "LEVEL/LOG"
   â†’ calls log_search(query_text="*", log_level="ERROR", time_range="1h")
      â†’ ES bool query:                â† LIVE
        must: range @timestamp > now-1h
        filter: term log.level.keyword = "ERROR"
      â†’ Returns only ERROR log entries across all services
```

**You get back (real-time):** All ERROR-level logs from last hour â€” sorted by timestamp DESC. Shows which services are producing errors and how frequently.

---

**Q34: Retrieve logs from a specific time range.**

**You type:**
```
search for timeout last 6h
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" + time extraction "6h"
   â†’ calls log_search(query_text="timeout", time_range="6h")
      â†’ ES multi_match: query="timeout", range: @timestamp > now-6h   â† LIVE
      â†’ Searches across 5 index patterns simultaneously
```

**You get back (real-time):** All "timeout" occurrences from the last 6 hours across every service and host.

---

**Q35: Get all logs related to a particular service.**

**You type:**
```
search for ERROR in WebApiService
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "ERROR" + service name "WebApiService"
   â†’ calls log_search(query_text="ERROR", service_name="WebApiService", time_range="1h")
      â†’ ES bool query:                â† LIVE
        must: multi_match "ERROR" + range @timestamp
        filter: term service.name.keyword = "WebApiService"
      â†’ ONLY returns logs from WebApiService service
```

**You get back (real-time):** Filtered log entries from WebApiService only â€” no noise from other services.

---

**Q36: Search logs by application name.**

**You type:**
```
search events for CronSync
```

**What happens behind the scenes:**
```
Router detects: "EVENT" keyword â†’ event search mode (different from log search)
   â†’ calls event_search(query_text="CronSync", time_range="1h")
      â†’ ES query on transactions_sync-*,filebeat-*:   â† LIVE
        match_phrase: message contains "CronSync"
      â†’ Parses structured transaction fields from message:
        APPLICATION, EVENT, DESTINATION, RRN, TID, MID,
        DB_RESPONSE, API_RESPONSE, TIME_TAKEN_MS, CORRELATION_ID
      â†’ Marks status: OK (green) or ERROR (red) based on log.level
```

**You get back (real-time data):**
```markdown
### ðŸ“‹ Transaction Events (last 1h) â€” 156 total | ðŸ”´ 3 errors

| Time     | Status | Application  | Event                       | Dest | RRN       | Time(ms) |
| :---     | :---   | :---         | :---                        | :--- | :---      | ---:     |
| 10:30:12 | ðŸŸ¢ OK  | `CronSync` | DATA_SENT_TO_DESTINATION_DB | BFL  | 609109... | 150      |
| 10:29:45 | ðŸŸ¢ OK  | `CronSync` | RESPONSE_RECEIVED_FROM_DB   | BFL  | 609109... | 85       |
| 10:28:33 | ðŸ”´ ERR | `CronSync` | EXCEPTION_OCCURED           | â€”    | â€”         | 0        |
```

---

**Q37: Find the top error messages in your logs.**

**You type:**
```
errors
```

**What happens behind the scenes:**
```
Router detects: "ERROR" keyword (standalone or with "TOP")
   â†’ calls error_analysis(time_range="1h", service_name="")
      â†’ ES bool query:                â† LIVE
        must: range @timestamp > now-1h
        should: match log.level [error, ERROR, fatal, FATAL] (boosted)
      â†’ Aggregates: COUNT by error type + message + service
      â†’ Root Cause Engine: severity scoring + fix recommendations
```

**You get back (real-time data):**
```markdown
### âŒ Error Analysis (last 1h) â€” 246 errors across 4 services

| Count  | Service                  | Error Type              | Message            |
| ---:   | :---                     | :---                    | :---               |
| ðŸ”´ 238 | `WebPortal`               | `java.lang.Exception`   | DB not Connected   |
| ðŸŸ¡ 3   | `CronSync`            | `StackOverflowError`    | null               |
| ðŸŸ¡ 2   | `ServiceB` | `JsonParseException`    | Unrecognized token |
| ðŸŸ¡ 1   | `CronService`             | `StackOverflowError`    | null               |

ðŸ§  **Root Cause Analysis:**
Severity: ðŸ”´ CRITICAL
- 97% errors = DB connectivity â†’ Oracle listener unreachable
- 4 services affected simultaneously â†’ shared dependency failure
- Fix: Check Oracle DB health, network path, connection pool config
```

---

**Q38: Get the average response time from logs for a specific service.**

**You type:**
```
detail for WebApiService
```

**What happens behind the scenes:**
```
Router detects: service name "WebApiService" + "DETAIL"
   â†’ calls service_detail(service_name="WebApiService", time_range="1h")
      â†’ ES|QL on traces-apm-*:        â† LIVE
      â†’ Computes avg_ms, p50, p95, p99 per transaction.name endpoint
```

**You get back (real-time):** Per-endpoint latency breakdown â€” avg response time for each API path (`POST /api/transaction`: 180ms avg, `GET /api/status`: 12ms avg, etc.).

---

**Q39: Search logs for events containing certain keywords.**

**You type:**
```
search for ORA-12541
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" â†’ log search
   â†’ calls log_search(query_text="ORA-12541", time_range="1h")
      â†’ ES multi_match on message,error.message,log.original  â† LIVE
      â†’ Returns all Oracle TNS error entries
```

**You get back (real-time):** Every log line containing `ORA-12541` â€” with timestamp, service, host, and full error context. Root Cause Engine identifies it as Oracle TNS Listener not available.

---

**Q40: Retrieve logs grouped by severity levels.**

**You type:**
```
FROM filebeat-* | WHERE @timestamp > NOW() - 1 hour | STATS count = COUNT(*) BY log.level | SORT count DESC
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix â†’ ES|QL passthrough
   â†’ calls esql_query()               â† LIVE ES|QL direct execution
   â†’ Aggregates log count by level across all filebeat logs
```

**You get back (real-time data):**
```markdown
| log.level | count  |
| :---      | ---:   |
| INFO      | 89,234 |
| ERROR     | 1,245  |
| WARN      | 456    |
| DEBUG     | 123    |
```

---

### 1.5 Performance and Resource Monitoring (10 queries)

---

**Q41: Get the CPU usage statistics for each node.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
Router detects: "HOST/CPU/MEMORY/DISK" + "METRIC/USAGE" keywords
   â†’ calls host_metrics(time_range="1h")
      â†’ ES|QL on metrics-system.*,metricbeat-*:   â† LIVE query
        FROM metrics-system.*,metricbeat-*
        | WHERE @timestamp > NOW() - 1 hour
        | STATS cpu_pct = AVG(system.cpu.total.norm.pct) * 100,
                mem_pct = AVG(system.memory.used.pct) * 100,
                mem_used_gb = AVG(system.memory.used.bytes) / 1073741824,
                disk_pct = AVG(system.filesystem.used.pct) * 100
          BY host.name
        | SORT cpu_pct DESC
      â†’ Root Cause Engine: flags if CPU>85%, mem>90%, disk>85%
```

**You get back (real-time data):**
```markdown
### ðŸ–¥ï¸ Host Metrics (last 1h) â€” 1 host

| Host                                       | CPU%   | Memory% | Mem Used | Disk% |
| :---                                       | ---:   | ---:    | ---:     | ---:  |
| `wl-esbtest02-rhel8.ventureinfotek.com`    | 20.19% | 25.61%  | 24.18 GB | 28.93%|

ðŸ§  **Auto-Analysis:** All metrics in safe range.
CPU: 20% âœ… | Memory: 25% âœ… | Disk: 29% âœ…
```

---

**Q42: Retrieve memory usage data from Elasticsearch nodes.**

**You type:**
```
memory usage
```

**What happens behind the scenes:**
```
Router detects: "MEMORY" + "USAGE"
   â†’ calls host_metrics(time_range="1h")
      â†’ Same ES|QL as Q41            â† LIVE â€” memory% and mem_used_gb columns
   â†’ Also calls cluster_nodes() for JVM heap memory
      â†’ es.cat.nodes() â†’ heap.percent column (JVM heap != system RAM)
```

**You get back (real-time):** Two perspectives: (1) OS-level memory from Metricbeat, (2) JVM heap from ES cat nodes. Both refresh every query.

---

**Q43: Check disk space usage across all Elasticsearch nodes.**

**You type:**
```
disk usage
```

**What happens behind the scenes:**
```
Router detects: "DISK" + "USAGE/SPACE"
   â†’ calls host_metrics(time_range="1h")   â† LIVE (Metricbeat disk%)
   â†’ Also calls cluster_nodes()            â† LIVE (ES disk_used_percent)
   â†’ Root Cause Engine: alerts if disk > 85%
```

**You get back (real-time):** Host-level disk% from Metricbeat PLUS node-level disk from ES cat nodes. If disk > 85%, you get: "ðŸ”´ CRITICAL: disk at 92% â€” cluster may go read-only!"

---

**Q44: Get the network usage statistics for each node.**

**You type:**
```
cluster nodes
```

**What happens behind the scenes:**
```
Router detects: "NODE/CLUSTER" keywords
   â†’ calls cluster_nodes()
      â†’ es.cat.nodes()                â† LIVE API
      â†’ Returns load_1m, load_5m, load_15m per node (reflects network + I/O)
```

**You get back (real-time):** Node table with load averages. Load > num_CPUs means system is overloaded (including network I/O).

---

**Q45: Check the indexing rate of a specific index.**

**You type:**
```
FROM filebeat-* | WHERE @timestamp > NOW() - 1 hour | STATS doc_count = COUNT(*) | EVAL docs_per_min = doc_count / 60
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix â†’ ES|QL passthrough
   â†’ calls esql_query()               â† LIVE ES|QL
   â†’ COUNT(*) = total docs in last hour, divided by 60 = docs/minute
```

**You get back (real-time data):**
```markdown
| doc_count  | docs_per_min |
| ---:       | ---:         |
| 11,389,821 | 189,830      |
```
â†’ ~190K docs per minute indexing rate.

---

**Q46: Find out how much time each query took across various nodes.**

**You type:**
```
slow services
```

**What happens behind the scenes:**
```
Router detects: "SLOW" + "SERVICE/QUERY"
   â†’ calls slow_services(time_range="1h", threshold_ms=100)
      â†’ ES|QL apm_overview() query    â† LIVE
      â†’ Filters: p95 > 100ms, sorts by P95 DESC
```

**You get back (real-time):** Services ranked by P95 latency â€” the slowest queries/requests are at the top.

---

**Q47: Check for any performance bottlenecks in Elasticsearch nodes.**

**You type:**
```
dashboard
```

**What happens behind the scenes:**
```
Router detects: "DASHBOARD/HEALTH CHECK/EVERYTHING/ANY PROBLEM"
   â†’ calls dashboard(time_range="1h")
      â†’ Runs 3 queries IN PARALLEL:   â† ALL LIVE
        1. apm_overview()    â†’ service latency + errors
        2. uptime_status()   â†’ monitor up/down
        3. error_analysis()  â†’ top errors
      â†’ Combines into single dashboard view
      â†’ Root Cause Engine analyzes everything together
```

**You get back (real-time data):**
```markdown
### ðŸ“Š DevOps Dashboard (last 1h)

#### ðŸ”§ Services (7 total)
| Service     | Avg     | P95      | Requests | Error% |
| :---        | ---:    | ---:     | ---:     | ---:   |
| CronSync  | 1402ms  | 4210ms   | 1,673    | 0.12%  |
| WebPortal     | 50ms    | 125ms    | 605      | 0.0%   |
| ...         | ...     | ...      | ...      | ...    |

#### ðŸ“¡ Uptime Monitors
| Monitor     | Status | Availability | Avg Response |
| :---        | :---   | ---:         | ---:         |
| ESB-Web     | ðŸŸ¢ UP  | 100%         | 45ms         |
| Portal      | ðŸŸ¢ UP  | 99.8%        | 120ms        |

#### âŒ Top Errors
| Count | Service | Message          |
| ---:  | :---    | :---             |
| 238   | WebPortal | DB not Connected |

ðŸ§  **Overall Assessment:** ðŸŸ¡ WARNING â€” DB errors dominating WebPortal.
Services running but degraded. Investigate Oracle DB connectivity.
```

---

**Q48: List memory consumption and garbage collection stats for JVM nodes.**

**You type:**
```
cluster nodes
```

**What happens behind the scenes:**
```
Router detects: "NODE" keywords
   â†’ calls cluster_nodes()
      â†’ es.cat.nodes(h="...heap.percent...")  â† LIVE API
      â†’ heap_percent = JVM heap usage (GC pressure indicator)
      â†’ >75% = warn, >85% = critical GC pressure
```

**You get back (real-time):** Node table â€” heap% column is your JVM/GC indicator. heap at 45% = healthy. Above 80% = frequent GC pauses possible.

---

**Q49: Get node-level health metrics for performance monitoring.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
Router detects: "HOST" + "METRIC/HEALTH"
   â†’ calls host_metrics(time_range="1h")
      â†’ ES|QL on metrics-system.*     â† LIVE Metricbeat data
      â†’ CPU%, memory%, disk% per host.name
```

**You get back (real-time):** Same as Q41 â€” comprehensive host metrics from Metricbeat. Values change on every query as system load shifts.

---

**Q50: Find out the resource consumption for a specific shard.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
Router detects: "SHARD" + "RESOURCE/ALLOCATION"
   â†’ calls shard_allocation()
      â†’ es.cat.shards()               â† LIVE API
      â†’ Each shard shows: docs count + store size + assigned node
      â†’ Combine with cluster_nodes() for node-level CPU/RAM/disk
```

**You get back (real-time):** Per-shard size and doc counts. To see which node is overloaded, cross-reference with `host metrics` or `cluster nodes`.

---

### 1.6 Alerting and Anomaly Detection (10 queries)

---

**Q51: Get anomalies detected in your logs over the last 24 hours.**

**You type:**
```
security alerts last 24h
```

**What happens behind the scenes:**
```
Router detects: "SECURITY/ALERT/ANOMALY" keywords + time "24h"
   â†’ calls security_alerts(time_range="24h", severity="")
      â†’ ES bool query on .alerts-security.alerts-*,.siem-signals-*:  â† LIVE
        must: range @timestamp > now-24h
        aggs: by_severity (terms), by_rule (terms)
      â†’ Returns top 30 recent alerts + severity breakdown + top rules
```

**You get back (real-time data):**
```markdown
### ðŸ›¡ï¸ Security Alerts (last 24h) â€” 12 total

**By Severity:** ðŸ”´ critical: 2 | ðŸŸ  high: 5 | ðŸŸ¡ medium: 3 | ðŸŸ¢ low: 2

**Top Rules:**
- Unusual Login Activity: 3
- High Error Rate Anomaly: 2
- Brute Force Attempt: 2

| Time                | Severity | Rule                   | Host         |
| :---                | :---     | :---                   | :---         |
| 2026-04-12T08:45:12 | ðŸ”´ critical | Unusual Login Activity | wl-esbtest02 |
| 2026-04-12T06:30:45 | ðŸŸ  high     | High Error Rate        | wl-esbtest02 |
```

---

**Q52: Fetch alerts with high severity in your system.**

**You type:**
```
security alerts high
```

**What happens behind the scenes:**
```
Router detects: "SECURITY/ALERT" + "HIGH"
   â†’ calls security_alerts(time_range="24h", severity="high")
      â†’ ES bool query:                â† LIVE
        must: range @timestamp + term kibana.alert.severity = "high"
      â†’ Returns only HIGH severity alerts
```

**You get back (real-time):** Filtered table â€” only high-severity alerts with timestamps, rule names, and affected hosts.

---

**Q53: Get the history of a specific alert in your system.**

**You type:**
```
search for "Unusual Login Activity" last 7d
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" + time "7d"
   â†’ calls log_search(query_text="Unusual Login Activity", time_range="7d")
      â†’ ES multi_match across all log indices    â† LIVE (7-day window)
      â†’ Returns every occurrence of this alert pattern
```

**You get back (real-time):** Alert history showing when this rule fired, how often, and on which hosts.

---

**Q54: Search for alerts triggered by a specific anomaly.**

**You type:**
```
security alerts last 7d
```

**What happens behind the scenes:**
```
Router detects: "SECURITY/ALERT" + time "7d"
   â†’ calls security_alerts(time_range="7d")
      â†’ ES query on .alerts-security.*    â† LIVE
      â†’ Aggregates by rule name â†’ shows which anomaly rules triggered most
```

**You get back (real-time):** All alerts from 7 days with rule breakdown â€” identifies which anomaly detections are firing.

---

**Q55: Retrieve all alerts in the system from the last 7 days.**

**You type:**
```
security alerts last 7d
```

**What happens behind the scenes:**
```
   â†’ calls security_alerts(time_range="7d")
      â†’ Same as Q54 â€” returns ALL alert types from 7d window   â† LIVE
      â†’ by_severity + by_rule aggregations + top 30 recent alerts
```

**You get back (real-time):** Complete 7-day alert table with severity breakdown and rule frequency.

---

**Q56: Check for high latency alerts from APM services.**

**You type:**
```
slow services last 24h
```

**What happens behind the scenes:**
```
Router detects: "SLOW" + "SERVICE" + time "24h"
   â†’ calls slow_services(time_range="24h", threshold_ms=100)
      â†’ ES|QL on traces-apm-*         â† LIVE (24h window)
      â†’ Filters: P95 > 100ms â†’ these ARE your latency alerts
      â†’ Sorts by P95 DESC
```

**You get back (real-time):** Services with P95 > 100ms over the last 24 hours â€” your real-time latency alerting.

---

**Q57: Find out if any specific threshold was breached recently.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
Router detects: "HOST" + "METRIC/THRESHOLD/BREACH"
   â†’ calls host_metrics(time_range="1h")      â† LIVE
   â†’ Root Cause Engine auto-checks thresholds:
     - CPU > 85% â†’ ðŸ”´ "CPU critical!"
     - Memory > 90% â†’ ðŸ”´ "Memory exhaustion risk!"
     - Disk > 85% â†’ ðŸ”´ "Disk full â€” cluster may go read-only!"
```

**You get back (real-time):** Metrics table + automatic threshold breach alerts. If everything is fine: "âœ… All metrics in safe range."

---

**Q58: Get the details of recent anomaly detection jobs.**

**You type:**
```
FROM .ml-anomalies-* | WHERE @timestamp > NOW() - 24 hours | STATS count = COUNT(*) BY job_id, result_type | SORT count DESC | LIMIT 20
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix â†’ ES|QL passthrough
   â†’ calls esql_query()               â† LIVE ES|QL on ML anomaly index
   â†’ Returns anomaly detection results per job
```

**You get back (real-time data):**
```markdown
| job_id              | result_type | count |
| :---                | :---        | ---:  |
| high-latency-detect | record      | 45    |
| error-rate-anomaly  | bucket      | 12    |
```

---

**Q59: Check for performance anomalies that might be affecting service uptime.**

**You type:**
```
uptime
```

**What happens behind the scenes:**
```
Router detects: "UPTIME/DOWN/MONITOR/AVAILABILITY"
   â†’ calls uptime_status(time_range="10m")
      â†’ ES|QL on heartbeat-*:         â† LIVE
        FROM heartbeat-*
        | WHERE @timestamp > NOW() - 10 minutes
        | EVAL is_up = CASE(monitor.status == "up", 1, 0),
               is_down = CASE(monitor.status == "down", 1, 0)
        | STATS last_status = LAST(monitor.status),
                avg_response_ms = AVG(monitor.duration.us)/1000,
                up_checks = SUM(is_up), down_checks = SUM(is_down),
                total_checks = COUNT(*)
          BY monitor.name, monitor.id, url.full
        | EVAL availability_pct = up_checks*100/total_checks
        | SORT availability_pct ASC
```

**You get back (real-time data):**
```markdown
### ðŸ“¡ Uptime Status (last 10m)
**4 monitors | ðŸ”´ 0 down**

| Monitor     | URL                      | Status | Availability | Avg Response |
| :---        | :---                     | :---   | ---:         | ---:         |
| ESB-Web     | http://your-jenkins-host/esb  | ðŸŸ¢ UP  | 100%         | 45ms         |
| Portal      | http://your-ollama-host/app  | ðŸŸ¢ UP  | 99.8%        | 120ms        |
| BFL-API     | http://your-app-host/api  | ðŸŸ¢ UP  | 100%         | 8ms          |
| Jenkins     | http://your-jenkins-host:8080 | ðŸŸ¢ UP  | 100%         | 200ms        |
```

---

**Q60: Retrieve alerts for missing logs from a specific host.**

**You type:**
```
search for wl-esbtest02 in logs last 6h
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + host name + time "6h"
   â†’ calls log_search(query_text="wl-esbtest02", time_range="6h")
      â†’ ES multi_match                â† LIVE
      â†’ If total_matches = 0 â†’ host stopped sending logs!
      â†’ Root Cause Engine: "No logs from host in 6h â€” agent may be down"
```

**You get back (real-time):** If matches exist: normal log list. If 0 matches: "âš ï¸ No logs received from wl-esbtest02 in 6 hours â€” check Filebeat agent status and network connectivity."

---

### 1.7 Indexing and Query Performance (10 queries)

---

**Q61: Get the query response time for a specific index.**

**You type:**
```
detail for WebApiService
```

**What happens behind the scenes:**
```
Router detects: service name + "DETAIL"
   â†’ calls service_detail(service_name="WebApiService", time_range="1h")
      â†’ ES|QL on traces-apm-*         â† LIVE
      â†’ Per-endpoint: avg_ms, p50, p95, p99 response times
```

**You get back (real-time):** Per-endpoint latency table showing exactly how long each API call takes.

---

**Q62: Fetch the number of documents indexed in the last 24 hours.**

**You type:**
```
FROM filebeat-* | WHERE @timestamp > NOW() - 24 hours | STATS total_docs = COUNT(*)
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix â†’ ES|QL passthrough
   â†’ calls esql_query()               â† LIVE count across 24h window
```

**You get back (real-time):**
```markdown
| total_docs |
| ---:       |
| 2,456,789  |
```

---

**Q63: Retrieve the size of the largest document in an index.**

**You type:**
```
FROM filebeat-* | WHERE @timestamp > NOW() - 1 hour | EVAL msg_len = LENGTH(message) | SORT msg_len DESC | LIMIT 5
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix â†’ ES|QL passthrough
   â†’ calls esql_query()               â† LIVE â€” computes message length per doc
   â†’ Returns top 5 largest messages
```

**You get back (real-time):** Top 5 longest messages with their character count â€” identifies oversized log entries (stack traces, etc.).

---

**Q64: Check the query performance for specific queries on indices.**

**You type:**
```
slow services
```

**What happens behind the scenes:**
```
Router detects: "SLOW" + "QUERY/SERVICE"
   â†’ calls slow_services(time_range="1h", threshold_ms=100)
      â†’ ES|QL â†’ filters P95 > 100ms   â† LIVE
```

**You get back (real-time):** Services ranked by P95 â€” slowest queries/requests at top with exact percentile timings.

---

**Q65: Get the total search rate across all indices.**

**You type:**
```
throughput
```

**What happens behind the scenes:**
```
Router detects: "THROUGHPUT/RPM/RATE/TRAFFIC"
   â†’ calls throughput(time_range="1h")
      â†’ Same ES|QL as apm_overview    â† LIVE
      â†’ Calculates: rpm = total_requests / minutes_in_range
      â†’ Sorts by RPM DESC (busiest service first)
```

**You get back (real-time data):**
```markdown
### ðŸ“ˆ Throughput (last 1h) â€” Total: 48.2 RPM across 7 services

| Service     | Requests | RPM  | Avg Latency |
| :---        | ---:     | ---: | ---:        |
| CronSync  | 1,673    | 27.9 | 1402ms      |
| WebPortal     | 605      | 10.1 | 50ms        |
| CronService   | 602      | 10.0 | 1946ms      |
| WebApiService   | 116      | 1.9  | 124ms       |
| PartnerAPIs    | 10       | 0.2  | 2.7ms       |
```

---

**Q66: Check the number of active queries running on a node.**

**You type:**
```
cluster nodes
```

**What happens behind the scenes:**
```
Router detects: "NODE" keywords
   â†’ calls cluster_nodes()
      â†’ es.cat.nodes()                â† LIVE API
      â†’ CPU% and load_1m reflect active query load
      â†’ High CPU + high load = many concurrent queries
```

**You get back (real-time):** Node table â€” CPU% and load averages indicate active query pressure.

---

**Q67: Get query times for different search patterns across indices.**

**You type:**
```
FROM traces-apm-* | WHERE @timestamp > NOW() - 1 hour AND transaction.type == "request" | STATS avg_ms = AVG(transaction.duration.us)/1000, count = COUNT(*) BY transaction.name | SORT avg_ms DESC | LIMIT 20
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix â†’ ES|QL passthrough
   â†’ calls esql_query()               â† LIVE ES|QL
   â†’ Returns per-endpoint latency across all request-type transactions
```

**You get back (real-time):** Query time per search pattern/endpoint â€” ranked from slowest to fastest.

---

**Q68: Find the most frequently queried field in an index.**

**You type:**
```
FROM traces-apm-* | WHERE @timestamp > NOW() - 1 hour | STATS count = COUNT(*) BY transaction.name | SORT count DESC | LIMIT 10
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix â†’ ES|QL passthrough
   â†’ calls esql_query()               â† LIVE
```

**You get back (real-time):** Top 10 most frequently called endpoints/transactions.

---

**Q69: Measure the indexing rate of multiple indices at once.**

**You type:**
```
list indices
```

**What happens behind the scenes:**
```
Router detects: "LIST" + "INDEX"
   â†’ calls index_list()               â† LIVE
   â†’ doc counts are cumulative â€” compare two queries minutes apart to calculate rate
```

**You get back (real-time):** All indices with current doc counts. Run again in 5 mins, subtract = indexing rate.

---

**Q70: Find the total number of search queries across your indices over a period.**

**You type:**
```
throughput last 24h
```

**What happens behind the scenes:**
```
Router detects: "THROUGHPUT" + time "24h"
   â†’ calls throughput(time_range="24h")
      â†’ ES|QL on traces-apm-*         â† LIVE (24h window)
      â†’ Total requests + RPM per service
```

**You get back (real-time):** Total request count and RPM over 24 hours.

---

### 1.8 Node Monitoring (10 queries)

---

**Q71: Get JVM memory statistics from all nodes.**

**You type:**
```
cluster nodes
```

**What happens behind the scenes:**
```
Router detects: "NODE/JVM/HEAP"
   â†’ calls cluster_nodes()
      â†’ es.cat.nodes(h="...heap.percent,ram.percent...")  â† LIVE API
      â†’ heap.percent = JVM heap usage, ram.percent = OS RAM usage
```

**You get back (real-time):** Node table with heap% (JVM) and RAM% (OS). Heap > 75% = GC pressure warning.

---

**Q72: Retrieve disk I/O metrics for each node in the cluster.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
Router detects: "DISK/HOST" + "METRIC/IO"
   â†’ calls host_metrics(time_range="1h")
      â†’ ES|QL on metrics-system.*     â† LIVE Metricbeat data
      â†’ disk_pct shows storage utilization
```

**You get back (real-time):** Disk usage percentage per host. For detailed I/O (read/write bytes), use ES|QL on metricbeat system.diskio fields.

---

**Q73: Find the list of all active nodes in the cluster.**

**You type:**
```
cluster nodes
```

**What happens behind the scenes:**
```
   â†’ calls cluster_nodes()
      â†’ es.cat.nodes()                â† LIVE â€” only returns ACTIVE nodes
      â†’ If a node is down, it simply won't appear in the list
```

**You get back (real-time):** Table of active nodes. Missing nodes = down nodes.

---

**Q74: Check the node's availability and health.**

**You type:**
```
cluster health
```

**What happens behind the scenes:**
```
   â†’ calls cluster_health()
      â†’ es.cluster.health()           â† LIVE
      â†’ number_of_nodes field = active count
      â†’ If expected 3 nodes but shows 2 â†’ one node is down
```

**You get back (real-time):** Cluster health with node count. Node disappearance triggers YELLOW/RED status.

---

**Q75: Get the total heap memory usage across all nodes.**

**You type:**
```
cluster nodes
```

**What happens behind the scenes:**
```
   â†’ calls cluster_nodes()            â† LIVE API
   â†’ Each node's heap.percent shown individually
   â†’ Sum all heap% / node_count = average cluster heap usage
```

**You get back (real-time):** Per-node heap% table. Add them up for total cluster JVM memory picture.

---

**Q76: List the CPU usage percentage for each node in the cluster.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
   â†’ calls host_metrics(time_range="1h")
      â†’ ES|QL: AVG(system.cpu.total.norm.pct)*100 BY host.name  â† LIVE
      â†’ Returns CPU% per host from Metricbeat
```

**You get back (real-time):** CPU% per host â€” refreshes every query.

---

**Q77: Check which node is using the most CPU.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
   â†’ calls host_metrics()             â† LIVE
   â†’ Results sorted by cpu_pct DESC â†’ highest CPU node is first row
```

**You get back (real-time):** Table sorted by CPU descending â€” first row = highest CPU consumer.

---

**Q78: Find the number of shards allocated to a specific node.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   â†’ calls shard_allocation()
      â†’ es.cat.shards()               â† LIVE API
      â†’ Group by node â†’ count primary + replica per node
```

**You get back (real-time):** Full shard table â€” filter by node column to count shards per node.

---

**Q79: Get real-time memory usage per node.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
   â†’ calls host_metrics()             â† LIVE ES|QL on Metricbeat
   â†’ mem_pct and mem_used_gb refreshed on every call
```

**You get back (real-time):** Memory% and GB used per host â€” changes reflect real-time workload.

---

**Q80: Retrieve information on nodes that are running out of disk space.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
   â†’ calls host_metrics()             â† LIVE
   â†’ Root Cause Engine auto-checks: disk_pct > 85%
     â†’ ðŸ”´ "CRITICAL: host disk at 92% â€” ES may enter read-only mode!"
     â†’ Recommends: delete old indices, add storage, or enable ILM
```

**You get back (real-time):** Metrics table + automatic disk alerts if any host exceeds 85%.

---

### 1.9 Shard and Replication (10 queries)

---

**Q81: Get the number of shards per index.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   â†’ calls shard_allocation()
      â†’ es.cat.shards()               â† LIVE API
      â†’ total_shards count + per-index primary/replica breakdown
```

**You get back (real-time):** Total shard count + detailed per-index shard listing.

---

**Q82: Retrieve information about shard allocation across nodes.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   â†’ calls shard_allocation()          â† LIVE
   â†’ Each shard: index, shard#, primary/replica, state, docs, size, NODE
   â†’ Shows exactly which node holds each shard
```

**You get back (real-time):** Full shard-to-node mapping table.

---

**Q83: Check the status of replica shards for a specific index.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   â†’ calls shard_allocation()          â† LIVE
   â†’ Filter type=replica â†’ shows STARTED (healthy) or UNASSIGNED (missing)
   â†’ Unassigned replicas include reason code
```

**You get back (real-time):** Replica shard status â€” STARTED on a node (replicated) or UNASSIGNED with reason.

---

**Q84: Check if any shards are unassigned in the cluster.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   â†’ calls shard_allocation()          â† LIVE
   â†’ Prominently shows unassigned_count at top
   â†’ Separate "âš  Unassigned Shards" section with reasons
```

**You get back (real-time):** Unassigned shard count + table with index, shard#, type, and reason (INDEX_CREATED, NODE_LEFT, ALLOCATION_FAILED, etc.).

---

**Q85: View the replication status of an index.**

**You type:**
```
cluster health
```

**What happens behind the scenes:**
```
   â†’ calls cluster_health()            â† LIVE
   â†’ active_shards vs active_primary_shards
   â†’ If active_shards = 2 Ã— primary â†’ all replicas assigned
   â†’ If active_shards = primary â†’ NO replicas (single-node)
```

**You get back (real-time):** Cluster health table â€” difference between active_shards and active_primary_shards = number of active replicas.

---

**Q86: Get detailed information on primary and replica shards.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   â†’ calls shard_allocation()          â† LIVE
   â†’ prirep column: p=primary, r=replica
   â†’ Shows state, docs, size, node for each
```

**You get back (real-time):** Every shard with explicit primary/replica label, state, and node assignment.

---

**Q87: Retrieve the list of failed or incomplete shard recoveries.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   â†’ calls shard_allocation()          â† LIVE
   â†’ Filter state: INITIALIZING = recovery in progress, RELOCATING = moving
   â†’ These are active recoveries happening RIGHT NOW
```

**You get back (real-time):** INITIALIZING shards = active recovery. RELOCATING = shard moving between nodes.

---

**Q88: Find out how many primary and replica shards are on each node.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   â†’ calls shard_allocation()          â† LIVE
   â†’ Group by node + prirep â†’ count per node
```

**You get back (real-time):** Shard table â€” count primary (p) and replica (r) entries per node for balance analysis.

---

**Q89: Check the balance of shards across all nodes.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   â†’ calls shard_allocation()          â† LIVE
   â†’ If one node has significantly more shards â†’ imbalanced
   â†’ Root Cause Engine: "Node A has 80 shards, Node B has 12 â€” rebalance needed"
```

**You get back (real-time):** Per-node shard distribution. Even distribution = healthy. Skew = performance hotspot.

---

**Q90: Get the size of each shard in the cluster.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   â†’ calls shard_allocation()          â† LIVE
   â†’ Each shard row includes: docs count + store size (e.g., "17.7gb")
```

**You get back (real-time):** Every shard with its live size â€” identify oversized shards (>50GB = should be split).

---

### 1.10 Security and Access Control (10 queries)

---

**Q91: Check the roles and permissions for a user.**

**You type:**
```
who am I
```

**What happens behind the scenes:**
```
Router detects: "WHO AM I" â†’ friendly handler
   â†’ Returns connected module info:
     - ELK: check_connection() â†’ ES user + cluster name
     - Jenkins: get_my_permissions() â†’ user + permission list
     - Jira/Confluence: connected user + access_level
```

**You get back (real-time):** Your authenticated identity across all connected modules + your access level (self_only or full).

---

**Q92: List all active users in your Elasticsearch setup.**

> âš  ES Security API user listing requires admin privileges. Use Kibana â†’
> Stack Management â†’ Security â†’ Users for user management.

---

**Q93: Retrieve security settings for specific indices.**

**You type:**
```
security alerts
```

**What happens behind the scenes:**
```
   â†’ calls security_alerts(time_range="24h")
      â†’ ES query on .alerts-security.alerts-*    â† LIVE
      â†’ Returns actual security alerts/detections from ES Security
```

**You get back (real-time):** Active security alerts with severity, rule name, host, and timestamp.

---

**Q94: Get information about the audit logs of your Elasticsearch cluster.**

**You type:**
```
search for audit last 24h
```

**What happens behind the scenes:**
```
   â†’ calls log_search(query_text="audit", time_range="24h")
      â†’ ES multi_match across all log indices    â† LIVE
      â†’ Returns audit-related log entries
```

**You get back (real-time):** Audit log entries from the cluster â€” login attempts, API calls, configuration changes.

---

**Q95: Check if any users are performing actions with elevated privileges.**

**You type:**
```
security alerts last 24h
```

**What happens behind the scenes:**
```
   â†’ calls security_alerts(time_range="24h")    â† LIVE
   â†’ Includes privilege escalation alerts from ES Security rules
   â†’ by_rule aggregation shows which security rules fired
```

**You get back (real-time):** Security alerts â€” includes privilege escalation, unusual access patterns, and brute force attempts.

---

**Q96: View security settings of the cluster's API keys.**

**You type:**
```
cluster settings
```

**What happens behind the scenes:**
```
   â†’ calls cluster_settings()          â† LIVE
   â†’ Returns xpack.security.* settings including API key configuration
```

**You get back (real-time):** Cluster settings table filtered for security-related entries.

---

**Q97: Get detailed logs on failed login attempts.**

**You type:**
```
search for "authentication_failed" last 24h
```

**What happens behind the scenes:**
```
   â†’ calls log_search(query_text="authentication_failed", time_range="24h")  â† LIVE
   â†’ Returns all failed authentication log entries
```

**You get back (real-time):** Every failed login attempt â€” timestamp, source IP, username attempted, and failure reason.

---

**Q98: Retrieve information on all configured security realms.**

**You type:**
```
cluster settings
```

**What happens behind the scenes:**
```
   â†’ calls cluster_settings()          â† LIVE
   â†’ xpack.security.authc.realms.* entries show configured realms
```

**You get back (real-time):** Cluster settings showing native, LDAP, PKI, and other configured authentication realms.

---

**Q99: Check the configuration of role-based access control (RBAC).**

> âš  RBAC configuration is managed via Kibana â†’ Stack Management â†’ Security â†’ Roles.
> The AI operates under the configured `elastic` superuser account.

---

**Q100: List all IP addresses with access to your cluster.**

**You type:**
```
search for "transport" last 24h
```

**What happens behind the scenes:**
```
   â†’ calls log_search(query_text="transport", time_range="24h")  â† LIVE
   â†’ Returns transport connection log entries with client IPs
```

**You get back (real-time):** Transport connection logs showing client IP addresses and connection events.

---

## PART 2: JIRA (50 Queries â€” skip delete)

> **All Jira queries are LIVE.** Every search hits the Jira REST API v2 at
> `https://your-jira-instance.atlassian.net` in real-time. Results are scoped to YOUR
> user by default (assignee=currentUser() OR reporter=currentUser()) unless full access is granted.

---

### 2.1 Project and Issue Management (10 queries â€” skip delete)

---

**Q1: Create a new project in Jira for the upcoming release.**

> âš  **Admin operation â€” not available via ChatOps.** Use Jira Admin â†’ Projects â†’ Create Project.
> Project creation requires Jira System Administrator role.

---

**Q2: List all issues in a specific project.**

**You type:**
```
jql: project = TPCE
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix â†’ JQL search mode
   â†’ calls search_issues(jql="project = TPCE", max_results=20, user_scoped=True)
      â†’ POST /rest/api/2/search       â† LIVE Jira API
        body: { "jql": "(project = TPCE) AND (assignee = currentUser()
                         OR reporter = currentUser())",
                "maxResults": 20,
                "fields": ["summary","status","priority","assignee","issuetype"] }
      â†’ Returns matching issues (scoped to YOUR tickets)
```

**You get back (real-time data):**
```markdown
### Jira Search Results â€” 15 issues

| Key       | Summary                         | Status      | Priority | Assignee |
| :---      | :---                            | :---        | :---     | :---     |
| TPCE-456  | Fix login timeout               | In Progress | High     | Mahadeer |
| TPCE-445  | Update deployment docs          | To Do       | Medium   | Mahadeer |
| TPCE-432  | DB migration script for v2.1    | Done        | High     | Mahadeer |
| TPCE-421  | API endpoint returns 500        | In Review   | Critical | Mahadeer |
```

---

**Q3: Create a new issue in a specific project (Bug, Story, Task, Epic).**

**You type:**
```
create bug in TPCE: Login page not loading after deployment
```

**What happens behind the scenes:**
```
Router detects: "CREATE" + "BUG/TASK/STORY" + "IN" + project key
   â†’ Parses: project="TPCE", summary="Login page not loading after deployment",
             issue_type="Bug", priority="Medium" (default)
   â†’ calls create_issue(project="TPCE", summary="...", issue_type="Bug")
      â†’ POST /rest/api/2/issue        â† LIVE Jira API
        body: { "fields": { "project": {"key": "TPCE"},
                "summary": "Login page not loading after deployment",
                "issuetype": {"name": "Bug"},
                "priority": {"name": "Medium"} } }
      â†’ Boss alert email sent (create operation logged)
```

**You get back (real-time data):**
```markdown
âœ… **Issue Created Successfully!**

| Field       | Value                                        |
| :---        | :---                                         |
| **Key**     | TPCE-789                                     |
| **Type**    | Bug                                          |
| **Summary** | Login page not loading after deployment      |
| **Priority**| Medium                                       |
| **URL**     | https://your-jira-instance.atlassian.net/browse/TPCE-789 |
```

---

**Q4: Search for all open issues assigned to a specific user.**

**You type:**
```
my open tickets
```

**What happens behind the scenes:**
```
Router detects: "MY" + "TICKET/ISSUE/TASK" + "OPEN"
   â†’ calls get_my_issues(status="open")
      â†’ Builds JQL: (assignee = currentUser() OR reporter = currentUser())
                     AND status NOT IN ("Done", "Closed", "Resolved")
      â†’ POST /rest/api/2/search       â† LIVE
```

**You get back (real-time data):**
```markdown
### My Open Issues â€” 8 tickets

| Key       | Summary                         | Status      | Priority | Assignee |
| :---      | :---                            | :---        | :---     | :---     |
| TPCE-456  | Fix login timeout               | In Progress | High     | Mahadeer |
| TPCE-445  | Update deployment docs          | To Do       | Medium   | Mahadeer |
| TPCE-421  | API endpoint returns 500        | In Review   | Critical | Mahadeer |
```

---

**Q5: Search for issues with a specific label or component.**

**You type:**
```
jql: labels = deployment
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   â†’ calls search_issues(jql="labels = deployment", user_scoped=True)
      â†’ Appends user scope: AND (assignee=currentUser() OR reporter=currentUser())
      â†’ POST /rest/api/2/search       â† LIVE
```

**You get back (real-time):** Issues with "deployment" label, scoped to your tickets.

---

**Q6: Find issues that are blocking the release or deployment process.**

**You type:**
```
jql: priority = Blocker AND status != Done
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   â†’ calls search_issues(jql="priority = Blocker AND status != Done")
      â†’ POST /rest/api/2/search       â† LIVE
      â†’ Returns all unresolved Blocker issues (scoped to you)
```

**You get back (real-time):** All blocker-priority issues still open â€” these are your release gates.

---

**Q7: Assign an issue to a different user.**

> âš  **Field update â€” not available via ChatOps.** Open the ticket in Jira and change the assignee field.
> The AI can show you the ticket: type `TPCE-456` to view it.

---

**Q8: Link two issues together as a blocker or dependency.**

> âš  **Issue linking â€” use Jira UI.** Go to issue â†’ Link â†’ select relationship type.

---

**Q9: Search for issues in a specific version or sprint.**

**You type:**
```
jql: sprint in openSprints()
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   â†’ calls search_issues(jql="sprint in openSprints()")  â† LIVE
   â†’ Returns all issues in currently active sprints (scoped to you)
```

**You get back (real-time):** All your issues in the current active sprint with status.

---

**Q10: Bulk edit a set of issues to change their priority or assignee.**

> âš  **Bulk operations â€” use Jira UI.** Search â†’ select issues â†’ Bulk Change.

---

### 2.2 Issue Transitions and Updates (10 queries)

---

**Q11: Transition an issue to the next stage of the workflow.**

> âš  **Workflow transition â€” use Jira UI.** Open ticket â†’ click status dropdown.
> The AI can show current status: type `TPCE-456`.

---

**Q12: Set a due date for a specific issue.**

> âš  **Field update â€” use Jira UI.** Edit issue â†’ Due Date field.

---

**Q13: Mark an issue as resolved and provide a resolution note.**

> âš  **Workflow transition â€” use Jira UI.** Click "Resolve" on the issue.

---

**Q14: Reopen a previously closed issue.**

> âš  **Workflow transition â€” use Jira UI.**

---

**Q15: Change the priority of an issue to high or critical.**

> âš  **Field update â€” use Jira UI.** Edit issue â†’ Priority field.

---

**Q16: Add a comment to an issue regarding progress or blockers.**

> âš  **Comment â€” use Jira UI.** Open issue â†’ Comment section â†’ Add.

---

**Q17: Assign a label to an issue.**

> âš  **Label update â€” use Jira UI.** Edit issue â†’ Labels field.

---

**Q18: Create a sub-task for an existing issue.**

**You type:**
```
create task in TPCE: Write unit tests for login module
```

**What happens behind the scenes:**
```
Router detects: "CREATE" + "TASK" + "IN" + project
   â†’ calls create_issue(project="TPCE", summary="...", issue_type="Task")
      â†’ POST /rest/api/2/issue        â† LIVE
      â†’ Boss alert sent
```

**You get back (real-time):** New task created with key, URL, and confirmation. Sub-task linking to parent must be done in Jira UI.

---

**Q19: Set an issue's epic link or story points for agile tracking.**

> âš  **Field update â€” use Jira UI.** Edit issue â†’ Epic Link / Story Points fields.

---

**Q20: Move an issue to a different project.**

> âš  **Move operation â€” use Jira UI.** Issue â†’ Move Issue wizard.

---

### 2.3 Sprint and Backlog Management (10 queries)

---

**Q21: Create a new sprint and assign issues to it.**

> âš  **Sprint creation â€” requires Board Admin.** Use Jira Board â†’ Create Sprint.

---

**Q22: Search for all issues in a sprint by status.**

**You type:**
```
jql: sprint in openSprints() AND status = "In Progress"
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   â†’ calls search_issues(jql='sprint in openSprints() AND status = "In Progress"')
      â†’ POST /rest/api/2/search       â† LIVE
      â†’ Returns in-progress issues in current sprint (scoped to you)
```

**You get back (real-time):** Only in-progress issues from the active sprint.

---

**Q23: View the backlog for a specific project.**

**You type:**
```
jql: project = TPCE AND sprint is EMPTY AND status != Done
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   â†’ calls search_issues(jql="project = TPCE AND sprint is EMPTY AND status != Done")
      â†’ POST /rest/api/2/search       â† LIVE
      â†’ Returns unsprinted, open issues = backlog
```

**You get back (real-time):** All backlog items (not in any sprint, not done).

---

**Q24: Move issues from the backlog into an active sprint.**

> âš  **Sprint planning â€” use Jira Board.** Drag issues from Backlog into Sprint.

---

**Q25: Complete a sprint and move unfinished issues to the backlog.**

> âš  **Sprint completion â€” use Jira Board.** Click "Complete Sprint" button.

---

**Q26: View burndown charts for a specific sprint.**

> âš  **Charts â€” visual Jira feature.** Board â†’ Reports â†’ Burndown Chart.

---

**Q27: Reassign issues from a sprint backlog to another sprint.**

> âš  **Sprint reassignment â€” use Jira Board.** Drag issues between sprints.

---

**Q28: Check the status of all issues for the current sprint.**

**You type:**
```
jql: sprint in openSprints()
```

**What happens behind the scenes:**
```
Router detects: "jql:" prefix
   â†’ calls search_issues(jql="sprint in openSprints()")  â† LIVE
```

**You get back (real-time):** Full list of sprint issues with current status â€” To Do, In Progress, In Review, Done.

---

**Q29: Search for issues in a release candidate version.**

**You type:**
```
jql: fixVersion = "2.1.0"
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql='fixVersion = "2.1.0"')     â† LIVE
   â†’ Returns all issues targeted for v2.1.0 release
```

**You get back (real-time):** Issues in the 2.1.0 release with status breakdown.

---

**Q30: Create a sprint retrospective task for the team.**

**You type:**
```
create task in TPCE: Sprint 15 Retrospective - Action Items
```

**What happens behind the scenes:**
```
   â†’ calls create_issue(project="TPCE", summary="Sprint 15 Retrospective - Action Items",
                         issue_type="Task")
      â†’ POST /rest/api/2/issue        â† LIVE
      â†’ Boss alert sent
```

**You get back (real-time):** New task created with key and URL.

---

### 2.4 Reporting and Metrics (10 queries)

---

**Q31: Generate a report for the current sprint's progress.**

**You type:**
```
jql: sprint in openSprints()
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql="sprint in openSprints()")  â† LIVE
   â†’ Returns all sprint issues â€” count by status gives progress:
     Done=X, In Progress=Y, To Do=Z
```

**You get back (real-time):** Sprint issue list â€” manually count Done/In Progress/To Do for progress ratio.

---

**Q32: Track the number of issues resolved versus created in the sprint.**

**You type:**
```
jql: sprint in openSprints() AND status = Done
```
Then:
```
jql: sprint in openSprints() AND created >= startOfSprint()
```

**What happens behind the scenes:**
```
   â†’ Two LIVE Jira API calls:
     1. Count of Done issues = resolved
     2. Count of recently created = new additions
   â†’ Compare: if created > resolved â†’ sprint scope creep
```

**You get back (real-time):** Two result sets â€” compare counts for sprint velocity analysis.

---

**Q33: Generate a velocity chart for a specific team or project.**

> âš  **Charts â€” visual Jira feature.** Board â†’ Reports â†’ Velocity Chart.

---

**Q34: Create a report showing the number of overdue issues.**

**You type:**
```
jql: due < now() AND status != Done
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql="due < now() AND status != Done")  â† LIVE
   â†’ Returns issues past their due date that are still open
```

**You get back (real-time):** All overdue issues â€” these need immediate attention.

---

**Q35: Track the average resolution time of issues over the last 30 days.**

**You type:**
```
jql: resolved >= -30d AND status = Done
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql="resolved >= -30d AND status = Done")  â† LIVE
   â†’ Returns recently resolved issues with created/resolved dates
   â†’ Calculate: resolved_date - created_date = resolution time per issue
```

**You get back (real-time):** List of resolved issues â€” analyze created vs resolved dates for avg resolution time.

---

**Q36: Generate a cumulative flow diagram for your project's workflow.**

> âš  **Charts â€” visual Jira feature.** Board â†’ Reports â†’ Cumulative Flow.

---

**Q37: Create a report comparing planned vs actual effort for a sprint.**

**You type:**
```
jql: sprint in openSprints()
```

**What happens behind the scenes:**
```
   â†’ calls search_issues() â†’ returns issues with story_points field  â† LIVE
   â†’ Sum story points by status: Done points = actual, total points = planned
```

**You get back (real-time):** Issue list with story points. Sum Done points vs total for planned/actual comparison.

---

**Q38: Generate a report on the open issues of a specific project.**

**You type:**
```
jql: project = TPCE AND status != Done
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql="project = TPCE AND status != Done")  â† LIVE
   â†’ Returns all open issues sorted by priority
```

**You get back (real-time):** All open issues for the project with status, priority, and assignee.

---

**Q39: Create a pie chart showing the distribution of issue priorities.**

> âš  **Charts â€” visual Jira feature.** Use Jira Gadgets or Dashboard.

---

**Q40: Generate an SLA compliance report for critical issues.**

**You type:**
```
jql: priority = Critical AND resolved >= -30d
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql="priority = Critical AND resolved >= -30d")  â† LIVE
   â†’ Returns critical issues with resolution dates for SLA comparison
```

**You get back (real-time):** Critical issues with timestamps â€” compare against SLA targets.

---

### 2.5 Advanced Search and Filters (10 queries)

---

**Q41: Search for unresolved issues assigned to a specific team.**

**You type:**
```
jql: resolution is EMPTY AND project = TPCE
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql="resolution is EMPTY AND project = TPCE")  â† LIVE
```

**You get back (real-time):** All unresolved issues in the project.

---

**Q42: Create a custom filter to show issues by priority.**

**You type:**
```
jql: priority = High AND status != Done
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql="priority = High AND status != Done")  â† LIVE
```

**You get back (real-time):** All high-priority open issues.

---

**Q43: Search for issues within a specific project and release version.**

**You type:**
```
jql: project = TPCE AND fixVersion = "2.1.0"
```

**What happens behind the scenes:**
```
   â†’ calls search_issues()            â† LIVE â€” project + version filter
```

**You get back (real-time):** Issues targeted for the specific release version.

---

**Q44: Use JQL to find issues by custom fields.**

**You type:**
```
jql: "Environment" = "Production"
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql='"Environment" = "Production"')  â† LIVE
   â†’ Custom field search via JQL
```

**You get back (real-time):** Issues where the custom Environment field = Production.

---

**Q45: Create a filter to track issues related to a specific epic.**

**You type:**
```
jql: "Epic Link" = TPCE-100
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql='"Epic Link" = TPCE-100')  â† LIVE
```

**You get back (real-time):** All stories/tasks linked to the TPCE-100 epic.

---

**Q46: Find all issues that are linked to a specific issue.**

**You type:**
```
jql: issuekey in linkedIssues(TPCE-100)
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql="issuekey in linkedIssues(TPCE-100)")  â† LIVE
   â†’ Returns blockers, duplicates, related issues linked to TPCE-100
```

**You get back (real-time):** All linked issues with their link type.

---

**Q47: Use JQL to find issues that have not been updated in the last week.**

**You type:**
```
jql: updated <= -7d AND status != Done
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql="updated <= -7d AND status != Done")  â† LIVE
   â†’ Returns stale issues â€” not touched in 7+ days
```

**You get back (real-time):** Stale issues needing attention.

---

**Q48: Search for all issues assigned to a particular component.**

**You type:**
```
jql: component = "Backend API"
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql='component = "Backend API"')  â† LIVE
```

**You get back (real-time):** All Backend API component issues.

---

**Q49: Create a JQL filter for issues that are waiting for review.**

**You type:**
```
jql: status = "In Review"
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql='status = "In Review"')  â† LIVE
```

**You get back (real-time):** All issues currently in review stage.

---

**Q50: Search for issues based on a specific time period.**

**You type:**
```
jql: created >= -30d
```

**What happens behind the scenes:**
```
   â†’ calls search_issues(jql="created >= -30d")  â† LIVE
   â†’ Returns issues created in the last 30 days
```

**You get back (real-time):** Recently created issues with creation dates.

---

## PART 3: CONFLUENCE (50 Queries â€” skip delete)

> **All Confluence queries are LIVE.** Every search hits the Confluence REST API at
> `https://your-confluence-instance.atlassian.net` in real-time. Results are scoped to your
> accessible spaces and pages.

---

### 3.1 Page Creation and Management (10 queries)

---

**Q1: Create a new page for documenting the current release.**

**You type:**
```
confluence create page in DEV: Release 2.1.0 Notes
```

**What happens behind the scenes:**
```
Router detects: "CREATE" + "PAGE" + "IN" + space key + title
   â†’ Parses: space_key="DEV", title="Release 2.1.0 Notes"
   â†’ calls create_page(space_key="DEV", title="Release 2.1.0 Notes",
                        body="<p>Release documentation for v2.1.0</p>")
      â†’ POST /rest/api/content         â† LIVE Confluence API
        body: { "type": "page",
                "title": "Release 2.1.0 Notes",
                "space": {"key": "DEV"},
                "body": {"storage": {"value": "<p>...</p>",
                                     "representation": "storage"}} }
      â†’ Boss alert email sent (page creation logged)
```

**You get back (real-time data):**
```markdown
âœ… **Page Created!**

| Field     | Value                              |
| :---      | :---                               |
| **Title** | Release 2.1.0 Notes                |
| **Space** | DEV                                |
| **ID**    | 98765                              |
| **URL**   | https://your-confluence-instance.atlassian.net/pages/viewpage.action?pageId=98765 |
```

---

**Q2: Create a knowledge base article for a common issue.**

**You type:**
```
confluence create page in DEVOPS: Troubleshooting - ORA-12541 TNS Connection Error
```

**What happens behind the scenes:**
```
   â†’ calls create_page(space_key="DEVOPS", title="Troubleshooting - ORA-12541...")
      â†’ POST /rest/api/content         â† LIVE Confluence API
      â†’ Boss alert sent
```

**You get back (real-time):** Page created with ID, URL, and clickable link.

---

**Q3: Create a team meeting notes page for a retrospective.**

**You type:**
```
confluence create page in TEAM: Sprint 15 Retrospective Notes
```

**What happens behind the scenes:**
```
   â†’ calls create_page(space_key="TEAM", title="Sprint 15 Retrospective Notes")
      â†’ POST /rest/api/content         â† LIVE
```

**You get back (real-time):** New page with ID and URL.

---

**Q4: Create a page for tracking technical debt in your project.**

**You type:**
```
confluence create page in DEV: Technical Debt Tracker Q2 2026
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE Confluence API
   â†’ Boss alert sent
```

**You get back (real-time):** Page created â€” edit in Confluence UI to add content.

---

**Q5: Create a template for sprint planning in Confluence.**

**You type:**
```
confluence create page in TEAM: Sprint Planning Template
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created. Set as template in Confluence Space Settings.

---

**Q6: Create a new product roadmap page for the upcoming quarter.**

**You type:**
```
confluence create page in PROD: Product Roadmap Q3 2026
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created with link.

---

**Q7: Set up a page to track all project-related metrics and KPIs.**

**You type:**
```
confluence create page in DEV: Project Metrics and KPIs Dashboard
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created. Add Jira gadgets/macros in Confluence editor for live data.

---

**Q8: Create a release notes page for your latest deployment.**

**You type:**
```
confluence create page in DEV: Release Notes v2.1.0 April 2026
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created â€” populate with deployment details.

---

**Q9: Set up a page for documenting API specifications.**

**You type:**
```
confluence create page in DEV: API Specification - Payment Gateway v3
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created with URL.

---

**Q10: Create a page for onboarding new team members.**

**You type:**
```
confluence create page in TEAM: New Developer Onboarding Guide
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created.

---

### 3.2 Collaboration and Comments (10 queries)

---

**Q11: Leave a comment on a specific page about an issue or change.**

> âš  **Commenting â€” use Confluence UI.** Open the page and add comments directly.

---

**Q12: Share a page with your team for collaboration.**

> âš  **Page sharing â€” use Confluence UI.** Page â†’ Restrictions â†’ Share.

---

**Q13: Tag a team member in a comment to review the content.**

> âš  **@mentions â€” use Confluence editor.** Type @ in the editor.

---

**Q14: Edit an existing page to update information or add new sections.**

**You type:**
```
confluence search Setup Guide
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" / general text â†’ search mode
   â†’ calls search_content(query="Setup Guide", content_type="page", limit=15)
      â†’ GET /rest/api/content/search?cql=type="page" AND text~"Setup Guide"  â† LIVE
      â†’ Returns matching pages with ID, title, space, URL
```

**You get back (real-time data):**
```markdown
### Confluence Search: "Setup Guide" â€” 3 results

| Title                          | Space | URL                                     |
| :---                           | :---  | :---                                    |
| ELK Stack Setup Guide          | DEVOPS| https://confluence.../viewpage?pageId=12345 |
| Jenkins Setup Guide            | DEVOPS| https://confluence.../viewpage?pageId=12346 |
| Developer Setup Guide          | DEV   | https://confluence.../viewpage?pageId=12347 |
```
â†’ Click the URL to edit in Confluence.

---

**Q15: Leave a suggestion on how to improve the page content.**

> âš  **Inline comments â€” use Confluence UI.** Select text â†’ Add Comment.

---

**Q16: Create a collaborative task list on a page for your team.**

**You type:**
```
confluence create page in TEAM: Sprint 15 Action Items
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created. Use Confluence `[]` checkbox macro for task lists.

---

**Q17: Ask for feedback on a document related to your project.**

**You type:**
```
confluence search deployment runbook
```

**What happens behind the scenes:**
```
Router detects: "RUNBOOK/PLAYBOOK/SOP" keywords â†’ search mode
   â†’ calls search_content(query="deployment runbook")   â† LIVE CQL search
```

**You get back (real-time):** Matching pages with URLs â€” share the link with your team.

---

**Q18: Add a table of contents to a page for better navigation.**

> âš  **TOC macro â€” use Confluence editor.** Insert â†’ Table of Contents macro.

---

**Q19: Create a Confluence page for retrospectives after each sprint.**

**You type:**
```
confluence create page in TEAM: Sprint 15 Retrospective
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created.

---

**Q20: Track action items from a meeting in a shared Confluence page.**

**You type:**
```
confluence search action items
```

**What happens behind the scenes:**
```
   â†’ calls search_content(query="action items")  â† LIVE CQL search
   â†’ Returns existing action item pages
```

**You get back (real-time):** List of matching pages â€” or create new one with `confluence create page`.

---

### 3.3 Templates and Blueprints (10 queries)

---

**Q21: Use the Scrum Retrospective template to document feedback.**

**You type:**
```
confluence search retrospective
```

**What happens behind the scenes:**
```
   â†’ calls search_content(query="retrospective")  â† LIVE
```

**You get back (real-time):** Existing retrospective pages. Create new using Confluence's built-in blueprint.

---

**Q22: Create a Confluence page using the "Product Requirements" template.**

**You type:**
```
confluence create page in DEV: Product Requirements - Feature X
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Blank page created. Apply PRD template in editor.

---

**Q23: Use the "Project Plan" template for planning your next project phase.**

**You type:**
```
confluence search project plan
```

**What happens behind the scenes:**
```
   â†’ calls search_content(query="project plan")   â† LIVE CQL
```

**You get back (real-time):** Existing project plans or create new page.

---

**Q24: Set up a Confluence page using the "Roadmap" template.**

**You type:**
```
confluence create page in PROD: Q3 Roadmap
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created. Apply Roadmap template.

---

**Q25: Create a "Release Notes" template for standardizing release documentation.**

**You type:**
```
confluence create page in DEV: Release Notes Template
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created. Set as space template in Space Settings.

---

**Q26: Create a "Knowledge Base" page for frequently asked questions.**

**You type:**
```
confluence create page in DEVOPS: FAQ - Common Production Issues
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created.

---

**Q27: Set up a "Task List" template for team deliverables.**

**You type:**
```
confluence create page in TEAM: Team Deliverables Tracker
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created. Add task list macros in editor.

---

**Q28: Create a "User Story" page template to document user stories.**

**You type:**
```
confluence search user story template
```

**What happens behind the scenes:**
```
   â†’ calls search_content(query="user story template")  â† LIVE CQL
```

**You get back (real-time):** Existing templates or create standardized page.

---

**Q29: Create a "Meeting Notes" template for your team's standups.**

**You type:**
```
confluence create page in TEAM: Daily Standup Notes Template
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created.

---

**Q30: Use the "Incident Report" template to document a critical issue.**

**You type:**
```
confluence create page in DEVOPS: Incident Report - P1 Database Outage April 2026
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created. Use Incident Report blueprint for structured format.

---

### 3.4 Linking and Embedding (10 queries)

---

**Q31: Link Confluence pages related to a specific Jira issue.**

**You type (two-step):**
```
confluence search deployment guide
```
Then:
```
TPCE-456
```

**What happens behind the scenes:**
```
Step 1: search_content("deployment guide")   â† LIVE Confluence API
   â†’ Returns page with URL
Step 2: get_issue("TPCE-456")               â† LIVE Jira API
   â†’ Returns issue details
Now you have both URLs to link in Confluence editor.
```

**You get back:** Page URL + issue details. Link them using Jira Issue macro in Confluence.

---

**Q32: Embed Jira issues in your Confluence page for real-time tracking.**

> âš  **Jira macro â€” use Confluence editor.** Insert â†’ Jira Issues macro â†’ enter JQL.

---

**Q33: Link a Confluence page to a specific Epic or Story in Jira.**

> âš  **Jira macro â€” use Confluence editor.** Insert â†’ Jira Issue â†’ enter issue key.

---

**Q34: Embed an interactive roadmap from Jira to a Confluence page.**

> âš  **Advanced Roadmaps macro â€” use Confluence editor.**

---

**Q35: Link a specific Confluence page to your product's documentation portal.**

**You type:**
```
confluence search API documentation
```

**What happens behind the scenes:**
```
   â†’ calls search_content(query="API documentation")   â† LIVE CQL
   â†’ Returns page URL for linking from any portal
```

**You get back (real-time):** Matching pages with URLs â€” copy URL to link from external portal.

---

**Q36: Embed a table or chart from Jira into a Confluence page.**

> âš  **Jira Chart macro â€” use Confluence editor.** Insert â†’ Jira Chart macro.

---

**Q37: Create a hyperlink to another Confluence page for related content.**

**You type:**
```
confluence search setup guide
```

**What happens behind the scenes:**
```
   â†’ calls search_content(query="setup guide")   â† LIVE
   â†’ Returns page with ID and URL
```

**You get back (real-time):** Page URL to paste as hyperlink.

---

**Q38: Link to external resources, such as GitHub or StackOverflow.**

> âš  **External links â€” paste URL directly in Confluence editor.**

---

**Q39: Embed a Google Doc or spreadsheet into your Confluence page.**

> âš  **Embed â€” use Google Docs macro or iframe in Confluence editor.**

---

**Q40: Create a cross-reference link to an older version of a page.**

**You type:**
```
confluence show page 12345
```

**What happens behind the scenes:**
```
Router detects: "PAGE" + ID number â†’ page lookup
   â†’ calls get_page(page_id="12345")
      â†’ GET /rest/api/content/12345?expand=body.storage,space,version  â† LIVE
      â†’ Returns page content + version number + URL
```

**You get back (real-time data):**
```markdown
### ðŸ“„ Confluence Page

| Field       | Value                              |
| :---        | :---                               |
| **Title**   | ELK Stack Setup Guide              |
| **Space**   | DEVOPS                             |
| **Version** | 14                                 |
| **URL**     | https://confluence.../viewpage?pageId=12345 |

**Content Preview:**
This guide covers the installation and configuration of Elasticsearch,
Logstash, and Kibana on RHEL 9 servers...
```
â†’ Page history available in Confluence UI â†’ Page History tab.

---

### 3.5 Reporting and Documentation (10 queries)

---

**Q41: Create a report summarizing your project's current status.**

**You type:**
```
confluence create page in DEV: Project Status Report April 2026
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created. Add Jira Status macros for live project data.

---

**Q42: Generate a report on the number of unresolved tasks from Confluence.**

**You type:**
```
confluence search unresolved tasks
```

**What happens behind the scenes:**
```
   â†’ calls search_content(query="unresolved tasks")   â† LIVE CQL
```

**You get back (real-time):** Pages tracking task lists. For actual issue counts, switch to Jira:
```
jql: status != Done AND project = TPCE
```

---

**Q43: Document the deployment pipeline and add it to the Confluence page.**

**You type:**
```
confluence create page in DEVOPS: CI/CD Deployment Pipeline Documentation
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created â€” add pipeline diagrams and Jenkins integration details.

---

**Q44: Create a page summarizing customer-facing documentation for product updates.**

**You type:**
```
confluence create page in PROD: Customer Release Summary v2.1.0
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created.

---

**Q45: Generate a status page with the current health of your production environment.**

**You type (two-step):**
```
dashboard
```
Then:
```
confluence create page in DEVOPS: Production Health Report April 12 2026
```

**What happens behind the scenes:**
```
Step 1: dashboard() â†’ LIVE ELK data (services + uptime + errors)
Step 2: create_page() â†’ LIVE Confluence API
â†’ Use dashboard data to populate the page content
```

**You get back:** Real-time dashboard data + new Confluence page to document findings.

---

**Q46: Create a change log for the project's milestones in Confluence.**

**You type:**
```
confluence create page in DEV: Project Changelog 2026
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created â€” maintain as a running changelog.

---

**Q47: Summarize key findings from a sprint retrospective.**

**You type:**
```
confluence search sprint retrospective
```

**What happens behind the scenes:**
```
   â†’ calls search_content(query="sprint retrospective")   â† LIVE CQL
```

**You get back (real-time):** Existing retrospective pages â€” add findings there or create new page.

---

**Q48: Track all project milestones on a dedicated page for executive visibility.**

**You type:**
```
confluence create page in PROD: Project Milestones Tracker - Executive View
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created. Add Jira Roadmap macros.

---

**Q49: Create a page with troubleshooting guides for common system errors.**

**You type:**
```
confluence create page in DEVOPS: Troubleshooting Guide - Common ELK Errors
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created â€” populate with ORA errors, timeouts, connection issues.

---

**Q50: Generate a report page documenting testing and QA results for the sprint.**

**You type:**
```
confluence create page in TEAM: QA Report Sprint 15
```

**What happens behind the scenes:**
```
   â†’ calls create_page()               â† LIVE
```

**You get back (real-time):** Page created â€” add test results, bug counts, coverage metrics.

---
---

## Quick Reference: ChatOps Commands

> Every command below triggers a **LIVE API call** â€” no cached or static data.

### ELK â€” Elasticsearch / APM / Logs

| What You Want                | You Type                              | Live API Call                    |
| :---                         | :---                                  | :---                             |
| Full dashboard               | `dashboard`                           | apm_overview + uptime + errors   |
| All services overview        | `show all services`                   | ES|QL on traces-apm-*            |
| Service deep-dive            | `detail for WebApiService`                | ES|QL service_detail()           |
| All errors (last 1h)         | `errors`                              | ES bool query on log indices     |
| Errors for a service         | `errors for CronSync`               | ES query + service filter        |
| Errors with time range       | `errors last 6h`                      | ES query (6h window)             |
| Slow services                | `slow services`                       | ES|QL + P95 > 100ms filter       |
| Throughput / RPM             | `throughput`                          | ES|QL throughput calc             |
| Log search                   | `search for "connection refused"`     | ES multi_match on 5 indices      |
| Log search + service         | `search for ERROR in WebApiService`       | ES multi_match + service filter  |
| Log search + time            | `search for timeout last 6h`          | ES multi_match (6h range)        |
| Transaction trace            | `RRN 609109325414`                    | ES match_phrase on txn indices   |
| Event search                 | `search events for CronSync`        | ES structured event parsing      |
| Host metrics                 | `host metrics`                        | ES|QL on metrics-system.*        |
| CPU usage                    | `CPU usage`                           | ES|QL AVG(cpu.total.norm.pct)    |
| Uptime monitors              | `uptime`                              | ES|QL on heartbeat-*             |
| Cluster health               | `cluster health`                      | es.cluster.health() + stats()    |
| Cluster nodes                | `cluster nodes`                       | es.cat.nodes()                   |
| Cluster settings             | `cluster settings`                    | es.cluster.get_settings()        |
| Shard info                   | `shard allocation`                    | es.cat.shards()                  |
| All indices                  | `list indices`                        | es.cat.indices()                 |
| Filter indices               | `show indices filebeat`               | es.cat.indices(index=*filebeat*) |
| Security alerts              | `security alerts`                     | ES query on .alerts-security.*   |
| Security + severity          | `security alerts high`                | ES query + severity filter       |
| RabbitMQ overview            | `rabbitmq overview`                   | ES aggs on metricbeat-*          |
| RabbitMQ queues              | `rabbitmq queues`                     | ES aggs + queue metrics          |
| RabbitMQ connections         | `rabbitmq connections`                | ES aggs + connection metrics     |
| RabbitMQ node health         | `rabbitmq node health`               | ES aggs + node metrics           |
| Custom ES|QL                 | `FROM traces-apm-* | STATS ...`      | es.esql.query() direct           |
| Custom DSL                   | `dsl query on index: {...}`           | es.search() direct               |
| Deep AI analysis             | Add `analyze` to any query            | LLM analysis on top of data      |

### Jenkins

| What You Want                | You Type                              | Live API Call                    |
| :---                         | :---                                  | :---                             |
| Jenkins dashboard            | `jenkins: dashboard`                  | /api/json + /queue + /computer   |
| List all jobs                | `jenkins: list jobs`                  | /api/json â†’ jobs[]               |
| Job details                  | `jenkins: info deploy-pipeline`       | /job/{name}/api/json             |
| Build history                | `jenkins: builds deploy-pipeline`     | /job/{name}/api/json?tree=builds |
| Failed builds                | `jenkins: failed builds`              | All jobs â†’ filter FAILURE        |
| Console output               | `jenkins: console deploy-pipeline`    | /job/{name}/lastBuild/consoleText|
| Trigger build                | `jenkins: build deploy-pipeline`      | POST /job/{name}/build           |
| Build nodes                  | `jenkins: nodes`                      | /computer/api/json               |
| Build queue                  | `jenkins: queue`                      | /queue/api/json                  |
| Plugins                      | `jenkins: list plugins`               | /pluginManager/api/json          |
| Analyze failure              | `jenkins: why failed deploy-pipeline` | Console + LLM analysis           |

### Jira

| What You Want                | You Type                              | Live API Call                    |
| :---                         | :---                                  | :---                             |
| View specific ticket         | `TPCE-456`                            | GET /rest/api/2/issue/TPCE-456   |
| My open tickets              | `my tickets`                          | POST /rest/api/2/search (JQL)    |
| My closed tickets            | `my closed tickets`                   | POST /search (status=Done JQL)   |
| JQL search                   | `jql: status = "In Progress"`         | POST /rest/api/2/search          |
| Sprint issues                | `jql: sprint in openSprints()`        | POST /search (sprint JQL)        |
| Overdue issues               | `jql: due < now() AND status != Done` | POST /search (date JQL)          |
| Create bug                   | `create bug in TPCE: description`     | POST /rest/api/2/issue           |
| Create task                  | `create task in TPCE: description`    | POST /rest/api/2/issue           |
| List projects                | `list projects`                       | GET /rest/api/2/project          |
| List boards                  | `show boards`                         | GET /rest/agile/1.0/board        |
| Active sprint                | `active sprint`                       | GET /rest/agile/1.0/board/{id}/sprint |

### Confluence

| What You Want                | You Type                              | Live API Call                    |
| :---                         | :---                                  | :---                             |
| Search pages                 | `confluence search deployment`        | GET /search?cql=text~"deployment"|
| Search runbooks              | `confluence search runbook`           | CQL: type=page AND text~"..."    |
| My pages                     | `my pages`                            | CQL: creator=currentUser()       |
| Recent pages                 | `recent pages`                        | GET /content?orderby=lastmodified|
| View page by ID              | `confluence show page 12345`          | GET /rest/api/content/12345      |
| View page by title           | `open Setup Guide`                    | CQL: title="Setup Guide"        |
| List spaces                  | `list spaces`                         | GET /rest/api/space              |
| Pages in a space             | `pages in DEVOPS`                     | GET /space/DEVOPS/content/page   |
| Create page                  | `confluence create page in DEV: Title`| POST /rest/api/content           |
| My permissions               | `my permissions`                      | GET /user/current + /space       |

---

## Architecture Summary

```
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚                         YOU (LibreChat)                             â”‚
â”‚                    Type natural language query                      â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                           â”‚
                    â”Œâ”€â”€â”€â”€â”€â”€â–¼â”€â”€â”€â”€â”€â”€â”
                    â”‚  MCP Server  â”‚ Port 60000 (SSE)
                    â”‚  OR          â”‚
                    â”‚  Flask API   â”‚ Port 5000 (REST)
                    â””â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”˜
                           â”‚
              â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â–¼â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
              â”‚     Module Detection         â”‚
              â”‚  (keyword scoring engine)    â”‚
              â”‚                              â”‚
              â”‚  elastic â†’ ELK/APM/RabbitMQ  â”‚
              â”‚  jenkins â†’ Jenkins CI/CD     â”‚
              â”‚  jira    â†’ Jira (REST v2)    â”‚
              â”‚  confluence â†’ Confluence     â”‚
              â””â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”˜
                      â”‚    â”‚    â”‚    â”‚
         â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â–¼â” â”Œâ–¼â”€â”€â”€â”€â–¼â” â”Œâ–¼â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
         â”‚ ELK Router   â”‚ â”‚Jenkinsâ”‚ â”‚ Jira Router â”‚
         â”‚              â”‚ â”‚Router â”‚ â”‚             â”‚
         â”‚ Pattern matchâ”‚ â”‚      â”‚ â”‚ JQL/keyword â”‚
         â”‚ â†’ 20+ routes â”‚ â”‚25 rt â”‚ â”‚ â†’ 11 routes â”‚
         â””â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”˜ â””â”€â”€â”¬â”€â”€â”€â”˜ â””â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”˜
                â”‚            â”‚             â”‚
   â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â–¼â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â” â”‚    â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â–¼â”€â”€â”€â”€â”€â”€â”€â”€â”
   â”‚  elk_fetch.py (13 fn) â”‚ â”‚    â”‚ jira_fetch (15) â”‚
   â”‚  apm_fetch.py (8 fn)  â”‚ â”‚    â”‚ conf_fetch (13) â”‚
   â”‚  rabbitmq_fetch (5 fn)â”‚ â”‚    â””â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”˜
   â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜ â”‚             â”‚
                â”‚            â”‚             â”‚
        â”Œâ”€â”€â”€â”€â”€â”€â”€â–¼â”€â”€â”€â”€â”  â”Œâ”€â”€â”€â–¼â”€â”€â”€â”€â”€â”€â”  â”Œâ”€â”€â”€â–¼â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
        â”‚ ES 9.x API â”‚  â”‚ Jenkins  â”‚  â”‚ Jira/Confluence   â”‚
        â”‚ ES|QL      â”‚  â”‚ REST API â”‚  â”‚ REST API v2       â”‚
        â”‚ your-elk-hostâ”‚  â”‚ :8080   â”‚  â”‚ your-companyâ”‚
        â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜  â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜  â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                â”‚
        â”Œâ”€â”€â”€â”€â”€â”€â”€â–¼â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
        â”‚  Root Cause Analysis Engine â”‚
        â”‚  (auto-runs on EVERY result)â”‚
        â”‚  â€¢ Threshold checks        â”‚
        â”‚  â€¢ Pattern detection       â”‚
        â”‚  â€¢ Severity scoring        â”‚
        â”‚  â€¢ Fix recommendations     â”‚
        â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
```

**Key principle:** Every answer is LIVE. No caching, no stale data.
Type a query â†’ API fires â†’ real-time response in < 3 seconds.
