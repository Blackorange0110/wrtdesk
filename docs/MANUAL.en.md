# 📘 WrtDesk Complete User & Administrator Manual

🇷🇺 [Русский](MANUAL.md) | 🇬🇧 **English** | 🇨🇳 [中文](MANUAL.zh.md) | 🇸🇦 [العربية](MANUAL.ar.md) | 🇹🇭 [ไทย](MANUAL.th.md)

**WrtDesk** is a self-hosted, open-source (MIT) platform for monitoring, diagnosing, and supporting OpenWrt router fleets.

- **Zero mandatory Python dependencies** (Python standard library + optional `PyYAML`).
- **4 interfaces out of the box:** Telegram bot (clients + admin panel + forum tickets), native Android app (~32 KB, 0 third-party libraries), built-in Apple iOS/iPadOS/macOS PWA, and REST API + HMAC-SHA256 webhooks for external shop bots.
- **Universal Podkop + Tachyon (v1 / v2) support** with automatic engine detection per router.

---

## 1. Architecture

```mermaid
flowchart LR
    R1["OpenWrt Router #1<br/>(wrtdesk-agent / procd)"] -->|"Reverse SSH (-R 20101, -L 21090)<br/>restrict,port-forwarding"| S["WrtDesk Server<br/>(Telegram Bot + SQLite + API :21090)"]
    R2["OpenWrt Router #N<br/>(wrtdesk-agent / procd)"] -->|"Unique per-router ed25519 key"| S
    S <-->|"Bot API"| TG["Telegram<br/>(Clients + Admin + Ticket Group)"]
    S -->|"127.0.0.1:21090"| NX["Nginx HTTPS<br/>(TLS 1.3 + rate-limit)"]
    NX <-->|"Bearer Token"| AND["Android App<br/>(ru.wrtdesk.app)"]
    NX <-->|"Safari PWA (/api/v1/app)"| IOS["iPhone / iPad / Mac<br/>(Add to Home Screen)"]
    NX <-->|"REST API + HMAC Webhooks"| SHOP["External Shop Bot<br/>(Remnashop / Bedolaga / n8n)"]
```

### Security Principles
- **No open ports on routers:** every router opens a reverse SSH tunnel using a **unique `ed25519` key** locked down with OpenSSH restrictions (`restrict,port-forwarding,permitlisten="127.0.0.1:<port>",permitopen="127.0.0.1:21090",command="/bin/false"`). No shell access, no cross-router port hijacking.
- **Agent endpoint `/api/agent/heartbeat` is loopback-only** (`127.0.0.1`) — never exposed to the public Internet.
- **Zero destructive actions for clients:** end users cannot reboot routers, edit `uci`/`nftables`/Wi-Fi, or access backups — only read-only checks, 1-click soft VPN/DNS restart (with cooldown), and support tickets.
- **Secrets live only in `.env`** (never in `config.yaml` or Git). One-time `/bind` links are stored as SHA-256 hashes.

---

## 2. Server Installation

### Step 1. Clone & initialize
```bash
git clone https://github.com/Blackorange0110/wrtdesk.git /opt/wrtdesk-bot
cd /opt/wrtdesk-bot
python3 -m wrtdesk.cli init --dir .
```

### Step 2. Configure `.env`
Generate random secrets (`openssl rand -hex 32`) and save them in `/opt/wrtdesk-bot/.env`:
```env
BOT_TOKEN=1234567890:AAF...
WRTDESK_AGENT_TOKEN=<64-hex-agent-token>
WRTDESK_INTEGRATION_TOKEN=<64-hex-api-and-mobile-token>
WRTDESK_WEBHOOK_SECRET=<64-hex-hmac-secret>
```
Restrict permissions: `chmod 600 /opt/wrtdesk-bot/.env`.

### Step 3. Generate server SSH key for router access
```bash
ssh-keygen -t ed25519 -N "" -f /opt/wrtdesk-bot/keys/router_ed25519
chmod 600 /opt/wrtdesk-bot/keys/router_ed25519
```

### Step 4. Configure `config/config.yaml`
Minimal production config (see `config.example.yaml` for all options):
```yaml
brand:
  name: "WrtDesk"
  support_handle: "@your_support"

modules:
  wifi_split5g: true
  dns_repair: true
  routing_podkop: true
  billing: true
  integration_api: true

integration:
  bind_host: "127.0.0.1"
  bind_port: 21090
  public_api_url: "https://desk.example.com"
  allowed_cidrs: ["127.0.0.1/8", "::1/128"]

telegram:
  admin_ids: [123456789]   # Run /whoami in bot chat to get your ID

inventory:
  mode: "agent"
  agent:
    enabled: true
    online_ttl_sec: 300

agent_provisioning:
  server_host: "<your-server-ip-or-domain>"
  server_user: "root"
  server_ssh_port: 22
  port_range_start: 20101
  port_range_end: 20999
  authorized_keys_path: "/root/.ssh/authorized_keys"
```

### Step 5. Verify & Run
```bash
python3 -m wrtdesk.cli --config config/config.yaml --env .env --data-dir data doctor
docker compose up -d --build
```
Or run directly via `systemd`:
```ini
[Unit]
Description=WrtDesk Router Support Telegram Bot
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/wrtdesk-bot
ExecStart=/usr/bin/python3 -m wrtdesk.cli --config /opt/wrtdesk-bot/config/config.yaml --env /opt/wrtdesk-bot/.env --messages /opt/wrtdesk-bot/config/messages.yaml --data-dir /opt/wrtdesk-bot/data run
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

### Step 6. Nginx HTTPS Reverse Proxy (for Android & Apple PWA without VPN/Tailscale)
```nginx
limit_req_zone $binary_remote_addr zone=wrtdesk_api:10m rate=10r/s;

server {
    listen 443 ssl http2;
    server_name desk.example.com;

    ssl_certificate     /etc/letsencrypt/live/desk.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/desk.example.com/privkey.pem;

    # Proxy ONLY /api/v1/ (keep /api/agent/heartbeat loopback-only!)
    location ^~ /api/v1/ {
        limit_req zone=wrtdesk_api burst=20 nodelay;
        proxy_pass http://127.0.0.1:21090/api/v1/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 90s;
        proxy_send_timeout 90s;
    }

    location / {
        return 404;
    }
}
```

---

## 3. Onboarding a New OpenWrt Router (`/addrouter`)

1. In the Telegram bot, tap **Fleet → ➕ Add Router** (or send `/addrouter office-ax3000`).
2. The bot automatically allocates the next free port (`201xx`) and generates a **single SSH command**.
3. Paste the command into your OpenWrt router's SSH shell:
   - Installs the pure-`ash` agent `/usr/bin/wrtdesk-agent.sh` and `procd` service `/etc/init.d/wrtdesk-agent`.
   - Registers persistence in `/etc/sysupgrade.conf`.
   - Generates a **unique `ed25519` key** and prints `TUNNEL_PUBKEY:ssh-ed25519 AAAA...`.
4. Send that line back to the bot — it validates the key format and writes it to `authorized_keys` with strict `restrict,port-forwarding,permitlisten="127.0.0.1:<port>"`. Within 10–15 seconds the router appears online.

---

## 4. Administrator Features (Telegram)

Open the admin dashboard with `/admin` (or `/start` in private chat):

- **Fleet & Health Summary:** filters (`All / Online / Offline / Issues`), temperature, RAM/Overlay, mesh-satellite awareness (mesh satellites without Podkop/Tachyon are not flagged as errors).
- **Router Card:** `Auto-repair`, `Diagnostics`, `Logs & RAM`, `VPN Restart (Podkop/Tachyon)`, `DNS Restart`, `Proxy Nodes` (Clash API `:9090` with automatic `clash_api_secret` detection), `Update Lists`, `Global Check`, **`💾 Backup`** (`sysupgrade -b -`, gzip/tar validation, 5-archive rotation, sent directly to Telegram), `Split 5G`, `Bind Link`, `Subscription`, 2-step `Reboot`.
- **`/route <router_id> <domain>`:** check whether a domain resolves to FakeIP (proxy) or real IP (direct) + HTTPS latency from the router.
- **`/rebind <old_id> <new_id>`:** atomically transfer owner(s) and subscription to a replacement router in one SQLite transaction with conflict rollback and optional client notification.
- **`/bind`, `/owners`, `/unbind`, `/broadcast <text>`, `/init`** (bind a Telegram forum supergroup for per-router ticket topics).

---

## 5. Client Experience (Safe `2 + 2 + 1` Menu)

After clicking a one-time `/bind` link, the router owner gets 5 safe buttons:
- **⚡ Check Internet** — human-readable latency report.
- **🔧 1-Click Fix** — soft Podkop/Tachyon/DNS restart with cooldown (auto-creates a support ticket if still failing).
- **📶 My Wi-Fi Networks** — displays 2.4 / 5 GHz SSIDs (passwords are never exposed).
- **⏳ My Subscription** — expiry date and renewal button (optional `billing` module).
- **🆘 Contact Support** — routes messages directly to the router's forum topic.

---

## 6. Web Dashboard (PC) & Mobile Apps (`/mobile`)

> **Important:** opening `https://<your-domain>/api/v1/app` directly without a token intentionally returns **`HTTP 401: unauthorized`** to protect fleet data. Always use the 1-tap link from **`/mobile`** in a **private chat** with the bot (or click `⚙️` and paste `WRTDESK_INTEGRATION_TOKEN`).

Run `/mobile` in a **private chat** with the bot as an admin:

- **💻 Desktop Browser (Windows / Mac / Linux) & 🍏 Apple (iPhone / iPad / Mac — Safari PWA):** open the first link (`#token=...`) in any desktop browser or Safari (the `#token=` fragment stays in the browser and is never sent to the server). On iPhone/iPad, tap **Share → Add to Home Screen** for a full-screen native-like app without the App Store.
- **🤖 Android (`ru.wrtdesk.app`):** install `WrtDesk-v1.0.0.apk` (~32 KB, 0 external libraries) and tap the `wrtdesk://connect?...` link for 1-tap setup.

---

## 7. Shop-Bot Integration & FAQ

- See [docs/INTEGRATION.md](INTEGRATION.md) for REST API endpoints, Remnashop / Bedolaga / n8n recipes, and HMAC-SHA256 webhook verification.
- **Self-router restart timeout:** if your phone is connected to the Wi-Fi of the *same* router whose Podkop/Tachyon you restart, the TCP session briefly drops while the restart completes on the router — just tap **Check Internet** after 5–10 seconds.
- **Updating WrtDesk on the server:** `cd /opt/wrtdesk-bot && git pull origin main && systemctl restart wrtdesk-bot` (or `docker compose up -d --build`).

---

## 8. What's New in `v1.1.0` — `v1.2.0`: Web SSH, LuCI Proxy, `/switch`, Auto-Backups & `install.sh`

- **1-Command Installer:** `curl -fsSL https://raw.githubusercontent.com/Blackorange0110/wrtdesk/main/scripts/install.sh | sudo bash`
- **💻 Interactive Web SSH (WSS + PTY):** Full terminal in the Web Dashboard (`/api/v1/app`) with colors, `Tab`, `Ctrl+C`, `htop`, `vi`, mobile quick-key bar, one-time 45s ticket, and 15-minute idle auto-close.
- **⚙️ 1-Click LuCI Reverse Proxy:** On-demand SSH port-forward (`80`/`443` auto-detect) with `HttpOnly; Secure` 30-min cookie session, OpenWrt 23/24/25 path rewriting, and 1-click PC SSH/LuCI command copy. *(Configure `nginx` with WebSocket `Upgrade/Connection`, `proxy_read_timeout 960s` on `/ssh/`, `burst=120` on `/luci/`, and `X-WrtDesk-Prefix` header.)*
- **🌐 Proxy Switching (`/switch <router_id> <group> <node>`):** Switch active Clash API selector nodes from Telegram or REST API.
- **💾 Scheduled Fleet Auto-Backups:** Weekly automatic `sysupgrade -b -` backups across all online routers (keep last 5 per router) + direct `.tar.gz` download button in the Web Dashboard.
