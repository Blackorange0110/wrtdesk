# Changelog

All notable changes to **WrtDesk** are documented in this file.

## [1.3.0] — 2026-12-28

### Added
- **Full RU / EN UI Localization (`wrtdesk/i18n.py`, `wrtdesk/locales/en/core.json`):**
  - **Telegram Bot & Backend:** instance-wide `language: ru|en` in `config.yaml` (or `WRTDESK_LANG=en`), 341 translated keys with AST guard tests (`tests/test_i18n.py`) guaranteeing zero untranslated literals and 100% placeholder parity.
  - **Web Dashboard & Web SSH:** instant `RU / EN` toggle button in the top bar (persisted in `localStorage.wrtdesk_lang`, auto-detected from browser language).
  - **Android App (`v1.3.0`):** automatic Russian / English UI following device locale (`I18n.java`).
- **Shop-Bot Integration Example (`examples/shop_bot_integration.py`):** runnable zero-dependency `WrtDeskShopClient` + HMAC-SHA256 webhook receiver + `--selftest` E2E runner.

### Fixed
- Removed hardcoded SSH jump host from Web Dashboard PC SSH/LuCI command (now uses `agent_provisioning.server_host` from `config.yaml`).

## [1.2.0] — 2026-12-28

### Added
- **Interactive Web SSH (`wrtdesk/integrations/web_remote.py`):** RFC 6455 WebSocket + PTY terminal right in the Web Dashboard (`xterm.js` + offline ANSI fallback + mobile quick-key bar), authenticated via single-use 45s tickets with 15-minute idle auto-close and audit logging.
- **1-Click LuCI Reverse Proxy:** On-demand SSH port-forwarding (`80`/`443` auto-detect) with single-use entry exchange → `HttpOnly; Secure` 30-min cookie session, OpenWrt 23/24/25 HTML/JS/CSS & JSON-escaped path rewriting (`\/luci-static\/`), per-tunnel concurrency semaphore (`4`) + 3× retry, and 1-click PC SSH/LuCI command copy.
- **Upgraded Animated Web Dashboard / Apple PWA (`/api/v1/app`):** Glassmorphism dark theme, responsive 1/2/3-column desktop grid, View Transitions, native `<dialog>` modals, shimmer skeletons, toast notifications, and direct `.tar.gz` backup download.
- **Shop-Bot Recipe (`docs/INTEGRATION.md`):** Ready-to-use "My Router (OpenWrt)" tab recipe for Remnawave / Bedolaga / `rw-custom-subpage` shop bots.

## [1.1.0] — 2026-12-28

### Added
- **1-Command Server Installer (`scripts/install.sh`):** Interactive setup for `systemd`, `.env`, `config.yaml`, and `wrtdesk doctor`.
- **Proxy Node Switching (`/switch <router_id> <group> <node>`):** Switch active Clash API `Selector` nodes from Telegram and REST API (`action: proxy_switch`).
- **Scheduled Fleet Auto-Backups:** Built-in weekly `sysupgrade -b -` auto-backups across all online routers with rotation (`keep=5`).
- **Mobile Backup Support:** Added OpenWrt Backup button to Apple PWA and Android Release APK `v1.1.0` (~33 KB).
- **5-Language Documentation:** Full manuals in Russian (`MANUAL.md`), English (`MANUAL.en.md`), Chinese (`MANUAL.zh.md`), Arabic (`MANUAL.ar.md`), and Thai (`MANUAL.th.md`).

## [1.0.0] — 2026-12-27

### Added
- 100% autonomous MIT Open-Source OpenWrt fleet support & monitoring platform with 0 mandatory Python dependencies.
- Lightweight `ash` OpenWrt agent (`agent/wrtdesk-agent.sh`), `/addrouter` with per-router restricted `ed25519` keys, atomic `/rebind`, 1-click OpenWrt backups, universal Podkop + Tachyon (v1/v2) support, safe `2+2+1` client Telegram cabinet, admin ticket supergroup, REST API + HMAC-SHA256 webhooks, Apple PWA, and native Android Release APK.
