# 🎛 WrtDesk

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![OpenWrt](https://img.shields.io/badge/OpenWrt-ash%20agent-00B5E2.svg)](agent/wrtdesk-agent.sh)
[![Android APK](https://img.shields.io/badge/Android-33%20KB%20native-3DDC84.svg)](android/)
[![Apple PWA](https://img.shields.io/badge/Apple-iOS%20%2F%20macOS%20PWA-000000.svg)](wrtdesk/integrations/webapp.py)

**Единственный открытый (MIT) self-hosted комплект «всё в одном» для управления парками OpenWrt-роутеров и техподдержки клиентов: парк + клиентский Telegram self-service + тикеты + биллинг + 3 интерфейса + Web SSH / LuCI + Podkop & Tachyon.**

- **0 обязательных внешних Python-зависимостей** (чистая стандартная библиотека Python 3.10+ и опциональный `PyYAML`).
- **0 сторонних хабов и прослоек** — свой лёгкий OpenWrt `ash`-агент (`procd` + `/etc/sysupgrade.conf`) по защищённому reverse-SSH.
- **Универсальная поддержка Podkop + Tachyon (v1 / v2)** с автоопределением движка на каждом роутере.
- **4 интерфейса из одной коробки:** Telegram-бот (клиенты + админка + тикеты), анимированная **веб-панель / Apple iOS/iPadOS/macOS PWA**, нативное **Android-приложение** (~33 КБ, 0 сторонних библиотек) и **REST API + HMAC-вебхуки**.

---

## ✨ Возможности `v1.3.0`

### 👤 Безопасный личный кабинет клиента (Telegram `2 + 2 + 1`)
- **⚡ Проверить интернет** — быстрая проверка ключевых сервисов с понятным выводом (`отлично · 0.3 сек`).
- **🔧 Починить в 1 клик** — мягкий перезапуск Podkop/Tachyon (или DNS) без отключения Wi-Fi, с кулдауном и автоматическим созданием тикета мастеру при сохранении проблемы.
- **📶 Мои сети Wi-Fi** — просмотр имён сетей 2.4 / 5 GHz (без вывода пароля).
- **⏳ Моя подписка** — остаток дней и кнопка продления (опциональный модуль `billing`).
- **🆘 Написать мастеру** — прямая связь через супергруппу с темами (`/init`).
- **Никаких опасных действий для клиента:** Web SSH, LuCI, перезагрузка, правки `uci`/`nftables`/Wi-Fi и бэкапы жёстко закрыты только для администраторов.

### 🎛 Панель администратора (Telegram + Web/Apple PWA + Android)
- **💻 Интерактивный Web SSH (WSS + PTY):** настоящий терминал роутера прямо в браузере (цвета, `Tab`, `Ctrl+C`, `htop`, `vi`, `logread -f`, мобильная панель быстрых клавиш, одноразовый 45с ticket, автозакрытие через 15 мин простоя).
- **⚙️ Админка LuCI в 1 клик:** встроенный on-demand reverse-proxy поверх уже существующего reverse-SSH туннеля (автодетект `80`/`443`, `HttpOnly; Secure` cookie на 30 мин, поддержка OpenWrt 23/24/25) + кнопка копирования SSH/LuCI-команды для ПК.
- **📡 Парк и 🩺 Сводка здоровья:** адаптивная 1/2/3-колоночная сетка для ПК, фильтры (`Все / Онлайн / Офф / Сбои`), температура, RAM/Overlay, умная обработка mesh-сателлитов (чип `Mesh` без ложных алертов).
- **🌐 Прокси-узлы (Clash API `:9090`) и `/switch`:** просмотр активных групп (`URLTest`/`Selector`), пинга (ms) и переключение прокси-ноды прямо из бота (`/switch <id> <group> <node>`) с автоподхватом `clash_api_secret`.
- **📥 Обновить списки (`list_update`)**, **🧭 Проверка маршрута домена (`/route <id> <domain>`)** и **🩺 Global Check**.
- **💾 Бэкап OpenWrt (`sysupgrade -b -`) и автобэкапы:** 1-клик снятие `.tar.gz`, проверка целостности, хранение на сервере с ротацией 5 архивов, отправка в Telegram, прямое скачивание из веб-панели/API и встроенное еженедельное расписание автобэкапов всего парка.
- **➕ Безопасное подключение роутеров (`/addrouter`):** автовыделение порта `201xx`, 1-строчная установка на OpenWrt и уникальный `ed25519`-ключ с `restrict,port-forwarding,permitlisten="127.0.0.1:<port>",permitopen="127.0.0.1:<api_port>",command="/bin/false"`.
- **🔄 Атомарный перенос роутера (`/rebind <old_id> <new_id>`):** перенос владельца и подписки при замене оборудования клиента в одной SQLite-транзакции.
- **📱 1-тап мобильный и веб-доступ (`/mobile`):** готовые ссылки для **ПК / iPhone / iPad / Mac** (Safari PWA → «На экран «Домой»») и **Android** (`wrtdesk://connect?...`).
- **🌍 Полная RU / EN локализация интерфейса:** `language: ru|en` (или `WRTDESK_LANG=en`) в Telegram-боте, мгновенный переключатель `RU / EN` в веб-панели и Web SSH, автовыбор языка в Android-приложении.

---

## 📚 Документация / Documentation

- 📘 **Руководство / Manual:**
  - 🇷🇺 [Русский — docs/MANUAL.md](docs/MANUAL.md)
  - 🇬🇧 [English — docs/MANUAL.en.md](docs/MANUAL.en.md)
  - 🇨🇳 [中文 — docs/MANUAL.zh.md](docs/MANUAL.zh.md)
  - 🇸🇦 [العربية — docs/MANUAL.ar.md](docs/MANUAL.ar.md)
  - 🇹🇭 [ไทย — docs/MANUAL.th.md](docs/MANUAL.th.md)
- 🔌 **[REST API & Webhooks — docs/INTEGRATION.md](docs/INTEGRATION.md)**: интеграция с Remnashop, Bedolaga, `rw-custom-subpage`, n8n и любыми продажными ботами.
- 📝 **[История версий — CHANGELOG.md](CHANGELOG.md)**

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

Подробная пошаговая инструкция (включая `systemd` и `nginx` HTTPS с WebSocket) — в **[docs/MANUAL.md](docs/MANUAL.md)**.

## 🧪 Тесты

```bash
python3 -m unittest discover -s tests -v
```

## 📄 Лицензия

MIT — см. [LICENSE](LICENSE).
