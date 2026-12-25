package app.reelink.mobile;

import java.util.*;
import org.json.*;

final class Json {
    private Json() {}
    static JSONObject obj(Object... fields) {
        JSONObject out = new JSONObject();
        for (int i = 0; i < fields.length; i += 2) put(out, (String) fields[i], fields[i+1]);
        return out;
    }
    static void put(JSONObject to, String key, Object value) {
        try { to.put(key, value == null ? JSONObject.NULL : value); }
        catch (JSONException e) { throw new IllegalArgumentException("记录格式无效。", e); }
    }
    static JSONObject copy(JSONObject source) {
        try { return new JSONObject(source.toString()); }
        catch (JSONException e) { throw new IllegalStateException("任务数据无效。", e); }
    }
    static JSONObject pick(JSONObject source, String fields) {
        JSONObject out = new JSONObject();
        for (String k : fields.split(" ")) if (source.has(k) && !source.isNull(k)) put(out, k, source.opt(k));
        return out;
    }
    static void merge(JSONObject into, JSONObject patch) {
        for (Iterator<String> i=patch.keys(); i.hasNext();) {
            String k=i.next();
            put(into, k, patch.opt(k));
        }
    }
    static String id() { return UUID.randomUUID().toString().replace("-", ""); }
    static long now() { return System.currentTimeMillis() / 1000; }
    static boolean oneOf(String value, String... options) {
        for (String s : options) if (s.equals(value)) return true;
        return false;
    }
    static String error(Throwable e) {
        if (e instanceof IllegalArgumentException || e instanceof IllegalStateException) {
            String value = e.getMessage();
            if (value != null && value.length() < 500 && !value.contains("/data/") && !value.contains("://"))
                return value;
        }
        if (e instanceof SecurityException) return "无法访问所选文件，请重新授权或重新选择。";
        if (e instanceof java.net.SocketTimeoutException) return "连接超时，请检查网络。";
        if (e instanceof java.io.IOException) return "无法完成读写，请检查网络、可用空间和文件权限。";
        return "无法完成操作，请重试。";
    }
}
