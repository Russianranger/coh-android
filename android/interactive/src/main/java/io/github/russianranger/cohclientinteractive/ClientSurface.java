package io.github.russianranger.cohclientinteractive;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.os.Handler;
import android.os.Debug;
import android.os.Looper;
import android.os.SystemClock;
import android.view.PixelCopy;
import android.view.MotionEvent;
import android.view.SurfaceHolder;
import android.view.SurfaceView;

import java.io.ByteArrayOutputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;



/** Displays client frames and captures the actual Android Surface, without classifying game state. */
public final class ClientSurface extends SurfaceView implements SurfaceHolder.Callback {
    public interface Listener {
        void onCapture(Capture capture);
        void onCaptureError(String detail);
    }

    public interface InputListener {
        void onPointer(String session, int x, int y, int buttons);
        void onReleaseAll(String session);
        void onCursor(float x, float y, boolean visible);
        /** One mouse-wheel tick at the cursor (RFB button 4 up, 5 down). */
        default void onWheel(String session, int x, int y, boolean up) {}
    }

    public static final class Capture {
        public final String session;
        public final long sequence;
        public final int width, height, surfaceWidth, surfaceHeight;
        public final long capturedAtUptimeMillis;
        public final int surfaceGeneration;
        /** SHA-256 of png, which is a bounded PixelCopy screenshot including letterboxing. */
        public final String sha256;
        /** Color diversity only; this does not establish that a menu or gameplay is visible. */
        public final boolean nonUniform;
        /** This capture owns its PNG bytes; the view neither retains nor subsequently changes them. */
        public final byte[] png;
        /** Capture costs are separate from native frame timings and RFB update rate. */
        public final long pixelCopyWallMs, encodingWallMs, encodingCpuMs, presentationFreezeMs, encodeQueueWallMs;
        public final boolean encodingOnUiThread;
        public final int pendingFramesPeak, framesCoalescedDuringCopy;
        /** Presentation totals for this view up to the copied frame (main-thread render work). */
        public final long renderedFrames, renderMsSum, renderMsMax;
        public final boolean hardwareCanvas;

        private Capture(Frame frame, int sw, int sh, int generation, long capturedAt,
                String hash, boolean varied, byte[] bytes, CaptureWork work,
                long encodingWall, long encodingCpu, long encodingQueue, boolean onUiThread) {
            session = frame.session.id;
            sequence = frame.sequence;
            width = frame.width;
            height = frame.height;
            surfaceWidth = sw;
            surfaceHeight = sh;
            capturedAtUptimeMillis = capturedAt;
            surfaceGeneration = generation;
            sha256 = hash;
            nonUniform = varied;
            png = bytes;
            pixelCopyWallMs = Math.max(0, capturedAt - work.startedAt);
            presentationFreezeMs = Math.max(0, work.freezeEndedAt - work.startedAt);
            encodingWallMs = encodingWall;
            encodingCpuMs = encodingCpu;
            encodeQueueWallMs = encodingQueue;
            encodingOnUiThread = onUiThread;
            pendingFramesPeak = work.pendingFramesPeak;
            framesCoalescedDuringCopy = Math.max(0, work.framesDuringCopy - 1);
            renderedFrames = work.renderedFrames;
            renderMsSum = work.renderNanosSum / 1000000;
            renderMsMax = work.renderNanosMax / 1000000;
            hardwareCanvas = work.hardwareCanvas;
        }
    }

    private static final int CAPTURE_WIDTH = 800;
    private static final int CAPTURE_HEIGHT = 600;
    private static final int MAX_PNG_BYTES = 2 * 1024 * 1024;
    private static final long CAPTURE_INTERVAL_MS = 1000;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Paint paint = new Paint();
    private final Object pendingLock = new Object();
    // One process-wide encoder also bounds Activity recreation. A direct handoff
    // has no waiting queue. Each view's owned token prevents another PixelCopy
    // bitmap while its worker or main-thread delivery runs; idle threads retire.
    private static final ThreadPoolExecutor captureEncoder = new ThreadPoolExecutor(0, 1, 5,
            TimeUnit.SECONDS, new SynchronousQueue<>(), runnable -> {
                Thread thread = new Thread(runnable, "coh-surface-capture");
                thread.setDaemon(true);
                return thread;
            });
    private volatile Session session;
    private volatile Listener listener;
    private volatile long listenerEpoch;
    private Frame pending;
    private boolean renderPosted;
    // All remaining mutable state is confined to the main thread.
    private Frame lastFrame;
    private InputListener inputListener;
    private boolean inputEnabled, touchHeld;
    private int touchId = -1, controllerButtons;
    private int inputWidth = 800, inputHeight = 600;
    private float pointerX = 400, pointerY = 300;
    // ConsolePort mouse look (0.13.100): the pointer is parked at the middle of the game and
    // offset by the right stick (CpLook); the cursor is not drawn.
    private boolean lookParked;
    private Runnable lookTouchListener;

    private Bitmap displayed;
    // Main-thread presentation timing. Each Surface generation keeps one canvas
    // mode: a Surface that has created its hardware (HWUI) context must not be
    // locked with a software canvas (Surface.unlockCanvasAndPost dispatches to
    // that context and rejects it). lockHardwareCanvas reports failure as null
    // (SurfaceView.internalLockCanvas), so null is transient and retried; a
    // draw/post failure, or HARDWARE_NULL_LIMIT consecutive nulls, ends hardware
    // use for this view and recreates the Surface, whose next generation is
    // software from its first frame.
    private static final int HARDWARE_NULL_LIMIT = 30;
    private static final long HARDWARE_RETRY_MS = 16;
    private long renderedFrames, renderNanosSum, renderNanosMax;
    private boolean hardwareCanvasFailed, lastHardwareCanvas, surfaceUsesHardware, recreateRequested;
    private int hardwareNullLocks;
    private final Runnable hardwareRetry = this::scheduleRender;
    private boolean ready;
    private boolean capturePending;
    private CaptureWork captureWork;
    private boolean detached;
    private boolean captureTimerPosted;
    private int surfaceGeneration;
    private long nextCaptureAt;
    private final Runnable captureTimer = () -> {
        captureTimerPosted = false;
        scheduleRender();
    };

    private static final class Session {
        final String id;
        Session(String id) { this.id = id; }
    }

    private static final class Frame {
        final Session session;
        final int[] pixels;
        final int width, height;
        final long sequence;
        Frame(Session session, int[] pixels, int width, int height, long sequence) {
            this.session = session;
            this.pixels = pixels;
            this.width = width;
            this.height = height;
            this.sequence = sequence;
        }
    }

    private static final class CaptureWork {
        final Frame frame;
        final Listener target;
        final long listenerEpoch, startedAt;
        final int generation, surfaceWidth, surfaceHeight;
        final RectF content;
        final Bitmap bitmap;
        volatile boolean cancelled;
        boolean copyFinished, recycled;
        long capturedAt, freezeEndedAt, encodeRequestedAt;
        int framesDuringCopy, pendingFramesPeak;
        long renderedFrames, renderNanosSum, renderNanosMax;
        boolean hardwareCanvas;
        CaptureWork(Frame frame, Listener target, long epoch, int generation,
                int sw, int sh, RectF content, Bitmap bitmap, long startedAt) {
            this.frame = frame; this.target = target; listenerEpoch = epoch;
            this.generation = generation; surfaceWidth = sw; surfaceHeight = sh;
            this.content = content; this.bitmap = bitmap; this.startedAt = startedAt;
        }
        // PixelCopy owns the bitmap until its callback; then only the encoder owns
        // it. Cancellation invalidates delivery but never recycles under a writer.
        synchronized void recycle() {
            if (!recycled) { recycled = true; bitmap.recycle(); }
        }
    }

    public ClientSurface(Context context) {
        super(context);
        paint.setFilterBitmap(false);
        paint.setDither(false);
        getHolder().addCallback(this);
        setWillNotDraw(true);
    }

    /** Changing sessions invalidates queued frames and in-flight captures from the previous run. */
    public void setSession(String id) {
        if (id == null || !id.matches("[0-9a-f]{32}"))
            throw new IllegalArgumentException("Expected a 32-character lowercase hexadecimal session");
        final Session next;
        synchronized (pendingLock) {
            if (session != null && session.id.equals(id)) return;
            next = new Session(id);
            session = next;
            pending = null;
        }
        main.post(() -> {
            if (session != next) return;
            invalidateCapture();
            releaseInput();
            pointerX = inputWidth / 2f; pointerY = inputHeight / 2f;
            if (lastFrame != null && lastFrame.session != next) lastFrame = null;
            main.removeCallbacks(captureTimer);
            captureTimerPosted = false;
            scheduleRender();
        });
    }

    /** UI-thread release before setup/import; queued old frames cannot restore it. */
    public void clearFrames() {
        if (Looper.myLooper() != Looper.getMainLooper())
            throw new IllegalStateException("Clear client frames on the UI thread");
        releaseInput();
        invalidateCapture();
        synchronized (pendingLock) { session = null; pending = null; }
        lastFrame = null;
        main.removeCallbacks(captureTimer);
        captureTimerPosted = false;
        if (displayed != null) { displayed.recycle(); displayed = null; }
    }

    public void setCaptureListener(Listener listener) {
        synchronized (pendingLock) {
            this.listener = listener;
            listenerEpoch++;
        }
        main.post(() -> {
            if (captureWork != null && captureWork.listenerEpoch != listenerEpoch)
                invalidateCapture();
            if (this.listener == null) {
                main.removeCallbacks(captureTimer);
                captureTimerPosted = false;
            } else {
                scheduleRender();
            }
        });
    }

    /** Safe from the decoder thread. The copied frame cannot change while it is being presented. */
    public void setFrame(int[] argb, int width, int height, long sequence) {
        if (argb == null || width < 1 || height < 1 || width > InteractiveRfbClient.MAX_WIDTH
                || height > InteractiveRfbClient.MAX_HEIGHT || argb.length != width * height || sequence < 0)
            throw new IllegalArgumentException("Invalid client frame");
        synchronized (pendingLock) {
            if (session == null) return;
            pending = new Frame(session, argb.clone(), width, height, sequence);
            if (capturePending && captureWork != null) {
                if (captureWork.framesDuringCopy < Integer.MAX_VALUE) captureWork.framesDuringCopy++;
                captureWork.pendingFramesPeak = 1; // Only the newest frame is retained.
            }
        }
        scheduleRender();
    }

    /**
     * 14.0.11 (review of 14.0.10, finding 5): a frame the decoder has already copied for its
     * listeners (InteractiveRfbClient.Listener: "a private snapshot and will never be modified") is
     * presented as it is. Copying it again made a second whole image for every update the screen
     * showed: at 1280 by 720 and 60 updates a second about 210 MiB a second of extra allocation
     * (the review's desktop measurement). Only for an array nobody writes to afterwards.
     */
    public void setFrameSnapshot(int[] argb, int width, int height, long sequence) {
        if (argb == null || width < 1 || height < 1 || width > InteractiveRfbClient.MAX_WIDTH
                || height > InteractiveRfbClient.MAX_HEIGHT || argb.length != width * height || sequence < 0)
            throw new IllegalArgumentException("Invalid client frame");
        synchronized (pendingLock) {
            if (session == null) return;
            pending = new Frame(session, argb, width, height, sequence);
            if (capturePending && captureWork != null) {
                if (captureWork.framesDuringCopy < Integer.MAX_VALUE) captureWork.framesDuringCopy++;
                captureWork.pendingFramesPeak = 1; // Only the newest frame is retained.
            }
        }
        scheduleRender();
    }

    private void scheduleRender() {
        synchronized (pendingLock) {
            if (renderPosted) return;
            renderPosted = true;
        }
        main.post(this::renderLatest);
    }

    private void scheduleCapture() {
        if (!ready || detached || captureWork != null || listener == null || lastFrame == null || lastFrame.session != session
                || captureTimerPosted) return;
        captureTimerPosted = true;
        main.postAtTime(captureTimer, Math.max(SystemClock.uptimeMillis(), nextCaptureAt));
    }

    private void renderLatest() {
        final Frame frame;
        synchronized (pendingLock) {
            renderPosted = false;
            // Freeze presentation until PixelCopy completes so sequence identifies the copied frame.
            if (!ready || detached || capturePending) return;
            frame = pending != null ? pending : lastFrame;
            pending = null;
        }
        if (frame == null || frame.session != session) return;
        lastFrame = frame;
        final int generation = surfaceGeneration;
        Canvas canvas = null;
        RectF destination = null;
        int surfaceWidth = 0, surfaceHeight = 0;
        final long renderStarted = System.nanoTime();
        try {
            if (displayed == null || displayed.getWidth() != frame.width || displayed.getHeight() != frame.height) {
                if (displayed != null) displayed.recycle();
                displayed = Bitmap.createBitmap(frame.width, frame.height, Bitmap.Config.ARGB_8888);
            }
            displayed.setPixels(frame.pixels, 0, frame.width, 0, 0, frame.width, frame.height);
            lastHardwareCanvas = false;
            if (surfaceUsesHardware) {
                canvas = getHolder().lockHardwareCanvas();
                if (canvas == null) { hardwareUnavailable(); return; }
                hardwareNullLocks = 0;
                lastHardwareCanvas = true;
            } else {
                canvas = getHolder().lockCanvas();
            }
            if (canvas == null) throw new IllegalStateException("Surface canvas unavailable");
            surfaceWidth = canvas.getWidth();
            surfaceHeight = canvas.getHeight();
            if (surfaceWidth < 1 || surfaceHeight < 1) throw new IllegalStateException("Empty Surface");
            float scale = Math.min(surfaceWidth / (float) frame.width, surfaceHeight / (float) frame.height);
            float left = (surfaceWidth - frame.width * scale) * 0.5f;
            float top = (surfaceHeight - frame.height * scale) * 0.5f;
            destination = new RectF(left, top, left + frame.width * scale, top + frame.height * scale);
            canvas.drawColor(Color.BLACK);
            canvas.drawBitmap(displayed, null, destination, paint);
        } catch (RuntimeException ex) {
            if (lastHardwareCanvas) hardwareFailed("render: " + ex.getClass().getSimpleName());
            else reportError("Surface render: " + ex.getClass().getSimpleName());
            destination = null;
        } finally {
            if (canvas != null) {
                try { getHolder().unlockCanvasAndPost(canvas); }
                catch (RuntimeException ex) {
                    destination = null;
                    if (lastHardwareCanvas) hardwareFailed("post: " + ex.getClass().getSimpleName());
                    else reportError("Surface post: " + ex.getClass().getSimpleName());
                }
            }
        }
        if (destination == null) return;
        long renderNanos = System.nanoTime() - renderStarted;
        renderedFrames++;
        renderNanosSum += renderNanos;
        renderNanosMax = Math.max(renderNanosMax, renderNanos);
        if (inputWidth != frame.width || inputHeight != frame.height) {
            releaseInput();
            inputWidth = frame.width; inputHeight = frame.height;
            pointerX = Math.min(pointerX, inputWidth - 1); pointerY = Math.min(pointerY, inputHeight - 1);
        }
        updateCursor();
        if (listener == null || captureWork != null) return;
        long now = SystemClock.uptimeMillis();
        if (now < nextCaptureAt) {
            scheduleCapture();
            return;
        }
        nextCaptureAt = now + CAPTURE_INTERVAL_MS;
        // Evidence is only read from the real Android Surface, never from the RFB pixel array.
        final Bitmap captured = Bitmap.createBitmap(CAPTURE_WIDTH, CAPTURE_HEIGHT, Bitmap.Config.ARGB_8888);
        final CaptureWork work;
        synchronized (pendingLock) {
            work = new CaptureWork(frame, listener, listenerEpoch, generation,
                    surfaceWidth, surfaceHeight, destination, captured, SystemClock.uptimeMillis());
            work.renderedFrames = renderedFrames; work.renderNanosSum = renderNanosSum;
            work.renderNanosMax = renderNanosMax; work.hardwareCanvas = lastHardwareCanvas;
            captureWork = work;
            capturePending = true;
        }
        try {
            PixelCopy.request(this, captured, result -> copied(work, result), main);
        } catch (RuntimeException ex) {
            if (!work.copyFinished) {
                finishCopy(work);
                work.recycle();
                completeCapture(work, null, "PixelCopy request: " + ex.getClass().getSimpleName());
            }
        }
    }

    private boolean currentCapture(CaptureWork work) {
        return !work.cancelled && ready && !detached && work.generation == surfaceGeneration
                && work.frame.session == session && work.target != null
                && work.target == listener && work.listenerEpoch == listenerEpoch;
    }

    private void invalidateCapture() {
        synchronized (pendingLock) {
            if (captureWork != null) {
                captureWork.cancelled = true;
                if (captureWork.freezeEndedAt == 0) captureWork.freezeEndedAt = SystemClock.uptimeMillis();
            }
            capturePending = false;
        }
        scheduleRenderIfPending();
    }

    private void finishCopy(CaptureWork work) {
        synchronized (pendingLock) {
            work.copyFinished = true;
            work.capturedAt = SystemClock.uptimeMillis();
            if (work.freezeEndedAt == 0) work.freezeEndedAt = work.capturedAt;
            if (captureWork == work) capturePending = false;
        }
        // Resume the actual Surface before scan, compression and SHA-256 begin.
        scheduleRenderIfPending();
    }

    private void copied(CaptureWork work, int result) {
        if (work.copyFinished) return;
        finishCopy(work);
        if (!currentCapture(work) || result != PixelCopy.SUCCESS) {
            work.recycle();
            completeCapture(work, null, result == PixelCopy.SUCCESS ? null : "PixelCopy result " + result);
            return;
        }
        nextCaptureAt = Math.max(nextCaptureAt, work.capturedAt + CAPTURE_INTERVAL_MS);
        try {
            work.encodeRequestedAt = SystemClock.uptimeMillis();
            captureEncoder.execute(() -> encodeCapture(work));
        } catch (RuntimeException ex) {
            work.recycle();
            completeCapture(work, null, "Capture encoder: " + ex.getClass().getSimpleName());
        }
    }

    private void encodeCapture(CaptureWork work) {
        long started = SystemClock.uptimeMillis(), cpuStarted = Debug.threadCpuTimeNanos();
        boolean onUiThread = Looper.myLooper() == Looper.getMainLooper();
        Capture capture = null;
        String failure = null;
        try {
            if (work.cancelled) return;
            boolean varied = hasNonUniformContent(work.bitmap, work.content, work.surfaceWidth, work.surfaceHeight);
            BoundedPngOutput output = new BoundedPngOutput();
            if (!work.bitmap.compress(Bitmap.CompressFormat.PNG, 100, output))
                throw new IllegalStateException("PNG encoding failed");
            byte[] png = output.toByteArray();
            String hash = sha256(png);
            capture = new Capture(work.frame, work.surfaceWidth, work.surfaceHeight, work.generation,
                    work.capturedAt, hash, varied, png, work,
                    Math.max(0, SystemClock.uptimeMillis() - started),
                    Math.max(0, Debug.threadCpuTimeNanos() - cpuStarted) / 1000000,
                    Math.max(0, started - work.encodeRequestedAt), onUiThread);
        } catch (RuntimeException ex) {
            failure = "Surface capture: " + ex.getClass().getSimpleName();
        } finally {
            work.recycle();
            final Capture result = capture;
            final String error = failure;
            main.post(() -> completeCapture(work, result, error));
        }
    }

    private void completeCapture(CaptureWork work, Capture capture, String failure) {
        try {
            if (currentCapture(work)) {
                if (failure != null) work.target.onCaptureError(failure);
                else if (capture != null) work.target.onCapture(capture);
            }
        } finally {
            synchronized (pendingLock) { if (captureWork == work) captureWork = null; }
            scheduleRenderIfPending();
            scheduleCapture();
        }
    }

    private void scheduleRenderIfPending() {
        synchronized (pendingLock) {
            if (pending == null) return;
        }
        scheduleRender();
    }

    /** Ignore letterboxing: it must not make an otherwise uniform client frame look varied. */
    private static boolean hasNonUniformContent(Bitmap bitmap, RectF content, int sw, int sh) {
        int left = Math.max(0, (int) Math.ceil(content.left * bitmap.getWidth() / sw));
        int top = Math.max(0, (int) Math.ceil(content.top * bitmap.getHeight() / sh));
        int right = Math.min(bitmap.getWidth(), (int) Math.floor(content.right * bitmap.getWidth() / sw));
        int bottom = Math.min(bitmap.getHeight(), (int) Math.floor(content.bottom * bitmap.getHeight() / sh));
        boolean[] colors = new boolean[4096];
        int unique = 0, samples = 0;
        double sum = 0, sumSquares = 0;
        for (int y = top; y < bottom; y += 4) {
            for (int x = left; x < right; x += 4) {
                int pixel = bitmap.getPixel(x, y);
                int red = Color.red(pixel), green = Color.green(pixel), blue = Color.blue(pixel);
                int quantized = ((red >> 4) << 8) | ((green >> 4) << 4) | (blue >> 4);
                if (!colors[quantized]) { colors[quantized] = true; unique++; }
                int luminance = (54 * red + 183 * green + 19 * blue) >> 8;
                sum += luminance;
                sumSquares += luminance * luminance;
                samples++;
            }
        }
        if (samples == 0 || unique < 16) return false;
        double mean = sum / samples;
        double variance = Math.max(0, sumSquares / samples - mean * mean);
        return mean >= 4 && variance >= 100;
    }

    private static String sha256(byte[] bytes) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(bytes);
            char[] hex = new char[digest.length * 2];
            final char[] digits = "0123456789abcdef".toCharArray();
            for (int i = 0; i < digest.length; i++) {
                hex[i * 2] = digits[(digest[i] & 255) >>> 4];
                hex[i * 2 + 1] = digits[digest[i] & 15];
            }
            return new String(hex);
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }

    private static final class BoundedPngOutput extends ByteArrayOutputStream {
        BoundedPngOutput() { super(65536); }
        @Override public synchronized void write(int value) {
            if (count >= MAX_PNG_BYTES) throw new IllegalStateException("PNG exceeds size bound");
            super.write(value);
        }
        @Override public synchronized void write(byte[] bytes, int offset, int length) {
            if (length < 0 || length > MAX_PNG_BYTES - count)
                throw new IllegalStateException("PNG exceeds size bound");
            super.write(bytes, offset, length);
        }
    }

    /** Input methods run on the Activity/main thread. Captures remain separate from input overlays. */
    public void setInputListener(InputListener listener) { inputListener = listener; }
    public void setInputEnabled(boolean enabled) {
        if (inputEnabled && !enabled) {
            // A parked pointer rests at the middle while input is closed: an offset left behind would keep the camera turning.
            if (lookParked) lookAim(0, 0, 0);
            releaseInput();
        }
        inputEnabled = enabled;
        updateCursor();
    }
    /**
     * ConsolePort mouse look. Parked: the pointer goes to the middle of the game and the cursor
     * is no longer drawn. Free: the cursor is drawn again, at the middle, where it was held (the
     * game puts its own cursor back where it was when its look began, which is the middle too:
     * CpInput parks before it asks for the look). Not gated by setInputEnabled: the pointer must
     * reach the middle whenever the look changes.
     */
    public void setLookParked(boolean parked) {
        if (parked == lookParked) return;
        lookParked = parked;
        pointerX = inputWidth / 2; pointerY = inputHeight / 2;
        if (ready) sendPointer(); else updateCursor();
    }
    /** ConsolePort mouse look: the parked pointer's offset for the right stick's turn (-1 to 1) and the beat (0 to 3). */
    public void lookAim(float x, float y, int beat) {
        if (!lookParked || !ready) return;
        int[] point = CpLook.pointer(x, y, beat, inputWidth, inputHeight);
        if (point[0] == (int) pointerX && point[1] == (int) pointerY) return;
        pointerX = point[0]; pointerY = point[1];
        sendPointer();
    }
    /** Runs when a finger comes down on the game while the pointer is parked (the touch itself is not sent). */
    public void setLookTouchListener(Runnable listener) { lookTouchListener = listener; }
    public void movePointer(float dx, float dy) {
        if (lookParked) return;
        if (!inputEnabled || !ready || !Float.isFinite(dx) || !Float.isFinite(dy)) return;
        pointerX = Math.max(0, Math.min(inputWidth - 1, pointerX + dx));
        pointerY = Math.max(0, Math.min(inputHeight - 1, pointerY + dy));
        sendPointer();
    }
    public void setControllerButtons(int buttons) {
        if (!inputEnabled || !ready || buttons < 0 || buttons > 7) return;
        if (controllerButtons == buttons) return;
        controllerButtons = buttons;
        sendPointer();
    }
    /** Controller wheel actions: at most ten ticks per call, at the current cursor. */
    public void wheel(int amount) {
        if (!inputEnabled || !ready || amount == 0) return;
        Session selected = session;
        if (selected == null || inputListener == null) return;
        for (int i = 0; i < Math.min(10, Math.abs(amount)); i++)
            inputListener.onWheel(selected.id, (int) pointerX, (int) pointerY, amount > 0);
    }
    public void releaseInput() {
        boolean wasHeld = touchHeld || controllerButtons != 0;
        touchHeld = false; touchId = -1; controllerButtons = 0;
        Session selected = session;
        if (wasHeld && selected != null && inputListener != null)
            inputListener.onPointer(selected.id, (int) pointerX, (int) pointerY, 0);
        if (selected != null && inputListener != null) inputListener.onReleaseAll(selected.id);
        if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(false);
    }
    private void sendPointer() {
        Session selected = session;
        if (selected != null && inputListener != null)
            inputListener.onPointer(selected.id, (int) pointerX, (int) pointerY,
                    controllerButtons | (touchHeld ? 1 : 0));
        updateCursor();
    }
    private void updateCursor() {
        if (inputListener == null) return;
        float scale = Math.min(getWidth() / (float) inputWidth, getHeight() / (float) inputHeight);
        inputListener.onCursor((getWidth() - inputWidth * scale) * 0.5f + (pointerX + 0.5f) * scale,
                (getHeight() - inputHeight * scale) * 0.5f + (pointerY + 0.5f) * scale,
                inputEnabled && ready && !lookParked);
    }
    @Override public boolean onTouchEvent(MotionEvent event) {
        if (!inputEnabled || !ready) return false;
        int action = event.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN && lookParked) {
            // Mouse look has the pointer: this touch asks for the cursor (the next one is sent).
            if (lookTouchListener != null) lookTouchListener.run();
            return true;
        }
        if (action == MotionEvent.ACTION_DOWN) {
            ClientInput.Point point = ClientInput.map(event.getX(), event.getY(), getWidth(), getHeight(),
                    inputWidth, inputHeight, false);
            if (point == null) return false; // Black margins do not click a game control.
            pointerX = point.x; pointerY = point.y; touchId = event.getPointerId(0); touchHeld = true;
            if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(true);
            sendPointer(); return true;
        }
        if (touchId == -1) return false;
        if (action == MotionEvent.ACTION_CANCEL || action == MotionEvent.ACTION_POINTER_DOWN) {
            releaseInput(); return true;
        }
        int index = event.findPointerIndex(touchId);
        if (index < 0) { releaseInput(); return true; }
        ClientInput.Point point = ClientInput.map(event.getX(index), event.getY(index), getWidth(), getHeight(),
                inputWidth, inputHeight, true);
        if (point != null) { pointerX = point.x; pointerY = point.y; }
        if (action == MotionEvent.ACTION_UP || (action == MotionEvent.ACTION_POINTER_UP
                && event.getPointerId(event.getActionIndex()) == touchId)) {
            touchHeld = false; touchId = -1;
            sendPointer();
            if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(false);
            performClick(); return true;
        }
        if (action == MotionEvent.ACTION_MOVE) { sendPointer(); return true; }
        return true;
    }
    @Override public boolean performClick() { super.performClick(); return true; }
    @Override public void onWindowFocusChanged(boolean focus) {
        super.onWindowFocusChanged(focus);
        if (!focus) releaseInput();
    }

    private void hardwareUnavailable() {
        if (++hardwareNullLocks >= HARDWARE_NULL_LIMIT) {
            hardwareFailed("unavailable after " + hardwareNullLocks + " attempts");
            return;
        }
        main.removeCallbacks(hardwareRetry);
        main.postAtTime(hardwareRetry, SystemClock.uptimeMillis() + HARDWARE_RETRY_MS);
    }

    /** Ends hardware use for this view; the replacement Surface starts in software. */
    private void hardwareFailed(String detail) {
        main.removeCallbacks(hardwareRetry);
        if (!hardwareCanvasFailed) {
            hardwareCanvasFailed = true;
            reportError("Hardware canvas " + detail);
        }
        if (recreateRequested || detached) return;
        recreateRequested = true;
        // Hide first; surfaceDestroyed shows the view again once the old Surface
        // (and its HWUI context) is released, so a traversal separates the two.
        main.post(() -> { if (!detached) setVisibility(INVISIBLE); });
    }

    private void reportError(String detail) {
        Listener target = listener;
        if (target != null) target.onCaptureError(detail);
    }

    @Override public void surfaceCreated(SurfaceHolder holder) {
        ready = true;
        surfaceGeneration++;
        surfaceUsesHardware = !hardwareCanvasFailed && android.os.Build.VERSION.SDK_INT >= 26;
        hardwareNullLocks = 0;
        recreateRequested = false;
        invalidateCapture();
        scheduleRender();
    }

    @Override public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        surfaceGeneration++;
        invalidateCapture();
        scheduleRender();
    }

    @Override public void surfaceDestroyed(SurfaceHolder holder) {
        releaseInput();
        ready = false;
        main.removeCallbacks(hardwareRetry);
        if (recreateRequested && !detached) main.post(() -> { if (!detached) setVisibility(VISIBLE); });
        updateCursor();
        surfaceGeneration++;
        invalidateCapture();
        main.removeCallbacks(captureTimer);
        captureTimerPosted = false;
        if (displayed != null) {
            displayed.recycle();
            displayed = null;
        }
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        detached = false;
    }

    @Override protected void onDetachedFromWindow() {
        releaseInput();
        detached = true;
        ready = false;
        surfaceGeneration++;
        invalidateCapture();
        main.removeCallbacks(captureTimer);
        captureTimerPosted = false;
        if (displayed != null) { displayed.recycle(); displayed = null; }
        super.onDetachedFromWindow();
    }
}
