#!/usr/bin/env bash
set -euo pipefail

INSTALL_DIR="${WRTDESK_DIR:-/opt/wrtdesk}"
mkdir -p "$INSTALL_DIR"/{config,data,keys}
cd "$INSTALL_DIR"

if ! command -v docker >/dev/null 2>&1; then
  echo "[WrtDesk] Docker не найден. Установите Docker Engine + compose plugin и повторите."
  exit 1
fi

for pair in "config.example.yaml:config/config.yaml" "messages.ru.example.yaml:config/messages.yaml" "routers.example.yaml:config/routers.yaml" ".env.example:.env"; do
  src="${pair%%:*}"
  dst="${pair##*:}"
  if [ -f "$src" ] && [ ! -f "$dst" ]; then
    cp "$src" "$dst"
    echo "[WrtDesk] Создан $dst"
  fi
done

chmod 600 .env 2>/dev/null || true
chown -R 10001:10001 data 2>/dev/null || true

if [ ! -f keys/router_ed25519 ]; then
  ssh-keygen -t ed25519 -N "" -f keys/router_ed25519 -q
  chown 10001:10001 keys/router_ed25519
  chmod 600 keys/router_ed25519
  echo "[WrtDesk] Сгенерирован SSH-ключ keys/router_ed25519 (добавьте keys/router_ed25519.pub на роутеры)"
fi

echo "[WrtDesk] Сборка образа..."
docker compose build
echo "[WrtDesk] Проверка (doctor)..."
docker compose run --rm wrtdesk-bot doctor || true
echo "[WrtDesk] Готово! Для запуска выполните: cd $INSTALL_DIR && docker compose up -d"
