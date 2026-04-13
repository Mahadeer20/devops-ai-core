"""
test_mail.py — SMTP connectivity diagnostic (with HTTP proxy support)
Run: python3 test_mail.py
Tests multiple Zoho hosts, ports, and methods via corporate proxy.
"""
import smtplib
import ssl
import socket
import struct
from email.mime.text import MIMEText

SMTP_USER = "devops@your-domain.com"
SMTP_PASS = "YOUR_SMTP_PASSWORD"
TO_EMAIL  = "mahadeer.h.external@your-company.com"

# Corporate HTTP proxy
PROXY_HOST = "your-proxy-host"
PROXY_PORT = 8080

# All possible Zoho SMTP endpoints
TARGETS = [
    ("smtp.your-provider.com", 587, "STARTTLS"),
    ("smtp.your-provider.com", 465, "SSL"),
    ("smtp.zoho.in",    587, "STARTTLS"),
    ("smtp.zoho.in",    465, "SSL"),
]


def connect_via_proxy(target_host, target_port, timeout=20):
    """Connect to target_host:target_port via HTTP CONNECT proxy."""
    sock = socket.create_connection((PROXY_HOST, PROXY_PORT), timeout=timeout)
    connect_req = (
        f"CONNECT {target_host}:{target_port} HTTP/1.1\r\n"
        f"Host: {target_host}:{target_port}\r\n"
        f"\r\n"
    )
    sock.sendall(connect_req.encode())
    sock.settimeout(timeout)
    response = b""
    while b"\r\n\r\n" not in response:
        chunk = sock.recv(4096)
        if not chunk:
            raise ConnectionError("Proxy closed connection")
        response += chunk
    status_line = response.split(b"\r\n")[0].decode()
    if "200" not in status_line:
        sock.close()
        raise ConnectionError(f"Proxy refused CONNECT: {status_line}")
    return sock


class ProxySMTP(smtplib.SMTP):
    """SMTP client that connects through an HTTP CONNECT proxy."""
    def __init__(self, host, port, timeout=30):
        self._proxy_host = host
        self._proxy_port = port
        super().__init__(host, port, timeout=timeout)

    def _get_socket(self, host, port, timeout):
        sock = connect_via_proxy(host, port, timeout)
        return sock


class ProxySMTP_SSL(smtplib.SMTP_SSL):
    """SMTP_SSL client that connects through an HTTP CONNECT proxy."""
    def __init__(self, host, port, timeout=30, context=None):
        self._proxy_host = host
        self._proxy_port = port
        super().__init__(host, port, timeout=timeout, context=context)

    def _get_socket(self, host, port, timeout):
        sock = connect_via_proxy(host, port, timeout)
        ctx = self.context or ssl.create_default_context()
        return ctx.wrap_socket(sock, server_hostname=host)


print("=" * 60)
print("SMTP CONNECTIVITY DIAGNOSTIC (via proxy)")
print(f"Proxy: {PROXY_HOST}:{PROXY_PORT}")
print("=" * 60)

# Step 0: Test proxy is reachable
print(f"\n── Step 0: Testing proxy {PROXY_HOST}:{PROXY_PORT} ──\n")
try:
    ps = socket.create_connection((PROXY_HOST, PROXY_PORT), timeout=5)
    ps.close()
    print(f"  ✅ Proxy is reachable")
except Exception as e:
    print(f"  ❌ Cannot reach proxy: {e}")
    exit(1)

# Step 1: Test which host:port works through proxy
print("\n── Step 1: CONNECT tunnel test (20s per target) ──\n")
working = []
for host, port, method in TARGETS:
    label = f"{host}:{port} ({method})"
    try:
        sock = connect_via_proxy(host, port, timeout=20)
        if method == "SSL":
            ctx = ssl.create_default_context()
            sock = ctx.wrap_socket(sock, server_hostname=host)
        sock.settimeout(15)
        banner = sock.recv(1024).decode(errors="replace").strip()
        sock.close()
        if banner:
            print(f"  ✅ {label} — Banner: {banner[:80]}")
            working.append((host, port, method))
        else:
            print(f"  ⚠  {label} — Tunnel ok, empty banner")
    except ssl.SSLError as e:
        print(f"  ⚠  {label} — SSL error: {e}")
    except socket.timeout:
        print(f"  ❌ {label} — Tunnel ok but no banner (timeout)")
    except ConnectionError as e:
        print(f"  ❌ {label} — Proxy refused: {e}")
    except Exception as e:
        print(f"  ❌ {label} — {e}")

# Step 1b: Skip direct tests (we know they timeout without proxy)
# Direct SMTP is blocked by DPI firewall — proxy is required.

if not working:
    print("\n" + "=" * 60)
    print("❌ NO SMTP TARGET REACHABLE (proxy or direct)")
    print("=" * 60)
    print("""
Even through the proxy, SMTP is blocked.
The proxy may not allow CONNECT to ports 587/465.

Ask your network team:
  1. Does the proxy allow CONNECT to port 587 or 465?
  2. Is there a corporate SMTP relay? (e.g. smtp-relay.your-company.com)
  3. Run: nslookup -type=MX your-company.com
""")
    exit(1)

# Step 2: Send via first working target
host, port, method = working[0]
is_direct = method.endswith("_DIRECT")
method_base = method.replace("_DIRECT", "")
via = "DIRECT" if is_direct else f"proxy {PROXY_HOST}:{PROXY_PORT}"
print(f"\n── Step 2: Sending via {host}:{port} ({method_base}) [{via}] ──\n")

msg = MIMEText("This is a test email from DevOps AI.\nIf you see this, SMTP is working!")
msg["Subject"] = "DevOps AI — SMTP Test"
msg["From"] = SMTP_USER
msg["To"] = TO_EMAIL

try:
    if is_direct:
        if method_base == "SSL":
            ctx = ssl.create_default_context()
            server = smtplib.SMTP_SSL(host, port, timeout=30, context=ctx)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
    else:
        if method_base == "SSL":
            ctx = ssl.create_default_context()
            server = ProxySMTP_SSL(host, port, timeout=30, context=ctx)
        else:
            server = ProxySMTP(host, port, timeout=30)
    server.set_debuglevel(1)
    server.ehlo()
    if method_base == "STARTTLS":
        server.starttls()
        server.ehlo()
    server.login(SMTP_USER, SMTP_PASS)
    server.sendmail(SMTP_USER, TO_EMAIL, msg.as_string())
    server.quit()
    print(f"\n✅ Email sent successfully via {host}:{port} [{via}]!")
    print(f"\n── UPDATE your config.py with these settings: ──")
    if not is_direct:
        print(f'  SMTP_PROXY_HOST = "{PROXY_HOST}"')
        print(f'  SMTP_PROXY_PORT = {PROXY_PORT}')
    print(f'  SMTP_HOST = "{host}"')
    print(f'  SMTP_PORT = {port}')
    print(f'  SMTP_USE_SSL = {method_base == "SSL"}')
except Exception as e:
    print(f"\n❌ Send failed: {e}")
    if len(working) > 1:
        print(f"\nTip: Other working targets to try: {working[1:]}")
