#!/usr/bin/env bash
# WrtDesk 1-command interactive server installer (systemd or Docker Compose)
# Usage: curl -fsSL https://raw.githubusercontent.com/Blackorange0110/wrtdesk/main/scripts/install.sh | bash
set -euo pipefail

REPO_URL="${WRTDESK_REPO:-https://github.com/Blackorange0110/wrtdesk.git}"
INSTALL_DIR="${WRTDESK_DIR:-/opt/wrtdesk-bot}"

echo "=========================================="
echo "  🎛 WrtDesk — 1-Command Server Installer"
echo "=========================================="

if [ "$(id -u)" -ne 0 ]; then
  echo "[ERROR] Запустите скрипт от root (sudo bash)." >&2
  exit 1
fi

if ! command -v git >/dev/null 2>&1 || ! command -v python3 >/dev/null 2>&1; then
  echo "[WrtDesk] Устанавливаю git, python3, openssh-client, curl..."
  if command -v apt-get >/dev/null 2>&1; then
    apt-get update -qq && apt-get install -y -qq git python3 python3-yaml openssh-client curl openssl >/dev/null
  else
    echo "[ERROR] Установите git и python3 вручную и повторите." >&2
    exit 1
  fi
fi

if [ -d "$INSTALL_DIR/.git" ]; then
  echo "[WrtDesk] Обновляю репозиторий в $INSTALL_DIR..."
  git -C "$INSTALL_DIR" pull --ff-only
else
  echo "[WrtDesk] Клонирую WrtDesk в $INSTALL_DIR..."
  git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
fi

cd "$INSTALL_DIR"
mkdir -p config data keys

# Interactive prompts (read from /dev/tty so curl | bash works cleanly)
read -r -p "1) Telegram BOT_TOKEN (от @BotFather): " BOT_TOKEN </dev/tty
read -r -p "2) Ваш Telegram Admin ID (можно узнать в @userinfobot): " ADMIN_ID </dev/tty
DETECTED_IP="$(curl -fsS --max-time 4 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')"
read -r -p "3) Внешний IP или домен этого сервера [${DETECTED_IP}]: " SERVER_HOST </dev/tty
SERVER_HOST="${SERVER_HOST:-$DETECTED_IP}"
read -r -p "4) Включить модуль Podkop/Tachyon? [Y/n]: " EN_PODKOP </dev/tty
EN_PODKOP="${EN_PODKOP:-Y}"
PODKOP_BOOL="true"
case "$EN_PODKOP" in [nN]*) PODKOP_BOOL="false" ;; esac

if [ ! -f .env ]; then
  AGENT_TOK="$(openssl rand -hex 32)"
  INT_TOK="$(openssl rand -hex 32)"
  WH_SEC="$(openssl rand -hex 32)"
  cat > .env <<EOF
BOT_TOKEN=${BOT_TOKEN}
WRTDESK_AGENT_TOKEN=${AGENT_TOK}
WRTDESK_INTEGRATION_TOKEN=${INT_TOK}
WRTDESK_WEBHOOK_SECRET=${WH_SEC}
EOF
  chmod 600 .env
  echo "[WrtDesk] Создан .env с криптостойкими токенами (chmod 600)."
else
  echo "[WrtDesk] .env уже существует — оставляю без изменений."
fi

if [ ! -f keys/router_ed25519 ]; then
  ssh-keygen -t ed25519 -N "" -f keys/router_ed25519 -q
  chmod 600 keys/router_ed25519
  echo "[WrtDesk] Сгенерирован SSH-ключ keys/router_ed25519."
fi

if [ ! -f config/messages.yaml ] && [ -f messages.ru.example.yaml ]; then
  cp messages.ru.example.yaml config/messages.yaml
fi

if [ ! -f config/config.yaml ]; then
  cat > config/config.yaml <<EOF
brand:
  name: "WrtDesk"
  support_handle: "@support"
  billing_url: ""

modules:
  wifi_split5g: true
  dns_repair: true
  routing_podkop: ${PODKOP_BOOL}
  billing: false
  integration_api: true

integration:
  bind_host: "127.0.0.1"
  bind_port: 21090
  public_api_url: ""
  allowed_cidrs: ["127.0.0.1/8", "::1/128"]
  outbound_webhook_url: ""

telegram:
  admin_ids: [${ADMIN_ID}]
  admin_group_id: 0
  bind_ttl_days: 7
  repair_cooldown_sec: 300
  broadcast_delay_ms: 50

timezone: "UTC+3"
scheduler:
  monitor_interval_sec: 300
  offline_min_age_sec: 1200
  offline_max_age_sec: 86400
  daily_expiry_check_hour: 11
  expiry_warn_days: 14
  expiry_notify_days: [3, 1]
  auto_backup_enabled: true
  weekly_backup_day: 6
  weekly_backup_hour: 4

inventory:
  mode: "agent"
  agent:
    enabled: true
    online_ttl_sec: 300

ssh:
  default_user: "root"
  default_host: "127.0.0.1"
  default_key: "${INSTALL_DIR}/keys/router_ed25519"
  connect_timeout_sec: 6
  command_timeout_sec: 20
  strict_host_key_checking: "accept-new"

agent_provisioning:
  server_host: "${SERVER_HOST}"
  server_user: "root"
  server_ssh_port: 22
  port_range_start: 20101
  port_range_end: 20999
  authorized_keys_path: "/root/.ssh/authorized_keys"
  installer_base_url: "https://raw.githubusercontent.com/Blackorange0110/wrtdesk/main/agent"

diagnostics:
  wifi_deauth_threshold: 15
  endpoints:
    - name: "YouTube"
      url: "https://www.youtube.com/"
    - name: "Instagram"
      url: "https://www.instagram.com/"
    - name: "ChatGPT"
      url: "https://chatgpt.com/cdn-cgi/trace"

subscriptions:
  default_provider: "http_header"
  http_header:
    enabled: true
    url_template: ""
    user_agent: "v2rayN/7.0"
    timeout_sec: 6

servers: []
EOF
  echo "[WrtDesk] Создан config/config.yaml."
fi

echo "[WrtDesk] Самопроверка (doctor)..."
python3 -m wrtdesk.cli --config config/config.yaml --env .env --data-dir data doctor || true

if command -v systemctl >/dev/null 2>&1; then
  cat > /etc/systemd/system/wrtdesk-bot.service <<EOF
[Unit]
Description=WrtDesk OpenWrt Fleet Support Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=${INSTALL_DIR}
ExecStart=/usr/bin/python3 -m wrtdesk.cli --config ${INSTALL_DIR}/config/config.yaml --env ${INSTALL_DIR}/.env --messages ${INSTALL_DIR}/config/messages.yaml --data-dir ${INSTALL_DIR}/data run
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable --now wrtdesk-bot
  sleep 2
  echo "[WrtDesk] Статус systemd: $(systemctl is-active wrtdesk-bot)"
elif command -v docker >/dev/null 2>&1; then
  docker compose up -d --build
  echo "[WrtDesk] Запущен через Docker Compose."
fi

echo ""
echo "✅ WrtDesk установлен и запущен!"
echo "   • Откройте бота в Telegram и отправьте /admin"
echo "   • Добавить первый роутер: /addrouter <имя>"
echo "   • Подключить iPhone/Android: настройте HTTPS (см. docs/MANUAL.md) и отправьте /mobile"
