package io.github.russianranger.cohclientinteractive;

import java.io.IOException;
import java.io.InterruptedIOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 14.0.1: the app's storage, measured once, and removal of what the app no longer uses.
 *
 * Owner, 2026-12-07, with a storage report of 0.13.100 (59 GB, nothing removable): "I tried to
 * recover some storage but its blocked. I ultimately want the storage and the way we clean it up
 * re-worked, as it requires a full scan every time I want to remove something, remove it, it
 * only removes part of it, then repeat the process for several minutes. Please make it more
 * intuitive where I can select multiple blocks after a singular scan and remove the old data."
 *
 * What was wrong (StorageAudit): one folder it could not open ended the scan and switched
 * removal off for everything (the report: errno 13 at rootfs/opt/coh-navigation in an older
 * runtime, a mount point folder without permissions; every scan since the navigation maps
 * came); removal scanned everything again before and after, three walks of 1.1 million entries
 * for one category; one unexpected entry stopped a removal part way; and what had grown the most
 * (38 of 59 GB under client/state) was never offered: the server folders every session leaves,
 * server programs of earlier app versions, and server data copies no session uses any more.
 *
 * Here: scan() walks the app's files once. A folder that cannot be opened is given its owner's
 * permissions back and tried again; if it still cannot be read it is noted and the scan goes
 * on. The result lists items to tick, each with what it frees, and what is kept. remove()
 * takes the ticked items of that one scan, checks each folder is still the one measured, and
 * deletes it whole, going on past anything that fails and saying what did; it does not scan
 * again, and the plan it returns is the old one without what is gone.
 *
 * Only these are ever offered, by exact name (nothing else under client/state can be reached):
 *   m2/runtime-ID                              a runtime other than the current one
 *   m2/downloads/...tar.gz                     the two downloaded runtime archives
 *   client/reports/RUN                         reports older than the newest three
 *   client/state/client-evidence-SESSION       a finished session's screenshots (in its report)
 *   client/state/diagnostic/
 *     local-login-server-SESSION[-zones|-atlas-park|-kings-row], armport-client-SESSION,
 *     armport-native-SESSION, gpu-profile-SESSION-N     a finished session's own folders
 *     character-map-payload-KEY, character-map-pending-KEY   server programs of other versions
 *     character-server-data-KEY[-SESSION] and its pointer    server data no recent session used
 *     gpu-probe-prefix-KEY-ID        a Wine folder of the graphics check that its record no longer names
 *                                    (14.0.20; the check removes these itself at each launch, this is the second line)
 * Never offered: the current runtime, the saved game (android-local-login), imported game data,
 * the asset and navigation packs, the Wine prefix, the client's caches, the newest two sessions'
 * folders, and a session folder that still holds server data a kept copy has lent to it.
 * Everything removed here is made again when it is needed; a launch after may take longer once.
 *
 * No Android classes: the file system comes through Fs, so the rules run in desktop tests.
 */
public final class StorageSweep {
    private StorageSweep() {}
    public enum Kind { FILE, DIRECTORY, SYMLINK, OTHER }
    public static final class Entry {
        public final Kind kind;
        public final long device, inode, links, size, allocated, modifiedMs;
        public Entry(Kind kind, long device, long inode, long links, long size, long allocated, long modifiedMs) {
            this.kind = kind; this.device = device; this.inode = inode; this.links = links;
            this.size = size; this.allocated = allocated; this.modifiedMs = modifiedMs;
        }
    }
    /** Paths are relative to the app's files folder, "" is that folder. Nothing here follows a link. */
    public interface Fs {
        /** null when there is nothing at the path. */
        Entry stat(String path) throws IOException;
        List<String> list(String path) throws IOException;
        /** A small regular file's bytes; null when it is missing, not a file, or larger than limit. */
        byte[] read(String path, int limit) throws IOException;
        /** Give the owner read, write and search on a folder of the app's own; false when that failed. */
        boolean open(String path);
        /** Unlink a file or a link, or remove an empty folder. */
        void delete(String path, boolean directory) throws IOException;
        long now();
    }
    /** Called at most about once a second; throwing InterruptedIOException stops the work. */
    public interface Progress { void update(String phase, long entries, String path) throws IOException; }

    public static final int MAX_ITEMS = 64, MAX_ROOTS = 4096, MAX_NOTES = 24, MARKER_LIMIT = 9 * 1024 * 1024;
    /** Sessions whose folders always stay (the newest), and how many recent sessions keep a server data copy in use. */
    public static final int KEPT_SESSIONS = 2, RECENT_SESSIONS = 3;
    static final long RECENT_MARGIN_MS = 10 * 60 * 1000L, PROGRESS_MS = 1000;
    static final String STATE = "client/state", ROOT = "client/state/diagnostic";
    private static final String HEX32 = "[0-9a-f]{32}";
    static final Pattern RUNTIME = Pattern.compile("runtime-[0-9a-f]{16}"),
            DOWNLOAD = Pattern.compile("(?:base|wine|database environment|Windows runtime)-[0-9a-f]{64}\\.tar\\.gz(?:\\.part)?"),
            RUN = Pattern.compile("[0-9]{13}-[0-9a-f]{12}"),
            EVIDENCE = Pattern.compile("client-evidence-(" + HEX32 + ")"),
            SESSION_FOLDER = Pattern.compile("(?:local-login-server-(" + HEX32 + ")(?:-zones|-atlas-park|-kings-row)?"
                    + "|armport-client-(" + HEX32 + ")|armport-native-(" + HEX32 + ")|gpu-profile-(" + HEX32 + ")-[1-4])"),
            SESSION_BASE = Pattern.compile("local-login-server-(" + HEX32 + ")"),
            PAYLOAD = Pattern.compile("character-map-payload-[0-9a-f]{16}"),
            PAYLOAD_PENDING = Pattern.compile("character-map-pending-[0-9a-f]{16}"),
            GENERATION = Pattern.compile("character-server-data-[0-9a-f]{24}(?:-" + HEX32 + ")?"),
            POINTER = Pattern.compile("character-server-data-[0-9a-f]{24}\\.json(?:-invalid-" + HEX32 + ")?"),
            LENT_TO = Pattern.compile("\"session_id\"\\s*:\\s*\"(" + HEX32 + ")\""),
            LENT = Pattern.compile("\"status\"\\s*:\\s*\"checked_out\""),
            POINTS_TO = Pattern.compile("\"generation\"\\s*:\\s*\"(character-server-data-[0-9a-f]{24}(?:-" + HEX32 + ")?)\""),
            // 14.0.20. Thor, 2026-12-07: seven of these, 970 MB each, in no item and under no kept label.
            GPU_PREFIX = Pattern.compile("gpu-probe-prefix-[0-9a-f]{24}-" + HEX32),
            GPU_RECORD = Pattern.compile("gpu-probe-prefix-[0-9a-f]{24}\\.json"),
            GPU_NAMES = Pattern.compile("\"prefix\"\\s*:\\s*\"(gpu-probe-prefix-[0-9a-f]{24}-" + HEX32 + ")\"");

    /** One thing that can be ticked: its folders and files, and what removing it frees. */
    public static final class Item {
        public final String id, title, detail;
        public final List<String> roots;
        /** Storage freed by removing this item alone (a file shared with something kept is not counted). */
        public final long bytes, entries;
        public final boolean suggested;
        final Map<String, long[]> identities;      // root -> {device, inode}
        Item(String id, String title, String detail, List<String> roots, long bytes, long entries, boolean suggested,
                Map<String, long[]> identities) {
            this.id = id; this.title = title; this.detail = detail;
            this.roots = Collections.unmodifiableList(new ArrayList<>(roots));
            this.bytes = bytes; this.entries = entries; this.suggested = suggested; this.identities = identities;
        }
    }
    public static final class Plan {
        public final String id, currentRuntime;
        public final long scannedMs, durationMs, totalBytes, entries;
        public final List<Item> items;
        /** What stays, by area, largest first: label and bytes. */
        public final Map<String, Long> kept;
        /** The largest kept folders of the session area, for a support report: name and bytes. */
        public final Map<String, Long> largestKept;
        public final List<String> notes;
        Plan(String id, String currentRuntime, long scannedMs, long durationMs, long totalBytes, long entries,
                List<Item> items, Map<String, Long> kept, Map<String, Long> largestKept, List<String> notes) {
            this.id = id; this.currentRuntime = currentRuntime; this.scannedMs = scannedMs; this.durationMs = durationMs;
            this.totalBytes = totalBytes; this.entries = entries;
            this.items = Collections.unmodifiableList(new ArrayList<>(items));
            this.kept = Collections.unmodifiableMap(new LinkedHashMap<>(kept));
            this.largestKept = Collections.unmodifiableMap(new LinkedHashMap<>(largestKept));
            this.notes = Collections.unmodifiableList(new ArrayList<>(notes));
        }
        public long removableBytes() { long sum = 0; for (Item item : items) sum += item.bytes; return sum; }
        public Item item(String id) { for (Item item : items) if (item.id.equals(id)) return item; return null; }
        public String toJson() { return encode(map(this)); }
    }
    public static final class Result {
        public final Plan plan;
        public final long removedBytes, removedEntries;
        public final List<String> removedItems, failures;
        public final boolean cancelled;
        Result(Plan plan, long bytes, long entries, List<String> removed, List<String> failures, boolean cancelled) {
            this.plan = plan; removedBytes = bytes; removedEntries = entries;
            removedItems = Collections.unmodifiableList(new ArrayList<>(removed));
            this.failures = Collections.unmodifiableList(new ArrayList<>(failures)); this.cancelled = cancelled;
        }
        public String toJson() {
            Map<String, Object> value = new LinkedHashMap<>();
            value.put("format", 1); value.put("scope", "app_private_storage_removal");
            value.put("removed_bytes", removedBytes); value.put("removed_entries", removedEntries);
            value.put("removed_items", removedItems); value.put("failures", failures); value.put("cancelled", cancelled);
            value.put("after", map(plan));
            return encode(value);
        }
    }

    // ---- scan ----------------------------------------------------------------------------------
    private static final class Draft {
        final String id, detail; final boolean suggested;
        String title;
        final List<String> roots = new ArrayList<>();
        final Map<String, long[]> identities = new HashMap<>();
        long bytes, entries;
        Draft(String id, String title, String detail, boolean suggested) { this.id = id; this.title = title; this.detail = detail; this.suggested = suggested; }
        // A title that counts its entries is set once they are known.
    }
    /** Files with several names (hard links): counted once, and freed only when every name goes with one item. */
    private static final class Shared {
        // owner: the draft that holds every name seen so far, null once a name is kept or in another draft.
        Draft owner; long seen, allocated; final long links; boolean mixed;
        Shared(long links) { this.links = links; }
    }
    private static final class Scan {
        final Fs fs; final Progress progress; final long started;
        final Map<String, Draft> owners = new HashMap<>();          // root path -> its item
        final Map<String, Long> areas = new LinkedHashMap<>(), sessionArea = new HashMap<>();
        final Map<Long, Shared> shared = new HashMap<>();
        final List<String> notes = new ArrayList<>();
        long total, entries, nextProgress; boolean sharedFull;
        Scan(Fs fs, Progress progress) { this.fs = fs; this.progress = progress; started = fs.now(); }
        void note(String text) { if (notes.size() < MAX_NOTES && !notes.contains(text)) notes.add(text); }
        void tick(String phase, String path) throws IOException {
            long now = fs.now();
            if (now >= nextProgress) { nextProgress = now + PROGRESS_MS; if (progress != null) progress.update(phase, entries, path); }
        }
        List<String> names(String path) {
            try { return fs.list(path); }
            catch (IOException denied) {
                // The fault that stopped every scan since the navigation maps came: a folder of our own without its owner's permissions.
                if (fs.open(path)) try { return fs.list(path); } catch (IOException again) { /* noted below */ }
                note("Could not read " + shortPath(path) + " (" + message(denied) + "); what is inside it is not counted");
                return Collections.emptyList();
            }
        }
        void walk(String path, String area, Draft owner, String sessionChild) throws IOException {
            Entry entry;
            try { entry = fs.stat(path); } catch (IOException failed) { note("Could not inspect " + shortPath(path)); return; }
            if (entry == null) return;
            entries++;
            if ((entries & 255) == 0) tick("Measuring", path);
            Draft mine = owners.containsKey(path) ? owners.get(path) : owner;
            long counted = 0;
            if (entry.kind == Kind.FILE && entry.links > 1) {
                Long key = entry.inode * 1000003L + entry.device;
                Shared file = shared.get(key);
                if (file == null) {
                    if (shared.size() >= 400000) { sharedFull = true; counted = entry.allocated / Math.max(1, entry.links); }
                    else { file = new Shared(entry.links); file.owner = mine; file.allocated = entry.allocated; file.seen = 1; shared.put(key, file); counted = entry.allocated; }
                } else { file.seen++; if (file.owner != mine) { file.owner = null; file.mixed = true; } }
            } else {
                counted = entry.allocated;
                if (mine != null) mine.bytes += entry.allocated;
            }
            if (mine != null) mine.entries++;
            total += counted;
            areas.merge(area, counted, Long::sum);
            if (sessionChild != null) sessionArea.merge(sessionChild, counted, Long::sum);
            if (entry.kind != Kind.DIRECTORY) return;
            for (String name : names(path)) {
                if (name == null || name.isEmpty() || name.equals(".") || name.equals("..") || name.indexOf('/') >= 0) continue;
                String child = path.isEmpty() ? name : path + "/" + name;
                walk(child, area(child, area), mine, path.equals(ROOT) ? name : sessionChild);
            }
        }
    }
    private static String area(String path, String inherited) {
        switch (path) {
            case "m2": return "Runtimes and their downloads";
            case "client/reports": return "Session reports";
            case "client-import": return "Imported game data";
            case "asset-packs": case "navigation-packs": return "Asset and navigation map packs";
            case STATE: return "Wine, client caches and session output";
            case ROOT: return "Server data, server folders and caches";
            case ROOT + "/android-local-login": case ROOT + "/android-local-login.other-hero": return "Saved game (your heroes)";
            default: return inherited;
        }
    }

    /** One walk of the app's files. currentManifestSha256 names the runtime in use (its first 16 digits are its folder). */
    public static Plan scan(Fs fs, String currentManifestSha256, Progress progress) throws IOException {
        Scan scan = new Scan(fs, progress);
        Entry root = fs.stat("");
        if (root == null || root.kind != Kind.DIRECTORY) throw new IOException("The app's files folder is not there");
        String current = currentManifestSha256 != null && currentManifestSha256.matches("[0-9a-f]{64}")
                ? "runtime-" + currentManifestSha256.substring(0, 16) : null;
        List<Draft> drafts = new ArrayList<>();
        scan.tick("Looking for what can be removed", "");
        if (current == null) scan.note("The current runtime is not known; older runtimes are not offered. Run Set up / update runtime first.");
        else runtimes(scan, drafts, current);
        downloads(scan, drafts);
        reports(scan, drafts);
        sessions(scan, drafts);
        for (Draft draft : drafts) for (String path : draft.roots) scan.owners.put(path, draft);
        scan.walk("", "Other app files", null, null);
        for (Shared file : scan.shared.values()) {
            if (file.owner != null && !file.mixed && file.seen >= file.links) file.owner.bytes += file.allocated;
        }
        if (scan.sharedFull) scan.note("Very many shared files: sizes are estimates");
        List<Item> items = new ArrayList<>();
        Map<String, Long> itemBytes = new HashMap<>();
        for (Draft draft : drafts) {
            if (draft.roots.isEmpty() || items.size() >= MAX_ITEMS) continue;
            items.add(new Item(draft.id, draft.title, draft.detail, draft.roots, draft.bytes, draft.entries, draft.suggested, draft.identities));
            for (String path : draft.roots) if (path.startsWith(ROOT + "/")) itemBytes.put(path.substring(ROOT.length() + 1), 1L);
        }
        List<Map.Entry<String, Long>> largest = new ArrayList<>();
        for (Map.Entry<String, Long> entry : scan.sessionArea.entrySet()) if (!itemBytes.containsKey(entry.getKey())) largest.add(entry);
        largest.sort(Comparator.comparing((Map.Entry<String, Long> e) -> -e.getValue()).thenComparing(Map.Entry::getKey));
        Map<String, Long> largestKept = new LinkedHashMap<>();
        for (int i = 0; i < Math.min(16, largest.size()); i++) largestKept.put(largest.get(i).getKey(), largest.get(i).getValue());
        // What stays: each area less what its items would free.
        Map<String, Long> kept = new LinkedHashMap<>();
        long removable = 0; for (Item item : items) removable += item.bytes;
        List<Map.Entry<String, Long>> areas = new ArrayList<>(scan.areas.entrySet());
        areas.sort(Comparator.comparing((Map.Entry<String, Long> e) -> -e.getValue()).thenComparing(Map.Entry::getKey));
        for (Map.Entry<String, Long> entry : areas) kept.put(entry.getKey(), entry.getValue());
        kept.put("Of all that, can be removed", removable);
        long finished = fs.now();
        if (progress != null) progress.update("Measured", scan.entries, "");
        String id = Long.toHexString(scan.started) + "-" + Long.toHexString(scan.entries) + "-" + Long.toHexString(scan.total);
        return new Plan(id, current, scan.started, Math.max(0, finished - scan.started), scan.total, scan.entries, items, kept, largestKept, scan.notes);
    }
    private static boolean root(Scan scan, Draft draft, String path, Kind kind) {
        if (draft.roots.size() >= MAX_ROOTS) { scan.note("More than " + MAX_ROOTS + " entries of one kind; the rest are left for the next scan"); return false; }
        Entry entry;
        try { entry = scan.fs.stat(path); } catch (IOException failed) { return false; }
        if (entry == null || kind != null && entry.kind != kind || entry.kind == Kind.OTHER) return false;
        draft.roots.add(path); draft.identities.put(path, new long[]{entry.device, entry.inode});
        return true;
    }
    private static void runtimes(Scan scan, List<Draft> drafts, String current) {
        Entry now;
        try { now = scan.fs.stat("m2/" + current + "/ready.json"); } catch (IOException failed) { now = null; }
        boolean ready = now != null && now.kind == Kind.FILE;
        if (!ready) scan.note("The current runtime is not set up yet; older runtimes are listed but not ticked");
        List<String> names = new ArrayList<>(scan.names("m2")); Collections.sort(names);
        for (String name : names) {
            if (!RUNTIME.matcher(name).matches() || name.equals(current)) continue;
            Draft draft = new Draft("runtime:" + name, "Older runtime " + name.substring(8, 16),
                    "The Linux and Wine files of an earlier app version. The current version does not use them.", ready);
            if (root(scan, draft, "m2/" + name, Kind.DIRECTORY)) drafts.add(draft);
        }
    }
    private static void downloads(Scan scan, List<Draft> drafts) {
        Draft draft = new Draft("downloads", "Runtime download cache",
                "The two archives every runtime is unpacked from. If removed, the next Set up / update runtime downloads about 640 MB again.", false);
        List<String> names = new ArrayList<>(scan.names("m2/downloads")); Collections.sort(names);
        for (String name : names) if (DOWNLOAD.matcher(name).matches()) root(scan, draft, "m2/downloads/" + name, Kind.FILE);
        if (!draft.roots.isEmpty()) drafts.add(draft);
    }
    private static void reports(Scan scan, List<Draft> drafts) {
        List<String> runs = new ArrayList<>();
        for (String name : scan.names("client/reports")) if (RUN.matcher(name).matches()) runs.add(name);
        runs.sort(Collections.reverseOrder());
        Set<String> keep = new HashSet<>(runs.subList(0, Math.min(3, runs.size())));
        try {   // the report "Reports / export" opens first
            byte[] pointer = scan.fs.read("client/latest-report.txt", 4096);
            if (pointer != null) { Matcher named = RUN.matcher(new String(pointer, StandardCharsets.UTF_8)); while (named.find()) keep.add(named.group()); }
        } catch (IOException ignored) { }
        Draft draft = new Draft("reports", "", "Reports of earlier sessions kept in the app. Exports you saved elsewhere are not touched; the newest three stay.", true);
        for (String name : runs) if (!keep.contains(name)) root(scan, draft, "client/reports/" + name, Kind.DIRECTORY);
        draft.title = "Older session reports (" + draft.roots.size() + ")";
        if (!draft.roots.isEmpty()) drafts.add(draft);
    }
    private static String sessionOf(String name) {
        Matcher match = SESSION_FOLDER.matcher(name);
        if (!match.matches()) return null;
        for (int group = 1; group <= match.groupCount(); group++) if (match.group(group) != null) return match.group(group);
        return null;
    }
    private static void sessions(Scan scan, List<Draft> drafts) {
        Fs fs = scan.fs;
        List<String> names = new ArrayList<>(scan.names(ROOT)); Collections.sort(names);
        // Sessions, newest first, by their server folder's time.
        final Map<String, Long> when = new HashMap<>();
        Set<String> based = new HashSet<>();
        Map<String, List<String>> folders = new HashMap<>();
        for (String name : names) {
            String session = sessionOf(name);
            if (session == null) continue;
            folders.computeIfAbsent(session, key -> new ArrayList<>()).add(name);
            long modified = 0;
            try { Entry entry = fs.stat(ROOT + "/" + name); if (entry != null) modified = entry.modifiedMs; } catch (IOException ignored) { }
            // The session's server folder says when it ran; without one, the newest of its other folders.
            if (SESSION_BASE.matcher(name).matches()) { when.put(session, modified); based.add(session); }
            else if (!based.contains(session)) when.merge(session, modified, Math::max);
        }
        List<String> order = new ArrayList<>(folders.keySet());
        order.sort(Comparator.comparing((String s) -> -when.get(s)).thenComparing(s -> s));
        Set<String> newest = new HashSet<>(order.subList(0, Math.min(KEPT_SESSIONS, order.size())));
        long recent = order.size() >= RECENT_SESSIONS ? when.get(order.get(RECENT_SESSIONS - 1)) - RECENT_MARGIN_MS : Long.MIN_VALUE;

        // Server data copies: the last session that used one wrote its marker.
        Draft data = new Draft("server-data", "", "Copies of the game's server data made for earlier app versions or options. "
                + "The last three sessions did not use them. One is made again when its options are used (a longer launch, once).", true);
        Set<String> lentByKept = new HashSet<>(), lentByStale = new HashSet<>(), stale = new HashSet<>(), generations = new HashSet<>();
        for (String name : names) {
            if (!GENERATION.matcher(name).matches()) continue;
            Entry folder, marker;
            try { folder = fs.stat(ROOT + "/" + name); marker = fs.stat(ROOT + "/" + name + "/cache.json"); } catch (IOException failed) { continue; }
            if (folder == null || folder.kind != Kind.DIRECTORY) continue;
            generations.add(name);
            long used = marker != null && marker.kind == Kind.FILE ? marker.modifiedMs : folder.modifiedMs;
            Set<String> lent = new HashSet<>();
            try {
                byte[] bytes = marker == null ? null : fs.read(ROOT + "/" + name + "/cache.json", MARKER_LIMIT);
                if (bytes != null) {
                    // The marker is one JSON object; its owner is a short object near the status. Latin-1 keeps offsets and cost small.
                    String text = new String(bytes, StandardCharsets.ISO_8859_1);
                    if (LENT.matcher(text).find()) { Matcher to = LENT_TO.matcher(text); while (to.find()) lent.add(to.group(1)); }
                } else if (marker != null) lent.add("?");
            } catch (IOException unreadable) { lent.add("?"); }
            boolean old = used < recent && !lent.contains("?");
            for (String session : lent) if (newest.contains(session)) old = false;
            if (old) { stale.add(name); lentByStale.addAll(lent); root(scan, data, ROOT + "/" + name, Kind.DIRECTORY); }
            else lentByKept.addAll(lent);
        }
        for (String name : names) {
            if (!POINTER.matcher(name).matches()) continue;
            String target = null;
            try {
                byte[] bytes = fs.read(ROOT + "/" + name, 4096);
                if (bytes != null) { Matcher to = POINTS_TO.matcher(new String(bytes, StandardCharsets.UTF_8)); if (to.find()) target = to.group(1); }
            } catch (IOException ignored) { }
            // A pointer goes with the copy it names, and when it names nothing that is there.
            if (target != null && (stale.contains(target) || !generations.contains(target))) root(scan, data, ROOT + "/" + name, Kind.FILE);
        }
        // Finished sessions' own folders. One that holds data a kept copy lent out stays; one a stale copy lent to goes with that copy.
        Draft finished = new Draft("sessions", "", "What each finished session left: its copies of the server programs, its logs and its screenshots "
                + "(all of that is in the session's report). The newest two sessions stay.", true);
        int count = 0, withData = 0;
        for (String session : order) {
            if (newest.contains(session) || lentByKept.contains(session)) continue;
            Draft target = lentByStale.contains(session) ? data : finished;
            boolean any = false;
            for (String name : folders.get(session)) any |= root(scan, target, ROOT + "/" + name, Kind.DIRECTORY);
            if (any && target == finished) count++; else if (any) withData++;
        }
        Set<String> evidence = new HashSet<>();
        for (String name : scan.names(STATE)) {
            Matcher match = EVIDENCE.matcher(name);
            if (match.matches() && !newest.contains(match.group(1)) && root(scan, finished, STATE + "/" + name, Kind.DIRECTORY)) evidence.add(match.group(1));
        }
        finished.title = "Folders of finished sessions (" + Math.max(count, evidence.size()) + " sessions)";
        data.title = "Server data copies no recent session used (" + stale.size() + ")";
        if (!finished.roots.isEmpty()) drafts.add(finished);
        if (!data.roots.isEmpty()) drafts.add(data);

        // 14.0.20: the graphics check's Wine folders. Its record (one per runtime and graphics driver) names the one folder
        // a later check may use again; every other one is never used again. When a record cannot be read, none is offered.
        Draft probes = new Draft("graphics-check", "", "Wine folders the graphics check made and no longer uses (it made a new one after "
                + "every restart of the device). The one it uses stays.", true);
        Set<String> namedProbes = new HashSet<>();
        boolean recordsRead = true;
        for (String name : names) {
            if (!GPU_RECORD.matcher(name).matches()) continue;
            String target = null;
            try {
                byte[] bytes = fs.read(ROOT + "/" + name, 4096);
                if (bytes != null) { Matcher to = GPU_NAMES.matcher(new String(bytes, StandardCharsets.UTF_8)); if (to.find()) target = to.group(1); }
            } catch (IOException ignored) { }
            if (target == null) recordsRead = false; else namedProbes.add(target);
        }
        if (recordsRead) for (String name : names) {
            if (!GPU_PREFIX.matcher(name).matches() || namedProbes.contains(name)) continue;
            Entry folder;
            try { folder = fs.stat(ROOT + "/" + name); } catch (IOException failed) { continue; }
            if (folder != null && folder.kind == Kind.DIRECTORY && folder.modifiedMs < recent) root(scan, probes, ROOT + "/" + name, Kind.DIRECTORY);
        }
        probes.title = "Graphics check folders no longer used (" + probes.roots.size() + ")";
        if (!probes.roots.isEmpty()) drafts.add(probes);

        // Server programs: each app version unpacks its own; only the newest is the current one's.
        Draft programs = new Draft("server-programs", "", "The server programs unpacked for earlier app versions. The current version's stay.", true);
        String newestPayload = null; long newestTime = Long.MIN_VALUE;
        List<String> payloads = new ArrayList<>();
        for (String name : names) {
            if (PAYLOAD_PENDING.matcher(name).matches()) { root(scan, programs, ROOT + "/" + name, Kind.DIRECTORY); continue; }
            if (!PAYLOAD.matcher(name).matches()) continue;
            payloads.add(name);
            try {
                Entry entry = fs.stat(ROOT + "/" + name);
                if (entry != null && (entry.modifiedMs > newestTime || entry.modifiedMs == newestTime && (newestPayload == null || name.compareTo(newestPayload) > 0))) { newestTime = entry.modifiedMs; newestPayload = name; }
            } catch (IOException ignored) { }
        }
        for (String name : payloads) if (!name.equals(newestPayload)) root(scan, programs, ROOT + "/" + name, Kind.DIRECTORY);
        programs.title = "Server programs of earlier versions (" + programs.roots.size() + ")";
        if (!programs.roots.isEmpty()) drafts.add(programs);
    }

    // ---- removal -------------------------------------------------------------------------------
    /** Whether a path may be removed for an item of this id at all: the same exact names scan() offers. */
    static boolean allowed(String itemId, String path, String currentRuntime) {
        if (path == null || path.contains("//") || path.contains("/../") || path.startsWith("/") || path.endsWith("/..")) return false;
        int slash = path.lastIndexOf('/');
        String parent = slash < 0 ? "" : path.substring(0, slash), name = path.substring(slash + 1);
        if (itemId.startsWith("runtime:"))
            return parent.equals("m2") && RUNTIME.matcher(name).matches() && itemId.equals("runtime:" + name)
                    && currentRuntime != null && !name.equals(currentRuntime);
        switch (itemId) {
            case "downloads": return parent.equals("m2/downloads") && DOWNLOAD.matcher(name).matches();
            case "reports": return parent.equals("client/reports") && RUN.matcher(name).matches();
            case "sessions": return parent.equals(ROOT) && SESSION_FOLDER.matcher(name).matches()
                    || parent.equals(STATE) && EVIDENCE.matcher(name).matches();
            case "server-data": return parent.equals(ROOT) && (GENERATION.matcher(name).matches() || POINTER.matcher(name).matches()
                    || SESSION_FOLDER.matcher(name).matches());
            case "server-programs": return parent.equals(ROOT) && (PAYLOAD.matcher(name).matches() || PAYLOAD_PENDING.matcher(name).matches());
            case "graphics-check": return parent.equals(ROOT) && GPU_PREFIX.matcher(name).matches();
            default: return false;
        }
    }
    private static final class Removal {
        final Fs fs; final Progress progress; long bytes, entries, nextProgress; int failed;
        final List<String> failures = new ArrayList<>();
        Removal(Fs fs, Progress progress) { this.fs = fs; this.progress = progress; }
        void fail(String path, IOException why) {
            failed++;
            if (failures.size() < MAX_NOTES) failures.add(shortPath(path) + ": " + message(why));
        }
        /** Depth first, never through a link. Returns false when something under the path stayed. */
        boolean delete(String path) throws InterruptedIOException {
            Entry entry;
            try { entry = fs.stat(path); } catch (IOException failed) { fail(path, failed); return false; }
            if (entry == null) return true;
            long now = fs.now();
            if (now >= nextProgress) {
                nextProgress = now + PROGRESS_MS;
                try { if (progress != null) progress.update("Removing", entries, path); }
                catch (InterruptedIOException stop) { throw stop; }
                catch (IOException ignored) { }
            }
            boolean directory = entry.kind == Kind.DIRECTORY, clean = true;
            if (directory) {
                List<String> names;
                try { names = fs.list(path); }
                catch (IOException denied) {
                    try { if (!fs.open(path)) throw denied; names = fs.list(path); }
                    catch (IOException again) { fail(path, again); return false; }
                }
                for (String name : names) {
                    if (name == null || name.isEmpty() || name.equals(".") || name.equals("..") || name.indexOf('/') >= 0) { clean = false; continue; }
                    clean &= delete(path + "/" + name);
                }
                if (!clean) return false;       // something inside stayed: the folder stays with it
            }
            try { remove(path, directory); }
            catch (IOException failed) { fail(path, failed); return false; }
            entries++;
            if (directory || entry.links <= 1) bytes += entry.allocated;
            return true;
        }
        private void remove(String path, boolean directory) throws IOException {
            try { fs.delete(path, directory); }
            catch (IOException denied) {
                // A read-only parent (sealed server data trees are): the owner may write to it again, then once more.
                int slash = path.lastIndexOf('/');
                if (slash <= 0 || !fs.open(path.substring(0, slash))) throw denied;
                fs.delete(path, directory);
            }
        }
    }
    /**
     * Remove the ticked items of one scan. No scan before or after: each folder must still be the
     * one that was measured (same place on disk) and still be something this class may remove.
     * currentManifestSha256 is read again by the caller: a runtime that has become the current
     * one since the scan is refused.
     */
    public static Result remove(Fs fs, Plan plan, Set<String> itemIds, String currentManifestSha256, Progress progress) {
        Removal removal = new Removal(fs, progress);
        String current = currentManifestSha256 != null && currentManifestSha256.matches("[0-9a-f]{64}")
                ? "runtime-" + currentManifestSha256.substring(0, 16) : null;
        List<String> removed = new ArrayList<>();
        List<Item> remaining = new ArrayList<>();
        boolean cancelled = false;
        for (Item item : plan.items) {
            if (cancelled || itemIds == null || !itemIds.contains(item.id)) { remaining.add(item); continue; }
            List<String> left = new ArrayList<>();
            Map<String, long[]> identities = new HashMap<>();
            for (String path : item.roots) {
                if (cancelled) { left.add(path); identities.put(path, item.identities.get(path)); continue; }
                boolean gone = false;
                try {
                    long[] identity = item.identities.get(path);
                    Entry entry = fs.stat(path);
                    if (entry == null) gone = true;
                    else if (!allowed(item.id, path, current)) removal.fail(path, new IOException("not something this version removes"));
                    else if (identity == null || entry.device != identity[0] || entry.inode != identity[1]) removal.fail(path, new IOException("changed since the scan; scan again"));
                    else gone = removal.delete(path);
                } catch (InterruptedIOException stop) { cancelled = true; }
                catch (IOException failed) { removal.fail(path, failed); }
                if (!gone) { left.add(path); identities.put(path, item.identities.get(path)); }
            }
            if (left.isEmpty()) removed.add(item.id);
            else remaining.add(new Item(item.id, item.title + (cancelled ? "" : " (partly removed)"), item.detail, left, 0, 0, false, identities));
        }
        Map<String, Long> kept = new LinkedHashMap<>(plan.kept);
        long removable = 0; for (Item item : remaining) removable += item.bytes;
        kept.put("Of all that, can be removed", removable);
        List<String> notes = new ArrayList<>(plan.notes);
        if (removal.failed > removal.failures.size()) removal.failures.add((removal.failed - removal.failures.size()) + " more could not be removed");
        Plan after = new Plan(plan.id + "-" + Long.toHexString(removal.entries), plan.currentRuntime, plan.scannedMs, plan.durationMs,
                Math.max(0, plan.totalBytes - removal.bytes), Math.max(0, plan.entries - removal.entries), remaining, kept, plan.largestKept, notes);
        return new Result(after, removal.bytes, removal.entries, removed, removal.failures, cancelled);
    }

    // ---- words ---------------------------------------------------------------------------------
    public static String size(long bytes) {
        if (bytes < 1024) return bytes + " B";
        double value = bytes; String[] units = {"KB", "MB", "GB", "TB"}; int unit = -1;
        do { value /= 1024; unit++; } while (value >= 1024 && unit < units.length - 1);
        return String.format(Locale.ROOT, value >= 100 ? "%.0f %s" : "%.1f %s", value, units[unit]);
    }
    public static String summary(Plan plan) {
        return "Measured " + size(plan.totalBytes) + " in " + plan.entries + " files and folders (" + Math.max(1, plan.durationMs / 1000) + " s). "
                + (plan.items.isEmpty() ? "Nothing to remove." : size(plan.removableBytes()) + " can be removed: tick what should go.")
                + (plan.notes.isEmpty() ? "" : " " + plan.notes.size() + " note" + (plan.notes.size() == 1 ? "" : "s") + " below.");
    }
    public static String summary(Result result) {
        StringBuilder text = new StringBuilder(result.cancelled ? "Stopped. " : "");
        text.append("Removed ").append(size(result.removedBytes)).append(" (").append(result.removedEntries).append(" files and folders).");
        if (!result.failures.isEmpty()) text.append(' ').append(result.failures.size()).append(" could not be removed; they are listed below and stay offered.");
        return text.toString();
    }
    private static String shortPath(String path) {
        String safe = path.replaceAll("[\\p{Cntrl}]", "?");
        return safe.isEmpty() ? "the app's files" : safe.length() <= 96 ? safe : safe.substring(0, 44) + "..." + safe.substring(safe.length() - 49);
    }
    private static String message(Exception error) {
        String value = error.getMessage();
        return value == null ? error.getClass().getSimpleName() : value.substring(0, Math.min(160, value.length()));
    }
    private static Map<String, Object> map(Plan plan) {
        Map<String, Object> value = new LinkedHashMap<>();
        value.put("format", 2); value.put("scope", "app_private_storage_sweep"); value.put("plan_id", plan.id);
        value.put("scanned_utc_ms", plan.scannedMs); value.put("scan_ms", plan.durationMs);
        value.put("entry_count", plan.entries); value.put("allocated_bytes", plan.totalBytes); value.put("removable_bytes", plan.removableBytes());
        value.put("current_runtime", plan.currentRuntime == null ? "" : plan.currentRuntime);
        List<Object> items = new ArrayList<>();
        for (Item item : plan.items) {
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("id", item.id); row.put("title", item.title); row.put("bytes", item.bytes); row.put("entries", item.entries);
            row.put("suggested", item.suggested); row.put("roots", item.roots.size());
            row.put("first_roots", new ArrayList<>(item.roots.subList(0, Math.min(8, item.roots.size()))));
            items.add(row);
        }
        value.put("items", items); value.put("kept", new LinkedHashMap<String, Object>(plan.kept));
        value.put("largest_kept_session_area", new LinkedHashMap<String, Object>(plan.largestKept));
        value.put("notes", plan.notes);
        return value;
    }
    private static String encode(Object value) {
        if (value == null) return "null";
        if (value instanceof Boolean || value instanceof Number) return value.toString();
        if (value instanceof Map) {
            StringBuilder out = new StringBuilder("{"); boolean comma = false;
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) value).entrySet()) {
                if (comma) out.append(','); comma = true;
                out.append(encode(entry.getKey().toString())).append(':').append(encode(entry.getValue()));
            }
            return out.append('}').toString();
        }
        if (value instanceof Iterable) {
            StringBuilder out = new StringBuilder("["); boolean comma = false;
            for (Object member : (Iterable<?>) value) { if (comma) out.append(','); comma = true; out.append(encode(member)); }
            return out.append(']').toString();
        }
        StringBuilder out = new StringBuilder("\"");
        for (char c : value.toString().toCharArray()) {
            if (c == '"' || c == '\\') out.append('\\').append(c);
            else if (c < 32) out.append(String.format(Locale.ROOT, "\\u%04x", (int) c));
            else out.append(c);
        }
        return out.append('"').toString();
    }
    /** For a caller that keeps a set in the order ticked. */
    public static Set<String> ids(String... values) { return new LinkedHashSet<>(Arrays.asList(values)); }
}
