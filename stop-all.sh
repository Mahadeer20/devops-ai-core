#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  stop-all.sh — Stop ALL DevOps AI services
# ═══════════════════════════════════════════════════════════════

echo "Stopping DevOps AI services..."
pkill -f "python3 main.py" 2>/dev/null && echo "Stopped." || echo "No running processes found."
