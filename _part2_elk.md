
---

### 1.2 Indices Management (10 queries — skip delete)

---

**Q11: List all available indices in your Elasticsearch setup.**

**You type:**
```
list indices
```

**What happens behind the scenes:**
```
Router detects: "LIST/SHOW" + "INDEX/INDICES"
   → calls index_list(filter="")
      → es.cat.indices(index="*", h="index,docs.count,store.size,health",
           s="docs.count:desc")        ← LIVE cat API
      → Filters out system indices (. prefix)
      → Caps at 60 results, sorted by doc count DESC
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
   → calls index_list(filter="transactions_sync")
      → es.cat.indices(index="*transactions_sync*", ...)  ← LIVE wildcard filter
      → Only returns matching indices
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
Router detects: starts with "FROM " → ES|QL passthrough
   → calls esql_query(query="FROM filebeat-* | LIMIT 0")
      → es.esql.query()               ← LIVE ES|QL execution
      → LIMIT 0 returns column metadata only (field names + types)
      → Boss alert logged (raw query access)
```

**You get back (real-time):** Column listing showing all field names and types — equivalent to index mapping. For cluster-wide settings use `cluster settings`.

---

**Q14: Get the mapping of a specific index.**

**You type:**
```
FROM traces-apm-* | LIMIT 1
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix → ES|QL passthrough
   → calls esql_query()
      → es.esql.query()               ← LIVE ES|QL
      → Returns 1 sample document with ALL fields
      → _esql_to_dicts() converts columnar response to readable dict
```

**You get back (real-time):** One live document showing every field: `@timestamp`, `service.name`, `transaction.name`, `transaction.duration.us`, `processor.event`, etc. — this IS the mapping.

---

**Q15: Create a new index with specified settings and mappings.**

> ⚠ **Write operation — blocked by ChatOps safety policy.** Use Kibana Dev Tools:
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
   → calls index_list()
      → es.cat.indices()              ← LIVE cat API
      → Each row: index name, docs.count (LIVE), store.size (LIVE), health
```

**You get back (real-time):** Every index with live doc count and size. If 50,000 new logs arrived since your last query 10 minutes ago, the count reflects that.

---

**Q17: Refresh an index to make recent changes available.**

> ⚠ **Write operation.** Use Kibana Dev Tools: `POST /index-name/_refresh`
> ES auto-refreshes every 1s by default — manual refresh rarely needed.

---

**Q18: List all index aliases in your cluster.**

**You type:**
```
FROM .kibana METADATA _index | STATS count = COUNT(*) BY _index | LIMIT 20
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix → ES|QL passthrough
   → calls esql_query()               ← LIVE ES|QL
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
   → calls shard_allocation()
      → es.cat.shards()               ← LIVE API
      → Per-index shard breakdown: primary/replica, node, size, state
      → Unassigned shards flagged with reason codes
```

**You get back (real-time):** Per-shard details for every index — which node holds it, size, doc count, and state (STARTED/UNASSIGNED/RELOCATING/INITIALIZING).

---

**Q20: _(Delete index — skipped per request)_**

---

### 1.3 APM — Application Performance Monitoring (10 queries)

---

**Q21: Fetch all APM transactions across services.**

**You type:**
```
show all services
```

**What happens behind the scenes:**
```
Router detects: "SERVICE/APM/OVERVIEW" keywords
   → calls apm_overview(time_range="1h")
      → ES|QL on traces-apm-*:        ← LIVE query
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
      → Root Cause Engine auto-analyzes
      → format_as_markdown() renders
```

**You get back (real-time data):**
```markdown
### 📊 APM Overview (last 1h) — 7 services

| Service                  | Type      | Avg     | P95      | Requests | Error% | RPM |
| :---                     | :---      | ---:    | ---:     | ---:     | ---:   | ---:|
| `CronSync`             | scheduled | 1402ms  | 4210ms   | 1,673    | 0.12%  | 27  |
| `WebPortal`                | request   | 50ms    | 125ms    | 605      | 0.0%   | 10  |
| `CronService`              | scheduled | 1946ms  | 4521ms   | 602      | 0.17%  | 10  |
| `WebApiService`              | request   | 124ms   | 129ms    | 116      | 0.0%   | 1   |
| `PartnerAPIs`               | request   | 2.7ms   | 3.3ms    | 10       | 0.0%   | 0   |
| `portal-backend`         | request   | 22ms    | 28ms     | 8        | 0.0%   | 0   |
| `ServiceB`  | messaging | 60ms    | 61ms     | 4        | 0.0%   | 0   |

🧠 **Auto-Analysis:** CronService P95 at 4.5s — batch job bottleneck.
All error rates < 1% — services healthy.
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
   → calls error_analysis(time_range="1h", service_name="WebApiService")
      → ES bool query on logs-*,filebeat-*,transactions_sync-*:   ← LIVE
        must: [range @timestamp > now-1h, term service.name.keyword="WebApiService"]
        should: [match log.level "error", match log.level "fatal"]
      → Aggregates by error.exception.type + error.exception.message
      → Root Cause Engine assesses severity
```

**You get back (real-time):** Error table for that service ONLY — count per error type, message, and auto-generated root cause + fix suggestions. If zero errors, shows "✅ No errors found."

---

**Q23: Retrieve transaction performance data for an APM service.**

**You type:**
```
detail for CronSync
```

**What happens behind the scenes:**
```
Router detects: service name "CronSync" + detail context
   → calls service_detail(service_name="CronSync", time_range="1h")
      → ES|QL on traces-apm-*:        ← LIVE query
        | WHERE service.name == "CronSync"
        | STATS count, avg_ms, p50_ms, p95_ms, p99_ms, errors
          BY transaction.name
        | EVAL error_rate_pct = ROUND(errors*100.0/count, 2)
        | SORT p95_ms DESC | LIMIT 30
```

**You get back (real-time data):**
```markdown
### 🔍 Service: `CronSync` (last 1h)

| Transaction  | Count | Avg    | P50   | P95    | P99    | Error% |
| :---         | ---:  | ---:   | ---:  | ---:   | ---:   | ---:   |
| `CronSync` | 1,673 | 1402ms | 856ms | 4210ms | 8500ms | 0.12%  |

🧠 **Auto-Analysis:** P50-to-P95 gap is 5x — bimodal latency pattern.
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
   → calls apm_overview(time_range="1h")
      → Same ES|QL as Q21 — single query returns BOTH latency + error_rate
```

**You get back (real-time):** Combined table with latency (avg + P95), request count, error rate, AND RPM per service — all from one live query.

---

**Q25: List spans for a specific APM transaction.**

**You type:**
```
FROM traces-apm-* | WHERE service.name == "CronSync" AND processor.event == "span" | STATS count = COUNT(*) BY span.type, span.subtype | SORT count DESC | LIMIT 20
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix → ES|QL passthrough
   → calls esql_query()               ← LIVE ES|QL direct execution
   → Returns span type breakdown
   → Boss alert sent (raw query access)
```

**You get back (real-time data):**
```markdown
| span.type | span.subtype | count |
| :---      | :---         | ---:  |
| db        | mysql        | 4,521 |
| http      | external     | 1,234 |
| app       | internal     | 856   |
```
→ 4,521 MySQL calls per hour explains the high latency.

---

**Q26: Get the average response time of transactions for a service.**

**You type:**
```
detail for WebApiService
```

**What happens behind the scenes:**
```
Router detects: service name "WebApiService" → service_detail()
   → ES|QL computes avg_ms, p50, p95, p99 PER transaction.name   ← LIVE
   → Each endpoint gets its own latency breakdown
```

**You get back (real-time data):**
```markdown
### 🔍 Service: `WebApiService` (last 1h)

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
   → calls error_analysis(time_range="6h", service_name="")
      → ES bool query across logs-*,filebeat-*,transactions_sync-*   ← LIVE
      → Range: @timestamp > now-6h
      → Aggregates: by error type, by service, by message
      → Root Cause Engine: severity + fix recommendations
```

**You get back (real-time data):**
```markdown
### ❌ Error Analysis (last 6h, all services) — 523 errors

| Count  | Service                  | Error Type                  | Message            |
| ---:   | :---                     | :---                        | :---               |
| 🔴 498 | `WebPortal`               | `java.lang.Exception`       | DB not Connected   |
| 🟡 12  | `CronSync`            | `StackOverflowError`        | null               |
| 🟡 8   | `ServiceB` | `JsonParseException`        | Unrecognized token |
| 🟡 5   | `CronService`             | `StackOverflowError`        | null               |

🧠 **Root Cause Analysis:** 🔴 CRITICAL — 95% errors = DB connectivity.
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
   → calls slow_services(time_range="1h", threshold_ms=100)
      → Runs apm_overview() ES|QL     ← LIVE query
      → Client-side filter: p95_latency_ms > 100
      → Sorts by P95 DESC (slowest first)
      → Also lists fast services for comparison
```

**You get back (real-time data):**
```markdown
### 🐢 Slow Services (last 1h, P95 > 100ms) — 3 of 7

| ⚠ Service        | Type      | Avg      | P95       | Requests | Error% |
| :---              | :---      | ---:     | ---:      | ---:     | ---:   |
| 🔴 `CronService`   | scheduled | 1946ms   | **4521ms**| 602      | 0.17%  |
| 🔴 `CronSync`  | scheduled | 1402ms   | **4210ms**| 1,673    | 0.12%  |
| 🟡 `WebApiService`   | request   | 124ms    | **129ms** | 116      | 0.0%   |

✅ **Fast:** PartnerAPIs (3ms), portal-backend (28ms), WebPortal (125ms), ServiceB (61ms)
```

---

**Q29: Get detailed APM service data for a specific user session.**

**You type:**
```
search for trace_id_abc123
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" → log search mode
   → calls log_search(query_text="trace_id_abc123", time_range="1h")
      → ES multi_match on message, trace.id, error.message  ← LIVE
      → Returns all log entries across ALL services matching that trace
      → Shows complete request journey through microservices
```

**You get back (real-time):** Full trace across services — each log entry with `@timestamp`, `service.name`, `log.level`, `message`, showing the request path from entry to DB to response.

---

**Q30: Retrieve the performance of APM transactions in a specific time range.**

**You type:**
```
show all services last 6h
```

**What happens behind the scenes:**
```
Router detects: "SERVICE" + time extraction "6h"
   → calls apm_overview(time_range="6h")
      → ES|QL: WHERE @timestamp > NOW() - 6 hours   ← LIVE (6h window)
      → Same aggregation: avg, p95, count, error_rate, RPM
```

**You get back (real-time):** Same APM table but with 6h window — higher request counts, more statistically significant percentiles.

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
Router detects: "SEARCH" + "FOR" → log search mode
   → calls log_search(query_text="wl-esbtest02", time_range="1h")
      → ES bool query on logs-*,filebeat-*,apm-*,transactions_sync-*:  ← LIVE
        must: multi_match(query="wl-esbtest02",
              fields=["message","error.message","log.original","host.name"])
        range: @timestamp > now-1h
      → Returns up to 50 matching entries
      → Root Cause Engine analyzes patterns
```

**You get back (real-time data):**
```markdown
### 🔍 Log Search: "wl-esbtest02" (last 1h) — 245 matches (showing 50)

| Timestamp           | Level | Service      | Message                          |
| :---                | :---  | :---         | :---                             |
| 2026-04-12T10:34:12 | ERROR | `WebPortal`   | DB not Connected                 |
| 2026-04-12T10:33:58 | INFO  | `CronSync`| Processing batch 1234            |
| 2026-04-12T10:33:45 | WARN  | `WebApiService` | Connection pool running low      |
| ...                 | ...   | ...          | ...                              |

🧠 **Auto-Analysis:** 45 ERROR-level entries detected in 245 results.
Dominant error: "DB not Connected" — check Oracle DB connectivity to this host.
```

---

**Q32: Search for logs containing a specific message.**

**You type:**
```
search for "connection refused"
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" → log search
   → calls log_search(query_text="connection refused", time_range="1h")
      → ES multi_match across message fields     ← LIVE query
      → match_phrase for exact "connection refused"
      → Returns logs from ALL services containing this phrase
```

**You get back (real-time):** Every log entry mentioning "connection refused" — timestamp, service, level, full message. Root Cause Engine flags if count is abnormal.

---

**Q33: Get logs with a certain severity level (e.g., errors).**

**You type:**
```
search for ERROR level logs
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "ERROR" + "LEVEL/LOG"
   → calls log_search(query_text="*", log_level="ERROR", time_range="1h")
      → ES bool query:                ← LIVE
        must: range @timestamp > now-1h
        filter: term log.level.keyword = "ERROR"
      → Returns only ERROR log entries across all services
```

**You get back (real-time):** All ERROR-level logs from last hour — sorted by timestamp DESC. Shows which services are producing errors and how frequently.

---

**Q34: Retrieve logs from a specific time range.**

**You type:**
```
search for timeout last 6h
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" + time extraction "6h"
   → calls log_search(query_text="timeout", time_range="6h")
      → ES multi_match: query="timeout", range: @timestamp > now-6h   ← LIVE
      → Searches across 5 index patterns simultaneously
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
   → calls log_search(query_text="ERROR", service_name="WebApiService", time_range="1h")
      → ES bool query:                ← LIVE
        must: multi_match "ERROR" + range @timestamp
        filter: term service.name.keyword = "WebApiService"
      → ONLY returns logs from WebApiService service
```

**You get back (real-time):** Filtered log entries from WebApiService only — no noise from other services.

---

**Q36: Search logs by application name.**

**You type:**
```
search events for CronSync
```

**What happens behind the scenes:**
```
Router detects: "EVENT" keyword → event search mode (different from log search)
   → calls event_search(query_text="CronSync", time_range="1h")
      → ES query on transactions_sync-*,filebeat-*:   ← LIVE
        match_phrase: message contains "CronSync"
      → Parses structured transaction fields from message:
        APPLICATION, EVENT, DESTINATION, RRN, TID, MID,
        DB_RESPONSE, API_RESPONSE, TIME_TAKEN_MS, CORRELATION_ID
      → Marks status: OK (green) or ERROR (red) based on log.level
```

**You get back (real-time data):**
```markdown
### 📋 Transaction Events (last 1h) — 156 total | 🔴 3 errors

| Time     | Status | Application  | Event                       | Dest | RRN       | Time(ms) |
| :---     | :---   | :---         | :---                        | :--- | :---      | ---:     |
| 10:30:12 | 🟢 OK  | `CronSync` | DATA_SENT_TO_DESTINATION_DB | BFL  | 609109... | 150      |
| 10:29:45 | 🟢 OK  | `CronSync` | RESPONSE_RECEIVED_FROM_DB   | BFL  | 609109... | 85       |
| 10:28:33 | 🔴 ERR | `CronSync` | EXCEPTION_OCCURED           | —    | —         | 0        |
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
   → calls error_analysis(time_range="1h", service_name="")
      → ES bool query:                ← LIVE
        must: range @timestamp > now-1h
        should: match log.level [error, ERROR, fatal, FATAL] (boosted)
      → Aggregates: COUNT by error type + message + service
      → Root Cause Engine: severity scoring + fix recommendations
```

**You get back (real-time data):**
```markdown
### ❌ Error Analysis (last 1h) — 246 errors across 4 services

| Count  | Service                  | Error Type              | Message            |
| ---:   | :---                     | :---                    | :---               |
| 🔴 238 | `WebPortal`               | `java.lang.Exception`   | DB not Connected   |
| 🟡 3   | `CronSync`            | `StackOverflowError`    | null               |
| 🟡 2   | `ServiceB` | `JsonParseException`    | Unrecognized token |
| 🟡 1   | `CronService`             | `StackOverflowError`    | null               |

🧠 **Root Cause Analysis:**
Severity: 🔴 CRITICAL
- 97% errors = DB connectivity → Oracle listener unreachable
- 4 services affected simultaneously → shared dependency failure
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
   → calls service_detail(service_name="WebApiService", time_range="1h")
      → ES|QL on traces-apm-*:        ← LIVE
      → Computes avg_ms, p50, p95, p99 per transaction.name endpoint
```

**You get back (real-time):** Per-endpoint latency breakdown — avg response time for each API path (`POST /api/transaction`: 180ms avg, `GET /api/status`: 12ms avg, etc.).

---

**Q39: Search logs for events containing certain keywords.**

**You type:**
```
search for ORA-12541
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" → log search
   → calls log_search(query_text="ORA-12541", time_range="1h")
      → ES multi_match on message,error.message,log.original  ← LIVE
      → Returns all Oracle TNS error entries
```

**You get back (real-time):** Every log line containing `ORA-12541` — with timestamp, service, host, and full error context. Root Cause Engine identifies it as Oracle TNS Listener not available.

---

**Q40: Retrieve logs grouped by severity levels.**

**You type:**
```
FROM filebeat-* | WHERE @timestamp > NOW() - 1 hour | STATS count = COUNT(*) BY log.level | SORT count DESC
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix → ES|QL passthrough
   → calls esql_query()               ← LIVE ES|QL direct execution
   → Aggregates log count by level across all filebeat logs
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
   → calls host_metrics(time_range="1h")
      → ES|QL on metrics-system.*,metricbeat-*:   ← LIVE query
        FROM metrics-system.*,metricbeat-*
        | WHERE @timestamp > NOW() - 1 hour
        | STATS cpu_pct = AVG(system.cpu.total.norm.pct) * 100,
                mem_pct = AVG(system.memory.used.pct) * 100,
                mem_used_gb = AVG(system.memory.used.bytes) / 1073741824,
                disk_pct = AVG(system.filesystem.used.pct) * 100
          BY host.name
        | SORT cpu_pct DESC
      → Root Cause Engine: flags if CPU>85%, mem>90%, disk>85%
```

**You get back (real-time data):**
```markdown
### 🖥️ Host Metrics (last 1h) — 1 host

| Host                                       | CPU%   | Memory% | Mem Used | Disk% |
| :---                                       | ---:   | ---:    | ---:     | ---:  |
| `wl-esbtest02-rhel8.ventureinfotek.com`    | 20.19% | 25.61%  | 24.18 GB | 28.93%|

🧠 **Auto-Analysis:** All metrics in safe range.
CPU: 20% ✅ | Memory: 25% ✅ | Disk: 29% ✅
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
   → calls host_metrics(time_range="1h")
      → Same ES|QL as Q41            ← LIVE — memory% and mem_used_gb columns
   → Also calls cluster_nodes() for JVM heap memory
      → es.cat.nodes() → heap.percent column (JVM heap != system RAM)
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
   → calls host_metrics(time_range="1h")   ← LIVE (Metricbeat disk%)
   → Also calls cluster_nodes()            ← LIVE (ES disk_used_percent)
   → Root Cause Engine: alerts if disk > 85%
```

**You get back (real-time):** Host-level disk% from Metricbeat PLUS node-level disk from ES cat nodes. If disk > 85%, you get: "🔴 CRITICAL: disk at 92% — cluster may go read-only!"

---

**Q44: Get the network usage statistics for each node.**

**You type:**
```
cluster nodes
```

**What happens behind the scenes:**
```
Router detects: "NODE/CLUSTER" keywords
   → calls cluster_nodes()
      → es.cat.nodes()                ← LIVE API
      → Returns load_1m, load_5m, load_15m per node (reflects network + I/O)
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
Router detects: "FROM " prefix → ES|QL passthrough
   → calls esql_query()               ← LIVE ES|QL
   → COUNT(*) = total docs in last hour, divided by 60 = docs/minute
```

**You get back (real-time data):**
```markdown
| doc_count  | docs_per_min |
| ---:       | ---:         |
| 11,389,821 | 189,830      |
```
→ ~190K docs per minute indexing rate.

---

**Q46: Find out how much time each query took across various nodes.**

**You type:**
```
slow services
```

**What happens behind the scenes:**
```
Router detects: "SLOW" + "SERVICE/QUERY"
   → calls slow_services(time_range="1h", threshold_ms=100)
      → ES|QL apm_overview() query    ← LIVE
      → Filters: p95 > 100ms, sorts by P95 DESC
```

**You get back (real-time):** Services ranked by P95 latency — the slowest queries/requests are at the top.

---

**Q47: Check for any performance bottlenecks in Elasticsearch nodes.**

**You type:**
```
dashboard
```

**What happens behind the scenes:**
```
Router detects: "DASHBOARD/HEALTH CHECK/EVERYTHING/ANY PROBLEM"
   → calls dashboard(time_range="1h")
      → Runs 3 queries IN PARALLEL:   ← ALL LIVE
        1. apm_overview()    → service latency + errors
        2. uptime_status()   → monitor up/down
        3. error_analysis()  → top errors
      → Combines into single dashboard view
      → Root Cause Engine analyzes everything together
```

**You get back (real-time data):**
```markdown
### 📊 DevOps Dashboard (last 1h)

#### 🔧 Services (7 total)
| Service     | Avg     | P95      | Requests | Error% |
| :---        | ---:    | ---:     | ---:     | ---:   |
| CronSync  | 1402ms  | 4210ms   | 1,673    | 0.12%  |
| WebPortal     | 50ms    | 125ms    | 605      | 0.0%   |
| ...         | ...     | ...      | ...      | ...    |

#### 📡 Uptime Monitors
| Monitor     | Status | Availability | Avg Response |
| :---        | :---   | ---:         | ---:         |
| ESB-Web     | 🟢 UP  | 100%         | 45ms         |
| Portal      | 🟢 UP  | 99.8%        | 120ms        |

#### ❌ Top Errors
| Count | Service | Message          |
| ---:  | :---    | :---             |
| 238   | WebPortal | DB not Connected |

🧠 **Overall Assessment:** 🟡 WARNING — DB errors dominating WebPortal.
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
   → calls cluster_nodes()
      → es.cat.nodes(h="...heap.percent...")  ← LIVE API
      → heap_percent = JVM heap usage (GC pressure indicator)
      → >75% = warn, >85% = critical GC pressure
```

**You get back (real-time):** Node table — heap% column is your JVM/GC indicator. heap at 45% = healthy. Above 80% = frequent GC pauses possible.

---

**Q49: Get node-level health metrics for performance monitoring.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
Router detects: "HOST" + "METRIC/HEALTH"
   → calls host_metrics(time_range="1h")
      → ES|QL on metrics-system.*     ← LIVE Metricbeat data
      → CPU%, memory%, disk% per host.name
```

**You get back (real-time):** Same as Q41 — comprehensive host metrics from Metricbeat. Values change on every query as system load shifts.

---

**Q50: Find out the resource consumption for a specific shard.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
Router detects: "SHARD" + "RESOURCE/ALLOCATION"
   → calls shard_allocation()
      → es.cat.shards()               ← LIVE API
      → Each shard shows: docs count + store size + assigned node
      → Combine with cluster_nodes() for node-level CPU/RAM/disk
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
   → calls security_alerts(time_range="24h", severity="")
      → ES bool query on .alerts-security.alerts-*,.siem-signals-*:  ← LIVE
        must: range @timestamp > now-24h
        aggs: by_severity (terms), by_rule (terms)
      → Returns top 30 recent alerts + severity breakdown + top rules
```

**You get back (real-time data):**
```markdown
### 🛡️ Security Alerts (last 24h) — 12 total

**By Severity:** 🔴 critical: 2 | 🟠 high: 5 | 🟡 medium: 3 | 🟢 low: 2

**Top Rules:**
- Unusual Login Activity: 3
- High Error Rate Anomaly: 2
- Brute Force Attempt: 2

| Time                | Severity | Rule                   | Host         |
| :---                | :---     | :---                   | :---         |
| 2026-04-12T08:45:12 | 🔴 critical | Unusual Login Activity | wl-esbtest02 |
| 2026-04-12T06:30:45 | 🟠 high     | High Error Rate        | wl-esbtest02 |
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
   → calls security_alerts(time_range="24h", severity="high")
      → ES bool query:                ← LIVE
        must: range @timestamp + term kibana.alert.severity = "high"
      → Returns only HIGH severity alerts
```

**You get back (real-time):** Filtered table — only high-severity alerts with timestamps, rule names, and affected hosts.

---

**Q53: Get the history of a specific alert in your system.**

**You type:**
```
search for "Unusual Login Activity" last 7d
```

**What happens behind the scenes:**
```
Router detects: "SEARCH" + "FOR" + time "7d"
   → calls log_search(query_text="Unusual Login Activity", time_range="7d")
      → ES multi_match across all log indices    ← LIVE (7-day window)
      → Returns every occurrence of this alert pattern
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
   → calls security_alerts(time_range="7d")
      → ES query on .alerts-security.*    ← LIVE
      → Aggregates by rule name → shows which anomaly rules triggered most
```

**You get back (real-time):** All alerts from 7 days with rule breakdown — identifies which anomaly detections are firing.

---

**Q55: Retrieve all alerts in the system from the last 7 days.**

**You type:**
```
security alerts last 7d
```

**What happens behind the scenes:**
```
   → calls security_alerts(time_range="7d")
      → Same as Q54 — returns ALL alert types from 7d window   ← LIVE
      → by_severity + by_rule aggregations + top 30 recent alerts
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
   → calls slow_services(time_range="24h", threshold_ms=100)
      → ES|QL on traces-apm-*         ← LIVE (24h window)
      → Filters: P95 > 100ms → these ARE your latency alerts
      → Sorts by P95 DESC
```

**You get back (real-time):** Services with P95 > 100ms over the last 24 hours — your real-time latency alerting.

---

**Q57: Find out if any specific threshold was breached recently.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
Router detects: "HOST" + "METRIC/THRESHOLD/BREACH"
   → calls host_metrics(time_range="1h")      ← LIVE
   → Root Cause Engine auto-checks thresholds:
     - CPU > 85% → 🔴 "CPU critical!"
     - Memory > 90% → 🔴 "Memory exhaustion risk!"
     - Disk > 85% → 🔴 "Disk full — cluster may go read-only!"
```

**You get back (real-time):** Metrics table + automatic threshold breach alerts. If everything is fine: "✅ All metrics in safe range."

---

**Q58: Get the details of recent anomaly detection jobs.**

**You type:**
```
FROM .ml-anomalies-* | WHERE @timestamp > NOW() - 24 hours | STATS count = COUNT(*) BY job_id, result_type | SORT count DESC | LIMIT 20
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix → ES|QL passthrough
   → calls esql_query()               ← LIVE ES|QL on ML anomaly index
   → Returns anomaly detection results per job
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
   → calls uptime_status(time_range="10m")
      → ES|QL on heartbeat-*:         ← LIVE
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
### 📡 Uptime Status (last 10m)
**4 monitors | 🔴 0 down**

| Monitor     | URL                      | Status | Availability | Avg Response |
| :---        | :---                     | :---   | ---:         | ---:         |
| ESB-Web     | http://your-jenkins-host/esb  | 🟢 UP  | 100%         | 45ms         |
| Portal      | http://your-ollama-host/app  | 🟢 UP  | 99.8%        | 120ms        |
| BFL-API     | http://your-app-host/api  | 🟢 UP  | 100%         | 8ms          |
| Jenkins     | http://your-jenkins-host:8080 | 🟢 UP  | 100%         | 200ms        |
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
   → calls log_search(query_text="wl-esbtest02", time_range="6h")
      → ES multi_match                ← LIVE
      → If total_matches = 0 → host stopped sending logs!
      → Root Cause Engine: "No logs from host in 6h — agent may be down"
```

**You get back (real-time):** If matches exist: normal log list. If 0 matches: "⚠️ No logs received from wl-esbtest02 in 6 hours — check Filebeat agent status and network connectivity."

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
   → calls service_detail(service_name="WebApiService", time_range="1h")
      → ES|QL on traces-apm-*         ← LIVE
      → Per-endpoint: avg_ms, p50, p95, p99 response times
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
Router detects: "FROM " prefix → ES|QL passthrough
   → calls esql_query()               ← LIVE count across 24h window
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
Router detects: "FROM " prefix → ES|QL passthrough
   → calls esql_query()               ← LIVE — computes message length per doc
   → Returns top 5 largest messages
```

**You get back (real-time):** Top 5 longest messages with their character count — identifies oversized log entries (stack traces, etc.).

---

**Q64: Check the query performance for specific queries on indices.**

**You type:**
```
slow services
```

**What happens behind the scenes:**
```
Router detects: "SLOW" + "QUERY/SERVICE"
   → calls slow_services(time_range="1h", threshold_ms=100)
      → ES|QL → filters P95 > 100ms   ← LIVE
```

**You get back (real-time):** Services ranked by P95 — slowest queries/requests at top with exact percentile timings.

---

**Q65: Get the total search rate across all indices.**

**You type:**
```
throughput
```

**What happens behind the scenes:**
```
Router detects: "THROUGHPUT/RPM/RATE/TRAFFIC"
   → calls throughput(time_range="1h")
      → Same ES|QL as apm_overview    ← LIVE
      → Calculates: rpm = total_requests / minutes_in_range
      → Sorts by RPM DESC (busiest service first)
```

**You get back (real-time data):**
```markdown
### 📈 Throughput (last 1h) — Total: 48.2 RPM across 7 services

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
   → calls cluster_nodes()
      → es.cat.nodes()                ← LIVE API
      → CPU% and load_1m reflect active query load
      → High CPU + high load = many concurrent queries
```

**You get back (real-time):** Node table — CPU% and load averages indicate active query pressure.

---

**Q67: Get query times for different search patterns across indices.**

**You type:**
```
FROM traces-apm-* | WHERE @timestamp > NOW() - 1 hour AND transaction.type == "request" | STATS avg_ms = AVG(transaction.duration.us)/1000, count = COUNT(*) BY transaction.name | SORT avg_ms DESC | LIMIT 20
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix → ES|QL passthrough
   → calls esql_query()               ← LIVE ES|QL
   → Returns per-endpoint latency across all request-type transactions
```

**You get back (real-time):** Query time per search pattern/endpoint — ranked from slowest to fastest.

---

**Q68: Find the most frequently queried field in an index.**

**You type:**
```
FROM traces-apm-* | WHERE @timestamp > NOW() - 1 hour | STATS count = COUNT(*) BY transaction.name | SORT count DESC | LIMIT 10
```

**What happens behind the scenes:**
```
Router detects: "FROM " prefix → ES|QL passthrough
   → calls esql_query()               ← LIVE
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
   → calls index_list()               ← LIVE
   → doc counts are cumulative — compare two queries minutes apart to calculate rate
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
   → calls throughput(time_range="24h")
      → ES|QL on traces-apm-*         ← LIVE (24h window)
      → Total requests + RPM per service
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
   → calls cluster_nodes()
      → es.cat.nodes(h="...heap.percent,ram.percent...")  ← LIVE API
      → heap.percent = JVM heap usage, ram.percent = OS RAM usage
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
   → calls host_metrics(time_range="1h")
      → ES|QL on metrics-system.*     ← LIVE Metricbeat data
      → disk_pct shows storage utilization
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
   → calls cluster_nodes()
      → es.cat.nodes()                ← LIVE — only returns ACTIVE nodes
      → If a node is down, it simply won't appear in the list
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
   → calls cluster_health()
      → es.cluster.health()           ← LIVE
      → number_of_nodes field = active count
      → If expected 3 nodes but shows 2 → one node is down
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
   → calls cluster_nodes()            ← LIVE API
   → Each node's heap.percent shown individually
   → Sum all heap% / node_count = average cluster heap usage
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
   → calls host_metrics(time_range="1h")
      → ES|QL: AVG(system.cpu.total.norm.pct)*100 BY host.name  ← LIVE
      → Returns CPU% per host from Metricbeat
```

**You get back (real-time):** CPU% per host — refreshes every query.

---

**Q77: Check which node is using the most CPU.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
   → calls host_metrics()             ← LIVE
   → Results sorted by cpu_pct DESC → highest CPU node is first row
```

**You get back (real-time):** Table sorted by CPU descending — first row = highest CPU consumer.

---

**Q78: Find the number of shards allocated to a specific node.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   → calls shard_allocation()
      → es.cat.shards()               ← LIVE API
      → Group by node → count primary + replica per node
```

**You get back (real-time):** Full shard table — filter by node column to count shards per node.

---

**Q79: Get real-time memory usage per node.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
   → calls host_metrics()             ← LIVE ES|QL on Metricbeat
   → mem_pct and mem_used_gb refreshed on every call
```

**You get back (real-time):** Memory% and GB used per host — changes reflect real-time workload.

---

**Q80: Retrieve information on nodes that are running out of disk space.**

**You type:**
```
host metrics
```

**What happens behind the scenes:**
```
   → calls host_metrics()             ← LIVE
   → Root Cause Engine auto-checks: disk_pct > 85%
     → 🔴 "CRITICAL: host disk at 92% — ES may enter read-only mode!"
     → Recommends: delete old indices, add storage, or enable ILM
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
   → calls shard_allocation()
      → es.cat.shards()               ← LIVE API
      → total_shards count + per-index primary/replica breakdown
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
   → calls shard_allocation()          ← LIVE
   → Each shard: index, shard#, primary/replica, state, docs, size, NODE
   → Shows exactly which node holds each shard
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
   → calls shard_allocation()          ← LIVE
   → Filter type=replica → shows STARTED (healthy) or UNASSIGNED (missing)
   → Unassigned replicas include reason code
```

**You get back (real-time):** Replica shard status — STARTED on a node (replicated) or UNASSIGNED with reason.

---

**Q84: Check if any shards are unassigned in the cluster.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   → calls shard_allocation()          ← LIVE
   → Prominently shows unassigned_count at top
   → Separate "⚠ Unassigned Shards" section with reasons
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
   → calls cluster_health()            ← LIVE
   → active_shards vs active_primary_shards
   → If active_shards = 2 × primary → all replicas assigned
   → If active_shards = primary → NO replicas (single-node)
```

**You get back (real-time):** Cluster health table — difference between active_shards and active_primary_shards = number of active replicas.

---

**Q86: Get detailed information on primary and replica shards.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   → calls shard_allocation()          ← LIVE
   → prirep column: p=primary, r=replica
   → Shows state, docs, size, node for each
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
   → calls shard_allocation()          ← LIVE
   → Filter state: INITIALIZING = recovery in progress, RELOCATING = moving
   → These are active recoveries happening RIGHT NOW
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
   → calls shard_allocation()          ← LIVE
   → Group by node + prirep → count per node
```

**You get back (real-time):** Shard table — count primary (p) and replica (r) entries per node for balance analysis.

---

**Q89: Check the balance of shards across all nodes.**

**You type:**
```
shard allocation
```

**What happens behind the scenes:**
```
   → calls shard_allocation()          ← LIVE
   → If one node has significantly more shards → imbalanced
   → Root Cause Engine: "Node A has 80 shards, Node B has 12 — rebalance needed"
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
   → calls shard_allocation()          ← LIVE
   → Each shard row includes: docs count + store size (e.g., "17.7gb")
```

**You get back (real-time):** Every shard with its live size — identify oversized shards (>50GB = should be split).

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
Router detects: "WHO AM I" → friendly handler
   → Returns connected module info:
     - ELK: check_connection() → ES user + cluster name
     - Jenkins: get_my_permissions() → user + permission list
     - Jira/Confluence: connected user + access_level
```

**You get back (real-time):** Your authenticated identity across all connected modules + your access level (self_only or full).

---

**Q92: List all active users in your Elasticsearch setup.**

> ⚠ ES Security API user listing requires admin privileges. Use Kibana →
> Stack Management → Security → Users for user management.

---

**Q93: Retrieve security settings for specific indices.**

**You type:**
```
security alerts
```

**What happens behind the scenes:**
```
   → calls security_alerts(time_range="24h")
      → ES query on .alerts-security.alerts-*    ← LIVE
      → Returns actual security alerts/detections from ES Security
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
   → calls log_search(query_text="audit", time_range="24h")
      → ES multi_match across all log indices    ← LIVE
      → Returns audit-related log entries
```

**You get back (real-time):** Audit log entries from the cluster — login attempts, API calls, configuration changes.

---

**Q95: Check if any users are performing actions with elevated privileges.**

**You type:**
```
security alerts last 24h
```

**What happens behind the scenes:**
```
   → calls security_alerts(time_range="24h")    ← LIVE
   → Includes privilege escalation alerts from ES Security rules
   → by_rule aggregation shows which security rules fired
```

**You get back (real-time):** Security alerts — includes privilege escalation, unusual access patterns, and brute force attempts.

---

**Q96: View security settings of the cluster's API keys.**

**You type:**
```
cluster settings
```

**What happens behind the scenes:**
```
   → calls cluster_settings()          ← LIVE
   → Returns xpack.security.* settings including API key configuration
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
   → calls log_search(query_text="authentication_failed", time_range="24h")  ← LIVE
   → Returns all failed authentication log entries
```

**You get back (real-time):** Every failed login attempt — timestamp, source IP, username attempted, and failure reason.

---

**Q98: Retrieve information on all configured security realms.**

**You type:**
```
cluster settings
```

**What happens behind the scenes:**
```
   → calls cluster_settings()          ← LIVE
   → xpack.security.authc.realms.* entries show configured realms
```

**You get back (real-time):** Cluster settings showing native, LDAP, PKI, and other configured authentication realms.

---

**Q99: Check the configuration of role-based access control (RBAC).**

> ⚠ RBAC configuration is managed via Kibana → Stack Management → Security → Roles.
> The AI operates under the configured `elastic` superuser account.

---

**Q100: List all IP addresses with access to your cluster.**

**You type:**
```
search for "transport" last 24h
```

**What happens behind the scenes:**
```
   → calls log_search(query_text="transport", time_range="24h")  ← LIVE
   → Returns transport connection log entries with client IPs
```

**You get back (real-time):** Transport connection logs showing client IP addresses and connection events.
