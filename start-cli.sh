#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  start-cli.sh — Start the DevOps AI CLI Chat
# ═══════════════════════════════════════════════════════════════
#  Interactive terminal chat mode with all 4 AI assistants.
#  Direct access — no API key needed in CLI mode.
#
#  Usage:
#    chmod +x start-cli.sh
#    ./start-cli.sh
# ═══════════════════════════════════════════════════════════════

set -e
cd "$(dirname "$0")"

echo "==========================================="
echo "  DevOps AI Core — CLI Chat"
echo "  Type 'connect jira' to authenticate"
echo "  Type 'help' for commands"
echo "==========================================="
# Ensure internal services bypass corporate proxy
export NO_PROXY="your-ollama-host,your-elk-host,your-jenkins-host,localhost,127.0.0.1"
export no_proxy="$NO_PROXY"
if [ -d "venv" ]; then source venv/bin/activate; fi
python3 main.py --chat
