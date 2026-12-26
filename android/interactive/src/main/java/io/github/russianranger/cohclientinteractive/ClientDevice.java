package io.github.russianranger.cohclientinteractive;

import android.content.Context;
import android.os.Build;
import android.system.Os;
import android.system.OsConstants;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * What a report says about the device itself (odin3 branch).
 *
 * Until now a report named the maker, the model and the Android level. On the Thor that was
 * enough. For a second device the questions are other ones: which kernel, which memory page
 * size (the servers' x86 emulator runs on 4 KB pages only), which processor cores, which GPU,
 * and whether Android's limit on an app's child processes is switched off. Every reading is
 * taken on its own; one that fails is recorded with the name of its error and stops nothing.
 */
final class ClientDevice {
    private ClientDevice() {}

    /** The page size the guest's x86 emulator (FEX) and Wine's PE loader need. */
    static final long SUPPORTED_PAGE_BYTES = 4096;
    private static final int TEXT_LIMIT = 200, CPUINFO_LIMIT = 256 * 1024;

    static JSONObject readings(Context context) {
        JSONObject out = new JSONObject();
        put(out, "format", 1);
        put(out, "manufacturer", Build.MANUFACTURER); put(out, "model", Build.MODEL);
        put(out, "device", Build.DEVICE); put(out, "product", Build.PRODUCT);
        put(out, "board", Build.BOARD); put(out, "hardware", Build.HARDWARE);
        if (Build.VERSION.SDK_INT >= 31) {
            put(out, "soc_manufacturer", Build.SOC_MANUFACTURER); put(out, "soc_model", Build.SOC_MODEL);
        }
        put(out, "android_release", Build.VERSION.RELEASE); put(out, "android_sdk", Build.VERSION.SDK_INT);
        put(out, "security_patch", Build.VERSION.SECURITY_PATCH); put(out, "build_display", Build.DISPLAY);
        put(out, "build_fingerprint", Build.FINGERPRINT);
        try {
            android.system.StructUtsname name = Os.uname();
            put(out, "kernel_release", name.release); put(out, "kernel_version", name.version);
            put(out, "machine", name.machine);
        } catch (RuntimeException failure) { put(out, "kernel_error", failure.getClass().getSimpleName()); }
        long page = pageBytes();
        put(out, "page_bytes", page); put(out, "page_size_supported", page == SUPPORTED_PAGE_BYTES);
        try {
            String cpuinfo = readText(new File("/proc/cpuinfo"), CPUINFO_LIMIT);
            JSONArray parts = new JSONArray();
            for (String[] row : cpuParts(cpuinfo))
                parts.put(new JSONObject().put("implementer", row[0]).put("part", row[1]).put("variant", row[2])
                        .put("revision", row[3]).put("cores", Integer.parseInt(row[4])));
            out.put("cpu_parts", parts);
            out.put("cpu_features", cpuFeatures(cpuinfo));      // one long line: bounded by cpuFeatures itself
        } catch (Exception failure) { put(out, "cpu_error", failure.getClass().getSimpleName()); }
        try { put(out, "kgsl_gpu_model", readText(new File("/sys/class/kgsl/kgsl-3d0/gpu_model"), 256).trim()); }
        catch (Exception failure) { put(out, "kgsl_gpu_model_error", failure.getClass().getSimpleName()); }
        // Android 12 and later may end an app's child processes beyond 32 on the whole device; the
        // developer option "Disable child process restrictions" of Android 14 and later stores
        // "false" here. Unset means the system's own default, which this app cannot read.
        try {
            String flag = android.provider.Settings.Global.getString(context.getContentResolver(),
                    "settings_enable_monitor_phantom_procs");
            put(out, "child_process_monitor_setting", flag == null ? "unset" : flag);
        } catch (RuntimeException failure) { put(out, "child_process_monitor_error", failure.getClass().getSimpleName()); }
        try {
            android.app.ActivityManager manager = (android.app.ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
            put(out, "low_ram_device", manager.isLowRamDevice());
            if (Build.VERSION.SDK_INT >= 28) put(out, "background_restricted", manager.isBackgroundRestricted());
            android.os.PowerManager power = (android.os.PowerManager) context.getSystemService(Context.POWER_SERVICE);
            put(out, "battery_optimization_exempt", power.isIgnoringBatteryOptimizations(context.getPackageName()));
        } catch (RuntimeException failure) { put(out, "process_policy_error", failure.getClass().getSimpleName()); }
        try {
            android.hardware.display.DisplayManager manager =
                    (android.hardware.display.DisplayManager) context.getSystemService(Context.DISPLAY_SERVICE);
            JSONArray displays = new JSONArray();
            for (android.view.Display display : manager.getDisplays()) {
                if (displays.length() >= 4) break;
                android.view.Display.Mode mode = display.getMode();
                displays.put(new JSONObject().put("id", display.getDisplayId())
                        .put("width", mode.getPhysicalWidth()).put("height", mode.getPhysicalHeight())
                        .put("refresh_hz", Math.round(mode.getRefreshRate() * 100) / 100.0)
                        .put("state", display.getState()));
            }
            out.put("displays", displays);
        } catch (Exception failure) { put(out, "display_error", failure.getClass().getSimpleName()); }
        return out;
    }

    /** The system's memory page size in bytes, or -1 when it cannot be read. */
    static long pageBytes() {
        try { return Os.sysconf(OsConstants._SC_PAGESIZE); } catch (RuntimeException failure) { return -1; }
    }

    /** Null on a page size the game's servers can run on (or one that could not be read); else why not. */
    static String unsupportedReason(long pageBytes) {
        if (pageBytes <= 0 || pageBytes == SUPPORTED_PAGE_BYTES) return null;
        return "This device's system uses " + (pageBytes / 1024) + " KB memory pages. The game's servers run through"
                + " an x86 emulator that needs 4 KB pages, so the game cannot start on this system.";
    }

    /** One row per kind of core in /proc/cpuinfo: implementer, part, variant, revision, how many. */
    static List<String[]> cpuParts(String cpuinfo) {
        Map<String, Integer> counts = new LinkedHashMap<>();
        String implementer = null, part = null, variant = null, revision = null;
        boolean inBlock = false;
        for (String line : (cpuinfo + "\n\n").split("\n", -1)) {
            int colon = line.indexOf(':');
            String key = colon < 0 ? "" : line.substring(0, colon).trim(), value = colon < 0 ? "" : bounded(line.substring(colon + 1).trim(), 24);
            if (line.trim().isEmpty()) {
                if (inBlock && (implementer != null || part != null)) {
                    String id = text(implementer) + "\t" + text(part) + "\t" + text(variant) + "\t" + text(revision);
                    Integer seen = counts.get(id);
                    counts.put(id, seen == null ? 1 : seen + 1);
                }
                implementer = part = variant = revision = null; inBlock = false;
                continue;
            }
            inBlock = true;
            if (key.equals("CPU implementer")) implementer = value;
            else if (key.equals("CPU part")) part = value;
            else if (key.equals("CPU variant")) variant = value;
            else if (key.equals("CPU revision")) revision = value;
        }
        List<String[]> rows = new ArrayList<>();
        for (Map.Entry<String, Integer> entry : counts.entrySet()) {
            if (rows.size() >= 16) break;
            String[] fields = entry.getKey().split("\t", -1);
            rows.add(new String[]{fields[0], fields[1], fields[2], fields[3], String.valueOf(entry.getValue())});
        }
        return rows;
    }

    /** The first core's feature list, bounded. */
    static String cpuFeatures(String cpuinfo) {
        for (String line : cpuinfo.split("\n", -1)) {
            int colon = line.indexOf(':');
            if (colon > 0 && line.substring(0, colon).trim().equals("Features")) return bounded(line.substring(colon + 1).trim(), 900);
        }
        return "";
    }

    private static String text(String value) { return value == null ? "" : value; }
    private static String bounded(String value, int limit) {
        if (value == null) return "";
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < value.length() && out.length() < limit; i++) {
            char c = value.charAt(i);
            out.append(c >= 0x20 && c < 0x7f ? c : '?');
        }
        return out.toString();
    }
    private static String readText(File file, int limit) throws java.io.IOException {
        try (InputStream in = new FileInputStream(file)) {
            byte[] buffer = new byte[limit];
            int total = 0, count;
            while (total < limit && (count = in.read(buffer, total, limit - total)) > 0) total += count;
            return new String(buffer, 0, total, StandardCharsets.UTF_8);
        }
    }
    private static void put(JSONObject out, String key, Object value) {
        try { out.put(key, value instanceof String ? bounded((String) value, TEXT_LIMIT) : value); }
        catch (org.json.JSONException ignored) { /* A reading that cannot be stored is left out. */ }
    }
}
