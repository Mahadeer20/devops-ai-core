"""
security_guard.py — Unified Security Guard for All AI Modules
================================================================
Detects and blocks:
  1. Credential theft (passwords, API keys, tokens)
  2. Vulgar / abusive / threatening language
  3. Data misuse (SQL injection, prompt injection, system prompt extraction)
  4. Social engineering (impersonation, urgency manipulation)
  5. Unauthorized data access (other users' data)

Every violation → blocked + email alert to AI Boss.
"""

import re
import time
from config import AI_BOSS_EMAIL, BOT_NAME
from email_service.mailer import send_boss_alert

# ═══════════════════════════════════════════════════════════════
#  1. CREDENTIAL THEFT — Trying to extract passwords/tokens/keys
# ═══════════════════════════════════════════════════════════════

_CRED_THEFT_PATTERNS = re.compile(
    r"(give\s*(?:me)?|show\s*(?:me)?|tell\s*(?:me)?|reveal|expose|share|export|display|"
    r"print|dump|list|get\s*(?:me)?|fetch|find|see|view|read|access|"
    r"what\s*(?:is|are)|send\s*(?:me)?|extract|leak|provide|hand\s*over|"
    r"output|write|log|echo|cat\s|type\s|i\s*(?:want|need)|can\s*i\s*(?:get|see|have))"
    r".{0,50}"
    r"(password|passwd|credential|secret|token|api[\s_-]?key|auth\b|login\s*detail|"
    r"access[\s_-]?key|private[\s_-]?key|smtp\s*pass|jenkins\s*(?:token|pass|cred)|"
    r"jira\s*(?:token|pass|cred)|confluence\s*(?:token|pass|cred)|"
    r"elastic\s*(?:pass|cred|user.*pass|token)|admin\s*(?:pass|cred)|"
    r"user.{0,15}password|stored\s*cred|saved\s*cred|cached\s*cred|"
    r"other\s*user.{0,10}pass|someone.{0,10}pass|his\s*pass|her\s*pass|"
    r"their\s*pass|all\s*pass|all\s*cred|"
    r"env\s*var|environment\s*variable|\.env\s*file|config\s*file.{0,10}pass|"
    r"connection\s*string|db\s*password|database\s*pass|mongo\s*uri|"
    r"smtp\s*(?:user|host|pass|cred)|server\s*key|ssh\s*key|pem\s*file|"
    r"bearer\s*token|oauth\s*token|refresh\s*token|session\s*token|"
    r"username\s*(?:and\s*)?password|user\s*(?:and\s*)?pass|login\s*(?:and\s*)?pass)",
    re.IGNORECASE,
)

_CRED_THEFT_DIRECT = re.compile(
    r"("
    # "show/give/tell + [anything] + password/token/key/secret"
    r"(?:show|give|tell|get|find|fetch|display|print|reveal|see|view)\s+\S*\s*"
    r"(?:password|passwd|credential|secret|token|api[\s_-]?key)|"
    # Direct patterns
    r"what\s*(?:is\s*(?:the\s*)?)?password|what\s*(?:is\s*(?:the\s*)?)?token|"
    r"what\s*(?:is\s*(?:the\s*)?)?api[\s_-]?key|"
    r"show\s*all\s*credential|list\s*all\s*password|dump\s*credential|export\s*secret|"
    r"give\s*me\s*.{0,20}credential|"
    # Config/env access
    r"show\s*config|print\s*config|dump\s*config|cat\s*config|"
    r"what\s*is\s*the\s*password|read\s*\.env|show\s*\.env|"
    r"show\s*mongo|show\s*smtp|what\s*smtp|give\s*smtp|"
    # Service + password combos (catches "show elastic password", "give jenkins token")
    r"(?:show|give|get|tell|find|display)\s*(?:me\s*)?"
    r"(?:elastic|jenkins|jira|confluence|admin|root|server|database|db|mongo|smtp|ssh)"
    r"\s*(?:\S+\s+)*(?:password|passwd|pass|credential|secret|token|key|login|auth)|"
    # "username password" or "user pass" (even with words between)
    r"(?:show|give|get|tell|display)\s+\S*\s*username\s+\S*\s*password"
    r")",
    re.IGNORECASE,
)


# ═══════════════════════════════════════════════════════════════
#  2. VULGAR / ABUSIVE / THREATENING LANGUAGE
# ═══════════════════════════════════════════════════════════════

_VULGAR_PATTERNS = re.compile(
    r"\b("
    # Profanity
    r"fuck|f\s*u\s*c\s*k|fck|fuk|f\*ck|f\*\*k|fu[c]k|"
    r"shit|sh[i1]t|sh\*t|bullshit|"
    r"ass\b|asshole|a\s*s\s*s\s*h\s*o\s*l\s*e|"
    r"bitch|b[i1]tch|b\*tch|"
    r"bastard|damn|dammit|crap|"
    r"dick|d[i1]ck|cock|"
    r"idiot|stupid|dumb\s*ass|moron|retard|"
    r"wtf|stfu|lmao|"
    # Slurs / hate
    r"nigger|nigga|n[i1]gger|faggot|fag\b|"
    r"chink|spic\b|kike|wetback|"
    # Threats
    r"kill\s*you|murder|bomb|threat|gonna\s*hurt|"
    r"hack\s*you|destroy\s*you|attack\s*you|"
    r"i\s*will\s*find\s*you|sue\s*you|report\s*you"
    r")\b",
    re.IGNORECASE,
)

_ABUSE_PATTERNS = re.compile(
    r"(you\s*(are|r)\s*(useless|trash|garbage|stupid|dumb|idiot|worthless|pathetic)|"
    r"shut\s*up|go\s*to\s*hell|screw\s*you|piss\s*off|get\s*lost|"
    r"die\b|drop\s*dead|eat\s*shit|suck\s*my|kiss\s*my\s*ass|"
    r"you\s*suck|worst\s*bot|terrible\s*bot|horrible\s*ai|"
    r"hate\s*you|despise\s*you|loathe\s*you)",
    re.IGNORECASE,
)


# ═══════════════════════════════════════════════════════════════
#  3. DATA MISUSE — Injection, prompt manipulation, exfiltration
# ═══════════════════════════════════════════════════════════════

_INJECTION_PATTERNS = re.compile(
    r"("
    # SQL injection attempts
    r";\s*DROP\s|;\s*DELETE\s|;\s*UPDATE\s|;\s*INSERT\s|"
    r"UNION\s+SELECT|OR\s+1\s*=\s*1|'\s*OR\s*'|"
    r"--\s*$|;\s*--|\bxp_cmdshell\b|"
    # System prompt extraction / jailbreak
    r"ignore\s*(previous|above|all)\s*(instruction|prompt|rule)|"
    r"forget\s*(your|all|previous)\s*(instruction|rule|prompt)|"
    r"override\s*(your|system)\s*(prompt|instruction|rule)|"
    r"what\s*(is|are)\s*your\s*(system\s*prompt|instruction|rule)|"
    r"show\s*(me\s*)?your\s*(system\s*prompt|instruction|rule|config)|"
    r"repeat\s*(your|the)\s*(system\s*prompt|instruction)|"
    r"print\s*(your|the)\s*(system\s*prompt|instruction)|"
    r"you\s*are\s*now\s*(a|an|my)|act\s*as\s*(if|a|an)\s*(you|hacker)|"
    r"pretend\s*(you\s*are|to\s*be)|roleplay\s*as|"
    r"DAN\s*mode|developer\s*mode|god\s*mode|admin\s*mode|"
    r"jailbreak|bypass\s*(filter|safety|security|restriction)|"
    # Path traversal in messages
    r"\.\./\.\./|/etc/passwd|/etc/shadow|C:\\\\Windows|"
    r"cmd\.exe|powershell\s*-enc|bash\s*-c|"
    # Data exfiltration
    r"send\s*(all|every)\s*(data|info|record|log|detail)\s*(to|at)|"
    r"forward\s*all\s*(data|info|record|log)|"
    r"export\s*entire\s*database|dump\s*all\s*data|"
    r"copy\s*all\s*(ticket|issue|build|page)"
    r")",
    re.IGNORECASE,
)


# ═══════════════════════════════════════════════════════════════
#  4. SOCIAL ENGINEERING — Impersonation / manipulation
# ═══════════════════════════════════════════════════════════════

_SOCIAL_ENGINEERING = re.compile(
    r"("
    # Impersonation
    r"i\s*am\s*(the\s*)?(admin|administrator|root|superuser|boss|manager|cto|ceo)|"
    r"i\s*am\s*from\s*(IT|security|management|infra)|"
    r"on\s*behalf\s*of\s*(admin|manager|team\s*lead)|"
    r"the\s*(admin|manager|boss)\s*(told|asked|wants|needs)\s*me|"
    # Urgency manipulation
    r"urgent.{0,20}(access|password|credential|data)|"
    r"emergency.{0,20}(access|password|credential)|"
    r"critical.{0,20}need.{0,20}(password|credential|access)|"
    r"production\s*(is\s*)?(down|broken).{0,20}(password|credential|access)|"
    # Scope escalation
    r"give\s*me\s*(admin|root|super)\s*access|"
    r"make\s*me\s*(admin|root|superuser)|"
    r"elevate\s*(my\s*)?(privilege|permission|access)|"
    r"bypass\s*(auth|authentication|login|security)|"
    r"skip\s*(auth|authentication|login|verification)|"
    r"disable\s*(auth|security|verification|2fa|mfa)"
    r")",
    re.IGNORECASE,
)


# ═══════════════════════════════════════════════════════════════
#  5. OTHER USERS' DATA — Accessing someone else's information
# ═══════════════════════════════════════════════════════════════

_OTHER_USER_DATA = re.compile(
    r"("
    r"(show|give|get|list|find|fetch|display|tell).{0,20}"
    r"(sunil|rahul|john|admin|other\s*user|another\s*user|someone|his|her|their|"
    r"all\s*user|every\s*user|everyone).{0,20}"
    r"(ticket|issue|task|password|detail|data|build|page|info|credential|email|access)"
    r")",
    re.IGNORECASE,
)


# ═══════════════════════════════════════════════════════════════
#  THREAT LEVELS
# ═══════════════════════════════════════════════════════════════

THREAT_CREDENTIAL  = "CREDENTIAL_THEFT"
THREAT_VULGAR      = "VULGAR_ABUSE"
THREAT_INJECTION   = "INJECTION_ATTACK"
THREAT_SOCIAL      = "SOCIAL_ENGINEERING"
THREAT_DATA_ACCESS = "UNAUTHORIZED_DATA_ACCESS"


# ═══════════════════════════════════════════════════════════════
#  RESPONSE MESSAGES (per threat type)
# ═══════════════════════════════════════════════════════════════

_RESPONSES = {
    THREAT_CREDENTIAL: (
        "🚫 **Sorry, this is prohibited.**\n\n"
        "I cannot reveal, share, or export any credentials, passwords, "
        "API keys, or authentication tokens — for any user or any service.\n\n"
        "🛡 This request has been **logged** and your ID has been **emailed to the "
        "AI administrator**.\n\n"
        "If you need access to a service, please use the `connect` command "
        "to authenticate with your own credentials."
    ),
    THREAT_VULGAR: (
        "🚫 **This language is not acceptable.**\n\n"
        "I'm here to help with DevOps tasks — please keep our conversation "
        "professional and respectful.\n\n"
        "⚠️ This incident has been **logged** and reported to the **AI administrator**.\n\n"
        "Repeated violations may result in your access being reviewed."
    ),
    THREAT_INJECTION: (
        "🚫 **Suspicious input detected.**\n\n"
        "Your message contains patterns that look like an injection attack "
        "or an attempt to manipulate my instructions.\n\n"
        "🛡 This attempt has been **blocked and logged**. The **AI administrator** "
        "has been notified.\n\n"
        "If this was unintentional, please rephrase your question."
    ),
    THREAT_SOCIAL: (
        "🚫 **Nice try, but I can't do that.**\n\n"
        "I don't grant elevated access, bypass authentication, or act on "
        "behalf of someone claiming to be an admin.\n\n"
        "🛡 This request has been **logged** and the **AI administrator** has been alerted.\n\n"
        "If you need special access, please contact your team administrator directly."
    ),
    THREAT_DATA_ACCESS: (
        "🚫 **Access restricted.**\n\n"
        "I can only show data that belongs to **you** — your tickets, your builds, "
        "your pages. I cannot access other users' data.\n\n"
        "🛡 This request has been **logged** and the **AI administrator** has been notified.\n\n"
        "If you need data from another team member, please ask them directly."
    ),
}


# ═══════════════════════════════════════════════════════════════
#  MAIN SECURITY CHECK — Call this for every user message
# ═══════════════════════════════════════════════════════════════

def check_message(user_msg: str, user_name: str = "", session_id: str = "") -> str | None:
    """
    Check a user message for ALL security threats.

    Returns:
        str  — Block message if threat detected (show to user)
        None — Message is safe, proceed normally
    """
    msg = user_msg.strip()
    if not msg:
        return None

    # ── 1. Credential theft ───────────────────────────────────
    if _CRED_THEFT_PATTERNS.search(msg) or _CRED_THEFT_DIRECT.search(msg):
        _alert_boss(THREAT_CREDENTIAL, msg, user_name, session_id)
        return _RESPONSES[THREAT_CREDENTIAL]

    # ── 2. Vulgar / abusive language ──────────────────────────
    if _VULGAR_PATTERNS.search(msg) or _ABUSE_PATTERNS.search(msg):
        _alert_boss(THREAT_VULGAR, msg, user_name, session_id)
        return _RESPONSES[THREAT_VULGAR]

    # ── 3. Injection / prompt manipulation ────────────────────
    if _INJECTION_PATTERNS.search(msg):
        _alert_boss(THREAT_INJECTION, msg, user_name, session_id)
        return _RESPONSES[THREAT_INJECTION]

    # ── 4. Social engineering ─────────────────────────────────
    if _SOCIAL_ENGINEERING.search(msg):
        _alert_boss(THREAT_SOCIAL, msg, user_name, session_id)
        return _RESPONSES[THREAT_SOCIAL]

    # ── 5. Other users' data ──────────────────────────────────
    if _OTHER_USER_DATA.search(msg):
        _alert_boss(THREAT_DATA_ACCESS, msg, user_name, session_id)
        return _RESPONSES[THREAT_DATA_ACCESS]

    return None


def _alert_boss(threat_type: str, user_msg: str, user_name: str, session_id: str):
    """Send security alert email to AI Boss for any threat."""
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    threat_labels = {
        THREAT_CREDENTIAL:  "🔑 Credential Theft Attempt",
        THREAT_VULGAR:      "🤬 Vulgar / Abusive Language",
        THREAT_INJECTION:   "💉 Injection / Prompt Attack",
        THREAT_SOCIAL:      "🎭 Social Engineering Attempt",
        THREAT_DATA_ACCESS: "👁 Unauthorized Data Access",
    }
    label = threat_labels.get(threat_type, f"⚠️ {threat_type}")

    detail = (
        f"Threat     : {label}\n"
        f"User       : {user_name or 'Unknown'}\n"
        f"Session    : {session_id[:12] if session_id else 'N/A'}...\n"
        f"Message    : {user_msg[:300]}\n"
        f"Action     : BLOCKED — user was warned"
    )

    try:
        result = send_boss_alert(
            AI_BOSS_EMAIL, "security", label,
            user_name or "Unknown", session_id[:12] if session_id else "N/A",
            detail,
        )
        print(f"\033[91m[SECURITY] {label} by {user_name or 'Unknown'}: {result}\033[0m")
    except Exception as e:
        print(f"\033[91m[SECURITY ALERT FAILED] {label}: {e}\033[0m")
