package io.github.russianranger.cohclientinteractive;

import java.io.Closeable;
import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

/** A bounded local-socket RFB client. It deliberately negotiates raw true-colour only. */
public final class InteractiveRfbClient implements Closeable {
    public interface Listener {
        /** The array is a private snapshot and will never be modified by the decoder. */
        void onFrame(int[] argb, int width, int height, long sequence);
    }

    // 14.0.1. Thor 0.13.100 (export 20261207-060612): the owner chose 1280x720 in the game's own
    // options; the X display followed, and this client ended the session ("RFB framebuffer size
    // exceeds bounds: 1280x720") because it took nothing above 1024x768. The game's screen may
    // now be any size up to this one, at launch (the app's "Game screen size") or while it runs.
    public static final int MAX_WIDTH = 1920;      // ClientInput.MAX_FRAME_WIDTH
    public static final int MAX_HEIGHT = 1200;     // ClientInput.MAX_FRAME_HEIGHT
    // FramebufferUpdate's count is a U16. This client advertises no LastRect, so
    // TigerVNC counts its whole changed region into one update; fast camera turns
    // fragment that region. Thor 0.13.63 (export 20261109-154935, 176 rectangles per
    // update on average) ended its session when one update exceeded the earlier 1024
    // limit. Accept the protocol's whole range; every rectangle is still bounded by
    // the framebuffer below.
    static final int MAX_RECTS = 0xFFFF;
    private static final int MAX_TEXT = 4096;
    private static final int DESKTOP_SIZE = -223;
    private final DataInputStream input;
    private final DataOutputStream output;
    private final Listener listener;
    private volatile boolean closed;
    private boolean updatesReady;
    private int width;
    private int height;
    private int[] pixels;
    private long sequence;
    private final java.util.LinkedHashSet<Integer> heldKeys = new java.util.LinkedHashSet<>();
    private int pointerX, pointerY, pointerMask;
    private boolean pointerPositionKnown;
    private long pointerSettledAfter, keyFocusSettledAfter;
    private static final long INPUT_SETTLE_NANOS = 300_000_000L;
    private final java.util.concurrent.atomic.AtomicLong inputGeneration = new java.util.concurrent.atomic.AtomicLong();
    public static final class InputCancelledException extends IOException {
        InputCancelledException() { super("Pending input was cancelled"); }
    }
    public long inputEpoch() { return inputGeneration.get(); }
    /** Nonblocking: Finish/focus loss can cancel an already-running neutral-position delay. */
    public void cancelPendingInput() { inputGeneration.incrementAndGet(); }



    private byte[] raw;
    private java.nio.IntBuffer rawInts;
    // Written by the decoder thread only; read as diagnostics. Read time is the
    // blocking socket wait plus copy for Raw pixel bytes; convert time is the
    // pixel conversion alone.
    private volatile long readNanosSum, readNanosMax, convertNanosSum, convertNanosMax, decodedRects;
    private volatile int updateRectsMax;
    private final java.util.concurrent.atomic.AtomicBoolean totalsRetired = new java.util.concurrent.atomic.AtomicBoolean();
    /** The largest rectangle count of one accepted FramebufferUpdate. */
    public int updateRectsMax() { return updateRectsMax; }
    public long readNanosSum() { return readNanosSum; }
    public long readNanosMax() { return readNanosMax; }
    public long convertNanosSum() { return convertNanosSum; }
    public long convertNanosMax() { return convertNanosMax; }
    public long decodedRects() { return decodedRects; }
    /** True exactly once, for the caller that moves these totals into session-owned state. */
    public boolean retireTotals() { return totalsRetired.compareAndSet(false, true); }
    public boolean totalsRetired() { return totalsRetired.get(); }

    public InteractiveRfbClient(InputStream input, OutputStream output, Listener listener) {
        if (input == null || output == null || listener == null) throw new NullPointerException();
        // Raw rectangles arrive row by row. Bound read-ahead so those small
        // decoder reads do not each require a local-socket read.
        this.input = new DataInputStream(new BufferedInputStream(input, 64 * 1024));
        this.output = new DataOutputStream(output);
        this.listener = listener;
    }

    /** Blocking until cancellation, EOF, or protocol failure. Close the owning socket to cancel. */
    public void run() throws IOException {
        if (pixels != null) throw new IOException("RFB client cannot be reused");
        handshake();
        synchronized (this) {
            updatesReady = true;
            requestUpdate(false);
        }
        while (!closed) {
            int message = input.readUnsignedByte();
            switch (message) {
                case 0: readFramebufferUpdate(); break;
                case 2: break; // Bell; never make a sound in this diagnostic.
                case 3:
                    skipExactly(3);
                    skipExactly(boundedLength(input.readInt(), MAX_TEXT, "clipboard"));
                    break;
                default: throw new IOException("Unsupported RFB server message: " + message);
            }
        }
    }

    private void handshake() throws IOException {
        byte[] version = new byte[12];
        input.readFully(version);
        String banner = new String(version, StandardCharsets.US_ASCII);
        int minor;
        if ("RFB 003.008\n".equals(banner)) minor = 8;
        else if ("RFB 003.007\n".equals(banner)) minor = 7;
        else if ("RFB 003.003\n".equals(banner)) minor = 3;
        else throw new IOException("Unsupported RFB version");
        output.write(version);
        output.flush();

        if (minor == 3) {
            if (input.readInt() != 1) throw new IOException("RFB local socket requires None security");
        } else {
            int count = input.readUnsignedByte();
            if (count == 0 || count > 32) throw new IOException("Invalid RFB security-type count");
            boolean none = false;
            for (int i = 0; i < count; i++) none |= input.readUnsignedByte() == 1;
            if (!none) throw new IOException("RFB local socket requires None security");
            output.writeByte(1);
            output.flush();
            // RFB 3.7 None omits SecurityResult; RFB 3.8 always sends it.
            if (minor == 8 && input.readInt() != 0) throw new IOException("RFB security rejected");
        }
        output.writeByte(1); // Shared desktop; connection is already restricted to a local socket.
        output.flush();

        resize(input.readUnsignedShort(), input.readUnsignedShort());
        skipExactly(16); // Server pixel format is superseded below before requesting any pixels.
        skipExactly(boundedLength(input.readInt(), MAX_TEXT, "desktop name"));

        output.writeByte(0); // SetPixelFormat
        output.write(new byte[3]);
        output.writeByte(32);
        output.writeByte(24);
        output.writeByte(0); // little endian
        output.writeByte(1); // true colour
        output.writeShort(255);
        output.writeShort(255);
        output.writeShort(255);
        output.writeByte(16);
        output.writeByte(8);
        output.writeByte(0);
        output.write(new byte[3]);
        output.writeByte(2); // SetEncodings
        output.writeByte(0);
        output.writeShort(2);
        output.writeInt(0); // Raw
        output.writeInt(DESKTOP_SIZE);
        output.flush();
    }

    private static int boundedLength(int length, int limit, String label) throws IOException {
        if (length < 0 || length > limit) throw new IOException("RFB " + label + " exceeds limit");
        return length;
    }

    private synchronized void resize(int nextWidth, int nextHeight) throws IOException {
        if (nextWidth < 1 || nextHeight < 1 || nextWidth > MAX_WIDTH || nextHeight > MAX_HEIGHT)
            throw new IOException("RFB framebuffer size exceeds bounds: " + nextWidth + "x" + nextHeight);
        width = nextWidth;
        height = nextHeight;
        pixels = new int[width * height];
        java.util.Arrays.fill(pixels, 0xff000000);
    }

    private void readFramebufferUpdate() throws IOException {
        input.readUnsignedByte();
        int count = input.readUnsignedShort();
        if (count > MAX_RECTS) throw new IOException("RFB rectangle count exceeds limit");
        if (count > updateRectsMax) updateRectsMax = count;
        boolean changed = false;
        boolean resized = false;
        for (int i = 0; i < count; i++) {
            int x = input.readUnsignedShort();
            int y = input.readUnsignedShort();
            int w = input.readUnsignedShort();
            int h = input.readUnsignedShort();
            int encoding = input.readInt();
            if (encoding == DESKTOP_SIZE) {
                if (x != 0 || y != 0 || i != count - 1)
                    throw new IOException("Invalid RFB desktop-size rectangle");
                resize(w, h);
                changed = false; // The preceding old-size pixels are no longer a complete image.
                resized = true;
            } else if (encoding == 0) {
                if (w == 0 || h == 0 || x > width || y > height || w > width - x || h > height - y)
                    throw new IOException("RFB rectangle outside framebuffer");
                // One bulk read per rectangle; each 32-bit little-endian pixel
                // is B,G,R,X, so the int view is 0xXXRRGGBB and only alpha is set.
                long started = System.nanoTime();
                int bytes = w * h * 4;
                if (raw == null || raw.length < bytes) {
                    raw = new byte[bytes];
                    rawInts = java.nio.ByteBuffer.wrap(raw).order(java.nio.ByteOrder.LITTLE_ENDIAN).asIntBuffer();
                }
                // Bounded 64 KiB reads keep the socket read-ahead contract.
                for (int done = 0; done < bytes; done += Math.min(64 * 1024, bytes - done))
                    input.readFully(raw, done, Math.min(64 * 1024, bytes - done));
                long read = System.nanoTime();
                for (int yy = 0; yy < h; yy++) {
                    int offset = (y + yy) * width + x;
                    rawInts.position(yy * w);
                    rawInts.get(pixels, offset, w);
                    for (int xx = offset, end = offset + w; xx < end; xx++) pixels[xx] |= 0xff000000;
                }
                long converted = System.nanoTime();
                readNanosSum += read - started;
                readNanosMax = Math.max(readNanosMax, read - started);
                convertNanosSum += converted - read;
                convertNanosMax = Math.max(convertNanosMax, converted - read);
                decodedRects++;
                changed = true;
            } else throw new IOException("Unsupported RFB encoding: " + encoding);
        }
        if (changed) listener.onFrame(pixels.clone(), width, height, ++sequence);
        requestUpdate(!resized);
    }

    /** Request fresh server pixels even when its desktop is static.
     * Before negotiation, the mandatory initial full request supplies the refresh. */
    public synchronized void requestFullUpdate() throws IOException {
        if (updatesReady) requestUpdate(false);
    }

    private synchronized void requestUpdate(boolean incremental) throws IOException {
        if (closed) return;
        output.writeByte(3);
        output.writeByte(incremental ? 1 : 0);
        output.writeShort(0);
        output.writeShort(0);
        output.writeShort(width);
        output.writeShort(height);
        output.flush();
    }

    /** Call on the dedicated input worker, never the Android UI thread. */
    public void sendKey(int keysym, boolean down) throws IOException {
        sendKey(keysym, down, inputEpoch());
    }

    public synchronized void sendKey(int keysym, boolean down, long expectedEpoch) throws IOException {
        requireCurrentInput(expectedEpoch);
        if (keysym < 1 || keysym > 0x0110ffff) throw new IOException("Invalid input keysym");
        if (down && !heldKeys.contains(keysym) && heldKeys.size() >= 64)
            throw new IOException("Too many held keys");
        // The game's edit-field focus follows its next input/UI frame after a click.
        // Only new key-downs wait; held-key releases must never be delayed.
        if (down) awaitInputTime(keyFocusSettledAfter, expectedEpoch);
        writeKey(keysym, down);
    }

    /** One field-entry transaction; native UI frames must observe each key and modifier. */
    public synchronized void sendText(String value, boolean replace, long expectedEpoch) throws IOException {
        // Validate before releasing or writing anything. This transport also has
        // standalone users, so it repeats the public 32-character ASCII bound.
        if (value == null || value.isEmpty() || value.length() > 32)
            throw new IOException("Invalid text entry");
        for (int i = 0; i < value.length(); i++)
            if (value.charAt(i) < 32 || value.charAt(i) > 126) throw new IOException("Invalid text entry");
        requireCurrentInput(expectedEpoch);
        try {
            releaseAllInputs();
            // Also settle a modifier released above before typing into the game.
            awaitInputTime(System.nanoTime() + 120_000_000L, expectedEpoch);
            if (replace) {
                sendKey(0xffe3, true, expectedEpoch);
                awaitInputTime(System.nanoTime() + 120_000_000L, expectedEpoch);
                tapCommandKey('a', expectedEpoch);
                sendKey(0xffe3, false, expectedEpoch);
                awaitInputTime(System.nanoTime() + 120_000_000L, expectedEpoch);
            }
            for (int i = 0; i < value.length(); i++) tapCommandKey(value.charAt(i), expectedEpoch);
        } finally {
            // Cancellation between down/up must not strand Ctrl or a character.
            releaseAllInputs();
        }
    }

    /** Ordinary game logout, queued as one command so touch/key events cannot interleave. */
    public synchronized void sendSaveLogout(long expectedEpoch) throws IOException {
        sendChatCommand("/quittologin", expectedEpoch);
    }

    /** Ordinary access-zero recovery; never directly edits a character's stored position. */
    public synchronized void sendReturnToSafeGround(long expectedEpoch) throws IOException {
        sendChatCommand("/stuck", expectedEpoch);
    }

    /** Stock local task completion for the single task independently bound by the guest. */
    public synchronized void sendCompleteAcceptedTask(long expectedEpoch) throws IOException {
        sendChatCommand("/completetask 0", expectedEpoch);
    }

    /** Opens one pinned authored contact; the player still chooses and accepts the task. */
    public synchronized void sendOpenTaskContact(long expectedEpoch) throws IOException {
        sendChatCommand("/contactdialog Contacts/Atlas_Park/Matthew_Habashy.contact", expectedEpoch);
    }

    /** One paired Enter edge, including login screens; never opens or types a command. */
    public synchronized void sendEnter(long expectedEpoch) throws IOException {
        requireCurrentInput(expectedEpoch);
        tapCommandKey(0xff0d, expectedEpoch);
    }

    /** Only the fixed sidebar enum can enter this atomic chat-command route. */
    public synchronized void sendPerformanceCommand(String safeName, long expectedEpoch) throws IOException {
        final String command;
        if ("show_fps".equals(safeName)) command = "/showfps 1";
        else if ("cap_10".equals(safeName)) command = "/maxfps 10";
        else if ("cap_30".equals(safeName)) command = "/maxfps 30";
        else if ("cap_60".equals(safeName)) command = "/maxfps 60";
        else throw new IOException("Performance command is unavailable");
        sendChatCommand(command, expectedEpoch);
    }

    /**
     * Commands tab (0.13.95): /enterbase, /exitbase, or /sgcreate with a name of 3 to 32 letters,
     * digits, single spaces and hyphens. ClientCommands makes these lines; this transport also has
     * standalone users, so it repeats the rule instead of trusting its caller.
     */
    public synchronized void sendGameCommand(String line, long expectedEpoch) throws IOException {
        if (!gameCommandAllowed(line)) throw new IOException("Game command is unavailable");
        sendChatCommand(line, expectedEpoch);
    }
    /**
     * Keyboard dialog, chat mode (0.13.99): one chat line or slash command the player typed, 1 to
     * 64 printable ASCII characters, sent as Enter, the line, Enter. The player can type the same
     * into the game's chat by hand; the Commands tab's fixed lines keep their own rule below.
     */
    public synchronized void sendChatLine(String line, long expectedEpoch) throws IOException {
        if (line == null || line.length() > 64 || line.trim().isEmpty()) throw new IOException("Invalid chat line");
        for (int i = 0; i < line.length(); i++)
            if (line.charAt(i) < 32 || line.charAt(i) > 126) throw new IOException("Invalid chat line");
        try {
            sendChatCommand(line, expectedEpoch);
        } finally {
            // Cancellation between down and up must not strand a character.
            releaseAllInputs();
        }
    }
    static boolean gameCommandAllowed(String line) {
        if ("/enterbase".equals(line) || "/exitbase".equals(line) || "/bind_load".equals(line)) return true;
        // 14.0.9: "/powexec_name NAME" and "/inspexec_name NAME" (the second-screen companion). The name is
        // the game's own display name: 1 to 40 of letters, digits, single spaces and ' - : . ! & (CpAction.nameProblem).
        for (String use : new String[]{"/powexec_name ", "/inspexec_name "}) {
            if (line == null || !line.startsWith(use)) continue;
            String name = line.substring(use.length());
            if (name.isEmpty() || name.length() > 40 || name.charAt(0) == ' ' || name.charAt(name.length() - 1) == ' '
                    || name.contains("  ")) return false;
            for (int i = 0; i < name.length(); i++) {
                char c = name.charAt(i);
                if (!(c >= 'A' && c <= 'Z' || c >= 'a' && c <= 'z' || c >= '0' && c <= '9' || " '-:.!&".indexOf(c) >= 0)) return false;
            }
            return true;
        }
        // 14.0.8: "/levelup_xp <2..50>" (Commands tab, Set level), a plain number without a leading zero.
        if (line != null && line.startsWith("/levelup_xp ")) {
            String level = line.substring("/levelup_xp ".length());
            if (level.isEmpty() || level.length() > 2 || level.charAt(0) == '0') return false;
            for (int i = 0; i < level.length(); i++) if (level.charAt(i) < '0' || level.charAt(i) > '9') return false;
            int value = Integer.parseInt(level);
            return value >= 2 && value <= 50;
        }
        if (line == null || !line.startsWith("/sgcreate ")) return false;
        String name = line.substring("/sgcreate ".length());
        if (name.length() < 3 || name.length() > 32 || name.charAt(0) == ' '
                || name.charAt(name.length() - 1) == ' ' || name.contains("  ")) return false;
        for (int i = 0; i < name.length(); i++) {
            char c = name.charAt(i);
            if (!(c >= 'A' && c <= 'Z' || c >= 'a' && c <= 'z' || c >= '0' && c <= '9' || c == ' ' || c == '-')) return false;
        }
        return true;
    }

    /** Only the two prepared Atlas instance IDs are eligible. */
    public synchronized void sendMapMove(int mapId,long expectedEpoch) throws IOException {
        if(mapId!=1&&mapId!=101)throw new IOException("Zoning destination is unavailable");
        sendChatCommand("/mapmove "+mapId,expectedEpoch);
    }

    private void sendChatCommand(String command, long expectedEpoch) throws IOException {
        requireCurrentInput(expectedEpoch);
        releaseAllInputs();
        tapCommandKey(0xff0d, expectedEpoch);
        awaitInputTime(System.nanoTime() + 350_000_000L, expectedEpoch);
        for (int i = 0; i < command.length(); i++) tapCommandKey(command.charAt(i), expectedEpoch);
        tapCommandKey(0xff0d, expectedEpoch);
    }

    private void tapCommandKey(int key, long expectedEpoch) throws IOException {
        sendKey(key, true, expectedEpoch);
        awaitInputTime(System.nanoTime() + 120_000_000L, expectedEpoch);
        sendKey(key, false, expectedEpoch);
        awaitInputTime(System.nanoTime() + 120_000_000L, expectedEpoch);
    }

    private void writeKey(int keysym, boolean down) throws IOException {
        output.writeByte(4);
        output.writeByte(down ? 1 : 0);
        output.writeShort(0);
        output.writeInt(keysym);
        output.flush();
        if (down) heldKeys.add(keysym); else heldKeys.remove(keysym);
    }

    /** Coordinates clamp after resize. Any settling occurs on the existing dedicated input worker. */
    public void sendPointer(int x, int y, int mask) throws IOException {
        sendPointer(x, y, mask, inputEpoch());
    }

    public synchronized void sendPointer(int x, int y, int mask, long expectedEpoch) throws IOException {
        requireCurrentInput(expectedEpoch);
        if (mask < 0 || mask > 7) throw new IOException("Invalid pointer buttons");
        int nextX = Math.max(0, Math.min(width - 1, x));
        int nextY = Math.max(0, Math.min(height - 1, y));
        boolean moved = !pointerPositionKnown || nextX != pointerX || nextY != pointerY;
        if (pointerMask == 0 && mask != 0) {
            // CoH records click coordinates from its prior mouse poll. A warp plus
            // press in one RFB event can hit the old position, although hover updates.
            // Preposition with no buttons, then allow three 10-FPS game frames.
            if (moved) {
                writePointer(nextX, nextY, 0);
                pointerSettledAfter = System.nanoTime() + INPUT_SETTLE_NANOS;
            }
            awaitInputTime(pointerSettledAfter, expectedEpoch);
        }
        // No added wait occurs for a queued touch-up or any held-button drag.
        int previousMask = pointerMask;
        writePointer(nextX, nextY, mask);
        if (mask == 0 && moved) pointerSettledAfter = System.nanoTime() + INPUT_SETTLE_NANOS;
        if (previousMask != 0 && mask == 0) keyFocusSettledAfter = System.nanoTime() + INPUT_SETTLE_NANOS;
    }

    /** RFB wheel buttons 4 (up) and 5 (down); only this paired event may set these mask bits. */
    public static final int WHEEL_UP = 8, WHEEL_DOWN = 16;

    /** One wheel tick at the pointer: press then release button 4 or 5, keeping held buttons 1-3.
     * General pointer events stay limited to buttons 1-3 (mask 0-7). No settle wait is added. */
    public synchronized void sendWheel(int x, int y, boolean up, long expectedEpoch) throws IOException {
        requireCurrentInput(expectedEpoch);
        int nextX = Math.max(0, Math.min(width - 1, x));
        int nextY = Math.max(0, Math.min(height - 1, y));
        boolean moved = !pointerPositionKnown || nextX != pointerX || nextY != pointerY;
        int held = pointerMask & 7;
        writePointer(nextX, nextY, held | (up ? WHEEL_UP : WHEEL_DOWN));
        writePointer(nextX, nextY, held);
        // A later click at this new position still gets the usual preposition settle.
        if (held == 0 && moved) pointerSettledAfter = System.nanoTime() + INPUT_SETTLE_NANOS;
    }

    private void writePointer(int x, int y, int mask) throws IOException {
        output.writeByte(5);
        output.writeByte(mask);
        output.writeShort(x);
        output.writeShort(y);
        output.flush();
        pointerX = x; pointerY = y; pointerMask = mask; pointerPositionKnown = true;
    }

    private void requireCurrentInput(long expectedEpoch) throws IOException {
        if (inputEpoch() != expectedEpoch) throw new InputCancelledException();
        requireInputReady();
    }

    private void awaitInputTime(long deadline, long expectedEpoch) throws IOException {
        while (true) {
            requireCurrentInput(expectedEpoch);
            long remaining = deadline - System.nanoTime();
            if (deadline == 0 || remaining <= 0) return;
            long sleep = Math.min(remaining, 20_000_000L);
            try { Thread.sleep(sleep / 1_000_000L, (int) (sleep % 1_000_000L)); }
            catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                throw new InputCancelledException();
            }
        }
    }

    /** Emergency/Finish release bypasses input epochs and all settling delays. */
    public synchronized void releaseAllInputs() throws IOException {
        requireInputReady();
        for (int key : new java.util.ArrayList<>(heldKeys)) writeKey(key, false);
        if (pointerMask != 0) {
            writePointer(pointerX, pointerY, 0);
            keyFocusSettledAfter = System.nanoTime() + INPUT_SETTLE_NANOS;
        }
    }

    private void requireInputReady() throws IOException {
        if (closed || !updatesReady) throw new IOException("RFB input unavailable");
    }

    private void skipExactly(int count) throws IOException {
        byte[] scratch = new byte[Math.min(4096, count)];
        while (count > 0) {
            int amount = Math.min(scratch.length, count);
            input.readFully(scratch, 0, amount);
            count -= amount;
        }
    }

    @Override public void close() throws IOException {
        closed = true;
        cancelPendingInput();
        IOException failure = null;
        try { input.close(); } catch (IOException ex) { failure = ex; }
        try { output.close(); } catch (IOException ex) { if (failure == null) failure = ex; }
        if (failure != null) throw failure;
    }
}
