package org.bleremote;

import android.app.Activity;
import android.app.KeyguardManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.PowerManager;
import android.view.View;
import android.view.WindowManager;

/** Immersive sticky UI helper for WALIBRA Receiver kiosk presentation. */
public final class KioskHelper {
    private KioskHelper() {}
    public static void setImmersive(Activity activity, boolean enabled) {
        if (activity == null) return;
        if (enabled) {
            activity.getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            final View decor = activity.getWindow().getDecorView();
            int flags = View.SYSTEM_UI_FLAG_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION;
            decor.setSystemUiVisibility(flags);
            if (Build.VERSION.SDK_INT >= 27) {
                activity.setShowWhenLocked(true);
                activity.setTurnScreenOn(true);
            }
        } else {
            activity.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            activity.getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_VISIBLE);
        }
    }

    /**
     * Bring WALIBRA to the front as soon as the Receiver verifies the
     * Sender connection: wake the screen, show over the lock screen, and
     * reorder the existing activity to the front. A full-screen
     * notification is the fallback when Android blocks background launch.
     */
    public static void bringToFront(final Activity activity) {
        if (activity == null) return;
        activity.runOnUiThread(new Runnable() {
            public void run() {
                try {
                    PowerManager pm = (PowerManager) activity.getSystemService(Context.POWER_SERVICE);
                    if (pm != null) {
                        PowerManager.WakeLock wl = pm.newWakeLock(
                            PowerManager.SCREEN_BRIGHT_WAKE_LOCK | PowerManager.ACQUIRE_CAUSES_WAKEUP,
                            "walibra:connected");
                        wl.acquire(10000);
                    }
                } catch (Throwable t) { }
                try {
                    if (Build.VERSION.SDK_INT >= 27) {
                        activity.setShowWhenLocked(true);
                        activity.setTurnScreenOn(true);
                        KeyguardManager km = (KeyguardManager) activity.getSystemService(Context.KEYGUARD_SERVICE);
                        if (km != null) km.requestDismissKeyguard(activity, null);
                    } else {
                        activity.getWindow().addFlags(
                            WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED
                            | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
                            | WindowManager.LayoutParams.FLAG_DISMISS_KEYGUARD);
                    }
                } catch (Throwable t) { }
                try {
                    Intent i = new Intent(activity, activity.getClass());
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK
                        | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT
                        | Intent.FLAG_ACTIVITY_SINGLE_TOP);
                    activity.startActivity(i);
                } catch (Throwable t) { }
                try {
                    NotificationManager nm = (NotificationManager)
                        activity.getSystemService(Context.NOTIFICATION_SERVICE);
                    if (nm == null) return;
                    String channel = "walibra_connected";
                    if (Build.VERSION.SDK_INT >= 26) {
                        NotificationChannel ch = new NotificationChannel(
                            channel, "WALIBRA", NotificationManager.IMPORTANCE_HIGH);
                        nm.createNotificationChannel(ch);
                    }
                    Intent i = new Intent(activity, activity.getClass());
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK
                        | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT
                        | Intent.FLAG_ACTIVITY_SINGLE_TOP);
                    int flags = PendingIntent.FLAG_UPDATE_CURRENT
                        | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
                    PendingIntent pi = PendingIntent.getActivity(activity, 7, i, flags);
                    Notification.Builder b = Build.VERSION.SDK_INT >= 26
                        ? new Notification.Builder(activity, channel)
                        : new Notification.Builder(activity);
                    Notification n = b.setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
                        .setContentTitle("WALIBRA")
                        .setContentText("تم الاتصال بجهاز العرض")
                        .setCategory(Notification.CATEGORY_CALL)
                        .setPriority(Notification.PRIORITY_HIGH)
                        .setFullScreenIntent(pi, true)
                        .setContentIntent(pi)
                        .setAutoCancel(true)
                        .build();
                    nm.notify(7, n);
                } catch (Throwable t) { }
            }
        });
    }
}
