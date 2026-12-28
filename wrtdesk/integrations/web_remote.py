"""Web SSH (RFC 6455 WebSocket + PTY) and on-demand LuCI HTTP reverse proxy over existing SSH tunnels.

Zero external dependencies: pure Python standard library.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import http.cookies
import json
import logging
import os
import re
import secrets
import select
import signal
import socket
import ssl
import struct
import subprocess
import threading
import time
import urllib.parse
from typing import TYPE_CHECKING, Any

from ..i18n import tr

if TYPE_CHECKING:
    from http.server import BaseHTTPRequestHandler
    from ..bot import WrtDeskBot
    from ..inventory import RouterRecord

try:
    import fcntl
    import pty
    import termios

    HAS_PTY = True
except ImportError:
    HAS_PTY = False

log = logging.getLogger("wrtdesk.web_remote")

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
LUCI_COOKIE_NAME = "wrtdesk_luci"
LUCI_SESSION_TTL = 1800  # 30 min sliding
SSH_TICKET_TTL = 45      # 45 sec one-time
TUNNEL_IDLE_TTL = 900    # 15 min idle
SSH_IDLE_TTL = 900       # 15 min idle

HOP_BY_HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_tcp(host: str, port: int, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.4):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def _build_ssh_base_cmd(bot: "WrtDeskBot", router: "RouterRecord") -> list[str]:
    ssh_cfg = bot.cfg.raw.get("ssh", {})
    ssh_key = router.ssh_key or str(ssh_cfg.get("default_key") or "")
    strict = str(ssh_cfg.get("strict_host_key_checking") or "accept-new")
    conn_timeout = int(ssh_cfg.get("connect_timeout_sec", 6))
    cmd = [
        "ssh",
        "-o",
        f"ConnectTimeout={conn_timeout}",
        "-o",
        "BatchMode=yes",
        "-o",
        "ServerAliveInterval=20",
        "-o",
        "ServerAliveCountMax=3",
        "-o",
        f"StrictHostKeyChecking={strict}",
        "-p",
        str(router.port),
    ]
    if ssh_key:
        cmd.extend(["-i", ssh_key])
    return cmd


class _LuciTunnel:
    def __init__(self, router_id: str, local_port: int, remote_port: int, proc: subprocess.Popen[bytes]):
        self.router_id = router_id
        self.local_port = local_port
        self.remote_port = remote_port
        self.proc = proc
        self.last_used = time.monotonic()
        self.sem = threading.Semaphore(4)

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None

    def close(self) -> None:
        if self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass


class RemoteSessionManager:
    """Manages short-lived SSH tickets, HttpOnly LuCI sessions, and on-demand SSH port-forwards."""

    def __init__(self, bot: "WrtDeskBot"):
        self.bot = bot
        self._lock = threading.Lock()
        self._ssh_tickets: dict[str, tuple[str, float]] = {}          # ticket -> (router_id, exp)
        self._luci_entries: dict[str, tuple[str, float]] = {}         # one-time entry_id -> (router_id, exp)
        self._luci_sessions: dict[str, tuple[str, float]] = {}        # cookie_sid -> (router_id, exp)
        self._tunnels: dict[str, _LuciTunnel] = {}                    # router_id -> _LuciTunnel
        self._stop = threading.Event()
        self._cleaner = threading.Thread(target=self._cleanup_loop, daemon=True)
        self._cleaner.start()

    def _cleanup_loop(self) -> None:
        while not self._stop.wait(60):
            now = time.monotonic()
            with self._lock:
                self._ssh_tickets = {k: v for k, v in self._ssh_tickets.items() if v[1] > now}
                self._luci_entries = {k: v for k, v in self._luci_entries.items() if v[1] > now}
                self._luci_sessions = {k: v for k, v in self._luci_sessions.items() if v[1] > now}
                stale = [
                    rid
                    for rid, t in self._tunnels.items()
                    if (not t.alive) or (now - t.last_used > TUNNEL_IDLE_TTL)
                ]
                for rid in stale:
                    t = self._tunnels.pop(rid, None)
                    if t:
                        t.close()
                        log.info("Closed idle LuCI tunnel for %s", rid)

    def close_all(self) -> None:
        self._stop.set()
        with self._lock:
            for t in self._tunnels.values():
                t.close()
            self._tunnels.clear()
            self._ssh_tickets.clear()
            self._luci_entries.clear()
            self._luci_sessions.clear()

    # --- SSH one-time tickets ---
    def issue_ssh_ticket(self, router_id: str) -> str:
        tok = secrets.token_urlsafe(32)
        with self._lock:
            self._ssh_tickets[tok] = (router_id, time.monotonic() + SSH_TICKET_TTL)
        return tok

    def consume_ssh_ticket(self, ticket: str, router_id: str) -> bool:
        if not ticket:
            return False
        now = time.monotonic()
        with self._lock:
            rec = self._ssh_tickets.pop(ticket, None)
        if not rec:
            return False
        rid, exp = rec
        return exp > now and hmac.compare_digest(rid, router_id)

    # --- LuCI one-time entry + HttpOnly session ---
    def issue_luci_entry(self, router_id: str) -> str:
        entry = secrets.token_urlsafe(24)
        with self._lock:
            self._luci_entries[entry] = (router_id, time.monotonic() + 60)
        return entry

    def exchange_luci_entry(self, entry: str) -> tuple[str, str] | None:
        if not entry:
            return None
        now = time.monotonic()
        with self._lock:
            rec = self._luci_entries.pop(entry, None)
            if not rec or rec[1] <= now:
                return None
            rid = rec[0]
            sid = secrets.token_urlsafe(32)
            self._luci_sessions[sid] = (rid, now + LUCI_SESSION_TTL)
            return rid, sid

    def validate_luci_cookie(self, cookie_header: str, router_id: str) -> bool:
        if not cookie_header:
            return False
        c = http.cookies.SimpleCookie()
        try:
            c.load(cookie_header)
        except Exception:
            return False
        morsel = c.get(LUCI_COOKIE_NAME)
        if not morsel or not morsel.value:
            return False
        sid = morsel.value.strip()
        now = time.monotonic()
        with self._lock:
            rec = self._luci_sessions.get(sid)
            if not rec or rec[1] <= now or not hmac.compare_digest(rec[0], router_id):
                return False
            # Sliding expiration
            self._luci_sessions[sid] = (router_id, now + LUCI_SESSION_TTL)
            return True

    def get_tunnel_sem(self, router_id: str) -> threading.Semaphore:
        with self._lock:
            t = self._tunnels.get(router_id)
            if t:
                return t.sem
        return threading.Semaphore(4)

    # --- On-demand LuCI SSH port-forward ---
    def ensure_luci_tunnel(self, router: "RouterRecord", remote_port: int = 80) -> tuple[bool, int, str]:
        with self._lock:
            existing = self._tunnels.get(router.id)
            if existing and existing.alive and existing.remote_port == remote_port:
                existing.last_used = time.monotonic()
                return True, existing.local_port, ""
            if existing:
                existing.close()
                self._tunnels.pop(router.id, None)

        if not router.host or not router.port:
            return False, 0, tr("Не заданы SSH host/port роутера")

        local_port = _find_free_port()
        cmd = _build_ssh_base_cmd(self.bot, router) + [
            "-N",
            "-o",
            "ExitOnForwardFailure=yes",
            "-L",
            f"127.0.0.1:{local_port}:127.0.0.1:{remote_port}",
            f"{router.user or 'root'}@{router.host}",
        ]
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        except FileNotFoundError:
            return False, 0, tr("Не найден бинарник ssh (openssh-client)")
        except Exception as e:
            return False, 0, str(e)

        if not _wait_tcp("127.0.0.1", local_port, timeout=6.0):
            err = ""
            if proc.poll() is not None and proc.stderr:
                try:
                    err = proc.stderr.read().decode("utf-8", errors="replace").strip()
                except Exception:
                    pass
            try:
                proc.terminate()
            except Exception:
                pass
            return False, 0, err or tr("Не удалось открыть SSH-туннель к LuCI ({rid}:{port})", rid=router.id, port=remote_port)

        tun = _LuciTunnel(router.id, local_port, remote_port, proc)
        with self._lock:
            self._tunnels[router.id] = tun
        log.info("Opened LuCI tunnel %s -> 127.0.0.1:%d (remote :%d)", router.id, local_port, remote_port)
        return True, local_port, ""


# ---------------------------------------------------------------------------
# LuCI Reverse Proxy helpers
# ---------------------------------------------------------------------------

def rewrite_luci_text(text: str, ext_base: str) -> str:
    """Rewrite root-relative LuCI URLs (/cgi-bin/luci, /luci-static, /ubus), including JSON-escaped \\/ forms."""
    base = ext_base.rstrip("/")
    base_esc = base.replace("/", r"\/")
    for prefix in ("/cgi-bin/luci", "/luci-static/", "/ubus"):
        # Standard HTML/JS/CSS forms
        text = text.replace(f'"{prefix}', f'"{base}{prefix}')
        text = text.replace(f"'{prefix}", f"'{base}{prefix}")
        text = text.replace(f"({prefix}", f"({base}{prefix}")
        text = text.replace(f"={prefix}", f"={base}{prefix}")
        # JSON-escaped forms used by OpenWrt 24/25 LuCI: "resource": "\/luci-static\/resources"
        prefix_esc = prefix.replace("/", r"\/")
        text = text.replace(f'"{prefix_esc}', f'"{base_esc}{prefix_esc}')
        text = text.replace(f"'{prefix_esc}", f"'{base_esc}{prefix_esc}")
    return text


def rewrite_luci_location(loc: str, ext_base: str) -> str:
    base = ext_base.rstrip("/")
    if not loc:
        return loc
    if loc.startswith(base + "/") or loc == base:
        return loc
    if loc.startswith("/"):
        return f"{base}{loc}"
    parsed = urllib.parse.urlsplit(loc)
    if parsed.hostname in ("127.0.0.1", "localhost"):
        path = parsed.path or "/"
        q = f"?{parsed.query}" if parsed.query else ""
        return f"{base}{path}{q}"
    return loc


def proxy_luci_request(
    handler: "BaseHTTPRequestHandler",
    mgr: RemoteSessionManager,
    router: "RouterRecord",
    subpath: str,
    ext_base: str,
    method: str,
) -> None:
    """Proxy an HTTP request to OpenWrt LuCI through an on-demand SSH tunnel."""
    remote_port = 80
    ok, local_port, err = mgr.ensure_luci_tunnel(router, remote_port=remote_port)
    if not ok:
        msg = f"LuCI tunnel error: {err}".encode("utf-8")
        handler.send_response(502)
        handler.send_header("Content-Type", "text/plain; charset=utf-8")
        handler.send_header("Content-Length", str(len(msg)))
        handler.end_headers()
        handler.wfile.write(msg)
        return

    body = b""
    content_len = int(handler.headers.get("Content-Length") or 0)
    if content_len > 0:
        body = handler.rfile.read(min(content_len, 16 * 1024 * 1024))

    fwd_headers: dict[str, str] = {"Accept-Encoding": "identity"}
    for k, v in handler.headers.items():
        lk = k.lower()
        if lk in HOP_BY_HOP_HEADERS or lk in ("host", "accept-encoding", "content-length", "authorization"):
            continue
        if lk == "cookie":
            # Strip WrtDesk proxy cookie before forwarding to router
            parts = [p.strip() for p in v.split(";") if not p.strip().startswith(LUCI_COOKIE_NAME + "=")]
            if parts:
                fwd_headers["Cookie"] = "; ".join(parts)
            continue
        if lk == "referer":
            fwd_headers["Referer"] = v.replace(ext_base, "")
            continue
        fwd_headers[k] = v
    fwd_headers["Host"] = "127.0.0.1"

    target_path = subpath if subpath.startswith("/") else "/" + subpath

    sem = mgr.get_tunnel_sem(router.id)

    def _do_upstream(port: int, use_https: bool) -> tuple[int, str, list[tuple[str, str]], bytes]:
        last_err: Exception | None = None
        for attempt in range(3):
            with sem:
                if use_https:
                    ctx = ssl._create_unverified_context()
                    conn: http.client.HTTPConnection = http.client.HTTPSConnection("127.0.0.1", port, timeout=25, context=ctx)
                else:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=25)
                try:
                    conn.request(method, target_path, body=body if body else None, headers=fwd_headers)
                    resp = conn.getresponse()
                    raw = resp.read()
                    return resp.status, resp.reason, resp.getheaders(), raw
                except (http.client.HTTPException, OSError) as e:
                    last_err = e
                finally:
                    conn.close()
            if attempt < 2:
                time.sleep(0.15 * (attempt + 1))
        assert last_err is not None
        raise last_err

    try:
        status, _reason, resp_headers, resp_body = _do_upstream(local_port, False)
        # Auto-fallback to HTTPS :443 if uhttpd redirects HTTP -> HTTPS
        if status in (301, 302, 307, 308):
            loc_val = next((v for k, v in resp_headers if k.lower() == "location"), "")
            if loc_val.startswith("https://"):
                ok443, port443, err443 = mgr.ensure_luci_tunnel(router, remote_port=443)
                if ok443:
                    status, _reason, resp_headers, resp_body = _do_upstream(port443, True)
    except Exception as e:
        msg = f"LuCI upstream error: {e}".encode("utf-8")
        handler.send_response(502)
        handler.send_header("Content-Type", "text/plain; charset=utf-8")
        handler.send_header("Content-Length", str(len(msg)))
        handler.end_headers()
        handler.wfile.write(msg)
        return

    ctype = next((v for k, v in resp_headers if k.lower() == "content-type"), "")
    is_text = any(t in ctype.lower() for t in ("text/html", "javascript", "text/css"))
    if is_text and resp_body:
        try:
            rewritten = rewrite_luci_text(resp_body.decode("utf-8", errors="replace"), ext_base)
            resp_body = rewritten.encode("utf-8")
        except Exception:
            pass

    handler.send_response(status)
    for k, v in resp_headers:
        lk = k.lower()
        if lk in HOP_BY_HOP_HEADERS or lk in ("content-length", "content-encoding"):
            continue
        if lk == "location":
            handler.send_header("Location", rewrite_luci_location(v, ext_base))
            continue
        if lk == "set-cookie":
            v_new = re.sub(r"(?i)Path=/[^;]*", f"Path={ext_base.rstrip('/')}/", v)
            if "path=" not in v_new.lower():
                v_new += f"; Path={ext_base.rstrip('/')}/"
            handler.send_header("Set-Cookie", v_new)
            continue
        handler.send_header(k, v)
    handler.send_header("Content-Length", str(len(resp_body)))
    handler.end_headers()
    if method != "HEAD" and resp_body:
        handler.wfile.write(resp_body)


# ---------------------------------------------------------------------------
# RFC 6455 WebSocket + PTY SSH terminal
# ---------------------------------------------------------------------------

def _ws_send_frame(sock: socket.socket, opcode: int, payload: bytes) -> None:
    length = len(payload)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    sock.sendall(bytes(header) + payload)


def _recv_exact(sock: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def _ws_recv_frame(sock: socket.socket) -> tuple[int, bytes] | None:
    hdr = _recv_exact(sock, 2)
    if not hdr:
        return None
    b0, b1 = hdr[0], hdr[1]
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    length = b1 & 0x7F
    if length == 126:
        ext = _recv_exact(sock, 2)
        if not ext:
            return None
        length = struct.unpack("!H", ext)[0]
    elif length == 127:
        ext = _recv_exact(sock, 8)
        if not ext:
            return None
        length = struct.unpack("!Q", ext)[0]
    if length > 1024 * 1024:
        return None
    mask_key = _recv_exact(sock, 4) if masked else b""
    if masked and not mask_key:
        return None
    payload = _recv_exact(sock, length) if length else b""
    if length and payload is None:
        return None
    if masked and payload:
        payload = bytes(payload[i] ^ mask_key[i & 3] for i in range(len(payload)))
    return opcode, payload or b""


def _set_pty_winsize(fd: int, rows: int, cols: int) -> None:
    if not HAS_PTY:
        return
    rows = max(8, min(rows, 200))
    cols = max(20, min(cols, 400))
    try:
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    except OSError:
        pass


def handle_ssh_websocket(handler: "BaseHTTPRequestHandler", bot: "WrtDeskBot", router: "RouterRecord") -> None:
    """Upgrade HTTP connection to WebSocket and bridge to an interactive SSH PTY session."""
    ws_key = (handler.headers.get("Sec-WebSocket-Key") or "").strip()
    upgrade = (handler.headers.get("Upgrade") or "").strip().lower()
    if upgrade != "websocket" or not ws_key:
        msg = b'{"ok":false,"error":"WebSocket upgrade required"}'
        handler.send_response(426)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(msg)))
        handler.end_headers()
        handler.wfile.write(msg)
        return

    accept = base64.b64encode(hashlib.sha1((ws_key + WS_GUID).encode("ascii")).digest()).decode("ascii")
    handler.send_response(101, "Switching Protocols")
    handler.send_header("Upgrade", "websocket")
    handler.send_header("Connection", "Upgrade")
    handler.send_header("Sec-WebSocket-Accept", accept)
    handler.end_headers()
    handler.close_connection = True

    sock: socket.socket = handler.connection
    if not HAS_PTY:
        try:
            _ws_send_frame(sock, 0x1, b"\r\n[WrtDesk] Interactive PTY Web SSH requires a Linux server.\r\n")
            _ws_send_frame(sock, 0x8, b"")
        except OSError:
            pass
        return

    if not router.host or not router.port:
        try:
            _ws_send_frame(sock, 0x1, b"\r\n[WrtDesk] Router SSH host/port not configured.\r\n")
            _ws_send_frame(sock, 0x8, b"")
        except OSError:
            pass
        return

    master_fd, slave_fd = pty.openpty()
    _set_pty_winsize(master_fd, 30, 110)

    cmd = _build_ssh_base_cmd(bot, router) + ["-tt", f"{router.user or 'root'}@{router.host}"]
    env = dict(os.environ)
    env["TERM"] = "xterm-256color"

    try:
        proc = subprocess.Popen(
            cmd,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            env=env,
            preexec_fn=os.setsid,
            close_fds=True,
        )
    except Exception as e:
        os.close(master_fd)
        os.close(slave_fd)
        try:
            _ws_send_frame(sock, 0x1, f"\r\n[WrtDesk] SSH launch failed: {e}\r\n".encode("utf-8"))
            _ws_send_frame(sock, 0x8, b"")
        except OSError:
            pass
        return

    os.close(slave_fd)
    bot.storage.log_audit(0, router.id, "api:web_ssh_open", True, f"port={router.port}")
    log.info("Web SSH opened for %s", router.id)

    last_active = time.monotonic()
    sock.setblocking(True)

    try:
        while True:
            if proc.poll() is not None:
                # Drain any remaining output from PTY
                try:
                    rlist, _, _ = select.select([master_fd], [], [], 0.15)
                    if rlist:
                        tail = os.read(master_fd, 8192)
                        if tail:
                            _ws_send_frame(sock, 0x2, tail)
                except OSError:
                    pass
                break

            if time.monotonic() - last_active > SSH_IDLE_TTL:
                _ws_send_frame(sock, 0x1, b"\r\n[WrtDesk] Session closed after 15 min idle.\r\n")
                break

            rlist, _, _ = select.select([sock, master_fd], [], [], 1.0)
            if master_fd in rlist:
                try:
                    data = os.read(master_fd, 8192)
                except OSError:
                    break
                if not data:
                    break
                last_active = time.monotonic()
                _ws_send_frame(sock, 0x2, data)

            if sock in rlist:
                frame = _ws_recv_frame(sock)
                if frame is None:
                    break
                opcode, payload = frame
                last_active = time.monotonic()
                if opcode == 0x8:  # Close
                    break
                if opcode == 0x9:  # Ping
                    _ws_send_frame(sock, 0xA, payload)
                    continue
                if opcode in (0x1, 0x2) and payload:
                    if opcode == 0x1 and payload.startswith(b"\x00"):
                        try:
                            ctrl = json.loads(payload[1:].decode("utf-8"))
                            if ctrl.get("type") == "resize":
                                _set_pty_winsize(master_fd, int(ctrl.get("rows", 30)), int(ctrl.get("cols", 110)))
                                continue
                        except Exception:
                            pass
                    os.write(master_fd, payload)
    except (OSError, BrokenPipeError):
        pass
    finally:
        try:
            _ws_send_frame(sock, 0x8, b"")
        except OSError:
            pass
        try:
            os.close(master_fd)
        except OSError:
            pass
        if proc.poll() is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        bot.storage.log_audit(0, router.id, "api:web_ssh_close", True, "closed")
        log.info("Web SSH closed for %s", router.id)


# ---------------------------------------------------------------------------
# Web SSH Terminal HTML Page (xterm.js + offline ANSI fallback + mobile keys)
# ---------------------------------------------------------------------------

def render_ssh_page(router_id: str, router_name: str) -> str:
    rid_js = json.dumps(router_id)
    title = f"SSH · {router_name}"
    lbl_connecting = tr("Подключение…")
    lbl_reconnect = tr("Переподключить")
    lbl_close = tr("Закрыть")
    lbl_placeholder = tr("Введите команду и нажмите Enter…")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="theme-color" content="#070B14">
<title>{title} — WrtDesk</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/css/xterm.min.css">
<style>
  :root{{--bg:#070B14;--card:rgba(15,23,42,.88);--border:rgba(148,163,184,.16);--text:#F1F5F9;--muted:#94A3B8;--green:#10B981;--red:#EF4444;--blue:#3B82F6}}
  *{{box-sizing:border-box;margin:0;padding:0}}
  html,body{{height:100%;height:100dvh;overflow:hidden;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif}}
  .shell{{display:flex;flex-direction:column;height:100%;height:100dvh}}
  .top{{display:flex;align-items:center;gap:10px;padding:10px 14px;background:var(--card);border-bottom:1px solid var(--border);backdrop-filter:blur(12px);flex-shrink:0}}
  .dot{{width:9px;height:9px;border-radius:50%;background:#F59E0B;flex-shrink:0;transition:background .2s}}
  .dot.ok{{background:var(--green);box-shadow:0 0 10px rgba(16,185,129,.7)}}
  .dot.err{{background:var(--red)}}
  .title{{font-weight:700;font-size:15px;letter-spacing:-.2px}}
  .sub{{font-size:12px;color:var(--muted);margin-left:4px}}
  .spacer{{flex:1}}
  .btn{{background:rgba(30,41,59,.85);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:6px 11px;font-size:12px;font-weight:600;cursor:pointer;transition:.15s}}
  .btn:hover{{background:rgba(51,65,85,.9);border-color:rgba(148,163,184,.3)}}
  .btn:active{{transform:scale(.96)}}
  .term-wrap{{flex:1;min-height:0;padding:8px 10px;background:#050810;position:relative;overflow:hidden}}
  #term{{width:100%;height:100%}}
  .bar{{display:flex;gap:6px;padding:8px 12px;padding-bottom:max(8px,env(safe-area-inset-bottom));background:var(--card);border-top:1px solid var(--border);overflow-x:auto;flex-shrink:0}}
  .key{{background:rgba(30,41,59,.9);color:#E2E8F0;border:1px solid var(--border);border-radius:7px;padding:6px 10px;font-size:12px;font-family:ui-monospace,Consolas,monospace;white-space:nowrap;cursor:pointer}}
  .key:hover{{background:rgba(59,130,246,.22);border-color:rgba(59,130,246,.45)}}
  #fallback{{display:none;flex-direction:column;height:100%;gap:8px}}
  #fb-out{{flex:1;overflow:auto;font:13px/1.45 ui-monospace,Consolas,monospace;color:#E2E8F0;white-space:pre-wrap;word-break:break-word;padding:8px}}
  #fb-in{{width:100%;background:#0F172A;color:#F8FAFC;border:1px solid var(--border);border-radius:8px;padding:10px 12px;font:13px ui-monospace,Consolas,monospace}}
</style>
</head>
<body>
<div class="shell">
  <div class="top">
    <span class="dot" id="dot"></span>
    <span class="title">💻 {router_name}</span>
    <span class="sub" id="status">{lbl_connecting}</span>
    <span class="spacer"></span>
    <button class="btn" onclick="connect()">🔄 {lbl_reconnect}</button>
    <button class="btn" onclick="window.close()">✕ {lbl_close}</button>
  </div>
  <div class="term-wrap">
    <div id="term"></div>
    <div id="fallback">
      <div id="fb-out"></div>
      <input id="fb-in" placeholder="{lbl_placeholder}" autocomplete="off" spellcheck="false">
    </div>
  </div>
  <div class="bar">
    <button class="key" onclick="sendKey('\\x03')">Ctrl+C</button>
    <button class="key" onclick="sendKey('\\x04')">Ctrl+D</button>
    <button class="key" onclick="sendKey('\\t')">Tab</button>
    <button class="key" onclick="sendKey('\\x1b')">Esc</button>
    <button class="key" onclick="sendKey('\\x1b[A')">↑</button>
    <button class="key" onclick="sendKey('\\x1b[B')">↓</button>
    <button class="key" onclick="sendKey('logread -f\\n')">logread -f</button>
    <button class="key" onclick="sendKey('free -m; df -h /overlay\\n')">RAM/Disk</button>
    <button class="key" onclick="sendKey('clear\\n')">clear</button>
  </div>
</div>
<script src="https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/lib/xterm.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/@xterm/addon-fit@0.10.0/lib/addon-fit.min.js"></script>
<script>
const ROUTER_ID = {rid_js};
const token = (localStorage.getItem('wrtdesk_api_token') || localStorage.getItem('wd_token') || '').trim();
const apiBase = location.pathname.replace(/\\/ssh\\/[^/]+\\/?$/, '');
const LANG = (localStorage.getItem('wrtdesk_lang') || ((navigator.language||'').toLowerCase().startsWith('ru') ? 'ru' : 'en'));
const T = LANG === 'en' ? {{
  noTok: 'No token — open from WrtDesk',
  noTokMsg: 'Token not found in browser. Open this page from the WrtDesk Web Dashboard.',
  ticket: 'Requesting ticket...',
  authErr: 'Auth error: ',
  connected: 'Connected',
  wsErr: 'WebSocket error',
  closed: 'Disconnected',
  closedMsg: '[Connection closed]',
  netErr: 'Network error'
}} : {{
  noTok: 'Нет токена — откройте через WrtDesk',
  noTokMsg: 'Токен не найден в браузере. Откройте эту страницу из веб-панели WrtDesk.',
  ticket: 'Получение билета…',
  authErr: 'Ошибка авторизации: ',
  connected: 'Подключено',
  wsErr: 'Ошибка WebSocket',
  closed: 'Отключено',
  closedMsg: '[Соединение закрыто]',
  netErr: 'Ошибка сети'
}};
let ws = null, term = null, fitAddon = null, useFallback = false;
const dec = new TextDecoder();

function setStatus(txt, cls) {{
  document.getElementById('status').textContent = txt;
  const d = document.getElementById('dot');
  d.className = 'dot' + (cls ? ' ' + cls : '');
}}

function writeOut(str) {{
  if (term) {{ term.write(str); return; }}
  const el = document.getElementById('fb-out');
  el.textContent += str.replace(/\\x1b\\[[0-9;?]*[ -/]*[@-~]/g, '');
  el.scrollTop = el.scrollHeight;
}}

function sendKey(s) {{
  if (ws && ws.readyState === 1) ws.send(s);
  if (term) term.focus();
}}

function sendResize() {{
  if (!ws || ws.readyState !== 1 || !term) return;
  ws.send('\\x00' + JSON.stringify({{type: 'resize', cols: term.cols, rows: term.rows}}));
}}

function initTerminal() {{
  if (window.Terminal) {{
    term = new window.Terminal({{
      cursorBlink: true,
      fontSize: 14,
      fontFamily: "ui-monospace, 'Cascadia Code', Consolas, Menlo, monospace",
      theme: {{
        background: '#050810', foreground: '#E2E8F0', cursor: '#3B82F6',
        selectionBackground: 'rgba(59,130,246,0.35)',
        black: '#0F172A', red: '#EF4444', green: '#10B981', yellow: '#F59E0B',
        blue: '#3B82F6', magenta: '#A855F7', cyan: '#06B6D4', white: '#F1F5F9'
      }}
    }});
    if (window.FitAddon) {{
      fitAddon = new window.FitAddon.FitAddon();
      term.loadAddon(fitAddon);
    }}
    term.open(document.getElementById('term'));
    if (fitAddon) fitAddon.fit();
    term.onData(d => {{ if (ws && ws.readyState === 1) ws.send(d); }});
    window.addEventListener('resize', () => {{ if (fitAddon) fitAddon.fit(); sendResize(); }});
    term.focus();
  }} else {{
    useFallback = true;
    document.getElementById('term').style.display = 'none';
    document.getElementById('fallback').style.display = 'flex';
    const inp = document.getElementById('fb-in');
    inp.addEventListener('keydown', e => {{
      if (e.key === 'Enter') {{
        sendKey(inp.value + '\\n');
        inp.value = '';
      }}
    }});
  }}
}}

async function connect() {{
  if (ws) {{ try {{ ws.close(); }} catch(_){{}} ws = null; }}
  if (!token) {{
    setStatus(T.noTok, 'err');
    writeOut('\\r\\n[WrtDesk] ' + T.noTokMsg + '\\r\\n');
    return;
  }}
  setStatus(T.ticket, '');
  try {{
    const res = await fetch(`${{apiBase}}/routers/${{encodeURIComponent(ROUTER_ID)}}/ssh-ticket`, {{
      method: 'POST',
      headers: {{'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}},
      body: '{{}}'
    }});
    const j = await res.json();
    if (!res.ok || !j.ok || !j.ticket) {{
      setStatus(j.error || ('HTTP ' + res.status), 'err');
      writeOut(`\\r\\n[WrtDesk] ${{T.authErr}}${{j.error || res.status}}\\r\\n`);
      return;
    }}
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${{proto}}//${{location.host}}${{apiBase}}/ssh/${{encodeURIComponent(ROUTER_ID)}}/ws?ticket=${{encodeURIComponent(j.ticket)}}`;
    ws = new WebSocket(wsUrl);
    ws.binaryType = 'arraybuffer';
    ws.onopen = () => {{
      setStatus(T.connected, 'ok');
      sendResize();
    }};
    ws.onmessage = ev => {{
      if (ev.data instanceof ArrayBuffer) writeOut(dec.decode(ev.data, {{stream: true}}));
      else writeOut(String(ev.data));
    }};
    ws.onerror = () => setStatus(T.wsErr, 'err');
    ws.onclose = () => {{
      setStatus(T.closed, 'err');
      writeOut('\\r\\n\\x1b[33m' + T.closedMsg + '\\x1b[0m\\r\\n');
    }};
  }} catch (e) {{
    setStatus(T.netErr, 'err');
    writeOut(`\\r\\n[WrtDesk] ${{e.message}}\\r\\n`);
  }}
}}

initTerminal();
connect();
</script>
</body>
</html>
"""
