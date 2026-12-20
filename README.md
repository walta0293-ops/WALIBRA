# WALIBRA 1.0.0

Faceless TikTok live studio: the Receiver phone is the live display, the
Sender phone controls everything remotely. See CHANGES-1.0.0.md (Arabic).

Kivy / Android app (sender + receiver roles, BLE + Wi-Fi). Same package
`org.bleremote.walibra`, installs over 0.9.2.

## Architecture (1.0 rebuild)
The Receiver owns independent systems (`layerstate.py`): **background**
(receiver-owned, persisted, fixed across sender commands; changed only
by an explicit `set_background` command), **text** (independent layer
always above the background, `set_text` replaces it immediately),
**media** (image/video/audio slots, `set_media`/`clear_media`, failure
never freezes text/background), and **connection** (BLE commands,
Wi-Fi uploads to the candidate address that actually answers).
Verified step wizard (`steps.py`): every setup step and sender action
says «تم ✔» only after actual verification / receiver acknowledgement.
Wi-Fi settings buttons (`WifiHelper.java`) open the system Wi-Fi list
and hotspot settings; joining a hotspot in-app uses Android's
local-network request with the user's approval tap.

## Run tests
    python -m unittest discover -s tests -v

## Build APK
Automatic: GitHub → Actions → "Build APK" → Run workflow. The APK appears under "Artifacts".
Local (Linux): `pip install buildozer cython==0.29.36 && buildozer android debug`
