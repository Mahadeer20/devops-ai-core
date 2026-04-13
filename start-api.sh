#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  start-api.sh — Start the DevOps AI API Server
# ═══════════════════════════════════════════════════════════════
#  All 4 AI assistants run on a SINGLE server (port 50000):
#    - ELK AI        → Elasticsearch logs, APM, transactions
#    - Jenkins AI    → Builds, pipelines, jobs
#    - Jira AI       → Tickets, sprints, boards
#    - Confluence AI → Pages, runbooks, docs
#
#  Usage:
#    chmod +x start-api.sh
#    ./start-api.sh
#    ./start-api.sh --background   # Run in background with nohup
# ═══════════════════════════════════════════════════════════════

set -e
cd "$(dirname "$0")"

echo "==========================================="
echo "  DevOps AI Core — API Server"
echo "  Port:    50000"
echo "  Modules: ELK AI | Jenkins AI | Jira AI | Confluence AI"
echo "  Auth:    API Key + Ephemeral Session Auth"
echo "  Email:   SMTP (smtp.your-provider.com:587)"
echo "==========================================="

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 not found. Install Python 3.10+."
    exit 1
fi

# Ensure internal services bypass corporate proxy
export NO_PROXY="your-ollama-host,your-elk-host,your-jenkins-host,localhost,127.0.0.1"
export no_proxy="$NO_PROXY"

# Install dependencies if needed
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi
source venv/bin/activate
pip install -q -r requirements.txt

# Start
if [ "$1" == "--background" ]; then
    echo "Starting in background (logs → devops-api.log)..."
    nohup python3 main.py > devops-api.log 2>&1 &
    echo "PID: $!"
    echo "Logs: tail -f devops-api.log"
else
    python3 main.py
fi
