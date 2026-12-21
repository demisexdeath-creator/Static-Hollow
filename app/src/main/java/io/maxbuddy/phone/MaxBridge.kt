package io.maxbuddy.phone

import android.webkit.JavascriptInterface

/**
 * window.MaxPhone in the page. Only answers while the WebView shows a page from the paired PC's
 * address (MainActivity.bridgeAllowed); from anywhere else every call does nothing.
 * These run on the WebView's own background thread, so UI work is handed to the main thread.
 */
class MaxBridge(private val activity: MainActivity) {
    private val app = activity.applicationContext

    private fun ok(): Boolean = activity.bridgeAllowed()

    @JavascriptInterface
    fun getToken(): String = if (ok()) Prefs.token(app, activity.address) ?: "" else ""

    @JavascriptInterface
    fun setToken(token: String?) {
        if (ok()) Prefs.setToken(app, activity.address, token)
    }

    @JavascriptInterface
    fun getAddress(): String = if (ok()) activity.address else ""

    @JavascriptInterface
    fun changeAddress() {
        if (ok()) activity.runOnUiThread { activity.openSetup() }
    }

    @JavascriptInterface
    fun startRecording() {
        if (ok()) activity.runOnUiThread { activity.startVoice() }
    }

    @JavascriptInterface
    fun stopRecording(sendAudio: Boolean) {
        if (ok()) activity.runOnUiThread { activity.stopVoice(sendAudio) }
    }

    @JavascriptInterface
    fun scheduleReminders(json: String?) {
        if (ok() && json != null) Reminders.schedule(app, json)
    }

    @JavascriptInterface
    fun notify(title: String?, text: String?) {
        if (!ok() || text.isNullOrBlank()) return
        val id = Reminders.notificationIdFor(app, text)
        if (id != null) {
            Notify.show(app, title?.ifBlank { null } ?: "Max", text, Notify.CH_REMINDERS, id)
        } else {
            Notify.show(app, title?.ifBlank { null } ?: "Max", text)
        }
    }

    @JavascriptInterface
    fun vibrate(ms: Int) {
        if (ok()) Notify.vibrate(app, ms.toLong())
    }
}
