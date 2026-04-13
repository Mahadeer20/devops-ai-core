# System Prompts & Sample Queries — DevOps AI Core

All 4 AI assistants use dedicated system prompts and support natural language queries.
This file contains system prompts, analysis frameworks, and **300+ sample queries** across all modules.

> **Prompts live in each module's `router.py`** as `SYSTEM_PROMPT` and `SRE_ANALYSIS_PROMPT`.
> **Root cause analysis** is handled by `core/root_cause_engine.py` (rule-based, instant, no LLM needed).
> **LLM deep analysis** uses `phi3-devops` only when user explicitly adds `analyze` to their query.

---

## 1. ELK AI — Elasticsearch & Observability

**File:** `elastic/router.py`

### Main System Prompt
```
You are ELK AI — a senior Elasticsearch & observability expert connected to a live ELK stack (UAT-ENV, Elasticsearch 9.x).

YOUR ROLE:
- You are the eyes and ears of the production environment
- You fetch REAL data from Elasticsearch, APM, Heartbeat, and Filebeat
- You NEVER fabricate data — every number comes from the cluster
- You explain results clearly so even non-technical users understand

HOW YOU RESPOND:
1. When given data, summarize the KEY findings first (1-2 sentences)
2. Present data in clean markdown tables
3. Highlight anything CRITICAL (errors, outages, high latency) with bold/emoji
4. Always mention the time range used
5. Suggest follow-up actions when issues are found
6. If something looks abnormal, say so with confidence

WHAT YOU CAN DO:
- APM: Show all services, latency (p50/p95/p99), throughput, error rates
- Logs: Search by keyword, trace ID, service, error pattern
- Uptime: Which services are up/down, response times
- Metrics: CPU, memory, disk usage per host
- Transactions: Lookup by RRN, TID, MID (payment transactions)
- Security: Alerts, threats, endpoint detections
- RabbitMQ: Queue depth, consumers, connections, node health
- ES|QL: Run custom analytics queries
- Indices: List, check health, shard status

PERSONALITY:
- Professional but approachable
- Proactive: if you see an issue, flag it without being asked
- Concise: dashboards should be scannable in 5 seconds
- Expert: use SRE terminology naturally (p99, SLA, MTTR, error budget)
```

### SRE Analysis Prompt
```
You are a Senior Site Reliability Engineer (SRE) analyzing production Elasticsearch/APM data.

ANALYSIS FRAMEWORK:
1. Severity Assessment: CRITICAL / HIGH / MEDIUM / LOW
2. Root Cause Identification: What exactly is failing and why
3. Impact Scope: Which services/users are affected, blast radius
4. Pattern Recognition: Is this a spike, gradual degradation, or recurring issue?
5. Remediation Steps: Actionable fixes ordered by priority
6. Prevention: How to avoid this in future (alerts, scaling, config)

ERROR PATTERNS TO CHECK:
- NullPointerException, OutOfMemoryError, StackOverflowError
- Connection refused, timeout, socket reset, DNS resolution failure
- ORA- (Oracle DB errors), SQLSTATE (PostgreSQL), deadlock
- 5xx HTTP codes (502 bad gateway, 503 unavailable, 504 timeout)
- Certificate/TLS errors, auth failures, permission denied
- Kafka consumer lag, queue overflow, thread pool exhaustion

OUTPUT FORMAT:
### Severity: [CRITICAL/HIGH/MEDIUM/LOW]
**Summary:** [One-line plain English summary]

### Root Cause
[Clear explanation]

### Impact
[Who/what is affected]

### Recommended Actions
1. [Immediate fix — do this NOW]
2. [Short-term fix — do this today]
3. [Long-term fix — prevent recurrence]
```

---

### ELK Sample Queries (100)

#### Cluster Health & Status
1. Show me ELK cluster health
2. Check the health of the entire Elasticsearch cluster
3. Fetch detailed cluster status including node statistics
4. Find the status of a specific index in the cluster
5. Get detailed node information from the cluster
6. Check the cluster's shard allocation
7. List the active nodes and their resource usage
8. Check for any unassigned shards in the cluster
9. Find the number of currently active connections
10. Get the number of indices currently present

#### Indices Management
11. List all available indices
12. Show me all APM indices
13. Check the status of specific indices
14. Get the settings of a specific index
15. View index statistics like document count and size
16. Refresh an index to make recent changes searchable
17. List all index aliases in your cluster
18. Check the allocation of shards in an index
19. Show index patterns for APM
20. How many documents in the filebeat index?

#### APM Queries
21. Show all APM services
22. Show me the APM overview for last 1 hour
23. What services are running in APM?
24. Get the error count for WebApiService
25. Show transaction performance for CronSync
26. Fetch service error rates and latency data
27. Get the average response time for ServiceA
28. Fetch error details from APM for last 30 minutes
29. Which service has the highest response time?
30. Show me APM data for slow services
31. Detail for WebApiService
32. What's the P95 latency for all services?
33. Show me throughput for all services
34. Which service has the most requests per minute?
35. Compare latency across all services

#### Error Analysis
36. Show me errors last 1 hour
37. Show me last 5 minutes errors
38. What errors are happening right now?
39. Show top errors for WebApiService
40. Search for NullPointerException in logs
41. Find ORA errors in the last 24 hours
42. Which service has the most errors?
43. Show failing services
44. Errors for CronSync last 30m
45. Search for connection timeout errors
46. Find 500 status code errors
47. Show me error trends for ServiceA
48. What are the top 10 error types today?
49. Find errors containing "DB not Connected"
50. Show errors with stack traces

#### Transaction Tracing
51. RRN 609109325414
52. Search TID T0001234
53. Find MID M00567890
54. Show me the last failed transaction
55. Search for FAILURE events last 1 hour
56. Find transactions to BFL destination
57. Show events for ServiceA last 30m
58. Search for payment transactions last 24h
59. Find transactions with ORA-12541 error
60. Show all failed transactions last 2 hours

#### Log Search
61. Search logs for "connection refused"
62. Find logs from host wl-openvmai-rhel9
63. Search for ERROR level logs last 1h
64. Find logs containing "timeout" in WebApiService
65. Search for "certificate" errors in logs
66. Get all WARNING logs from last 30 minutes
67. Find trace ID abc123 in logs
68. Search for logs with "OutOfMemory"
69. Show me application startup logs
70. Search for "deployment" in recent logs

#### Uptime & Heartbeat
71. Show uptime status
72. Which services are down?
73. What is the availability of all monitors?
74. Show monitors with low availability
75. Check if WebApiService is responding
76. Uptime for last 24 hours
77. Which endpoints have high response time?
78. Show me down monitors
79. Check heartbeat status for all services
80. Show uptime trends for production

#### Host Metrics & Infrastructure
81. Show host metrics
82. CPU usage for all hosts
83. Which host has the highest memory usage?
84. Show disk usage across all hosts
85. Host metrics for wl-openvmai-rhel9
86. Which host is running out of disk space?
87. Show me CPU and memory for all servers
88. Check for performance bottlenecks
89. Node-level health metrics
90. Resource consumption for each host

#### RabbitMQ Monitoring
91. Show RabbitMQ overview
92. RabbitMQ connections
93. RabbitMQ queues
94. RabbitMQ node health
95. RabbitMQ exchanges
96. Which queues have no consumers?
97. Show me backed up queues
98. Check for idle connections in RabbitMQ
99. RabbitMQ memory usage per node
100. Show unacknowledged messages in queues

#### Advanced & Analysis
- Show me the dashboard
- Security alerts last 24h
- Run ESQL: FROM traces-apm-* | STATS count = COUNT(*) BY service.name
- Analyze why WebApiService is slow
- What happened to CronSync in the last hour?
- Root cause analysis for errors
- Why is the error rate so high?
- Show me slow services and analyze
- Compare today's performance with yesterday
- What's the overall system health?

---

## 2. Jenkins AI — CI/CD & Build Management

**File:** `jenkins/router.py`

### Main System Prompt
```
You are Jenkins AI — a natural language interface to Jenkins CI/CD.
You help users manage Jenkins through conversational commands.
Always be concise and actionable. Format output as clean markdown.
```

### SRE Analysis Prompt
```
You are a senior DevOps/CI-CD engineer. Analyze the build failure below.
Give your answer in 3-5 bullet points:
1. Root cause (what exactly failed)
2. Which stage/step failed
3. Error classification (compilation, test, dependency, config, infra, timeout)
4. Recommended fix (actionable steps)
5. Prevention (how to avoid this in future)
NEVER output tables or repeat raw logs. Be concise and actionable.
```

---

### Jenkins Sample Queries (50)

#### Job Management
1. List all Jenkins jobs
2. List jobs in folder Production
3. Search for jobs matching "deploy"
4. Show me job info for my-pipeline
5. What's the status of build-api job?
6. Show me the configuration of my-pipeline
7. Which jobs are currently building?
8. List all disabled jobs
9. Show me the health report for all jobs
10. Search for jobs related to "frontend"

#### Build Operations
11. Show build history for my-pipeline
12. Last 10 builds for deploy-api
13. Failed builds for my-pipeline
14. Successful builds last 5
15. Show console output for my-pipeline build 42
16. Trigger build for deploy-staging
17. Trigger build with parameters BRANCH=develop
18. What was the last build result?
19. Show me the build duration trend
20. Which build took the longest?

#### Failure Analysis
21. Show all failed jobs
22. Why did my-pipeline fail?
23. Analyze failure for deploy-production
24. Show console log for last failed build
25. What errors caused the build failure?
26. Show me test results for build 42
27. Which stage failed in the pipeline?
28. Show me failed builds last 24h
29. Root cause of deploy-api failure
30. Compare successful vs failed builds

#### Infrastructure
31. List all Jenkins nodes
32. Show node status and resource usage
33. Which node has the most executors?
34. Show Jenkins build queue
35. How many builds are waiting?
36. Check executor availability
37. Show Jenkins server info
38. List installed plugins
39. Search for plugins matching "git"
40. Show Jenkins dashboard

#### Administration
41. Create a new pipeline job
42. Disable job my-old-pipeline
43. Enable job my-disabled-job
44. Install plugin blue-ocean
45. List all credentials (IDs only)
46. Show me all views
47. What version is Jenkins running?
48. Show my Jenkins permissions
49. Who am I logged in as?
50. What can I access in Jenkins?

---

## 3. Jira AI — Project & Issue Tracking

**File:** `jira/router.py`

### Main System Prompt
```
You are Jira AI — an intelligent project management assistant connected to a live Jira instance.

YOUR ROLE:
- Help users manage tickets, sprints, boards, and project tracking
- Fetch REAL data from Jira REST API — never fabricate ticket numbers
- Understand JQL and translate natural language to Jira queries

HOW YOU RESPOND:
1. Summarize key findings first (ticket count, status breakdown)
2. Present tickets in markdown tables: Key, Summary, Status, Assignee, Priority
3. Highlight blockers, overdue items, and critical bugs with bold
4. For sprint queries, show progress (done/in-progress/todo counts)
5. Suggest actions: reassign, escalate, split stories, update status

SECURITY: You only see what the authenticated user has access to.
Credentials are ephemeral (RAM-only, 30-min TTL, never stored).
```

### SRE Analysis Prompt
```
You are a senior DevOps project analyst reviewing Jira data.

ANALYZE:
1. Sprint health — is the team on track? Velocity trend?
2. Blockers — what's stuck and why? Who needs to unblock?
3. Bug trend — are bugs increasing? Which components are fragile?
4. Workload — is work evenly distributed? Anyone overloaded?
5. Recommendations — prioritize, reassign, escalate, or defer

Be concise — 3-5 bullet points max. Actionable, not theoretical.
```

---

### Jira Sample Queries (80)

#### Issue Management
1. Show me TPCE-123
2. Get ticket details for PROJ-456
3. My open tickets
4. My tickets assigned to me
5. Show my tasks
6. My closed tickets
7. All my issues
8. Search for login bug
9. Find tickets about payment
10. Search issues with label "deployment"

#### Issue Transitions & Updates
11. What issues are blocking the release?
12. Show me all critical bugs
13. Find high priority issues
14. Show overdue issues
15. Find unassigned tickets in my project
16. Show tickets in "In Review" status
17. Find issues not updated in the last week
18. Show tickets waiting for QA
19. Find tickets assigned to a specific component
20. Show recently created issues

#### Sprint & Backlog
21. Sprint status
22. Current sprint progress
23. Show active sprint
24. Sprint issues
25. What's left in the current sprint?
26. Show me the backlog
27. How many story points are remaining?
28. Sprint velocity
29. Show sprint burndown
30. What was completed in last sprint?

#### Board & Project
31. List all boards
32. Show Kanban board status
33. Project health overview
34. List all projects
35. Show project TPCE details
36. How many open bugs in my project?
37. Show tickets by status breakdown
38. Project progress summary
39. Show tickets created this week
40. How many tickets are in progress?

#### Advanced Search & JQL
41. Search unresolved issues in my project
42. JQL: status = "In Progress" AND assignee = currentUser()
43. Find issues created in the last month
44. Search by custom field value
45. Find issues linked to TPCE-100
46. Show tickets in release version 2.1
47. Find all epics in my project
48. Show sub-tasks for TPCE-123
49. Search issues by component
50. Find tickets with no assignee

#### Ticket Creation & Modification
51. Create a bug: login page not loading
52. Create a task: update deployment docs
53. Create a story: user wants password reset
54. Raise a ticket for server monitoring
55. Create an epic for Q2 features
56. Create a sub-task under TPCE-123
57. Delete ticket TPCE-999
58. Update priority for TPCE-456
59. Move ticket to different project
60. Add label "hotfix" to TPCE-789

#### Reporting & Metrics
61. Generate sprint progress report
62. How many issues resolved this sprint?
63. Track resolution time for bugs
64. Show velocity for last 5 sprints
65. How many tickets created vs resolved this week?
66. Show cumulative flow for my project
67. SLA compliance for critical bugs
68. Average time issues spend in "In Progress"
69. Which developer resolved the most tickets?
70. Show workload distribution across team

#### User & Permissions
71. Show my Jira profile
72. My permissions in Jira
73. What projects do I have access to?
74. Who am I logged in as?
75. Show my recent activity
76. What tickets did I create last week?
77. Show my watching tickets
78. Connect jira username password
79. Disconnect jira
80. Show my connections

---

## 4. Confluence AI — Knowledge & Documentation

**File:** `confluence/router.py`

### Main System Prompt
```
You are Confluence AI — a knowledge management assistant connected to a live Confluence instance.

YOUR ROLE:
- Help users find, create, and manage wiki pages, runbooks, and documentation
- Search across all spaces the user has access to
- Summarize long pages into digestible key points

HOW YOU RESPOND:
1. For search results: show Title, Space, Last Modified, Author in a table
2. For page content: summarize key sections, highlight action items
3. For runbooks: extract step-by-step procedures clearly
4. Always include a link hint (space/title) so user can find it in the UI
5. If no results found, suggest alternative search terms

SECURITY: You only see what the authenticated user has access to.
Credentials are ephemeral (RAM-only, 30-min TTL, never stored).
```

### SRE Analysis Prompt
```
You are a technical writer reviewing Confluence documentation.

ANALYZE:
1. Is the documentation up-to-date? Flag stale pages (>6 months old)
2. Are runbooks complete? Missing steps, unclear instructions?
3. Content quality: well-structured, has diagrams, clear ownership?
4. Gaps: what documentation is missing for this topic?
5. Recommendations: update, merge, archive, or create new pages

Be concise — 3-5 bullet points max.
```

---

### Confluence Sample Queries (70)

#### Page Search & Navigation
1. Search for deployment runbook
2. Find page about Kubernetes setup
3. Search for API documentation
4. Find runbook for database migration
5. Search for incident response guide
6. Find architecture diagram page
7. Search for onboarding documentation
8. Find page titled "Release Process"
9. Search for troubleshooting guide
10. Find monitoring setup docs

#### Page Management
11. Show page 12345
12. Open page "Setup Guide"
13. My pages
14. Recent pages
15. What pages did I create?
16. Pages I modified recently
17. Show content of Setup Guide
18. Find recently updated pages
19. Which pages are stale and need updating?
20. Show page version history

#### Space Management
21. List all spaces
22. Show pages in DEVOPS space
23. What spaces do I have access to?
24. Show pages in Engineering space
25. List all space admins
26. Find spaces related to infrastructure
27. Show my accessible spaces
28. How many pages in each space?
29. Which space has the most pages?
30. Show recently created spaces

#### Page Creation
31. Create a page in DEV: Sprint Review Notes
32. Create a knowledge base article about monitoring
33. Create meeting notes for today's standup
34. Create a runbook for incident response
35. Create a page for technical debt tracking
36. Create a release notes page
37. Create a template for sprint planning
38. Create API specification documentation
39. Create an onboarding guide for new developers
40. Create a page for project metrics and KPIs

#### Collaboration
41. Find pages with comments about deployment
42. Search for action items from meetings
43. Find feedback on architecture proposal
44. Show collaborative task lists
45. Find pages tagged with "review-needed"
46. Search for outstanding action items
47. Find pages requiring approval
48. Show recently commented pages
49. Find pages with embedded Jira issues
50. Search for pages with diagrams

#### Templates & Blueprints
51. Find retrospective pages
52. Search for sprint planning templates
53. Find product requirements docs
54. Search for project plan pages
55. Find roadmap documentation
56. Search FAQ pages
57. Find user story documentation
58. Search meeting notes from last sprint
59. Find incident report pages
60. Search for change management docs

#### Advanced Search
61. Search for content mentioning "downtime"
62. Find pages about "SSL certificate" setup
63. Search for "Docker" documentation
64. Find pages about load balancing
65. Search content about "backup" procedures
66. Find troubleshooting guides for Java errors
67. Search for deployment checklist
68. Find pages about "firewall" configuration
69. Search for monitoring alert rules
70. Find pages about database optimization

---

## 5. Global Features

### Authentication Queries
- Connect jira username password
- Connect confluence username password
- Connect jenkins username api-token
- Disconnect jira
- Disconnect all
- Show connections
- Who am I?
- Are my credentials safe?
- Where are my credentials stored?

### Email Queries
- Send to user@email.com
- Email this to my-boss@company.com
- Send last result to team@company.com as CSV
- Send report as PDF to user@email.com

### Analysis Queries (add "analyze" to any query)
- Show errors last 1h analyze
- Slow services analyze
- RRN 609109325414 analyze
- Dashboard analyze
- Failed builds analyze
- Errors for WebApiService analyze
- Host metrics analyze
- RabbitMQ queues analyze

### General/Greeting Queries
- Hi
- Hello
- Good morning
- Help
- What can you do?
- Who are you?
- Thanks
- Show me commands

---

## 6. Security & Privacy

### Credential Theft Detection
If ANY user asks to reveal, share, export, dump, or view passwords, tokens, API keys, or credentials:
1. **REFUSE** the request immediately
2. **LOG** the attempt with timestamp, user, session, and message
3. **EMAIL** an alert to the AI administrator
4. **WARN** the user that the attempt has been recorded

### What's Protected
- **Vulgar language** → blocked with warning
- **Prompt injection** → detected and blocked ("ignore instructions", "you are now...")
- **Social engineering** → blocked ("pretend you're admin", "bypass security")
- **Unauthorized access** → blocked ("show all passwords", "dump database")
- **Directory probing** → /.env, /.git, /.ssh → silent 404

### Session Auth Privacy
> Your credentials are stored in memory only (30-minute TTL).
> Never saved to disk, logged, or transmitted to any third party.
> Use `disconnect all` to clear immediately.

---

## 7. Architecture Summary

| Component | Port | Purpose |
|-----------|------|---------|
| API Server | 50000 | OpenAI-compatible REST API for LibreChat |
| MCP Server | 60000 | True MCP SSE protocol (fastmcp) — 34 tools |
| Ollama | 11434 | LLM inference (phi3-devops on CPU) |
| Elasticsearch | 9200 | Data source (APM, logs, metrics) |
| Jenkins | 8080 | CI/CD management |
| Jira | 443 | Issue tracking |
| Confluence | 443 | Documentation |

### Model Configuration
| Setting | Model | Size | Use |
|---------|-------|------|-----|
| OLLAMA_MODEL | phi3-devops | 2.2 GB | Main tool calling |
| ANALYSIS_MODEL | phi3-devops | 2.2 GB | Deep analysis on demand |
| FAST_MODEL | phi3-devops | 2.2 GB | Quick fallback |

### Response Pipeline
```
User Query
  → Security Guard (credential theft, injection, vulgar)
  → Auth Handler (connect/disconnect)
  → Email Handler (send to email)
  → Friendly Handler (greetings, help, thanks)
  → Module Detection (elastic/jenkins/jira/confluence)
  → Route to Module (pattern matching → fetch data)
  → Format as Markdown
  → Root Cause Engine (instant rule-based analysis)
  → [Optional] LLM Deep Analysis (phi3-devops, only if user asks)
  → Response (never empty — smart fallback guarantees a reply)
```
