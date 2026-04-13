#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  start-all.sh — Start ALL DevOps AI services
# ═══════════════════════════════════════════════════════════════
#  Starts both API server and MCP server in background.
#
#  Services:
#    [1] API Server  → port 50000 (ELK-AI, Jenkins-AI, Jira-AI, Confluence-AI)
#    [2] MCP Server  → port 60000 (SSE tool calling for LibreChat)
#
#  Usage:
#    chmod +x start-all.sh
#    ./start-all.sh
# ═══════════════════════════════════════════════════════════════

set -e
cd "$(dirname "$0")"

echo ""
echo "╔═══════════════════════════════════════════╗"
echo "║     DevOps AI Core — Starting All         ║"
echo "╠═══════════════════════════════════════════╣"
echo "║  [1] API Server   → :50000               ║"
echo "║      ELK AI | Jenkins AI                  ║"
echo "║      Jira AI | Confluence AI              ║"
echo "║  [2] MCP Server   → :60000 (SSE)         ║"
echo "║  [3] Email Service → smtp.your-provider.com      ║"
echo "╚═══════════════════════════════════════════╝"
echo ""

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 not found. Install Python 3.10+."
    exit 1
fi

# Ensure internal services bypass corporate proxy
export NO_PROXY="your-ollama-host,your-elk-host,your-jenkins-host,localhost,127.0.0.1"
export no_proxy="$NO_PROXY"

# Setup venv if needed
if [ ! -d "venv" ]; then
    echo "→ Creating virtual environment..."
    python3 -m venv venv
fi
source venv/bin/activate
echo "→ Installing dependencies..."
pip install -q -r requirements.txt

# Kill old instances
echo "→ Stopping old processes..."
pkill -f "python3 main.py" 2>/dev/null || true
sleep 1

# Start API server
echo "→ Starting API server (port 50000)..."
nohup python3 main.py > devops-api.log 2>&1 &
API_PID=$!
echo "  PID: $API_PID"

# Start MCP server
echo "→ Starting MCP server (port 60000)..."
nohup python3 main.py --mcp > devops-mcp.log 2>&1 &
MCP_PID=$!
echo "  PID: $MCP_PID"

sleep 2

echo ""
echo "╔═══════════════════════════════════════════╗"
echo "║         ALL SERVICES STARTED              ║"
echo "╠═══════════════════════════════════════════╣"
echo "║  API: http://your-ollama-host:50000/v1        ║"
echo "║  MCP: http://your-ollama-host:60000/sse       ║"
echo "╠═══════════════════════════════════════════╣"
echo "║  Logs:                                    ║"
echo "║    tail -f devops-api.log                 ║"
echo "║    tail -f devops-mcp.log                 ║"
echo "╠═══════════════════════════════════════════╣"
echo "║  Stop:                                    ║"
echo "║    ./stop-all.sh                          ║"
echo "║    kill $API_PID $MCP_PID                 ║"
echo "╚═══════════════════════════════════════════╝"
echo ""
