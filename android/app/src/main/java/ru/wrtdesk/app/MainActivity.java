package ru.wrtdesk.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private ApiClient api;
    private final ExecutorService exec = Executors.newSingleThreadExecutor();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    private TextView subtitleView;
    private LinearLayout summaryRow;
    private LinearLayout filterRow;
    private LinearLayout listContainer;
    private EditText searchInput;

    private final List<JSONObject> allRouters = new ArrayList<>();
    private String currentFilter = "all";
    private String searchQuery = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        api = new ApiClient(this);
        buildUi();
        handleConnectIntent(getIntent());
        if (!api.isConfigured()) {
            showSettingsDialog(true);
        } else {
            refreshFleet();
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (handleConnectIntent(intent)) {
            refreshFleet();
        }
    }

    private boolean handleConnectIntent(Intent intent) {
        if (intent == null) return false;
        Uri data = intent.getData();
        if (data == null || !"wrtdesk".equalsIgnoreCase(data.getScheme()) || !"connect".equalsIgnoreCase(data.getHost())) {
            return false;
        }
        String url = data.getQueryParameter("url");
        String tok = data.getQueryParameter("token");
        if (url != null && !url.trim().isEmpty() && tok != null && !tok.trim().isEmpty()) {
            api.saveConfig(url.trim(), tok.trim());
            Toast.makeText(this, I18n.t("✅ Подключение WrtDesk сохранено", "✅ WrtDesk connection saved"), Toast.LENGTH_SHORT).show();
            return true;
        }
        return false;
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (api.isConfigured()) {
            refreshFleet();
        }
    }

    private void buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(UiKit.BG_DARK);
        final int padH = UiKit.dp(this, 14);
        final int padTop = UiKit.dp(this, 14);
        final int padBot = UiKit.dp(this, 12);
        root.setPadding(padH, padTop, padH, padBot);
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            v.setPadding(padH, padTop + insets.getSystemWindowInsetTop(), padH, padBot + insets.getSystemWindowInsetBottom());
            return insets;
        });

        // Header
        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setGravity(Gravity.CENTER_VERTICAL);

        LinearLayout titleBox = new LinearLayout(this);
        titleBox.setOrientation(LinearLayout.VERTICAL);
        titleBox.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

        TextView title = new TextView(this);
        title.setText("WrtDesk");
        title.setTextColor(UiKit.TEXT_PRIMARY);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 23);
        title.setTypeface(null, Typeface.BOLD);
        titleBox.addView(title);

        subtitleView = new TextView(this);
        subtitleView.setText(I18n.t("Управление парком OpenWrt", "OpenWrt Fleet Management"));
        subtitleView.setTextColor(UiKit.TEXT_SECONDARY);
        subtitleView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        titleBox.addView(subtitleView);
        top.addView(titleBox);

        TextView btnAudit = UiKit.pillButton(this, "📜", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);
        btnAudit.setOnClickListener(v -> showAuditDialog());
        top.addView(btnAudit);

        View sp1 = new View(this);
        sp1.setLayoutParams(new LinearLayout.LayoutParams(UiKit.dp(this, 6), 1));
        top.addView(sp1);

        TextView btnRefresh = UiKit.pillButton(this, "🔄", UiKit.CARD_BG, UiKit.ACCENT_BLUE);
        btnRefresh.setOnClickListener(v -> refreshFleet());
        top.addView(btnRefresh);

        View sp2 = new View(this);
        sp2.setLayoutParams(new LinearLayout.LayoutParams(UiKit.dp(this, 6), 1));
        top.addView(sp2);

        TextView btnSettings = UiKit.pillButton(this, "⚙️", UiKit.CARD_BG, UiKit.TEXT_PRIMARY);
        btnSettings.setOnClickListener(v -> showSettingsDialog(false));
        top.addView(btnSettings);

        root.addView(top);

        // Summary metrics
        summaryRow = new LinearLayout(this);
        summaryRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams srp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        srp.topMargin = UiKit.dp(this, 12);
        summaryRow.setLayoutParams(srp);
        root.addView(summaryRow);
        renderSummary(0, 0, 0, 0);

        // Search input
        searchInput = new EditText(this);
        searchInput.setHint(I18n.t("🔍  Поиск роутера по имени или модели...", "🔍  Search router by name or model..."));
        searchInput.setHintTextColor(UiKit.TEXT_SECONDARY);
        searchInput.setTextColor(UiKit.TEXT_PRIMARY);
        searchInput.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        searchInput.setSingleLine(true);
        searchInput.setBackground(UiKit.rounded(UiKit.INPUT_BG, UiKit.CARD_BORDER, 12, this));
        searchInput.setPadding(UiKit.dp(this, 14), UiKit.dp(this, 10), UiKit.dp(this, 14), UiKit.dp(this, 10));
        LinearLayout.LayoutParams sip = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        sip.topMargin = UiKit.dp(this, 10);
        searchInput.setLayoutParams(sip);
        searchInput.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) {
                searchQuery = s == null ? "" : s.toString().trim().toLowerCase(Locale.ROOT);
                renderRouters();
            }
            @Override public void afterTextChanged(Editable s) {}
        });
        root.addView(searchInput);

        // Filter row
        filterRow = new LinearLayout(this);
        filterRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams frp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        frp.topMargin = UiKit.dp(this, 8);
        frp.bottomMargin = UiKit.dp(this, 10);
        filterRow.setLayoutParams(frp);
        root.addView(filterRow);
        renderFilters();

        // Scrollable router list
        ScrollView scroll = new ScrollView(this);
        scroll.setLayoutParams(new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));
        listContainer = new LinearLayout(this);
        listContainer.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(listContainer);
        root.addView(scroll);

        setContentView(root);
    }

    private void renderSummary(int online, int offline, int problems, int owners) {
        summaryRow.removeAllViews();
        addMetric(summaryRow, I18n.t("Онлайн", "Online"), String.valueOf(online), UiKit.ACCENT_GREEN, true);
        addMetric(summaryRow, I18n.t("Оффлайн", "Offline"), String.valueOf(offline), offline > 0 ? UiKit.ACCENT_RED : UiKit.TEXT_SECONDARY, true);
        addMetric(summaryRow, I18n.t("Внимание", "Attention"), String.valueOf(problems), problems > 0 ? UiKit.ACCENT_AMBER : UiKit.TEXT_SECONDARY, true);
        addMetric(summaryRow, I18n.t("Клиенты", "Clients"), String.valueOf(owners), UiKit.ACCENT_BLUE, false);
    }

    private void addMetric(LinearLayout row, String label, String val, int color, boolean gap) {
        LinearLayout tile = UiKit.metricTile(this, label, val, color);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        if (gap) lp.rightMargin = UiKit.dp(this, 6);
        tile.setLayoutParams(lp);
        row.addView(tile);
    }

    private void renderFilters() {
        filterRow.removeAllViews();
        String[][] defs = {
                {"all", I18n.t("Все", "All")},
                {"on", I18n.t("🟢 Онлайн", "🟢 Online")},
                {"off", I18n.t("🔴 Офф", "🔴 Off")},
                {"prob", I18n.t("⚠️ Сбои", "⚠️ Issues")}
        };
        for (int i = 0; i < defs.length; i++) {
            final String key = defs[i][0];
            boolean active = key.equals(currentFilter);
            int bg = active ? Color.parseColor("#1D3557") : UiKit.CARD_BG;
            int fg = active ? UiKit.ACCENT_BLUE : UiKit.TEXT_SECONDARY;
            TextView chip = UiKit.pillButton(this, defs[i][1], bg, fg);
            chip.setSingleLine(true);
            chip.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
            chip.setPadding(UiKit.dp(this, 6), UiKit.dp(this, 8), UiKit.dp(this, 6), UiKit.dp(this, 8));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
            if (i < defs.length - 1) lp.rightMargin = UiKit.dp(this, 6);
            chip.setLayoutParams(lp);
            chip.setOnClickListener(v -> {
                currentFilter = key;
                renderFilters();
                renderRouters();
            });
            filterRow.addView(chip);
        }
    }

    private void refreshFleet() {
        subtitleView.setText(I18n.t("⏳ Обновляю парк...", "⏳ Refreshing fleet..."));
        exec.execute(() -> {
            try {
                JSONObject data = api.getFleet();
                JSONObject summary = data.optJSONObject("summary");
                JSONArray arr = data.optJSONArray("routers");
                List<JSONObject> parsed = new ArrayList<>();
                if (arr != null) {
                    for (int i = 0; i < arr.length(); i++) {
                        parsed.add(arr.getJSONObject(i));
                    }
                }
                String brand = data.optString("brand", "WrtDesk");
                mainHandler.post(() -> {
                    allRouters.clear();
                    allRouters.addAll(parsed);
                    if (summary != null) {
                        renderSummary(
                                summary.optInt("online"),
                                summary.optInt("offline"),
                                summary.optInt("problems"),
                                summary.optInt("owners"));
                    }
                    String now = new SimpleDateFormat("HH:mm", Locale.getDefault()).format(new Date());
                    subtitleView.setText("🟢 " + brand + I18n.t(" · обновлено в ", " · updated ") + now);
                    renderRouters();
                });
            } catch (Exception e) {
                mainHandler.post(() -> {
                    subtitleView.setText(I18n.t("🔴 Нет связи с сервером", "🔴 Server unreachable"));
                    if (allRouters.isEmpty()) {
                        showOfflineCard(e.getMessage());
                    } else {
                        Toast.makeText(this, I18n.t("Не удалось обновить: проверьте соединение", "Refresh failed: check connection"), Toast.LENGTH_SHORT).show();
                    }
                });
            }
        });
    }

    private void showOfflineCard(String details) {
        listContainer.removeAllViews();
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setGravity(Gravity.CENTER_HORIZONTAL);
        card.setPadding(UiKit.dp(this, 20), UiKit.dp(this, 24), UiKit.dp(this, 20), UiKit.dp(this, 24));
        card.setBackground(UiKit.rounded(UiKit.CARD_BG, UiKit.CARD_BORDER, 16, this));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = UiKit.dp(this, 12);
        card.setLayoutParams(lp);

        TextView ico = new TextView(this);
        ico.setText("📡");
        ico.setTextSize(TypedValue.COMPLEX_UNIT_SP, 36);
        card.addView(ico);

        TextView head = new TextView(this);
        head.setText(I18n.t("Нет связи с сервером WrtDesk", "Cannot reach WrtDesk server"));
        head.setTextColor(UiKit.TEXT_PRIMARY);
        head.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
        head.setTypeface(null, Typeface.BOLD);
        head.setPadding(0, UiKit.dp(this, 8), 0, UiKit.dp(this, 6));
        card.addView(head);

        TextView desc = new TextView(this);
        desc.setText(I18n.t("Проверьте интернет или адрес сервера в настройках.", "Check internet connection or server URL in settings."));
        desc.setTextColor(UiKit.TEXT_SECONDARY);
        desc.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        desc.setGravity(Gravity.CENTER);
        card.addView(desc);

        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams brp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        brp.topMargin = UiKit.dp(this, 16);
        btnRow.setLayoutParams(brp);

        TextView bRetry = UiKit.pillButton(this, I18n.t("🔄 Повторить", "🔄 Retry"), Color.parseColor("#0F3D2E"), UiKit.ACCENT_GREEN);
        LinearLayout.LayoutParams p1 = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        p1.rightMargin = UiKit.dp(this, 8);
        bRetry.setLayoutParams(p1);
        bRetry.setOnClickListener(v -> refreshFleet());
        btnRow.addView(bRetry);

        TextView bCfg = UiKit.pillButton(this, I18n.t("⚙️ Настройки", "⚙️ Settings"), UiKit.CHIP_BG, UiKit.TEXT_PRIMARY);
        bCfg.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        bCfg.setOnClickListener(v -> showSettingsDialog(false));
        btnRow.addView(bCfg);

        card.addView(btnRow);
        listContainer.addView(card);
    }

    private void showEmptyMessage(String text) {
        listContainer.removeAllViews();
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(UiKit.TEXT_SECONDARY);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        tv.setGravity(Gravity.CENTER);
        tv.setPadding(UiKit.dp(this, 16), UiKit.dp(this, 40), UiKit.dp(this, 16), UiKit.dp(this, 20));
        listContainer.addView(tv);
    }

    private void renderRouters() {
        listContainer.removeAllViews();
        int shown = 0;
        for (JSONObject r : allRouters) {
            boolean online = r.optBoolean("online");
            boolean problem = r.optBoolean("problem");
            if ("on".equals(currentFilter) && !online) continue;
            if ("off".equals(currentFilter) && online) continue;
            if ("prob".equals(currentFilter) && !problem) continue;

            String id = r.optString("id");
            String name = r.optString("name", id);
            String model = r.optString("model", "");
            if (!searchQuery.isEmpty()) {
                String hay = (id + " " + name + " " + model).toLowerCase(Locale.ROOT);
                if (!hay.contains(searchQuery)) continue;
            }
            listContainer.addView(buildRouterCard(r));
            shown++;
        }
        if (shown == 0) {
            showEmptyMessage(allRouters.isEmpty() ? "Нет данных о роутерах" : "По вашему фильтру ничего не найдено");
        }
    }

    private View buildRouterCard(JSONObject r) {
        boolean online = r.optBoolean("online");
        boolean problem = r.optBoolean("problem");
        int stripColor = !online ? UiKit.ACCENT_RED : (problem ? UiKit.ACCENT_AMBER : UiKit.ACCENT_GREEN);

        LinearLayout outer = new LinearLayout(this);
        outer.setOrientation(LinearLayout.HORIZONTAL);
        outer.setBackground(UiKit.rounded(UiKit.CARD_BG, UiKit.CARD_BORDER, 14, this));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = UiKit.dp(this, 8);
        outer.setLayoutParams(lp);

        // Status accent bar on the left
        View strip = new View(this);
        LinearLayout.LayoutParams sp = new LinearLayout.LayoutParams(UiKit.dp(this, 4), LinearLayout.LayoutParams.MATCH_PARENT);
        sp.setMargins(UiKit.dp(this, 4), UiKit.dp(this, 10), 0, UiKit.dp(this, 10));
        strip.setLayoutParams(sp);
        strip.setBackground(UiKit.rounded(stripColor, 0, 4, this));
        outer.addView(strip);

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(UiKit.dp(this, 12), UiKit.dp(this, 12), UiKit.dp(this, 14), UiKit.dp(this, 12));
        card.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

        String id = r.optString("id");
        String name = r.optString("name", id);
        String model = r.optString("model", "OpenWrt");
        String temp = r.optString("temp", "—");
        long uptime = r.optLong("uptime", 0);
        long ageS = r.optLong("age_s", 0);

        // Title + Chevron
        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(Gravity.CENTER_VERTICAL);

        TextView tvName = new TextView(this);
        tvName.setText(name);
        tvName.setTextColor(UiKit.TEXT_PRIMARY);
        tvName.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        tvName.setTypeface(null, Typeface.BOLD);
        tvName.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        head.addView(tvName);

        TextView chevron = new TextView(this);
        chevron.setText("›");
        chevron.setTextColor(UiKit.TEXT_SECONDARY);
        chevron.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        head.addView(chevron);
        card.addView(head);

        // Subtitle
        TextView tvSub = new TextView(this);
        tvSub.setText(model + (name.equals(id) ? "" : " · " + id));
        tvSub.setTextColor(UiKit.TEXT_SECONDARY);
        tvSub.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        tvSub.setPadding(0, UiKit.dp(this, 2), 0, UiKit.dp(this, 8));
        card.addView(tvSub);

        // Chips row
        LinearLayout chips = new LinearLayout(this);
        chips.setOrientation(LinearLayout.HORIZONTAL);
        if (!online) {
            chips.addView(UiKit.miniChip(this, "Оффлайн " + UiKit.fmtAge(ageS), UiKit.ACCENT_RED));
        } else {
            chips.addView(UiKit.miniChip(this, "⏱ " + UiKit.fmtUptime(uptime), UiKit.TEXT_PRIMARY));
            if (!"—".equals(temp) && !temp.isEmpty()) {
                chips.addView(UiKit.miniChip(this, "🌡 " + temp, UiKit.TEXT_PRIMARY));
            }
            JSONObject health = r.optJSONObject("health");
            if (health != null && health.has("overlay_pct")) {
                int ov = health.optInt("overlay_pct");
                chips.addView(UiKit.miniChip(this, "💾 " + ov + "%", ov >= 80 ? UiKit.ACCENT_AMBER : UiKit.TEXT_PRIMARY));
            }
            JSONObject routing = r.optJSONObject("routing");
            JSONObject podkop = r.optJSONObject("podkop");
            if (routing != null && !routing.optString("engine", "").isEmpty() && !"none".equals(routing.optString("engine"))) {
                boolean up = routing.optBoolean("up");
                String eng = "tachyon".equalsIgnoreCase(routing.optString("engine")) ? "Tachyon" : "Podkop";
                boolean isMeshSat = id.toLowerCase(Locale.US).contains("mesh") && !up;
                if (isMeshSat) {
                    chips.addView(UiKit.miniChip(this, "Mesh", UiKit.TEXT_SECONDARY));
                } else {
                    chips.addView(UiKit.miniChip(this, up ? eng + " ✓" : eng + " ✕", up ? UiKit.ACCENT_GREEN : UiKit.ACCENT_RED));
                }
            } else if (podkop != null && podkop.has("singbox_up")) {
                boolean up = podkop.optBoolean("singbox_up");
                boolean isMeshSat = id.toLowerCase(Locale.US).contains("mesh") && !up;
                if (isMeshSat) {
                    chips.addView(UiKit.miniChip(this, "Mesh", UiKit.TEXT_SECONDARY));
                } else {
                    chips.addView(UiKit.miniChip(this, up ? "Podkop ✓" : "Podkop ✕", up ? UiKit.ACCENT_GREEN : UiKit.ACCENT_RED));
                }
            }
        }
        JSONArray owners = r.optJSONArray("owners");
        if (owners != null && owners.length() > 0) {
            chips.addView(UiKit.miniChip(this, "👤 " + owners.length(), UiKit.ACCENT_BLUE));
        }
        card.addView(chips);
        outer.addView(card);

        outer.setOnClickListener(v -> {
            Intent intent = new Intent(this, RouterDetailActivity.class);
            intent.putExtra("router_json", r.toString());
            startActivity(intent);
        });
        return outer;
    }

    private void showAuditDialog() {
        exec.execute(() -> {
            try {
                JSONObject data = api.getAudit();
                JSONArray items = data.optJSONArray("items");
                StringBuilder sb = new StringBuilder();
                SimpleDateFormat fmt = new SimpleDateFormat("dd.MM HH:mm", Locale.getDefault());
                if (items == null || items.length() == 0) {
                    sb.append("Журнал пока пуст.");
                } else {
                    for (int i = 0; i < items.length(); i++) {
                        JSONObject it = items.getJSONObject(i);
                        String dt = fmt.format(new Date(it.optLong("ts") * 1000L));
                        sb.append(it.optBoolean("ok") ? "✅ " : "❌ ")
                                .append(dt).append(" · ")
                                .append(it.optString("router_id")).append(" · ")
                                .append(it.optString("action")).append("\n");
                    }
                }
                final String msg = sb.toString().trim();
                mainHandler.post(() -> new AlertDialog.Builder(this)
                        .setTitle("📜 Журнал действий")
                        .setMessage(msg)
                        .setPositiveButton("Закрыть", null)
                        .show());
            } catch (Exception e) {
                mainHandler.post(() -> Toast.makeText(this, "Нет связи с сервером", Toast.LENGTH_SHORT).show());
            }
        });
    }

    private void showSettingsDialog(boolean firstRun) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(UiKit.dp(this, 20), UiKit.dp(this, 12), UiKit.dp(this, 20), UiKit.dp(this, 8));

        TextView l1 = new TextView(this);
        l1.setText("Адрес сервера WrtDesk");
        l1.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        box.addView(l1);

        EditText etUrl = new EditText(this);
        etUrl.setHint("http://100.64.0.30:21090");
        etUrl.setText(api.getServerUrl().isEmpty() ? "http://100.64.0.30:21090" : api.getServerUrl());
        etUrl.setSingleLine(true);
        box.addView(etUrl);

        TextView l2 = new TextView(this);
        l2.setText("Секретный токен (WRTDESK_INTEGRATION_TOKEN)");
        l2.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        l2.setPadding(0, UiKit.dp(this, 10), 0, 0);
        box.addView(l2);

        EditText etTok = new EditText(this);
        etTok.setHint("Вставьте токен");
        etTok.setText(api.getApiToken());
        etTok.setSingleLine(true);
        etTok.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        box.addView(etTok);

        AlertDialog.Builder b = new AlertDialog.Builder(this)
                .setTitle("⚙️ Подключение к WrtDesk")
                .setView(box)
                .setPositiveButton("Сохранить", (d, w) -> {
                    api.saveConfig(etUrl.getText().toString(), etTok.getText().toString());
                    refreshFleet();
                });
        if (!firstRun) {
            b.setNegativeButton("Отмена", null);
        }
        b.show();
    }
}
