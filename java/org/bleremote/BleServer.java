package org.bleremote;

import android.bluetooth.*;
import android.bluetooth.le.*;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.ParcelUuid;
import java.util.UUID;
import java.util.concurrent.ConcurrentLinkedDeque;

/**
 * Receiver BLE server (hardened).
 * - ensureRunning() can be called repeatedly (Python watchdog): it (re)creates the GATT server and
 *   (re)starts advertising whenever Bluetooth was off at launch, was toggled, or advertising stopped.
 * - Notifications are sent one at a time (waits for onNotificationSent) so ACK fragments are not dropped.
 * - No exception can escape to a Binder thread.
 */
public class BleServer {
    static final UUID SVC = UUID.fromString("12345678-1234-5678-1234-56789abcdef0");
    static final UUID W = UUID.fromString("12345678-1234-5678-1234-56789abcdef1");
    static final UUID N = UUID.fromString("12345678-1234-5678-1234-56789abcdef2");
    static final UUID CCCD = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb");

    Context ctx; BluetoothManager mgr; BluetoothGattServer server; BluetoothDevice dev;
    BluetoothGattCharacteristic nc;
    volatile String state = "idle"; volatile int mtu = 23;
    volatile boolean serviceReady = false, advertising = false, notifying = false, notificationsEnabled = false;
    volatile String identityHex = "";
    // Manufacturer marker shared with BleClient so the Sender can still find this
    // Receiver in the tiny-advertisement fallbacks (0xFFFF = reserved/test company id).
    static final int MFR_ID = 0xFFFF;
    static final byte[] MFR_MARKER = new byte[] { 'W', 'L' };

    public void setIdentity(String hex) {
        String v = hex == null ? "" : hex;
        if (!v.equals(identityHex)) {
            identityHex = v;
            // Identity is part of the advertisement: restart it with the new value.
            synchronized (this) { if (serviceReady && dev == null) { advLevel = 0; restartAdvertising(); } }
        }
    }

    static byte[] hexBytes(String hex) {
        if (hex == null || hex.length() % 2 != 0) return new byte[0];
        byte[] out = new byte[hex.length() / 2];
        for (int i = 0; i < out.length; i++)
            out[i] = (byte) Integer.parseInt(hex.substring(i * 2, i * 2 + 2), 16);
        return out;
    }
    long notifyT = 0; int waits = 0; byte[] inFlight = null;
    BluetoothLeAdvertiser advertiser = null;
    int advLevel = 0;              // fallback level currently/last attempted
    int advGeneration = 0;         // invalidates stale callbacks
    boolean advAttempting = false; // startAdvertising sent, callback pending
    long advAttemptT = 0, advFailedT = 0;
    final Handler main = new Handler(Looper.getMainLooper());
    final ConcurrentLinkedDeque<byte[]> in = new ConcurrentLinkedDeque<>();
    final ConcurrentLinkedDeque<byte[]> outq = new ConcurrentLinkedDeque<>();

    public BleServer(Context c) {
        ctx = c;
        mgr = (BluetoothManager) c.getSystemService(Context.BLUETOOTH_SERVICE);
    }

    /** Safe to call every few seconds. */
    public synchronized void ensureRunning() {
        try {
            BluetoothAdapter ad = mgr.getAdapter();
            if (ad == null || !ad.isEnabled()) {
                state = "bt_off";
                stopAdvertising();
                if (server != null) { try { server.close(); } catch (Exception e) { } }
                server = null; serviceReady = false; advertising = false; dev = null; notifying = false; outq.clear();
                return;
            }
            if (server == null) { waits = 0; start(); return; }
            if (!serviceReady) { if (++waits > 3) { waits = 0; start(); } return; }
            waits = 0;
            if (dev == null && !advertising) {
                if (advAttempting && System.currentTimeMillis() - advAttemptT < 8000) return; // callback pending
                if (state.startsWith("adv_failed_") && System.currentTimeMillis() - advFailedT < 20000) return; // cooldown
                if (state.startsWith("adv_failed_")) advLevel = 0; // fresh cycle after cooldown
                advertise();
            }
        } catch (SecurityException e) {
            state = "perm_denied";
        } catch (Exception e) {
            state = "error";
        }
    }

    public synchronized void start() {
        try {
            BluetoothAdapter ad = mgr.getAdapter();
            if (ad == null || !ad.isEnabled()) { state = "bt_off"; return; }
            stopAdvertising();
            advLevel = 0;
            if (server != null) { try { server.close(); } catch (Exception e) { } server = null; }
            serviceReady = false; advertising = false; dev = null; notifying = false; outq.clear();
            server = mgr.openGattServer(ctx, cb);
            if (server == null) { state = "error"; return; }
            BluetoothGattService s = new BluetoothGattService(SVC, BluetoothGattService.SERVICE_TYPE_PRIMARY);
            BluetoothGattCharacteristic wc = new BluetoothGattCharacteristic(W,
                BluetoothGattCharacteristic.PROPERTY_WRITE | BluetoothGattCharacteristic.PROPERTY_WRITE_NO_RESPONSE,
                BluetoothGattCharacteristic.PERMISSION_WRITE);
            nc = new BluetoothGattCharacteristic(N, BluetoothGattCharacteristic.PROPERTY_NOTIFY, 0);
            nc.addDescriptor(new BluetoothGattDescriptor(CCCD,
                BluetoothGattDescriptor.PERMISSION_READ | BluetoothGattDescriptor.PERMISSION_WRITE));
            s.addCharacteristic(wc); s.addCharacteristic(nc);
            state = "starting";
            if (!server.addService(s)) state = "error";
        } catch (SecurityException e) {
            state = "perm_denied";
        } catch (Exception e) {
            state = "error";
        }
    }

    /** Stop any running/pending advertisement so a new one never collides with it. */
    synchronized void stopAdvertising() {
        advGeneration++;
        advAttempting = false;
        advertising = false;
        BluetoothLeAdvertiser adv = advertiser;
        advertiser = null;
        if (adv != null) { try { adv.stopAdvertising(advCb); } catch (Exception e) { } }
    }

    synchronized void restartAdvertising() {
        stopAdvertising();
        advertise();
    }

    final AdvertiseCallback advCb = new AdvertiseCallback() {
        @Override public void onStartSuccess(AdvertiseSettings s) {
            synchronized (BleServer.this) {
                advAttempting = false; advertising = true;
                if (dev == null) state = "advertising";
            }
        }
        @Override public void onStartFailure(int e) {
            final int next;
            synchronized (BleServer.this) {
                advAttempting = false;
                if (e == AdvertiseCallback.ADVERTISE_FAILED_ALREADY_STARTED) {
                    advertising = true;
                    if (dev == null) state = "advertising";
                    return;
                }
                advertising = false;
                if (advLevel >= 3) {
                    state = "adv_failed_" + e;
                    advFailedT = System.currentTimeMillis();
                    return;
                }
                next = ++advLevel;
                state = "adv_retrying_" + next + "_" + e;
            }
            // Try the next, smaller advertisement format shortly after.
            main.postDelayed(new Runnable() { public void run() {
                synchronized (BleServer.this) { if (dev == null && !advertising) advertise(); }
            } }, 600);
        }
    };

    /**
     * Advertising fallbacks, smallest last. A legacy BLE advertisement is 31 bytes;
     * the old format (128-bit UUID list + 128-bit service-data UUID + 8-byte identity)
     * is ~47 bytes, so strict phones reject it with ADVERTISE_FAILED_DATA_TOO_LARGE (1).
     * Every level keeps the identity findable by the Sender's scan filters:
     *  0: adv = service UUID,        scan response = service data (identity)
     *  1: adv = manufacturer marker+identity, scan response = service UUID
     *  2: adv = manufacturer marker, scan response = service data (identity)
     *  3: adv = manufacturer marker+identity, no scan response, low power
     */
    synchronized void advertise() {
        try {
            BluetoothAdapter ad = mgr.getAdapter();
            if (ad == null || !ad.isEnabled()) { state = "bt_off"; return; }
            BluetoothLeAdvertiser adv = ad.getBluetoothLeAdvertiser();
            if (adv == null) { state = "no_advertiser"; return; }
            stopAdvertising();              // never stack advertisements
            advertiser = adv;
            byte[] id = hexBytes(identityHex);
            byte[] markerId = new byte[MFR_MARKER.length + id.length];
            System.arraycopy(MFR_MARKER, 0, markerId, 0, MFR_MARKER.length);
            System.arraycopy(id, 0, markerId, MFR_MARKER.length, id.length);
            int mode = advLevel == 0 ? AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY
                     : advLevel == 3 ? AdvertiseSettings.ADVERTISE_MODE_LOW_POWER
                     : AdvertiseSettings.ADVERTISE_MODE_BALANCED;
            AdvertiseSettings st = new AdvertiseSettings.Builder()
                .setAdvertiseMode(mode).setConnectable(true).setTimeout(0).build();
            AdvertiseData data, scanResponse = null;
            switch (advLevel) {
                case 1:
                    data = new AdvertiseData.Builder().setIncludeDeviceName(false)
                        .setIncludeTxPowerLevel(false).addManufacturerData(MFR_ID, markerId).build();
                    scanResponse = new AdvertiseData.Builder().setIncludeDeviceName(false)
                        .setIncludeTxPowerLevel(false).addServiceUuid(new ParcelUuid(SVC)).build();
                    break;
                case 2:
                    data = new AdvertiseData.Builder().setIncludeDeviceName(false)
                        .setIncludeTxPowerLevel(false).addManufacturerData(MFR_ID, MFR_MARKER).build();
                    scanResponse = new AdvertiseData.Builder().setIncludeDeviceName(false)
                        .setIncludeTxPowerLevel(false)
                        .addServiceData(new ParcelUuid(SVC), id.length > 0 ? id : MFR_MARKER).build();
                    break;
                case 3:
                    data = new AdvertiseData.Builder().setIncludeDeviceName(false)
                        .setIncludeTxPowerLevel(false).addManufacturerData(MFR_ID, markerId).build();
                    break;
                default:
                    data = new AdvertiseData.Builder().setIncludeDeviceName(false)
                        .setIncludeTxPowerLevel(false).addServiceUuid(new ParcelUuid(SVC)).build();
                    if (id.length > 0) scanResponse = new AdvertiseData.Builder()
                        .setIncludeDeviceName(false).setIncludeTxPowerLevel(false)
                        .addServiceData(new ParcelUuid(SVC), id).build();
                    break;
            }
            advAttempting = true;
            advAttemptT = System.currentTimeMillis();
            if (scanResponse != null) adv.startAdvertising(st, data, scanResponse, advCb);
            else adv.startAdvertising(st, data, advCb);
        } catch (SecurityException e) {
            advAttempting = false; state = "perm_denied";
        } catch (Exception e) {
            advAttempting = false; state = "error";
        }
    }

    final BluetoothGattServerCallback cb = new BluetoothGattServerCallback() {
        @Override public void onServiceAdded(int st, BluetoothGattService s) {
            try {
                if (st == BluetoothGatt.GATT_SUCCESS) { serviceReady = true; advertise(); }
                else state = "error";
            } catch (Exception e) { state = "error"; }
        }
        @Override public void onConnectionStateChange(BluetoothDevice d, int st, int ns) {
            try {
                if (ns == BluetoothProfile.STATE_CONNECTED) {
                    dev = d; state = "connected"; notifying = false; notificationsEnabled = false; outq.clear();
                } else {
                    if (dev == null || d == null || d.getAddress().equals(dev.getAddress())) {
                        dev = null; notifying = false; notificationsEnabled = false; outq.clear(); mtu = 23;
                        state = "starting"; advertising = false;
                        restartAdvertising();
                    }
                }
            } catch (Exception e) { state = "error"; }
        }
        @Override public void onMtuChanged(BluetoothDevice d, int m) { mtu = m; }
        @Override public void onCharacteristicWriteRequest(BluetoothDevice d, int id, BluetoothGattCharacteristic c,
                boolean prep, boolean resp, int off, byte[] v) {
            try {
                if (v != null) in.add(v);
                if (resp && server != null) server.sendResponse(d, id, BluetoothGatt.GATT_SUCCESS, 0, null);
            } catch (Exception e) { }
        }
        @Override public void onDescriptorWriteRequest(BluetoothDevice d, int id, BluetoothGattDescriptor ds,
                boolean prep, boolean resp, int off, byte[] v) {
            try {
                int result = BluetoothGatt.GATT_SUCCESS;
                if (ds == null || !CCCD.equals(ds.getUuid()) || v == null || off != 0 ||
                    !(java.util.Arrays.equals(v, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE) ||
                      java.util.Arrays.equals(v, BluetoothGattDescriptor.DISABLE_NOTIFICATION_VALUE))) {
                    result = BluetoothGatt.GATT_REQUEST_NOT_SUPPORTED;
                } else {
                    ds.setValue(v);
                    notificationsEnabled = java.util.Arrays.equals(v, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE);
                    if (!notificationsEnabled) { synchronized (BleServer.this) { outq.clear(); } }
                }
                if (resp && server != null) server.sendResponse(d, id, result, 0, null);
            } catch (Exception e) {
                try { if (resp && server != null) server.sendResponse(d, id, BluetoothGatt.GATT_FAILURE, 0, null); } catch (Exception ignored) { }
            }
        }
        @Override public void onNotificationSent(BluetoothDevice d, int status) {
            synchronized (BleServer.this) {
                notifying = false;
                if (status == BluetoothGatt.GATT_SUCCESS) inFlight = null;
                else {
                    state = "notification_failed";
                    if (inFlight != null) outq.addFirst(inFlight);
                    inFlight = null;
                }
            }
            if (status != BluetoothGatt.GATT_SUCCESS) { main.postDelayed(pumpAgain, 250); return; }
            pumpNotify();
        }
    };

    final Runnable pumpAgain = new Runnable() { public void run() { pumpNotify(); } };

    public void notifyData(byte[] b) { outq.add(b); pumpNotify(); }

    synchronized void pumpNotify() {
        BluetoothDevice d = dev;
        if (d == null || nc == null || server == null || !notificationsEnabled) return;
        if (notifying && System.currentTimeMillis() - notifyT > 1500) {
            notifying = false;
            if (inFlight != null) outq.addFirst(inFlight);
            inFlight = null;
        } // recover a lost callback without dropping the fragment
        if (notifying) return;
        byte[] b = outq.poll();
        if (b == null) return;
        try {
            nc.setValue(b);
            inFlight = b;
            notifying = true; notifyT = System.currentTimeMillis();
            if (!server.notifyCharacteristicChanged(d, nc, false)) {
                notifying = false; inFlight = null; outq.addFirst(b); main.postDelayed(pumpAgain, 60);
            }
        } catch (Exception e) {
            notifying = false; inFlight = null; outq.addFirst(b); main.postDelayed(pumpAgain, 250);
        }
    }

    public byte[] poll() { return in.poll(); }
    public int chunkSize() { return Math.max(20, mtu - 3); }
    public String getState() { return state; }
}
