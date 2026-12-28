package ru.wrtdesk.app;

import java.util.Locale;

public final class I18n {
    private I18n() {}

    public static boolean isRu() {
        return "ru".equalsIgnoreCase(Locale.getDefault().getLanguage());
    }

    public static String t(String ru, String en) {
        return isRu() ? ru : en;
    }
}
