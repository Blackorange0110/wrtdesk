# 📘 الدليل الشامل للمستخدم والمدير — WrtDesk

🇷🇺 [Русский](MANUAL.md) | 🇬🇧 [English](MANUAL.en.md) | 🇨🇳 [中文](MANUAL.zh.md) | 🇸🇦 **العربية** | 🇹🇭 [ไทย](MANUAL.th.md)

**WrtDesk** هي منصة مفتوحة المصدر (برخصة MIT) ومستضافة ذاتياً (Self-hosted) لمراقبة وتشخيص ودعم أسطول أجهزة توجيه OpenWrt عبر Telegram.

- **بدون أي مكتبات Python خارجية إلزامية** (المكتبة القياسية فقط + `PyYAML` اختيارياً).
- **4 واجهات جاهزة من الصندوق:** بوت Telegram (للعملاء + لوحة المدير + مجموعة تذاكر بالمواضيع)، تطبيق Android أصلي (~32 كيلوبايت بدون مكتبات خارجية)، تطبيق Apple PWA مدمج لأجهزة iPhone و iPad و Mac، وواجهة REST API + Webhooks بتوقيع HMAC-SHA256 للربط مع بوتات البيع الخارجية.
- **دعم تلقائي وشامل لـ Podkop و Tachyon (الإصدارين v1 و v2)** مع اكتشاف تلقائي للمحرك على كل جهاز توجيه.

---

## 1. بنية النظام والأمان

```mermaid
flowchart LR
    R1["جهاز OpenWrt #1<br/>(wrtdesk-agent / procd)"] -->|"Reverse SSH (-R 20101, -L 21090)<br/>restrict,port-forwarding"| S["خادم WrtDesk<br/>(بوت Telegram + SQLite + API :21090)"]
    R2["جهاز OpenWrt #N<br/>(wrtdesk-agent / procd)"] -->|"مفتاح ed25519 فريد لكل جهاز"| S
    S <-->|"Bot API"| TG["Telegram<br/>(العملاء + المدير + مجموعة التذاكر)"]
    S -->|"127.0.0.1:21090"| NX["Nginx HTTPS<br/>(TLS 1.3 + تحديد المعدل)"]
    NX <-->|"Bearer Token"| AND["تطبيق Android<br/>(ru.wrtdesk.app)"]
    NX <-->|"Safari PWA (/api/v1/app)"| IOS["iPhone / iPad / Mac<br/>(إضافة إلى الشاشة الرئيسية)"]
    NX <-->|"REST API + HMAC Webhooks"| SHOP["بوت بيع خارجي<br/>(Remnashop / Bedolaga / n8n)"]
```

### مبادئ الأمان الأساسية
- **لا حاجة لفتح أي منافذ على أجهزة التوجيه:** يتصل كل جهاز بالخادم عبر نفق Reverse SSH باستخدام **مفتاح `ed25519` فريد** مقيد بصلاحيات صارمة (`restrict,port-forwarding,permitlisten="127.0.0.1:<port>",permitopen="127.0.0.1:21090",command="/bin/false"`).
- **نقطة نبض الوكيل `/api/agent/heartbeat` محصورة على `127.0.0.1` فقط** ولا تُعرض للإنترنت العام.
- **واجهة العميل آمنة 100%:** لا يمكن للعميل إعادة تشغيل الجهاز أو تعديل `uci`/`nftables`/Wi-Fi أو الوصول إلى النسخ الاحتياطية — فقط فحص الاتصال، إعادة تشغيل ناعمة لـ VPN/DNS بضغطة واحدة (مع فترة تهدئة)، والتواصل مع الدعم.
- **تُحفظ جميع الرموز السرية في ملف `.env` فقط** (لا تُحفظ في `config.yaml` أو Git)، وتُخزَّن روابط الربط `/bind` على شكل بصمة SHA-256.

---

## 2. تثبيت الخادم السريع

### الخطوة 1: استنساخ المشروع والتهيئة
```bash
git clone https://github.com/Blackorange0110/wrtdesk.git /opt/wrtdesk-bot
cd /opt/wrtdesk-bot
python3 -m wrtdesk.cli init --dir .
```

### الخطوة 2: إعداد `.env`
أنشئ مفاتيح عشوائية (`openssl rand -hex 32`) وضعها في `/opt/wrtdesk-bot/.env`:
```env
BOT_TOKEN=1234567890:AAF...
WRTDESK_AGENT_TOKEN=<رمز-الوكيل-64-حرفاً>
WRTDESK_INTEGRATION_TOKEN=<رمز-الواجهة-والتطبيقات-64-حرفاً>
WRTDESK_WEBHOOK_SECRET=<مفتاح-توقيع-HMAC-64-حرفاً>
```
ثم قيّد الصلاحيات: `chmod 600 /opt/wrtdesk-bot/.env`.

### الخطوة 3: إنشاء مفتاح SSH للخادم
```bash
ssh-keygen -t ed25519 -N "" -f /opt/wrtdesk-bot/keys/router_ed25519
chmod 600 /opt/wrtdesk-bot/keys/router_ed25519
```

### الخطوة 4: تعديل `config/config.yaml`
أضف معرّف Telegram الخاص بك في `telegram.admin_ids` (يمكنك معرفته بأمر `/whoami`)، وحدّد `agent_provisioning.server_host` و `integration.public_api_url` وفق القالب `config.example.yaml`.

### الخطوة 5: الفحص والتشغيل
```bash
python3 -m wrtdesk.cli --config config/config.yaml --env .env --data-dir data doctor
docker compose up -d --build
```
*(أو التشغيل المباشر عبر `systemd` كما هو موضح في [MANUAL.md](MANUAL.md)).*

### الخطوة 6: وكيل Nginx HTTPS (لعمل تطبيقات الهاتف بدون Tailscale)
وجّه المسار `/api/v1/` فقط إلى `http://127.0.0.1:21090/api/v1/` عبر TLS 1.3 مع تفعيل `limit_req` و `proxy_read_timeout 90s;`، واجعل المسار الجذري `/` يعيد `404`.

---

## 3. إضافة جهاز OpenWrt جديد (`/addrouter`)

1. من لوحة المدير في البوت اختر **الأسطول → ➕ إضافة جهاز** (أو أرسل `/addrouter office-ax3000`).
2. يحجز البوت تلقائياً أول منفذ فارغ (`201xx`) ويعطيك **أمر SSH واحد جاهز**.
3. الصق الأمر في طرفية SSH على جهاز OpenWrt:
   - يثبّت الوكيل الخفيف `/usr/bin/wrtdesk-agent.sh` (بلغة `ash` النقية) وخدمة `procd`، ويضيف الملفات إلى `/etc/sysupgrade.conf`.
   - يولّد **مفتاح `ed25519` فريد** ويطبع السطر `TUNNEL_PUBKEY:ssh-ed25519 AAAA...`.
4. أرسل هذا السطر إلى البوت — يتحقق البوت من صحة المفتاح ويضيفه تلقائياً إلى `authorized_keys` بصلاحيات `restrict,port-forwarding`، وخلال 10–15 ثانية يظهر الجهاز متصلاً.

---

## 4. أدوات المدير في Telegram

افتح اللوحة بأمر `/admin`:

- **الأسطول وملخص الصحة:** فلاتر (`الكل / متصل / غير متصل / تنبيهات`)، مع استثناء عقد Mesh الفرعية من التنبيهات الكاذبة.
- **بطاقة الجهاز:** إصلاح تلقائي، فحص اتصال، السجلات والذاكرة، إعادة تشغيل VPN (Podkop / Tachyon)، إعادة تشغيل DNS، **عرض عقد البروكسي وزمن الاستجابة عبر Clash API (`:9090`)** مع قراءة `clash_api_secret` تلقائياً، تحديث القوائم (`list_update`)، **Global Check**، **💾 نسخة احتياطية بضغطة واحدة (`sysupgrade -b -` مع فحص السلامة، تدوير آخر 5 نسخ وإرسال `.tar.gz` مباشرة إلى Telegram)**، فصل شبكة 5G، رابط ربط العميل، وإعادة التشغيل بتأكيد مزدوج.
- **`/route <router_id> <domain>`:** فحص مسار أي نطاق (FakeIP عبر البروكسي أم مباشر Direct) مع قياس سرعة HTTPS.
- **`/rebind <old_id> <new_id>`:** نقل العميل والاشتراك ذرياً في معاملة SQLite واحدة عند استبدال جهاز العميل مع حماية من التعارض وإشعار اختياري للعميل.
- **مجموعة التذاكر (`/init`):** أرسل `/init` داخل مجموعة Telegram فائقة مفعّل بها المواضيع (Topics) لإنشاء موضوع تلقائي لكل جهاز.

---

## 5. قائمة العميل الآمنة (`2 + 2 + 1`)

بعد فتح رابط `/bind` لمرة واحدة، يرى العميل 5 أزرار بسيطة وآمنة فقط:
- **⚡ فحص الإنترنت** — تقرير واضح وسريع للاتصال.
- **🔧 إصلاح بضغطة واحدة** — إعادة تشغيل ناعمة لـ VPN/DNS مع فترة تهدئة وفتح تذكرة تلقائية عند استمرار المشكلة.
- **📶 شبكات Wi-Fi** — عرض أسماء شبكات 2.4 و 5 GHz بدون كشف كلمة المرور.
- **⏳ اشتراكي** — تاريخ الانتهاء وزر التجديد (وحدة `billing` الاختيارية).
- **🆘 مراسلة الدعم** — إرسال الرسالة مباشرة إلى موضوع الجهاز في مجموعة المدير.

---

## 6. لوحة الويب (للكمبيوتر) وتطبيقات الهاتف (`/mobile`)

> **مهم:** فتح الرابط `https://<نطاقك>/api/v1/app` مباشرة بدون رمز الوصول يعيد **`HTTP 401: unauthorized`** عمداً لحماية بيانات الأجهزة. استخدم دائماً الرابط الجاهز من أمر **`/mobile`** في **محادثة خاصة** مع البوت (أو اضغط `⚙️` وأدخل `WRTDESK_INTEGRATION_TOKEN`).

أرسل `/mobile` للبوت في **محادثة خاصة** كمدير:

- **💻 متصفح الكمبيوتر (Windows / Mac / Linux) و 🍏 أجهزة Apple (iPhone / iPad / Mac — Safari PWA):** افتح الرابط الأول (`#token=...`) في أي متصفح أو في Safari (يبقى جزء `#token=` داخل المتصفح فقط ولا يُرسل للخادم). على iPhone/iPad اضغط **مشاركة ← إضافة إلى الشاشة الرئيسية** لتشغيله كتطبيق كامل بدون App Store.
- **🤖 أجهزة Android (`ru.wrtdesk.app`):** ثبّت `WrtDesk-v1.0.0.apk` (~32 كيلوبايت بدون مكتبات خارجية) ثم افتح رابط `wrtdesk://connect?...` للإعداد التلقائي بضغطة واحدة.

---

## 7. التكامل مع بوتات البيع والأسئلة الشائعة

- تفاصيل REST API وأمثلة التكامل مع Remnashop و Bedolaga و n8n والتحقق من توقيع HMAC-SHA256 موجودة في **[docs/INTEGRATION.md](INTEGRATION.md)**.
- **تحديث WrtDesk على الخادم:** `cd /opt/wrtdesk-bot && git pull origin main && systemctl restart wrtdesk-bot` (أو `docker compose up -d --build`).

---

## 8. الجديد في `v1.1.0` — `v1.2.0`: Web SSH وبروكسي LuCI وأمر `/switch` والنسخ التلقائي

- **تثبيت الخادم بأمر واحد:** `curl -fsSL https://raw.githubusercontent.com/Blackorange0110/wrtdesk/main/scripts/install.sh | sudo bash`
- **💻 طرفية Web SSH تفاعلية (WSS + PTY):** طرفية كاملة داخل لوحة الويب (`/api/v1/app`) مع ألوان و`Tab` و`Ctrl+C` و`htop` وشريط أزرار للهاتف، باستخدام تذكرة لمرة واحدة (45 ثانية) وإغلاق تلقائي بعد 15 دقيقة خمول.
- **⚙️ فتح لوحة LuCI بضغطة واحدة:** بروكسي عكسي فوري عبر نفق SSH الحالي (كشف تلقائي لـ `80`/`443`) مع كوكي آمن `HttpOnly; Secure` لمدة 30 دقيقة ونسخ أمر SSH/LuCI للكمبيوتر.
- **🌐 تبديل عقد البروكسي (`/switch <router_id> <group> <node>`):** تبديل العقدة النشطة في Clash API مباشرة من تيليغرام أو REST API.
- **💾 نسخ احتياطي أسبوعي تلقائي:** حفظ `sysupgrade -b -` تلقائياً لجميع الراوترات المتصلة (الاحتفاظ بآخر 5 نسخ) مع زر تحميل `.tar.gz` مباشرة من لوحة الويب.
