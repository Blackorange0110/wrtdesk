# WrtDesk — Self-Hosted OpenWrt Support & Monitoring Bot

Коробочный Telegram-бот техподдержки, диагностики и мониторинга парков маршрутизаторов OpenWrt.  
Работает в связке с **OWRT Hub** (`luci-app-owrt-remote`, Open-Core / MIT) или автономно через `routers.yaml`.

## Возможности
- **Инвентарь роутеров**: локальный API OWRT Hub (`/api/bot/*`), прямое read-only чтение `hub.db` (`?mode=ro`), автономный `routers.yaml` или комбинированный режим (`composite`).
- **Диагностика и 1-клик починки**: проверка доступности контрольных URL, Podkop restart, разделение 5 GHz (с защитой mesh-узлов), восстановление `tailscale0`, перезапуск `dnsmasq`, комплексная автопочинка.
- **Контроль подписок**: `Subscription-Userinfo` (HEAD + GET Range fallback), **3x-ui** (MHSanaei v3.x и legacy v2.x inbounds), **Remnawave** (v3.x REST API), ежедневная проверка `/expiring` и авто-напоминания владельцам.
- **Админ-группа с темами**: автоматическое создание темы под каждый роутер, двусторонняя переписка с клиентом, авто-тикет при неудачной самопочинке, интерактивные `/fleet`, `/servers`, `/owners`, `/bind` (одноразовые ссылки с SHA-256 и TTL), `/unbind`, `/broadcast` с предпросмотром и защитой от rate-limit.
- **Офлайн-лицензия Ed25519**: без облачных «килл-свичей», с Perpetual Fallback.

## Быстрый старт (Docker)
```bash
cp .env.example .env
mkdir -p config data keys
cp config.example.yaml config/config.yaml
cp messages.ru.example.yaml config/messages.yaml
cp routers.example.yaml config/routers.yaml
chmod 600 .env

# Заполните BOT_TOKEN в .env и admin_ids в config/config.yaml
docker compose build
docker compose run --rm wrtdesk-bot doctor
docker compose up -d
```

## Лицензия
Коммерческая (Commercial Source-Available), см. `LICENSE-COMMERCIAL.md`.
Ядро OWRT Hub (`luci-app-owrt-remote`) распространяется отдельно под лицензией MIT.
