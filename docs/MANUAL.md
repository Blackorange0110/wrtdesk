# 📘 Полное руководство пользователя и администратора WrtDesk

🇷🇺 **Русский** | 🇬🇧 [English](MANUAL.en.md) | 🇨🇳 [中文](MANUAL.zh.md) | 🇸🇦 [العربية](MANUAL.ar.md) | 🇹🇭 [ไทย](MANUAL.th.md)

**WrtDesk** — автономная self-hosted платформа (лицензия MIT) для мониторинга, диагностики и клиентской поддержки парков OpenWrt-роутеров.

- **0 обязательных внешних Python-зависимостей** (стандартная библиотека + опциональный `PyYAML`).
- **4 интерфейса управления из одной коробки:** Telegram-бот (клиенты + админка), нативное Android-приложение (~30 КБ), встроенное Apple PWA для iPhone/iPad/Mac и REST API + HMAC-вебхуки для внешних продажных ботов.

---

## 1. Архитектура системы

```mermaid
flowchart LR
    R1["OpenWrt Роутер #1<br/>(wrtdesk-agent / procd)"] -->|"Reverse SSH (-R 20101, -L 21090)<br/>restrict,port-forwarding"| S["Сервер WrtDesk<br/>(Telegram-бот + SQLite + API :21090)"]
    R2["OpenWrt Роутер #N<br/>(wrtdesk-agent / procd)"] -->|"Уникальный ed25519 ключ"| S
    S <-->|"Bot API"| TG["Telegram<br/>(Клиенты + Админка + Группа тикетов)"]
    S -->|"127.0.0.1:21090"| NX["Nginx HTTPS<br/>(TLS 1.3 + rate-limit)"]
    NX <-->|"Bearer Token"| AND["Android App<br/>(ru.wrtdesk.app)"]
    NX <-->|"Safari PWA (/api/v1/app)"| IOS["iPhone / iPad / Mac<br/>(На экран «Домой»)"]
    NX <-->|"REST API + HMAC Webhooks"| SHOP["Внешний продажный бот<br/>(Remnashop / Bedolaga / n8n)"]
```

### Главные принципы безопасности
- **Никаких открытых портов на роутерах:** каждый роутер сам поднимает обратный SSH-туннель к серверу по **уникальному `ed25519`-ключу** с жёсткими ограничениями OpenSSH (`restrict,port-forwarding,permitlisten="127.0.0.1:<port>",permitopen="127.0.0.1:21090",command="/bin/false"`). Даже при физическом взломе одного роутера злоумышленник не получит shell на сервере и не сможет занять чужой порт.
- **Эндпоинт агентов `/api/agent/heartbeat` закрыт снаружи** и доступен только на `127.0.0.1` через SSH-туннель.
- **Клиенты ничего не могут сломать:** в клиентской части Telegram-бота нет ни перезагрузки, ни правок `uci`/`nftables`/Wi-Fi/Tailscale — только просмотр статуса, мягкий перезапуск Podkop/DNS с кулдауном и тикет мастеру.
- **Все секреты хранятся только в `.env`** (не в `config.yaml` и не в Git). Одноразовые ссылки привязки `/bind` хранятся в БД в виде SHA-256 хеша.

---

## 2. Быстрая установка сервера

### Шаг 1. Клонирование и инициализация
```bash
git clone https://github.com/Blackorange0110/wrtdesk.git /opt/wrtdesk-bot
cd /opt/wrtdesk-bot
python3 -m wrtdesk.cli init --dir .
```

### Шаг 2. Заполнение `.env`
Сгенерируйте криптостойкие токены (`openssl rand -hex 32`) и заполните `/opt/wrtdesk-bot/.env`:
```env
BOT_TOKEN=1234567890:AAF...
WRTDESK_AGENT_TOKEN=<64-hex-токен-для-агентов>
WRTDESK_INTEGRATION_TOKEN=<64-hex-токен-для-API-и-телефонов>
WRTDESK_WEBHOOK_SECRET=<64-hex-секрет-для-HMAC-вебхуков>
```
> Ограничьте права на файл секретов: `chmod 600 /opt/wrtdesk-bot/.env`.

### Шаг 3. SSH-ключ сервера для доступа к роутерам
```bash
ssh-keygen -t ed25519 -N "" -f /opt/wrtdesk-bot/keys/router_ed25519
chmod 600 /opt/wrtdesk-bot/keys/router_ed25519
```

### Шаг 4. Настройка `config/config.yaml`
Минимальный рабочий конфиг (полный шаблон — в `config.example.yaml`):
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
  admin_ids: [123456789]   # Узнать свой ID: /whoami в чате с ботом

inventory:
  mode: "agent"
  agent:
    enabled: true
    online_ttl_sec: 300

agent_provisioning:
  server_host: "<IP-или-домен-сервера>"
  server_user: "root"
  server_ssh_port: 22
  port_range_start: 20101
  port_range_end: 20999
  authorized_keys_path: "/root/.ssh/authorized_keys"
```

### Шаг 5. Проверка и запуск
```bash
# Самопроверка конфига, Telegram API, БД и прав SSH-ключа
python3 -m wrtdesk.cli --config config/config.yaml --env .env --data-dir data doctor

# Запуск через Docker Compose
docker compose up -d --build
```
Либо через `systemd` (рекомендуется, если на сервере уже работает `nginx`):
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

### Шаг 6. HTTPS-прокси в Nginx (для Android и Apple PWA без VPN/Tailscale)
```nginx
limit_req_zone $binary_remote_addr zone=wrtdesk_api:10m rate=10r/s;

server {
    listen 443 ssl http2;
    server_name desk.example.com;

    ssl_certificate     /etc/letsencrypt/live/desk.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/desk.example.com/privkey.pem;

    # Проксируем ТОЛЬКО /api/v1/ (эндпоинт /api/agent/heartbeat наружу закрыт!)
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

## 3. Подключение нового OpenWrt-роутера (`/addrouter`)

Добавление роутера занимает ~30 секунд и не требует ручного подбора портов или правки `authorized_keys`:

1. В Telegram-боте откройте **«📡 Парк → ➕ Добавить роутер»** (или отправьте `/addrouter office-ax3000`).
2. Бот автоматически выделит первый свободный порт (`201xx`) и выдаст **одну готовую команду**.
3. Скопируйте команду и выполните её по SSH на новом OpenWrt-роутере:
   - Установится лёгкий агент `/usr/bin/wrtdesk-agent.sh` (чистый `ash`, ~3 КБ) и служба `/etc/init.d/wrtdesk-agent` (`procd`).
   - Автоматически пропишется сохранение в `/etc/sysupgrade.conf` (агент переживёт обновление прошивки OpenWrt).
   - Сгенерируется **уникальный `ed25519`-ключ** роутера и в последней строке выведется `TUNNEL_PUBKEY:ssh-ed25519 AAAA...`.
4. Скопируйте строку `TUNNEL_PUBKEY:ssh-ed25519 ...` и отправьте её в чат боту.
5. Бот проверит формат ключа, безопасно запишет его в `authorized_keys` с правами `restrict,port-forwarding,permitlisten="127.0.0.1:<port>"` — через 10–15 секунд роутер появится в парке **онлайн**.

---

## 4. Работа администратора в Telegram

Откройте панель командой **`/admin`** (или `/start` в личке с ботом). Все переходы работают в одном сообщении без засорения чата.

| Раздел / Команда | Что делает |
|---|---|
| **📡 Парк (онлайн/всего)** | Список всех роутеров с фильтрами (`Все`, `🟢 Онлайн`, `🔴 Офф`, `⚠️ Сбои`) и кнопкой **➕ Добавить роутер**. |
| **🩺 Сводка здоровья** | Сводка по всему парку: температура, RAM/Overlay, статус Podkop. Mesh-сателлиты без Podkop не дают ложных алертов. |
| **Карточка роутера** | Полный пульт: `🛠 Автопочинка`, `🔍 Диагностика`, `📋 Логи и RAM`, `🔄 VPN (Podkop/Tachyon)`, `🔁 DNS`, `🌐 Прокси-узлы`, `📥 Списки`, `🩺 Global Check`, `💾 Бэкап` (`sysupgrade -b` с ротацией 5 архивов и отправкой `.tar.gz` в чат), `📶 Разделить 5G`, `🔗 Ссылка привязки`, `⏳ Подписка`, `⚠️ Перезагрузка` (с подтверждением), `🚫 Отвязать владельца`. |
| **🔄 Перенос роутера (`/rebind <old> <new>`)** | Атомарно переносит владельца и подписку со старого роутера на новый в одной транзакции (с превью, защитой от конфликтов и опциональным уведомлением клиента). |
| **🔗 Привязать клиента (`/bind`)** | Генерирует одноразовую ссылку (`TTL 7 дней`). Клиент переходит по ней — и его Telegram автоматически привязывается к роутеру. |
| **👥 Клиенты (`/owners`, `/unbind`)** | Список всех привязанных владельцев с быстрым отвязыванием. |
| **📢 Рассылка (`/broadcast <текст>`)** | Массовая отправка уведомлений клиентам с предварительным предпросмотром и подсчётом получателей. |
| **📜 Журнал** | Последние действия админов, клиентов и API с результатом. |
| **📱 Приложение (iOS / Android) (`/mobile`)** | Выдаёт готовые 1-тап ссылки подключения для iPhone/iPad/Mac и Android (работает **только в личном чате**). |
| **Группа тикетов (`/init`)** | Создайте супергруппу в Telegram с включёнными **Темами (Topics)**, добавьте бота админом и напишите `/init`. Для каждого роутера бот будет сам создавать отдельную тему — сообщения клиентов приходят туда, а ваши ответы в теме пересылаются клиенту. |

---

## 5. Клиентская часть (что видит владелец роутера)

После перехода по одноразовой ссылке `/bind` у клиента открывается простое меню **`2 + 2 + 1`**:

- **⚡ Проверить интернет** — проверяет доступность ключевых сайтов (YouTube, Instagram, ChatGPT) и выводит результат простым языком (`отлично · 0.4 сек`).
- **🔧 Починить в 1 клик** — делает **только** мягкий перезапуск Podkop (или DNS) без отключения Wi-Fi и с защитой от спама (кулдаун). Если после перезапуска проблема осталась — автоматически создаётся тикет мастеру в группе.
- **📶 Мои сети Wi-Fi** — показывает имена сетей 2.4 и 5 GHz (без вывода пароля в открытый текст).
- **⏳ Моя подписка** — показывает дату окончания, остаток дней и кнопку продления (если включён модуль `billing`).
- **🆘 Написать мастеру** — переводит следующее сообщение клиента в тему его роутера в вашей админ-группе.

---

## 6. Веб-панель (ПК) и мобильные приложения (`/mobile`)

Веб-приложение и мобильные клиенты работают напрямую по **HTTPS** — **Tailscale не нужен** и не конфликтует с другими VPN-клиентами (Incy, Happ, v2rayNG и т.д.).

> **Важно:** при прямом открытии адреса `https://<ваш-домен>/api/v1/app` без токена сервер намеренно возвращает **`HTTP 401: unauthorized`** — это защита данных парка. Для входа в 1 клик **всегда берите готовую ссылку из команды `/mobile`** в личном чате с ботом (либо нажмите `⚙️` в веб-интерфейсе и вставьте `WRTDESK_INTEGRATION_TOKEN`).

### 💻 Веб-панель на ПК (Windows / Mac / Linux) и 🍏 Apple (iPhone / iPad / Mac — PWA)
1. Отправьте боту в **личном чате** команду **`/mobile`** (или нажмите **«📱 Приложение (iOS / Android)»** в админке).
2. Откройте первую выданную ссылку (с `#token=...`) в **любом браузере на ПК** (Chrome, Edge, Firefox, Safari) или в **Safari на iPhone/iPad** — токен из `#token=...` сохранится локально в браузере (не отправляясь на сервер) и сразу исчезнет из адресной строки.
3. На iPhone/iPad дополнительно нажмите в Safari **«Поделиться» → «На экран «Домой»»** — появится иконка **WrtDesk**, которая открывается на весь экран как нативное приложение.

### 🤖 Android (`ru.wrtdesk.app`, подписанный Release APK)
1. Установите `WrtDesk-1.0.1.apk` (~30 КБ, 0 сторонних библиотек).
2. Отправьте боту в личке `/mobile` и откройте ссылку `wrtdesk://connect?...` — приложение автоматически сохранит адрес сервера и токен.

#### Сборка собственного Release APK из исходников
1. Создайте постоянный ключ подписи (храните его **вне Git** и сделайте бэкап):
   ```bash
   keytool -genkeypair -v -keystore ../wrtdesk-release.jks -alias wrtdesk -keyalg RSA -keysize 2048 -validity 10000
   ```
2. Создайте файл `android/keystore.properties` (уже добавлен в `.gitignore`):
   ```properties
   storeFile=C:/path/to/wrtdesk-release.jks
   storePassword=YOUR_PASSWORD
   keyAlias=wrtdesk
   keyPassword=YOUR_PASSWORD
   ```
3. Соберите APK:
   ```bash
   cd android
   ./gradlew assembleRelease
   # Готовый файл: android/app/build/outputs/apk/release/app-release.apk
   ```

---

## 7. Интеграция с продажными ботами и CRM

Подробное описание REST API (`/api/v1/*`), примеры синхронизации подписок, привязки клиентов и проверки HMAC-SHA256 вебхуков на Python и Node.js вынесены в отдельное руководство: **[docs/INTEGRATION.md](INTEGRATION.md)**.

---

## 8. Частые вопросы (FAQ)

- **Почему при перезапуске Podkop на своём домашнем роутере в приложении появляется предупреждение о таймауте?**
  Если телефон подключён к Wi-Fi **того же самого роутера**, на котором вы нажали «Перезапуск Podkop», перезапуск `sing-box` и `dnsmasq` на пару секунд сбрасывает текущую TCP-сессию. Сама команда при этом успешно завершается на роутере — просто нажмите **«⚡ Проверить интернет»** через 5–10 секунд.
- **Почему на mesh-сателлитах горит чип `Mesh` вместо `Podkop ✓`?**
  На ведомых mesh-узлах `sing-box` не запускается (трафик проксируется главным роутером), поэтому WrtDesk намеренно не считает это ошибкой.
- **Почему в WrtDesk нет кнопки «Починить Tailscale»?**
  Автоматическая смена режима firewall у Tailscale (`fw_mode=nftables`) на OpenWrt 25.12 может создавать дополнительные `meta mark` правила, конфликтующие с `TPROXY`/FakeIP у Podkop. Для совместной работы Tailscale + Podkop рекомендуется режим `userspace-networking` (`fw_mode=none`, SOCKS5 `127.0.0.1:1055`), а сам WrtDesk работает через собственный SSH-туннель и от Tailscale не зависит.
- **Как обновить WrtDesk на сервере?**
  ```bash
  cd /opt/wrtdesk-bot
  git pull origin main
  systemctl restart wrtdesk-bot   # или: docker compose up -d --build
  ```

---

## 9. Новое в `v1.1.0` — `v1.2.0`: Web SSH, LuCI-прокси, `/switch`, автобэкапы и `install.sh`

### 🚀 Установка сервера в 1 команду (`scripts/install.sh`)
```bash
curl -fsSL https://raw.githubusercontent.com/Blackorange0110/wrtdesk/main/scripts/install.sh | sudo bash
```
Скрипт сам установит зависимости, сгенерирует токены, настроит `systemd` и проверит конфигурацию через `wrtdesk doctor`.

### 💻 Интерактивный Web SSH и ⚙️ Админка LuCI в браузере
В веб-панели (`/api/v1/app`) в карточке любого онлайн-роутера появился блок **«Удалённый доступ»** (только для администраторов, на самих роутерах ничего менять не нужно):
- **⚙️ Админка LuCI:** поднимает временный локальный SSH-туннель (`80`/`443` автодетект) и открывает LuCI через встроенный reverse-proxy. Авторизация через одноразовую входную ссылку → `HttpOnly; Secure` cookie (30 мин), туннель закрывается автоматически через 15 мин простоя.
- **💻 Web SSH:** настоящий интерактивный PTY-терминал поверх WebSocket (`wss://`) с цветами, `Tab`, `Ctrl+C`, `htop`, `vi`, `logread -f` и панелью быстрых клавиш для телефона. Использует одноразовый 45-секундный ticket (основной токен не передаётся в URL).
- **📋 Команда SSH / LuCI для ПК:** копирует готовую команду `ssh -J ... -L 8080:127.0.0.1:80 ...` в буфер обмена.

> Для работы Web SSH и LuCI за `nginx` добавьте в `location` для `/api/v1/ssh/` заголовки `proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade"; proxy_read_timeout 960s;`, а для всех `location` — `proxy_set_header X-WrtDesk-Prefix /<ваш_скрытый_префикс>;` (и `burst=120 nodelay` для `/luci/`).

### 🌐 Переключение прокси-ноды (`/switch`) и еженедельные автобэкапы
- **`/switch <router_id> <group> <node>`** — переключение активной ноды в Clash API (`Selector`) прямо из Telegram-бота или REST API (`action: proxy_switch`).
- **Еженедельные автобэкапы:** в `config.yaml` в секции `backups` можно включить автоматическое снятие `sysupgrade -b -` по расписанию (например, каждое воскресенье в `04:00`) со всех онлайн-роутеров с ротацией последних 5 архивов.
