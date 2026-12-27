# WrtDesk — Self-Hosted OpenWrt Support & Monitoring Bot

Полностью автономный Open-Source (MIT) Telegram-бот для мониторинга, диагностики и техподдержки парков маршрутизаторов **OpenWrt**.  
Написан на чистом Python 3 (0 обязательных внешних зависимостей — только опциональный `PyYAML`) и поставляется с лёгким `ash`-агентом для OpenWrt.

## Возможности
- **Удобный интерфейс в одном окне**: живой дашборд администратора, карточка роутера, клиентское меню без техжаргона, переключатель нескольких роутеров, раздельные команды в Telegram-меню, команда `/whoami` для быстрого получения `Telegram ID`.
- **Автономный инвентарь**:
  - встроенный `AgentInventory` + лёгкий OpenWrt-агент [`agent/wrtdesk-agent.sh`](agent/wrtdesk-agent.sh) (чистый `ash`, без Python и сторонних пакетов);
  - статический список `routers.yaml` (или `routers.json`) для роутеров по Tailscale / WireGuard / SSH.
- **Тикет-система на базе тем Telegram**: автоматическая тема под каждый роутер в супергруппе (`/init`), двусторонняя переписка, авто-тикет при неудачной самопочинке, одноразовые `/bind`-ссылки (SHA-256, TTL), `/owners`, `/unbind`, `/broadcast` с предпросмотром и защитой от `429 RetryAfter`.
- **Модульная архитектура (`modules:`)**: управление роутерами полностью отделено от биллинга и маршрутизации (`wifi_split5g`, `dns_repair`, опционально `routing_podkop`, `routing_tailscale`, `billing`, `integration_api`).
- **Интеграция с любым существующим продажным ботом / CRM**:
  - Входящий REST API (`/api/v1/bind-link`, `/owners/bind`, `/owners/unbind`, `/subscriptions/sync`, `/routers/{id}/status`, `/notify`).
  - Исходящие HMAC-SHA256 вебхуки (`owner.bound`, `owner.unbound`, `subscription.expiring`).
  - Поддержка `Subscription-Userinfo` (HEAD + GET Range fallback), **3x-ui** и **Remnawave**.

## Быстрый старт (Docker)
```bash
git clone https://github.com/Blackorange0110/wrtdesk.git /opt/wrtdesk
cd /opt/wrtdesk
bash scripts/install.sh
```
1. Пропишите `BOT_TOKEN` в `.env` (и при необходимости `WRTDESK_AGENT_TOKEN` / `WRTDESK_INTEGRATION_TOKEN`).
2. Добавьте ваш `Telegram ID` в `config/config.yaml → telegram.admin_ids` (узнать ID можно командой `/whoami` в самом боте).
3. Проверьте конфигурацию и запустите:
```bash
docker compose run --rm wrtdesk-bot doctor
docker compose up -d
```

> **Для VPS в РФ**: сборка с зеркалом Docker Hub:
> `docker compose build --build-arg BASE_IMAGE=dockerhub.timeweb.cloud/library/python:3.12-slim`

## Лицензия
[MIT License](LICENSE)
