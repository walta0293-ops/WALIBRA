package org.bleremote;

import android.app.Activity;
import android.content.ContentUris;
import android.content.Context;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.Build;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.util.Size;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.TextView;
import android.view.Surface;
import android.view.TextureView;
import android.graphics.Matrix;
import android.graphics.SurfaceTexture;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.util.Collections;

/** Shared helper (Sender + Receiver): files, gallery, audio, video, network. */
public class MediaHelper {
    static MediaPlayer audio;
    public static String lastMediaError = "";
    static View videoHolder;
    static TextureView videoTexture;
    static MediaPlayer videoPlayer;
    static boolean videoPrepared = false;

    public static String getLastMediaError() { return lastMediaError == null ? "" : lastMediaError; }

    /** Codecs inside a media file, e.g. "video/avc,audio/mp4a-latm" (receiver-side check). */
    public static String probeCodec(String path) {
        android.media.MediaExtractor ex = new android.media.MediaExtractor();
        try {
            ex.setDataSource(path);
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < ex.getTrackCount(); i++) {
                String mime = ex.getTrackFormat(i).getString(android.media.MediaFormat.KEY_MIME);
                if (sb.length() > 0) sb.append(",");
                sb.append(mime);
            }
            return sb.toString();
        } catch (Throwable e) {
            return "";
        } finally {
            try { ex.release(); } catch (Throwable ignored) {}
        }
    }

    public static String localIp() {
        // Score interfaces instead of returning the first wlan/ap address:
        // with Wi-Fi Direct the reachable address is on the p2p interface
        // (usually 192.168.49.x), while wlan may hold an address on another
        // network the Sender cannot reach -- media uploads then all fail
        // even though BLE text works. Mobile-data interfaces are excluded.
        try {
            String best = "";
            int bestScore = -1;
            java.util.ArrayList<String> all = new java.util.ArrayList<String>();
            for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!ni.isUp() || ni.isLoopback()) continue;
                String n = ni.getName() == null ? "" : ni.getName().toLowerCase();
                if (n.startsWith("rmnet") || n.startsWith("ccmni") || n.startsWith("pdp")
                        || n.startsWith("clat") || n.startsWith("tun") || n.startsWith("ppp")) continue;
                int score;
                if (n.contains("p2p")) score = 100;            // Wi-Fi Direct
                else if (n.startsWith("ap") || n.startsWith("swlan") || n.contains("softap")) score = 80; // hotspot host (ap0/swlan0/ap_br_wlan0...)
                else if (n.startsWith("wlan")) score = 60;     // joined Wi-Fi / hotspot client
                else if (n.startsWith("eth") || n.startsWith("rndis") || n.startsWith("br")) score = 40; // ethernet / USB tether / bridge
                else score = 10;
                for (InetAddress a : Collections.list(ni.getInetAddresses())) {
                    if (a instanceof Inet4Address && !a.isLoopbackAddress() && !a.isLinkLocalAddress()) {
                        String ip = a.getHostAddress();
                        if (ip == null || ip.startsWith("169.254.") || ip.equals("0.0.0.0")) continue;
                        int s = score + (ip.startsWith("192.168.49.") ? 5 : 0);
                        // Zero-padded: localIps() sorts these strings, and
                        // unpadded "80=..." sorts above "100=...", which put
                        // the hotspot address ahead of Wi-Fi Direct.
                        all.add(String.format("%03d=%s", s, ip));
                        if (s > bestScore) { bestScore = s; best = ip; }
                    }
                }
            }
            lastIps = all;
            return best;
        } catch (Exception e) { return ""; }
    }

    static java.util.ArrayList<String> lastIps = new java.util.ArrayList<String>();

    /** All candidate local addresses, best first, comma separated. */
    public static String localIps() {
        localIp();
        java.util.Collections.sort(lastIps, java.util.Collections.reverseOrder());
        StringBuilder sb = new StringBuilder();
        for (String e : lastIps) {
            String ip = e.substring(e.indexOf('=') + 1);
            if (sb.indexOf(ip) < 0) {
                if (sb.length() > 0) sb.append(',');
                sb.append(ip);
            }
        }
        return sb.toString();
    }

    public static String listMedia(Context c) {
        JSONArray out = new JSONArray();
        add(c, out, MediaStore.Images.Media.EXTERNAL_CONTENT_URI, "image",
            MediaStore.Images.Media.DISPLAY_NAME, MediaStore.Images.Media.DATE_ADDED, MediaStore.Images.Media.SIZE);
        add(c, out, MediaStore.Video.Media.EXTERNAL_CONTENT_URI, "video",
            MediaStore.Video.Media.DISPLAY_NAME, MediaStore.Video.Media.DATE_ADDED, MediaStore.Video.Media.SIZE);
        add(c, out, MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, "audio",
            MediaStore.Audio.Media.DISPLAY_NAME, MediaStore.Audio.Media.DATE_ADDED, MediaStore.Audio.Media.SIZE);
        return out.toString();
    }

    static void add(Context c, JSONArray out, Uri base, String kind, String nameCol, String dateCol, String sizeCol) {
        Cursor q = null;
        try {
            q = c.getContentResolver().query(base, new String[]{"_id", nameCol, dateCol, sizeCol}, null, null, dateCol + " DESC");
            int n = 0;
            while (q != null && q.moveToNext() && n < 2000) {
                JSONObject o = new JSONObject();
                o.put("uri", ContentUris.withAppendedId(base, q.getLong(0)).toString());
                o.put("kind", kind);
                o.put("name", q.getString(1));
                o.put("date", q.getLong(2));
                o.put("size", q.isNull(3) ? 0 : q.getLong(3));
                out.put(o);
                n++;
            }
        } catch (Exception e) {
        } finally {
            if (q != null) q.close();
        }
    }

    public static byte[] thumb(Context c, String uri, int size) {
        try {
            if (Build.VERSION.SDK_INT < 29) return null;
            Bitmap b = c.getContentResolver().loadThumbnail(Uri.parse(uri), new Size(size, size), null);
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            b.compress(Bitmap.CompressFormat.JPEG, 70, bo);
            return bo.toByteArray();
        } catch (Throwable e) { return null; }
    }

    /** Copies a content:// uri into dir. Returns the saved file name, or "" on failure. */
    public static String copyUri(Context c, String uriStr, String dir) {
        try {
            Uri u = Uri.parse(uriStr);
            String name = "file_" + System.currentTimeMillis();
            Cursor q = c.getContentResolver().query(u, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null);
            if (q != null) {
                if (q.moveToFirst() && !q.isNull(0)) name = q.getString(0);
                q.close();
            }
            name = name.replaceAll("[\\\\/:*?\"<>|]", "_");
            // Some providers return a display name with no extension; players
            // guess the format by extension, so such files silently never
            // played. Append the real extension from the MIME type.
            if (name.lastIndexOf('.') < 0) {
                String mime = c.getContentResolver().getType(u);
                String ext = mime == null ? null
                        : android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(mime);
                if (ext != null && ext.length() > 0) name = name + "." + ext;
            }
            File d = new File(dir);
            d.mkdirs();
            File f = new File(d, name);
            if (f.exists()) f = new File(d, System.currentTimeMillis() + "_" + name);
            InputStream in = c.getContentResolver().openInputStream(u);
            if (in == null) return "";
            OutputStream out = new FileOutputStream(f);
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            out.close();
            in.close();
            return f.getName();
        } catch (Throwable e) { return ""; }
    }

    /** Small JPEG display copy of a photo, decoded sampled so a 12 MP photo
     *  never freezes or OOMs the live screen. Returns out path or "". */
    public static String makeThumb(String path, String out, int maxPx) {
        try {
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(path, o);
            int s = 1;
            int m = Math.max(o.outWidth, o.outHeight);
            while (m / s > maxPx * 2) s *= 2;
            BitmapFactory.Options o2 = new BitmapFactory.Options();
            o2.inSampleSize = s;
            Bitmap b = BitmapFactory.decodeFile(path, o2);
            if (b == null) return "";
            float k = Math.min(1f, (float) maxPx / Math.max(b.getWidth(), b.getHeight()));
            if (k < 1f) b = Bitmap.createScaledBitmap(b, Math.max(1, Math.round(b.getWidth() * k)),
                    Math.max(1, Math.round(b.getHeight() * k)), true);
            FileOutputStream fo = new FileOutputStream(out);
            b.compress(Bitmap.CompressFormat.JPEG, 85, fo);
            fo.close();
            return out;
        } catch (Throwable e) { return ""; }
    }

    /** Starts when ready (prepareAsync): the caller's thread (the app UI thread) is never blocked while the file is opened. */
    static void attachAudio(final MediaPlayer mp) {
        mp.setOnPreparedListener(new MediaPlayer.OnPreparedListener() {
            public void onPrepared(MediaPlayer m) { try { m.start(); } catch (Throwable t) { } }
        });
        mp.setOnErrorListener(new MediaPlayer.OnErrorListener() {
            public boolean onError(MediaPlayer m, int what, int extra) {
                lastMediaError = "audio " + what + "/" + extra;
                if (audio == m) stopAudio();
                else { try { m.release(); } catch (Throwable t) { } }
                return true;
            }
        });
    }

    public static void playAudio(String path, boolean loop) {
        lastMediaError = "";
        try {
            stopAudio();
            MediaPlayer mp = new MediaPlayer();
            audio = mp;
            mp.setDataSource(path);
            mp.setLooping(loop);
            attachAudio(mp);
            mp.prepareAsync();
        } catch (Throwable e) { stopAudio(); }
    }

    public static void stopAudio() {
        try { if (audio != null) { audio.stop(); audio.release(); } } catch (Throwable e) {}
        audio = null;
    }

    /** Play audio directly from a MediaStore/content URI without copying it. */
    public static boolean playAudioUri(Context context, String uri, boolean loop) {
        try {
            stopAudio();
            MediaPlayer mp = new MediaPlayer();
            audio = mp;
            mp.setDataSource(context, Uri.parse(uri));
            mp.setLooping(loop);
            attachAudio(mp);
            mp.prepareAsync();
            return true;
        } catch (Throwable e) {
            stopAudio();
            return false;
        }
    }

    /** Fit the video inside the TextureView keeping aspect (letterbox). */
    static void fitTexture(TextureView tv, int vw, int vh) {
        try {
            int w = tv.getWidth(), h = tv.getHeight();
            if (w <= 0 || h <= 0 || vw <= 0 || vh <= 0) return;
            float scale = Math.min((float) w / vw, (float) h / vh);
            Matrix m = new Matrix();
            m.setScale(scale * vw / w, scale * vh / h, w / 2f, h / 2f);
            tv.setTransform(m);
        } catch (Throwable ignored) {}
    }

    static void startPlayer(final Activity a, final TextureView tv, SurfaceTexture st,
                            final String path, final String uri, final boolean loop) {
        if (videoTexture == tv && videoPlayer != null) return;  // listener + isAvailable double-fire
        try {
            final MediaPlayer mp = new MediaPlayer();
            videoPlayer = mp; videoPrepared = false;
            mp.setSurface(new Surface(st));
            if (uri != null && uri.length() > 0) mp.setDataSource(a, Uri.parse(uri));
            else mp.setDataSource(path);
            mp.setLooping(loop);
            mp.setOnPreparedListener(new MediaPlayer.OnPreparedListener() {
                public void onPrepared(MediaPlayer m) {
                    lastMediaError = ""; videoPrepared = true;
                    fitTexture(tv, m.getVideoWidth(), m.getVideoHeight());
                    try { m.start(); } catch (Throwable e) { lastMediaError = "video start: " + e; }
                }
            });
            mp.setOnVideoSizeChangedListener(new MediaPlayer.OnVideoSizeChangedListener() {
                public void onVideoSizeChanged(MediaPlayer m, int w, int h) { fitTexture(tv, w, h); }
            });
            mp.setOnCompletionListener(new MediaPlayer.OnCompletionListener() {
                public void onCompletion(MediaPlayer m) {
                    if (!loop && videoPlayer == m) removeVideo();  // no black holder left covering the screen
                }
            });
            mp.setOnErrorListener(new MediaPlayer.OnErrorListener() {
                public boolean onError(MediaPlayer m, int what, int extra) {
                    lastMediaError = "video " + what + "/" + extra;
                    removeVideo();
                    return true;
                }
            });
            mp.prepareAsync();
        } catch (Throwable e) {
            lastMediaError = "video setup: " + e;
            removeVideo();
        }
    }

    static void playVideoInternal(final Activity a, final String path, final String uri,
                                  final boolean loop, final String text,
                                  final int color, final int sizeSp) {
        a.runOnUiThread(new Runnable() {
            public void run() {
                removeVideo();
                lastMediaError = "";
                FrameLayout f = new FrameLayout(a);
                f.setBackgroundColor(0xFF000000);
                // TextureView, not a surface-view player: it fights
                // Kivy's SDL surface for z-order and on some phones the video
                // simply never appears (black screen, no error). A
                // TextureView composites inside the normal view hierarchy,
                // above Kivy and below the text overlay, on every OEM.
                final TextureView tv = new TextureView(a);
                f.addView(tv, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
                if (text != null && text.length() > 0) {
                    TextView t = new TextView(a);
                    t.setText(text);
                    t.setTextColor(color);
                    t.setTextSize(sizeSp);
                    t.setGravity(Gravity.CENTER);
                    t.setPadding(24, 24, 24, 24);
                    t.setBackgroundColor(0x66000000);
                    f.addView(t, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
                }
                a.addContentView(f, new ViewGroup.LayoutParams(-1, -1));
                videoHolder = f;
                videoTexture = tv;
                tv.setSurfaceTextureListener(new TextureView.SurfaceTextureListener() {
                    public void onSurfaceTextureAvailable(SurfaceTexture st, int w, int h) {
                        startPlayer(a, tv, st, path, uri, loop);
                    }
                    public void onSurfaceTextureSizeChanged(SurfaceTexture st, int w, int h) {
                        if (videoPlayer != null) fitTexture(tv, videoPlayer.getVideoWidth(), videoPlayer.getVideoHeight());
                    }
                    public boolean onSurfaceTextureDestroyed(SurfaceTexture st) {
                        if (videoTexture == tv && videoPlayer != null) {
                            try { videoPlayer.release(); } catch (Throwable ignored) {}
                            videoPlayer = null; videoPrepared = false;
                        }
                        return true;
                    }
                    public void onSurfaceTextureUpdated(SurfaceTexture st) {}
                });
                if (tv.isAvailable()) startPlayer(a, tv, tv.getSurfaceTexture(), path, uri, loop);
            }
        });
    }

    public static void playVideo(final Activity a, final String path, final boolean loop,
                                 final String text, final int color, final int sizeSp) {
        playVideoInternal(a, path, null, loop, text, color, sizeSp);
    }

    /** Display video directly from a MediaStore/content URI without copying it. */
    public static void playVideoUri(final Activity a, final String uri, final boolean loop,
                                    final String text, final int color, final int sizeSp) {
        playVideoInternal(a, null, uri, loop, text, color, sizeSp);
    }

    static void removeVideo() {
        if (videoPlayer != null) {
            try { videoPlayer.stop(); } catch (Throwable ignored) {}
            try { videoPlayer.release(); } catch (Throwable ignored) {}
            videoPlayer = null;
        }
        videoPrepared = false;
        videoTexture = null;
        if (videoHolder != null) {
            ViewGroup p = (ViewGroup) videoHolder.getParent();
            if (p != null) p.removeView(videoHolder);
            videoHolder = null;
        }
    }

    public static void stopVideo(final Activity a) {
        a.runOnUiThread(new Runnable() { public void run() { removeVideo(); } });
    }

    /** Remote playback control. Actions: toggle, pause, resume, seek (arg = delta in ms), volume (arg = 0..100). */
    public static String control(final Activity a, final String action, final int arg) {
        try {
            if ("volume".equals(action)) {
                AudioManager am = (AudioManager) a.getSystemService(Context.AUDIO_SERVICE);
                int max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
                am.setStreamVolume(AudioManager.STREAM_MUSIC, Math.max(0, Math.min(max, Math.round(max * arg / 100f))), 0);
            } else {
                a.runOnUiThread(new Runnable() {
                    public void run() {
                        try {
                            MediaPlayer v = videoPlayer;
                            if (v != null && videoPrepared) {
                                if ("pause".equals(action)) v.pause();
                                else if ("resume".equals(action)) v.start();
                                else if ("toggle".equals(action)) { if (v.isPlaying()) v.pause(); else v.start(); }
                                else if ("seek".equals(action)) v.seekTo(Math.max(0, Math.min(v.getDuration(), v.getCurrentPosition() + arg)));
                            } else if (audio != null) {
                                if ("pause".equals(action)) audio.pause();
                                else if ("resume".equals(action)) audio.start();
                                else if ("toggle".equals(action)) { if (audio.isPlaying()) audio.pause(); else audio.start(); }
                                else if ("seek".equals(action)) audio.seekTo(Math.max(0, Math.min(audio.getDuration(), audio.getCurrentPosition() + arg)));
                            }
                        } catch (Throwable t) {}
                    }
                });
            }
        } catch (Throwable t) {}
        return status(a);
    }

    /** JSON: {kind: video|audio|none, playing, pos, dur, vol}. */
    public static String status(Context ctx) {
        JSONObject o = new JSONObject();
        try {
            MediaPlayer v = videoPlayer;
            if (v != null) { o.put("kind", "video"); o.put("playing", videoPrepared && v.isPlaying());
                o.put("pos", videoPrepared ? v.getCurrentPosition() : 0);
                o.put("dur", videoPrepared ? v.getDuration() : 0); }
            else if (audio != null) { o.put("kind", "audio"); o.put("playing", audio.isPlaying()); o.put("pos", audio.getCurrentPosition()); o.put("dur", audio.getDuration()); }
            else o.put("kind", "none");
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            o.put("vol", Math.round(100f * am.getStreamVolume(AudioManager.STREAM_MUSIC) / Math.max(1, am.getStreamMaxVolume(AudioManager.STREAM_MUSIC))));
        } catch (Throwable t) {}
        return o.toString();
    }

    public static void keepScreenOn(final Activity a) {
        a.runOnUiThread(new Runnable() {
            public void run() { a.getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); }
        });
    }
}
