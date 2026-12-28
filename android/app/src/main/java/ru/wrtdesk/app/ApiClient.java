package ru.wrtdesk.app;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;

public final class ApiClient {
    private static final String PREFS = "wrtdesk_prefs";
    private static final String KEY_URL = "server_url";
    private static final String KEY_TOKEN = "api_token";

    private final SharedPreferences prefs;

    public ApiClient(Context ctx) {
        this.prefs = ctx.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    public String getServerUrl() {
        return prefs.getString(KEY_URL, "").trim();
    }

    public String getApiToken() {
        return prefs.getString(KEY_TOKEN, "").trim();
    }

    public boolean isConfigured() {
        return !getServerUrl().isEmpty() && !getApiToken().isEmpty();
    }

    public void saveConfig(String serverUrl, String apiToken) {
        String cleanUrl = serverUrl == null ? "" : serverUrl.trim();
        while (cleanUrl.endsWith("/")) {
            cleanUrl = cleanUrl.substring(0, cleanUrl.length() - 1);
        }
        prefs.edit()
                .putString(KEY_URL, cleanUrl)
                .putString(KEY_TOKEN, apiToken == null ? "" : apiToken.trim())
                .apply();
    }

    public JSONObject getFleet() throws Exception {
        return request("GET", "/api/v1/fleet", null, 12000);
    }

    public JSONObject getAudit() throws Exception {
        return request("GET", "/api/v1/audit", null, 10000);
    }

    public JSONObject runAction(String routerId, String action) throws Exception {
        return runActionWithExtra(routerId, action, null, null);
    }

    public JSONObject runActionWithExtra(String routerId, String action, String extraKey, String extraVal) throws Exception {
        JSONObject body = new JSONObject();
        body.put("action", action);
        if (extraKey != null && extraVal != null) {
            body.put(extraKey, extraVal);
        }
        String enc = URLEncoder.encode(routerId, "UTF-8");
        return request("POST", "/api/v1/routers/" + enc + "/action", body, 85000);
    }

    public JSONObject createBindLink(String routerId) throws Exception {
        JSONObject body = new JSONObject();
        body.put("router_id", routerId);
        return request("POST", "/api/v1/bind-link", body, 10000);
    }

    public JSONObject createBackup(String routerId) throws Exception {
        String enc = URLEncoder.encode(routerId, "UTF-8");
        return request("POST", "/api/v1/routers/" + enc + "/backup", new JSONObject(), 45000);
    }

    public JSONObject testConnection(String baseUrl, String token) throws Exception {
        String cleanUrl = baseUrl == null ? "" : baseUrl.trim();
        while (cleanUrl.endsWith("/")) {
            cleanUrl = cleanUrl.substring(0, cleanUrl.length() - 1);
        }
        return requestRaw(cleanUrl, token == null ? "" : token.trim(), "GET", "/api/v1/fleet", null, 8000);
    }

    private JSONObject request(String method, String path, JSONObject body, int timeoutMs) throws Exception {
        String base = getServerUrl();
        String token = getApiToken();
        if (base.isEmpty() || token.isEmpty()) {
            throw new IllegalStateException("Сервер не настроен. Нажмите ⚙️ и укажите URL и токен.");
        }
        return requestRaw(base, token, method, path, body, timeoutMs);
    }

    private JSONObject requestRaw(
            String baseUrl, String token, String method, String path, JSONObject body, int timeoutMs
    ) throws Exception {
        URL url = new URL(baseUrl + path);
        HttpURLConnection conn = (HttpURLConnection) url.openConnection();
        conn.setRequestMethod(method);
        conn.setConnectTimeout(Math.min(timeoutMs, 8000));
        conn.setReadTimeout(timeoutMs);
        conn.setRequestProperty("Accept", "application/json");
        if (!token.isEmpty()) {
            conn.setRequestProperty("Authorization", "Bearer " + token);
        }
        if (body != null) {
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
            try (OutputStream os = conn.getOutputStream()) {
                os.write(bytes);
            }
        }
        int code = conn.getResponseCode();
        InputStream is = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
        StringBuilder sb = new StringBuilder();
        if (is != null) {
            try (BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) {
                    sb.append(line).append('\n');
                }
            }
        }
        String text = sb.toString().trim();
        if (code < 200 || code >= 300) {
            String msg = "HTTP " + code;
            try {
                JSONObject err = new JSONObject(text);
                if (err.has("error")) msg = msg + ": " + err.optString("error");
            } catch (Exception ignored) {
                if (!text.isEmpty()) msg = msg + ": " + text.substring(0, Math.min(120, text.length()));
            }
            throw new RuntimeException(msg);
        }
        return text.isEmpty() ? new JSONObject() : new JSONObject(text);
    }
}
