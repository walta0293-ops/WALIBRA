package org.bleremote;

import android.app.Activity;
import android.graphics.Matrix;
import android.graphics.SurfaceTexture;
import android.media.MediaPlayer;
import android.net.Uri;
import android.util.DisplayMetrics;
import android.view.Surface;
import android.view.TextureView;
import android.view.ViewGroup;
import android.widget.FrameLayout;

import java.util.ArrayList;
import java.util.HashMap;

/** One native video player per split-screen zone. Zones are fractions of the screen; y is measured from the bottom.
 *  TextureView (not a surface-view player) so the video composites inside the normal view
 *  hierarchy above Kivy's SDL surface on every OEM; errors are reported via MediaHelper. */
public class ZoneVideo {
    static FrameLayout root;
    static final HashMap<String, TextureView> views = new HashMap<String, TextureView>();
    static final HashMap<String, MediaPlayer> players = new HashMap<String, MediaPlayer>();
    static final HashMap<String, Float> levels = new HashMap<String, Float>();
    static final HashMap<String, Boolean> muted = new HashMap<String, Boolean>();

    static void ensureRoot(Activity a) {
        if (root == null || root.getParent() == null) {
            root = new FrameLayout(a);
            a.addContentView(root, new ViewGroup.LayoutParams(-1, -1));
        } else {
            root.bringToFront();
        }
    }

    static void applyVolume(String id) {
        MediaPlayer mp = players.get(id);
        if (mp == null) return;
        Float lv = levels.get(id);
        Boolean m = muted.get(id);
        float f = (m != null && m.booleanValue()) ? 0f : (lv == null ? 1f : lv.floatValue());
        try { mp.setVolume(f, f); } catch (Exception e) { }
    }

    static void removeOne(String id) {
        MediaPlayer mp = players.remove(id);
        if (mp != null) {
            try { mp.stop(); } catch (Exception e) { }
            try { mp.release(); } catch (Exception e) { }
        }
        levels.remove(id); muted.remove(id);
        TextureView v = views.remove(id);
        if (v == null) return;
        try { if (root != null) root.removeView(v); } catch (Exception e) { }
    }

    /** Stop and remove the video of one zone; other zones keep playing. */
    public static void stop(final Activity a, final String id) {
        a.runOnUiThread(new Runnable() {
            public void run() { removeOne(id); }
        });
    }

    /** Stop and remove every zone video. */
    public static void clear(final Activity a) {
        a.runOnUiThread(new Runnable() {
            public void run() {
                ArrayList<String> ids = new ArrayList<String>(views.keySet());
                for (int i = 0; i < ids.size(); i++) removeOne(ids.get(i));
                try {
                    if (root != null && root.getParent() != null) ((ViewGroup) root.getParent()).removeView(root);
                } catch (Exception e) { }
                root = null;
            }
        });
    }

    /** Pause / resume / restart / volume (arg 0..100) / mute / unmute the video of one zone. */
    public static void control(final Activity a, final String id, final String action, final int arg) {
        a.runOnUiThread(new Runnable() {
            public void run() {
                try {
                    MediaPlayer mp = players.get(id);
                    if (action.equals("volume")) { levels.put(id, Float.valueOf(Math.max(0, Math.min(100, arg)) / 100f)); muted.put(id, Boolean.FALSE); applyVolume(id); return; }
                    if (action.equals("mute")) { muted.put(id, Boolean.TRUE); applyVolume(id); return; }
                    if (action.equals("unmute")) { muted.put(id, Boolean.FALSE); applyVolume(id); return; }
                    if (mp == null) return;
                    if (action.equals("pause")) mp.pause();
                    else if (action.equals("resume")) mp.start();
                    else if (action.equals("restart")) { mp.seekTo(0); mp.start(); }
                } catch (Exception e) { }
            }
        });
    }

    static void fit(TextureView tv, int vw, int vh) {
        try {
            int w = tv.getWidth(), h = tv.getHeight();
            if (w <= 0 || h <= 0 || vw <= 0 || vh <= 0) return;
            float scale = Math.min((float) w / vw, (float) h / vh);
            Matrix m = new Matrix();
            m.setScale(scale * vw / w, scale * vh / h, w / 2f, h / 2f);
            tv.setTransform(m);
        } catch (Throwable ignored) {}
    }

    /** Play a video (file path, or a content:// uri when uri is not empty) inside the zone rectangle x,y,w,h. volume = 0..1. */
    public static void play(final Activity a, final String id, final String path, final String uri,
                            final float x, final float y, final float w, final float h,
                            final boolean loop, final boolean mute, final float volume) {
        a.runOnUiThread(new Runnable() {
            public void run() {
                try {
                    removeOne(id);
                    ensureRoot(a);
                    DisplayMetrics dm = a.getResources().getDisplayMetrics();
                    int pw = root.getWidth() > 0 ? root.getWidth() : dm.widthPixels;
                    int ph = root.getHeight() > 0 ? root.getHeight() : dm.heightPixels;
                    FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(
                            Math.max(1, Math.round(w * pw)), Math.max(1, Math.round(h * ph)));
                    lp.leftMargin = Math.round(x * pw);
                    lp.topMargin = Math.round((1f - y - h) * ph);
                    final TextureView tv = new TextureView(a);
                    root.addView(tv, lp);
                    views.put(id, tv);
                    levels.put(id, Float.valueOf(volume));
                    muted.put(id, Boolean.valueOf(mute));
                    MediaHelper.lastMediaError = "";
                    tv.setSurfaceTextureListener(new TextureView.SurfaceTextureListener() {
                        public void onSurfaceTextureAvailable(SurfaceTexture st, int sw, int sh) {
                            try {
                                final MediaPlayer mp = new MediaPlayer();
                                players.put(id, mp);
                                mp.setSurface(new Surface(st));
                                if (uri != null && uri.length() > 0) mp.setDataSource(a, Uri.parse(uri));
                                else mp.setDataSource(path);
                                mp.setLooping(loop);
                                mp.setOnPreparedListener(new MediaPlayer.OnPreparedListener() {
                                    public void onPrepared(MediaPlayer m) {
                                        MediaHelper.lastMediaError = "";
                                        fit(tv, m.getVideoWidth(), m.getVideoHeight());
                                        applyVolume(id);
                                        try { m.start(); } catch (Throwable e) {
                                            MediaHelper.lastMediaError = "video start: " + e;
                                        }
                                    }
                                });
                                mp.setOnVideoSizeChangedListener(new MediaPlayer.OnVideoSizeChangedListener() {
                                    public void onVideoSizeChanged(MediaPlayer m, int vw, int vh) { fit(tv, vw, vh); }
                                });
                                mp.setOnErrorListener(new MediaPlayer.OnErrorListener() {
                                    public boolean onError(MediaPlayer m, int what, int extra) {
                                        MediaHelper.lastMediaError = "video " + what + "/" + extra;
                                        removeOne(id);
                                        return true;
                                    }
                                });
                                mp.prepareAsync();
                            } catch (Throwable e) {
                                MediaHelper.lastMediaError = "video setup: " + e;
                                removeOne(id);
                            }
                        }
                        public void onSurfaceTextureSizeChanged(SurfaceTexture st, int sw, int sh) {
                            MediaPlayer mp = players.get(id);
                            if (mp != null) fit(tv, mp.getVideoWidth(), mp.getVideoHeight());
                        }
                        public boolean onSurfaceTextureDestroyed(SurfaceTexture st) {
                            MediaPlayer mp = players.remove(id);
                            if (mp != null) {
                                try { mp.release(); } catch (Throwable ignored) {}
                            }
                            return true;
                        }
                        public void onSurfaceTextureUpdated(SurfaceTexture st) {}
                    });
                } catch (Exception e) {
                    MediaHelper.lastMediaError = "video setup: " + e;
                }
            }
        });
    }
}
