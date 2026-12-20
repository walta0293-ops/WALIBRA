package org.bleremote;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.net.wifi.WifiInfo;
import android.net.wifi.WifiManager;
import android.net.wifi.WifiNetworkSpecifier;
import android.os.Build;
import android.provider.Settings;

import java.lang.reflect.Method;

/**
 * Wi-Fi settings / status helpers for the two-phone setup.
 *
 * Android forbids silently joining a Wi-Fi network: the user must pick
 * it in the system panel or approve the local-network request dialog.
 * These helpers only open those system screens / requests and report
 * the verified state afterwards -- they never claim a connection that
 * did not actually happen.
 */
public class WifiHelper {

    /** Last local-network join outcome: "", "waiting", "ok", "failed". */
    public static String lastJoinStatus = "";

    private static boolean tryStart(Activity a, Intent i) {
        try {
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            a.startActivity(i);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    /** Open the system Wi-Fi panel/list so the user can pick & connect. */
    public static boolean openWifiSettings(Activity a) {
        if (Build.VERSION.SDK_INT >= 29) {
            if (tryStart(a, new Intent(Settings.Panel.ACTION_WIFI))) return true;
            if (tryStart(a, new Intent(Settings.Panel.ACTION_INTERNET_CONNECTIVITY))) return true;
        }
        if (tryStart(a, new Intent(Settings.ACTION_WIFI_SETTINGS))) return true;
        return tryStart(a, new Intent(Settings.ACTION_WIRELESS_SETTINGS));
    }

    /** Open hotspot/tethering settings (Receiver side). */
    public static boolean openHotspotSettings(Activity a) {
        if (tryStart(a, new Intent("android.settings.TETHER_SETTINGS"))) return true;
        if (tryStart(a, new Intent(Settings.ACTION_WIRELESS_SETTINGS))) return true;
        if (Build.VERSION.SDK_INT >= 29
                && tryStart(a, new Intent(Settings.Panel.ACTION_INTERNET_CONNECTIVITY))) return true;
        return tryStart(a, new Intent(Settings.ACTION_SETTINGS));
    }

    /**
     * Verified Wi-Fi state as "enabled|ssid|ip|hotspot":
     * enabled/hotspot are 1/0/-1(unknown), ssid may be "" when Android
     * hides it without location permission, ip is dotted IPv4 or "".
     */
    public static String wifiInfo(Context c) {
        int enabled = -1, hotspot = -1;
        String ssid = "", ip = "";
        try {
            WifiManager wm = (WifiManager) c.getApplicationContext()
                    .getSystemService(Context.WIFI_SERVICE);
            if (wm != null) {
                enabled = wm.isWifiEnabled() ? 1 : 0;
                try {
                    Method m = wm.getClass().getMethod("isWifiApEnabled");
                    hotspot = Boolean.TRUE.equals(m.invoke(wm)) ? 1 : 0;
                } catch (Exception ignored) { }
                WifiInfo info = wm.getConnectionInfo();
                if (info != null) {
                    String s = info.getSSID();
                    if (s != null) {
                        s = s.replace("\"", "").trim();
                        if (!s.isEmpty() && !"<unknown ssid>".equals(s)
                                && !"0x".equals(s)) ssid = s;
                    }
                    int v = info.getIpAddress();
                    if (v != 0) {
                        ip = (v & 0xff) + "." + ((v >> 8) & 0xff) + "."
                                + ((v >> 16) & 0xff) + "." + ((v >> 24) & 0xff);
                    }
                }
            }
        } catch (Exception ignored) { }
        return enabled + "|" + ssid + "|" + ip + "|" + hotspot;
    }

    /**
     * Ask Android (API 29+) to join a local network -- the Receiver's
     * hotspot -- with the user's approval tap in the system dialog.
     * The connection is local-only (no internet) which is exactly what
     * media upload needs; on success the process is bound to it.
     * Returns "waiting" when the dialog was shown, else an error code.
     */
    public static String requestJoin(Activity a, String ssid, String passphrase) {
        if (Build.VERSION.SDK_INT < 29) return "old_android";
        if (ssid == null || ssid.trim().isEmpty()) return "no_ssid";
        try {
            WifiNetworkSpecifier.Builder b = new WifiNetworkSpecifier.Builder()
                    .setSsid(ssid.trim());
            if (passphrase != null && !passphrase.isEmpty()) {
                b.setWpa2Passphrase(passphrase);
            }
            NetworkRequest req = new NetworkRequest.Builder()
                    .addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
                    .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                    .setNetworkSpecifier(b.build())
                    .build();
            final ConnectivityManager cm = (ConnectivityManager)
                    a.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return "no_cm";
            lastJoinStatus = "waiting";
            cm.requestNetwork(req, new ConnectivityManager.NetworkCallback() {
                @Override public void onAvailable(Network network) {
                    try { cm.bindProcessToNetwork(network); } catch (Exception ignored) { }
                    lastJoinStatus = "ok";
                }
                @Override public void onUnavailable() {
                    lastJoinStatus = "failed";
                }
            });
            return "waiting";
        } catch (Exception e) {
            lastJoinStatus = "failed";
            return "error";
        }
    }

    public static String joinStatus() {
        return lastJoinStatus == null ? "" : lastJoinStatus;
    }
}
