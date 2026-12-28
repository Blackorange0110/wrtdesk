package ru.wrtdesk.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Html;
import android.util.TypedValue;
import android.view.Gravity;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class RouterDetailActivity extends Activity {
    private ApiClient api;
    private final ExecutorService exec = Executors.newSingleThreadExecutor();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    private String routerId;
    private JSONObject router;
    private TextView outputBox;
    private String lastBindUrl = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        api = new ApiClient(this);
        try {
            router = new JSONObject(getIntent().getStringExtra("router_json"));
            routerId = router.optString("id");
        } catch (Exception e) {
            finish();
            return;
        }
        buildUi();
    }

    private void buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(UiKit.BG_DARK);
        final int pad = UiKit.dp(this, 14);
        root.setPadding(pad, pad, pad, pad);
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            v.setPadding(pad, pad + insets.getSystemWindowInsetTop(), pad, pad + insets.getSystemWindowInsetBottom());
            return insets;
        });

        // Header
        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setGravity(Gravity.CENTER_VERTICAL);

        TextView btnBack = UiKit.pillButton(this, I18n.t("⬅️ Назад", "⬅️ Back"), UiKit.CARD_BG, UiKit.TEXT_PRIMARY);
        btnBack.setOnClickListener(v -> finish());
        top.addView(btnBack);

        TextView tvTitle = new TextView(this);
        tvTitle.setText("  " + router.optString("name", routerId));
        tvTitle.setTextColor(UiKit.TEXT_PRIMARY);
        tvTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 19);
        tvTitle.setTypeface(null, Typeface.BOLD);
        top.addView(tvTitle);
        root.addView(top);

        ScrollView scroll = new ScrollView(this);
        scroll.setLayoutParams(new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(0, UiKit.dp(this, 12), 0, UiKit.dp(this, 16));

        // Telemetry card
        LinearLayout infoCard = new LinearLayout(this);
        infoCard.setOrientation(LinearLayout.VERTICAL);
        infoCard.setPadding(UiKit.dp(this, 14), UiKit.dp(this, 12), UiKit.dp(this, 14), UiKit.dp(this, 12));
        infoCard.setBackground(UiKit.rounded(UiKit.CARD_BG, UiKit.CARD_BORDER, 14, this));

        boolean online = router.optBoolean("online");
        TextView statusBanner = new TextView(this);
        statusBanner.setText(online ? I18n.t("🟢 В сети и работает", "🟢 Online & healthy") : I18n.t("🔴 Оффлайн (", "🔴 Offline (") + UiKit.fmtAge(router.optLong("age_s")) + ")");
        statusBanner.setTextColor(online ? UiKit.ACCENT_GREEN : UiKit.ACCENT_RED);
        statusBanner.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        statusBanner.setTypeface(null, Typeface.BOLD);
        infoCard.addView(statusBanner);

        StringBuilder info = new StringBuilder();
        info.append("Модель: ").append(router.optString("model", "—")).append(" · ").append(router.optString("release", "—")).append("\n");
        if (online) {
            info.append("Аптайм: ").append(UiKit.fmtUptime(router.optLong("uptime")))
                    .append(" · Температура: ").append(router.optString("temp", "—"));
            JSONObject health = router.optJSONObject("health");
            if (health != null && health.has("overlay_pct")) {
                info.append("\nПамять overlay: ").append(health.optInt("overlay_pct")).append("%");
            }
        }
        JSONArray owners = router.optJSONArray("owners");
        if (owners != null && owners.length() > 0) {
            StringBuilder ow = new StringBuilder();
            for (int i = 0; i < owners.length(); i++) {
                JSONObject o = owners.optJSONObject(i);
                if (o != null) {
                    if (ow.length() > 0) ow.append(", ");
                    ow.append(o.optString("username", String.valueOf(o.optLong("telegram_id"))));
                }
            }
            info.append("\nВладелец: ").append(ow);
        }
        TextView tvInfo = new TextView(this);
        tvInfo.setText(info.toString().trim());
        tvInfo.setTextColor(UiKit.TEXT_SECONDARY);
        tvInfo.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        tvInfo.setPadding(0, UiKit.dp(this, 6), 0, 0);
        infoCard.addView(tvInfo);
        content.addView(infoCard);

        // Section 1: Quick Actions
        content.addView(UiKit.sectionHeader(this, I18n.t("Быстрые действия", "Quick Actions")));
        TextView btnAuto = UiKit.pillButton(this, I18n.t("🛠 Автопочинка в 1 клик", "🛠 1-Click Auto-Repair"), Color.parseColor("#0F3D2E"), UiKit.ACCENT_GREEN);
        btnAuto.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        btnAuto.setPadding(UiKit.dp(this, 14), UiKit.dp(this, 13), UiKit.dp(this, 14), UiKit.dp(this, 13));
        btnAuto.setOnClickListener(v -> triggerAction("auto_repair", I18n.t("Автопочинка", "Auto-repair")));
        content.addView(btnAuto);

        addActionRow(content, I18n.t("⚡ Проверить интернет", "⚡ Check Internet"), "diag", Color.parseColor("#112B45"), UiKit.ACCENT_BLUE,
                I18n.t("📶 Сети Wi-Fi", "📶 Wi-Fi Networks"), "wifi_info", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);

        // Section 2: Services & Routing (Podkop / Tachyon)
        content.addView(UiKit.sectionHeader(this, I18n.t("Службы и маршрутизация", "Services & Routing")));
        addActionRow(content, I18n.t("🔄 Перезапуск VPN", "🔄 Restart VPN"), "routing_restart", UiKit.CARD_BG, UiKit.TEXT_PRIMARY,
                I18n.t("🔁 Перезапуск DNS", "🔁 Restart DNS"), "dns_restart", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);
        addActionRow(content, I18n.t("🌐 Прокси-узлы", "🌐 Proxy Nodes"), "proxy_nodes", UiKit.CARD_BG, UiKit.TEXT_PRIMARY,
                I18n.t("📥 Обновить списки", "📥 Update Lists"), "list_update", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);

        LinearLayout routeRow = new LinearLayout(this);
        routeRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rlp.topMargin = UiKit.dp(this, 8);
        routeRow.setLayoutParams(rlp);

        TextView btnRoute = UiKit.pillButton(this, I18n.t("🧭 Маршрут домена", "🧭 Domain Route"), UiKit.CARD_BG, UiKit.TEXT_PRIMARY);
        LinearLayout.LayoutParams rp1 = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        rp1.rightMargin = UiKit.dp(this, 8);
        btnRoute.setLayoutParams(rp1);
        btnRoute.setOnClickListener(v -> promptDomainRoute());
        routeRow.addView(btnRoute);

        TextView btnGcheck = UiKit.pillButton(this, "🩺 Global Check", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);
        btnGcheck.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        btnGcheck.setOnClickListener(v -> triggerAction("global_check", "Global Check"));
        routeRow.addView(btnGcheck);
        content.addView(routeRow);

        addActionRow(content, I18n.t("📶 Разделить 5G", "📶 Split 5G"), "split5g", UiKit.CARD_BG, UiKit.TEXT_PRIMARY,
                I18n.t("📋 Логи и RAM", "📋 Logs & RAM"), "logs", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);

        // Section 3: Client & Device
        content.addView(UiKit.sectionHeader(this, I18n.t("Клиент и устройство", "Client & Device")));
        LinearLayout clientRow = new LinearLayout(this);
        clientRow.setOrientation(LinearLayout.HORIZONTAL);

        TextView btnBackup = UiKit.pillButton(this, I18n.t("💾 Бэкап OpenWrt", "💾 OpenWrt Backup"), UiKit.CARD_BG, UiKit.TEXT_PRIMARY);
        LinearLayout.LayoutParams bkpLp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        bkpLp.rightMargin = UiKit.dp(this, 8);
        btnBackup.setLayoutParams(bkpLp);
        btnBackup.setOnClickListener(v -> triggerBackup());
        clientRow.addView(btnBackup);

        TextView btnBind = UiKit.pillButton(this, I18n.t("🔗 Ссылка клиенту", "🔗 Client Link"), UiKit.CARD_BG, UiKit.ACCENT_BLUE);
        btnBind.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        btnBind.setOnClickListener(v -> generateBindLink());
        clientRow.addView(btnBind);
        content.addView(clientRow);

        TextView btnReboot = UiKit.pillButton(this, I18n.t("⚠️ Перезагрузка роутера", "⚠️ Reboot Router"), Color.parseColor("#3B1519"), UiKit.ACCENT_RED);
        LinearLayout.LayoutParams rebLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rebLp.topMargin = UiKit.dp(this, 8);
        btnReboot.setLayoutParams(rebLp);
        btnReboot.setOnClickListener(v -> confirmReboot());
        content.addView(btnReboot);

        // Output header + copy button
        LinearLayout outHead = new LinearLayout(this);
        outHead.setOrientation(LinearLayout.HORIZONTAL);
        outHead.setGravity(Gravity.CENTER_VERTICAL);
        outHead.setPadding(0, UiKit.dp(this, 14), 0, UiKit.dp(this, 6));

        TextView outLabel = new TextView(this);
        outLabel.setText(I18n.t("РЕЗУЛЬТАТ", "OUTPUT"));
        outLabel.setTextColor(UiKit.TEXT_SECONDARY);
        outLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        outLabel.setTypeface(null, Typeface.BOLD);
        outLabel.setLetterSpacing(0.08f);
        outLabel.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        outHead.addView(outLabel);

        TextView btnCopy = UiKit.miniChip(this, I18n.t("📋 Копировать", "📋 Copy"), UiKit.ACCENT_BLUE);
        btnCopy.setOnClickListener(v -> copyText("Результат WrtDesk", outputBox.getText().toString()));
        outHead.addView(btnCopy);
        content.addView(outHead);

        outputBox = new TextView(this);
        outputBox.setText(I18n.t("Выберите действие выше — результат появится здесь.", "Choose an action above — output will appear here."));
        outputBox.setTextColor(UiKit.TEXT_PRIMARY);
        outputBox.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        outputBox.setTypeface(Typeface.MONOSPACE);
        outputBox.setTextIsSelectable(true);
        outputBox.setPadding(UiKit.dp(this, 12), UiKit.dp(this, 12), UiKit.dp(this, 12), UiKit.dp(this, 12));
        outputBox.setBackground(UiKit.rounded(UiKit.INPUT_BG, UiKit.CARD_BORDER, 12, this));
        content.addView(outputBox);

        scroll.addView(content);
        root.addView(scroll);
        setContentView(root);
    }

    private void addActionRow(
            LinearLayout parent,
            String label1, String act1, int bg1, int fg1,
            String label2, String act2, int bg2, int fg2
    ) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams rp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        rp.topMargin = UiKit.dp(this, 8);
        row.setLayoutParams(rp);

        TextView b1 = UiKit.pillButton(this, label1, bg1, fg1);
        LinearLayout.LayoutParams p1 = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        p1.rightMargin = UiKit.dp(this, 8);
        b1.setLayoutParams(p1);
        b1.setOnClickListener(v -> triggerAction(act1, label1));
        row.addView(b1);

        TextView b2 = UiKit.pillButton(this, label2, bg2, fg2);
        b2.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        b2.setOnClickListener(v -> triggerAction(act2, label2));
        row.addView(b2);

        parent.addView(row);
    }

    private void triggerAction(String action, String label) {
        outputBox.setText("⏳ Выполняю: " + label + "...");
        exec.execute(() -> {
            try {
                JSONObject res = api.runAction(routerId, action);
                String formatted = formatResult(action, res);
                mainHandler.post(() -> outputBox.setText(formatted));
            } catch (Exception e) {
                String raw = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
                String low = raw.toLowerCase(Locale.US);
                boolean isNetInterrupt = low.contains("timeout") || low.contains("timed out")
                        || low.contains("reset") || low.contains("eof") || low.contains("broken pipe");
                boolean isRestartAct = "podkop_restart".equals(action) || "routing_restart".equals(action)
                        || "dns_restart".equals(action) || "list_update".equals(action) || "auto_repair".equals(action);
                String msg = (isNetInterrupt && isRestartAct)
                        ? "⏱ Связь прервалась во время перезапуска (" + raw + ").\n\n"
                        + "Если телефон сейчас подключён через этот же роутер — это нормально: перезапуск Podkop/DNS на пару секунд сбрасывает текущую сессию, но команда завершается на роутере.\n\n"
                        + "Нажмите «🔍 Диагностика» через 5–10 секунд, чтобы проверить новый статус."
                        : "❌ Ошибка: " + raw;
                mainHandler.post(() -> outputBox.setText(msg));
            }
        });
    }

    private String formatResult(String action, JSONObject res) {
        if ("diag".equals(action) && res.has("data")) {
            JSONObject d = res.optJSONObject("data");
            if (d == null || !d.optBoolean("ok")) {
                return "❌ Роутер не отвечает по SSH:\n" + (d != null ? d.optString("raw") : "");
            }
            StringBuilder sb = new StringBuilder();
            JSONArray eps = d.optJSONArray("endpoints");
            int okCnt = 0;
            int total = eps == null ? 0 : eps.length();
            StringBuilder epSb = new StringBuilder();
            if (eps != null) {
                for (int i = 0; i < eps.length(); i++) {
                    JSONObject ep = eps.optJSONObject(i);
                    if (ep != null) {
                        boolean ok = ep.optBoolean("ok");
                        if (ok) okCnt++;
                        epSb.append(ok ? "🟢 " : "🔴 ")
                                .append(ep.optString("name")).append(" — ")
                                .append(UiKit.friendlyLatency(ep.optString("result"))).append("\n");
                    }
                }
            }
            sb.append(okCnt == total ? "✅ Интернет работает отлично!\n\n" : "⚠️ Обнаружены проблемы со связью\n\n");
            sb.append(epSb);
            sb.append("\nTailnet: ").append(d.optString("TS", "нет"));
            sb.append("\nWi-Fi deauth: ").append(d.optString("WHITS", "0"));
            String serr = d.optString("SERR", "").trim();
            if (!serr.isEmpty()) sb.append("\nОшибки sing-box:\n").append(serr);
            return sb.toString().trim();
        }
        String raw = res.optString("output", res.optString("error", res.toString()));
        return Html.fromHtml(raw, Html.FROM_HTML_MODE_LEGACY).toString().trim();
    }

    private void generateBindLink() {
        outputBox.setText("⏳ Создаю одноразовую ссылку...");
        exec.execute(() -> {
            try {
                JSONObject res = api.createBindLink(routerId);
                String url = res.optString("bind_url");
                mainHandler.post(() -> {
                    lastBindUrl = url;
                    copyText("Ссылка WrtDesk", url);
                    outputBox.setText("🔗 Одноразовая ссылка (действует 7 дней, скопирована в буфер):\n\n" + url);
                    new AlertDialog.Builder(this)
                            .setTitle("🔗 Ссылка готова")
                            .setMessage("Ссылка скопирована в буфер обмена. Отправить клиенту сейчас?\n\n" + url)
                            .setPositiveButton("📤 Поделиться", (d, w) -> {
                                Intent share = new Intent(Intent.ACTION_SEND);
                                share.setType("text/plain");
                                share.putExtra(Intent.EXTRA_TEXT, "Ссылка для подключения поддержки вашего роутера:\n" + lastBindUrl);
                                startActivity(Intent.createChooser(share, "Отправить ссылку клиенту"));
                            })
                            .setNegativeButton("Закрыть", null)
                            .show();
                });
            } catch (Exception e) {
                mainHandler.post(() -> outputBox.setText("❌ Ошибка: " + e.getMessage()));
            }
        });
    }

    private void copyText(String label, String text) {
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null && text != null && !text.isEmpty()) {
            cm.setPrimaryClip(ClipData.newPlainText(label, text));
            Toast.makeText(this, "Скопировано в буфер", Toast.LENGTH_SHORT).show();
        }
    }

    private void promptDomainRoute() {
        EditText input = new EditText(this);
        input.setHint("youtube.com или sber.ru");
        input.setText("youtube.com");
        input.setSingleLine(true);
        int pad = UiKit.dp(this, 16);
        LinearLayout box = new LinearLayout(this);
        box.setPadding(pad, pad / 2, pad, 0);
        box.addView(input, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));
        new AlertDialog.Builder(this)
                .setTitle("🧭 Проверка маршрута домена")
                .setMessage("Проверит FakeIP / Direct и доступность HTTPS с роутера " + routerId)
                .setView(box)
                .setNegativeButton("Отмена", null)
                .setPositiveButton("Проверить", (d, w) -> {
                    String dom = input.getText().toString().trim();
                    if (dom.isEmpty()) return;
                    outputBox.setText("⏳ Проверяю маршрут для " + dom + "...");
                    exec.execute(() -> {
                        try {
                            JSONObject res = api.runActionWithExtra(routerId, "route_check", "domain", dom);
                            String formatted = formatResult("route_check", res);
                            mainHandler.post(() -> outputBox.setText(formatted));
                        } catch (Exception e) {
                            mainHandler.post(() -> outputBox.setText("❌ Ошибка: " + e.getMessage()));
                        }
                    });
                })
                .show();
    }

    private void triggerBackup() {
        outputBox.setText("⏳ Снимаю бэкап OpenWrt (sysupgrade -b)...");
        exec.execute(() -> {
            try {
                JSONObject res = api.createBackup(routerId);
                String summ = res.optString("summary", "Бэкап создан");
                mainHandler.post(() -> outputBox.setText("✅ " + summ + "\n\nАрхив сохранён на сервере (ротация 5 шт.)."));
            } catch (Exception e) {
                mainHandler.post(() -> outputBox.setText("❌ Ошибка бэкапа: " + e.getMessage()));
            }
        });
    }

    private void confirmReboot() {
        new AlertDialog.Builder(this)
                .setTitle("⚠️ Перезагрузка " + routerId)
                .setMessage("Роутер будет недоступен 1–2 минуты. Продолжить?")
                .setPositiveButton("Да, перезагрузить", (d, w) -> triggerAction("reboot", "Перезагрузка"))
                .setNegativeButton("Отмена", null)
                .show();
    }
}
