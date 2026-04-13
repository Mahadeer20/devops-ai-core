"""
DevOps AI Core — Single Entry Point
======================================
Routes to the correct execution mode:
  python main.py           → API server (port 50000) for LibreChat
  python main.py --chat    → Interactive CLI terminal
  python main.py --mcp     → MCP protocol server (port 60000)

All modules (Elastic, Jenkins, Jira, Confluence) are loaded
based on MODULES_ENABLED in config.py.
"""

import sys
from core.chat_server import run_api_server, run_chat

if __name__ == "__main__":
    if "--chat" in sys.argv:
        run_chat()
    elif "--mcp" in sys.argv:
        from core.mcp_server import run
        run()
    else:
        run_api_server()
