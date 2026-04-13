"""
ollama_client.py — Shared Ollama LLM Integration
===================================================
Used by ALL modules for AI analysis and tool calling.

3-MODEL STRATEGY:
  - OLLAMA_MODEL  (qwen2.5:7b)      → tool calling & MCP (native function call support)
  - ANALYSIS_MODEL (Mcp-llama)       → deep SRE analysis (baked-in system prompt)
  - FAST_MODEL    (phi3-devops)      → quick summaries & fallback (2.2 GB, fast)

Functions:
  - quick_analyze()     → Send prompt, retry on failure, fallback to fast model
  - chat_with_tools()   → Iterative function calling (uses tool-capable model)
  - check_model_health()→ Verify Ollama is reachable and models are loaded
  - pick_tool()         → LLM-based tool picker for fallback routing
"""

import json
import logging
import random
import re
import time
import requests

from config import OLLAMA_URL, OLLAMA_MODEL, ANALYSIS_MODEL, FAST_MODEL

log = logging.getLogger("ollama_client")

# Ollama is internal — NEVER route through corporate proxy
_NO_PROXY = {"http": None, "https": None}

# Reusable session for connection pooling (keeps TCP alive)
_session = requests.Session()
_session.proxies.update(_NO_PROXY)

# ── Retry config ──────────────────────────────────────────────
_MAX_RETRIES = 1          # total attempts = 1 + retries (was 2, reduced to avoid CPU stacking)
_RETRY_DELAY_S = 1        # seconds between retries


# ═══════════════════════════════════════════════════════════════
#  HEALTH CHECK — verify Ollama reachable + model loaded
# ═══════════════════════════════════════════════════════════════

def check_model_health() -> dict:
    """
    Check if Ollama is reachable and the configured model is available.
    Returns {"ok": True/False, "model": str, "error": str|None, "models": list}
    """
    result = {"ok": False, "model": OLLAMA_MODEL, "url": OLLAMA_URL,
              "error": None, "models": []}
    try:
        resp = _session.get(f"{OLLAMA_URL}/api/tags", timeout=10)
        if resp.status_code != 200:
            result["error"] = f"Ollama returned HTTP {resp.status_code}"
            return result
        data = resp.json()
        available = [m.get("name", "") for m in data.get("models", [])]
        result["models"] = available
        # Check if our configured model (or a prefix match) is loaded
        model_found = any(
            OLLAMA_MODEL == m or OLLAMA_MODEL in m or m.startswith(OLLAMA_MODEL.split(":")[0])
            for m in available
        )
        if model_found:
            result["ok"] = True
        else:
            result["error"] = (
                f"Model '{OLLAMA_MODEL}' not found. "
                f"Available: {', '.join(available) or 'none'}"
            )
    except requests.exceptions.ConnectionError:
        result["error"] = f"Cannot connect to Ollama at {OLLAMA_URL}"
    except requests.exceptions.Timeout:
        result["error"] = f"Ollama health check timed out ({OLLAMA_URL})"
    except Exception as e:
        result["error"] = f"Unexpected error: {e}"
    return result


def _post_with_retry(payload: dict, timeout: int, retries: int = _MAX_RETRIES) -> requests.Response | None:
    """POST to Ollama /api/chat with retry logic."""
    last_err = None
    for attempt in range(1 + retries):
        try:
            resp = _session.post(
                f"{OLLAMA_URL}/api/chat",
                json=payload,
                timeout=timeout,
            )
            if resp.status_code == 200:
                return resp
            last_err = f"HTTP {resp.status_code}"
            log.warning("Ollama returned %s (attempt %d/%d, model=%s)",
                        resp.status_code, attempt + 1, 1 + retries,
                        payload.get("model", "?"))
        except requests.exceptions.Timeout:
            last_err = "timeout"
            log.warning("Ollama timeout after %ds (attempt %d/%d, model=%s)",
                        timeout, attempt + 1, 1 + retries,
                        payload.get("model", "?"))
        except requests.exceptions.ConnectionError:
            last_err = "connection refused"
            log.warning("Ollama connection refused (attempt %d/%d)",
                        attempt + 1, 1 + retries)
        except Exception as e:
            last_err = str(e)
            log.warning("Ollama error: %s (attempt %d/%d)", e,
                        attempt + 1, 1 + retries)
        if attempt < retries:
            time.sleep(_RETRY_DELAY_S)
    log.error("Ollama all %d attempts failed. Last error: %s",
              1 + retries, last_err)
    return None


# ═══════════════════════════════════════════════════════════════
#  QUICK ANALYZE — primary model → retry → fast fallback
# ═══════════════════════════════════════════════════════════════

def quick_analyze(system_prompt: str, user_prompt: str,
                  model: str | None = None, fast_only: bool = False) -> str:
    """
    Send a prompt for AI analysis.
    - Default: try ANALYSIS_MODEL with retries (60s × 2), fallback to FAST_MODEL
    - fast_only=True: skip primary, go straight to fast model
    """
    # ── Primary model (with retry) ────────────────────────────
    if not fast_only:
        resp = _post_with_retry(
            payload={
                "model": model or ANALYSIS_MODEL,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "options": {"num_predict": 250, "temperature": 0.3, "num_ctx": 2048},
            },
            timeout=45,
        )
        if resp is not None:
            text = resp.json().get("message", {}).get("content", "").strip()
            if text:
                return text

    # ── Fast fallback (with retry) ────────────────────────────
    fast_system = (
        "You are a concise DevOps assistant. Analyze the data below and give "
        "a SHORT summary: what happened, likely root cause, and one fix suggestion. "
        "Use bullet points. Keep it under 100 words."
    )
    resp = _post_with_retry(
        payload={
            "model": FAST_MODEL,
            "messages": [
                {"role": "system", "content": fast_system},
                {"role": "user", "content": user_prompt[:2000]},
            ],
            "stream": False,
            "options": {"num_predict": 150, "temperature": 0.1, "num_ctx": 2048},
        },
        timeout=20,
        retries=1,
    )
    if resp is not None:
        text = resp.json().get("message", {}).get("content", "").strip()
        if text:
            return text

    # ── Both models failed ────────────────────────────────────
    return random.choice([
        "⚠ AI model is unreachable — your data was still fetched successfully. Try 'analyze' again in a moment.",
        "⚠ Model timed out after retries — the server may be under heavy load. Data is ready — retry shortly.",
        "⚠ Could not reach the AI model. Your query results are still shown above. Try again in ~30 seconds.",
    ])


# ═══════════════════════════════════════════════════════════════
#  TOOL CALLING — Iterative function execution (for Elastic)
# ═══════════════════════════════════════════════════════════════

def chat_with_tools(messages: list, tools: list, tool_functions: dict,
                    model: str | None = None) -> str:
    """
    Multi-round tool calling loop (max 5 rounds).
    Sends messages + tool definitions → model picks a tool → we execute → repeat.
    """
    model = model or OLLAMA_MODEL
    for round_num in range(5):
        resp = _post_with_retry(
            payload={
                "model": model,
                "messages": messages,
                "tools": tools,
                "stream": False,
            },
            timeout=60,
        )
        if resp is None:
            return ("⚠ AI model is not responding after retries. "
                    "Check Ollama at {OLLAMA_URL} — "
                    "run: `curl {OLLAMA_URL}/api/tags` to verify.".format(OLLAMA_URL=OLLAMA_URL))
        data = resp.json()

        msg = data.get("message", {})
        tool_calls = msg.get("tool_calls", [])

        if not tool_calls:
            return msg.get("content", "No response from model.")

        messages.append(msg)

        for tc in tool_calls:
            fn_name = tc["function"]["name"]
            fn_args = tc["function"].get("arguments", {})
            fn = tool_functions.get(fn_name)
            if fn:
                try:
                    result = fn(**fn_args)
                except Exception as e:
                    result = f"Error calling {fn_name}: {e}"
                    log.error("Tool %s failed: %s", fn_name, e)
            else:
                result = f"Unknown tool: {fn_name}"
            messages.append({"role": "tool", "content": str(result)})

    return "Reached maximum tool-calling rounds."


# ═══════════════════════════════════════════════════════════════
#  LLM TOOL PICKER — fallback when regex router misses
# ═══════════════════════════════════════════════════════════════

def pick_tool(user_msg: str, tool_menu: str) -> dict | None:
    """
    Ask the LLM to pick the right tool + args for a user query.
    Returns {"tool": "tool_name", "args": {k: v}} or None if model can't decide.
    Uses FAST_MODEL with tight constraints — typically < 2s.
    """
    system = (
        "You are a tool router. Given a user query and a menu of available tools, "
        "pick the BEST tool and extract any arguments from the query.\n"
        "Respond with ONLY a JSON object: {\"tool\": \"tool_name\", \"args\": {key: value}}\n"
        "If no tool matches, respond: {\"tool\": null}\n"
        "RULES:\n"
        "- Pick the MOST SPECIFIC tool that matches the user's intent\n"
        "- Extract time ranges like '6h', '24h', '7d' into time_range arg\n"
        "- Extract service names, issue keys, search terms into the right args\n"
        "- Default time_range is '1h' if not specified\n"
        "- Return ONLY valid JSON, nothing else"
    )
    prompt = f"TOOL MENU:\n{tool_menu}\n\nUSER QUERY: {user_msg}"

    resp = _post_with_retry(
        payload={
            "model": FAST_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "options": {"num_predict": 100, "temperature": 0.0},
        },
        timeout=15,
        retries=1,
    )
    if resp is None:
        return None
    try:
        text = resp.json().get("message", {}).get("content", "").strip()
        # Extract JSON from response (model might wrap it in markdown)
        json_match = re.search(r'\{[^}]+\}', text)
        if json_match:
            result = json.loads(json_match.group())
            if result.get("tool"):
                return result
    except (json.JSONDecodeError, Exception) as e:
        log.warning("pick_tool JSON parse failed: %s | raw: %s", e, text[:200])
    return None
