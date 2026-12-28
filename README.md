# 🎛 WrtDesk

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![OpenWrt](https://img.shields.io/badge/OpenWrt-ash%20agent-00B5E2.svg)](agent/wrtdesk-agent.sh)
[![Android APK](https://img.shields.io/badge/Android-32%20KB%20native-3DDC84.svg)](android/)
[![Apple PWA](https://img.shields.io/badge/Apple-iOS%20%2F%20macOS%20PWA-000000.svg)](wrtdesk/integrations/webapp.py)

**Self-hosted Open-Source (MIT) платформа «всё в одном» для управления парками OpenWrt-роутеров и техподдержки клиентов в Telegram.**

- **0 обязательных внешних Python-зависимостей** (только стандартная библиотека + опциональный `PyYAML`).
- **0 сторонних хабов и прослоек** — свой лёгкий OpenWrt `ash`-агент (`procd` + `/etc/sysupgrade.conf`) по защищённому reverse-SSH.
- **Универсальная поддержка Podkop + Tachyon (v1 / v2)** с авто-определением движка на каждом роутере.
- **4 интерфейса из одной коробки:** Telegram-бот (клиенты + админка + тикеты), нативное Android-приложение (~32 КБ, 0 сторонних библиотек), встроенное Apple iOS/iPadOS/macOS PWA и REST API + HMAC-вебхуки.

---

## ✨ Возможности `v1.0.0`

### 👤 Безопасный личный кабинет клиента (Telegram `2 + 2 + 1`)
- **⚡ Проверить интернет** — быстрая проверка ключевых сервисов с понятным выводом (`отлично · 0.3 сек`).
- **🔧 Починить в 1 клик** — мягкий перезапуск Podkop/Tachyon (или DNS) без отключения Wi-Fi, с кулдауном и автоматическим созданием тикета мастеру при сохранении проблемы.
- **📶 Мои сети Wi-Fi** — просмотр имён сетей 2.4 / 5 GHz (без вывода пароля).
- **⏳ Моя подписка** — остаток дней и кнопка продления (опциональный модуль `billing`).
- **🆘 Написать мастеру** — прямая связь через супергруппу с темами (`/init`).
- **Никаких опасных действий для клиента:** перезагрузка, правки `uci`/`nftables`/Wi-Fi и бэкапы жёстко закрыты только для администраторов.

### 🎛 Панель администратора (Telegram + Android + Apple PWA)
- **📡 Парк и 🩺 Сводка здоровья:** фильтры (`Все / Онлайн / Офф / Сбои`), температура, RAM/Overlay, умная обработка mesh-сателлитов (чип `Mesh` без ложных алертов).
- **🌐 Прокси-узлы (Clash API `:9090`):** просмотр активных групп (`URLTest`/`Selector`), выбранной ноды и пинга (ms) — с автоподхватом `clash_api_secret` из Tachyon / Sing-box.
- **📥 Обновить списки (`list_update`)** без полной перезагрузки роутера.
- **🧭 Проверка маршрута домена (`/route <id> <domain>`):** FakeIP (прокси) vs Direct + скорость ответа HTTPS с роутера.
- **🩺 Global Check:** сводка движка, версии, ядра, FakeIP, таблиц `nftables` и памяти без захода в LuCI.
- **💾 Бэкап OpenWrt (`sysupgrade -b -`):** 1-клик снятие `.tar.gz`, проверка целостности, хранение на сервере с ротацией последних 5 архивов, отправка файла в Telegram + скачивание по REST API.
- **➕ Безопасное подключение роутеров (`/addrouter`):** автовыделение свободного порта `201xx`, однострочная установка на OpenWrt и **уникальный `ed25519`-ключ** на каждый роутер с правами `restrict,port-forwarding,permitlisten="127.0.0.1:<port>",permitopen="127.0.0.1:<api_port>",command="/bin/false"`.
- **🔄 Атомарный перенос роутера (`/rebind <old_id> <new_id>`):** перенос владельца и подписки при замене оборудования клиента в одной SQLite-транзакции с защитой от конфликтов.
- **📱 1-тап мобильный доступ (`/mobile`):** готовые ссылки для **iPhone / iPad / Mac** (Safari PWA → «На экран «Домой»», без App Store) и **Android** (`wrtdesk://connect?...`).

---

## 📚 Документация / Documentation

- 📘 **Руководство / Manual:**
  - 🇷🇺 [Русский — docs/MANUAL.md](docs/MANUAL.md)
  - 🇬🇧 [English — docs/MANUAL.en.md](docs/MANUAL.en.md)
  - 🇨🇳 [中文 — docs/MANUAL.zh.md](docs/MANUAL.zh.md)
  - 🇸🇦 [العربية — docs/MANUAL.ar.md](docs/MANUAL.ar.md)
  - 🇹🇭 [ไทย — docs/MANUAL.th.md](docs/MANUAL.th.md)
- 🔌 **[REST API & Webhooks — docs/INTEGRATION.md](docs/INTEGRATION.md)**: интеграция с Remnashop, Bedolaga, n8n и любыми продажными ботами (примеры на Python и Node.js).

---

## 🚀 Быстрый старт (в 1 команду)

```bash
curl -fsSL https://raw.githubusercontent.com/Blackorange0110/wrtdesk/main/scripts/install.sh | sudo bash
```

Или вручную:

```bash
git clone https://github.com/Blackorange0110/wrtdesk.git /opt/wrtdesk-bot
cd /opt/wrtdesk-bot
python3 -m wrtdesk.cli init --dir .
# Заполните .env и config/config.yaml
python3 -m wrtdesk.cli --config config/config.yaml --env .env --data-dir data doctor
docker compose up -d --build
```

Подробная пошаговая инструкция (включая `systemd` и `nginx` HTTPS) — в **[docs/MANUAL.md](docs/MANUAL.md)**.

## 🧪 Тесты

```bash
python3 -m unittest discover -s tests -v
```

## 📄 Лицензия

MIT — см. [LICENSE](LICENSE).
