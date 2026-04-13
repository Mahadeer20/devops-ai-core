#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  start-mcp.sh — Start the MCP Protocol Server
# ═══════════════════════════════════════════════════════════════
#  MCP (Model Context Protocol) server for tool calling
#  Port: 60000 (SSE transport)
#
#  Usage:
#    chmod +x start-mcp.sh
#    ./start-mcp.sh
#    ./start-mcp.sh --background
# ═══════════════════════════════════════════════════════════════

set -e
cd "$(dirname "$0")"

echo "==========================================="
echo "  DevOps AI Core — MCP Server"
echo "  Port:    60000"
echo "  Mode:    SSE (Server-Sent Events)"
echo "==========================================="

if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 not found."
    exit 1
fi

# Ensure internal services bypass corporate proxy
export NO_PROXY="your-ollama-host,your-elk-host,your-jenkins-host,localhost,127.0.0.1"
export no_proxy="$NO_PROXY"

if [ -d "venv" ]; then source venv/bin/activate; fi

if [ "$1" == "--background" ]; then
    echo "Starting MCP in background (logs → devops-mcp.log)..."
    nohup python3 main.py --mcp > devops-mcp.log 2>&1 &
    echo "PID: $!"
else
    python3 main.py --mcp
fi
