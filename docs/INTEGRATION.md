# WrtDesk Integration API & Webhooks Guide

WrtDesk separates **router fleet management** from **VPN sales / billing**. Any external shop bot (**Remnashop**, **Bedolaga**, custom Telegram bot, CRM, or **n8n**) can integrate with WrtDesk over HTTP JSON + HMAC-SHA256 webhooks.

---

## 1. Enabling the API

In `config.yaml`:

```yaml
modules:
  integration_api: true

integration:
  bind_host: "127.0.0.1"
  bind_port: 21090
  public_api_url: "https://desk.example.com"   # Optional: for /mobile 1-tap iOS/Android links
  allowed_cidrs: ["127.0.0.1/8", "::1/128"]
  outbound_webhook_url: "https://shop.example.com/wrtdesk/webhook"
```

In `.env`:

```env
WRTDESK_INTEGRATION_TOKEN=<64-hex-random-token>
WRTDESK_AGENT_TOKEN=<64-hex-random-token>
WRTDESK_WEBHOOK_SECRET=<64-hex-random-secret>
```

> **Security:** Keep `bind_host: 127.0.0.1` and expose only `/api/v1/` behind HTTPS (`nginx` / Caddy) with TLS 1.3 and rate limiting. Never expose `/api/agent/heartbeat` publicly — agents reach it through their restricted reverse SSH tunnel (`-L 127.0.0.1:21090`).

---

## 2. Authentication

All `/api/v1/*` data endpoints require:

```http
Authorization: Bearer <WRTDESK_INTEGRATION_TOKEN>
```

Static PWA shell endpoints (`/api/v1/app`, `/api/v1/app/manifest.json`, `/api/v1/app/icon.svg`) and `/api/v1/health` do not return any router or user data.

---

## 3. REST Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/health` | Healthcheck (`{"ok": true}`) |
| `GET` | `/api/v1/fleet` | Fleet summary + list of routers with health & owners |
| `GET` | `/api/v1/audit` | Last 25 audit log entries |
| `GET` | `/api/v1/routers/{id}/status` | Single router status, health, owners |
| `POST` | `/api/v1/routers/{id}/action` | Run action: `diag`, `wifi_info`, `logs`, `auto_repair`, `podkop_restart`, `dns_restart`, `split5g`, `reboot` |
| `POST` | `/api/v1/bind-link` | Generate 1-time 7-day Telegram `/start bind_...` link |
| `POST` | `/api/v1/owners/bind` | Bind `telegram_id` to `router_id` directly |
| `POST` | `/api/v1/owners/unbind` | Unbind `telegram_id` (all or specific `router_id`) |
| `POST` | `/api/v1/subscriptions/sync` | Push subscription expiry & traffic from your shop bot |
| `POST` | `/api/v1/notify` | Send a Telegram notification to router owner(s) |
| `GET` | `/api/v1/app` | Built-in Apple iOS / iPadOS / macOS / Web PWA |

---

## 4. Recipes for External Shop Bots (Remnashop / Bedolaga / Custom)

### A. After a customer buys or renews a subscription

1. Sync expiry & renewal link into WrtDesk:

```bash
curl -X POST https://desk.example.com/api/v1/subscriptions/sync \
  -H "Authorization: Bearer $WRTDESK_INTEGRATION_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "router_id": "office-ax3000",
    "client_name": "Ivan",
    "expire_ts": 1805000000,
    "upload_bytes": 0,
    "download_bytes": 0,
    "total_bytes": 0,
    "enabled": true,
    "billing_url": "https://t.me/your_shop_bot?start=renew_office-ax3000"
  }'
```

2. Bind the customer's Telegram ID automatically (or generate a one-time link via `/api/v1/bind-link`):

```bash
curl -X POST https://desk.example.com/api/v1/owners/bind \
  -H "Authorization: Bearer $WRTDESK_INTEGRATION_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"router_id": "office-ax3000", "telegram_id": 123456789, "username": "ivan"}'
```

3. Notify the customer in the router support bot:

```bash
curl -X POST https://desk.example.com/api/v1/notify \
  -H "Authorization: Bearer $WRTDESK_INTEGRATION_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"router_id": "office-ax3000", "text": "✅ Подписка продлена на 30 дней!"}'
```

---

## 5. Outbound Webhooks (HMAC-SHA256)

When `integration.outbound_webhook_url` is set, WrtDesk sends `POST` events:

- `owner.bound` — customer bound a router
- `owner.unbound` — customer unbound from a router
- `router.offline` — router went offline past `offline_min_age_sec`
- `router.online` — router recovered online
- `support.ticket_created` — customer opened a support message or 1-click repair failed

### Headers

- `X-WrtDesk-Event`: event name
- `X-WrtDesk-Timestamp`: Unix timestamp string
- `X-WrtDesk-Signature`: `sha256=<hex>` where HMAC-SHA256 is computed over `f"{timestamp}.".encode() + raw_body` using `WRTDESK_WEBHOOK_SECRET`.

### Python Verification Example

```python
import hashlib, hmac

def verify_wrtdesk_webhook(secret: str, timestamp: str, raw_body: bytes, signature: str) -> bool:
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)
```

### Node.js / n8n Verification Example

```js
const crypto = require('crypto');

function verifyWrtDeskWebhook(secret, timestamp, rawBodyBuffer, signature) {
  const expected = 'sha256=' + crypto
    .createHmac('sha256', secret)
    .update(Buffer.concat([Buffer.from(`${timestamp}.`), rawBodyBuffer]))
    .digest('hex');
  return crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(signature));
}
```

---

## 6. Mobile Access (iOS / iPadOS / macOS / Android)

Run `/mobile` in a **private chat** with the bot as an admin:

- **Apple (Safari PWA):** opens `https://<public_api_url>/api/v1/app#token=<token>`. The `#token=` fragment stays in the browser, is saved to `localStorage`, and cleared from the URL bar immediately. Tap **Share → Add to Home Screen** on iPhone/iPad.
- **Android (`ru.wrtdesk.app`):** opens `wrtdesk://connect?url=...&token=...` for 1-tap configuration.
