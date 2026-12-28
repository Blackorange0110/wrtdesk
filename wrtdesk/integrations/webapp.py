"""Built-in self-hosted Web Dashboard & Apple PWA (iOS / iPadOS / macOS / PC) for WrtDesk.

Served at /api/v1/app (zero external dependencies, zero router data without Bearer token).
Modern Ubiquiti UniFi / Linear / Vercel-inspired dark UI: crisp inline SVG icons (zero messy OS emoji),
animated SVG Fleet Health Ring, live temperature & overlay progress bars, Grid/Table view switcher,
interactive spark/heat indicators, Cmd+K search, View Transitions, native <dialog> modals, RU/EN toggle.
"""
from __future__ import annotations

APP_ICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 180 180'>"
    "<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>"
    "<stop offset='0%' stop-color='#09090B'/><stop offset='100%' stop-color='#18181B'/></linearGradient>"
    "<linearGradient id='a' x1='0' y1='0' x2='1' y2='1'>"
    "<stop offset='0%' stop-color='#38BDF8'/><stop offset='100%' stop-color='#10B981'/></linearGradient></defs>"
    "<rect width='180' height='180' rx='40' fill='url(#g)'/>"
    "<rect x='4' y='4' width='172' height='172' rx='36' fill='none' stroke='rgba(255,255,255,0.08)' stroke-width='2'/>"
    "<circle cx='90' cy='116' r='14' fill='url(#a)'/>"
    "<path d='M58 88a45 45 0 0 1 64 0' fill='none' stroke='#38BDF8' stroke-width='11' stroke-linecap='round'/>"
    "<path d='M36 66a76 76 0 0 1 108 0' fill='none' stroke='#10B981' stroke-width='11' stroke-linecap='round'/>"
    "</svg>"
)

MANIFEST_JSON = """{
  "name": "WrtDesk",
  "short_name": "WrtDesk",
  "description": "OpenWrt router fleet management",
  "start_url": "./app",
  "display": "standalone",
  "background_color": "#09090B",
  "theme_color": "#09090B",
  "icons": [
    {
      "src": "./app/icon.svg",
      "sizes": "any",
      "type": "image/svg+xml",
      "purpose": "any maskable"
    }
  ]
}"""

PWA_HTML = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="WrtDesk">
<meta name="theme-color" content="#09090B">
<link rel="manifest" href="./app/manifest.json">
<link rel="apple-touch-icon" href="./app/icon.svg">
<link rel="icon" href="./app/icon.svg" type="image/svg+xml">
<title>WrtDesk — Fleet Control</title>
<style>
:root{
  --bg:#09090B;
  --surface:#111114;
  --surface-2:#18181B;
  --surface-3:#222227;
  --border:rgba(255,255,255,.08);
  --border-hi:rgba(255,255,255,.16);
  --text:#FAFAFA;
  --sub:#A1A1AA;
  --dim:#71717A;
  --green:#10B981;
  --green-soft:rgba(16,185,129,.12);
  --red:#F43F5E;
  --red-soft:rgba(244,63,94,.12);
  --amber:#F59E0B;
  --amber-soft:rgba(245,158,11,.12);
  --blue:#38BDF8;
  --blue-soft:rgba(56,189,248,.12);
  --indigo:#818CF8;
  --radius:14px;
  --font:-apple-system,BlinkMacSystemFont,'Inter','Segoe UI',Roboto,sans-serif;
  --mono:ui-monospace,'JetBrains Mono','Cascadia Code',Consolas,monospace;
}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{
  margin:0;padding:0;min-height:100%;
  background:var(--bg);color:var(--text);
  font-family:var(--font);font-size:14px;
  -webkit-font-smoothing:antialiased;
  font-feature-settings:"cv02","cv03","cv04","cv11";
}
body::before{
  content:"";position:fixed;inset:0;pointer-events:none;z-index:-1;
  background:
    radial-gradient(ellipse 80% 50% at 50% -20%, rgba(56,189,248,.11), transparent 65%),
    radial-gradient(ellipse 60% 40% at 95% 10%, rgba(16,185,129,.07), transparent 60%);
}
.wrap{
  max-width:1200px;margin:0 auto;
  padding:calc(18px + env(safe-area-inset-top)) 20px calc(32px + env(safe-area-inset-bottom));
}
.hidden{display:none!important}
.num{font-variant-numeric:tabular-nums}
.ico{width:16px;height:16px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex-shrink:0}
.ico-sm{width:14px;height:14px}
.ico-lg{width:18px;height:18px}

/* Top Navigation Bar */
.nav{
  display:flex;align-items:center;gap:12px;margin-bottom:20px;
  padding:10px 14px;border-radius:16px;
  background:rgba(17,17,20,.78);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);
  border:1px solid var(--border);
}
.brand{display:flex;align-items:center;gap:11px;min-width:0;flex:1}
.brand-mark{
  width:34px;height:34px;border-radius:10px;overflow:hidden;flex-shrink:0;
  border:1px solid var(--border-hi);box-shadow:0 0 20px rgba(56,189,248,.15);
}
.brand-mark img{width:100%;height:100%;display:block}
.brand-title{display:flex;align-items:center;gap:8px}
.brand-title h1{margin:0;font-size:16px;font-weight:700;letter-spacing:-.02em}
.ver-pill{
  font-size:10px;font-weight:600;font-family:var(--mono);letter-spacing:.03em;
  color:var(--sub);background:var(--surface-2);border:1px solid var(--border);
  padding:2px 6px;border-radius:6px;
}
.live-sub{
  font-size:12px;color:var(--sub);margin-top:2px;
  display:flex;align-items:center;gap:7px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
}
.pulse{width:7px;height:7px;border-radius:50%;background:var(--green);position:relative;flex-shrink:0}
.pulse::after{
  content:"";position:absolute;inset:-4px;border-radius:50%;
  border:1.5px solid var(--green);opacity:.55;animation:ping 2.2s cubic-bezier(0,0,.2,1) infinite;
}
.pulse.warn{background:var(--amber)}.pulse.warn::after{border-color:var(--amber)}
.pulse.err{background:var(--red)}.pulse.err::after{animation:none;opacity:0}
@keyframes ping{75%,100%{transform:scale(2);opacity:0}}

.nav-actions{display:flex;align-items:center;gap:6px}
.ibtn{
  height:34px;min-width:34px;padding:0 10px;border-radius:9px;
  background:var(--surface-2);border:1px solid var(--border);color:var(--sub);
  display:inline-flex;align-items:center;justify-content:center;gap:6px;
  font-size:12px;font-weight:600;cursor:pointer;
  transition:background .15s,border-color .15s,color .15s,transform .1s;
}
.ibtn:hover{background:var(--surface-3);border-color:var(--border-hi);color:var(--text)}
.ibtn:active{transform:scale(.95)}
.ibtn.active{background:var(--blue-soft);border-color:rgba(56,189,248,.35);color:var(--blue)}
.spinning{animation:spin .8s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}

/* Hero Telemetry Overview */
.hero{
  display:grid;grid-template-columns:260px 1fr;gap:12px;margin-bottom:16px;
}
@media(max-width:780px){.hero{grid-template-columns:1fr}}
.health-card{
  background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  padding:16px;display:flex;align-items:center;gap:16px;position:relative;overflow:hidden;
}
.ring-wrap{position:relative;width:68px;height:68px;flex-shrink:0}
.ring-wrap svg{transform:rotate(-90deg);width:68px;height:68px}
.ring-bg{fill:none;stroke:rgba(255,255,255,.07);stroke-width:6}
.ring-fg{fill:none;stroke:var(--green);stroke-width:6;stroke-linecap:round;transition:stroke-dashoffset .7s cubic-bezier(.22,1,.36,1),stroke .3s}
.ring-val{
  position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
  font-size:15px;font-weight:700;font-family:var(--mono);
}
.health-meta .h-lbl{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.07em;color:var(--dim)}
.health-meta .h-title{font-size:15px;font-weight:600;margin:3px 0 4px}
.health-meta .h-sub{font-size:12px;color:var(--sub)}

.kpi-grid{
  display:grid;grid-template-columns:repeat(4,1fr);gap:10px;
}
@media(max-width:600px){.kpi-grid{grid-template-columns:repeat(2,1fr)}}
.kpi{
  background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  padding:14px 16px;display:flex;flex-direction:column;justify-content:space-between;
  transition:border-color .18s,background .18s;
}
.kpi:hover{border-color:var(--border-hi);background:var(--surface-2)}
.kpi-top{display:flex;align-items:center;justify-content:space-between;color:var(--dim);font-size:12px;font-weight:500}
.kpi-val{font-size:28px;font-weight:700;letter-spacing:-.03em;margin-top:8px;line-height:1;font-family:var(--mono)}
.kpi-bar{height:3px;border-radius:2px;background:rgba(255,255,255,.06);margin-top:12px;overflow:hidden}
.kpi-bar > i{display:block;height:100%;border-radius:2px;transition:width .6s cubic-bezier(.22,1,.36,1)}

/* Toolbar */
.toolbar{
  display:flex;gap:10px;align-items:center;margin-bottom:16px;flex-wrap:wrap;
}
.search-box{
  flex:1;min-width:220px;position:relative;display:flex;align-items:center;
}
.search-box .ico{position:absolute;left:12px;color:var(--dim);pointer-events:none}
.search{
  width:100%;background:var(--surface);border:1px solid var(--border);border-radius:10px;
  padding:9px 52px 9px 36px;color:var(--text);font-size:13px;outline:none;
  transition:border-color .15s,box-shadow .15s;
}
.search::placeholder{color:var(--dim)}
.search:focus{border-color:rgba(56,189,248,.5);box-shadow:0 0 0 3px rgba(56,189,248,.12)}
.kbd{
  position:absolute;right:10px;font-size:10px;font-family:var(--mono);color:var(--dim);
  background:var(--surface-2);border:1px solid var(--border);padding:2px 6px;border-radius:5px;
  pointer-events:none;
}
.seg{
  display:inline-flex;padding:3px;border-radius:10px;
  background:var(--surface);border:1px solid var(--border);gap:2px;
}
.chip{
  padding:6px 12px;border-radius:7px;font-size:12px;font-weight:600;color:var(--sub);
  cursor:pointer;display:inline-flex;align-items:center;gap:6px;user-select:none;
  transition:background .15s,color .15s;
}
.chip:hover{color:var(--text)}
.chip.active{background:var(--surface-3);color:var(--text);box-shadow:0 1px 2px rgba(0,0,0,.4)}
.dot-sm{width:6px;height:6px;border-radius:50%}

/* Fleet Grid */
.fleet-grid{
  display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;
}
@media(max-width:960px){.fleet-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:600px){.fleet-grid{grid-template-columns:1fr}}

.card{
  background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  padding:15px 16px;cursor:pointer;position:relative;overflow:hidden;
  transition:transform .18s cubic-bezier(.22,1,.36,1),border-color .18s,background .18s,box-shadow .18s;
  animation:fadeUp .28s ease both;
}
.card::before{
  content:"";position:absolute;top:0;left:0;right:0;height:2px;
  background:var(--accent, var(--green));opacity:.75;
}
.card:hover{
  transform:translateY(-2px);border-color:var(--border-hi);background:var(--surface-2);
  box-shadow:0 12px 32px -12px rgba(0,0,0,.65);
}
.card:active{transform:scale(.99)}
@keyframes fadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}

.c-top{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}
.c-head-l{display:flex;align-items:center;gap:11px;min-width:0;flex:1}
.r-ava{
  width:44px;height:44px;border-radius:11px;flex-shrink:0;
  background:radial-gradient(circle at 30% 20%, rgba(255,255,255,.07), rgba(9,9,11,.9));
  border:1px solid var(--border);display:grid;place-items:center;overflow:hidden;
  transition:border-color .18s,transform .18s;
}
.card:hover .r-ava{border-color:var(--border-hi);transform:scale(1.04)}
.r-ava svg{width:36px;height:36px;display:block}
.r-ava-sm{width:32px;height:32px;border-radius:8px}
.r-ava-sm svg{width:26px;height:26px}
.r-ava-lg{width:54px;height:54px;border-radius:14px}
.r-ava-lg svg{width:44px;height:44px}
.c-name{font-size:15px;font-weight:650;letter-spacing:-.015em;display:flex;align-items:center;gap:8px;min-width:0}
.c-name span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.c-status{
  font-size:11px;font-weight:600;padding:3px 8px;border-radius:999px;
  display:inline-flex;align-items:center;gap:5px;white-space:nowrap;flex-shrink:0;
}
.c-status.ok{background:var(--green-soft);color:var(--green)}
.c-status.warn{background:var(--amber-soft);color:var(--amber)}
.c-status.off{background:var(--red-soft);color:var(--red)}
.c-status.mesh{background:rgba(161,161,170,.12);color:var(--sub)}

.c-model{font-size:11.5px;color:var(--dim);margin:2px 0 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.c-gap{height:12px}

/* Mini telemetry meters inside card */
.meters{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:12px}
.meter-head{display:flex;justify-content:space-between;font-size:11px;color:var(--dim);margin-bottom:4px}
.meter-head b{color:var(--sub);font-family:var(--mono);font-weight:600}
.bar{height:4px;border-radius:999px;background:rgba(255,255,255,.07);overflow:hidden}
.bar > i{display:block;height:100%;border-radius:999px;transition:width .5s ease}

.c-foot{
  display:flex;align-items:center;justify-content:space-between;gap:8px;
  padding-top:10px;border-top:1px solid rgba(255,255,255,.05);
  font-size:11.5px;color:var(--sub);
}
.c-foot-item{display:inline-flex;align-items:center;gap:5px}

/* Table View */
.tbl-wrap{
  background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  overflow-x:auto;
}
table.fleet-tbl{width:100%;border-collapse:collapse;font-size:13px}
.fleet-tbl th{
  text-align:left;padding:11px 14px;font-size:11px;font-weight:600;
  text-transform:uppercase;letter-spacing:.06em;color:var(--dim);
  border-bottom:1px solid var(--border);background:rgba(255,255,255,.02);
}
.fleet-tbl td{padding:11px 14px;border-bottom:1px solid rgba(255,255,255,.04);vertical-align:middle}
.fleet-tbl tr:last-child td{border-bottom:none}
.fleet-tbl tbody tr{cursor:pointer;transition:background .12s}
.fleet-tbl tbody tr:hover{background:var(--surface-2)}

/* Skeleton */
.skel{
  height:148px;border-radius:var(--radius);border:1px solid var(--border);
  background:linear-gradient(90deg,var(--surface) 25%,var(--surface-2) 50%,var(--surface) 75%);
  background-size:200% 100%;animation:shimmer 1.4s infinite linear;
}
@keyframes shimmer{to{background-position:-200% 0}}

/* Detail View */
.detail-wrap{max-width:860px;margin:0 auto}
.d-hero{
  background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  padding:18px 20px;margin-bottom:16px;
  display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;
}
.d-hero-left{display:flex;align-items:center;gap:14px;min-width:0}
.d-hero h2{margin:0;font-size:20px;font-weight:700;letter-spacing:-.02em}
.d-hero .d-sub{font-size:12.5px;color:var(--sub);margin-top:3px}
.d-pills{display:flex;gap:8px;flex-wrap:wrap}
.pill{
  font-size:12px;font-family:var(--mono);color:var(--sub);
  background:var(--surface-2);border:1px solid var(--border);
  padding:5px 10px;border-radius:8px;display:inline-flex;align-items:center;gap:6px;
}

.panel-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:14px}
@media(max-width:720px){.panel-grid{grid-template-columns:1fr}}
.panel{
  background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  padding:16px;
}
.sec{
  font-size:11px;font-weight:650;color:var(--dim);text-transform:uppercase;
  letter-spacing:.08em;margin:0 0 12px;display:flex;align-items:center;gap:7px;
}
.btn-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.btn{
  background:var(--surface-2);color:var(--text);border:1px solid var(--border);
  border-radius:10px;padding:10px 12px;font-size:13px;font-weight:600;cursor:pointer;
  display:inline-flex;align-items:center;justify-content:center;gap:7px;width:100%;
  transition:background .15s,border-color .15s,transform .1s;
}
.btn:hover{background:var(--surface-3);border-color:var(--border-hi)}
.btn:active{transform:scale(.97)}
.btn-primary{background:var(--green-soft);color:var(--green);border-color:rgba(16,185,129,.32)}
.btn-primary:hover{background:rgba(16,185,129,.2);border-color:rgba(16,185,129,.5)}
.btn-blue{background:var(--blue-soft);color:var(--blue);border-color:rgba(56,189,248,.3)}
.btn-blue:hover{background:rgba(56,189,248,.2);border-color:rgba(56,189,248,.5)}
.btn-red{background:var(--red-soft);color:var(--red);border-color:rgba(244,63,94,.3)}
.btn-red:hover{background:rgba(244,63,94,.2);border-color:rgba(244,63,94,.5)}
.span2{grid-column:span 2}

.console{
  background:#050507;border:1px solid var(--border);border-radius:var(--radius);
  overflow:hidden;
}
.console-head{
  display:flex;align-items:center;justify-content:space-between;
  padding:9px 14px;background:var(--surface);border-bottom:1px solid var(--border);
}
.dots{display:flex;gap:6px}
.dots i{width:9px;height:9px;border-radius:50%;display:block;background:var(--surface-3)}
.out{
  padding:14px 16px;font-family:var(--mono);font-size:12.5px;line-height:1.55;
  white-space:pre-wrap;word-break:break-word;min-height:96px;max-height:420px;overflow:auto;
  color:#E4E4E7;
}

.empty{
  grid-column:1/-1;background:var(--surface);border:1px solid var(--border);
  border-radius:var(--radius);padding:40px 20px;text-align:center;
}
.ios-tip{
  background:var(--blue-soft);border:1px solid rgba(56,189,248,.25);border-radius:12px;
  padding:10px 14px;margin-bottom:14px;font-size:12.5px;color:#BAE6FD;
  display:flex;align-items:center;justify-content:space-between;gap:10px;
}

/* Native <dialog> */
dialog{
  padding:0;border:1px solid var(--border-hi);border-radius:16px;
  background:var(--surface);color:var(--text);width:min(92vw,440px);
  box-shadow:0 24px 64px rgba(0,0,0,.75);
  transition:opacity .18s ease,transform .18s ease;
}
dialog::backdrop{background:rgba(0,0,0,.72);backdrop-filter:blur(6px)}
@starting-style{dialog[open]{opacity:0;transform:scale(.96) translateY(6px)}}
.dlg-inner{padding:20px}
.dlg-inner h2{margin:0 0 8px;font-size:16px;font-weight:700}
.dlg-inner p{margin:0 0 14px;font-size:13px;color:var(--sub);line-height:1.5}

.toast{
  position:fixed;left:50%;bottom:calc(22px + env(safe-area-inset-bottom));
  transform:translate(-50%,16px);opacity:0;pointer-events:none;z-index:200;
  background:var(--surface-2);color:var(--text);border:1px solid var(--border-hi);
  padding:9px 16px;border-radius:999px;font-size:12.5px;font-weight:600;
  box-shadow:0 12px 32px rgba(0,0,0,.6);transition:opacity .2s,transform .2s;
}
.toast.show{opacity:1;transform:translate(-50%,0)}
@media(prefers-reduced-motion:reduce){
  *,*::before,*::after{animation-duration:.001ms!important;transition-duration:.001ms!important}
}
</style>
</head>
<body>
<div class="wrap">
  <!-- Main Fleet View -->
  <div id="view-fleet">
    <header class="nav">
      <div class="brand">
        <div class="brand-mark"><img src="./app/icon.svg" alt="WrtDesk"></div>
        <div style="min-width:0">
          <div class="brand-title"><h1>WrtDesk</h1><span class="ver-pill">v1.3</span></div>
          <div class="live-sub"><span class="pulse warn" id="live-dot"></span><span id="subtitle">Загружаю парк...</span></div>
        </div>
      </div>
      <div class="nav-actions">
        <button class="ibtn" id="btn-view-grid" title="Сетка"><svg class="ico" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg></button>
        <button class="ibtn" id="btn-view-tbl" title="Таблица"><svg class="ico" viewBox="0 0 24 24"><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/></svg></button>
        <button class="ibtn" id="btn-lang" title="RU / EN">EN</button>
        <button class="ibtn" id="btn-audit" title="Журнал"><svg class="ico" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg></button>
        <button class="ibtn" id="btn-refresh" title="Обновить"><svg class="ico" id="ico-refresh" viewBox="0 0 24 24"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg></button>
        <button class="ibtn" id="btn-settings" title="Настройки"><svg class="ico" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg></button>
      </div>
    </header>

    <div id="ios-tip" class="ios-tip hidden">
      <span>iPhone / iPad: Share → <b>Add to Home Screen</b></span>
      <button class="ibtn" style="height:26px;min-width:26px;padding:0" id="btn-tip-close">✕</button>
    </div>

    <!-- Hero Health Ring + KPIs -->
    <section class="hero">
      <div class="health-card">
        <div class="ring-wrap">
          <svg viewBox="0 0 72 72">
            <circle class="ring-bg" cx="36" cy="36" r="30"/>
            <circle class="ring-fg" id="health-ring" cx="36" cy="36" r="30" stroke-dasharray="188.5" stroke-dashoffset="188.5"/>
          </svg>
          <div class="ring-val num" id="health-pct">—</div>
        </div>
        <div class="health-meta">
          <div class="h-lbl" data-i18n="health_lbl">Здоровье парка</div>
          <div class="h-title" id="health-title">—</div>
          <div class="h-sub num" id="health-sub">—</div>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi">
          <div class="kpi-top"><span data-i18n="st_on">Онлайн</span><span class="dot-sm" style="background:var(--green)"></span></div>
          <div class="kpi-val num" style="color:var(--green)" id="st-on">0</div>
          <div class="kpi-bar"><i id="bar-on" style="width:0%;background:var(--green)"></i></div>
        </div>
        <div class="kpi">
          <div class="kpi-top"><span data-i18n="st_off">Оффлайн</span><span class="dot-sm" style="background:var(--red)"></span></div>
          <div class="kpi-val num" style="color:var(--red)" id="st-off">0</div>
          <div class="kpi-bar"><i id="bar-off" style="width:0%;background:var(--red)"></i></div>
        </div>
        <div class="kpi">
          <div class="kpi-top"><span data-i18n="st_prob">Внимание</span><span class="dot-sm" style="background:var(--amber)"></span></div>
          <div class="kpi-val num" style="color:var(--amber)" id="st-prob">0</div>
          <div class="kpi-bar"><i id="bar-prob" style="width:0%;background:var(--amber)"></i></div>
        </div>
        <div class="kpi">
          <div class="kpi-top"><span data-i18n="st_own">Клиенты</span><span class="dot-sm" style="background:var(--blue)"></span></div>
          <div class="kpi-val num" style="color:var(--blue)" id="st-own">0</div>
          <div class="kpi-bar"><i id="bar-own" style="width:100%;background:var(--blue);opacity:.55"></i></div>
        </div>
      </div>
    </section>

    <div class="toolbar">
      <div class="search-box">
        <svg class="ico" viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
        <input class="search" id="search" name="router_filter" type="search" autocomplete="off" autocorrect="off" spellcheck="false" placeholder="Поиск роутера по имени или модели...">
        <span class="kbd">/</span>
      </div>
      <div class="seg">
        <div class="chip active" data-f="all" data-i18n="f_all">Все</div>
        <div class="chip" data-f="on"><span class="dot-sm" style="background:var(--green)"></span><span data-i18n="f_on">Онлайн</span></div>
        <div class="chip" data-f="off"><span class="dot-sm" style="background:var(--red)"></span><span data-i18n="f_off">Офф</span></div>
        <div class="chip" data-f="prob"><span class="dot-sm" style="background:var(--amber)"></span><span data-i18n="f_prob">Сбои</span></div>
      </div>
    </div>

    <div class="fleet-grid" id="fleet-list">
      <div class="skel"></div><div class="skel"></div><div class="skel"></div>
      <div class="skel"></div><div class="skel"></div><div class="skel"></div>
    </div>
    <div class="tbl-wrap hidden" id="fleet-tbl-wrap"></div>
  </div>

  <!-- Router Detail View -->
  <div id="view-detail" class="detail-wrap hidden">
    <div class="d-hero">
      <div class="d-hero-left">
        <button class="ibtn" id="btn-back" title="Назад"><svg class="ico" viewBox="0 0 24 24"><line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/></svg></button>
        <div class="r-ava r-ava-lg" id="d-ava"></div>
        <div>
          <h2 id="d-name">Router</h2>
          <div class="d-sub" id="d-sub">OpenWrt</div>
        </div>
      </div>
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
        <div id="d-badges" class="d-pills"></div>
        <button class="ibtn" id="btn-d-refresh" title="Обновить карточку"><svg class="ico" id="ico-d-ref" viewBox="0 0 24 24"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg></button>
      </div>
    </div>

    <div class="panel-grid">
      <div class="panel">
        <div class="sec"><svg class="ico ico-sm" viewBox="0 0 24 24"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg><span data-i18n="s_quick">Быстрая помощь</span></div>
        <div class="btn-grid">
          <button class="btn btn-primary span2" data-act="auto_repair" data-lbl="Автопочинка"><svg class="ico" viewBox="0 0 24 24"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg><span data-i18n="b_fix">Починить в 1 клик</span></button>
          <button class="btn btn-blue" data-act="diag" data-lbl="Проверка интернета"><svg class="ico" viewBox="0 0 24 24"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg><span data-i18n="b_diag">Интернет</span></button>
          <button class="btn" data-act="wifi_info" data-lbl="Сети Wi-Fi"><svg class="ico" viewBox="0 0 24 24"><path d="M5 12.55a11 11 0 0 1 14.08 0"/><path d="M1.42 9a16 16 0 0 1 21.16 0"/><path d="M8.53 16.11a6 6 0 0 1 6.95 0"/><line x1="12" y1="20" x2="12.01" y2="20"/></svg><span data-i18n="b_wifi">Сети Wi-Fi</span></button>
        </div>
      </div>

      <div class="panel">
        <div class="sec"><svg class="ico ico-sm" viewBox="0 0 24 24"><rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg><span data-i18n="s_remote">Удалённый доступ</span></div>
        <div class="btn-grid">
          <button class="btn btn-blue" id="btn-luci"><svg class="ico" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg><span data-i18n="b_luci">Админка LuCI</span></button>
          <button class="btn btn-blue" id="btn-ssh"><svg class="ico" viewBox="0 0 24 24"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg><span>Web SSH</span></button>
          <button class="btn span2" id="btn-ssh-cmd"><svg class="ico" viewBox="0 0 24 24"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg><span data-i18n="b_ssh_cmd">Скопировать SSH / LuCI команду</span></button>
        </div>
      </div>

      <div class="panel">
        <div class="sec"><svg class="ico ico-sm" viewBox="0 0 24 24"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/></svg><span data-i18n="s_srv">Службы и маршрутизация</span></div>
        <div class="btn-grid">
          <button class="btn" data-act="routing_restart" data-lbl="Перезапуск VPN"><span data-i18n="b_vpn">Перезапуск VPN</span></button>
          <button class="btn" data-act="dns_restart" data-lbl="Перезапуск DNS"><span data-i18n="b_dns">Перезапуск DNS</span></button>
          <button class="btn" data-act="proxy_nodes" data-lbl="Прокси-узлы"><span data-i18n="b_nodes">Прокси-узлы</span></button>
          <button class="btn" data-act="list_update" data-lbl="Обновление списков"><span data-i18n="b_lists">Обновить списки</span></button>
          <button class="btn" id="btn-route"><span data-i18n="b_route">Маршрут домена</span></button>
          <button class="btn" data-act="global_check" data-lbl="Global Check"><span>Global Check</span></button>
          <button class="btn" data-act="split5g" data-lbl="Разделить 5G"><span data-i18n="b_5g">Разделить 5G</span></button>
          <button class="btn" data-act="logs" data-lbl="Логи и RAM"><span data-i18n="b_logs">Логи и RAM</span></button>
        </div>
      </div>

      <div class="panel">
        <div class="sec"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg><span data-i18n="s_dev">Клиент и устройство</span></div>
        <div class="btn-grid">
          <button class="btn" id="btn-backup"><span data-i18n="b_bkp">Бэкап OpenWrt</span></button>
          <button class="btn btn-blue" id="btn-bind"><span data-i18n="b_bind">Ссылка клиенту</span></button>
          <button class="btn btn-blue span2 hidden" id="btn-dl-backup"><span data-i18n="b_dl">Скачать последний .tar.gz бэкап</span></button>
          <button class="btn btn-red span2" id="btn-reboot"><span data-i18n="b_reb">Перезагрузка роутера</span></button>
        </div>
      </div>
    </div>

    <div class="console">
      <div class="console-head">
        <div style="display:flex;align-items:center;gap:10px">
          <div class="dots"><i></i><i></i><i></i></div>
          <span class="sec" style="margin:0" data-i18n="s_out">Вывод консоли</span>
        </div>
        <button class="ibtn" style="height:26px;padding:0 9px;font-size:11px" id="btn-copy"><span data-i18n="b_copy">Копировать</span></button>
      </div>
      <div class="out" id="d-out">Выберите действие выше — результат появится здесь.</div>
    </div>
  </div>
</div>

<dialog id="dlg-auth">
  <div class="dlg-inner">
    <h2 data-i18n="d_auth_t">Подключение к WrtDesk</h2>
    <p data-i18n="d_auth_p">Введите токен (WRTDESK_INTEGRATION_TOKEN) или откройте ссылку из команды /mobile в личном чате с ботом.</p>
    <input class="search" style="padding-left:12px" id="inp-token" name="wrtdesk_bearer_token" type="password" autocomplete="new-password" placeholder="Вставьте токен...">
    <div class="btn-grid" style="margin-top:14px">
      <button class="btn" id="btn-auth-cancel" data-i18n="b_cancel">Отмена</button>
      <button class="btn btn-blue" id="btn-auth-save" data-i18n="b_save">Сохранить</button>
    </div>
  </div>
</dialog>

<dialog id="dlg-audit" style="width:min(94vw,600px)">
  <div class="dlg-inner">
    <h2 data-i18n="d_aud_t">Журнал действий</h2>
    <div class="console" style="margin-top:10px"><div class="out" id="audit-body" style="max-height:58vh">Загружаю...</div></div>
    <button class="btn btn-blue" style="margin-top:12px" id="btn-audit-close" data-i18n="b_close">Закрыть</button>
  </div>
</dialog>

<div class="toast" id="toast"></div>

<script>
(function(){
  const KEY_TOK = 'wrtdesk_api_token';
  const KEY_LANG = 'wrtdesk_lang';
  const KEY_VIEW = 'wrtdesk_view_mode';
  const apiBase = location.pathname.replace(/\/app\/?$/, '');
  let allRouters = [];
  let curFilter = 'all';
  let curRouter = null;
  let sshJumpHost = 'root@YOUR_SERVER';
  let viewMode = localStorage.getItem(KEY_VIEW) || 'grid';
  let curLang = localStorage.getItem(KEY_LANG) || ((navigator.language||'').toLowerCase().startsWith('ru') ? 'ru' : 'en');
  let toastTimer = null;

  const DICT = {
    ru: {
      health_lbl:'Здоровье парка', st_on:'Онлайн', st_off:'Оффлайн', st_prob:'Внимание', st_own:'Клиенты',
      f_all:'Все', f_on:'Онлайн', f_off:'Офф', f_prob:'Сбои',
      s_quick:'Быстрая помощь', b_fix:'Починить в 1 клик', b_diag:'Интернет', b_wifi:'Сети Wi-Fi',
      s_remote:'Удалённый доступ', b_luci:'Админка LuCI', b_ssh_cmd:'Скопировать SSH / LuCI команду',
      s_srv:'Службы и маршрутизация', b_vpn:'Перезапуск VPN', b_dns:'Перезапуск DNS', b_nodes:'Прокси-узлы',
      b_lists:'Обновить списки', b_route:'Маршрут домена', b_5g:'Разделить 5G', b_logs:'Логи и RAM',
      s_dev:'Клиент и устройство', b_bkp:'Бэкап OpenWrt', b_bind:'Ссылка клиенту', b_dl:'Скачать последний .tar.gz бэкап',
      b_reb:'Перезагрузка роутера', s_out:'Вывод консоли', b_copy:'Копировать',
      d_auth_t:'Подключение к WrtDesk', d_auth_p:'Введите токен (WRTDESK_INTEGRATION_TOKEN) или откройте ссылку из команды /mobile в личном чате с ботом.',
      b_cancel:'Отмена', b_save:'Сохранить', d_aud_t:'Журнал действий', b_close:'Закрыть',
      srch:'Поиск роутера по имени или модели...', tok_ph:'Вставьте токен...',
      out_def:'Выберите действие выше — результат появится здесь.',
      h_all_ok:'Все системы в норме', h_issues:'Есть замечания', h_avg:'Ср. темп.',
      m_temp:'Темп.', m_ov:'Память', th_router:'Роутер', th_status:'Статус', th_up:'Аптайм', th_temp:'Темп.', th_ov:'Overlay', th_cli:'Клиенты'
    },
    en: {
      health_lbl:'Fleet Health', st_on:'Online', st_off:'Offline', st_prob:'Attention', st_own:'Clients',
      f_all:'All', f_on:'Online', f_off:'Off', f_prob:'Issues',
      s_quick:'Quick Help', b_fix:'1-Click Fix', b_diag:'Internet', b_wifi:'Wi-Fi Networks',
      s_remote:'Remote Access', b_luci:'LuCI Admin', b_ssh_cmd:'Copy PC SSH / LuCI Command',
      s_srv:'Services & Routing', b_vpn:'Restart VPN', b_dns:'Restart DNS', b_nodes:'Proxy Nodes',
      b_lists:'Update Lists', b_route:'Domain Route', b_5g:'Split 5G', b_logs:'Logs & RAM',
      s_dev:'Client & Device', b_bkp:'OpenWrt Backup', b_bind:'Client Bind Link', b_dl:'Download Latest .tar.gz Backup',
      b_reb:'Reboot Router', s_out:'Console Output', b_copy:'Copy',
      d_auth_t:'Connect to WrtDesk', d_auth_p:'Enter WRTDESK_INTEGRATION_TOKEN or open the 1-tap link from /mobile in your private bot chat.',
      b_cancel:'Cancel', b_save:'Save', d_aud_t:'Audit Log', b_close:'Close',
      srch:'Search router by name or model...', tok_ph:'Paste bearer token...',
      out_def:'Choose an action above — output will appear here.',
      h_all_ok:'All systems nominal', h_issues:'Attention needed', h_avg:'Avg temp',
      m_temp:'Temp', m_ov:'Overlay', th_router:'Router', th_status:'Status', th_up:'Uptime', th_temp:'Temp', th_ov:'Overlay', th_cli:'Clients'
    }
  };
  const T = k => (DICT[curLang] && DICT[curLang][k]) || DICT.ru[k] || k;

  function applyLang(lang){
    curLang = lang === 'en' ? 'en' : 'ru';
    localStorage.setItem(KEY_LANG, curLang);
    document.getElementById('btn-lang').textContent = curLang === 'en' ? 'RU' : 'EN';
    document.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = T(el.dataset.i18n); });
    document.getElementById('search').placeholder = T('srch');
    document.getElementById('inp-token').placeholder = T('tok_ph');
    if (allRouters.length) renderFleet();
  }

  function applyView(mode){
    viewMode = mode === 'tbl' ? 'tbl' : 'grid';
    localStorage.setItem(KEY_VIEW, viewMode);
    document.getElementById('btn-view-grid').classList.toggle('active', viewMode === 'grid');
    document.getElementById('btn-view-tbl').classList.toggle('active', viewMode === 'tbl');
    document.getElementById('fleet-list').classList.toggle('hidden', viewMode !== 'grid');
    document.getElementById('fleet-tbl-wrap').classList.toggle('hidden', viewMode !== 'tbl');
    if (allRouters.length) renderFleet();
  }

  function showToast(msg){
    const t = document.getElementById('toast');
    t.textContent = msg; t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
  }
  function withTransition(fn){ document.startViewTransition ? document.startViewTransition(fn) : fn(); }
  function bindDlg(dlg){
    dlg.addEventListener('click', e => {
      const r = dlg.getBoundingClientRect();
      if (e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom) dlg.close();
    });
  }
  const dlgAuth = document.getElementById('dlg-auth');
  const dlgAudit = document.getElementById('dlg-audit');
  bindDlg(dlgAuth); bindDlg(dlgAudit);

  if (location.hash && location.hash.includes('token=')) {
    const p = new URLSearchParams(location.hash.slice(1));
    const t = (p.get('token') || '').trim();
    if (t) { localStorage.setItem(KEY_TOK, t); history.replaceState(null, '', location.pathname); showToast('Connected'); }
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
    if (curLang === 'en') return d ? `${d}d ${h}h` : (h ? `${h}h ${m}m` : `${m}m`);
    return d ? `${d} дн. ${h} ч.` : (h ? `${h} ч. ${m} мин.` : `${m} мин.`);
  }
  function fmtAge(s){
    if(s<60) return `${s}s`;
    if(s<3600) return `${Math.floor(s/60)}m`;
    return `${Math.floor(s/3600)}h`;
  }
  function parseTemp(t){
    const m = String(t||'').match(/(\d+(?:\.\d+)?)/);
    return m ? parseFloat(m[1]) : null;
  }
  function tempColor(c){
    if (c == null) return 'var(--dim)';
    if (c >= 75) return 'var(--red)';
    if (c >= 65) return 'var(--amber)';
    return 'var(--green)';
  }
  function ovColor(p){
    if (p == null) return 'var(--dim)';
    if (p >= 85) return 'var(--red)';
    if (p >= 70) return 'var(--amber)';
    return 'var(--blue)';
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
    const dur = 280, t0 = performance.now();
    function step(t){
      const k = Math.min(1, (t - t0) / dur);
      el.textContent = Math.round(start + (target - start) * k);
      if (k < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  function updateHealthRing(summary, routers){
    const total = summary.total || 0;
    const healthy = Math.max(0, (summary.online || 0) - (summary.problems || 0));
    const pct = total ? Math.round((healthy / total) * 100) : 0;
    const circ = 188.5;
    const ring = document.getElementById('health-ring');
    ring.style.strokeDashoffset = String(circ * (1 - pct / 100));
    ring.style.stroke = pct === 100 ? 'var(--green)' : (pct >= 80 ? 'var(--amber)' : 'var(--red)');
    document.getElementById('health-pct').textContent = pct + '%';
    document.getElementById('health-title').textContent = (summary.problems || summary.offline) ? T('h_issues') : T('h_all_ok');

    const temps = routers.map(r => parseTemp(r.temp)).filter(x => x !== null);
    const avgT = temps.length ? (temps.reduce((a,b)=>a+b,0)/temps.length).toFixed(0) + '°C' : '—';
    document.getElementById('health-sub').textContent = `${healthy}/${total} · ${T('h_avg')} ${avgT}`;

    const t = Math.max(1, total);
    document.getElementById('bar-on').style.width = ((summary.online||0)/t*100) + '%';
    document.getElementById('bar-off').style.width = ((summary.offline||0)/t*100) + '%';
    document.getElementById('bar-prob').style.width = ((summary.problems||0)/t*100) + '%';
  }

  async function loadFleet(){
    const sub = document.getElementById('subtitle');
    const dot = document.getElementById('live-dot');
    const icoRef = document.getElementById('ico-refresh');
    icoRef.classList.add('spinning');
    dot.className = 'pulse warn';
    sub.textContent = curLang === 'en' ? 'Syncing fleet...' : 'Синхронизация...';

    if (!getTok()) {
      icoRef.classList.remove('spinning');
      dot.className = 'pulse err';
      sub.textContent = curLang === 'en' ? 'Token required' : 'Требуется токен';
      document.getElementById('fleet-list').innerHTML =
        `<div class="empty"><div style="font-weight:700;font-size:16px;margin-bottom:6px">${T('d_auth_t')}</div>` +
        `<div style="font-size:13px;color:var(--sub);margin-bottom:16px">${T('d_auth_p')}</div>` +
        `<button class="btn btn-blue" style="max-width:220px;margin:0 auto" id="btn-need-auth">${T('b_save')}</button></div>`;
      document.getElementById('btn-need-auth').onclick = () => dlgAuth.showModal();
      return;
    }
    try {
      const d = await api('GET', '/fleet', null, 15000);
      if (d.ssh_jump_host) sshJumpHost = d.ssh_jump_host;
      const s = d.summary || {};
      animateNum(document.getElementById('st-on'), s.online ?? 0);
      animateNum(document.getElementById('st-off'), s.offline ?? 0);
      animateNum(document.getElementById('st-prob'), s.problems ?? 0);
      animateNum(document.getElementById('st-own'), s.owners ?? 0);
      const hhmm = new Date().toTimeString().slice(0,5);
      dot.className = (s.problems || s.offline) ? 'pulse warn' : 'pulse';
      sub.textContent = `${d.brand || 'WrtDesk'} · ${hhmm}`;
      allRouters = d.routers || [];
      updateHealthRing(s, allRouters);
      renderFleet();
    } catch(e) {
      dot.className = 'pulse err';
      sub.textContent = e.message;
      document.getElementById('fleet-list').innerHTML =
        `<div class="empty"><div style="font-weight:700;font-size:15px;margin-bottom:6px">${esc(e.message)}</div>` +
        `<div class="btn-grid" style="max-width:300px;margin:14px auto 0"><button class="btn btn-primary" onclick="location.reload()">Retry</button>` +
        `<button class="btn" id="btn-err-set">Settings</button></div></div>`;
      const b = document.getElementById('btn-err-set');
      if (b) b.onclick = () => dlgAuth.showModal();
    } finally {
      icoRef.classList.remove('spinning');
    }
  }

  function routerAvatarSvg(model, id, ledColor){
    const m = (String(model||'') + ' ' + String(id||'')).toLowerCase();
    const led = ledColor || '#10B981';
    // 1. Cudy TR3000 — compact pocket travel router with 2 foldable antennas
    if (m.includes('tr3000')) {
      return `<svg viewBox="0 0 48 48" fill="none">
        <rect x="8" y="8" width="4" height="22" rx="2" fill="#52525B" stroke="#71717A" stroke-width="1"/>
        <rect x="36" y="8" width="4" height="22" rx="2" fill="#52525B" stroke="#71717A" stroke-width="1"/>
        <rect x="11" y="20" width="26" height="19" rx="5" fill="#27272A" stroke="#52525B" stroke-width="1.4"/>
        <rect x="14" y="23" width="20" height="5" rx="2" fill="#18181B"/>
        <circle cx="18" cy="33" r="2" fill="${led}"/><circle cx="24" cy="33" r="1.5" fill="#38BDF8" opacity=".8"/>
        <rect x="29" y="32" width="5" height="2" rx="1" fill="#52525B"/>
      </svg>`;
    }
    // 2. Xiaomi Redmi AX6S / RB03 — sleek matte black body with 6 tall antennas
    if (m.includes('ax6s') || m.includes('rb03') || m.includes('ax3200')) {
      return `<svg viewBox="0 0 48 48" fill="none">
        <path d="M8 28L6 9M14 27L13 7M21 26V6M27 26V6M34 27L35 7M40 28L42 9" stroke="#71717A" stroke-width="2.1" stroke-linecap="round"/>
        <path d="M6 30L10 25H38L42 30V36C42 37.7 40.7 39 39 39H9C7.3 39 6 37.7 6 36V30Z" fill="#1F1F23" stroke="#52525B" stroke-width="1.3"/>
        <path d="M10 31H38" stroke="#3F3F46" stroke-width="1"/>
        <circle cx="19" cy="35" r="1.8" fill="${led}"/><circle cx="29" cy="35" r="1.5" fill="#38BDF8" opacity=".75"/>
      </svg>`;
    }
    // 3. Xiaomi Mi Router AX3000T — crisp white minimalist body with 4 flat antennas
    if (m.includes('ax3000t') || m.includes('ax3000')) {
      return `<svg viewBox="0 0 48 48" fill="none">
        <rect x="8" y="8" width="3.2" height="20" rx="1.6" fill="#D4D4D8"/>
        <rect x="17" y="7" width="3.2" height="20" rx="1.6" fill="#E4E4E7"/>
        <rect x="27.8" y="7" width="3.2" height="20" rx="1.6" fill="#E4E4E7"/>
        <rect x="36.8" y="8" width="3.2" height="20" rx="1.6" fill="#D4D4D8"/>
        <rect x="6" y="27" width="36" height="11" rx="3.5" fill="#E4E4E7" stroke="#A1A1AA" stroke-width="1.2"/>
        <rect x="10" y="31.5" width="16" height="2" rx="1" fill="#A1A1AA" opacity=".6"/>
        <circle cx="35" cy="32.5" r="2" fill="${led}"/>
      </svg>`;
    }
    // 4. Netcore N60 Pro — dark graphite aggressive Wi-Fi 6 chassis with 5 antennas
    if (m.includes('n60') || m.includes('netcore')) {
      return `<svg viewBox="0 0 48 48" fill="none">
        <path d="M7 29L4 10M15 27L13 8M24 26V6M33 27L35 8M41 29L44 10" stroke="#A1A1AA" stroke-width="2.2" stroke-linecap="round"/>
        <polygon points="5,31 11,24 37,24 43,31 40,39 8,39" fill="#18181B" stroke="#6366F1" stroke-width="1.3"/>
        <path d="M13 30H35" stroke="#3F3F46" stroke-width="1.5" stroke-dasharray="3 2"/>
        <circle cx="24" cy="35" r="2" fill="${led}"/>
      </svg>`;
    }
    // 5. SNR-CPE-AX2 — light silver/white enterprise 4-antenna router
    if (m.includes('snr')) {
      return `<svg viewBox="0 0 48 48" fill="none">
        <path d="M9 28V9M18 27V7M30 27V7M39 28V9" stroke="#CBD5E1" stroke-width="2.2" stroke-linecap="round"/>
        <rect x="6" y="27" width="36" height="12" rx="3" fill="#CBD5E1" stroke="#94A3B8" stroke-width="1.2"/>
        <circle cx="13" cy="33" r="1.7" fill="${led}"/><circle cx="19" cy="33" r="1.5" fill="#0EA5E9"/>
        <circle cx="25" cy="33" r="1.5" fill="#64748B"/><rect x="31" y="31.5" width="7" height="3" rx="1" fill="#94A3B8"/>
      </svg>`;
    }
    // 6. Cudy WBR3000 / WR3000S — dark Cudy body with 4 wide antennas & cyan accent
    if (m.includes('cudy') || m.includes('wr3000') || m.includes('wbr3000')) {
      return `<svg viewBox="0 0 48 48" fill="none">
        <rect x="7" y="8" width="3.5" height="20" rx="1.7" fill="#52525B"/>
        <rect x="16" y="7" width="3.5" height="20" rx="1.7" fill="#71717A"/>
        <rect x="28.5" y="7" width="3.5" height="20" rx="1.7" fill="#71717A"/>
        <rect x="37.5" y="8" width="3.5" height="20" rx="1.7" fill="#52525B"/>
        <rect x="6" y="27" width="36" height="12" rx="3.5" fill="#27272A" stroke="#38BDF8" stroke-width="1.2"/>
        <circle cx="14" cy="33" r="1.8" fill="${led}"/><circle cx="20" cy="33" r="1.5" fill="#38BDF8"/>
        <rect x="28" y="32" width="9" height="2" rx="1" fill="#52525B"/>
      </svg>`;
    }
    // 7. netis NX31 — matte black 4-paddle-antenna router
    if (m.includes('netis') || m.includes('nx31') || m.includes('nx')) {
      return `<svg viewBox="0 0 48 48" fill="none">
        <path d="M8 29L6 8M17 27L16 7M31 27L32 7M40 29L42 8" stroke="#71717A" stroke-width="2.6" stroke-linecap="round"/>
        <rect x="6" y="27" width="36" height="12" rx="4" fill="#18181B" stroke="#52525B" stroke-width="1.3"/>
        <rect x="11" y="31" width="12" height="2.2" rx="1" fill="#3F3F46"/>
        <circle cx="34" cy="33" r="2" fill="${led}"/><circle cx="28" cy="33" r="1.4" fill="#38BDF8" opacity=".7"/>
      </svg>`;
    }
    // 8. Generic OpenWrt / Mesh tower
    return `<svg viewBox="0 0 48 48" fill="none">
      <path d="M12 27V10M24 27V7M36 27V10" stroke="#71717A" stroke-width="2.2" stroke-linecap="round"/>
      <rect x="7" y="27" width="34" height="12" rx="4" fill="#27272A" stroke="#52525B" stroke-width="1.3"/>
      <circle cx="15" cy="33" r="2" fill="${led}"/><circle cx="22" cy="33" r="1.5" fill="#38BDF8"/>
      <rect x="29" y="32" width="7" height="2" rx="1" fill="#52525B"/>
    </svg>`;
  }

  function routerEngineBadge(r){
    if (!r.online) return {cls:'off', txt:`Offline ${fmtAge(r.age_s||0)}`};
    const rt = r.routing || {};
    const isMesh = String(r.id).toLowerCase().includes('mesh');
    if (rt.engine && rt.engine !== 'none') {
      const up = !!rt.up;
      const lbl = rt.engine === 'tachyon' ? 'Tachyon' : 'Podkop';
      if (isMesh && !up) return {cls:'mesh', txt:'Mesh'};
      return {cls: up ? 'ok' : 'warn', txt: lbl};
    }
    if (r.podkop && r.podkop.singbox_up != null) {
      const up = !!r.podkop.singbox_up;
      if (isMesh && !up) return {cls:'mesh', txt:'Mesh'};
      return {cls: up ? 'ok' : 'warn', txt: 'Podkop'};
    }
    return {cls:'ok', txt:'Online'};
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
    const tblWrap = document.getElementById('fleet-tbl-wrap');

    if (!list.length) {
      const emptyHtml = `<div class="empty" style="color:var(--sub)">${curLang==='en'?'No routers match filter':'Роутеры по фильтру не найдены'}</div>`;
      el.innerHTML = emptyHtml; tblWrap.innerHTML = emptyHtml;
      return;
    }

    if (viewMode === 'tbl') {
      const rows = list.map(r => {
        const eb = routerEngineBadge(r);
        const led = !r.online ? '#F43F5E' : (r.problem ? '#F59E0B' : '#10B981');
        const tVal = parseTemp(r.temp);
        const ov = r.health && r.health.overlay_pct != null ? r.health.overlay_pct : null;
        const own = (r.owners && r.owners.length) || 0;
        return `<tr data-rid="${esc(r.id)}">` +
          `<td><div style="display:flex;align-items:center;gap:10px"><div class="r-ava r-ava-sm">${routerAvatarSvg(r.model, r.id, led)}</div><div><div style="font-weight:600">${esc(r.name||r.id)}</div><div style="font-size:11.5px;color:var(--dim)">${esc(r.model||'OpenWrt')}</div></div></div></td>` +
          `<td><span class="c-status ${eb.cls}"><span class="dot-sm" style="background:currentColor"></span>${esc(eb.txt)}</span></td>` +
          `<td class="num" style="color:var(--sub)">${r.online ? fmtUptime(r.uptime) : '—'}</td>` +
          `<td class="num" style="color:${tempColor(tVal)}">${tVal!=null ? tVal+'°C' : '—'}</td>` +
          `<td class="num" style="color:${ovColor(ov)}">${ov!=null ? ov+'%' : '—'}</td>` +
          `<td class="num" style="color:var(--sub)">${own || '—'}</td>` +
        `</tr>`;
      }).join('');
      tblWrap.innerHTML = `<table class="fleet-tbl"><thead><tr>` +
        `<th>${T('th_router')}</th><th>${T('th_status')}</th><th>${T('th_up')}</th><th>${T('th_temp')}</th><th>${T('th_ov')}</th><th>${T('th_cli')}</th>` +
        `</tr></thead><tbody>${rows}</tbody></table>`;
      tblWrap.querySelectorAll('tbody tr').forEach(tr => {
        tr.onclick = () => { const r = allRouters.find(x => x.id === tr.dataset.rid); if (r) openDetail(r); };
      });
      return;
    }

    el.innerHTML = '';
    list.forEach((r, idx) => {
      const accent = !r.online ? 'var(--red)' : (r.problem ? 'var(--amber)' : 'var(--green)');
      const led = !r.online ? '#F43F5E' : (r.problem ? '#F59E0B' : '#10B981');
      const eb = routerEngineBadge(r);
      const tVal = parseTemp(r.temp);
      const tPct = tVal != null ? Math.min(100, Math.max(8, Math.round(((tVal - 25) / 65) * 100))) : 0;
      const ov = r.health && r.health.overlay_pct != null ? r.health.overlay_pct : null;
      const own = (r.owners && r.owners.length) || 0;

      const div = document.createElement('div');
      div.className = 'card';
      div.style.setProperty('--accent', accent);
      div.style.animationDelay = Math.min(idx * 18, 220) + 'ms';
      div.innerHTML =
        `<div class="c-top">` +
          `<div class="c-head-l">` +
            `<div class="r-ava">${routerAvatarSvg(r.model, r.id, led)}</div>` +
            `<div style="min-width:0">` +
              `<div class="c-name"><span>${esc(r.name||r.id)}</span></div>` +
              `<div class="c-model">${esc(r.model||'OpenWrt')}${r.name&&r.name!==r.id?' · '+esc(r.id):''}</div>` +
            `</div>` +
          `</div>` +
          `<span class="c-status ${eb.cls}"><span class="dot-sm" style="background:currentColor"></span>${esc(eb.txt)}</span>` +
        `</div>` +
        `<div class="c-gap"></div>` +
        `<div class="meters">` +
          `<div><div class="meter-head"><span>${T('m_temp')}</span><b style="color:${tempColor(tVal)}">${tVal!=null?tVal+'°C':'—'}</b></div>` +
          `<div class="bar"><i style="width:${tPct}%;background:${tempColor(tVal)}"></i></div></div>` +
          `<div><div class="meter-head"><span>${T('m_ov')}</span><b style="color:${ovColor(ov)}">${ov!=null?ov+'%':'—'}</b></div>` +
          `<div class="bar"><i style="width:${ov||0}%;background:${ovColor(ov)}"></i></div></div>` +
        `</div>` +
        `<div class="c-foot">` +
          `<span class="c-foot-item num"><svg class="ico ico-sm" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>${r.online?fmtUptime(r.uptime):'—'}</span>` +
          `<span class="c-foot-item num" style="color:${own?'var(--blue)':'var(--dim)'}"><svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>${own}</span>` +
        `</div>`;
      div.onclick = () => openDetail(r);
      el.appendChild(div);
    });
  }

  let rebootPollTimer = null;

  function renderDetailHeader(r, overrideStatus){
    document.getElementById('d-name').textContent = r.name || r.id;
    document.getElementById('d-sub').textContent = `${r.model || 'OpenWrt'} · ${r.release || '—'}`;
    const led = overrideStatus ? '#F59E0B' : (!r.online ? '#F43F5E' : (r.problem ? '#F59E0B' : '#10B981'));
    document.getElementById('d-ava').innerHTML = routerAvatarSvg(r.model, r.id, led);
    const eb = overrideStatus || routerEngineBadge(r);
    const b = [`<span class="c-status ${eb.cls}"><span class="dot-sm" style="background:currentColor"></span>${esc(eb.txt)}</span>`];
    if (r.online && !overrideStatus) b.push(`<span class="pill num">${fmtUptime(r.uptime)}</span>`);
    if (r.temp && r.temp !== '—') b.push(`<span class="pill num" style="color:${tempColor(parseTemp(r.temp))}">${esc(r.temp)}</span>`);
    document.getElementById('d-badges').innerHTML = b.join('');
  }

  async function refreshCurrentRouter(){
    if (!curRouter) return null;
    const ico = document.getElementById('ico-d-ref');
    ico.classList.add('spinning');
    try {
      const d = await api('GET', `/routers/${encodeURIComponent(curRouter.id)}/status`, null, 10000);
      if (d && d.router) {
        curRouter = {...curRouter, ...d.router};
        const idx = allRouters.findIndex(x => x.id === curRouter.id);
        if (idx >= 0) allRouters[idx] = curRouter;
        renderDetailHeader(curRouter);
        return curRouter;
      }
    } catch(_) {} finally { ico.classList.remove('spinning'); }
    return null;
  }

  function openDetail(r){
    if (rebootPollTimer) { clearInterval(rebootPollTimer); rebootPollTimer = null; }
    curRouter = r;
    withTransition(() => {
      document.getElementById('view-fleet').classList.add('hidden');
      document.getElementById('view-detail').classList.remove('hidden');
      document.getElementById('btn-dl-backup').classList.add('hidden');
      renderDetailHeader(r);
      document.getElementById('d-out').textContent = T('out_def');
    });
    window.scrollTo({top:0, behavior:'smooth'});
  }

  function formatActionRes(act, res){
    if (act === 'diag' && res.data) {
      const d = res.data;
      if (!d.ok) return 'SSH error:\n' + (d.raw || '');
      const eps = d.endpoints || [];
      return `Diagnostics (${curRouter.id})\n` + eps.map(ep => `${ep.ok?'[OK]':'[ERR]'} ${ep.name}: ${ep.result}`).join('\n');
    }
    const raw = (res.output || '').replace(/<[^>]+>/g, '');
    return (res.ok ? '[OK]\n' : '[ERROR]\n') + (raw || JSON.stringify(res, null, 2));
  }

  document.querySelectorAll('[data-act]').forEach(btn => {
    btn.onclick = async () => {
      if (!curRouter) return;
      const act = btn.dataset.act, lbl = btn.dataset.lbl;
      const out = document.getElementById('d-out');
      out.textContent = `Running: ${lbl}...`;
      try {
        const res = await api('POST', `/routers/${encodeURIComponent(curRouter.id)}/action`, {action: act}, 85000);
        out.textContent = formatActionRes(act, res);
        showToast(res.ok ? `${lbl}: OK` : `${lbl}: Error`);
      } catch(e) {
        const m = e.name === 'AbortError' ? 'timeout (85s)' : e.message;
        out.textContent = `Error: ${m}`;
      }
    };
  });

  document.getElementById('btn-route').onclick = async () => {
    if (!curRouter) return;
    const dom = (prompt('Domain (e.g. youtube.com):', 'youtube.com') || '').trim();
    if (!dom) return;
    const out = document.getElementById('d-out');
    out.textContent = `Checking route for ${dom}...`;
    try {
      const res = await api('POST', `/routers/${encodeURIComponent(curRouter.id)}/action`, {action: 'route_check', domain: dom}, 20000);
      out.textContent = formatActionRes('route_check', res);
    } catch(e) { out.textContent = 'Error: ' + e.message; }
  };

  document.getElementById('btn-luci').onclick = async () => {
    if (!curRouter) return;
    const out = document.getElementById('d-out');
    out.textContent = `Opening LuCI session for ${curRouter.id}...`;
    const tab = window.open('about:blank', '_blank');
    try {
      const res = await api('POST', `/routers/${encodeURIComponent(curRouter.id)}/luci-session`, {}, 15000);
      if (res.entry_url) {
        const target = `${apiBase}/${res.entry_url}`;
        if (tab) tab.location.href = target; else location.href = target;
        out.textContent = `LuCI session active (30m cookie, 15m idle tunnel auto-close).`;
        showToast('LuCI opened');
      } else { if (tab) tab.close(); out.textContent = 'Failed to create LuCI session'; }
    } catch(e) { if (tab) tab.close(); out.textContent = 'LuCI error: ' + e.message; }
  };

  document.getElementById('btn-ssh').onclick = () => {
    if (!curRouter) return;
    window.open(`${apiBase}/ssh/${encodeURIComponent(curRouter.id)}`, '_blank');
    showToast('Web SSH opened');
  };

  document.getElementById('btn-ssh-cmd').onclick = () => {
    if (!curRouter) return;
    const p = curRouter.ssh_port || 22;
    const cmd = `ssh -J ${sshJumpHost} -p ${p} -L 8080:127.0.0.1:80 root@127.0.0.1`;
    navigator.clipboard?.writeText(cmd).then(() => showToast('SSH command copied')).catch(() => {});
    document.getElementById('d-out').textContent = `SSH + local LuCI tunnel (http://127.0.0.1:8080):\n\n${cmd}`;
  };

  document.getElementById('btn-backup').onclick = async () => {
    if (!curRouter) return;
    const out = document.getElementById('d-out');
    out.textContent = `Creating OpenWrt backup (sysupgrade -b) for ${curRouter.id}...`;
    try {
      const res = await api('POST', `/routers/${encodeURIComponent(curRouter.id)}/backup`, {}, 45000);
      out.textContent = `${res.summary || 'Backup created'}\nSaved on server (keep last 5).`;
      document.getElementById('btn-dl-backup').classList.remove('hidden');
      showToast('Backup ready');
    } catch(e) { out.textContent = 'Backup error: ' + e.message; }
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
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = fname; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      showToast(`Downloading ${fname}`);
    } catch(e) { showToast('Error: ' + e.message); }
  };

  document.getElementById('btn-bind').onclick = async () => {
    if (!curRouter) return;
    const out = document.getElementById('d-out');
    out.textContent = 'Generating 1-time bind link...';
    try {
      const res = await api('POST', '/bind-link', {router_id: curRouter.id}, 10000);
      const url = res.bind_url || '';
      out.textContent = `One-time bind link for ${curRouter.id} (7 days):\n\n${url}`;
      if (navigator.share && url) { try { await navigator.share({title:'WrtDesk', url}); } catch(_){} }
      else showToast('Bind link created');
    } catch(e) { out.textContent = 'Error: ' + e.message; }
  };

  document.getElementById('btn-reboot').onclick = async () => {
    if (!curRouter) return;
    if (!confirm(curLang==='en' ? `Reboot ${curRouter.id}? Offline ~1-2 min.` : `Перезагрузить ${curRouter.id}? Роутер будет недоступен ~1–2 мин.`)) return;
    const prevUptime = curRouter.uptime || 0;
    const targetId = curRouter.id;
    const out = document.getElementById('d-out');
    const rebLbl = curLang === 'en' ? 'Rebooting...' : 'Перезагрузка...';
    out.textContent = curLang === 'en' ? 'Sending reboot...' : 'Отправляю команду перезагрузки...';
    renderDetailHeader(curRouter, {cls:'warn', txt: rebLbl});
    try {
      const res = await api('POST', `/routers/${encodeURIComponent(targetId)}/action`, {action: 'reboot'}, 15000);
      out.textContent = formatActionRes('reboot', res) + '\n' + (curLang === 'en' ? 'Waiting for router to come back online...' : 'Ожидаю возврата роутера в сеть...');
      showToast(rebLbl);
      if (rebootPollTimer) clearInterval(rebootPollTimer);
      let ticks = 0;
      rebootPollTimer = setInterval(async () => {
        ticks++;
        if (!curRouter || curRouter.id !== targetId || ticks > 30) {
          clearInterval(rebootPollTimer); rebootPollTimer = null;
          if (curRouter && curRouter.id === targetId) refreshCurrentRouter();
          return;
        }
        renderDetailHeader(curRouter, {cls:'warn', txt: `${rebLbl} (${ticks * 5}s)`});
        try {
          const d = await api('GET', `/routers/${encodeURIComponent(targetId)}/status`, null, 8000);
          const nr = d && d.router;
          if (nr && nr.online && ((prevUptime > 60 && nr.uptime < prevUptime) || (nr.uptime > 0 && nr.uptime < 120 && ticks >= 3))) {
            clearInterval(rebootPollTimer); rebootPollTimer = null;
            curRouter = {...curRouter, ...nr};
            const idx = allRouters.findIndex(x => x.id === curRouter.id);
            if (idx >= 0) allRouters[idx] = curRouter;
            renderDetailHeader(curRouter);
            out.textContent += '\n' + (curLang === 'en' ? `[ONLINE] Back online (uptime ${fmtUptime(nr.uptime)}, ${nr.temp || '—'})` : `[ONLINE] Роутер вернулся в сеть (аптайм ${fmtUptime(nr.uptime)}, ${nr.temp || '—'})`);
            showToast(curLang === 'en' ? 'Router is back online' : 'Роутер вернулся в сеть');
          }
        } catch(_) {}
      }, 5000);
    } catch(e) {
      renderDetailHeader(curRouter);
      out.textContent = 'Error: ' + e.message;
    }
  };

  document.getElementById('btn-d-refresh').onclick = () => refreshCurrentRouter();

  document.getElementById('btn-copy').onclick = async () => {
    try { await navigator.clipboard.writeText(document.getElementById('d-out').textContent); showToast('Copied'); } catch(_) {}
  };
  document.getElementById('btn-back').onclick = () => {
    if (rebootPollTimer) { clearInterval(rebootPollTimer); rebootPollTimer = null; }
    withTransition(() => {
      document.getElementById('view-detail').classList.add('hidden');
      document.getElementById('view-fleet').classList.remove('hidden');
    });
  };
  document.getElementById('btn-refresh').onclick = loadFleet;
  document.getElementById('btn-view-grid').onclick = () => applyView('grid');
  document.getElementById('btn-view-tbl').onclick = () => applyView('tbl');
  document.getElementById('btn-lang').onclick = () => { applyLang(curLang === 'en' ? 'ru' : 'en'); showToast(curLang === 'en' ? 'English' : 'Русский'); };
  document.getElementById('search').oninput = renderFleet;
  document.addEventListener('keydown', e => {
    if (e.key === '/' && document.activeElement.tagName !== 'INPUT' && !document.getElementById('view-fleet').classList.contains('hidden')) {
      e.preventDefault(); document.getElementById('search').focus();
    }
  });
  document.querySelectorAll('.chip').forEach(ch => {
    ch.onclick = () => {
      document.querySelectorAll('.chip').forEach(x => x.classList.remove('active'));
      ch.classList.add('active'); curFilter = ch.dataset.f; renderFleet();
    };
  });
  document.getElementById('btn-settings').onclick = () => { document.getElementById('inp-token').value = getTok(); dlgAuth.showModal(); };
  document.getElementById('btn-auth-cancel').onclick = () => dlgAuth.close();
  document.getElementById('btn-auth-save').onclick = () => {
    localStorage.setItem(KEY_TOK, document.getElementById('inp-token').value.trim());
    dlgAuth.close(); showToast('Saved'); loadFleet();
  };
  document.getElementById('btn-audit').onclick = async () => {
    dlgAudit.showModal();
    const body = document.getElementById('audit-body');
    body.textContent = 'Loading...';
    try {
      const d = await api('GET', '/audit', null, 10000);
      const items = d.items || [];
      body.textContent = items.length
        ? items.map(i => `${i.ok?'[OK]':'[ERR]'} ${new Date(i.ts*1000).toLocaleString()} · ${i.router_id} · ${i.action}\n   ${i.summary||''}`).join('\n\n')
        : 'No entries yet.';
    } catch(e) { body.textContent = 'Error: ' + e.message; }
  };
  document.getElementById('btn-audit-close').onclick = () => dlgAudit.close();

  applyLang(curLang);
  applyView(viewMode);
  loadFleet();
})();
</script>
</body>
</html>
"""
