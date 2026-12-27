package ru.wrtdesk.app;

import android.content.Context;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.widget.LinearLayout;
import android.widget.TextView;

public final class UiKit {
    public static final int BG_DARK = Color.parseColor("#0B1220");
    public static final int CARD_BG = Color.parseColor("#111B2E");
    public static final int CARD_BORDER = Color.parseColor("#1E2D4A");
    public static final int INPUT_BG = Color.parseColor("#0D1526");
    public static final int TEXT_PRIMARY = Color.parseColor("#F1F5F9");
    public static final int TEXT_SECONDARY = Color.parseColor("#94A3B8");
    public static final int ACCENT_GREEN = Color.parseColor("#10B981");
    public static final int ACCENT_BLUE = Color.parseColor("#38BDF8");
    public static final int ACCENT_AMBER = Color.parseColor("#F59E0B");
    public static final int ACCENT_RED = Color.parseColor("#EF4444");

    public static int dp(Context ctx, int value) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, value, ctx.getResources().getDisplayMetrics()));
    }

    public static GradientDrawable rounded(int fillColor, int strokeColor, int radiusDp, Context ctx) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(fillColor);
        gd.setCornerRadius(dp(ctx, radiusDp));
        if (strokeColor != 0) {
            gd.setStroke(dp(ctx, 1), strokeColor);
        }
        return gd;
    }

    public static TextView pillButton(Context ctx, String text, int fillColor, int textColor) {
        TextView tv = new TextView(ctx);
        tv.setText(text);
        tv.setTextColor(textColor);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        tv.setGravity(Gravity.CENTER);
        tv.setPadding(dp(ctx, 12), dp(ctx, 9), dp(ctx, 12), dp(ctx, 9));
        tv.setBackground(rounded(fillColor, CARD_BORDER, 10, ctx));
        return tv;
    }

    public static LinearLayout metricTile(Context ctx, String label, String value, int accentColor) {
        LinearLayout box = new LinearLayout(ctx);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setPadding(dp(ctx, 8), dp(ctx, 10), dp(ctx, 8), dp(ctx, 10));
        box.setBackground(rounded(CARD_BG, CARD_BORDER, 12, ctx));

        TextView v = new TextView(ctx);
        v.setText(value);
        v.setTextColor(accentColor);
        v.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        v.setTypeface(null, android.graphics.Typeface.BOLD);
        box.addView(v);

        TextView l = new TextView(ctx);
        l.setText(label);
        l.setTextColor(TEXT_SECONDARY);
        l.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        box.addView(l);

        return box;
    }

    public static String fmtUptime(long sec) {
        if (sec <= 0) return "—";
        long d = sec / 86400;
        long h = (sec % 86400) / 3600;
        long m = (sec % 3600) / 60;
        if (d > 0) return d + " дн. " + h + " ч.";
        if (h > 0) return h + " ч. " + m + " мин.";
        return m + " мин.";
    }

    public static String fmtAge(long sec) {
        if (sec <= 0 || sec >= 999990) return "давно";
        long d = sec / 86400;
        long h = (sec % 86400) / 3600;
        long m = (sec % 3600) / 60;
        if (d > 0) return d + " дн.";
        if (h > 0) return h + " ч.";
        return Math.max(1, m) + " мин.";
    }
}
