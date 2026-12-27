#!/bin/sh
# WrtDesk Lightweight OpenWrt Agent (zero external dependencies: pure ash + curl/uclient-fetch)
# Usage:
#   WRTDESK_URL="http://127.0.0.1:18090" WRTDESK_AGENT_TOKEN="..." \
#   ROUTER_ID="cudy-tr3000" ROUTER_NAME="Cudy TR3000" SSH_HOST="127.0.0.1" SSH_PORT="19135" \
#   sh /usr/bin/wrtdesk-agent.sh [--once]
set -eu

WRTDESK_URL="${WRTDESK_URL:-http://127.0.0.1:18090}"
WRTDESK_AGENT_TOKEN="${WRTDESK_AGENT_TOKEN:-}"
ROUTER_ID="${ROUTER_ID:-$(uci -q get system.@system[0].hostname || cat /proc/sys/kernel/hostname 2>/dev/null || echo openwrt)}"
ROUTER_NAME="${ROUTER_NAME:-$ROUTER_ID}"
SSH_HOST="${SSH_HOST:-127.0.0.1}"
SSH_PORT="${SSH_PORT:-22}"
SSH_USER="${SSH_USER:-root}"
INTERVAL="${INTERVAL:-60}"

json_escape() {
    printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g' | tr -d '\r\n'
}

collect_and_send() {
    model="$(cat /tmp/sysinfo/model 2>/dev/null || echo OpenWrt)"
    release="$(. /etc/os-release 2>/dev/null && printf '%s' "${PRETTY_NAME:-OpenWrt}" || echo OpenWrt)"
    uptime_s="$(awk '{print int($1)}' /proc/uptime 2>/dev/null || echo 0)"
    temp_raw="$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo '')"
    if [ -n "$temp_raw" ] && [ "$temp_raw" -gt 1000 ] 2>/dev/null; then
        temp="$((temp_raw / 1000))°C"
    else
        temp="—"
    fi
    overlay_pct="$(df /overlay 2>/dev/null | awk 'NR==2{gsub("%","",$5); print $5}' || echo 0)"
    [ -n "$overlay_pct" ] || overlay_pct=0

    rt_engine="none"
    rt_up="false"
    if command -v tachyon >/dev/null 2>&1; then
        rt_engine="tachyon"
        if pgrep -f 'tachyon-core|sing-box' >/dev/null 2>&1; then
            rt_up="true"
        fi
    elif command -v podkop >/dev/null 2>&1; then
        rt_engine="podkop"
        if pgrep sing-box >/dev/null 2>&1; then
            rt_up="true"
        fi
    fi

    ts_ip="$(ip -4 addr show tailscale0 2>/dev/null | awk '/inet/{split($2,a,"/"); print a[1]; exit}' || echo '')"
    ts_run="false"
    [ -n "$ts_ip" ] && ts_run="true"

    payload="$(printf '{"router_id":"%s","name":"%s","ssh_host":"%s","ssh_port":%s,"ssh_user":"%s","model":"%s","release":"%s","uptime":%s,"temp":"%s","routing":{"engine":"%s","up":%s},"podkop":{"singbox_up":%s},"tailscale":{"running":%s,"ip":"%s"},"health":{"overlay_pct":%s}}' \
        "$(json_escape "$ROUTER_ID")" \
        "$(json_escape "$ROUTER_NAME")" \
        "$(json_escape "$SSH_HOST")" \
        "$SSH_PORT" \
        "$(json_escape "$SSH_USER")" \
        "$(json_escape "$model")" \
        "$(json_escape "$release")" \
        "$uptime_s" \
        "$(json_escape "$temp")" \
        "$(json_escape "$rt_engine")" \
        "$rt_up" \
        "$rt_up" \
        "$ts_run" \
        "$(json_escape "$ts_ip")" \
        "$overlay_pct")"

    if [ "${PRINT_ONLY:-0}" = "1" ]; then
        printf '%s\n' "$payload"
        return 0
    fi

    if [ -z "$WRTDESK_AGENT_TOKEN" ]; then
        echo "[wrtdesk-agent] ERROR: WRTDESK_AGENT_TOKEN is empty" >&2
        return 1
    fi

    if command -v curl >/dev/null 2>&1; then
        if [ "${ONCE_MODE:-0}" = "1" ]; then
            curl -fsS --max-time 8 -X POST \
                -H "Authorization: Bearer $WRTDESK_AGENT_TOKEN" \
                -H "Content-Type: application/json" \
                -d "$payload" \
                "${WRTDESK_URL%/}/api/agent/heartbeat" >/dev/null
        else
            curl -fsS --max-time 8 -X POST \
                -H "Authorization: Bearer $WRTDESK_AGENT_TOKEN" \
                -H "Content-Type: application/json" \
                -d "$payload" \
                "${WRTDESK_URL%/}/api/agent/heartbeat" >/dev/null 2>&1
        fi
    else
        wget -qO- --timeout=8 \
            --header="Authorization: Bearer $WRTDESK_AGENT_TOKEN" \
            --header="Content-Type: application/json" \
            --post-data="$payload" \
            "${WRTDESK_URL%/}/api/agent/heartbeat" >/dev/null 2>&1
    fi
}

if [ "${1:-}" = "--once" ]; then
    ONCE_MODE=1 collect_and_send
    exit $?
fi

while true; do
    collect_and_send || true
    sleep "$INTERVAL"
done
