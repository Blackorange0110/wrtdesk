# 📘 WrtDesk 完整用户与管理员指南

🇷🇺 [Русский](MANUAL.md) | 🇬🇧 [English](MANUAL.en.md) | 🇨🇳 **中文** | 🇸🇦 [العربية](MANUAL.ar.md) | 🇹🇭 [ไทย](MANUAL.th.md)

**WrtDesk** 是一个开源（MIT 协议）、可自托管（Self-hosted）的 OpenWrt 路由器集群监控、诊断与 Telegram 客户支持一体化平台。

- **零强制外部 Python 依赖**（仅使用 Python 标准库 + 可选 `PyYAML`）。
- **开箱即用的 4 种管理端：** Telegram 机器人（客户端自助 + 管理员面板 + 话题工单群）、原生 Android 应用（约 32 KB，零第三方库）、内置 Apple iOS/iPadOS/macOS PWA 网页应用，以及面向外部售卖机器人的 REST API + HMAC-SHA256 Webhook。
- **自动兼容 Podkop 与 Tachyon（v1 / v2）：** 每台路由器自动识别代理引擎，无需手动切换。

---

## 1. 系统架构

```mermaid
flowchart LR
    R1["OpenWrt 路由器 #1<br/>(wrtdesk-agent / procd)"] -->|"反向 SSH (-R 20101, -L 21090)<br/>restrict,port-forwarding"| S["WrtDesk 服务器<br/>(Telegram 机器人 + SQLite + API :21090)"]
    R2["OpenWrt 路由器 #N<br/>(wrtdesk-agent / procd)"] -->|"每台设备独立 ed25519 密钥"| S
    S <-->|"Bot API"| TG["Telegram<br/>(客户自助 + 管理后台 + 工单群)"]
    S -->|"127.0.0.1:21090"| NX["Nginx HTTPS<br/>(TLS 1.3 + 限流)"]
    NX <-->|"Bearer Token"| AND["Android 应用<br/>(ru.wrtdesk.app)"]
    NX <-->|"Safari PWA (/api/v1/app)"| IOS["iPhone / iPad / Mac<br/>(添加到主屏幕)"]
    NX <-->|"REST API + HMAC Webhooks"| SHOP["外部售卖机器人<br/>(Remnashop / Bedolaga / n8n)"]
```

### 核心安全设计
- **路由器无需开放任何公网端口：** 每台路由器通过**独立生成的 `ed25519` 密钥**建立反向 SSH 隧道，并在服务端强制限制权限（`restrict,port-forwarding,permitlisten="127.0.0.1:<port>",permitopen="127.0.0.1:21090",command="/bin/false"`），禁止 Shell 访问且无法抢占其他路由器端口。
- **心跳接口 `/api/agent/heartbeat` 仅监听 `127.0.0.1`**，不对外网暴露。
- **客户端零风险：** 普通用户界面不包含重启、修改 `uci`/`nftables`/Wi-Fi 或备份等高危操作，仅保留网络检测、一键软重启 VPN/DNS（带冷却限制）和联系技术支持。
- **所有密钥仅存放在 `.env`**（不进入 `config.yaml` 或 Git 仓库）；一次性绑定链接 `/bind` 在数据库中以 SHA-256 哈希存储。

---

## 2. 服务端快速部署

### 第一步：克隆代码并初始化
```bash
git clone https://github.com/Blackorange0110/wrtdesk.git /opt/wrtdesk-bot
cd /opt/wrtdesk-bot
python3 -m wrtdesk.cli init --dir .
```

### 第二步：填写 `.env`
使用 `openssl rand -hex 32` 生成高强度随机令牌，并填入 `/opt/wrtdesk-bot/.env`：
```env
BOT_TOKEN=1234567890:AAF...
WRTDESK_AGENT_TOKEN=<64位十六进制代理令牌>
WRTDESK_INTEGRATION_TOKEN=<64位十六进制API与移动端令牌>
WRTDESK_WEBHOOK_SECRET=<64位十六进制HMAC签名密钥>
```
设置文件权限：`chmod 600 /opt/wrtdesk-bot/.env`。

### 第三步：生成服务端 SSH 密钥
```bash
ssh-keygen -t ed25519 -N "" -f /opt/wrtdesk-bot/keys/router_ed25519
chmod 600 /opt/wrtdesk-bot/keys/router_ed25519
```

### 第四步：编辑 `config/config.yaml`
参考 `config.example.yaml` 填写管理员 Telegram ID（在机器人聊天中发送 `/whoami` 获取）、`agent_provisioning.server_host`（服务器公网 IP 或域名）以及 `integration.public_api_url`。

### 第五步：自检并启动
```bash
python3 -m wrtdesk.cli --config config/config.yaml --env .env --data-dir data doctor
docker compose up -d --build
```
也可以通过 `systemd` 直接运行（详见 [MANUAL.md](MANUAL.md) 中的 unit 配置模板）。

### 第六步：配置 Nginx HTTPS 反向代理（手机端无需 Tailscale）
仅将 `/api/v1/` 反向代理到 `http://127.0.0.1:21090/api/v1/`，开启 TLS 1.3、`limit_req` 限流和 `proxy_read_timeout 90s;`，根目录 `/` 返回 `404`（不要暴露 `/api/agent/heartbeat`）。

---

## 3. 接入新的 OpenWrt 路由器（`/addrouter`）

1. 在 Telegram 机器人中点击 **「集群 → ➕ 添加路由器」**（或发送 `/addrouter office-ax3000`）。
2. 机器人会自动分配一个空闲端口（`201xx`），并生成**一行安装命令**。
3. 将命令粘贴到 OpenWrt 路由器的 SSH 终端执行：
   - 安装纯 `ash` 脚本 `/usr/bin/wrtdesk-agent.sh` 及 `procd` 服务 `/etc/init.d/wrtdesk-agent`；
   - 自动写入 `/etc/sysupgrade.conf`（固件升级后不丢失）；
   - 生成**设备专属 `ed25519` 密钥**并输出 `TUNNEL_PUBKEY:ssh-ed25519 AAAA...`。
4. 将输出的公钥行复制发送给机器人，机器人严格校验格式并写入受限 `authorized_keys`，约 10–15 秒后路由器即在线。

---

## 4. 管理员功能一览

在机器人私聊发送 `/admin` 打开控制面板：

- **集群列表与健康总览：** 支持按 `全部 / 在线 / 离线 / 异常` 筛选，自动忽略 Mesh 子节点未运行 Podkop/Tachyon 的误报。
- **路由器详情卡片：** 一键自动修复、网络诊断、日志与内存（RAM/Overlay）、软重启 VPN（自动识别 Podkop / Tachyon）、重启 DNS、**Clash API（`:9090`）代理节点与延迟查看**（自动读取 `clash_api_secret`）、更新规则列表（`list_update`）、**Global Check**、**💾 一键备份 OpenWrt（`sysupgrade -b -`，自动校验 `tar.gz`、保留最近 5 份并直接发送到 Telegram）**、5G Wi-Fi 分频、生成客户绑定链接、两步确认重启。
- **`/route <router_id> <域名>`：** 检查域名走 FakeIP（代理）还是直连（Direct），并测试 HTTPS 延迟。
- **`/rebind <旧ID> <新ID>`：** 更换客户设备时，在单个 SQLite 事务中原子迁移客户绑定与订阅（带冲突回滚保护与可选客户通知）。
- **工单群（`/init`）：** 在开启了“话题（Topics）”的 Telegram 超级群中发送 `/init`，机器人会为每台路由器自动创建独立话题。

---

## 5. 客户端自助菜单（安全 `2 + 2 + 1` 布局）

客户点击一次性 `/bind` 链接后，只能看到 5 个安全按钮：
- **⚡ 检测网络** — 友好展示各站点访问速度。
- **🔧 一键修复** — 带冷却时间的软重启 VPN/DNS，若仍异常则自动向管理员建单。
- **📶 我的 Wi-Fi** — 查看 2.4 / 5 GHz Wi-Fi 名称（不暴露密码）。
- **⏳ 我的订阅** — 查看剩余天数与续费入口（可选 `billing` 模块）。
- **🆘 联系技术支持** — 消息直达该路由器对应的管理员话题。

---

## 6. Web 网页管理面板（电脑端）与移动端应用（`/mobile`）

> **重要提示：** 直接访问不带令牌的 `https://<您的域名>/api/v1/app` 时，服务器会刻意返回 **`HTTP 401: unauthorized`** 以保护路由器数据。请务必在机器人**私聊**中发送 **`/mobile`** 获取一键登录链接（或点击页面右上角 `⚙️` 手动粘贴 `WRTDESK_INTEGRATION_TOKEN`）。

管理员在机器人**私聊**中发送 `/mobile` 即可获取一键配置链接：

- **💻 电脑浏览器（Windows / Mac / Linux）与 🍏 Apple（iPhone / iPad / Mac — Safari PWA）：** 用任意桌面浏览器或 Safari 打开第一个链接（`#token=` 仅保存在本地浏览器，绝不发往服务器）。在 iPhone/iPad 上点击 **共享 → 添加到主屏幕**，即可像原生 App 一样全屏运行，无需 App Store。
- **🤖 Android（`ru.wrtdesk.app`）：** 安装 `WrtDesk-v1.0.0.apk`（仅 32 KB，零外部依赖），点击 `wrtdesk://connect?...` 链接即可一键完成配置。

---

## 7. API 集成与常见问题

- 外部售卖机器人（Remnashop、Bedolaga、n8n）对接与 HMAC-SHA256 验签示例请见 **[docs/INTEGRATION.md](INTEGRATION.md)**。
- **重启本机所连路由器时的超时提示：** 如果手机正连在被重启 VPN 的同一台路由器 Wi-Fi 下，连接会短暂中断 2–5 秒，属正常现象，5–10 秒后点击“检测网络”即可。
- **服务端更新：** `cd /opt/wrtdesk-bot && git pull origin main && systemctl restart wrtdesk-bot`（或 `docker compose up -d --build`）。

---

## 8. `v1.1.0` — `v1.2.0` 新特性：Web SSH、LuCI 反向代理、`/switch`、自动备份与一键安装

- **一键安装脚本：** `curl -fsSL https://raw.githubusercontent.com/Blackorange0110/wrtdesk/main/scripts/install.sh | sudo bash`
- **💻 浏览器交互式 Web SSH（WSS + PTY）：** 在 Web 面板（`/api/v1/app`）直接打开完整终端（支持彩色、`Tab`、`Ctrl+C`、`htop`、`vi` 及手机快捷按键），采用 45 秒一次性 ticket 与 15 分钟空闲自动断开。
- **⚙️ 一键打开 LuCI 管理后台：** 基于现有反向 SSH 隧道按需转发（自动识别 `80`/`443`），30 分钟 `HttpOnly; Secure` Cookie 会话，支持 OpenWrt 23/24/25 路径重写，并支持一键复制电脑端 SSH/LuCI 命令。
- **🌐 切换代理节点（`/switch <router_id> <group> <node>`）：** 直接通过 Telegram 或 REST API 切换 Clash API 节点。
- **💾 定时全网自动备份：** 支持每周定时对所有在线路由器执行 `sysupgrade -b -`（每台保留最近 5 份），并支持在 Web 面板直接下载 `.tar.gz`。
