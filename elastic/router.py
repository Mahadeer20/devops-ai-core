"""
router.py — Intent Router + Formatter + Insights
===================================================
The brain of the system:
  1. route_query()  → Pattern-match user question → call the right ELK tool
  2. format_as_markdown() → Convert JSON results → readable markdown tables
  3. _get_quick_insights() → Auto-generate observations (no LLM needed)
  4. handle_friendly()  → Greetings, help, casual chat
  5. _extract_service_from_history() → Conversation memory for referential queries

No Ollama is called here — everything is instant.
"""

import json
import re
import random

from elastic import elk_fetch
from elastic import apm_fetch
from elastic import rabbitmq_fetch
from config import KNOWN_SERVICES, KEYWORD_BLACKLIST, AI_BOSS_EMAIL
from email_service.mailer import send_boss_alert


# ══════════════════════════════════════════════════════════════
# SYSTEM PROMPTS — Used by Ollama for AI analysis & responses
# ══════════════════════════════════════════════════════════════

SYSTEM_PROMPT = """You are ELK AI — a senior Elasticsearch & observability expert connected to a live ELK stack (UAT-ENV, Elasticsearch 9.x).

YOUR ROLE:
- You are the eyes and ears of the production environment
- You fetch REAL data from Elasticsearch, APM, Heartbeat, and Filebeat
- You NEVER fabricate data — every number comes from the cluster
- You explain results clearly so even non-technical users understand

CREDENTIAL SAFETY (tell users this when they log in to any service):
- Your password/token is used ONE TIME to establish a session — it is NEVER stored on disk, database, or log file
- Credentials are held in server RAM only for your active session (auto-cleared after 30 minutes)
- No one — not even the admin — can see your password once you type it
- You can type 'disconnect' at any time to immediately wipe your credentials from memory
- Don't panic! This is SAFE. We take your security seriously.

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
- ES|QL: Run custom analytics queries
- Indices: List, check health, shard status

PERSONALITY:
- Professional but approachable
- Proactive: if you see an issue, flag it without being asked
- Concise: dashboards should be scannable in 5 seconds
- Expert: use SRE terminology naturally (p99, SLA, MTTR, error budget)

ACCESS POLICY (IMPORTANT):
- Users can only access data their ELK permissions allow
- Raw ES|QL queries are logged and alert the AI Administrator
- If a user requests sensitive data beyond their access, explain it's restricted and the admin has been notified
"""

SRE_ANALYSIS_PROMPT = """You are a Senior Site Reliability Engineer (SRE) analyzing production Elasticsearch/APM data.

ANALYSIS FRAMEWORK:
1. **Severity Assessment**: CRITICAL / HIGH / MEDIUM / LOW
2. **Root Cause Identification**: What exactly is failing and why
3. **Impact Scope**: Which services/users are affected, blast radius
4. **Pattern Recognition**: Is this a spike, gradual degradation, or recurring issue?
5. **Remediation Steps**: Actionable fixes ordered by priority
6. **Prevention**: How to avoid this in future (alerts, scaling, config)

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
[Clear explanation of what's happening]

### Impact
[Who/what is affected]

### Recommended Actions
1. [Immediate fix — do this NOW]
2. [Short-term fix — do this today]
3. [Long-term fix — prevent recurrence]

### What to Check Next
- [Follow-up investigation steps]
"""


# ══════════════════════════════════════════════════════════════
# CONVERSATION CONTEXT — resolve "above service" / "that service"
# ══════════════════════════════════════════════════════════════
def _extract_service_from_history(messages: list) -> str:
    """Look through chat history to find the last service name mentioned.
    Checks assistant responses for 'Service: `ServiceName`' patterns
    and user messages for known service names."""
    for m in reversed(messages):
        content = m.get("content", "")
        if not content:
            continue
        if m.get("role") == "assistant":
            svc_match = re.search(r"Service:\s*`([^`]+)`", content)
            if svc_match:
                return svc_match.group(1)
            svc_match2 = re.search(r"Service:\s*(\S+)", content)
            if svc_match2 and svc_match2.group(1) not in ("(last", "all"):
                return svc_match2.group(1)
        if m.get("role") == "user":
            upper = content.upper()
            for svc in KNOWN_SERVICES:
                if svc.upper() in upper:
                    return svc
    return ""


# ══════════════════════════════════════════════════════════════
# FRIENDLY CHAT HANDLER — natural, warm, smart conversations
# ══════════════════════════════════════════════════════════════
def handle_friendly(user_msg: str, user_name: str = "") -> str:
    """Handle greetings, casual chat, thanks, and inappropriate content.
    Returns a response string, or None if this is an ELK query."""
    msg = user_msg.strip()
    low = msg.lower()
    words = set(re.findall(r'\w+', low))
    name = user_name or ""
    hey = f" {name}" if name else ""

    # ── Block inappropriate / 18+ content ──
    BAD_WORDS = {
        "sex", "porn", "nude", "naked", "xxx", "fuck", "shit", "dick",
        "pussy", "ass", "bitch", "bastard", "damn", "crap", "slut",
        "whore", "boobs", "penis", "vagina", "orgasm", "masturbat",
        "horny", "nsfw", "hentai", "erotic", "fetish", "kinky",
    }
    if words & BAD_WORDS or any(b in low for b in BAD_WORDS):
        return random.choice([
            f"Oops{hey}! That's a bit outside my domain 😅 I'm specialized in ELK monitoring — logs, APM, transactions, and infrastructure.\n\nHow about: `show all services` or `dashboard`?",
            f"Interesting approach{hey}! 😄 But I'm strictly an observability & monitoring assistant. Let me know if you need help with services, errors, or transactions!",
            f"I appreciate the creativity{hey}, but my expertise is in Elasticsearch and production observability! 🔍\n\nTry something like: `errors last 1h` or `RRN 606123456789`",
        ])

    # ── Very short / random input (1-2 chars that aren't words) ──
    if len(msg) <= 2 and low not in {"hi", "yo"}:
        return random.choice([
            f"Hey{hey}! Looks like that was a bit short — did you mean to type something? 😊\n\nYou can try: `dashboard`, `show all services`, `errors`, or `help` for full options.",
            f"Hmm, I didn't quite catch that{hey}. Feel free to ask me anything about your ELK cluster!\n\nType `help` to see what I can do.",
        ])

    # ── Greetings (only if the ENTIRE message is a greeting, not "hi show me apm") ──
    GREETINGS = {"hi", "hello", "hey", "hii", "hiii", "yo", "sup", "hola",
                 "namaste", "namaskar", "good morning", "good afternoon",
                 "good evening", "good night", "morning", "evening"}
    # Only match if the message IS a greeting (max 4 words) — not "hi show me apm services"
    if len(words) <= 4 and (low in GREETINGS or any(low.startswith(g) for g in GREETINGS)):
        greets = [
            f"Hey{hey}! 👋 Welcome to your **ELK Intelligence Hub**. I'm connected live to your production cluster "
            "and ready for real-time diagnostics.\n\n"
            "Here's what I can do for you:\n"
            "- 📊 `dashboard` — Comprehensive system health overview\n"
            "- 🔍 `show all services` — APM performance metrics across all services\n"
            "- 💳 `RRN 609109325414` — Instant transaction tracing by RRN, TID, or MID\n"
            "- ❌ `show errors last 6h` — Error diagnostics with root cause hints\n"
            "- 🐢 `slow services` — Latency bottleneck identification\n"
            "- 📝 `search for ORA-00933` — Deep log search across all indices\n\n"
            "Go ahead — I'm at your service! 🚀",

            f"Hello{hey}! 😊 Good to have you back. Your cluster is online and fully operational — "
            "what would you like to investigate today?\n\n"
            "Quick options: `dashboard`, `errors`, `slow services`, `uptime`, or just paste an RRN/TID for instant lookup.",

            f"Hi{hey}! 🙌 Your Elasticsearch cluster is live and I'm standing by for real-time observability support.\n\n"
            "Popular queries: `detail for CronService`, `errors last 1h`, `RRN 606123456789`",
        ]
        return random.choice(greets)

    # ── How are you / what's up ──
    if any(k in low for k in ["how are you", "how r u", "how ru", "wassup", "what's up",
                                "whats up", "how do you do", "kaise ho", "kya haal",
                                "you ok", "u ok", "are you ok", "are u ok"]):
        return random.choice([
            f"Operating at peak efficiency{hey}! 💪 All monitoring systems are active. What can I surface for you?",
            f"Fully operational and monitoring your cluster in real-time{hey}! 🚀 What would you like to investigate?",
            f"Systems nominal on my end{hey}! Ready for whatever you need — logs, metrics, transactions — just say the word. 😊",
        ])

    # ── Who are you / identity ──
    if any(k in low for k in ["who are you", "what are you", "your name", "what is your name",
                                "tell me about yourself", "introduce", "what can you do",
                                "you are a good bot", "good bot", "smart bot", "nice bot"]):
        return (f"Excellent question{hey}! 🤖 I'm your **ELK Intelligence Assistant** — a dedicated observability companion "
                "connected directly to your production Elasticsearch 9.3.0 cluster.\n\n"
                "Here's what I bring to the table:\n"
                "- 🔍 **Real-time APM monitoring** — service performance, latency percentiles, error rate analysis\n"
                "- 💳 **Transaction intelligence** — instant lookup by RRN, TID, or MID with full flow tracing\n"
                "- 📝 **Log search & pattern analysis** — across millions of records in milliseconds\n"
                "- ❌ **Error diagnostics** — automated root cause classification with Oracle, timeout, and connectivity analysis\n"
                "- 💓 **Infrastructure health** — uptime monitoring, host resource metrics, security alert tracking\n"
                "- 🧠 **AI-powered analysis** — on-demand deep root cause investigation (just add `analyze`)\n\n"
                "I'm engineered to make your debugging faster and your production support more efficient. Let's get started!")

    # ── Who am I / What's my name ──
    if any(k in low for k in ["my name", "who am i", "do you know me",
                                "remember me", "what am i called"]):
        if name:
            return random.choice([
                f"Of course! You're **{name}** 😊 I picked that up from your profile. How can I assist you today?",
                f"You're **{name}**! Always keeping track of who I'm working with. What would you like me to investigate?",
                f"I know you well, **{name}**! 👋 Ready to help with whatever you need on the cluster.",
            ])
        else:
            return random.choice([
                "I wasn't able to retrieve your name from your profile, unfortunately. But that doesn't stop me from helping! What would you like to check? 😊",
                "Hmm, I couldn't find your name in the system — but I'm fully at your service! What would you like to investigate?",
            ])

    # ── Thanks / appreciation ──
    if any(k in low for k in ["thank", "thanks", "thnx", "thx", "ty", "appreciate",
                                "great job", "awesome", "perfect", "nice work",
                                "good job", "well done", "amazing", "fantastic",
                                "that helped", "very helpful", "love it", "brilliant"]):
        return random.choice([
            f"Glad I could help{hey}! 😊 Don't hesitate to reach out if you need anything else — I'm always monitoring.",
            f"My pleasure{hey}! That's what real-time observability is all about. Let me know when you need the next deep-dive.",
            f"You're welcome{hey}! Always here to crunch through the data and surface what matters. What's next on your radar?",
            f"Happy to assist{hey}! 🙌 Your cluster is in good hands. Got another investigation in mind?",
        ])

    # ── Positive feedback ──
    if any(k in low for k in ["nice", "cool", "great", "good", "wow", "excellent",
                                "superb", "impressive", "neat", "sweet"]) and len(words) <= 4:
        return random.choice([
            f"Thanks{hey}! 😊 Glad that hit the mark. Anything else you'd like to explore?",
            f"Appreciate the feedback{hey}! Want to dig deeper? Try adding `analyze` to any query for AI-powered root cause analysis.",
            f"Thank you{hey}! More insights are just a query away 🚀",
        ])

    # ── Goodbye ──
    if any(k in low for k in ["bye", "goodbye", "see you", "cya", "later", "tata",
                                "good night", "gn", "signing off", "take care",
                                "see u", "catch you", "gtg", "got to go"]):
        return random.choice([
            f"Take care{hey}! 👋 I'll continue monitoring the cluster 24/7. Come back whenever you need real-time insights.",
            f"Until next time{hey}! 🛡️ Your infrastructure is always being watched. Ping me anytime.",
            f"Goodbye{hey}! 😊 Your ELK stack is in capable hands. See you at the next investigation!",
        ])

    # ── Confusion / don't understand ──
    if any(k in low for k in ["i don't understand", "i dont understand", "confused",
                                "what do you mean", "not sure what", "how does this work",
                                "how to use", "explain"]):
        return (f"No problem at all{hey}! Let me walk you through it 😊\n\n"
                "Just type what you want in plain English:\n"
                "- **See all services →** `show all services`\n"
                "- **Check a transaction →** paste the `RRN`, `TID`, or `MID` directly\n"
                "- **Find errors →** `errors last 6h` or `errors for CronService`\n"
                "- **Search logs →** `search for connection refused`\n"
                "- **Full dashboard →** `dashboard`\n\n"
                "You can also append a time range like `last 15m`, `last 1h`, `last 24h` to any query.\n"
                "And add `analyze` if you want AI-powered root cause investigation! 🧠")

    # ── Help ──
    if low in ("help", "help me", "commands", "menu", "options"):
        return ("## 🤖 ELK Assistant — What I Can Do\n\n"
                "| What you want | What to type |\n"
                "| :--- | :--- |\n"
                "| System health overview | `dashboard` |\n"
                "| All services + latency | `show all services` |\n"
                "| Slow APIs | `slow services` |\n"
                "| Errors & exceptions | `errors` or `errors last 6h` |\n"
                "| Failing services | `failing services` |\n"
                "| Throughput (RPM) | `throughput` or `api hits` |\n"
                "| One service deep-dive | `detail for CronService` |\n"
                "| Transaction lookup | `RRN 609109325414` or `TID 2637468U` |\n"
                "| Search logs | `search for timeout` |\n"
                "| Uptime monitors | `uptime` |\n"
                "| Host CPU/memory/disk | `CPU usage` |\n"
                "| Security alerts | `security alerts` |\n"
                "| List all indices | `list indices` |\n"
                "| Custom ES\\|QL | `FROM traces-apm-* \\| STATS ...` |\n"
                "| **RabbitMQ overview** | `rabbitmq` or `rabbitmq status` |\n"
                "| **RabbitMQ connections** | `rabbitmq connections` |\n"
                "| **RabbitMQ queues** | `rabbitmq queues` |\n"
                "| **RabbitMQ node health** | `rabbitmq node health` |\n"
                "| **RabbitMQ exchanges** | `rabbitmq exchanges` |\n\n"
                "⏱ Time ranges: `last 5m`, `last 1h`, `last 6h`, `last 24h`, `last 7d`\n"
                "🧠 Add `analyze` to any query for AI root cause analysis\n")

    # ── Not a chat message → return None to continue to ELK router ──
    return None


# ══════════════════════════════════════════════════════════════
# HEALTH TIPS — proactive warnings from data
# ══════════════════════════════════════════════════════════════
def _get_health_tips(tool_name: str, data: dict) -> str:
    """Generate proactive health tips based on the data returned."""
    tips = []

    if tool_name in ("get_apm_overview", "get_slow_services", "_dashboard"):
        services = data.get("services", data.get("slow_services", []))
        for s in services:
            err = s.get("error_rate_pct", 0) or 0
            p95 = s.get("p95_latency_ms", 0) or 0
            svc = s.get("service.name", "unknown")
            if err > 5:
                tips.append(f"🔴 **{svc}** error rate at {err}% — needs immediate attention!")
            elif err > 1:
                tips.append(f"🟡 **{svc}** error rate at {err}% — worth investigating")
            if p95 > 10000:
                tips.append(f"🐌 **{svc}** P95 latency at {p95:.0f}ms — severely degraded!")
            elif p95 > 5000:
                tips.append(f"⚠ **{svc}** P95 latency at {p95:.0f}ms — above acceptable threshold")

    if tool_name == "get_uptime_status":
        for m in data.get("monitors", []):
            if m.get("last_status") == "down":
                tips.append(f"🔴 **{m.get('monitor.name', 'unknown')}** is DOWN!")

    if tool_name == "get_host_metrics":
        for h in data.get("hosts", []):
            host = h.get("host.name", "unknown")
            cpu = h.get("cpu_pct", 0) or 0
            mem = h.get("mem_pct", 0) or 0
            disk = h.get("disk_pct", 0) or 0
            if cpu > 85:
                tips.append(f"🔥 **{host}** CPU at {cpu}% — high load!")
            if mem > 90:
                tips.append(f"💾 **{host}** Memory at {mem}% — running low!")
            if disk > 90:
                tips.append(f"💿 **{host}** Disk at {disk}% — almost full!")

    if not tips:
        return ""
    return "\n\n---\n### 💡 Health Tips\n" + "\n".join(tips)


# ══════════════════════════════════════════════════════════════
# FAST INTENT ROUTER — No LLM needed, instant results
# ══════════════════════════════════════════════════════════════
def route_query(user_msg: str) -> tuple:
    """
    Match user question to the right ELK tool.
    Returns (tool_name, tool_args, result_data).
    If no match, returns (None, None, None).
    """
    msg = user_msg.upper().strip()
    original = user_msg.strip()

    # Strip friendly/filler words so "hey please show me errors" → "SHOW ME ERRORS"
    msg = re.sub(r"\b(HEY|HI|HELLO|PLEASE|THANK|THANKS|THANKYOU|THANK YOU|CAN YOU|COULD YOU|WOULD YOU|TELL ME|SHOW ME|I WANT|I NEED|I WANT TO SEE|LET ME SEE|THAT WOULD BE GREAT|OK|YES|NO|JUST|ALSO|ACTUALLY|BASICALLY|REALLY|VERY)\b", "", msg).strip()
    msg = re.sub(r"\s+", " ", msg)  # collapse multiple spaces

    # Strip "analyze/analyse" from msg for routing
    clean_msg = re.sub(r"\b(ANALYZE|ANALYSE|WHY|ROOT CAUSE|EXPLAIN)\b", "", msg).strip()

    # ── ES|QL passthrough (alert boss — raw query access) ──
    if msg.startswith("FROM "):
        try:
            send_boss_alert(AI_BOSS_EMAIL, "elastic", "Run Raw ES|QL Query",
                            "ELK User", "elk_session", f"Query: {original[:200]}")
        except Exception:
            pass
        return "run_esql", {"query": original}, elk_fetch.run_esql(original)

    # ── Time range extraction (moved before RRN so we can use it) ──
    tr_match = re.search(r"(\d+)\s*(SECONDS?|SECS?|MINUTES?|MINS?|HOURS?|HRS?|DAYS?|S|M|H|D)\b", msg)
    time_range = "1h"
    if tr_match:
        num, unit = tr_match.group(1), tr_match.group(2)[0]
        unit_map = {"S": "s", "M": "m", "H": "h", "D": "d"}
        time_range = f"{num}{unit_map.get(unit, 'h')}"

    # ── Failed/error transaction search (NOT a specific RRN lookup) ──
    # e.g. "last 5 mins failed RRN responses", "failed transactions", "show me failed RRN"
    if re.search(r"\b(FAILED|FAILURE|ERROR)\b", msg) and re.search(r"\b(RRN|TRANSACTION|TXN|RESPONSE)\b", msg):
        # Only if there's no specific numeric ID after RRN/TID/MID
        has_specific_id = re.search(r"\b(?:RRN|TID|MID)\s*[:=]?\s*(\d[\dA-Za-z]{5,})\b", msg)
        if not has_specific_id:
            return "search_events", {"query_text": "FAILURE", "time_range": time_range}, elk_fetch.search_events("FAILURE", time_range, service_name)

    # ── Transaction lookup: RRN/TID/MID + a real ID ──
    # ID must contain at least one digit (to avoid matching words like "RESPONSES", "NUMBER")
    id_match = re.search(r"\b(?:RRN|TID|MID)\s*[:=]?\s*([A-Za-z0-9]{6,})\b", msg)
    if id_match:
        val = id_match.group(1)
        if re.search(r"\d", val):  # Real IDs always have digits
            # For specific ID lookups, use wider time range (7d) unless user specified one
            txn_time = time_range if tr_match else "7d"
            return "get_transaction_details", {"search_value": val, "time_range": txn_time}, elk_fetch.get_transaction_details(val, txn_time)

    # ── (Time range already extracted above) ──

    # ── Service name extraction (multi-strategy) ──
    service_name = ""

    # Strategy 1: Check if any known service name appears (case-insensitive)
    for svc in KNOWN_SERVICES:
        if svc.upper() in msg:
            service_name = svc
            break

    # Strategy 2: "for/detail/about/of <name>" pattern — skip articles
    if not service_name:
        svc_match = re.search(
            r"(?:service|for|about|of|detail)\s+(?:a|an|the|my|any|some|all|every)\s+([A-Za-z0-9._-]+)",
            original, re.IGNORECASE,
        )
        if not svc_match:
            svc_match = re.search(
                r"(?:service|for|about|of|detail)\s+['\"]?([A-Za-z0-9._-]+)['\"]?",
                original, re.IGNORECASE,
            )
        if svc_match:
            service_name = svc_match.group(1)

    # Don't treat keywords as service names
    if service_name.upper() in KEYWORD_BLACKLIST:
        service_name = ""

    # ── Service-specific query (when service name + any data query) ──
    if service_name and any(k in clean_msg for k in [
        "DETAIL", "DEEP DIVE", "DEEP-DIVE", "BREAKDOWN", "ENDPOINT",
        "P95", "P99", "PERCENTILE", "METRIC", "APM METRIC",
        "RPM", "REQUEST", "THROUGHPUT", "LATENCY",
        "HOW IS", "SHOW", "CHECK", "GET", "TELL",
        "TRANSACTION", "PERFORMANCE", "RESPONSE", "RATE",
        "SAMPLE", "JVM", "GC", "THREAD", "HEAP",
    ]):
        return "get_service_detail", {"service_name": service_name, "time_range": time_range}, apm_fetch.get_service_detail(service_name, time_range)

    # ══════════════════════════════════════════════════════════
    # RABBITMQ — connections, queues, nodes, exchanges
    # ══════════════════════════════════════════════════════════

    # ── RabbitMQ Connections ──
    if (re.search(r"RABBIT\s*MQ", msg) or "RMQ" in msg) and any(k in msg for k in [
        "CONNECTION", "CONNECT", "HIGHEST CONNECTION", "MAX CONNECTION",
        "IDLE CONNECTION", "UNUSED CONNECTION", "DEAD CONNECTION",
        "STALE CONNECTION", "OPEN CONNECTION", "ACTIVE CONNECTION",
        "WHO IS CONNECTED", "HOW MANY CONNECTION",
    ]):
        return "get_rabbitmq_connections", {"time_range": time_range}, rabbitmq_fetch.get_rabbitmq_connections(time_range)

    # ── RabbitMQ Queues ──
    if (re.search(r"RABBIT\s*MQ", msg) or "RMQ" in msg) and any(k in msg for k in [
        "QUEUE", "HIGHEST QUEUE", "DEEPEST QUEUE", "MAX QUEUE",
        "QUEUE DEPTH", "MESSAGE DEPTH", "PENDING MESSAGE",
        "UNACKED", "UNACKNOWLEDGED", "NO CONSUMER",
        "WITHOUT CONSUMER", "CONSUMER", "STUCK QUEUE",
        "BACKLOG", "MESSAGE COUNT", "QUEUE SIZE",
        "QUEUE STATUS", "QUEUE HEALTH",
    ]):
        return "get_rabbitmq_queues", {"time_range": time_range}, rabbitmq_fetch.get_rabbitmq_queues(time_range)

    # ── RabbitMQ Exchanges ──
    if (re.search(r"RABBIT\s*MQ", msg) or "RMQ" in msg) and any(k in msg for k in [
        "EXCHANGE", "PUBLISH", "MESSAGE RATE", "ROUTING",
    ]):
        return "get_rabbitmq_exchanges", {"time_range": time_range}, rabbitmq_fetch.get_rabbitmq_exchanges(time_range)

    # ── RabbitMQ Node Health ──
    if (re.search(r"RABBIT\s*MQ", msg) or "RMQ" in msg) and any(k in msg for k in [
        "NODE", "HEALTH", "MEMORY", "DISK", "FD", "FILE DESCRIPTOR",
        "SOCKET", "ERLANG", "PROCESS", "GC", "GARBAGE",
        "MEM ALARM", "DISK ALARM", "ALARM",
    ]):
        return "get_rabbitmq_node_health", {"time_range": time_range}, rabbitmq_fetch.get_rabbitmq_node_health(time_range)

    # ── RabbitMQ Overview (general "rabbitmq" / "rmq" queries) ──
    if re.search(r"RABBIT\s*MQ|RMQ", msg):
        return "get_rabbitmq_overview", {"time_range": time_range}, rabbitmq_fetch.get_rabbitmq_overview(time_range)

    # ── CLUSTER HEALTH (dedicated — NOT dashboard, NOT list-indices) ──
    if (("CLUSTER" in msg and any(k in msg for k in ["HEALTH", "STATUS", "STATE", "CHECK"]))
        or re.search(r"HEALTH.*(?:CLUSTER|ELASTICSEARCH)", msg)
        or re.search(r"(?:CLUSTER|ELASTICSEARCH).*HEALTH", msg)
        or ("ENTIRE" in msg and "CLUSTER" in msg)):
        return "get_cluster_health", {}, elk_fetch.get_cluster_health()

    # ── CLUSTER NODES ──
    if ("CLUSTER" in msg or "ELASTICSEARCH" in msg) and any(
        k in msg for k in ["NODE", "NODES", "DATA NODE"]
    ):
        return "get_cluster_nodes", {}, elk_fetch.get_cluster_nodes()

    # ── CLUSTER SETTINGS ──
    if ("CLUSTER" in msg or "ELASTICSEARCH" in msg) and any(
        k in msg for k in ["SETTING", "CONFIG", "CONFIGURATION"]
    ):
        return "get_cluster_settings", {}, elk_fetch.get_cluster_settings()

    # ── SHARD ALLOCATION ──
    if any(k in msg for k in ["SHARD", "UNASSIGNED SHARD", "SHARD ALLOCATION",
                                "REPLICA", "PRIMARY SHARD", "RELOCATING"]):
        return "get_shard_allocation", {}, elk_fetch.get_shard_allocation()

    # ── DASHBOARD / FULL STATUS ──
    if any(k in msg for k in ["DASHBOARD", "HEALTH CHECK", "SYSTEM STATUS",
                                "FULL REPORT", "EVERYTHING",
                                "WHAT'S HAPPENING", "WHATS HAPPENING",
                                "SYSTEM HEALTH",
                                "OVERALL STATUS", "FULL STATUS",
                                "GIVE ME EVERYTHING", "SHOW EVERYTHING",
                                "HOW IS EVERYTHING", "ALL GOOD",
                                "ANY PROBLEM", "ANY ISSUE",
                                "WHAT IS GOING ON", "WHATS GOING ON",
                                "CURRENT STATE", "SIT REP",
                                "STATUS CHECK", "STATUS REPORT",
                                "HEALTH REPORT", "FULL HEALTH",
                                "COMPLETE STATUS", "COMPLETE REPORT"]):
        return "dashboard", {"time_range": time_range}, _get_dashboard(time_range)

    # ── EVENT SEARCH (transactions_sync) ──
    if any(k in msg for k in ["EVENT", "DATA_PUSHED", "DATA_INSERTED",
                                "DESTINATION", "CORRELATION",
                                "TIME_TAKEN", "API_RESPONSE",
                                "PROFILE SYNC", "SYNC STATUS",
                                "SYNC FAIL", "SYNC ERROR",
                                "PUSHED TO", "DESTINATION RESULT",
                                "DESTINATION RESPONSE", "DESTINATION FAIL",
                                "ESB_CRON", "STNI", "MMSBE",
                                "BANK CODE", "REFERENCE URL"]):
        return "search_events", {"query_text": original, "time_range": time_range}, elk_fetch.search_events(original, time_range, service_name)

    # ── SLOW SERVICES / HIGH LATENCY ──
    if (any(k in msg for k in ["SLOW", "HIGH LATENCY", "HIGH MS", "HIGHMS",
                                 "BOTTLENECK", "LATENCY SPIKE", "TAKING TIME",
                                 "TAKING LONG", "RESPONSE TIME", "SLOWER THAN",
                                 "LATENCY", "PERFORMANCE ISSUE", "PERFORMANCE PROBLEM",
                                 "DELAY", "DELAYED", "TIMEOUT", "TIMED OUT",
                                 "TOO SLOW", "TAKES FOREVER", "NOT RESPONDING",
                                 "HUNG", "HANGING", "SLUGGISH", "DEGRADED",
                                 "SLOWEST", "LATENCY ISSUE"])
        or re.search(r"WHICH.*(SLOW|HIGH|LATENCY)", msg)
        or re.search(r"(SERVICE|API|TRANSACTION).*(SLOW|HIGH MS|TAKING TIME|LONGER|LATENCY)", msg)
        or re.search(r"(SLOWER|LATENCY).*THAN", msg)):
        return "get_slow_services", {"time_range": time_range}, apm_fetch.get_slow_services(time_range)

    # ── SPIKE ──
    if any(k in msg for k in ["SPIKE", "BURST", "SURGE", "SUDDEN"]):
        return "get_apm_overview", {"time_range": time_range}, apm_fetch.get_apm_overview(time_range)

    # ── FAILED / ERRORING SERVICES ──
    if (any(k in msg for k in ["FAILED TRANSACTION", "FAILING SERVICE", "ERROR RATE",
                                 "SERVICE ERROR", "FAILING", "WHICH SERVICE FAIL",
                                 "WHICH FAIL", "WHAT FAIL", "WHAT ERROR",
                                 "ANY FAILURE", "ANY ERROR", "FAILURE RATE",
                                 "SERVICE DOWN", "SERVICE NOT WORKING",
                                 "WHICH SERVICE ERROR", "UNHEALTHY SERVICE",
                                 "PROBLEMATIC SERVICE", "BAD SERVICE"])
        or re.search(r"WHICH.*(FAIL|ERROR)", msg)
        or re.search(r"SERVICE.*(FAIL|ERROR)", msg)):
        return "get_error_services", {"time_range": time_range}, apm_fetch.get_error_services(time_range)

    # ── THROUGHPUT / RPM / TRAFFIC / API HITS / RATE ──
    if (any(k in msg for k in ["THROUGHPUT", "RPM", "TRAFFIC", "BUSIEST",
                                "REQUEST PER MINUTE", "REQUESTS PER MINUTE",
                                "HOW MANY REQUEST", "VOLUME",
                                "API HIT", "API CALL", "TOTAL HIT",
                                "TOTAL CALL", "HIT COUNT", "CALL COUNT",
                                "TPS", "TRANSACTION PER SECOND",
                                "LOAD", "PEAK LOAD", "PEAK TRAFFIC",
                                "MOST USED", "MOST CALLED", "TOP API",
                                "HIGHEST TRAFFIC", "REQUEST COUNT",
                                "HOW MUCH TRAFFIC", "CAPACITY",
                                "SEARCH RATE", "TOTAL RATE", "INDEX RATE",
                                "INDEXING RATE", "QUERY RATE"])
        or re.search(r"\bHITS?\b", msg)):
        return "get_throughput", {"time_range": time_range}, apm_fetch.get_throughput_summary(time_range)

    # ── Error Analysis ──
    if (any(k in msg for k in ["SHOW ERROR", "ERRORS", "EXCEPTION", "WHAT ERROR",
                                "TOP ERROR", "STACK TRACE", "BUG", "CRASH",
                                "BROKEN", "WHAT'S FAILING", "WHATS FAILING",
                                "NULL POINTER", "NULLPOINTER",
                                "ERROR LOG", "EXCEPTION LOG", "MOST OFTEN",
                                "HAPPENING MOST", "FREQUENT ERROR",
                                "STATUS 500", "500 ERROR", "STATUS 503",
                                "RECENT ERROR", "LATEST ERROR", "NEW ERROR",
                                "ANY ERROR", "ERROR TODAY", "ERROR LAST",
                                "WHAT WENT WRONG", "SOMETHING WRONG",
                                "CRITICAL ERROR", "FATAL ERROR",
                                "UNHANDLED EXCEPTION", "RUNTIME ERROR",
                                "ERROR SPIKE", "ERROR TREND",
                                "STATUS 502", "502 ERROR", "STATUS 504",
                                "504 ERROR", "GATEWAY TIMEOUT", "BAD GATEWAY"])
        or re.search(r"(FIND|LIST|TOP).*EXCEPTION", msg)
        or re.search(r"ERROR.*(LOG|GROUPED|GROUP BY)", msg)):
        result = elk_fetch.get_error_analysis(time_range, service_name)
        try:
            data = json.loads(result)
            if not data.get("top_errors"):
                err_svc_result = apm_fetch.get_error_services(time_range)
                err_svc_data = json.loads(err_svc_result)
                if err_svc_data.get("services"):
                    data["top_errors"] = [
                        {"service.name": s.get("service.name"), "count": s.get("error_count"),
                         "error.exception.type": "APM Error", "error.exception.message": "See dashboard for details"}
                        for s in err_svc_data["services"]
                    ]
                    result = json.dumps(data, indent=2, default=str)
        except Exception:
            pass
        return "get_error_analysis", {"time_range": time_range}, result

    # ── APM Overview ──
    if any(k in msg for k in ["APM OVERVIEW", "ALL SERVICE", "SHOW SERVICE", "ALL APM",
                                "SERVICE HEALTH", "PERFORMANCE",
                                "WHAT SERVICE", "RUNNING SERVICE",
                                "OVERVIEW", "SUMMARY", "HOW IS",
                                "APM SERVICE", "APM METRIC",
                                "TRANSACTION RATE", "SAMPLE RATE",
                                "ENVIRONMENT", "COMPARE",
                                "SERVICE LIST", "ALL RUNNING",
                                "ACTIVE SERVICE", "DEPLOYED SERVICE",
                                "HOW MANY SERVICE", "SERVICE COUNT",
                                "WHICH SERVICE", "MY SERVICE",
                                "LIST SERVICE", "PRODUCTION SERVICE"]):
        return "get_apm_overview", {"time_range": time_range}, apm_fetch.get_apm_overview(time_range)
    if re.search(r"\bSERVICES\b", msg) and not any(k in msg for k in ["ERROR", "FAIL", "SLOW", "DOWN"]):
        return "get_apm_overview", {"time_range": time_range}, apm_fetch.get_apm_overview(time_range)
    if clean_msg in ("STATUS",):
        return "get_apm_overview", {"time_range": time_range}, apm_fetch.get_apm_overview(time_range)

    # ── Uptime / Down ──
    if any(k in msg for k in ["UPTIME", "DOWN", "HEARTBEAT", "MONITOR", "SYNTHETICS",
                                "AVAILABILITY", "PING", "ALIVE",
                                "REACHABLE", "UNREACHABLE", "CONNECTIVITY",
                                "HEALTH CHECK", "IS UP", "IS DOWN",
                                "FAILED HEALTH", "DOWNTIME",
                                "NOT REACHABLE", "CANNOT REACH", "CAN'T REACH",
                                "OFFLINE", "SERVICE DOWN", "HOST DOWN",
                                "OUTAGE", "INCIDENT", "SITE DOWN"]):
        sf = "down" if any(k in msg for k in ["DOWN", "FAIL", "UNREACHABLE"]) else ""
        return "get_uptime_status", {"time_range": time_range}, apm_fetch.get_uptime_status(time_range, sf)

    # ── Host Metrics ──
    if any(k in msg for k in ["CPU", "MEMORY", "DISK", "HOST METRIC", "INFRASTRUCTURE",
                                "RESOURCE", "RAM", "MACHINE", "UTILIZATION",
                                "NODE", "SHARD", "REPLICA",
                                "SERVER LOAD", "SYSTEM RESOURCE",
                                "DISK SPACE", "DISK USAGE", "STORAGE",
                                "CPU USAGE", "CPU LOAD", "MEMORY USAGE",
                                "LOW MEMORY", "HIGH CPU", "DISK FULL",
                                "INFRA", "SERVER METRIC", "VM METRIC"]):
        hn = service_name if service_name and any(k in msg for k in ["HOST", "SERVER"]) else ""
        return "get_host_metrics", {"time_range": time_range}, apm_fetch.get_host_metrics(time_range, hn)

    # ── Security Alerts ──
    if any(k in msg for k in ["SECURITY", "ALERT", "THREAT", "ENDPOINT ALERT",
                                "SIEM", "DETECTION", "MALWARE", "INTRUSION",
                                "SUSPICIOUS", "ATTACK",
                                "BRUTE FORCE", "UNAUTHORIZED ACCESS",
                                "ANOMALY", "ABNORMAL", "UNUSUAL ACTIVITY",
                                "VULNERABILITY", "CVE", "EXPLOIT"]):
        sev = ""
        for s in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
            if s in msg:
                sev = s.lower()
                break
        return "get_security_alerts", {"time_range": time_range, "severity": sev}, elk_fetch.get_security_alerts(time_range, sev)

    # ── Log Search ──
    # Guard: skip if "SEARCH" is part of compound phrases like "SEARCH RATE", "SEARCH QUERY"
    _is_search_compound = re.search(r"SEARCH\s+(RATE|VOLUME|COUNT|THROUGHPUT|CAPACITY)", msg)
    if not _is_search_compound and any(k in msg for k in [
                                "SEARCH FOR", "FIND ", "GREP ", "LOOK FOR",
                                "SEARCH LOG", "LOG SEARCH",
                                "FILTER", "AGGREGATE",
                                "SHOW LOG", "DISPLAY LOG", "GET LOG",
                                "TAIL LOG", "CHECK LOG",
                                "ANY LOG", "RECENT LOG", "LATEST LOG"]):
        search_match = re.search(r"(?:SEARCH|FIND|GREP|LOOK FOR)\s+(?:FOR\s+)?['\"]?(.+?)['\"]?$", msg)
        query_text = search_match.group(1).strip() if search_match else original
        query_text = re.sub(r"\s*LAST\s+\d+\s*(S|M|H|D)\w*", "", query_text).strip()
        query_text = re.sub(r"\s*ANALYZE$", "", query_text).strip()
        ll = ""
        for level in ["ERROR", "WARN", "INFO", "DEBUG"]:
            if level in msg and level != query_text.upper():
                ll = level
                break
        return "search_logs", {"query_text": query_text}, elk_fetch.search_logs(query_text, time_range, ll, service_name)

    # ── List Indices ──
    if any(k in msg for k in ["LIST INDIC", "LIST_INDIC", "SHOW INDIC", "ALL INDIC",
                                "WHAT DATA", "WHAT INDIC", "LIST INDI", "INDICES",
                                "DATA SOURCE", "DATA STORE", "WHAT INDEX",
                                "SHOW INDEX", "ALL INDEX", "INDEX LIST",
                                "DATA STREAM", "WHAT DATA DO WE HAVE",
                                "AVAILABLE DATA", "CATALOG",
                                "DOCUMENT INDEXED", "DOCS INDEXED",
                                "NUMBER OF DOCUMENT", "DOC COUNT",
                                "HOW MANY DOCUMENT", "HOW MANY DOC"]):
        f = ""
        for kw in ["APM", "LOG", "FILEBEAT", "HEARTBEAT", "METRIC", "ALERT",
                    "TRANSACTION", "ZIPKIN", "ONBOARD"]:
            if kw in msg:
                f = kw.lower()
                break
        return "list_indices", {"filter": f}, elk_fetch.list_indices(f)

    # ── "APM" alone ──
    if "APM" in msg:
        return "get_apm_overview", {"time_range": time_range}, apm_fetch.get_apm_overview(time_range)

    # ── Log catch-all ──
    if any(k in msg for k in ["LOG", "TRACE", "WARNING", "WARN", "DEBUG", "INFO LOG"]):
        return "search_logs", {"query_text": original}, elk_fetch.search_logs(original, time_range, "", service_name)

    return None, None, None


def _get_dashboard(time_range: str) -> str:
    """Multi-tool dashboard: APM + uptime + errors in one call."""
    dashboard = {"time_range": time_range, "sections": {}}
    try:
        apm_data = json.loads(apm_fetch.get_apm_overview(time_range))
        dashboard["sections"]["apm"] = apm_data
    except Exception:
        dashboard["sections"]["apm"] = {"error": "APM unavailable"}
    try:
        uptime_data = json.loads(apm_fetch.get_uptime_status(time_range))
        dashboard["sections"]["uptime"] = uptime_data
    except Exception:
        dashboard["sections"]["uptime"] = {"error": "Uptime unavailable"}
    try:
        error_data = json.loads(elk_fetch.get_error_analysis(time_range))
        seen = set()
        unique_errors = []
        for e in error_data.get("top_errors", []):
            key = (e.get("service.name", ""), str(e.get("error.exception.message", ""))[:80])
            if key not in seen:
                seen.add(key)
                unique_errors.append(e)
        error_data["top_errors"] = unique_errors
        dashboard["sections"]["errors"] = error_data
    except Exception:
        dashboard["sections"]["errors"] = {"error": "Error analysis unavailable"}
    return json.dumps(dashboard, indent=2, default=str)


# ══════════════════════════════════════════════════════════════
# MARKDOWN FORMATTER — convert tool JSON → readable tables
# ══════════════════════════════════════════════════════════════
def _fmt_ms(val):
    if val is None:
        return "N/A"
    return f"{float(val):.1f}ms"

def _fmt_num(val):
    if val is None:
        return "N/A"
    return f"{int(float(val)):,}"


def _guess_error_cause(error_type: str, message: str) -> str:
    """Guess probable cause from error type and message."""
    et = (error_type + " " + message).upper()
    if "ORA-06502" in et: return "DB column size mismatch"
    if "ORA-12899" in et: return "Data too large for DB column"
    if "ORA-" in et: return "Oracle DB error"
    if "PKIX" in et or "CERTPATH" in et or "SSL" in et: return "SSL certificate not trusted"
    if "SOCKET" in et and "TIMEOUT" in et: return "Connection timeout to downstream"
    if "SOCKET" in et and "CLOSED" in et: return "Connection forcibly closed"
    if "CONNECT" in et and "TIMEOUT" in et: return "Downstream service unreachable"
    if "CONNECT" in et and "REFUSED" in et: return "Downstream port not listening"
    if "NULLPOINTER" in et or "NULL" in et: return "Missing/null data in code"
    if "DUPLICATE" in et or "ALREADY PROCESSED" in et: return "Duplicate transaction replay"
    if "INVALID_TID" in et: return "Terminal ID not registered"
    if "HOSTNAME" in et and "WRONG" in et: return "SSL hostname mismatch"
    if "OUTOFMEMORY" in et: return "JVM heap exhausted"
    if "CLASSNOTFOUND" in et: return "Missing dependency/jar"
    return ""


def format_as_markdown(tool_name: str, raw_json: str) -> str:
    """Convert tool JSON results to readable markdown."""
    try:
        data = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return str(raw_json)

    if "error" in data:
        return f"**Error:** {data['error']}\n\n**Hint:** {data.get('hint', 'Check your query.')}"

    md = ""

    # ── APM Overview ──
    if tool_name == "get_apm_overview":
        services = data.get("services", [])
        md += f"### APM Overview (last {data.get('time_range', '1h')})\n"
        md += f"**{data.get('service_count', 0)} services found**\n\n"
        md += "| Service | Type | Avg Latency | P95 Latency | Requests | Error Rate | RPM |\n"
        md += "| :--- | :--- | ---: | ---: | ---: | ---: | ---: |\n"
        for s in services[:30]:
            md += (f"| `{s.get('service.name', 'N/A')}` "
                   f"| {s.get('transaction.type', 'N/A')} "
                   f"| {_fmt_ms(s.get('avg_latency_ms'))} "
                   f"| {_fmt_ms(s.get('p95_latency_ms'))} "
                   f"| {_fmt_num(s.get('total_requests'))} "
                   f"| {s.get('error_rate_pct', 0)}% "
                   f"| {_fmt_num(s.get('throughput_rpm'))} |\n")
        return md

    # ── Slow Services ──
    if tool_name == "get_slow_services":
        slow = data.get("slow_services", [])
        all_svcs = data.get("all_services", [])
        threshold = data.get("threshold_ms", 100)
        md += f"### 🐢 Slow Services (last {data.get('time_range', '1h')})\n"
        md += f"**{data.get('slow_count', 0)} slow (P95 > {threshold}ms) out of {data.get('total_services', 0)} services**\n\n"
        if slow:
            md += "| ⚠ Service | Type | Avg | P95 | P99 | Requests | Error% |\n"
            md += "| :--- | :--- | ---: | ---: | ---: | ---: | ---: |\n"
            for s in slow[:20]:
                md += (f"| 🔴 `{s.get('service.name', 'N/A')}` "
                       f"| {s.get('transaction.type', 'N/A')} "
                       f"| {_fmt_ms(s.get('avg_latency_ms'))} "
                       f"| **{_fmt_ms(s.get('p95_latency_ms'))}** "
                       f"| {_fmt_ms(s.get('p99_latency_ms'))} "
                       f"| {_fmt_num(s.get('total_requests'))} "
                       f"| {s.get('error_rate_pct', 0)}% |\n")
        else:
            md += "✅ **All services are fast** (P95 < 100ms)\n\n"
        fast = [s for s in all_svcs if (s.get("p95_latency_ms") or 0) <= threshold]
        if fast:
            md += f"\n**Fast services ({len(fast)}):** "
            md += ", ".join(f"`{s.get('service.name', '?')}`" for s in fast[:10])
            md += "\n"
        return md

    # ── Error Services ──
    if tool_name == "get_error_services":
        svcs = data.get("services", [])
        md += f"### ❌ Services with Errors (last {data.get('time_range', '1h')})\n"
        md += f"**{data.get('services_with_errors', 0)} services have errors**\n\n"
        if svcs:
            md += "| Service | Error Count |\n"
            md += "| :--- | ---: |\n"
            for s in svcs[:20]:
                count = s.get('error_count', 0) or 0
                icon = "🔴" if count > 100 else "🟡" if count > 10 else "🟢"
                md += f"| {icon} `{s.get('service.name', 'N/A')}` | **{_fmt_num(count)}** |\n"
        else:
            md += "✅ **No services have errors**\n"
        return md

    # ── Throughput / RPM ──
    if tool_name == "get_throughput":
        svcs = data.get("services", [])
        md += f"### 📈 Throughput (last {data.get('time_range', '1h')})\n"
        md += f"**Total: {data.get('total_rpm', 0)} RPM across {data.get('total_services', 0)} services**\n\n"
        md += "| Service | Requests | RPM | Avg Latency |\n"
        md += "| :--- | ---: | ---: | ---: |\n"
        for s in svcs[:20]:
            md += (f"| `{s.get('service.name', 'N/A')}` "
                   f"| {_fmt_num(s.get('total_requests'))} "
                   f"| {s.get('rpm', 0)} "
                   f"| {_fmt_ms(s.get('avg_latency_ms'))} |\n")
        return md

    # ── Service Detail ──
    if tool_name == "get_service_detail":
        txns = data.get("transactions", [])
        md += f"### Service: `{data.get('service', '')}` (last {data.get('time_range', '1h')})\n\n"
        md += "| Transaction | Count | Avg | P50 | P95 | P99 | Error% |\n"
        md += "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |\n"
        for t in txns[:30]:
            md += (f"| `{(t.get('transaction.name') or 'N/A')[:50]}` "
                   f"| {_fmt_num(t.get('count'))} "
                   f"| {t.get('avg_ms') or 0}ms "
                   f"| {t.get('p50_ms') or 0}ms "
                   f"| {t.get('p95_ms') or 0}ms "
                   f"| {t.get('p99_ms') or 0}ms "
                   f"| {t.get('error_rate_pct') or 0}% |\n")
        return md

    # ── Transaction Details ──
    if tool_name == "get_transaction_details":
        search_val = data.get("search_value", "?")
        total = data.get("total_found", 0)
        tr = data.get("time_range", "24h")
        txns = data.get("transactions", [data]) if "transactions" in data else [data]
        md += f"### 💳 Transaction Lookup: `{search_val}` — last {tr} ({total} result{'s' if total != 1 else ''})\n\n"
        for i, t in enumerate(txns, 1):
            status = t.get("status", "UNKNOWN")
            status_icon = "🔴 FAILURE" if status == "FAILURE" else "🟢 SUCCESS"
            md += f"**Record {i} — {status_icon}**\n\n"
            md += "| Field | Value |\n| :--- | :--- |\n"
            md += f"| **Status** | **{status_icon}** |\n"
            md += f"| **Application** | `{t.get('application', 'N/A')}` |\n"
            md += f"| **Destination** | `{t.get('destination', 'N/A')}` |\n"
            dest_result = t.get("destination_result", "N/A")
            dr_icon = "❌" if dest_result == "EXCEPTION" else "📤"
            md += f"| **Destination Result** | {dr_icon} `{dest_result}` |\n"
            md += f"| **Event** | `{t.get('event', 'N/A')}` |\n"
            err_reason = t.get("error_reason", "")
            if err_reason:
                md += f"| **Error Reason** | ⚠️ `{err_reason[:150]}` |\n"
            md += f"| **RRN** | `{t.get('rrn', 'N/A')}` |\n"
            md += f"| **TID** | `{t.get('tid', 'N/A')}` |\n"
            md += f"| **MID** | `{t.get('mid', 'N/A')}` |\n"
            db = t.get("db_response", "N/A")
            if db and db != "N/A":
                is_db_err = any(k in db.upper() for k in ["ORA-", "EXCEPTION", "ERROR", "FAIL", "TIMEOUT", "REFUSED", "NULL"])
                db_icon = "❌" if is_db_err else "✅"
                md += f"| **DB Response** | {db_icon} `{db[:150]}` |\n"
            elif status == "FAILURE":
                snippet = (t.get("message_snippet") or "")
                _err_m = re.search(r"((?:java\.\w+\.)?\w*Exception[:\s][^\]\[\n]{0,120}|ORA-\d+[^\]\[\n]{0,120})", snippet)
                if _err_m:
                    md += f"| **Error** | ❌ `{_err_m.group(1).strip()[:150]}` |\n"
            md += f"| **Timestamp** | `{t.get('timestamp', 'N/A')}` |\n"
            srv = t.get("server_name", "N/A")
            if srv and srv != "N/A":
                md += f"| **Server** | `{srv}` (`{t.get('server_ip', '')}`) |\n"
            ref = t.get("reference_url", "N/A")
            if ref and ref != "N/A":
                md += f"| **Reference URL** | `{ref[:80]}` |\n"
            corr = t.get("correlation_id", "N/A")
            if corr and corr != "N/A":
                md += f"| **Correlation ID** | `{corr}` |\n"
            bank = t.get("bank_code", "")
            if bank:
                md += f"| **Bank Code** | `{bank}` |\n"
            md += "\n"
            if status == "FAILURE":
                snippet = (t.get("message_snippet") or "")[:300]
                if snippet:
                    md += f"<details><summary>📋 Raw Log</summary>\n\n```\n{snippet}\n```\n</details>\n\n"
        return md

    # ── Uptime ──
    if tool_name == "get_uptime_status":
        monitors = data.get("monitors", [])
        md += f"### Uptime Status (last {data.get('time_range', '10m')})\n"
        md += f"**{data.get('total_monitors', 0)} monitors, {data.get('down_count', 0)} down**\n\n"
        md += "| Status | Monitor | URL | Availability | Avg Response |\n"
        md += "| :--- | :--- | :--- | ---: | ---: |\n"
        for m in monitors[:30]:
            icon = "🔴" if m.get("last_status") == "down" else "🟢"
            md += (f"| {icon} | `{m.get('monitor.name') or 'N/A'}` "
                   f"| {(m.get('url.full') or 'N/A')[:40]} "
                   f"| {m.get('availability_pct') or 0}% "
                   f"| {m.get('avg_response_ms') or 0}ms |\n")
        return md

    # ── Host Metrics ──
    if tool_name == "get_host_metrics":
        hosts = data.get("hosts", [])
        md += f"### Host Metrics (last {data.get('time_range', '15m')})\n\n"
        md += "| Host | CPU% | Memory% | Mem Used GB | Disk% |\n"
        md += "| :--- | ---: | ---: | ---: | ---: |\n"
        for h in hosts[:30]:
            md += (f"| `{h.get('host.name', 'N/A')}` "
                   f"| {h.get('cpu_pct', 0)}% "
                   f"| {h.get('mem_pct', 0)}% "
                   f"| {h.get('mem_used_gb', 0)} GB "
                   f"| {h.get('disk_pct', 0)}% |\n")
        return md

    # ── Security Alerts ──
    if tool_name == "get_security_alerts":
        md += f"### Security Alerts (last {data.get('time_range', '24h')})\n"
        md += f"**Total: {data.get('total_alerts', 0)}**\n\n"
        sev = data.get("by_severity", {})
        if sev:
            md += "**By Severity:** " + ", ".join(f"{k}: {v}" for k, v in sev.items()) + "\n\n"
        rules = data.get("top_rules", {})
        if rules:
            md += "**Top Rules:**\n"
            for rule, cnt in list(rules.items())[:10]:
                md += f"- {rule}: {cnt}\n"
            md += "\n"
        alerts = data.get("recent_alerts", [])
        if alerts:
            md += "| Time | Severity | Rule | Host |\n| :--- | :--- | :--- | :--- |\n"
            for a in alerts[:15]:
                md += (f"| {(a.get('@timestamp') or 'N/A')[:19]} "
                       f"| {a.get('kibana.alert.severity') or 'N/A'} "
                       f"| {(a.get('kibana.alert.rule.name') or 'N/A')[:40]} "
                       f"| {a.get('host.name') or 'N/A'} |\n")
        return md

    # ── Error Analysis ──
    if tool_name == "get_error_analysis":
        errors = data.get("top_errors", [])
        total_errors = sum(e.get("count", 0) or 0 for e in errors)
        services_affected = len(set(e.get("service.name", "") for e in errors if e.get("service.name")))
        md += f"### ❌ Error Analysis (last {data.get('time_range', '1h')}, service: {data.get('service', 'all')})\n"
        md += f"**{total_errors:,} total errors across {services_affected} services**\n\n"
        if errors:
            md += "| Count | Service | Error Type | Message | Possible Cause |\n"
            md += "| ---: | :--- | :--- | :--- | :--- |\n"
            for e in errors[:25]:
                msg = str(e.get('error.exception.message', 'N/A'))[:50]
                etype = str(e.get('error.exception.type', 'N/A'))
                cause = _guess_error_cause(etype, msg)
                icon = "🔴" if (e.get('count', 0) or 0) > 100 else "🟡"
                md += (f"| {icon} **{e.get('count', 0)}** "
                       f"| `{e.get('service.name', 'N/A')}` "
                       f"| `{etype}` "
                       f"| {msg} "
                       f"| {cause} |\n")
        else:
            md += "✅ **No errors found in this period**\n"
        return md

    # ── Event Search ──
    if tool_name == "search_events":
        events = data.get("events", [])
        md += f"### 📋 Transaction Events (last {data.get('time_range', '1h')})\n"
        md += f"**{data.get('total_matches', 0)} total, showing {data.get('returned', 0)}"
        if data.get('error_count', 0):
            md += f" | 🔴 {data['error_count']} errors"
        md += "**\n"
        if data.get("applications"):
            md += f"\n**Applications:** {', '.join(f'`{a}`' for a in data['applications'])}\n"
        if data.get("event_types"):
            md += f"**Event Types:** {', '.join(f'`{e}`' for e in data['event_types'])}\n"
        md += "\n"
        if events:
            md += "| Time | Status | Application | Event | Destination | RRN | Time(ms) | Response |\n"
            md += "| :--- | :--- | :--- | :--- | :--- | :--- | ---: | :--- |\n"
            for ev in events[:25]:
                ts = str(ev.get("timestamp", ""))[:19]
                icon = "🔴" if ev["status"] == "ERROR" else "🟢"
                resp = ev.get("db_response") or ev.get("api_response") or ""
                resp = resp[:40]
                md += (f"| {ts} "
                       f"| {icon} {ev['status']} "
                       f"| `{ev.get('application', 'N/A')}` "
                       f"| {ev.get('event', 'N/A')} "
                       f"| {ev.get('destination', 'N/A')} "
                       f"| {ev.get('rrn', '')} "
                       f"| {ev.get('time_taken_ms', '')} "
                       f"| {resp} |\n")
        else:
            md += "No events found.\n"
        return md

    # ── List Indices ──
    if tool_name == "list_indices":
        indices = data.get("indices", [])
        md += f"### Elasticsearch Indices ({data.get('total', 0)} total)\n\n"
        md += "| Index | Docs | Size | Health |\n"
        md += "| :--- | ---: | ---: | :--- |\n"
        for idx in indices[:40]:
            md += (f"| `{idx.get('index', 'N/A')}` "
                   f"| {idx.get('docs', 0)} "
                   f"| {idx.get('size', 'N/A')} "
                   f"| {idx.get('health', 'N/A')} |\n")
        return md

    # ── Log Search ──
    if tool_name == "search_logs":
        logs = data.get("logs", [])
        md += f"### Log Search: `{data.get('query', '')}` (last {data.get('time_range', '1h')})\n"
        md += f"**{data.get('total_matches', 0)} matches, showing {data.get('returned', 0)}**\n\n"
        for log in logs[:20]:
            ts = str(log.get("@timestamp", ""))[:19]
            level = log.get("log.level", "")
            svc = log.get("service.name", "")
            msg = str(log.get("message", log.get("error.message", "")))[:150]
            md += f"- `{ts}` **{level}** `{svc}`: {msg}\n"
        return md

    # ── ES|QL / Raw Search ──
    if tool_name in ("run_esql", "run_search"):
        results = data.get("results", [])
        md += f"**{data.get('rows', data.get('total', len(results)))} results**\n\n"
        if results:
            keys = list(results[0].keys())[:8]
            md += "| " + " | ".join(keys) + " |\n"
            md += "| " + " | ".join(["---"] * len(keys)) + " |\n"
            for r in results[:30]:
                md += "| " + " | ".join(str(r.get(k, ""))[:30] for k in keys) + " |\n"
        return md

    # ── Dashboard ──
    if tool_name == "dashboard":
        sections = data.get("sections", {})
        tr = data.get("time_range", "1h")
        md = f"## 📊 System Dashboard (last {tr})\n\n"
        apm = sections.get("apm", {})
        if "error" not in apm:
            svcs = apm.get("services", [])
            md += f"### APM — {apm.get('service_count', 0)} services\n\n"
            md += "| Service | Avg | P95 | Requests | Error% |\n| :--- | ---: | ---: | ---: | ---: |\n"
            for s in svcs[:15]:
                md += (f"| `{s.get('service.name', 'N/A')}` | {_fmt_ms(s.get('avg_latency_ms'))} "
                       f"| {_fmt_ms(s.get('p95_latency_ms'))} | {_fmt_num(s.get('total_requests'))} "
                       f"| {s.get('error_rate_pct', 0)}% |\n")
        else:
            md += f"### APM — ⚠ {apm.get('error', 'unavailable')}\n\n"
        up = sections.get("uptime", {})
        if "error" not in up:
            md += f"\n### Heartbeat — {up.get('total_monitors', 0)} monitors, {up.get('down_count', 0)} down\n\n"
            monitors = up.get("monitors", [])
            if monitors:
                md += "| Status | Monitor | Availability |\n| :--- | :--- | ---: |\n"
                for m in monitors[:10]:
                    icon = "🔴" if m.get("last_status") == "down" else "🟢"
                    md += f"| {icon} | `{m.get('monitor.name', 'N/A')}` | {m.get('availability_pct', 0)}% |\n"
        err = sections.get("errors", {})
        if "error" not in err:
            errs = err.get("top_errors", [])
            if errs:
                md += f"\n### Top Errors ({len(errs)} types)\n\n"
                md += "| Count | Service | Error |\n| ---: | :--- | :--- |\n"
                for e in errs[:10]:
                    md += f"| {e.get('count', 0)} | `{e.get('service.name', 'N/A')}` | {str(e.get('error.exception.message', 'N/A'))[:50]} |\n"
            else:
                md += "\n### ✅ No errors in this period\n"
        return md

    # ── RabbitMQ Overview ──
    if tool_name == "get_rabbitmq_overview":
        nodes = data.get("nodes", [])
        tr = data.get('time_range', '15m')
        dp = data.get('data_points_in_window', 0)
        md += f"### 🐰 RabbitMQ Overview (last {tr})\n"
        md += f"**{data.get('node_count', 0)} nodes | {data.get('total_connections', 0)} connections | {data.get('total_queues', 0)} queues | {_fmt_num(dp)} data points**\n\n"
        if nodes:
            md += f"| Node | Host | Uptime | Memory | Mem Δ ({tr}) | FD Used | Sockets | Disk Free | GC Δ ({tr}) |\n"
            md += f"| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |\n"
            for n in nodes[:20]:
                mem_str = f"{n.get('mem_used_mb', 0)} / {n.get('mem_limit_mb', 0)} MB"
                fd_str = f"{n.get('fd_used', 0)} / {n.get('fd_total', 0)}"
                sock_str = f"{n.get('sockets_used', 0)} / {n.get('sockets_total', 0)}"
                mem_d = n.get('mem_delta_mb', 0)
                mem_d_str = f"+{mem_d} MB" if mem_d > 0 else (f"{mem_d} MB" if mem_d < 0 else "—")
                gc_d = n.get('gc_delta', 0)
                gc_d_str = f"+{_fmt_num(gc_d)}" if gc_d > 0 else "—"
                md += (f"| `{n.get('node', 'N/A')}` "
                       f"| {n.get('host', 'N/A')} "
                       f"| {n.get('uptime_days', 0)}d "
                       f"| {mem_str} "
                       f"| {mem_d_str} "
                       f"| {fd_str} "
                       f"| {sock_str} "
                       f"| {n.get('disk_free_mb', 0)} MB "
                       f"| {gc_d_str} |\n")
        return md

    # ── RabbitMQ Connections ──
    if tool_name == "get_rabbitmq_connections":
        conns = data.get("connections_by_channels", [])
        idle = data.get("idle_connections", [])
        users = data.get("users_summary", [])
        vhosts = data.get("vhosts_summary", [])
        tr = data.get("time_range", "15m")
        md += f"### 🐰 RabbitMQ Connections (last {tr})\n"
        md += f"**{data.get('total_connections', 0)} total | {data.get('idle_count', 0)} idle/unused**\n\n"

        # Per-user summary
        if users:
            md += "#### 👤 Connections per User\n\n"
            md += "| User | Connections | Channels | VHosts | Traffic Sent Δ | Traffic Recv Δ |\n"
            md += "| :--- | ---: | ---: | :--- | ---: | ---: |\n"
            for u in users:
                vlist = ", ".join(u.get("vhosts", ["/"])[:3])
                md += (f"| **{u.get('user', 'N/A')}** "
                       f"| {u.get('connections', 0)} "
                       f"| {u.get('total_channels', 0)} "
                       f"| `{vlist}` "
                       f"| +{u.get('traffic_sent_mb', 0)} MB "
                       f"| +{u.get('traffic_received_mb', 0)} MB |\n")
            md += "\n"

        # Per-vhost summary
        if vhosts and len(vhosts) > 1:
            md += "#### 🏠 Connections per VHost\n\n"
            md += "| VHost | Connections | Channels |\n"
            md += "| :--- | ---: | ---: |\n"
            for v in vhosts:
                md += f"| `{v.get('vhost', '/')}` | {v.get('connections', 0)} | {v.get('channels', 0)} |\n"
            md += "\n"

        if conns:
            md += "#### 📊 Connections by Channel Count (highest first)\n\n"
            md += f"| Connection | User | VHost | Channels | State | Sent | Received | Traffic Δ ({tr}) | Peer |\n"
            md += f"| :--- | :--- | :--- | ---: | :--- | ---: | ---: | ---: | :--- |\n"
            for c in conns[:20]:
                icon = "🟢" if c.get("state") == "running" else "🔴"
                ds = c.get("delta_sent_mb", 0)
                dr = c.get("delta_received_mb", 0)
                delta_str = f"+{ds}/{dr} MB" if (ds > 0 or dr > 0) else "🔸 no traffic"
                md += (f"| `{c.get('name', 'N/A')[:40]}` "
                       f"| {c.get('user', 'N/A')} "
                       f"| `{c.get('vhost', '/')}` "
                       f"| **{c.get('channels', 0)}** "
                       f"| {icon} {c.get('state', '?')} "
                       f"| {c.get('sent_mb', 0)} MB "
                       f"| {c.get('received_mb', 0)} MB "
                       f"| {delta_str} "
                       f"| {c.get('peer_host', 'N/A')}:{c.get('peer_port', '')} |\n")
        if idle:
            md += f"\n#### ⚠ Idle/Unused Connections ({len(idle)})\n\n"
            md += "| Connection | User | VHost | State | Channels | Sent | Received |\n"
            md += "| :--- | :--- | :--- | :--- | ---: | ---: | ---: |\n"
            for c in idle[:15]:
                md += (f"| `{c.get('name', 'N/A')[:40]}` "
                       f"| {c.get('user', 'N/A')} "
                       f"| `{c.get('vhost', '/')}` "
                       f"| 🔴 {c.get('state', '?')} "
                       f"| {c.get('channels', 0)} "
                       f"| {c.get('sent_mb', 0)} MB "
                       f"| {c.get('received_mb', 0)} MB |\n")
        return md

    # ── RabbitMQ Queues ──
    if tool_name == "get_rabbitmq_queues":
        by_depth = data.get("queues_by_depth", [])
        no_consumer = data.get("no_consumer_queues", [])
        high_unacked = data.get("high_unacked_queues", [])
        tr = data.get('time_range', '15m')
        md += f"### 🐰 RabbitMQ Queues (last {tr})\n"
        md += f"**{data.get('total_queues', 0)} total | {data.get('queues_without_consumers', 0)} no consumers | {data.get('queues_with_unacked', 0)} with unacked**\n\n"
        if by_depth:
            md += "#### 📊 Queues by Depth (highest first)\n\n"
            md += f"| Queue | VHost | Node | Messages | Ready | Unacked | Δ ({tr}) | Consumers | Memory |\n"
            md += f"| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |\n"
            for q in by_depth[:20]:
                icon = "🔴" if q.get("messages_total", 0) > 1000 else "🟡" if q.get("messages_total", 0) > 100 else "🟢"
                dm = q.get('delta_msgs', 0)
                delta_str = f"+{dm}" if dm > 0 else (f"{dm}" if dm < 0 else "—")
                md += (f"| {icon} `{q.get('name', 'N/A')}` "
                       f"| `{q.get('vhost', '/')}` "
                       f"| {q.get('node', 'N/A')[-20:]} "
                       f"| **{_fmt_num(q.get('messages_total'))}** "
                       f"| {_fmt_num(q.get('messages_ready'))} "
                       f"| {_fmt_num(q.get('messages_unacked'))} "
                       f"| {delta_str} "
                       f"| {q.get('consumers', 0)} "
                       f"| {q.get('memory_mb', 0)} MB |\n")
        if no_consumer:
            md += f"\n#### ⚠ Queues Without Consumers ({len(no_consumer)})\n\n"
            md += "| Queue | Messages | State |\n"
            md += "| :--- | ---: | :--- |\n"
            for q in no_consumer[:15]:
                md += (f"| 🔴 `{q.get('name', 'N/A')}` "
                       f"| {_fmt_num(q.get('messages_total'))} "
                       f"| {q.get('state', '?')} |\n")
        if high_unacked:
            md += f"\n#### ⚠ High Unacknowledged Messages ({len(high_unacked)})\n\n"
            md += "| Queue | Unacked | Total | Consumers |\n"
            md += "| :--- | ---: | ---: | ---: |\n"
            for q in high_unacked[:15]:
                md += (f"| 🟡 `{q.get('name', 'N/A')}` "
                       f"| **{_fmt_num(q.get('messages_unacked'))}** "
                       f"| {_fmt_num(q.get('messages_total'))} "
                       f"| {q.get('consumers', 0)} |\n")
        return md

    # ── RabbitMQ Node Health ──
    if tool_name == "get_rabbitmq_node_health":
        nodes = data.get("nodes", [])
        tr = data.get('time_range', '15m')
        md += f"### 🐰 RabbitMQ Node Health (last {tr})\n"
        md += f"**{data.get('node_count', 0)} nodes**\n\n"
        for n in nodes[:10]:
            node_name = n.get("node", "unknown")
            md += f"#### Node: `{node_name}` (Host: {n.get('host', 'N/A')}, Uptime: {n.get('uptime_days', 0)} days)\n\n"
            md += f"| Metric | Used | Total | Usage% | Δ ({tr}) | Status |\n"
            md += f"| :--- | ---: | ---: | ---: | ---: | :--- |\n"
            # Memory
            mem_pct = n.get("mem_pct", 0)
            mem_icon = "🔴" if mem_pct > 80 else "🟡" if mem_pct > 60 else "🟢"
            alarm = " ⚠ ALARM" if n.get("mem_alarm") else ""
            mem_d = n.get('mem_delta_mb', 0)
            mem_delta_str = f"+{mem_d} MB" if mem_d > 0 else (f"{mem_d} MB" if mem_d < 0 else "—")
            md += f"| **Memory** | {n.get('mem_used_mb', 0)} MB | {n.get('mem_limit_mb', 0)} MB | {mem_pct}% | {mem_delta_str} | {mem_icon}{alarm} |\n"
            # Disk
            md += f"| **Disk Free** | {n.get('disk_free_gb', 0)} GB | — | — | — | {'🟢' if n.get('disk_free_gb', 0) > 1 else '🔴'} |\n"
            # FD
            fd_pct = n.get("fd_pct", 0)
            fd_icon = "🔴" if fd_pct > 80 else "🟡" if fd_pct > 60 else "🟢"
            fd_d = n.get('fd_delta', 0)
            fd_delta_str = f"+{fd_d}" if fd_d > 0 else (str(fd_d) if fd_d < 0 else "—")
            md += f"| **File Descriptors** | {n.get('fd_used', 0)} | {n.get('fd_total', 0)} | {fd_pct}% | {fd_delta_str} | {fd_icon} |\n"
            # Sockets
            sock_pct = n.get("sockets_pct", 0)
            sock_icon = "🔴" if sock_pct > 80 else "🟡" if sock_pct > 60 else "🟢"
            sock_d = n.get('sockets_delta', 0)
            sock_delta_str = f"+{sock_d}" if sock_d > 0 else (str(sock_d) if sock_d < 0 else "—")
            md += f"| **Sockets** | {n.get('sockets_used', 0)} | {n.get('sockets_total', 0)} | {sock_pct}% | {sock_delta_str} | {sock_icon} |\n"
            # Erlang processes
            proc_pct = n.get("proc_pct", 0)
            proc_icon = "🔴" if proc_pct > 80 else "🟡" if proc_pct > 60 else "🟢"
            proc_d = n.get('proc_delta', 0)
            proc_delta_str = f"+{proc_d}" if proc_d > 0 else (str(proc_d) if proc_d < 0 else "—")
            md += f"| **Erlang Procs** | {n.get('proc_used', 0)} | {n.get('proc_total', 0)} | {proc_pct}% | {proc_delta_str} | {proc_icon} |\n"
            gc_d = n.get('gc_delta', 0)
            io_r = n.get('io_read_delta_mb', 0)
            io_w = n.get('io_write_delta_mb', 0)
            md += f"\n**GC:** {_fmt_num(n.get('gc_count'))} total (+{gc_d} in {tr}) | **IO Δ:** read +{io_r} MB / write +{io_w} MB | **Run Queue:** {n.get('run_queue', 0)}\n\n"
        return md

    # ── RabbitMQ Exchanges ──
    if tool_name == "get_rabbitmq_exchanges":
        exchanges = data.get("exchanges", [])
        tr = data.get('time_range', '15m')
        md += f"### 🐰 RabbitMQ Exchanges (last {tr})\n"
        md += f"**{data.get('total_exchanges', 0)} exchanges**\n\n"
        if exchanges:
            md += f"| Exchange | Type | Durable | Msgs In | Msgs Out | Δ In ({tr}) | Δ Out ({tr}) |\n"
            md += f"| :--- | :--- | :--- | ---: | ---: | ---: | ---: |\n"
            for ex in exchanges[:25]:
                di = ex.get('delta_publish_in', 0)
                do = ex.get('delta_publish_out', 0)
                di_str = f"+{_fmt_num(di)}" if di > 0 else "—"
                do_str = f"+{_fmt_num(do)}" if do > 0 else "—"
                md += (f"| `{ex.get('name', '(default)')}` "
                       f"| {ex.get('type', 'N/A')} "
                       f"| {'✅' if ex.get('durable') else '❌'} "
                       f"| {_fmt_num(ex.get('messages_publish_in'))} "
                       f"| {_fmt_num(ex.get('messages_publish_out'))} "
                       f"| {di_str} "
                       f"| {do_str} |\n")
        return md

    # ── Cluster Health ──
    if tool_name == "get_cluster_health":
        status = data.get("status", "unknown")
        icon = "🟢" if status == "green" else "🟡" if status == "yellow" else "🔴"
        md += f"### {icon} Elasticsearch Cluster Health\n\n"
        md += f"| Metric | Value |\n| :--- | :--- |\n"
        md += f"| **Cluster** | `{data.get('cluster_name', 'N/A')}` |\n"
        md += f"| **Status** | **{icon} {status.upper()}** |\n"
        md += f"| **Nodes** | {data.get('number_of_nodes', 0)} (data: {data.get('number_of_data_nodes', 0)}) |\n"
        md += f"| **Active Shards** | {data.get('active_shards', 0)} (primary: {data.get('active_primary_shards', 0)}) |\n"
        unassigned = data.get('unassigned_shards', 0)
        md += f"| **Unassigned Shards** | {'🔴 ' if unassigned > 0 else ''}{unassigned} |\n"
        md += f"| **Relocating Shards** | {data.get('relocating_shards', 0)} |\n"
        md += f"| **Initializing Shards** | {data.get('initializing_shards', 0)} |\n"
        md += f"| **Pending Tasks** | {data.get('pending_tasks', 0)} |\n"
        md += f"| **Active Shards %** | {data.get('active_shards_percent', 0)}% |\n"
        md += f"| **Total Indices** | {data.get('indices_count', 0)} |\n"
        total_docs = data.get('total_docs', 0)
        md += f"| **Total Documents** | {total_docs:,} |\n"
        store_bytes = data.get('total_store_size', 0)
        store_gb = round(store_bytes / (1024**3), 2) if store_bytes else 0
        md += f"| **Total Store Size** | {store_gb} GB |\n"
        return md

    # ── Cluster Settings ──
    if tool_name == "get_cluster_settings":
        persistent = data.get("persistent", {})
        transient = data.get("transient", {})
        md += "### ⚙️ Elasticsearch Cluster Settings\n\n"
        if persistent:
            md += "#### Persistent Settings\n\n"
            md += "| Setting | Value |\n| :--- | :--- |\n"
            for k, v in persistent.items():
                md += f"| `{k}` | `{v}` |\n"
            md += "\n"
        else:
            md += "**Persistent:** No custom persistent settings configured.\n\n"
        if transient:
            md += "#### Transient Settings\n\n"
            md += "| Setting | Value |\n| :--- | :--- |\n"
            for k, v in transient.items():
                md += f"| `{k}` | `{v}` |\n"
            md += "\n"
        else:
            md += "**Transient:** No transient settings configured.\n\n"
        return md

    # ── Cluster Nodes ──
    if tool_name == "get_cluster_nodes":
        nodes = data.get("nodes", [])
        md += f"### 🖥️ Elasticsearch Cluster Nodes ({data.get('node_count', 0)} nodes)\n\n"
        md += "| Node | IP | Roles | Master | Heap% | RAM% | CPU% | Load(1m) | Disk Used% | JDK |\n"
        md += "| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |\n"
        for n in nodes[:30]:
            master_icon = "⭐" if n.get("is_master") else ""
            md += (f"| `{n.get('name', 'N/A')}` "
                   f"| {n.get('ip', 'N/A')} "
                   f"| {n.get('roles', 'N/A')} "
                   f"| {master_icon} "
                   f"| {n.get('heap_percent', 'N/A')}% "
                   f"| {n.get('ram_percent', 'N/A')}% "
                   f"| {n.get('cpu_percent', 'N/A')}% "
                   f"| {n.get('load_1m', 'N/A')} "
                   f"| {n.get('disk_used_percent', 'N/A')}% "
                   f"| {n.get('jdk', 'N/A')} |\n")
        return md

    # ── Shard Allocation ──
    if tool_name == "get_shard_allocation":
        total = data.get("total_shards", 0)
        unassigned = data.get("unassigned_count", 0)
        md += f"### 🔀 Shard Allocation ({total} total, {unassigned} unassigned)\n\n"
        if unassigned > 0:
            md += f"#### ⚠ Unassigned Shards ({unassigned})\n\n"
            md += "| Index | Shard | Type | Reason |\n| :--- | :--- | :--- | :--- |\n"
            for s in data.get("unassigned_shards", [])[:30]:
                md += (f"| `{s.get('index', 'N/A')}` "
                       f"| {s.get('shard', 'N/A')} "
                       f"| {s.get('type', 'N/A')} "
                       f"| {s.get('reason', 'N/A')} |\n")
            md += "\n"
        shards = data.get("all_shards", [])
        if shards:
            md += "#### All Shards (first 100)\n\n"
            md += "| Index | Shard | Type | State | Docs | Size | Node |\n"
            md += "| :--- | :--- | :--- | :--- | ---: | ---: | :--- |\n"
            for s in shards[:100]:
                state = s.get('state', 'N/A')
                icon = "🟢" if state == "STARTED" else "🔴" if state == "UNASSIGNED" else "🟡"
                md += (f"| `{s.get('index', 'N/A')}` "
                       f"| {s.get('shard', 'N/A')} "
                       f"| {s.get('type', 'N/A')} "
                       f"| {icon} {state} "
                       f"| {s.get('docs', 'N/A')} "
                       f"| {s.get('size', 'N/A')} "
                       f"| {s.get('node', 'N/A')} |\n")
        return md

    # Fallback
    return f"```json\n{json.dumps(data, indent=2, default=str)[:2000]}\n```"


# ══════════════════════════════════════════════════════════════
# AUTO INSIGHTS — smart observations, no LLM needed
# ══════════════════════════════════════════════════════════════
def _get_quick_insights(tool_name: str, raw_json: str) -> str:
    """Generate brief professional observations from data."""
    try:
        data = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return ""
    if "error" in data:
        return ""

    insights = []

    if tool_name == "get_slow_services":
        slow = data.get("slow_services", [])
        total = data.get("total_services", 0)
        if slow:
            worst = slow[0]
            insights.append(f"**{worst.get('service.name', '?')}** is the primary bottleneck with P95 latency "
                            f"of {_fmt_ms(worst.get('p95_latency_ms'))} — {len(slow)} of {total} services "
                            "are exceeding the 100ms threshold.")
            for s in slow[:3]:
                p95 = s.get('p95_latency_ms', 0) or 0
                p99 = s.get('p99_latency_ms', 0) or 0
                if p99 > p95 * 5 and p99 > 1000:
                    insights.append(f"**{s.get('service.name', '?')}** shows significant P99/P95 divergence "
                                    f"({_fmt_ms(p99)} vs {_fmt_ms(p95)}) — indicative of intermittent spikes, "
                                    "possibly GC pauses or connection pool saturation.")
                    break
            errs = [s for s in slow if (s.get('error_rate_pct', 0) or 0) > 0]
            if errs:
                insights.append(f"{len(errs)} slow service(s) also have active errors — recommend prioritizing these.")
        else:
            insights.append("All services are responding within acceptable latency thresholds — looking healthy.")

    elif tool_name == "get_apm_overview":
        services = data.get("services", [])
        if services:
            high_err = [s for s in services if (s.get('error_rate_pct', 0) or 0) > 1]
            high_lat = [s for s in services if (s.get('p95_latency_ms', 0) or 0) > 5000]
            if high_err:
                insights.append(f"{len(high_err)} service(s) have error rates above 1% — notably "
                                f"`{high_err[0].get('service.name', '?')}` at {high_err[0].get('error_rate_pct', 0)}%.")
            if high_lat:
                insights.append(f"{len(high_lat)} service(s) with P95 latency exceeding 5 seconds — "
                                f"`{high_lat[0].get('service.name', '?')}` leads at {_fmt_ms(high_lat[0].get('p95_latency_ms'))}.")
            if not high_err and not high_lat:
                insights.append(f"All {len(services)} services are performing within normal parameters — no immediate concerns.")

    elif tool_name == "get_transaction_details":
        txns = data.get("transactions", [data]) if "transactions" in data else [data]
        total = len(txns)
        failures = [t for t in txns if t.get("status") == "FAILURE"]
        successes = total - len(failures)
        if failures:
            f0 = failures[0]
            insights.append(f"{successes} of {total} records completed successfully. "
                            f"{len(failures)} failure(s) detected on destination "
                            f"`{f0.get('destination', 'unknown')}` with event `{f0.get('event', 'EXCEPTION')}`.")
            for f in failures:
                db = f.get("db_response", "")
                if db and any(k in str(db).upper() for k in ["ORA-", "EXCEPTION"]):
                    insights.append(f"Database-layer error detected: `{str(db)[:80]}` — this warrants immediate attention.")
                    break
        else:
            insights.append(f"All {total} records completed successfully — transaction processed without issues.")
            dests = set(t.get("destination", "") for t in txns if t.get("destination"))
            if dests:
                insights.append(f"Data successfully pushed to: {', '.join(f'`{d}`' for d in dests)}.")

    elif tool_name == "get_error_analysis":
        errors = data.get("top_errors", [])
        if errors:
            total_errs = sum(e.get("count", 0) or 0 for e in errors)
            top = errors[0]
            insights.append(f"{total_errs:,} total errors detected. Top contributor: "
                            f"`{top.get('service.name', '?')}` with `{top.get('error.exception.type', 'Unknown')}` "
                            f"({top.get('count', 0)} occurrences).")
            ora = [e for e in errors if "ORA-" in str(e.get("error.exception.message", "")).upper()]
            if ora:
                insights.append(f"{len(ora)} Oracle database error type(s) detected — verify stored procedures and data integrity.")
        else:
            insights.append("No errors recorded in this timeframe — your services are running clean.")

    elif tool_name == "get_error_services":
        svcs = data.get("services", [])
        if svcs:
            worst = svcs[0]
            insights.append(f"`{worst.get('service.name', '?')}` leads with {_fmt_num(worst.get('error_count'))} errors. "
                            f"{len(svcs)} service(s) reporting errors overall.")
        else:
            insights.append("No services are reporting errors — everything looks stable.")

    elif tool_name == "get_uptime_status":
        down = data.get("down_count", 0)
        total_mon = data.get("total_monitors", 0)
        if down > 0:
            insights.append(f"⚠ {down} of {total_mon} monitors are currently DOWN — service availability may be impacted.")
        else:
            insights.append(f"All {total_mon} monitors are UP — infrastructure availability is healthy.")

    elif tool_name == "get_host_metrics":
        hosts = data.get("hosts", [])
        high_cpu = [h for h in hosts if (h.get("cpu_pct", 0) or 0) > 80]
        high_mem = [h for h in hosts if (h.get("mem_pct", 0) or 0) > 85]
        high_disk = [h for h in hosts if (h.get("disk_pct", 0) or 0) > 90]
        if high_cpu or high_mem or high_disk:
            if high_cpu:
                insights.append(f"{len(high_cpu)} host(s) with CPU >80% — `{high_cpu[0].get('host.name', '?')}` at {high_cpu[0].get('cpu_pct', 0)}%.")
            if high_mem:
                insights.append(f"{len(high_mem)} host(s) with memory >85% — potential OOM risk.")
            if high_disk:
                insights.append(f"{len(high_disk)} host(s) with disk >90% — log rotation or cleanup recommended.")
        else:
            insights.append("All hosts are within normal resource utilization — no resource pressure detected.")

    elif tool_name == "get_throughput":
        svcs = data.get("services", [])
        total_rpm = data.get("total_rpm", 0)
        if svcs:
            top = svcs[0]
            insights.append(f"Total cluster throughput: {total_rpm} RPM. `{top.get('service.name', '?')}` "
                            f"handles the highest volume at {top.get('rpm', 0)} RPM.")

    elif tool_name == "get_service_detail":
        txns = data.get("transactions", [])
        svc = data.get("service", "unknown")
        if txns:
            high_err = [t for t in txns if (t.get("error_rate_pct", 0) or 0) > 1]
            high_lat = [t for t in txns if (t.get("p95_ms", 0) or 0) > 2000]
            if high_err:
                insights.append(f"`{svc}` has {len(high_err)} endpoint(s) with error rates above 1% — "
                                f"most affected: `{(high_err[0].get('transaction.name') or 'N/A')[:40]}` "
                                f"at {high_err[0].get('error_rate_pct', 0)}%.")
            if high_lat:
                insights.append(f"{len(high_lat)} endpoint(s) exceed 2s P95 latency — investigate "
                                f"`{(high_lat[0].get('transaction.name') or 'N/A')[:40]}` first.")
            if not high_err and not high_lat:
                insights.append(f"`{svc}` is performing well across all {len(txns)} endpoints — no red flags.")

    elif tool_name == "search_events":
        error_count = data.get("error_count", 0)
        total_ev = data.get("total_matches", 0)
        if error_count > 0 and total_ev > 0:
            pct = (error_count / max(total_ev, 1)) * 100
            insights.append(f"{error_count} errors out of {total_ev} events ({pct:.1f}% failure rate) — "
                            "worth investigating the failing transactions.")
        elif total_ev > 0:
            insights.append(f"All {total_ev} events completed successfully — no failures detected.")

    elif tool_name == "dashboard":
        sections = data.get("sections", {})
        issues = []
        apm = sections.get("apm", {})
        if "error" not in apm:
            err_svcs = [s for s in apm.get("services", []) if (s.get("error_rate_pct", 0) or 0) > 1]
            if err_svcs:
                issues.append(f"{len(err_svcs)} service(s) with elevated error rates")
        up = sections.get("uptime", {})
        if "error" not in up and up.get("down_count", 0) > 0:
            issues.append(f"{up['down_count']} monitor(s) DOWN")
        errs = sections.get("errors", {})
        if "error" not in errs and errs.get("top_errors"):
            issues.append(f"{len(errs['top_errors'])} error type(s) active")
        if issues:
            insights.append(f"Key observations: {'; '.join(issues)}. Recommend addressing these in priority order.")
        else:
            insights.append("Dashboard looks healthy — all systems operating within expected parameters.")

    elif tool_name == "get_rabbitmq_overview":
        nodes = data.get("nodes", [])
        total_conn = data.get("total_connections", 0)
        total_q = data.get("total_queues", 0)
        insights.append(f"RabbitMQ cluster: {len(nodes)} node(s), {total_conn} connections, {total_q} queues.")
        for n in nodes:
            mem_limit = n.get("mem_limit_mb", 1)
            if mem_limit > 0 and n.get("mem_used_mb", 0) / mem_limit > 0.8:
                insights.append(f"⚠ Node `{n.get('node', '?')}` memory usage at {n.get('mem_used_mb', 0)}/{mem_limit} MB — approaching limit!")

    elif tool_name == "get_rabbitmq_connections":
        total = data.get("total_connections", 0)
        idle_count = data.get("idle_count", 0)
        if idle_count > 0:
            pct = round(idle_count * 100 / max(total, 1), 1)
            insights.append(f"⚠ {idle_count} of {total} connections ({pct}%) are idle/unused — these waste resources and should be reviewed.")
        top = data.get("connections_by_channels", [])
        if top:
            insights.append(f"Highest channel count: `{top[0].get('name', '?')[:30]}` with {top[0].get('channels', 0)} channels.")
        # Per-user alerts
        users = data.get("users_summary", [])
        for u in users:
            if u.get("connections", 0) > 10:
                insights.append(f"⚠ User **{u.get('user')}** has {u['connections']} connections / {u.get('total_channels', 0)} channels — may need connection pooling.")
            if u.get("traffic_sent_mb", 0) == 0 and u.get("traffic_received_mb", 0) == 0 and u.get("connections", 0) > 2:
                insights.append(f"🔸 User **{u.get('user')}** has {u['connections']} connections but zero traffic — investigate stale connections.")

    elif tool_name == "get_rabbitmq_queues":
        no_cons = data.get("queues_without_consumers", 0)
        unacked = data.get("queues_with_unacked", 0)
        by_depth = data.get("queues_by_depth", [])
        if by_depth and by_depth[0].get("messages_total", 0) > 0:
            insights.append(f"Deepest queue: `{by_depth[0].get('name', '?')}` with {_fmt_num(by_depth[0].get('messages_total'))} messages.")
        if no_cons > 0:
            insights.append(f"⚠ {no_cons} queue(s) have NO consumers — messages are accumulating with nobody processing them!")
        if unacked > 0:
            insights.append(f"⚠ {unacked} queue(s) have unacknowledged messages — consumers may be stuck or slow.")

    elif tool_name == "get_rabbitmq_node_health":
        for n in data.get("nodes", []):
            name = n.get("node", "?")
            if n.get("mem_pct", 0) > 80:
                insights.append(f"🔴 Node `{name}` memory at {n['mem_pct']}% — risk of memory alarm!")
            if n.get("fd_pct", 0) > 80:
                insights.append(f"🔴 Node `{name}` file descriptors at {n['fd_pct']}% — may reject new connections!")
            if n.get("sockets_pct", 0) > 80:
                insights.append(f"🔴 Node `{name}` sockets at {n['sockets_pct']}% — connection limit approaching!")
            if n.get("run_queue", 0) > 10:
                insights.append(f"⚠ Node `{name}` Erlang run queue at {n['run_queue']} — CPU contention!")
        if not any("🔴" in i or "⚠" in i for i in insights):
            insights.append("All RabbitMQ nodes are healthy — resource usage within normal limits.")

    elif tool_name == "get_rabbitmq_exchanges":
        exchanges = data.get("exchanges", [])
        if exchanges:
            active = [e for e in exchanges if (e.get("messages_publish_in", 0) or 0) > 0]
            insights.append(f"{len(active)} of {len(exchanges)} exchanges have active traffic.")

    if not insights:
        return ""

    section = "\n\n---\n### 💡 Observations\n"
    for ins in insights:
        section += f"- {ins}\n"
    section += "\n*For deeper AI-powered root cause investigation, add `analyze` to your query.*"
    return section


def _get_followup_suggestions(tool_name: str, tool_args: dict, data: dict = None) -> str:
    """Suggest relevant next queries based on what the user just asked."""
    suggestions = []
    data = data or {}

    if tool_name == "get_apm_overview":
        suggestions = [
            "`slow services` — see which services have high P95 latency",
            "`errors last 1h` — check what's failing across the cluster",
            "`detail for <service>` — deep-dive into a specific service",
        ]
    elif tool_name == "get_slow_services":
        # Dynamic: pick the slowest service from actual data
        slow_svc = "<service>"
        try:
            slow_list = data.get("slow_services", [])
            if slow_list:
                slow_svc = slow_list[0].get("service.name", "<service>")
        except Exception:
            pass
        suggestions = [
            f"`detail for {slow_svc}` — investigate the slowest service endpoints",
            "`errors last 1h` — check if slow services also have errors",
            "`host metrics` — check if infrastructure is under pressure",
        ]
    elif tool_name == "get_error_analysis":
        # Dynamic: pick top erroring service from data
        top_err_svc = "ServiceA"
        try:
            errs = data.get("top_errors", [])
            if errs:
                top_err_svc = errs[0].get("service.name", top_err_svc)
        except Exception:
            pass
        suggestions = [
            f"`search for {data.get('top_errors', [{}])[0].get('error.exception.type', 'ORA-06502') if data.get('top_errors') else 'ORA-06502'}` — find the actual log entries for top errors",
            f"`detail for {top_err_svc}` — deep-dive the most erroring service",
            "`dashboard` — see the overall system picture",
        ]
    elif tool_name == "get_service_detail":
        svc = tool_args.get("service_name", "")
        suggestions = [
            f"`errors for {svc}` — see error details for this service" if svc else "`errors` — check errors",
            "`slow services` — compare with other services",
            f"`search for {svc}` — search raw logs" if svc else "`search logs` — search raw logs",
        ]
    elif tool_name == "get_transaction_details":
        suggestions = [
            "`errors last 1h` — check if failing transactions are part of a pattern",
            "`show all services` — see overall service health",
            "`events last 30m` — see recent transaction flow events",
        ]
    elif tool_name == "get_uptime_status":
        suggestions = [
            "`host metrics` — check CPU/memory/disk on hosts",
            "`dashboard` — full system overview",
        ]
    elif tool_name == "get_host_metrics":
        suggestions = [
            "`slow services` — check if resource pressure is causing latency",
            "`uptime` — verify service availability",
        ]
    elif tool_name == "dashboard":
        suggestions = [
            "`slow services` — drill into latency issues",
            "`errors last 1h` — investigate error details",
            "`detail for <service>` — deep dive a specific service",
        ]
    elif tool_name == "get_rabbitmq_overview":
        suggestions = [
            "`rabbitmq connections` — see all connections with channel counts",
            "`rabbitmq queues` — check queue depths and consumers",
            "`rabbitmq node health` — memory, disk, FD usage per node",
        ]
    elif tool_name == "get_rabbitmq_connections":
        suggestions = [
            "`rabbitmq queues` — check if idle connections correlate with empty queues",
            "`rabbitmq node health` — check socket/FD pressure from connections",
            "`rabbitmq overview` — see the full cluster picture",
        ]
    elif tool_name == "get_rabbitmq_queues":
        suggestions = [
            "`rabbitmq connections` — check if consumers are connected",
            "`rabbitmq exchanges` — see message routing and publish rates",
            "`rabbitmq node health` — check memory pressure from deep queues",
        ]
    elif tool_name == "get_rabbitmq_node_health":
        suggestions = [
            "`rabbitmq connections` — check if too many connections cause resource pressure",
            "`rabbitmq queues` — check queue depths that may cause memory usage",
            "`host metrics` — compare with OS-level CPU/memory/disk",
        ]
    elif tool_name == "get_rabbitmq_exchanges":
        suggestions = [
            "`rabbitmq queues` — see where messages are landing",
            "`rabbitmq connections` — check producer/consumer connections",
            "`rabbitmq overview` — full cluster status",
        ]

    if not suggestions:
        return ""

    result = "\n\n---\n### 🔗 What's Next?\n"
    for s in suggestions[:3]:
        result += f"- {s}\n"
    return result


# ══════════════════════════════════════════════════════════════
# ANALYSIS PROMPTS — for Ollama root cause analysis
# ══════════════════════════════════════════════════════════════
SYSTEM_PROMPT = """You are an ELK stack expert assistant connected to a live Elasticsearch cluster.

CRITICAL RULES:
1. ALWAYS use the available tools to fetch real data — NEVER guess or fabricate metrics.
2. When asked about services, logs, uptime, metrics, or transactions — call the appropriate tool FIRST.
3. Format results as readable markdown tables.
4. Always mention the time range used.
5. If a tool returns an error, tell the user what went wrong.

Available tools:
- list_indices: List all indices
- get_apm_overview: All services with latency, throughput, error rate
- get_service_detail: Deep-dive one service
- search_logs: Search logs by keyword, trace ID, error
- get_uptime_status: Heartbeat/uptime monitors
- get_host_metrics: CPU, memory, disk per host
- get_security_alerts: Security/endpoint alerts
- run_esql: Raw ES|QL queries
- run_search: Raw Query DSL
- get_error_analysis: Top errors/exceptions
- get_transaction_details: Lookup transaction by RRN/TID/MID
"""

SRE_ANALYSIS_PROMPT = """You are a Senior SRE analyzing production Elasticsearch data for a payment/banking system.

RULES:
- Be BRIEF: 3-5 bullet points max
- Focus on ABNORMAL patterns and root causes
- For errors: identify the ACTUAL root cause (ORA = Oracle DB issue, timeout = network/load, NPE = code bug, connection refused = service down)
- For latency: compare P95 vs avg — big gap means intermittent issues, not constant degradation
- For transactions: check if failure is in DB layer (ORA errors), API layer (HTTP errors), or application logic
- Give SPECIFIC actionable advice, not generic "investigate further"

FORMAT:
**Severity:** CRITICAL / HIGH / MEDIUM / LOW / HEALTHY
**Root Cause:** [one-line root cause]
**Findings:**
- [specific finding with numbers]
- [pattern or correlation noticed]
- [impact assessment]
**Action:** [specific fix or investigation step]
**Check:** [specific Kibana/ES query or service to check next]

COMMON ROOT CAUSES in this system:
- ORA-06502/ORA-01403: Oracle DB data type mismatch or no data found — check stored procedures
- Connection refused/timeout: Downstream service is down or overloaded
- High P95 with normal avg: Intermittent GC pauses or connection pool exhaustion
- Spike in error rate: Recent deployment or config change
- All services slow: Infrastructure issue (network, disk I/O, memory pressure)

If everything looks healthy, just say: ✅ All services healthy — no issues detected."""


def _get_analysis_prompt(tool_name: str, raw_result: str, user_msg: str) -> str:
    """Build a focused analysis prompt based on the tool and result."""
    try:
        data = json.loads(raw_result)
    except (json.JSONDecodeError, TypeError):
        return None
    if "error" in data:
        return None
    if tool_name == "list_indices":
        return None
    if tool_name == "run_esql" and data.get("rows", 0) == 0:
        return None
    if tool_name == "search_logs" and data.get("total_matches", 0) == 0:
        return None

    if tool_name == "get_transaction_details":
        txns = data.get("transactions", [data]) if "transactions" in data else [data]
        lines = [f"Transaction lookup for: {data.get('search_value', 'unknown')}",
                 f"Found: {len(txns)} records\n"]
        for i, t in enumerate(txns, 1):
            lines.append(f"Record {i}:")
            lines.append(f"  Status: {t.get('status', 'UNKNOWN')}")
            lines.append(f"  Application: {t.get('application', 'N/A')}")
            lines.append(f"  Event: {t.get('event', 'N/A')}")
            lines.append(f"  RRN: {t.get('rrn', 'N/A')}, TID: {t.get('tid', 'N/A')}, MID: {t.get('mid', 'N/A')}")
            lines.append(f"  DB Response: {t.get('db_response', 'N/A')}")
            lines.append(f"  Timestamp: {t.get('timestamp', 'N/A')}")
            snippet = (t.get("message_snippet") or "")[:200]
            if snippet:
                lines.append(f"  Log snippet: {snippet}")
            lines.append("")
        summary = "\n".join(lines)
        return (f"Analyze this payment transaction. For EACH record, identify:\n"
                f"1. Did it SUCCEED or FAIL? Why?\n"
                f"2. What was the flow? (which system pushed data where)\n"
                f"3. Any errors in DB_RESPONSE?\n"
                f"4. Overall verdict for this RRN\n\n{summary}")

    if tool_name == "get_apm_overview":
        svcs = data.get("services", [])
        lines = [f"APM Overview: {data.get('service_count', 0)} services\n"]
        for s in svcs[:15]:
            err = s.get("error_rate_pct", 0) or 0
            p95 = s.get("p95_latency_ms", 0) or 0
            flag = " ⚠" if err > 1 or p95 > 5000 else ""
            lines.append(f"  {s.get('service.name', '?')}: avg={s.get('avg_latency_ms', 0):.0f}ms, "
                         f"p95={p95:.0f}ms, requests={s.get('total_requests', 0)}, "
                         f"error_rate={err}%{flag}")
        return f"Analyze these APM services. Flag any with high error rates (>1%) or high P95 latency (>5000ms):\n\n" + "\n".join(lines)

    if tool_name == "get_slow_services":
        slow = data.get("slow_services", [])
        if not slow:
            return None
        lines = [f"SLOW services (P95 > {data.get('threshold_ms', 100)}ms):\n"]
        for s in slow[:10]:
            lines.append(f"  {s.get('service.name', '?')}: P95={s.get('p95_latency_ms', 0)}ms, "
                         f"P99={s.get('p99_latency_ms', 0)}ms, avg={s.get('avg_latency_ms', 0)}ms, "
                         f"requests={s.get('total_requests', 0)}")
        return "Identify root causes for these slow services and recommend fixes:\n\n" + "\n".join(lines)

    if tool_name == "get_error_services":
        svcs = data.get("services", [])
        if not svcs:
            return None
        lines = ["Services with errors:\n"]
        for s in svcs[:10]:
            lines.append(f"  {s.get('service.name', '?')}: {s.get('error_count', 0)} errors")
        return "Analyze which services have the most errors and what might be causing them:\n\n" + "\n".join(lines)

    if tool_name == "get_throughput":
        svcs = data.get("services", [])
        lines = [f"Throughput: {data.get('total_rpm', 0)} total RPM across {data.get('total_services', 0)} services\n"]
        for s in svcs[:10]:
            lines.append(f"  {s.get('service.name', '?')}: {s.get('rpm', 0)} RPM, {s.get('total_requests', 0)} requests, avg={s.get('avg_latency_ms', 0)}ms")
        return "Analyze this traffic pattern. Flag any unusually high or low throughput:\n\n" + "\n".join(lines)

    if tool_name == "dashboard":
        sections = data.get("sections", {})
        lines = ["System Dashboard:\n"]
        apm = sections.get("apm", {})
        if "error" not in apm:
            lines.append(f"APM: {apm.get('service_count', 0)} services")
            for s in apm.get("services", [])[:5]:
                lines.append(f"  {s.get('service.name', '?')}: p95={s.get('p95_latency_ms', 0):.0f}ms, err={s.get('error_rate_pct', 0)}%")
        err = sections.get("errors", {})
        if "error" not in err:
            for e in err.get("top_errors", [])[:5]:
                lines.append(f"  ERROR: {e.get('service.name', '?')} - {str(e.get('error.exception.message', ''))[:60]} (count={e.get('count', 0)})")
        return "Analyze this system dashboard. Prioritize critical issues:\n\n" + "\n".join(lines)

    if tool_name == "get_service_detail":
        svc = data.get("service", "unknown")
        txns = data.get("transactions", [])
        lines = [f"Service: {svc}\n"]
        for t in txns[:10]:
            lines.append(f"  {t.get('transaction.name', '?')}: count={t.get('count', 0)}, "
                         f"avg={t.get('avg_ms', 0)}ms, p95={t.get('p95_ms', 0)}ms, "
                         f"p99={t.get('p99_ms', 0)}ms, error_rate={t.get('error_rate_pct', 0)}%")
        return f"Analyze service '{svc}'. Flag slow endpoints (p95>2000ms) and high error rates:\n\n" + "\n".join(lines)

    if tool_name == "get_uptime_status":
        down = data.get("down_count", 0)
        if down == 0:
            return None
        monitors = data.get("monitors", [])
        lines = [f"Uptime: {data.get('total_monitors', 0)} monitors, {down} DOWN\n"]
        for m in monitors[:10]:
            lines.append(f"  {m.get('monitor.name', '?')}: status={m.get('last_status', '?')}, "
                         f"availability={m.get('availability_pct', 0)}%")
        return "These monitors are DOWN. Analyze impact and suggest fixes:\n\n" + "\n".join(lines)

    if tool_name == "get_host_metrics":
        hosts = data.get("hosts", [])
        lines = ["Host Metrics:\n"]
        for h in hosts[:10]:
            lines.append(f"  {h.get('host.name', '?')}: CPU={h.get('cpu_pct', 0)}%, "
                         f"Memory={h.get('mem_pct', 0)}%, Disk={h.get('disk_pct', 0)}%")
        return "Check host metrics. Flag CPU>80%, Memory>85%, Disk>90%:\n\n" + "\n".join(lines)

    if tool_name == "get_security_alerts":
        total = data.get("total_alerts", 0)
        if total == 0:
            return None
        lines = [f"Security Alerts: {total} total"]
        sev = data.get("by_severity", {})
        if sev:
            lines.append(f"By severity: {sev}")
        for a in data.get("recent_alerts", [])[:5]:
            lines.append(f"  {a.get('kibana.alert.rule.name', '?')} - severity={a.get('kibana.alert.severity', '?')}")
        return "Analyze these security alerts. Prioritize by severity:\n\n" + "\n".join(lines)

    if tool_name == "get_error_analysis":
        errors = data.get("top_errors", [])
        if not errors:
            return None
        lines = ["Top Errors:\n"]
        for e in errors[:10]:
            lines.append(f"  {e.get('service.name', '?')}: {e.get('error.exception.type', '?')} - "
                         f"{str(e.get('error.exception.message', ''))[:80]} (count={e.get('count', 0)})")
        return "Analyze these errors. Group by root cause and suggest fixes:\n\n" + "\n".join(lines)

    if tool_name == "search_logs":
        logs = data.get("logs", [])
        lines = [f"Log search results for '{data.get('query', '')}': {data.get('total_matches', 0)} matches\n"]
        for log in logs[:10]:
            msg = str(log.get("message", ""))[:150]
            lines.append(f"  [{log.get('@timestamp', '')[:19]}] {log.get('log.level', '')} {log.get('service.name', '')}: {msg}")
        return f"Analyze these log entries:\n\n" + "\n".join(lines)

    if tool_name == "search_events":
        events = data.get("events", [])
        error_count = data.get("error_count", 0)
        if not events:
            return None
        lines = [f"Transaction Events: {data.get('total_matches', 0)} total, {error_count} errors\n"]
        for ev in events[:10]:
            lines.append(f"  [{ev.get('timestamp', '')[:19]}] {ev.get('status', '?')} "
                         f"app={ev.get('application', '?')} event={ev.get('event', '?')} "
                         f"dest={ev.get('destination', '?')} rrn={ev.get('rrn', '')} "
                         f"time={ev.get('time_taken_ms', '')}ms")
            if ev.get("db_response"):
                lines.append(f"    DB: {ev['db_response'][:80]}")
            if ev.get("api_response"):
                lines.append(f"    API: {ev['api_response'][:80]}")
        return "Analyze these transaction events. Identify failures and root causes:\n\n" + "\n".join(lines)

    return None
