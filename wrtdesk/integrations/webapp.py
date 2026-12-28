"""Built-in self-hosted Web Dashboard & Apple PWA (iOS / iPadOS / macOS / PC) for WrtDesk.

Served at /api/v1/app (zero external CDN dependencies, zero router data without Bearer token).
Features glassmorphism dark UI, responsive desktop grid, live pulse indicators, skeleton loaders,
View Transitions, native <dialog> modals, toast notifications, and 1-tap #token= onboarding.
"""
from __future__ import annotations

APP_ICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 180 180'>"
    "<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>"
    "<stop offset='0%' stop-color='#0F172A'/><stop offset='100%' stop-color='#1E293B'/></linearGradient></defs>"
    "<rect width='180' height='180' rx='40' fill='url(#g)'/>"
    "<circle cx='90' cy='112' r='16' fill='#38BDF8'/>"
    "<path d='M58 84a45 45 0 0 1 64 0' fill='none' stroke='#38BDF8' stroke-width='12' stroke-linecap='round'/>"
    "<path d='M36 62a76 76 0 0 1 108 0' fill='none' stroke='#22C55E' stroke-width='12' stroke-linecap='round'/>"
    "</svg>"
)

MANIFEST_JSON = """{
  "name": "WrtDesk",
  "short_name": "WrtDesk",
  "description": "OpenWrt router fleet management",
  "start_url": "./app",
  "display": "standalone",
  "background_color": "#070B14",
  "theme_color": "#070B14",
  "icons": [
    {
      "src": "./app/icon.svg",
      "sizes": "any",
      "type": "image/svg+xml",
      "purpose": "any maskable"
    }
  ]
}
"""

PWA_HTML = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="WrtDesk">
<meta name="theme-color" content="#070B14">
<meta name="color-scheme" content="dark">
<link rel="manifest" href="./app/manifest.json">
<link rel="icon" type="image/svg+xml" href="./app/icon.svg">
<link rel="apple-touch-icon" href="./app/icon.svg">
<title>WrtDesk</title>
<style>
:root{
  --bg:#070B14;
  --card:rgba(19,28,49,.78);
  --card-hover:rgba(28,41,70,.92);
  --border:rgba(148,163,184,.16);
  --border-hi:rgba(56,189,248,.42);
  --input:rgba(11,17,32,.85);
  --text:#F1F5F9;--sub:#94A3B8;
  --blue:#38BDF8;--green:#22C55E;--amber:#F59E0B;--red:#EF4444;
  --shadow:0 10px 30px -10px rgba(0,0,0,.55);
}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;padding:0;min-height:100vh;color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",Roboto,sans-serif;background:var(--bg)}
body{
  background-image:
    radial-gradient(ellipse 80% 50% at 15% -10%, rgba(56,189,248,.16), transparent 60%),
    radial-gradient(ellipse 60% 45% at 85% 0%, rgba(34,197,94,.11), transparent 55%);
  background-attachment:fixed;
  padding:calc(16px + env(safe-area-inset-top)) 16px calc(32px + env(safe-area-inset-bottom));
}
.wrap{max-width:1100px;margin:0 auto}
.topbar{display:flex;align-items:center;gap:12px;margin-bottom:16px}
.brand-logo{width:38px;height:38px;border-radius:12px;background:linear-gradient(135deg,#0EA5E9,#22C55E);padding:2px;flex-shrink:0;box-shadow:0 0 22px rgba(56,189,248,.3)}
.brand-logo img{width:100%;height:100%;border-radius:10px;display:block}
.title-col{flex:1;min-width:0}
h1{margin:0;font-size:23px;font-weight:800;letter-spacing:-0.025em;background:linear-gradient(90deg,#F8FAFC,#BAE6FD);-webkit-background-clip:text;background-clip:text;color:transparent}
.sub{display:flex;align-items:center;gap:7px;font-size:12.5px;color:var(--sub);margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}

/* Live pulsing status dot */
.dot{width:8px;height:8px;border-radius:50%;background:var(--green);position:relative;flex-shrink:0;display:inline-block}
.dot::after{content:"";position:absolute;inset:-4px;border-radius:50%;border:2px solid var(--green);opacity:0;animation:pulseRing 2.2s cubic-bezier(.22,.61,.36,1) infinite}
.dot.warn{background:var(--amber)}.dot.warn::after{border-color:var(--amber)}
.dot.err{background:var(--red)}.dot.err::after{display:none}
@keyframes pulseRing{0%{transform:scale(.75);opacity:.85}75%,100%{transform:scale(1.9);opacity:0}}

.icon-btn{
  width:42px;height:42px;border-radius:12px;border:1px solid var(--border);
  background:var(--card);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);
  color:var(--text);font-size:18px;display:flex;align-items:center;justify-content:center;
  cursor:pointer;transition:transform .16s ease,border-color .18s ease,background .18s ease,box-shadow .18s ease;
}
.icon-btn:hover{border-color:var(--border-hi);background:var(--card-hover);box-shadow:0 0 16px rgba(56,189,248,.18)}
.icon-btn:active{transform:scale(.93)}
.spinning{animation:spin .8s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}

.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:14px}
.stat{
  background:var(--card);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);
  border:1px solid var(--border);border-radius:14px;padding:12px 14px;
  transition:transform .2s ease,border-color .2s ease;box-shadow:var(--shadow);
}
.stat:hover{transform:translateY(-2px);border-color:rgba(148,163,184,.3)}
.stat-v{font-size:24px;font-weight:800;line-height:1.1;letter-spacing:-0.02em}
.stat-l{font-size:11.5px;color:var(--sub);margin-top:4px;font-weight:500}

.toolbar{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:16px;align-items:center}
.search{
  flex:1 1 260px;padding:11px 14px;border-radius:12px;border:1px solid var(--border);
  background:var(--input);color:var(--text);font-size:14.5px;outline:none;
  transition:border-color .18s ease,box-shadow .18s ease;
}
.search:focus{border-color:var(--blue);box-shadow:0 0 0 3px rgba(56,189,248,.15)}
.search::placeholder{color:var(--sub)}
.filters{display:grid;grid-template-columns:repeat(4,auto);gap:6px}
.chip{
  padding:9px 12px;border-radius:10px;border:1px solid var(--border);
  background:var(--card);color:var(--sub);font-size:12.5px;font-weight:600;
  text-align:center;cursor:pointer;white-space:nowrap;
  transition:all .16s ease;
}
.chip:hover{color:var(--text);border-color:rgba(148,163,184,.35)}
.chip.active{background:linear-gradient(135deg,rgba(37,99,235,.32),rgba(56,189,248,.22));color:#E0F2FE;border-color:var(--blue);box-shadow:0 0 14px rgba(56,189,248,.2)}

/* Responsive fleet grid: 1 col mobile, 2 cols tablet, 3 cols desktop */
.fleet-grid{display:grid;grid-template-columns:1fr;gap:10px}
@media(min-width:720px){.fleet-grid{grid-template-columns:repeat(2,1fr)}}
@media(min-width:1040px){.fleet-grid{grid-template-columns:repeat(3,1fr)}}

.card{
  display:flex;background:var(--card);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);
  border:1px solid var(--border);border-radius:16px;overflow:hidden;cursor:pointer;
  box-shadow:var(--shadow);
  transition:transform .2s cubic-bezier(.22,.61,.36,1),border-color .2s ease,background .2s ease,box-shadow .2s ease;
  opacity:0;animation:cardIn .38s cubic-bezier(.22,.61,.36,1) forwards;
}
.card:hover{transform:translateY(-3px);border-color:var(--border-hi);background:var(--card-hover);box-shadow:0 16px 34px -12px rgba(0,0,0,.65),0 0 18px rgba(56,189,248,.12)}
.card:active{transform:translateY(-1px) scale(.99)}
@keyframes cardIn{from{opacity:0;transform:translateY(10px) scale(.985)}to{opacity:1;transform:none}}

.strip{width:4px;margin:12px 0 12px 5px;border-radius:4px;flex-shrink:0}
.card-body{flex:1;padding:13px 14px 13px 12px;min-width:0}
.card-head{display:flex;align-items:center;justify-content:space-between;gap:8px}
.rname{font-size:16px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chev{color:var(--sub);font-size:20px;line-height:1;transition:transform .18s ease,color .18s ease}
.card:hover .chev{transform:translateX(3px);color:var(--blue)}
.rmodel{font-size:12px;color:var(--sub);margin:3px 0 10px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.badges{display:flex;flex-wrap:wrap;gap:6px}
.badge{
  font-size:11.5px;font-weight:600;padding:4px 9px;border-radius:8px;
  background:rgba(7,11,20,.65);border:1px solid var(--border);
}

/* Skeleton shimmer while loading */
.skel{
  height:106px;border-radius:16px;border:1px solid var(--border);
  background:linear-gradient(100deg,rgba(19,28,49,.6) 30%,rgba(56,189,248,.1) 50%,rgba(19,28,49,.6) 70%);
  background-size:220% 100%;animation:shimmer 1.3s ease-in-out infinite;
}
@keyframes shimmer{0%{background-position:100% 0}100%{background-position:-100% 0}}

.detail-wrap{max-width:760px;margin:0 auto;animation:cardIn .26s ease forwards}
.empty{grid-column:1/-1;background:var(--card);border:1px solid var(--border);border-radius:18px;padding:30px 18px;text-align:center;box-shadow:var(--shadow)}
.btn{
  padding:12px 14px;border-radius:12px;border:1px solid var(--border);
  background:var(--card);color:var(--text);font-size:14px;font-weight:600;
  cursor:pointer;text-align:center;transition:transform .14s ease,border-color .16s ease,background .16s ease,box-shadow .16s ease;
}
.btn:hover{border-color:var(--border-hi);background:var(--card-hover)}
.btn:active{transform:scale(.97)}
.btn-primary{background:linear-gradient(135deg,#15803D,#166534);border-color:#22C55E;color:#ECFDF5;width:100%;box-shadow:0 6px 20px rgba(34,197,94,.22)}
.btn-primary:hover{background:linear-gradient(135deg,#16A34A,#15803D);box-shadow:0 8px 24px rgba(34,197,94,.32)}
.btn-blue{background:linear-gradient(135deg,rgba(37,99,235,.28),rgba(56,189,248,.18));border-color:rgba(56,189,248,.45);color:#E0F2FE}
.btn-red{background:rgba(127,29,29,.35);border-color:rgba(239,68,68,.45);color:#FCA5A5}
.btn-red:hover{background:rgba(153,27,27,.5)}
.sec{font-size:11px;font-weight:700;color:var(--sub);letter-spacing:.09em;text-transform:uppercase;margin:16px 0 8px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:8px}
.out{
  background:var(--input);border:1px solid var(--border);border-radius:14px;padding:14px;
  font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;
  white-space:pre-wrap;word-break:break-word;line-height:1.5;min-height:72px;
}
.out-head{display:flex;justify-content:space-between;align-items:center;margin:16px 0 8px}

/* Native <dialog> with smooth entry */
dialog{
  padding:0;border:1px solid var(--border-hi);border-radius:18px;
  background:#0F172A;color:var(--text);width:min(92vw,460px);
  box-shadow:0 24px 60px rgba(0,0,0,.75);
  opacity:0;transform:translateY(12px) scale(.97);
  transition:opacity .2s ease,transform .2s ease,overlay .2s allow-discrete,display .2s allow-discrete;
}
dialog[open]{opacity:1;transform:none}
@starting-style{dialog[open]{opacity:0;transform:translateY(12px) scale(.97)}}
dialog::backdrop{background:rgba(3,7,18,.72);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}
.dlg-inner{padding:20px}
.dlg-inner h2{margin:0 0 10px;font-size:18px}
.dlg-inner p{margin:0 0 12px;font-size:13px;color:var(--sub);line-height:1.45}

/* Floating toast */
.toast{
  position:fixed;left:50%;bottom:calc(20px + env(safe-area-inset-bottom));
  transform:translate(-50%, 24px);opacity:0;pointer-events:none;z-index:100;
  background:#0F172A;border:1px solid var(--border-hi);color:var(--text);
  padding:10px 16px;border-radius:999px;font-size:13px;font-weight:600;
  box-shadow:0 12px 30px rgba(0,0,0,.6);transition:opacity .22s ease,transform .22s ease;
}
.toast.show{opacity:1;transform:translate(-50%, 0)}

.hidden{display:none!important}
.ios-tip{background:rgba(17,43,69,.85);border:1px solid rgba(56,189,248,.4);border-radius:14px;padding:10px 14px;font-size:12.5px;color:#BAE6FD;margin-bottom:14px;display:flex;align-items:center;justify-content:space-between;gap:10px}
@media(max-width:600px){
  .stats{gap:6px}.stat{padding:10px 8px}.stat-v{font-size:20px}
  .filters{width:100%;grid-template-columns:repeat(4,1fr)}.chip{padding:8px 4px;font-size:12px}
}
@media(prefers-reduced-motion:reduce){
  *,*::before,*::after{animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important}
}
</style>
</head>
<body>
<div class="wrap">
  <!-- Main fleet view -->
  <div id="view-fleet">
    <div class="topbar">
      <div class="brand-logo"><img src="./app/icon.svg" alt="WrtDesk"></div>
      <div class="title-col">
        <h1>WrtDesk</h1>
        <div class="sub"><span class="dot warn" id="live-dot"></span><span id="subtitle">Загружаю парк...</span></div>
      </div>
      <button class="icon-btn" id="btn-lang" title="RU / EN" style="font-size:12px;font-weight:700">EN</button>
      <button class="icon-btn" id="btn-audit" title="Журнал">📜</button>
      <button class="icon-btn" id="btn-refresh" title="Обновить"><span id="ico-refresh">🔄</span></button>
      <button class="icon-btn" id="btn-settings" title="Настройки">⚙️</button>
    </div>

    <div id="ios-tip" class="ios-tip hidden">
      <span>🍏 На iPhone/iPad: нажмите «Поделиться» → <b>На экран «Домой»</b> для запуска как приложение</span>
      <button class="icon-btn" style="width:28px;height:28px;font-size:13px" id="btn-tip-close">✕</button>
    </div>

    <div class="stats">
      <div class="stat"><div class="stat-v" style="color:var(--green)" id="st-on">0</div><div class="stat-l">Онлайн</div></div>
      <div class="stat"><div class="stat-v" style="color:var(--red)" id="st-off">0</div><div class="stat-l">Оффлайн</div></div>
      <div class="stat"><div class="stat-v" style="color:var(--amber)" id="st-prob">0</div><div class="stat-l">Внимание</div></div>
      <div class="stat"><div class="stat-v" style="color:var(--blue)" id="st-own">0</div><div class="stat-l">Клиенты</div></div>
    </div>

    <div class="toolbar">
      <input class="search" id="search" name="router_filter" type="search" autocomplete="off" autocorrect="off" spellcheck="false" placeholder="🔍 Поиск роутера по имени или модели...">
      <div class="filters">
        <div class="chip active" data-f="all">Все</div>
        <div class="chip" data-f="on">🟢 Онлайн</div>
        <div class="chip" data-f="off">🔴 Офф</div>
        <div class="chip" data-f="prob">⚠️ Сбои</div>
      </div>
    </div>

    <div class="fleet-grid" id="fleet-list">
      <div class="skel"></div><div class="skel"></div><div class="skel"></div>
      <div class="skel"></div><div class="skel"></div><div class="skel"></div>
    </div>
  </div>

  <!-- Router detail view -->
  <div id="view-detail" class="detail-wrap hidden">
    <div class="topbar">
      <button class="icon-btn" id="btn-back" title="Назад">←</button>
      <div class="title-col">
        <h1 id="d-name">Router</h1>
        <div class="sub" id="d-sub">OpenWrt</div>
      </div>
    </div>

    <div id="d-badges" class="badges" style="margin-bottom:14px"></div>

    <div class="sec">Быстрая помощь</div>
    <button class="btn btn-primary" style="margin-bottom:8px" data-act="auto_repair" data-lbl="Автопочинка">🔧 Починить в 1 клик</button>
    <div class="grid2">
      <button class="btn btn-blue" data-act="diag" data-lbl="Проверка интернета">⚡ Проверить интернет</button>
      <button class="btn" data-act="wifi_info" data-lbl="Сети Wi-Fi">📶 Сети Wi-Fi</button>
    </div>

    <div class="sec">Службы и маршрутизация</div>
    <div class="grid2">
      <button class="btn" data-act="routing_restart" data-lbl="Перезапуск Podkop / Tachyon">🔄 Перезапуск VPN</button>
      <button class="btn" data-act="dns_restart" data-lbl="Перезапуск DNS">🔁 Перезапуск DNS</button>
    </div>
    <div class="grid2">
      <button class="btn" data-act="proxy_nodes" data-lbl="Прокси-узлы (Clash API)">🌐 Прокси-узлы</button>
      <button class="btn" data-act="list_update" data-lbl="Обновление списков">📥 Обновить списки</button>
    </div>
    <div class="grid2">
      <button class="btn" id="btn-route">🧭 Маршрут домена</button>
      <button class="btn" data-act="global_check" data-lbl="Global Check">🩺 Global Check</button>
    </div>
    <div class="grid2">
      <button class="btn" data-act="split5g" data-lbl="Разделить 5G">📶 Разделить 5G</button>
      <button class="btn" data-act="logs" data-lbl="Логи и RAM">📋 Логи и RAM</button>
    </div>

    <div class="sec">Удалённый доступ</div>
    <div class="grid2">
      <button class="btn btn-blue" id="btn-luci">⚙️ Админка LuCI</button>
      <button class="btn btn-blue" id="btn-ssh">💻 Web SSH</button>
    </div>
    <button class="btn" style="width:100%;margin-bottom:8px" id="btn-ssh-cmd">📋 Скопировать SSH / LuCI команду для ПК</button>

    <div class="sec">Клиент и устройство</div>
    <div class="grid2">
      <button class="btn" id="btn-backup">💾 Бэкап OpenWrt</button>
      <button class="btn btn-blue" id="btn-bind">🔗 Ссылка клиенту</button>
    </div>
    <div id="dl-wrap" class="hidden" style="margin-bottom:8px">
      <button class="btn btn-blue" style="width:100%" id="btn-dl-backup">⬇️ Скачать последний .tar.gz бэкап</button>
    </div>
    <button class="btn btn-red" style="width:100%" id="btn-reboot">⚠️ Перезагрузка роутера</button>

    <div class="out-head">
      <span class="sec" style="margin:0">Результат</span>
      <button class="badge" style="color:var(--blue);cursor:pointer" id="btn-copy">📋 Копировать</button>
    </div>
    <div class="out" id="d-out">Выберите действие выше — результат появится здесь.</div>
  </div>
</div>

<dialog id="dlg-auth">
  <div class="dlg-inner">
    <h2>⚙️ Подключение к WrtDesk</h2>
    <p>Введите секретный токен (<code>WRTDESK_INTEGRATION_TOKEN</code>) или откройте готовую ссылку из команды <code>/mobile</code> в личном чате с ботом.</p>
    <input class="search" style="width:100%" id="inp-token" name="wrtdesk_bearer_token" type="password" autocomplete="new-password" placeholder="Вставьте токен...">
    <div class="grid2" style="margin-top:12px;margin-bottom:0">
      <button class="btn" id="btn-auth-cancel">Отмена</button>
      <button class="btn btn-blue" id="btn-auth-save">Сохранить</button>
    </div>
  </div>
</dialog>

<dialog id="dlg-audit" style="width:min(94vw,560px)">
  <div class="dlg-inner">
    <h2>📜 Журнал действий</h2>
    <div class="out" id="audit-body" style="max-height:60vh;overflow:auto">Загружаю...</div>
    <button class="btn btn-blue" style="width:100%;margin-top:12px" id="btn-audit-close">Закрыть</button>
  </div>
</dialog>

<div class="toast" id="toast"></div>

<script>
(function(){
  const KEY_TOK = 'wrtdesk_api_token';
  const apiBase = location.pathname.replace(/\/app\/?$/, '');
  let sshJump = '';
  let allRouters = [];
  let curFilter = 'all';
  let curRouter = null;
  let toastTimer = null;

  function showToast(msg){
    const t = document.getElementById('toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove('show'), 2400);
  }

  function withTransition(fn){
    if (document.startViewTransition) document.startViewTransition(fn);
    else fn();
  }

  function bindDialogLightDismiss(dlg){
    dlg.addEventListener('click', (e) => {
      const r = dlg.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dlg.close();
    });
  }
  const dlgAuth = document.getElementById('dlg-auth');
  const dlgAudit = document.getElementById('dlg-audit');
  bindDialogLightDismiss(dlgAuth);
  bindDialogLightDismiss(dlgAudit);

  // 1-tap onboarding via #token=...
  if (location.hash && location.hash.includes('token=')) {
    const p = new URLSearchParams(location.hash.slice(1));
    const t = (p.get('token') || '').trim();
    if (t) {
      localStorage.setItem(KEY_TOK, t);
      history.replaceState(null, '', location.pathname);
      showToast('✅ Подключение сохранено');
    }
  }

  const isIos = /iPad|iPhone|iPod/.test(navigator.userAgent) && !window.MSStream;
  const isStandalone = window.navigator.standalone === true || matchMedia('(display-mode: standalone)').matches;
  if (isIos && !isStandalone && !localStorage.getItem('wrtdesk_ios_tip_seen')) {
    document.getElementById('ios-tip').classList.remove('hidden');
  }
  document.getElementById('btn-tip-close').onclick = () => {
    localStorage.setItem('wrtdesk_ios_tip_seen', '1');
    document.getElementById('ios-tip').classList.add('hidden');
  };

  function getTok(){ return (localStorage.getItem(KEY_TOK) || '').trim(); }
  function esc(s){ return String(s||'').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
  function fmtUptime(s){
    if(!s) return '—';
    const d=Math.floor(s/86400), h=Math.floor((s%86400)/3600), m=Math.floor((s%3600)/60);
    return d ? `${d} дн. ${h} ч.` : (h ? `${h} ч. ${m} мин.` : `${m} мин.`);
  }
  function fmtAge(s){
    if(s<60) return `${s}с`;
    if(s<3600) return `${Math.floor(s/60)} мин`;
    return `${Math.floor(s/3600)} ч`;
  }

  async function api(method, path, body, timeoutMs=15000){
    const tok = getTok();
    if(!tok) throw new Error('HTTP 401: unauthorized');
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const r = await fetch(apiBase + path, {
        method,
        headers: {'Authorization':'Bearer '+tok, 'Accept':'application/json', ...(body?{'Content-Type':'application/json'}:{})},
        body: body ? JSON.stringify(body) : undefined,
        signal: ctrl.signal
      });
      const txt = await r.text();
      let data = {};
      try { data = txt ? JSON.parse(txt) : {}; } catch(_) {}
      if (!r.ok) throw new Error('HTTP ' + r.status + (data.error ? ': ' + data.error : ''));
      return data;
    } finally { clearTimeout(timer); }
  }

  function animateNum(el, target){
    const start = parseInt(el.textContent, 10) || 0;
    if (start === target) { el.textContent = target; return; }
    const dur = 260, t0 = performance.now();
    function step(t){
      const k = Math.min(1, (t - t0) / dur);
      el.textContent = Math.round(start + (target - start) * k);
      if (k < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  async function loadFleet(){
    const sub = document.getElementById('subtitle');
    const dot = document.getElementById('live-dot');
    const icoRef = document.getElementById('ico-refresh');
    icoRef.classList.add('spinning');
    dot.className = 'dot warn';
    sub.textContent = 'Обновляю парк...';

    if (!getTok()) {
      icoRef.classList.remove('spinning');
      dot.className = 'dot err';
      sub.textContent = 'Требуется токен доступа';
      document.getElementById('fleet-list').innerHTML =
        `<div class="empty"><div style="font-size:36px;margin-bottom:8px">🔑</div>` +
        `<div style="font-weight:700;font-size:16px;margin-bottom:6px">Требуется авторизация</div>` +
        `<div style="font-size:13px;color:var(--sub);margin-bottom:16px">Откройте готовую ссылку из команды <code>/mobile</code> в личном чате с ботом или вставьте токен в настройках.</div>` +
        `<button class="btn btn-blue" id="btn-need-auth">⚙️ Ввести токен</button></div>`;
      document.getElementById('btn-need-auth').onclick = () => dlgAuth.showModal();
      return;
    }
    try {
      const d = await api('GET', '/fleet', null, 15000);
      const s = d.summary || {};
      animateNum(document.getElementById('st-on'), s.online ?? 0);
      animateNum(document.getElementById('st-off'), s.offline ?? 0);
      animateNum(document.getElementById('st-prob'), s.problems ?? 0);
      animateNum(document.getElementById('st-own'), s.owners ?? 0);
      const hhmm = new Date().toTimeString().slice(0,5);
      dot.className = (s.problems || s.offline) ? 'dot warn' : 'dot';
      sshJump = d.ssh_jump || '';
    sub.textContent = `${d.brand || 'WrtDesk'} · обновлено в ${hhmm}`;
      allRouters = d.routers || [];
      renderFleet();
    } catch(e) {
      const isAuth = String(e.message || '').includes('401');
      dot.className = 'dot err';
      sub.textContent = isAuth ? 'Нужен токен доступа' : 'Нет связи с сервером';
      document.getElementById('fleet-list').innerHTML =
        `<div class="empty"><div style="font-size:36px;margin-bottom:8px">${isAuth ? '🔑' : '📡'}</div>` +
        `<div style="font-weight:700;font-size:16px;margin-bottom:6px">${isAuth ? 'Требуется авторизация' : 'Нет связи с сервером WrtDesk'}</div>` +
        `<div style="font-size:13px;color:var(--sub);margin-bottom:16px">${isAuth ? 'Откройте готовую ссылку из команды /mobile в личном чате с ботом или вставьте токен в настройках.' : esc(e.message)}</div>` +
        `<div class="grid2" style="max-width:340px;margin:0 auto"><button class="btn btn-primary" onclick="location.reload()">🔄 Повторить</button>` +
        `<button class="btn" id="btn-err-set">⚙️ Настройки</button></div></div>`;
      const b = document.getElementById('btn-err-set');
      if(b) b.onclick = () => dlgAuth.showModal();
    } finally {
      icoRef.classList.remove('spinning');
    }
  }

  function renderFleet(){
    const q = (document.getElementById('search').value || '').trim().toLowerCase();
    const list = allRouters.filter(r => {
      if (curFilter==='on' && !r.online) return false;
      if (curFilter==='off' && r.online) return false;
      if (curFilter==='prob' && !r.problem) return false;
      if (q && !(r.id+' '+r.name+' '+r.model).toLowerCase().includes(q)) return false;
      return true;
    });
    const el = document.getElementById('fleet-list');
    if (!list.length) {
      el.innerHTML = `<div class="empty"><div style="color:var(--sub)">Роутеры по выбранному фильтру не найдены</div></div>`;
      return;
    }
    el.innerHTML = '';
    list.forEach((r, idx) => {
      const stripCol = !r.online ? 'var(--red)' : (r.problem ? 'var(--amber)' : 'var(--green)');
      const badges = [];
      if (!r.online) {
        badges.push(`<span class="badge" style="color:var(--red)">Оффлайн ${fmtAge(r.age_s||0)}</span>`);
      } else {
        badges.push(`<span class="badge">⏱ ${fmtUptime(r.uptime)}</span>`);
        if (r.temp && r.temp !== '—') badges.push(`<span class="badge">🌡 ${esc(r.temp)}</span>`);
        if (r.health && r.health.overlay_pct != null) {
          const ov = r.health.overlay_pct;
          badges.push(`<span class="badge" style="color:${ov>=80?'var(--amber)':'var(--text)'}">💾 ${ov}%</span>`);
        }
        const rt = r.routing || {};
        if (rt.engine && rt.engine !== 'none') {
          const up = !!rt.up;
          const engLbl = rt.engine === 'tachyon' ? 'Tachyon' : 'Podkop';
          const isMesh = String(r.id).toLowerCase().includes('mesh') && !up;
          if (isMesh) badges.push(`<span class="badge" style="color:var(--sub)">Mesh</span>`);
          else badges.push(`<span class="badge" style="color:${up?'var(--green)':'var(--red)'}">${engLbl} ${up?'✓':'✕'}</span>`);
        } else if (r.podkop && r.podkop.singbox_up != null) {
          const up = !!r.podkop.singbox_up;
          const isMesh = String(r.id).toLowerCase().includes('mesh') && !up;
          if (isMesh) badges.push(`<span class="badge" style="color:var(--sub)">Mesh</span>`);
          else badges.push(`<span class="badge" style="color:${up?'var(--green)':'var(--red)'}">${up?'Podkop ✓':'Podkop ✕'}</span>`);
        }
      }
      if (r.owners && r.owners.length) badges.push(`<span class="badge" style="color:var(--blue)">👤 ${r.owners.length}</span>`);

      const div = document.createElement('div');
      div.className = 'card';
      div.style.animationDelay = Math.min(idx * 25, 300) + 'ms';
      div.innerHTML = `<div class="strip" style="background:${stripCol}"></div><div class="card-body">` +
        `<div class="card-head"><div class="rname">${esc(r.name||r.id)}</div><div class="chev">›</div></div>` +
        `<div class="rmodel">${esc(r.model||'OpenWrt')}${r.name&&r.name!==r.id?' · '+esc(r.id):''}</div>` +
        `<div class="badges">${badges.join('')}</div></div>`;
      div.onclick = () => openDetail(r);
      el.appendChild(div);
    });
  }

  function openDetail(r){
    curRouter = r;
    withTransition(() => {
      document.getElementById('view-fleet').classList.add('hidden');
      document.getElementById('view-detail').classList.remove('hidden');
      document.getElementById('dl-wrap').classList.add('hidden');
      document.getElementById('d-name').textContent = r.name || r.id;
      document.getElementById('d-sub').textContent = `${r.model || 'OpenWrt'} · ${r.release || '—'}`;
      const b = [];
      b.push(`<span class="badge" style="color:${r.online?'var(--green)':'var(--red)'}">${r.online?'🟢 Онлайн':'🔴 Оффлайн'}</span>`);
      if (r.online) b.push(`<span class="badge">⏱ ${fmtUptime(r.uptime)}</span>`);
      if (r.temp && r.temp !== '—') b.push(`<span class="badge">🌡 ${esc(r.temp)}</span>`);
      document.getElementById('d-badges').innerHTML = b.join('');
      document.getElementById('d-out').textContent = 'Выберите действие выше — результат появится здесь.';
    });
    window.scrollTo({top:0, behavior:'smooth'});
  }

  function formatActionRes(act, res){
    if (act === 'diag' && res.data) {
      const d = res.data;
      if (!d.ok) return '❌ Роутер не отвечает по SSH:\n' + (d.raw || '');
      const eps = d.endpoints || [];
      return `🔍 Диагностика ${curRouter.id}\n` + eps.map(ep => `${ep.ok?'✅':'❌'} ${ep.name}: ${ep.result}`).join('\n');
    }
    const raw = (res.output || '').replace(/<[^>]+>/g, '');
    return (res.ok ? '✅ Выполнено:\n' : '❌ Ошибка:\n') + (raw || JSON.stringify(res, null, 2));
  }

  document.querySelectorAll('[data-act]').forEach(btn => {
    btn.onclick = async () => {
      if (!curRouter) return;
      const act = btn.dataset.act, lbl = btn.dataset.lbl;
      const out = document.getElementById('d-out');
      out.textContent = `⏳ Выполняю: ${lbl}...`;
      try {
        const res = await api('POST', `/routers/${encodeURIComponent(curRouter.id)}/action`, {action: act}, 85000);
        out.textContent = formatActionRes(act, res);
        showToast(res.ok ? `✅ ${lbl}` : `⚠️ ${lbl}: ошибка`);
      } catch(e) {
        const m = e.name === 'AbortError' ? 'timeout (85s)' : e.message;
        const isRest = ['podkop_restart','routing_restart','dns_restart','auto_repair','list_update'].includes(act);
        out.textContent = isRest
          ? `⏱ Связь прервалась во время перезапуска (${m}).\n\nЕсли вы подключены через этот же роутер — это нормально: команда завершается на роутере. Нажмите «⚡ Проверить интернет» через 5–10 сек.`
          : `❌ Ошибка: ${m}`;
      }
    };
  });

  document.getElementById('btn-route').onclick = async () => {
    if (!curRouter) return;
    const dom = (prompt('Введите домен для проверки маршрута (например youtube.com или sber.ru):', 'youtube.com') || '').trim();
    if (!dom) return;
    const out = document.getElementById('d-out');
    out.textContent = `⏳ Проверяю маршрут для ${dom}...`;
    try {
      const res = await api('POST', `/routers/${encodeURIComponent(curRouter.id)}/action`, {action: 'route_check', domain: dom}, 20000);
      out.textContent = formatActionRes('route_check', res);
    } catch(e) { out.textContent = '❌ Ошибка: ' + e.message; }
  };

  document.getElementById('btn-luci').onclick = async () => {
    if (!curRouter) return;
    const out = document.getElementById('d-out');
    out.textContent = `⏳ Открываю защищённую сессию LuCI для ${curRouter.id}...`;
    const tab = window.open('about:blank', '_blank');
    try {
      const res = await api('POST', `/routers/${encodeURIComponent(curRouter.id)}/luci-session`, {}, 15000);
      if (res.entry_url) {
        const target = `${apiBase}/${res.entry_url}`;
        if (tab) tab.location.href = target;
        else location.href = target;
        out.textContent = `✅ Сессия LuCI открыта (действует 30 мин, автозакрытие туннеля при простое 15 мин).`;
        showToast('⚙️ LuCI открыт в новой вкладке');
      } else {
        if (tab) tab.close();
        out.textContent = '❌ Не удалось создать сессию LuCI';
      }
    } catch(e) {
      if (tab) tab.close();
      out.textContent = '❌ Ошибка LuCI: ' + e.message;
    }
  };

  document.getElementById('btn-ssh').onclick = () => {
    if (!curRouter) return;
    const url = `${apiBase}/ssh/${encodeURIComponent(curRouter.id)}`;
    window.open(url, '_blank');
    showToast('💻 Web SSH открыт в новой вкладке');
  };

  document.getElementById('btn-ssh-cmd').onclick = () => {
    if (!curRouter) return;
    const p = curRouter.ssh_port || 22;
    const cmd = `ssh -J ${sshJump || 'root@YOUR_SERVER'} -p ${p} -L 8080:127.0.0.1:80 root@127.0.0.1`;
    navigator.clipboard?.writeText(cmd).then(() => {
      showToast('📋 Команда SSH/LuCI скопирована');
    }).catch(() => {});
    document.getElementById('d-out').textContent =
      `📋 Команда для терминала ПК (SSH + проброс LuCI на http://127.0.0.1:8080):\n\n${cmd}`;
  };

  document.getElementById('btn-backup').onclick = async () => {
    if (!curRouter) return;
    const out = document.getElementById('d-out');
    out.textContent = `⏳ Снимаю бэкап OpenWrt (sysupgrade -b) с ${curRouter.id}...`;
    try {
      const res = await api('POST', `/routers/${encodeURIComponent(curRouter.id)}/backup`, {}, 45000);
      out.textContent = `✅ ${res.summary || 'Бэкап создан'}\nФайл сохранён на сервере (ротация 5 шт.).`;
      document.getElementById('dl-wrap').classList.remove('hidden');
      showToast('💾 Бэкап готов к скачиванию');
    } catch(e) { out.textContent = '❌ Ошибка бэкапа: ' + e.message; }
  };

  document.getElementById('btn-dl-backup').onclick = async () => {
    if (!curRouter) return;
    try {
      const r = await fetch(`${apiBase}/routers/${encodeURIComponent(curRouter.id)}/backups/latest`, {
        headers: {'Authorization': 'Bearer ' + getTok()}
      });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const blob = await r.blob();
      const cd = r.headers.get('Content-Disposition') || '';
      const m = cd.match(/filename="([^"]+)"/);
      const fname = m ? m[1] : `${curRouter.id}-backup.tar.gz`;
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = fname;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      showToast(`⬇️ Скачиваю ${fname}`);
    } catch(e) { showToast('❌ ' + e.message); }
  };

  document.getElementById('btn-bind').onclick = async () => {
    if (!curRouter) return;
    const out = document.getElementById('d-out');
    out.textContent = '⏳ Создаю одноразовую ссылку привязки...';
    try {
      const res = await api('POST', '/bind-link', {router_id: curRouter.id}, 10000);
      const url = res.bind_url || '';
      out.textContent = `🔗 Одноразовая ссылка для ${curRouter.id} (7 дней):\n\n${url}`;
      if (navigator.share && url) {
        try { await navigator.share({title: 'WrtDesk — привязка роутера', text: `Ссылка для привязки роутера ${curRouter.id}:`, url}); } catch(_) {}
      } else {
        showToast('🔗 Ссылка создана');
      }
    } catch(e) { out.textContent = '❌ Ошибка: ' + e.message; }
  };

  document.getElementById('btn-reboot').onclick = async () => {
    if (!curRouter) return;
    if (!confirm(`Перезагрузить роутер ${curRouter.id}? Интернет пропадёт на 1–2 минуты.`)) return;
    const out = document.getElementById('d-out');
    out.textContent = '⏳ Отправляю команду перезагрузки...';
    try {
      const res = await api('POST', `/routers/${encodeURIComponent(curRouter.id)}/action`, {action: 'reboot'}, 15000);
      out.textContent = formatActionRes('reboot', res);
      showToast('⚠️ Команда перезагрузки отправлена');
    } catch(e) { out.textContent = '❌ Ошибка: ' + e.message; }
  };

  document.getElementById('btn-copy').onclick = async () => {
    try {
      await navigator.clipboard.writeText(document.getElementById('d-out').textContent);
      showToast('📋 Скопировано в буфер');
    } catch(_) {}
  };
  document.getElementById('btn-back').onclick = () => {
    withTransition(() => {
      document.getElementById('view-detail').classList.add('hidden');
      document.getElementById('view-fleet').classList.remove('hidden');
    });
  };
  document.getElementById('btn-refresh').onclick = loadFleet;
  document.getElementById('search').oninput = renderFleet;
  document.querySelectorAll('.chip').forEach(ch => {
    ch.onclick = () => {
      document.querySelectorAll('.chip').forEach(x => x.classList.remove('active'));
      ch.classList.add('active');
      curFilter = ch.dataset.f;
      renderFleet();
    };
  });
  document.getElementById('btn-settings').onclick = () => {
    document.getElementById('inp-token').value = getTok();
    dlgAuth.showModal();
  };
  document.getElementById('btn-auth-cancel').onclick = () => dlgAuth.close();
  document.getElementById('btn-auth-save').onclick = () => {
    localStorage.setItem(KEY_TOK, document.getElementById('inp-token').value.trim());
    dlgAuth.close();
    showToast('✅ Токен сохранён');
    loadFleet();
  };
  document.getElementById('btn-audit').onclick = async () => {
    dlgAudit.showModal();
    const body = document.getElementById('audit-body');
    body.textContent = '⏳ Загружаю журнал...';
    try {
      const d = await api('GET', '/audit', null, 10000);
      const items = d.items || [];
      body.textContent = items.length
        ? items.map(i => `${i.ok?'✅':'❌'} ${new Date(i.ts*1000).toLocaleString()} · ${i.router_id} · ${i.action}\n   ${i.summary||''}`).join('\n\n')
        : 'Журнал пока пуст.';
    } catch(e) { body.textContent = '❌ ' + e.message; }
  };
  document.getElementById('btn-audit-close').onclick = () => dlgAudit.close();

  // Lightweight RU <-> EN UI switcher (shared with Web SSH via localStorage.wrtdesk_lang)
  const KEY_LANG = 'wrtdesk_lang';
  const I18N_EN = {
    'Онлайн': 'Online', 'Оффлайн': 'Offline', 'Внимание': 'Attention', 'Клиенты': 'Clients',
    'Все': 'All', '🟢 Онлайн': '🟢 Online', '🔴 Офф': '🔴 Off', '⚠️ Сбои': '⚠️ Issues',
    'Быстрая помощь': 'Quick Help', '🔧 Починить в 1 клик': '🔧 1-Click Fix',
    '⚡ Проверить интернет': '⚡ Check Internet', '📶 Сети Wi-Fi': '📶 Wi-Fi Networks',
    'Службы и маршрутизация': 'Services & Routing', '🔄 Перезапуск VPN': '🔄 Restart VPN',
    '🔁 Перезапуск DNS': '🔁 Restart DNS', '🌐 Прокси-узлы': '🌐 Proxy Nodes',
    '📥 Обновить списки': '📥 Update Lists', '🧭 Маршрут домена': '🧭 Domain Route',
    '📶 Разделить 5G': '📶 Split 5G', '📋 Логи и RAM': '📋 Logs & RAM',
    'Удалённый доступ': 'Remote Access', '⚙️ Админка LuCI': '⚙️ LuCI Admin',
    '📋 Скопировать SSH / LuCI команду для ПК': '📋 Copy PC SSH / LuCI Command',
    'Клиент и устройство': 'Client & Device', '💾 Бэкап OpenWrt': '💾 OpenWrt Backup',
    '🔗 Ссылка клиенту': '🔗 Client Bind Link', '⬇️ Скачать последний .tar.gz бэкап': '⬇️ Download Latest .tar.gz Backup',
    '⚠️ Перезагрузка роутера': '⚠️ Reboot Router', 'Результат': 'Output', '📋 Копировать': '📋 Copy',
    '⚙️ Подключение к WrtDesk': '⚙️ Connect to WrtDesk', 'Отмена': 'Cancel', 'Сохранить': 'Save',
    '📜 Журнал действий': '📜 Audit Log', 'Закрыть': 'Close',
    'Выберите действие выше — результат появится здесь.': 'Choose an action above — output will appear here.',
    'Загружаю парк...': 'Loading fleet...', 'Обновляю парк...': 'Refreshing fleet...'
  };
  const I18N_RU = Object.fromEntries(Object.entries(I18N_EN).map(([k, v]) => [v, k]));
  let curLang = localStorage.getItem(KEY_LANG) || ((navigator.language || '').toLowerCase().startsWith('ru') ? 'ru' : 'en');
  function applyLang(lang){
    curLang = lang === 'en' ? 'en' : 'ru';
    localStorage.setItem(KEY_LANG, curLang);
    const map = curLang === 'en' ? I18N_EN : I18N_RU;
    document.getElementById('btn-lang').textContent = curLang === 'en' ? 'RU' : 'EN';
    document.querySelectorAll('.stat-l,.chip,.sec,.btn,h2,#btn-copy,#d-out,#subtitle').forEach(el => {
      const txt = el.textContent.trim();
      if (map[txt]) el.textContent = map[txt];
    });
    const srch = document.getElementById('search');
    srch.placeholder = curLang === 'en' ? '🔍 Search router by name or model...' : '🔍 Поиск роутера по имени или модели...';
    const inp = document.getElementById('inp-token');
    inp.placeholder = curLang === 'en' ? 'Paste bearer token...' : 'Вставьте токен...';
  }
  document.getElementById('btn-lang').onclick = () => {
    applyLang(curLang === 'en' ? 'ru' : 'en');
    showToast(curLang === 'en' ? '🌐 Language: English' : '🌐 Язык: Русский');
  };
  applyLang(curLang);

  loadFleet();
})();
</script>
</body>
</html>
"""
