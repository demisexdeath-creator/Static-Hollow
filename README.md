# Max phone app (branch `max-phone-app`)

This branch only holds the Android app for Max, a personal desktop assistant. It has nothing to do with
Static-Hollow's game files, which live on `main`.

Every push here builds the app on GitHub Actions and saves it as `dist/Max.apk` on this branch.

# Max on your phone (Android)

A small Android app that puts Max on your phone. It is a **remote for PC Max**: Max still runs on your PC,
so he's the same Max with the same brain, and everything he remembers, thinks and dreams is saved on the PC.
The phone shows his face, chat, Mind and brain (the page comes from the PC), and adds what a web page can't do:

- **Voice:** hold the talk button; the app records your voice and sends it to the PC, which understands it
  with the same speech recognition as on the PC. His answer comes back in his own voice.
- **Reminders:** his reminders, timers and alarms become phone notifications, even when the app is closed
  (the app checks the PC for new ones about every 15 minutes, and remembers them through a phone restart).
- **Remembering the pairing:** the PC address and pairing token are kept privately in the app.

The PC must be on with Max running and **phone link** turned on. At home that's all; away from home,
install Tailscale on the PC and the phone (free) and use the PC's Tailscale name as the address.

## Pairing

1. On the PC, tell Max "turn on phone link" and "pair my phone". His window shows a 6-digit code and the
   address to use (like `192.168.1.23:47830`).
2. Open the app, type the address (or tap **Find my PC** to search this Wi-Fi), tap **Connect**.
3. Type the code on the page that opens. Done: the phone is paired until you unpair it.

## Building the APK

### On GitHub (easiest)

Push this folder to a **private** GitHub repo. Every push to `main` (or Actions > Build Max phone APK >
Run workflow) builds `max-phone-release.apk`; download it from the run's **max-phone-apk** artifact.
Push a tag like `v1.0` and the APK is attached to a GitHub release too.

Put the signing key in the repo's secrets first (see `keystore_to_github_secrets.md`), otherwise each
build uses a throwaway key and won't install over the last one.

### On your own computer

You need JDK 17+ and the Android SDK (install Android Studio, or the command-line tools with
`platforms;android-35` and `build-tools;34.0.0`), with `ANDROID_HOME` set or a `local.properties` file
containing `sdk.dir=...`.

```sh
./make_keystore.sh          # once: makes keystore/ (keep it safe, never commit it)
./gradlew assembleRelease   # or: gradle assembleRelease   (Gradle 8.14.3)
```

The APK is `app/build/outputs/apk/release/max-phone-release.apk`.

Versions: Android Gradle Plugin 8.7.3, Kotlin 2.0.21, Gradle 8.14.3, compile/target SDK 35, min SDK 26
(Android 8.0). Libraries: only AndroidX core-ktx and appcompat.

## Installing on the phone

1. Copy the APK to the phone (USB, Google Drive, or download it from GitHub on the phone).
2. Open it. Android asks to allow installing apps from that source (Files, Chrome or Drive): allow it.
3. Install, open **Max**, and allow notifications (for reminders) and the microphone (the first time you
   hold the talk button).

A newer APK signed with the same key installs right over the old one; nothing to uninstall.

## Signing

`app/build.gradle.kts` signs release builds with, in order:
1. the env vars `MAX_KEYSTORE_BASE64` / `MAX_KEYSTORE_PASSWORD` / `MAX_KEY_ALIAS` / `MAX_KEY_PASSWORD`
   (GitHub Actions secrets),
2. `keystore/max-release.jks` + `keystore/keystore.properties` (made by `make_keystore.sh`),
3. otherwise the debug key.

## What's where

- `SetupActivity` — address entry and "Find my PC" (asks every address on the Wi-Fi's /24 for `/api/hello`).
- `MainActivity` — the WebView showing `http://<PC>/`, the offline screen, mic and notification permissions.
- `MaxBridge` — `window.MaxPhone` for the page (only works on pages from the paired PC).
- `Recorder` — 16 kHz mono WAV recording (max 60 s).
- `Reminders`, `ReminderReceiver`, `SyncReceiver`, `BootReceiver` — reminders as notifications.
- `Notify` — notification channels, notifications, vibration.
