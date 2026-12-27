# AGENTS.md — WrtDesk Bot (Commercial Add-on for OWRT Hub)

- Проект: коробочный self-hosted Telegram-бот техподдержки, диагностики и мониторинга парков OpenWrt-роутеров (**WrtDesk**), работающий в связке с **Blackorange (OWRT) Hub** (Open-Core) или автономно через `routers.yaml`.
- Модель лицензирования: Open-Core — `luci-app-owrt-remote` (Hub Core) остаётся под MIT, `wrtdesk-bot` поставляется под коммерческой лицензией (Commercial Source-Available) с офлайн-ключом Ed25519 (Perpetual Fallback).
- Тестовая инфраструктура: VPS `test-server` (`198.51.100.20`), локальные/Docker mock-стенды 3x-ui и Remnawave, тестовые роутеры `RB03` и `Cudy TR3000`.
- Ограничения:
  - Запрещено изменять боевой `prod-server` и боевой парк роутеров.
  - Запрещено сохранять секреты, токены ботов, пароли панелей и приватные ключи (SSH, Ed25519) в репозитории и файлах памяти.
  - Назначенный автор `STATE.md`: основной агент.
