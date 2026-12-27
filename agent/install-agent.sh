#!/bin/sh
# WrtDesk OpenWrt Agent Installer (procd service + sysupgrade persistence)
# Pure ash — zero external packages required on OpenWrt.
set -eu

SERVER_HOST="${SERVER_HOST:-}"
SERVER_USER="${SERVER_USER:-root}"
SERVER_SSH_PORT="${SERVER_SSH_PORT:-22}"
ROUTER_ID="${ROUTER_ID:-$(uci -q get system.@system[0].hostname || echo openwrt)}"
ROUTER_NAME="${ROUTER_NAME:-$ROUTER_ID}"
TUNNEL_PORT="${TUNNEL_PORT:-20101}"
API_PORT="${API_PORT:-18090}"
WRTDESK_AGENT_TOKEN="${WRTDESK_AGENT_TOKEN:-}"
SERVER_PUBKEY="${SERVER_PUBKEY:-}"
INTERVAL="${INTERVAL:-60}"

if [ -z "$SERVER_HOST" ] || [ -z "$WRTDESK_AGENT_TOKEN" ]; then
    echo "Usage: SERVER_HOST=<ip> WRTDESK_AGENT_TOKEN=<tok> ROUTER_ID=<id> TUNNEL_PORT=<port> sh install-agent.sh" >&2
    exit 1
fi

mkdir -p /etc/wrtdesk
chmod 700 /etc/wrtdesk

if [ -n "$SERVER_PUBKEY" ]; then
    mkdir -p /etc/dropbear
    touch /etc/dropbear/authorized_keys
    chmod 600 /etc/dropbear/authorized_keys
    grep -qF "$SERVER_PUBKEY" /etc/dropbear/authorized_keys || printf '%s\n' "$SERVER_PUBKEY" >> /etc/dropbear/authorized_keys
fi

if [ ! -f /etc/wrtdesk/tunnel_ed25519 ]; then
    dropbearkey -t ed25519 -f /etc/wrtdesk/tunnel_ed25519 >/dev/null 2>&1
    chmod 600 /etc/wrtdesk/tunnel_ed25519
fi

cat > /etc/wrtdesk/agent.env <<EOF
SERVER_HOST=${SERVER_HOST}
SERVER_USER=${SERVER_USER}
SERVER_SSH_PORT=${SERVER_SSH_PORT}
ROUTER_ID=${ROUTER_ID}
ROUTER_NAME=${ROUTER_NAME}
SSH_HOST=127.0.0.1
SSH_PORT=${TUNNEL_PORT}
API_PORT=${API_PORT}
WRTDESK_URL=http://127.0.0.1:${API_PORT}
WRTDESK_AGENT_TOKEN=${WRTDESK_AGENT_TOKEN}
INTERVAL=${INTERVAL}
EOF
chmod 600 /etc/wrtdesk/agent.env

cat > /etc/init.d/wrtdesk-agent <<'EOF'
#!/bin/sh /etc/rc.common
START=98
STOP=10
USE_PROCD=1

start_service() {
    [ -f /etc/wrtdesk/agent.env ] || return 1
    . /etc/wrtdesk/agent.env

    procd_open_instance tunnel
    procd_set_param command /usr/bin/dbclient -N -y -K 30 -I 90 \
        -p "${SERVER_SSH_PORT:-22}" \
        -i /etc/wrtdesk/tunnel_ed25519 \
        -R "127.0.0.1:${SSH_PORT}:127.0.0.1:22" \
        -L "127.0.0.1:${API_PORT}:127.0.0.1:${API_PORT}" \
        "${SERVER_USER}@${SERVER_HOST}"
    procd_set_param respawn 3600 10 0
    procd_close_instance

    procd_open_instance heartbeat
    procd_set_param command /bin/sh -c '. /etc/wrtdesk/agent.env; export WRTDESK_URL WRTDESK_AGENT_TOKEN ROUTER_ID ROUTER_NAME SSH_HOST SSH_PORT INTERVAL; exec /bin/sh /usr/bin/wrtdesk-agent.sh'
    procd_set_param respawn 3600 10 0
    procd_close_instance
}
EOF
chmod 755 /etc/init.d/wrtdesk-agent

for f in /etc/wrtdesk /usr/bin/wrtdesk-agent.sh /etc/init.d/wrtdesk-agent; do
    grep -qF "$f" /etc/sysupgrade.conf 2>/dev/null || echo "$f" >> /etc/sysupgrade.conf
done

/etc/init.d/wrtdesk-agent enable
/etc/init.d/wrtdesk-agent restart
echo "TUNNEL_PUBKEY:$(dropbearkey -y -f /etc/wrtdesk/tunnel_ed25519 | grep '^ssh-ed25519 ' | head -n1)"
