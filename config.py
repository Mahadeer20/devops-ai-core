"""
config.py — DevOps AI Core — Unified Configuration
=====================================================
All URLs, ports, credentials, and constants for ALL modules.
Change settings here — every module imports from this file.

Override any value via environment variables:
  export ES_URL=https://your-elk:9200
  export JENKINS_URL=http://your-jenkins:8080
  export JIRA_URL=https://your-jira.atlassian.net
  python main.py
"""

import os

# ═══════════════════════════════════════════════════════════════
#  ELASTICSEARCH
# ═══════════════════════════════════════════════════════════════
ES_URL      = os.environ.get("ES_URL", "https://your-elasticsearch-host:9200")
ES_USER     = os.environ.get("ES_USER", "elastic")
ES_PASSWORD = os.environ.get("ES_PASSWORD", "YOUR_ES_PASSWORD")

# ═══════════════════════════════════════════════════════════════
#  JENKINS
# ═══════════════════════════════════════════════════════════════
JENKINS_URL   = os.environ.get("JENKINS_URL", "http://your-jenkins-host:8080")
# Jenkins user/token provided by user at runtime — ephemeral session only

# ═══════════════════════════════════════════════════════════════
#  CORPORATE PROXY (required for Jira/Confluence access)
# ═══════════════════════════════════════════════════════════════
# Set via environment or edit default here.
# Format: http://host:port  (e.g., http://your-proxy-host:8080)
# Set to "" to disable proxy.
CORPORATE_PROXY = os.environ.get("HTTPS_PROXY",
                  os.environ.get("HTTP_PROXY",
                  os.environ.get("CORPORATE_PROXY", "http://your-proxy-host:8080")))

# Jenkins-specific proxy (empty = no proxy, Jenkins is internal)
JENKINS_PROXY = os.environ.get("JENKINS_PROXY", "")

# ═══════════════════════════════════════════════════════════════
#  SSL / TLS SETTINGS
# ═══════════════════════════════════════════════════════════════
# Set to False to skip SSL certificate verification (self-signed / corporate certs)
SSL_VERIFY = os.environ.get("SSL_VERIFY", "false").lower() in ("true", "1", "yes")

# Connection timeout (seconds) for external services (Jira, Confluence)
EXTERNAL_TIMEOUT = int(os.environ.get("EXTERNAL_TIMEOUT", "45"))

# Connection timeout (seconds) for internal services (Jenkins, ELK)
INTERNAL_TIMEOUT = int(os.environ.get("INTERNAL_TIMEOUT", "30"))

# ═══════════════════════════════════════════════════════════════
#  JIRA  (user creds via session auth — NOT stored here)
# ═══════════════════════════════════════════════════════════════
JIRA_URL = os.environ.get("JIRA_URL", "https://your-jira-instance.atlassian.net")
# Username/password provided by user at runtime — ephemeral session only

# ═══════════════════════════════════════════════════════════════
#  CONFLUENCE  (user creds via session auth — NOT stored here)
# ═══════════════════════════════════════════════════════════════
CONFLUENCE_URL = os.environ.get("CONFLUENCE_URL", "https://your-confluence-instance.atlassian.net")
# Username/password provided by user at runtime — ephemeral session only

# ═══════════════════════════════════════════════════════════════
#  OLLAMA LLM — 3 models, each optimised for its role
#
#  Available on server (ollama list):
#    qwen2.5:7b        4.7 GB  — native tool/function calling (MCP agents)
#    Mcp-llama:latest   4.7 GB  — Qwen2.5-7B + SRE system prompt (deep analysis)
#    phi3-devops:latest 2.2 GB  — lightweight, fast summaries & fallback
# ═══════════════════════════════════════════════════════════════
OLLAMA_URL      = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL    = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")             # primary — tool calling & MCP agents
ANALYSIS_MODEL  = os.environ.get("ANALYSIS_MODEL", "Mcp-llama:latest")     # deep SRE analysis (baked-in system prompt)
FAST_MODEL      = os.environ.get("FAST_MODEL", "phi3-devops:latest")       # fast fallback — 2.2 GB, quick responses

# ═══════════════════════════════════════════════════════════════
#  SERVER PORTS
# ═══════════════════════════════════════════════════════════════
API_PORT = int(os.environ.get("API_PORT", "50000"))       # Main DevOps API
MCP_PORT = int(os.environ.get("MCP_PORT", "60000"))       # MCP protocol

# ═══════════════════════════════════════════════════════════════
#  API KEY AUTHENTICATION
# ═══════════════════════════════════════════════════════════════
API_KEY = os.environ.get(
    "DEVOPS_API_KEY",
    "YOUR_API_KEY_HERE"
)

# ═══════════════════════════════════════════════════════════════
#  MONGODB (LibreChat user lookup)
# ═══════════════════════════════════════════════════════════════
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017/librechat")

# ═══════════════════════════════════════════════════════════════
#  MEILISEARCH (LibreChat conversation & message search)
# ═══════════════════════════════════════════════════════════════
MEILI_HOST       = os.environ.get("MEILI_HOST", "http://127.0.0.1:7700")
MEILI_MASTER_KEY = os.environ.get("MEILI_MASTER_KEY", "YOUR_MEILI_MASTER_KEY")

# ═══════════════════════════════════════════════════════════════
#  REDIS (LibreChat caching — also used to cache history search)
# ═══════════════════════════════════════════════════════════════
REDIS_URI = os.environ.get("REDIS_URI", "redis://127.0.0.1:6379")
HISTORY_CACHE_TTL = int(os.environ.get("HISTORY_CACHE_TTL", "300"))  # 5 min

# ═══════════════════════════════════════════════════════════════
#  KNOWN SERVICES (ELK cluster — case-sensitive)
# ═══════════════════════════════════════════════════════════════
KNOWN_SERVICES = [
    "ServiceA", "EurekaServer", "CronSync",
    "ServiceB", "CronServiceRMQ", "CronService",
    "OrchestrationService", "OtherService", "GenericController",
    "CounterService", "PricingService", "AuditService",
    "MasterService", "OnboardingService", "TerminalService",
    "WebApiService", "WebPortal", "PartnerAPIs", "CronServiceRMQ_Analytics",
    "OnboardingPortal", "AdminServer",
]

# ═══════════════════════════════════════════════════════════════
#  KEYWORD BLACKLIST (not service names)
# ═══════════════════════════════════════════════════════════════
KEYWORD_BLACKLIST = {
    # Articles, prepositions, pronouns — NEVER valid service names
    "A", "AN", "THE", "MY", "YOUR", "OUR", "ANY", "SOME",
    "IN", "ON", "AT", "TO", "FOR", "OF", "BY", "WITH", "FROM",
    "IS", "ARE", "WAS", "WERE", "AND", "OR", "NOT", "IT",
    # Common query words
    "ALL", "EVERY", "EACH", "ERRORS", "ERROR",
    "LAST", "SERVICES", "DETAIL", "ANALYZE", "ANALYSE",
    "SERVICE", "SHOW", "APM", "METRICS", "STATUS",
    "CHECK", "GET", "LIST", "WHAT", "WHICH", "HOW",
    "OVERVIEW", "SUMMARY", "REPORT", "SLOW", "FAST",
    "HIGH", "LOW", "DOWN", "UP", "SPIKE", "MINUTE",
    "REQUESTS", "REQUEST", "PER", "TRAFFIC", "RPM",
    "HEALTH", "HITS", "HIT", "CALLS", "CALL", "ABOVE",
    "THAT", "THIS", "SAME", "PREVIOUS", "RECENT",
    "ENTIRE", "WHOLE", "TOTAL", "SPECIFIC", "PARTICULAR",
    "DATA", "RATE", "RESPONSE", "TIMES", "TIME",
    "JIRA", "CONFLUENCE", "JENKINS", "ELASTIC", "TICKET",
    "PAGE", "BUILD", "JOB", "PIPELINE", "SPRINT",
    "CLUSTER", "ELASTICSEARCH", "KIBANA", "INDEX", "INDICES",
    "TRANSACTION", "PERFORMANCE", "RETRIEVE", "FETCH",
    "DOCUMENT", "DOCUMENTS", "NUMBER", "COUNT",
}

# ═══════════════════════════════════════════════════════════════
#  SMTP EMAIL (Zoho Mail — used by all AI modules)
# ═══════════════════════════════════════════════════════════════
SMTP_HOST     = os.environ.get("SMTP_HOST", "smtp.your-provider.com")
SMTP_PORT     = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER     = os.environ.get("SMTP_USER", "devops@your-domain.com")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "YOUR_SMTP_PASSWORD")

# SMTP Proxy — SMTP goes through HTTP CONNECT tunnel via corporate proxy
# Same Fortinet proxy used for Jira/Confluence
SMTP_PROXY_HOST = os.environ.get("SMTP_PROXY_HOST", "your-proxy-host")
SMTP_PROXY_PORT = int(os.environ.get("SMTP_PROXY_PORT", "8080"))

# ═══════════════════════════════════════════════════════════════
#  ENABLED MODULES (toggle on/off)
# ═══════════════════════════════════════════════════════════════
MODULES_ENABLED = {
    "elastic":    True,
    "jenkins":    True,
    "jira":       True,
    "confluence": True,
}

# ═══════════════════════════════════════════════════════════════
#  SESSION AUTH — Jira/Confluence/Jenkins use ephemeral creds
# ═══════════════════════════════════════════════════════════════
# User credentials are NEVER stored on disk.
# They are kept in RAM for the active session only (30 min TTL).
# See core/session_auth.py for implementation.
SESSION_AUTH_SERVICES = ["jira", "confluence", "jenkins"]

# ═══════════════════════════════════════════════════════════════
#  MODE & IDENTITY
# ═══════════════════════════════════════════════════════════════
FAST_MODE = True               # Pattern match (fast) vs Ollama tool calling (smart)
BOT_NAME  = "DevOps Assistant"

# ═══════════════════════════════════════════════════════════════
#  AI BOSS — Admin email for access requests & security alerts
# ═══════════════════════════════════════════════════════════════
# When a user tries to access data beyond their scope (other users' tickets,
# sensitive operations), the AI sends an approval request to this email.
AI_BOSS_EMAIL = os.environ.get("AI_BOSS_EMAIL", "mahadeer.h.external@your-company.com")
