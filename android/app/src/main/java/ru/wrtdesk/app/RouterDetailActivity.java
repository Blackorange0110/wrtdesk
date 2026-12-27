package ru.wrtdesk.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Html;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class RouterDetailActivity extends Activity {
    private ApiClient api;
    private final ExecutorService exec = Executors.newSingleThreadExecutor();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    private String routerId;
    private JSONObject router;
    private TextView outputBox;
    private TextView statusBanner;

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

        // Top bar
        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setGravity(Gravity.CENTER_VERTICAL);

        TextView btnBack = UiKit.pillButton(this, "⬅️ Назад", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);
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
        content.setPadding(0, UiKit.dp(this, 12), 0, UiKit.dp(this, 12));

        // Info card
        LinearLayout infoCard = new LinearLayout(this);
        infoCard.setOrientation(LinearLayout.VERTICAL);
        infoCard.setPadding(UiKit.dp(this, 14), UiKit.dp(this, 12), UiKit.dp(this, 14), UiKit.dp(this, 12));
        infoCard.setBackground(UiKit.rounded(UiKit.CARD_BG, UiKit.CARD_BORDER, 14, this));

        boolean online = router.optBoolean("online");
        statusBanner = new TextView(this);
        statusBanner.setText(online ? "🟢 Онлайн" : "🔴 Оффлайн (" + UiKit.fmtAge(router.optLong("age_s")) + ")");
        statusBanner.setTextColor(online ? UiKit.ACCENT_GREEN : UiKit.ACCENT_RED);
        statusBanner.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        statusBanner.setTypeface(null, Typeface.BOLD);
        infoCard.addView(statusBanner);

        StringBuilder info = new StringBuilder();
        info.append("ID: ").append(routerId).append(" (").append(router.optString("source", "agent")).append(")\n");
        info.append("Модель: ").append(router.optString("model", "—")).append(" · ").append(router.optString("release", "—")).append("\n");
        info.append("Аптайм: ").append(UiKit.fmtUptime(router.optLong("uptime"))).append(" · Температура: ").append(router.optString("temp", "—"));
        JSONObject health = router.optJSONObject("health");
        if (health != null && health.has("overlay_pct")) {
            info.append("\nПамять overlay: ").append(health.optInt("overlay_pct")).append("%");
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
        tvInfo.setText(info.toString());
        tvInfo.setTextColor(UiKit.TEXT_SECONDARY);
        tvInfo.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        tvInfo.setPadding(0, UiKit.dp(this, 6), 0, 0);
        infoCard.addView(tvInfo);
        content.addView(infoCard);

        // Action buttons grid (2 columns)
        addActionRow(content, "🛠 Автопочинка", "auto_repair", Color.parseColor("#0F3D2E"), UiKit.ACCENT_GREEN,
                "🔍 Диагностика", "diag", Color.parseColor("#112B45"), UiKit.ACCENT_BLUE);
        addActionRow(content, "📋 Логи и RAM", "logs", UiKit.CARD_BG, UiKit.TEXT_PRIMARY,
                "📶 Сети Wi-Fi", "wifi_info", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);
        addActionRow(content, "🔄 Podkop", "podkop_restart", UiKit.CARD_BG, UiKit.TEXT_PRIMARY,
                "🔁 DNS", "dns_restart", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);
        addActionRow(content, "📶 Разделить 5G", "split5g", UiKit.CARD_BG, UiKit.TEXT_PRIMARY,
                "🌐 Tailscale", "tailscale_fix", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);

        // Bind link + Reboot row
        LinearLayout lastRow = new LinearLayout(this);
        lastRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams lrp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lrp.topMargin = UiKit.dp(this, 8);
        lastRow.setLayoutParams(lrp);

        TextView btnBind = UiKit.pillButton(this, "🔗 Ссылка /bind", UiKit.CARD_BG, UiKit.ACCENT_BLUE);
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        blp.rightMargin = UiKit.dp(this, 8);
        btnBind.setLayoutParams(blp);
        btnBind.setOnClickListener(v -> generateBindLink());
        lastRow.addView(btnBind);

        TextView btnReboot = UiKit.pillButton(this, "⚠️ Перезагрузка", Color.parseColor("#3B1519"), UiKit.ACCENT_RED);
        btnReboot.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        btnReboot.setOnClickListener(v -> confirmReboot());
        lastRow.addView(btnReboot);
        content.addView(lastRow);

        // Output console
        TextView outLabel = new TextView(this);
        outLabel.setText("Вывод операции:");
        outLabel.setTextColor(UiKit.TEXT_SECONDARY);
        outLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        outLabel.setPadding(0, UiKit.dp(this, 14), 0, UiKit.dp(this, 6));
        content.addView(outLabel);

        outputBox = new TextView(this);
        outputBox.setText("Нажмите любую кнопку выше, чтобы выполнить проверку или действие на роутере.");
        outputBox.setTextColor(UiKit.TEXT_PRIMARY);
        outputBox.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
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
                mainHandler.post(() -> outputBox.setText("❌ Ошибка: " + e.getMessage()));
            }
        });
    }

    private String formatResult(String action, JSONObject res) {
        if ("diag".equals(action) && res.has("data")) {
            JSONObject d = res.optJSONObject("data");
            if (d == null || !d.optBoolean("ok")) {
                return "❌ Нет связи с роутером:\n" + (d != null ? d.optString("raw") : "");
            }
            StringBuilder sb = new StringBuilder("🔍 Диагностика " + routerId + "\n");
            JSONArray eps = d.optJSONArray("endpoints");
            if (eps != null) {
                for (int i = 0; i < eps.length(); i++) {
                    JSONObject ep = eps.optJSONObject(i);
                    if (ep != null) {
                        sb.append(ep.optBoolean("ok") ? "🟢 " : "🔴 ")
                                .append(ep.optString("name")).append(": ")
                                .append(ep.optString("result")).append("\n");
                    }
                }
            }
            sb.append("Tailnet: ").append(d.optString("TS", "нет")).append("\n");
            sb.append("Wi-Fi deauth: ").append(d.optString("WHITS", "0"));
            String serr = d.optString("SERR", "").trim();
            if (!serr.isEmpty()) sb.append("\nОшибки sing-box:\n").append(serr);
            return sb.toString();
        }
        String raw = res.optString("output", res.optString("error", res.toString()));
        // Strip simple HTML tags from bot formatters
        return Html.fromHtml(raw, Html.FROM_HTML_MODE_LEGACY).toString().trim();
    }

    private void generateBindLink() {
        outputBox.setText("⏳ Генерирую одноразовую ссылку...");
        exec.execute(() -> {
            try {
                JSONObject res = api.createBindLink(routerId);
                String url = res.optString("bind_url");
                mainHandler.post(() -> {
                    ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                    if (cm != null && !url.isEmpty()) {
                        cm.setPrimaryClip(ClipData.newPlainText("WrtDesk bind link", url));
                    }
                    outputBox.setText("🔗 Одноразовая ссылка (скопирована в буфер):\n\n" + url);
                    Toast.makeText(this, "Ссылка скопирована!", Toast.LENGTH_SHORT).show();
                });
            } catch (Exception e) {
                mainHandler.post(() -> outputBox.setText("❌ Ошибка: " + e.getMessage()));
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
