# WrtDesk

**Self-hosted Open-Source (MIT) Telegram support bot, OpenWrt fleet monitor, REST API, native Android app & Apple iOS/macOS PWA.**

Zero mandatory Python dependencies (stdlib + optional `PyYAML`), zero third-party hub dependencies.

## Features

- **Safe client self-service (Telegram):** clean `2+2+1` menu — check internet, 1-click soft VPN/DNS restart (with cooldown & auto-ticket escalation), view Wi-Fi SSIDs, check subscription, contact support. Zero destructive operations exposed to clients.
- **Productive admin panel (Telegram):** live fleet dashboard, health summary, filters (`All / Online / Offline / Issues`), mesh-satellite aware alerting, router card (diagnostics, logs & RAM, Podkop/DNS restart, 5G split, 2-step reboot), audit log, broadcasts, forum-topic ticket group (`/init`).
- **Secure 2-step router onboarding (`/addrouter`):** automatic port allocation (`20101..20999`), one-line OpenWrt `ash` agent installer (`procd` + `/etc/sysupgrade.conf`), per-router unique `ed25519` key written with strict `restrict,port-forwarding,permitlisten="127.0.0.1:<port>",permitopen="127.0.0.1:<api_port>",command="/bin/false"`.
- **Native Android App (`android/`, `ru.wrtdesk.app`):** pure Android SDK, 0 external libraries, ~30 KB signed Release APK, 1-tap `wrtdesk://connect` onboarding.
- **Built-in Apple iOS / iPadOS / macOS PWA (`/api/v1/app`):** full-screen dark-mode web app with Safari **Add to Home Screen** support and 1-tap `#token=` onboarding (no App Store required).
- **Universal Shop-Bot Integration:** REST API (`/api/v1/*`) + HMAC-SHA256 outbound webhooks for Remnashop, Bedolaga, custom bots, or n8n. See [docs/INTEGRATION.md](docs/INTEGRATION.md).

## Documentation

- 📘 **Полное руководство (RU):** [docs/MANUAL.md](docs/MANUAL.md) — установка, `/addrouter`, админка, клиентское меню, Apple PWA, Android Release APK и FAQ.
- 🔌 **API & Webhooks (EN):** [docs/INTEGRATION.md](docs/INTEGRATION.md) — REST API, Remnashop/Bedolaga/n8n recipes, HMAC-SHA256 verification.

## Quick Start

### 1. Initialize configuration

```bash
python3 -m wrtdesk.cli init --dir .
```

Fill `.env` (`BOT_TOKEN`, `WRTDESK_AGENT_TOKEN`, `WRTDESK_INTEGRATION_TOKEN`) and `config/config.yaml`.

### 2. Verify setup

```bash
python3 -m wrtdesk.cli --config config/config.yaml --env .env --data-dir data doctor
```

### 3. Run (systemd or Docker)

```bash
# Direct / systemd
python3 -m wrtdesk.cli --config config/config.yaml --env .env --data-dir data run

# Docker Compose
docker compose up -d --build
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
