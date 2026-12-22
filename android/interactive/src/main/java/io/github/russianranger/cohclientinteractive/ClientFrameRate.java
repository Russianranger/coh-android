package io.github.russianranger.cohclientinteractive;

import android.os.Build;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;

/**
 * 14.0.18: tells Android how many frames a second the game draws (60, 40 or 30).
 *
 * The app never said, so the Thor's 120 Hz upper screen had no reason to follow the game. With
 * the rate named, Android may pick a refresh rate that is a whole multiple of it (60 or 120 for
 * 60 and 30, 120 for 40), and only where it can change without a visible break
 * (Surface.setFrameRate, Android 11 and later). A hint: a refusal changes nothing, and the
 * drawing code (ClientSurface) is not touched.
 */
final class ClientFrameRate implements SurfaceHolder.Callback {
    interface Note { void note(String text); }

    private final SurfaceView view;
    private final Note note;
    private float rate;
    private String result = "not_set";

    ClientFrameRate(SurfaceView view, Note note) {
        this.view = view;
        this.note = note;
        view.getHolder().addCallback(this);
    }

    /** The rate of the session that starts now: asked at once when the surface exists, else when it is made. */
    void set(float framesPerSecond) {
        rate = framesPerSecond >= 5f && framesPerSecond <= 120f ? framesPerSecond : 0f;
        apply(view.getHolder());
    }

    String result() { return result; }

    @Override public void surfaceCreated(SurfaceHolder holder) { apply(holder); }
    @Override public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) { }
    @Override public void surfaceDestroyed(SurfaceHolder holder) { }

    private void apply(SurfaceHolder holder) {
        if (rate <= 0f) return;
        String now;
        if (Build.VERSION.SDK_INT < 30) {
            now = "android_older_than_11";
        } else {
            try {
                Surface surface = holder == null ? null : holder.getSurface();
                if (surface == null || !surface.isValid()) {
                    now = "waits_for_the_surface";
                } else {
                    surface.setFrameRate(rate, Surface.FRAME_RATE_COMPATIBILITY_FIXED_SOURCE);
                    now = "asked_" + Math.round(rate);
                }
            } catch (RuntimeException refused) {
                now = "refused_" + refused.getClass().getSimpleName();
            }
        }
        if (!now.equals(result)) {
            result = now;
            if (note != null) note.note("content_frame_rate=" + Math.round(rate) + " " + now);
        }
    }
}
